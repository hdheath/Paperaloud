"""Optional interpretation layer: Claude explains the paper for a listener.

Layers (each can be switched on separately):

* overview  - what question the paper asks, why it matters, and a roadmap
* sections  - a one- to three-sentence lead-in before each major section
* figures   - a spoken walkthrough of each figure: what is plotted and what it shows
* glossary  - short plain-language definitions of key terms, read after the overview

Everything Claude adds is stored separately from the paper's own words and
is always labelled as Claude's note in the output, so a listener can tell
the authors' claims from the explanation.

Needs an Anthropic API key in ANTHROPIC_API_KEY. Results are cached on disk
so re-running a paper does not pay twice.
"""
from __future__ import annotations

import base64
import concurrent.futures as cf
import hashlib
import io
import json
import os
import re
import time
from pathlib import Path

from .clean import clean_caption, clean_for_listening
from .model import Figure, Paper, Section

DEFAULT_MODEL = os.environ.get("PAPERALOUD_MODEL", "claude-sonnet-5-5")
API_URL = "https://api.anthropic.com/v1/messages"
ALL_LAYERS = ("overview", "sections", "figures", "glossary")

SYSTEM = """You help a scientist listen to research papers as audio, for example while walking or driving.
You write short passages that will be read aloud by a text-to-speech voice, so:
- Write plain spoken prose. No markdown, bullet points, headings, tables, URLs, or citations.
- Spell out symbols (say "three-prime UTR", "about", "plus or minus", "micromolar").
- Stay strictly grounded in the text you are given. If something is not stated there,
  do not invent it. When the paper's evidence is limited or you are inferring, say so briefly.
- Never repeat the passage back; add understanding (what it means, why it matters, how to read it).
- Assume a graduate-level listener in the life sciences, but define field-specific jargon briefly."""

LEVELS = {
    "expert": "The listener works in this field. Skip basics; focus on what is new and how strong the evidence is.",
    "grad": "The listener is a graduate student in an adjacent area. Briefly define specialised terms.",
    "general": "The listener is a curious non-specialist. Use everyday analogies and define all technical terms.",
}


class ClaudeError(RuntimeError):
    pass


class Client:
    """Minimal Messages API client: uses the anthropic SDK if installed, else plain HTTPS."""

    def __init__(self, model: str = DEFAULT_MODEL, api_key: str | None = None,
                 cache_dir: str | os.PathLike | None = None, max_tokens: int = 700):
        self.model = model
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        self.fake = os.environ.get("PAPERALOUD_FAKE_CLAUDE") == "1"
        if not self.api_key and not self.fake:
            raise ClaudeError("Set ANTHROPIC_API_KEY to use --claude (see README).")
        self.max_tokens = max_tokens
        self.cache_dir = Path(cache_dir or Path.home() / ".cache" / "paperaloud")
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.calls = 0
        self.usage = {"input_tokens": 0, "output_tokens": 0}

    def _cache_path(self, payload: dict) -> Path:
        key = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:24]
        return self.cache_dir / f"{key}.json"

    def ask(self, prompt: str, image_png: bytes | None = None, max_tokens: int | None = None) -> str:
        content: list[dict] = []
        if image_png:
            content.append({"type": "image", "source": {
                "type": "base64", "media_type": "image/png",
                "data": base64.b64encode(image_png).decode()}})
        content.append({"type": "text", "text": prompt})
        payload = {"model": self.model, "max_tokens": max_tokens or self.max_tokens,
                   "system": SYSTEM, "messages": [{"role": "user", "content": content}]}
        cp = self._cache_path(payload)
        if cp.exists():
            return json.loads(cp.read_text())["text"]
        if self.fake:
            text = f"[fake Claude response for: {prompt[:60].strip()}...]"
        else:
            text = self._call(payload)
        cp.write_text(json.dumps({"text": text}))
        return text

    def _call(self, payload: dict) -> str:
        self.calls += 1
        try:
            import anthropic  # type: ignore
            client = anthropic.Anthropic(api_key=self.api_key)
            msg = client.messages.create(**payload)
            self.usage["input_tokens"] += getattr(msg.usage, "input_tokens", 0)
            self.usage["output_tokens"] += getattr(msg.usage, "output_tokens", 0)
            return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()
        except ImportError:
            pass
        import requests
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01",
                   "content-type": "application/json"}
        for attempt in range(5):
            r = requests.post(API_URL, headers=headers, json=payload, timeout=120)
            if r.status_code in (429, 500, 502, 503, 529):
                time.sleep(2 ** attempt * 2)
                continue
            if r.status_code != 200:
                raise ClaudeError(f"Claude API error {r.status_code}: {r.text[:300]}")
            data = r.json()
            u = data.get("usage", {})
            self.usage["input_tokens"] += u.get("input_tokens", 0)
            self.usage["output_tokens"] += u.get("output_tokens", 0)
            return "".join(b.get("text", "") for b in data.get("content", [])
                           if b.get("type") == "text").strip()
        raise ClaudeError("Claude API kept returning overload errors; try again later.")


def _clip(text: str, n_words: int) -> str:
    w = text.split()
    return " ".join(w[:n_words]) + (" ..." if len(w) > n_words else "")


