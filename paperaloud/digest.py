"""A briefing across several papers: each one's title, source and abstract, in one file.

Useful for deciding what to read (or listen to) in full. With the Claude layer
on, each paper's overview note is included after its abstract.
"""
from __future__ import annotations

from .clean import clean_for_listening, looks_numbered
from .model import Paper


def _byline(p: Paper) -> str:
    who = p.authors[0] if p.authors else ""
    if len(p.authors) > 1:
        who += " and colleagues"
    where = " ".join(str(x) for x in (p.journal, p.year) if x)
    return ", ".join(x for x in (who, where) if x)


def _minutes(p: Paper) -> int:
    words = sum(len(s.all_text().split()) for s in p.sections
                if s.kind not in ("references", "acknowledgments", "methods", "supplementary"))
    return max(1, round(words / 150))


def build_digest(papers: list[Paper], speech: bool = True, note_label: str = "Claude's note") -> tuple[str, str]:
    """Return (listening text, markdown) for a briefing on ``papers``."""
    n = len(papers)
    txt = [f"Paper briefing. {n} paper{'s' if n != 1 else ''}."]
    md = [f"# Paper briefing ({n} paper{'s' if n != 1 else ''})"]
    for i, p in enumerate(papers, 1):
        title = p.title or "Untitled paper"
        by = _byline(p)
        numbered = looks_numbered(" ".join(s.all_text() for s in p.sections if s.kind != "references"))
        abstract = clean_for_listening(p.abstract, numbered=numbered, speech=speech) if p.abstract else ""
        shown = clean_for_listening(p.abstract, numbered=numbered, speech=False) if p.abstract else ""
        mins = _minutes(p)
        txt.append(f"Paper {i} of {n}. {clean_for_listening(title, speech=speech).rstrip('.')}."
                   + (f" {by}." if by else ""))
        txt.append(abstract or "No abstract was found for this paper.")
        md.append(f"## {i}. {title}")
        md.append(f"*{by + ' · ' if by else ''}about {mins} min to listen in full*")
        md.append(shown or "*No abstract found.*")
        if p.overview:
            txt.append(f"{note_label}. {p.overview} End of note.")
            md.append(f"> 🤖 **{note_label}:** {p.overview}")
        txt.append(f"The full paper runs about {mins} minutes.")
    txt.append("End of briefing.")
    return "\n\n".join(txt) + "\n", "\n\n".join(md) + "\n"
