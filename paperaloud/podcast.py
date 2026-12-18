"""Two-host podcast script, written by Claude section by section.

Each section is scripted from that section's own text, so the hosts stay
grounded in what the paper says. The result is a list of (speaker, line)
turns that can be saved as text or voiced with paperaloud.audio.
"""
from __future__ import annotations

import concurrent.futures as cf
import re

from .claude import LEVELS, Client, _clip, _paper_digest
from .clean import clean_caption, clean_for_listening
from .model import Paper

HOSTS = ("ALEX", "SAM")

_RULES = f"""Write a podcast segment as a conversation between two hosts, {HOSTS[0]} and {HOSTS[1]}.
{HOSTS[0]} leads and explains; {HOSTS[1]} asks the questions a smart listener would ask and pushes on
weak points. Rules:
- Output only dialogue lines, each starting with "{HOSTS[0]}:" or "{HOSTS[1]}:". No stage directions.
- Everything said about the paper must come from the text provided. If the hosts speculate,
  they say so explicitly ("my guess is", "the paper doesn't test this").
- Spoken style: short sentences, no lists, no citations, spell out symbols.
- Mention figures by number when it helps ("in Figure 2 they show...") and describe what is in them.
"""


def _section_material(paper: Paper, s, include_methods: bool) -> str:
    text = clean_for_listening(s.all_text(), numbered=True, speech=False)
    figs = []
    for num in sorted(set(re.findall(r"\bFig(?:ure)?s?\.?\s*(S?\d{1,2})", s.all_text()))):
        f = paper.figure(num)
        if f:
            figs.append(f"{f.label} legend: {clean_caption(f.caption, speech=False)}")
    return _clip(text, 1800) + ("\n\n" + _clip("\n".join(figs), 600) if figs else "")


def build_podcast(paper: Paper, client: Client, level: str = "grad", minutes_per_section: float = 2.5,
                  include_methods: bool = False, workers: int = 4, log=print) -> list[tuple[str, str]]:
    digest = _paper_digest(paper)
    audience = LEVELS.get(level, LEVELS["grad"])
    words = int(minutes_per_section * 150)
    parts: list[tuple[str, str]] = []   # (name, prompt)

    parts.append(("intro", f"{_RULES}\n{audience}\n\nPaper context:\n{digest}\n\nWrite the opening "
                  f"(about 150 words): welcome the listener, name the paper and its authors' main "
                  f"question, and why it matters. Do not give away all the results."))
    if paper.abstract:
        pass   # covered by the intro and sections
    for s in paper.sections:
        if s.kind in ("references", "acknowledgments", "figure_legends", "supplementary", "abstract"):
            continue
        if s.kind == "methods" and not include_methods:
            parts.append((s.title, f"{_RULES}\n{audience}\n\nPaper context:\n{digest}\n\nMethods text:\n"
                           f"{_clip(clean_for_listening(s.all_text(), True, False), 1200)}\n\n"
                           f"Write a short segment (about 120 words) giving only the key methods a listener "
                           f"needs to judge the results. Skip routine details."))
            continue
        material = _section_material(paper, s, include_methods)
        if len(material.split()) < 50:
            continue
        parts.append((s.title, f"{_RULES}\n{audience}\n\nPaper context:\n{digest}\n\n"
                      f"This segment covers the section '{s.title}'. Its text:\n{material}\n\n"
                      f"Write about {words} words of dialogue covering this section. Do not re-introduce "
                      f"the show or the paper; continue the conversation."))
    parts.append(("outro", f"{_RULES}\n{audience}\n\nPaper context:\n{digest}\n\nWrite the closing "
                  f"(about 150 words): the take-home message, one limitation the hosts noticed, and one "
                  f"open question. End with a short sign-off."))

    results: dict[int, str] = {}
    with cf.ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = {ex.submit(client.ask, prompt, None, max(400, int(words * 2.2))): i
                for i, (_, prompt) in enumerate(parts)}
        for fut in cf.as_completed(futs):
            i = futs[fut]
            try:
                results[i] = fut.result()
                log(f"  Claude podcast: {parts[i][0]} done")
            except Exception as e:
                results[i] = ""
                log(f"  Claude podcast: {parts[i][0]} FAILED ({e})")

    turns: list[tuple[str, str]] = []
    for i in range(len(parts)):
        turns.extend(parse_dialogue(results.get(i, "")))
    return turns


def parse_dialogue(text: str) -> list[tuple[str, str]]:
    turns: list[tuple[str, str]] = []
    pat = re.compile(rf"^\s*\**({'|'.join(HOSTS)})\**\s*:\s*\**\s*(.+)$", re.I)
    for line in text.splitlines():
        m = pat.match(line)
        if m:
            turns.append((m.group(1).upper(), m.group(2).strip()))
        elif turns and line.strip():
            sp, t = turns[-1]
            turns[-1] = (sp, t + " " + line.strip())
        elif line.strip():
            turns.append((HOSTS[0], line.strip()))
    return turns


def to_script_text(turns: list[tuple[str, str]], title: str = "") -> str:
    head = f"{title}\n\n" if title else ""
    return head + "\n\n".join(f"{sp}: {t}" for sp, t in turns) + "\n"