def _paper_digest(paper: Paper, words: int = 1800) -> str:
    """Title, abstract and section headings, so each prompt has context."""
    parts = [f"Title: {paper.title}"]
    if paper.abstract:
        parts.append("Abstract: " + _clip(clean_for_listening(paper.abstract, True, False), 400))
    outline = []
    for s in paper.sections:
        if s.kind in ("references", "acknowledgments"):
            continue
        outline.append(f"- {s.title}" + "".join(f"\n  - {x.title}" for x in s.subsections))
    parts.append("Outline:\n" + "\n".join(outline))
    return _clip("\n\n".join(parts), words)


def _mentions(paper: Paper, fig: Figure, limit_words: int = 700) -> str:
    """Paragraphs in the paper that refer to this figure."""
    num = re.escape(fig.label.split()[-1])
    pat = re.compile(rf"\bFig(?:ure)?s?\.?\s*{num}(?![0-9])")
    hits = []
    for s in paper.sections:
        if s.kind == "references":
            continue
        for sec in s.walk():
            for p in sec.paragraphs:
                if pat.search(p):
                    hits.append(clean_for_listening(p, True, False))
    return _clip("\n\n".join(hits), limit_words)


def figure_image(pdf_path: str, fig: Figure, dpi: int = 110) -> bytes | None:
    """Render the figure (or its whole page) to PNG for Claude to look at."""
    if fig.page is None:
        return None
    try:
        import pdfplumber
        with pdfplumber.open(pdf_path) as pdf:
            page = pdf.pages[fig.page]
            if fig.bbox:
                x0, t, x1, b = fig.bbox
                page = page.crop((max(0, x0 - 8), max(0, t - 8),
                                  min(page.width, x1 + 8), min(page.height, b + 8)))
            img = page.to_image(resolution=dpi).original
            img.thumbnail((1500, 1500))
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return buf.getvalue()
    except Exception:
        return None


def annotate(paper: Paper, client: Client, layers=ALL_LAYERS, level: str = "grad",
             pdf_path: str | None = None, use_images: bool = False, workers: int = 4,
             include_methods: bool = False, log=print) -> Paper:
    """Fill paper.overview, section intros, figure explanations (in place)."""
    digest = _paper_digest(paper)
    audience = LEVELS.get(level, LEVELS["grad"])
    jobs = []

    if "overview" in layers or "glossary" in layers:
        want_gloss = "glossary" in layers
        want_over = "overview" in layers
        ask = []
        if want_over:
            ask.append("In about 120 to 180 words, tell the listener what question this paper asks, "
                       "why it matters, the approach in one sentence, and a short roadmap of what they "
                       "are about to hear.")
        if want_gloss:
            ask.append("Then give a short spoken glossary: five to eight key terms from this paper, "
                       "each as one sentence of the form 'Term: plain definition.' Start the glossary "
                       "with the words 'A few terms you will hear.'")
        prompt = f"{audience}\n\nPaper context:\n{digest}\n\n" + " ".join(ask)

        def do_overview():
            paper.overview = client.ask(prompt, max_tokens=900)
        jobs.append(("overview", do_overview))

    if "sections" in layers:
        for s in paper.sections:
            if s.kind in ("references", "acknowledgments", "figure_legends", "supplementary", "abstract"):
                continue
            if s.kind == "methods" and not include_methods:
                continue
            body = _clip(clean_for_listening(s.all_text(), True, False), 1500)
            if len(body.split()) < 60:
                continue
            prompt = (f"{audience}\n\nPaper context:\n{digest}\n\nSection '{s.title}':\n{body}\n\n"
                      "Write a lead-in of two or three spoken sentences (under 70 words) that the listener "
                      "hears before this section: what this section sets out to do and the one thing to "
                      "listen for. Do not summarise every result.")

            def do_section(s=s, prompt=prompt):
                s.intro = client.ask(prompt, max_tokens=250)
            jobs.append((f"section: {s.title}", do_section))

    if "figures" in layers:
        for f in paper.figures:
            context = _mentions(paper, f)
            img = figure_image(pdf_path, f) if (use_images and pdf_path) else None
            if not f.caption and not img and not context:
                continue                     # nothing to go on
            prompt = (f"{audience}\n\nPaper context:\n{digest}\n\n{f.label} legend:\n"
                      f"{clean_caption(f.caption, speech=False) or '(no legend in the PDF)'}\n\n"
                      f"What the text says about {f.label}:\n{context or '(not found)'}\n\n"
                      + ("The image of the figure is attached. " if img else "")
                      + "Describe this figure for someone who cannot see it, in 90 to 160 spoken words: "
                        "what kind of plots or diagrams it has, what is compared, and the main take-away "
                        "for each important panel, then one sentence on why it matters for the paper's "
                        "argument. Only describe what the legend, text"
                      + (" or image" if img else "")
                      + " support; if a detail is not given, leave it out.")

            def do_fig(f=f, prompt=prompt, img=img):
                f.explanation = client.ask(prompt, image_png=img, max_tokens=500)
            jobs.append((f"figure: {f.label}", do_fig))

    errors = []
    with cf.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = {ex.submit(fn): name for name, fn in jobs}
        for fut in cf.as_completed(futs):
            name = futs[fut]
            try:
                fut.result()
                log(f"  Claude: {name} done")
            except Exception as e:  # keep going; one failure should not lose the rest
                errors.append(f"{name}: {e}")
                log(f"  Claude: {name} FAILED ({e})")
    if errors:
        paper.warnings.extend(f"Claude layer: {e}" for e in errors)
    return paper
