"""Render a parsed Paper as listenable text, Markdown, or JSON."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .clean import clean_caption, clean_for_listening, looks_numbered
from .model import Figure, Paper, Section

DEFAULT_SKIP = ("references", "acknowledgments", "figure_legends", "supplementary")

_FIG_MENTION = re.compile(r"(?<!Data )(?<!Supplementary )(?<!Supplemental )(?<!Appendix )"
                          r"\bFig(?:ure)?s?\.?[\s-]*(S?\d{1,2})(?=[A-Za-z]?\b)", re.I)


@dataclass
class RenderOptions:
    skip: tuple = DEFAULT_SKIP
    include_methods: bool = False
    figures: str = "inline"        # inline | end | none
    speech: bool = True            # rewrite notation for text-to-speech
    include_claude: bool = True    # include Claude's notes if present
    note_label: str = "Claude's note"
    supplementary_figures: bool = False   # read legends of Figure S1 etc. (off: main figures only)
    skip_bracketed: bool = False           # leave out [bracketed notes] (placeholders in a draft)


@dataclass
class Block:
    """One unit of output: a heading, a paragraph, a figure or a note."""
    kind: str        # title | meta | heading | subheading | text | figure | note
    text: str
    section: str = ""
    source: str = "paper"   # paper | claude
    label: str = ""


@dataclass
class Script:
    blocks: list[Block] = field(default_factory=list)

    def add(self, *a, **k):
        self.blocks.append(Block(*a, **k))


def tidy_title(title: str, speech: bool) -> str:
    """Titles are read as written, apart from symbols a voice would stumble on (3′ UTR)."""
    from .clean import speechify
    return speechify(title).strip() if speech else title


def _figure_spoken(fig: Figure, speech: bool) -> str:
    cap = clean_caption(fig.caption, speech=speech)
    return f"{fig.label}. {cap}" if cap else fig.label


def build_script(paper: Paper, opts: RenderOptions | None = None) -> Script:
    opts = opts or RenderOptions()
    skip = set(opts.skip)
    if not opts.include_methods:
        skip.add("methods")
    body_text = " ".join(s.all_text() for s in paper.sections if s.kind != "references")
    numbered = looks_numbered(body_text)

    def clean(t: str) -> str:
        if opts.skip_bracketed:
            # Drafting notes such as "[TODO: add pilot data]"; "[12]" citations are handled elsewhere.
            t = re.sub(r"\s?\[(?=[^\]]*[A-Za-z]{3})[^\[\]]{3,400}\]", "", t)
        return clean_for_listening(t, numbered=numbered, speech=opts.speech)

    sc = Script()
    if paper.title:
        sc.add("title", tidy_title(paper.title, opts.speech))
    if paper.authors:
        names = paper.authors
        who = names[0] + (" and colleagues" if len(names) > 2 else (f" and {names[1]}" if len(names) == 2 else ""))
        meta = f"By {who}"
        if paper.journal:
            meta += f", published in {paper.journal}"
        if paper.year:
            meta += f", {paper.year}"
        sc.add("meta", meta + ".")
    if opts.include_claude and paper.overview:
        sc.add("note", paper.overview, section="Overview", source="claude", label="Overview")
    if paper.abstract:
        sc.add("heading", "Abstract", section="Abstract")
        sc.add("text", clean(paper.abstract), section="Abstract")

    figs_done: set[str] = set()
    main_figs = [f for f in paper.figures if opts.supplementary_figures or not f.supplementary]
    fig_by_num = {f.label.split()[-1].upper(): f for f in main_figs
                  if not f.label.startswith("Extended") and " supplement " not in f.label}

    def emit_figures_mentioned(raw: str, section: str):
        if opts.figures != "inline":
            return
        for num in _FIG_MENTION.findall(raw):
            f = fig_by_num.get(num.upper())
            if f and f.label not in figs_done:
                figs_done.add(f.label)
                emit_figure(f, section)

    def emit_figure(f: Figure, section: str):
        sc.add("figure", _figure_spoken(f, opts.speech), section=section, label=f.label)
        if opts.include_claude and f.explanation:
            sc.add("note", f.explanation, section=section, source="claude", label=f.label)

    def emit_section(s: Section, depth: int):
        if s.kind in skip:
            return
        sc.add("heading" if depth == 0 else "subheading", clean(s.title).rstrip("."), section=s.title)
        if opts.include_claude and s.intro:
            sc.add("note", s.intro, section=s.title, source="claude", label=s.title)
        for p in s.paragraphs:
            c = clean(p)
            if c:
                sc.add("text", c, section=s.title)
            emit_figures_mentioned(p, s.title)
        for sub in s.subsections:
            emit_section(sub, depth + 1)

    # Lay summaries (eLife digest, author summary) read best right after the abstract.
    ordered = [s for s in paper.sections if s.kind == "digest"] + \
              [s for s in paper.sections if s.kind != "digest"]
    for s in ordered:
        emit_section(s, 0)

    if opts.figures in ("inline", "end"):
        rest = [f for f in main_figs if f.label not in figs_done]
        if rest:
            sc.add("heading", "Figures" if opts.figures == "end" else "Other figures", section="Figures")
            for f in rest:
                emit_figure(f, "Figures")
    return sc


def to_text(sc: Script, opts: RenderOptions | None = None) -> str:
    """Plain prose for text-to-speech apps: no markup, clear spoken signposts."""
    opts = opts or RenderOptions()
    out = []
    for b in sc.blocks:
        if b.kind == "title":
            out.append(b.text.rstrip(".") + ".")
        elif b.kind == "meta":
            out.append(b.text)
        elif b.kind == "heading":
            out.append(f"Section: {b.text}.")
        elif b.kind == "subheading":
            out.append(f"{b.text}.")
        elif b.kind == "figure":
            if b.text.strip() != (b.label or "").strip():      # nothing to read without a legend
                out.append(f"Figure description. {b.text}")
        elif b.kind == "note":
            out.append(f"{opts.note_label}. {b.text} End of note.")
        else:
            out.append(b.text)
    # A voice needs a stop between blocks: bullet points and cut paragraphs often lack one.
    out = [x.strip() for x in out if x.strip()]
    out = [x + "." if re.search(r"[A-Za-z0-9)\]%]$", x) else x for x in out]
    return "\n\n".join(out) + "\n"


def to_markdown(sc: Script, opts: RenderOptions | None = None) -> str:
    opts = opts or RenderOptions()
    out = []
    for b in sc.blocks:
        if b.kind == "title":
            out.append(f"# {b.text}")
        elif b.kind == "meta":
            out.append(f"*{b.text}*")
        elif b.kind == "heading":
            out.append(f"## {b.text}")
        elif b.kind == "subheading":
            out.append(f"### {b.text}")
        elif b.kind == "figure":
            label, _, rest = b.text.partition(". ")
            out.append(f"> **{label}.** {rest or '*(no legend found in this PDF)*'}")
        elif b.kind == "note":
            out.append(f"> 🤖 **{opts.note_label}** ({b.label}): {b.text}")
        else:
            out.append(b.text)
    return "\n\n".join(out) + "\n"


def to_json(paper: Paper, sc: Script) -> str:
    data = paper.to_dict()
    data["script"] = [b.__dict__ for b in sc.blocks]
    return json.dumps(data, indent=2, ensure_ascii=False)


def chapters(sc: Script) -> list[tuple[str, Script]]:
    """Split a script at top-level headings, for one audio file per section.

    The title, byline and overview stay with the first chapter.
    """
    out: list[tuple[str, Script]] = []
    cur = Script()
    name = None
    for b in sc.blocks:
        if b.kind == "heading" and name is not None:
            out.append((name, cur))
            cur = Script()
        if b.kind == "heading":
            name = f"{len(out) + 1:02d} {b.text}"
        cur.blocks.append(b)
    if cur.blocks:
        out.append((name or "01 Paper", cur))
    return out
