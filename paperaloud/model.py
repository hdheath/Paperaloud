"""Shared document model that every parser produces and every renderer consumes."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from typing import Optional

# Canonical section kinds, so renderers and the CLI can skip or reorder them.
KINDS = (
    "figure_legends", "digest", "abstract", "introduction", "results", "discussion", "conclusion",
    "methods", "references", "acknowledgments", "supplementary", "other",
)

_KIND_KEYWORDS = [
    ("figure_legends", ("figure legends", "figure captions")),
    ("digest", ("digest", "author summary", "significance statement", "editor's summary",
                "plain language summary", "lay summary", "in brief")),
    ("abstract", ("abstract", "summary")),
    ("introduction", ("introduction", "background")),
    ("methods", ("usage notes", "data records", "technical validation")),
    ("results", ("results",)),
    ("discussion", ("discussion",)),
    ("conclusion", ("conclusion", "concluding")),
    ("methods", ("method", "materials", "experimental procedures", "star methods",
                 "experimental design", "procedures")),
    ("references", ("references", "bibliography", "literature cited", "works cited")),
    ("acknowledgments", ("acknowledg", "funding", "author contributions",
                         "competing interests", "declaration of interests",
                         "conflict of interest", "data availability", "code availability")),
    ("supplementary", ("supplement", "supporting information")),
]


def classify_heading(title: str) -> str:
    t = title.lower()
    words = len(t.split())
    if re.search(r"graphical\s+abstract|visual\s+abstract|table\s+of\s+contents", t):
        return "supplementary"           # a picture, not text to read
    if re.fullmatch(r"\s*(?:authors?|correspondence|lead contact|affiliations?)\s*", t):
        return "acknowledgments"
    if re.fullmatch(r"\W*(?:\d+\.?\s+)?(?:reference|literature|notes and references)\W*", t):
        return "references"
    if re.search(r"methods?\s+summary|summary\s+of\s+methods|subject details|quantification and statistical", t):
        return "methods"
    if re.fullmatch(r"\W*(?:\d+\.?\s+)?(?:perspectives?|outlook|future (?:directions|perspectives|work)|"
                    r"closing remarks|final remarks)\W*", t):
        return "conclusion"
    if re.match(r"\W*(?:study )?limitations\b", t):
        return "discussion"
    if re.fullmatch(r"\W*(?:highlights|key points|research in context|significance|etoc blurb|"
                    r"in this issue|at a glance)\W*", t):
        return "digest"
    if re.search(r"competing interest|^\W*declarations?\W*$|^\W*abbreviations\W*$|additional files?\W*$|"
                 r"^\W*(?:web resources|urls|accession codes?)\W*$|declaration of", t):
        return "supplementary" if "additional file" in t else "acknowledgments"
    if re.search(r"online content|author information|additional information|reporting summary|"
                 r"ethics declaration|^\W*contributions\W*$|availability|peer review|disclosures?\W*$|authors.{0,3}contributions?|^\W*notes?\W*$|consent|ethic(?:s|al) (?:approval|statement)|^\W*data access\W*$|^\W*accession numbers?\W*$|"
                 r"supplementa(?:ry|l) materials?\W*$|publisher.s note|rights and permissions", t):
        return "supplementary" if "supplement" in t else "acknowledgments"
    if re.search(r"summary|abstract", t) and words > 2:
        # "Summary and future directions" is a conclusion, not the abstract.
        if re.search(r"background", t):
            return "introduction"
        return "conclusion" if re.search(r"future|conclu|perspective|outlook|direction", t) else "other"
    # "Results and Discussion" should count as results.
    for kind, keys in _KIND_KEYWORDS:
        if any(k in t for k in keys):
            return kind
    return "other"


@dataclass
class Figure:
    label: str                 # e.g. "Figure 2"
    caption: str               # full legend text
    title: str = ""            # the bold first sentence of the legend, if separable
    explanation: Optional[str] = None   # filled in by the Claude layer
    page: Optional[int] = None          # 0-based PDF page holding the figure (PDF input only)
    bbox: Optional[list] = None         # [x0, top, x1, bottom] of the drawing, if found

    @property
    def supplementary(self) -> bool:
        """Figure S1, Extended Data Figure 1, Figure 1 supplement 2: not one of the main figures."""
        return bool(self.label.startswith("Extended") or " supplement " in self.label
                    or re.match(r"S\d", self.label.split()[-1], re.I))


@dataclass
class Section:
    title: str
    kind: str = "other"
    paragraphs: list[str] = field(default_factory=list)
    subsections: list["Section"] = field(default_factory=list)
    intro: Optional[str] = None         # filled in by the Claude layer

    def all_text(self) -> str:
        parts = list(self.paragraphs)
        for s in self.subsections:
            parts.append(s.all_text())
        return "\n\n".join(p for p in parts if p)

    def walk(self):
        yield self
        for s in self.subsections:
            yield from s.walk()


@dataclass
class Paper:
    title: str = ""
    authors: list[str] = field(default_factory=list)
    journal: str = ""
    year: str = ""
    doi: str = ""
    abstract: str = ""
    sections: list[Section] = field(default_factory=list)
    figures: list[Figure] = field(default_factory=list)
    source_format: str = ""     # "jats", "pdf", "docx" or "html"
    overview: Optional[str] = None      # filled in by the Claude layer
    warnings: list[str] = field(default_factory=list)

    def figure(self, number: str) -> Optional[Figure]:
        for f in self.figures:
            if f.label.split()[-1].rstrip(".").lower() == number.lower():
                return f
        return None

    def to_dict(self) -> dict:
        return asdict(self)
