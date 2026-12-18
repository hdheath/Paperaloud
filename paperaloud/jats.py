"""Parser for JATS XML, the full-text format used by PubMed Central and bioRxiv.

JATS already labels every section, figure and citation, so this is the most
accurate input. Citations (<xref ref-type="bibr">) are dropped here rather than
guessed at later with regexes.
"""
from __future__ import annotations

import re
from pathlib import Path

from lxml import etree

from .model import Figure, Paper, Section, classify_heading

# Elements whose text should never be read aloud.
_DROP_TAGS = {"table-wrap", "fig", "disp-formula", "supplementary-material",
              "graphic", "media", "alternatives", "tex-math", "mml:math", "math"}


def _local(tag) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.split("}", 1)[-1]


def _text(el, drop_citations: bool = True) -> str:
    """Flatten an element to text, dropping citations and non-readable children."""
    if el is None:
        return ""
    out: list[str] = []

    def rec(node):
        tag = _local(node.tag)
        if tag in _DROP_TAGS:
            if node.tail:
                out.append(node.tail)
            return
        if tag == "xref" and drop_citations and node.get("ref-type") in ("bibr", "fn"):
            out.append("\u2063")  # invisible marker; cleaned up later
            if node.tail:
                out.append(node.tail)
            return
        if node.text:
            out.append(node.text)
        for child in node:
            rec(child)
        if node.tail and node is not el:
            out.append(node.tail)

    rec(el)
    s = "".join(out)
    return re.sub(r"\s+", " ", s).strip()


def _find(root, path):
    r = root.xpath(path, namespaces={"mml": "http://www.w3.org/1998/Math/MathML"})
    return r[0] if r else None


def _parse_fig(fig) -> Figure:
    label = _text(_find(fig, "./label")) or "Figure"
    label = label.rstrip(".:| ")
    label = re.sub(r"^Fig(?:ure)?\.?\s*", "Figure ", label, flags=re.I)
    cap = _find(fig, "./caption")
    title = _text(_find(cap, "./title")) if cap is not None else ""
    paras = [_text(p) for p in cap.xpath("./p")] if cap is not None else []
    caption = " ".join(p for p in [title] + paras if p)
    return Figure(label=label, caption=caption, title=title)


def _parse_sec(sec, figures: list[Figure]) -> Section:
    title = _text(_find(sec, "./title")) or "Untitled section"
    s = Section(title=title, kind=classify_heading(title))
    for child in sec:
        tag = _local(child.tag)
        if tag == "p":
            # Figures can be nested inside paragraphs.
            for fig in child.xpath(".//fig"):
                figures.append(_parse_fig(fig))
            t = _text(child)
            if t:
                s.paragraphs.append(t)
        elif tag == "sec":
            sub = _parse_sec(child, figures)
            if sub.kind == "other":
                sub.kind = s.kind
            s.subsections.append(sub)
        elif tag == "fig":
            figures.append(_parse_fig(child))
        elif tag == "fig-group":
            for fig in child.xpath(".//fig"):
                figures.append(_parse_fig(fig))
        elif tag == "list":
            items = [_text(li) for li in child.xpath("./list-item")]
            s.paragraphs.extend(i for i in items if i)
    return s


def parse_jats(source) -> Paper:
    """Parse a JATS XML file path, bytes, or string."""
    if isinstance(source, (str, Path)) and Path(str(source)).exists():
        data = Path(source).read_bytes()
    elif isinstance(source, str):
        data = source.encode()
    else:
        data = source
    parser = etree.XMLParser(recover=True, resolve_entities=False, no_network=True,
                             remove_comments=True)
    root = etree.fromstring(data, parser)
    # PMC efetch wraps articles in <pmc-articleset>.
    art = root if _local(root.tag) == "article" else _find(root, ".//article")
    if art is None:
        raise ValueError("No <article> element found; is this JATS XML?")

    meta = _find(art, "./front/article-meta")
    paper = Paper(source_format="jats")
    if meta is not None:
        paper.title = _text(_find(meta, "./title-group/article-title"))
        for c in meta.xpath(".//contrib[@contrib-type='author']"):
            given = _text(_find(c, ".//given-names"))
            sur = _text(_find(c, ".//surname"))
            collab = _text(_find(c, ".//collab"))
            name = " ".join(x for x in (given, sur) if x) or collab
            if name:
                paper.authors.append(name)
        doi = _find(meta, "./article-id[@pub-id-type='doi']")
        paper.doi = _text(doi)
        year = _find(meta, ".//pub-date/year")
        paper.year = _text(year)
        abstracts = meta.xpath("./abstract[not(@abstract-type)]") or meta.xpath("./abstract")
        if abstracts:
            ab = abstracts[0]
            secs = ab.xpath("./sec")
            if secs:
                parts = []
                for sec in secs:
                    t = _text(_find(sec, "./title"))
                    body = " ".join(_text(p) for p in sec.xpath("./p"))
                    parts.append(f"{t}. {body}" if t else body)
                paper.abstract = " ".join(parts)
            else:
                paper.abstract = " ".join(_text(p) for p in ab.xpath("./p"))
    journal = _find(art, "./front/journal-meta//journal-title")
    paper.journal = _text(journal)

    body = _find(art, "./body")
    figures: list[Figure] = []
    if body is not None:
        loose: list[str] = []
        for child in body:
            tag = _local(child.tag)
            if tag == "sec":
                paper.sections.append(_parse_sec(child, figures))
            elif tag == "p":
                for fig in child.xpath(".//fig"):
                    figures.append(_parse_fig(fig))
                t = _text(child)
                if t:
                    loose.append(t)
            elif tag in ("fig", "fig-group"):
                for fig in ([child] if tag == "fig" else child.xpath(".//fig")):
                    figures.append(_parse_fig(fig))
        if loose:
            paper.sections.insert(0, Section(title="Main text", kind="other", paragraphs=loose))
    # Some publishers put figures in <floats-group>.
    for fig in art.xpath("./floats-group//fig"):
        figures.append(_parse_fig(fig))

    seen = set()
    for f in figures:
        if f.label not in seen:
            paper.figures.append(f)
            seen.add(f.label)
    if not paper.sections:
        paper.warnings.append("No body sections found (this may be an abstract-only record).")
    return paper
