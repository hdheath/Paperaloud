"""Read a Word document (.docx): your own draft, a grant section, a manuscript.

Word files carry their structure, so nothing is guessed from layout: paragraphs
styled "Heading 1/2/3" (or "Title") become sections, "Figure 3. ..." paragraphs
become figure legends, and the rest is body text. Only the standard library and
lxml are needed. Tracked deletions and comments are left out; inserted text is kept.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

from lxml import etree

from .model import Figure, Paper, Section, classify_heading

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W}
_CAPTION = re.compile(r"^\s*(Supplement(?:ary|al)\s+)?(?:Figure|Fig\.?)\s*(S?\d+[A-Za-z]?)\s*[.:|]\s*(.*)$",
                      re.I | re.S)
_TABLE_CAPTION = re.compile(r"^\s*(?:Supplement(?:ary|al)\s+)?Table\s*S?\d+\s*[.:|]", re.I)


def _style_names(z: zipfile.ZipFile) -> dict[str, str]:
    """Map style ids to their display names ("Heading1" -> "heading 1")."""
    try:
        root = etree.fromstring(z.read("word/styles.xml"))
    except KeyError:
        return {}
    out = {}
    for st in root.iterfind("w:style", NS):
        sid = st.get(f"{{{W}}}styleId")
        name = st.find("w:name", NS)
        if sid and name is not None:
            out[sid] = (name.get(f"{{{W}}}val") or "").lower()
    return out


def _text(p) -> str:
    """Visible text of a paragraph: runs, tabs and breaks; tracked deletions skipped."""
    parts = []
    for node in p.iter():
        tag = etree.QName(node).localname if isinstance(node.tag, str) else ""
        if tag == "t" and not any(etree.QName(a).localname == "del" for a in node.iterancestors()):
            parts.append(node.text or "")
        elif tag in ("tab", "br", "cr"):
            parts.append(" ")
        elif tag == "noBreakHyphen":
            parts.append("-")
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def _all_bold(p) -> bool:
    runs = [r for r in p.iterfind(".//w:r", NS) if (r.findtext("w:t", default="", namespaces=NS) or "").strip()]
    return bool(runs) and all(r.find("w:rPr/w:b", NS) is not None
                              and r.find("w:rPr/w:b", NS).get(f"{{{W}}}val") not in ("0", "false") for r in runs)


def parse_docx(path: str | Path) -> Paper:
    path = Path(path)
    with zipfile.ZipFile(path) as z:
        styles = _style_names(z)
        root = etree.fromstring(z.read("word/document.xml"))
        try:
            core = etree.fromstring(z.read("docProps/core.xml"))
        except KeyError:
            core = None
    paper = Paper(source_format="docx")
    body = root.find("w:body", NS)
    figures: dict[str, Figure] = {}
    front: list[str] = []
    cur: Section | None = None
    sub: Section | None = None
    title_paras: list[str] = []

    for el in body:
        tag = etree.QName(el).localname
        if tag != "p":
            continue                      # tables and section properties are not read
        text = _text(el)
        if not text:
            continue
        sid = el.find("w:pPr/w:pStyle", NS)
        style = styles.get(sid.get(f"{{{W}}}val"), "") if sid is not None else ""
        level = 0
        m = re.match(r"heading (\d)", style)
        if m:
            level = int(m.group(1))
        elif style in ("title",):
            title_paras.append(text)
            continue
        elif style in ("subtitle", "author", "authors"):
            if not paper.authors and style != "subtitle":
                paper.authors = [a.strip() for a in re.split(r",| and |;", text) if a.strip()]
            continue
        elif len(text.split()) <= 12 and _all_bold(el) and not text.endswith((".", ":", ";", ",")) \
                and not _CAPTION.match(text):
            level = 1 if classify_heading(text) != "other" or cur is None else 2   # a bold line used as a heading

        cap = _CAPTION.match(text)
        if cap and (style.startswith("caption") or len(text.split()) >= 4):
            num = cap.group(2).upper()
            key = "Figure " + (num if not cap.group(1) or num.startswith("S") else "S" + num)
            legend = cap.group(3).strip()
            if key not in figures or len(legend) > len(figures[key].caption):
                first = re.split(r"(?<=[a-z0-9)])\.\s", legend, maxsplit=1)[0]
                figures[key] = Figure(label=key, caption=legend, title=first if len(first) < 200 else "")
            continue
        if _TABLE_CAPTION.match(text) and style.startswith("caption"):
            continue

        if level == 1:
            cur = Section(title=text.strip(" .:"), kind=classify_heading(text))
            paper.sections.append(cur)
            sub = None
        elif level >= 2 and cur is not None:
            sub = Section(title=text.strip(" .:"), kind=cur.kind)
            cur.subsections.append(sub)
        elif level >= 2:
            cur = Section(title=text.strip(" .:"), kind=classify_heading(text))
            paper.sections.append(cur)
        elif cur is None:
            front.append(text)
        else:
            (sub or cur).paragraphs.append(text)

    paper.title = " ".join(title_paras).strip()
    if core is not None:
        dc = {"dc": "http://purl.org/dc/elements/1.1/"}
        if not paper.title:
            t = core.findtext("dc:title", default="", namespaces=dc).strip()
            paper.title = t if len(t) > 8 else ""
    if not paper.title and front and len(front[0].split()) <= 40:
        paper.title = front.pop(0)        # an unstyled first line is the title
    if not paper.title:
        paper.title = path.stem.replace("_", " ")

    for s in list(paper.sections):
        if s.kind == "abstract":
            paper.abstract = " ".join(s.paragraphs)
            paper.sections.remove(s)
    if front:
        long = [t for t in front if len(t.split()) >= 25]
        if long and not paper.abstract and paper.sections:
            paper.abstract = long[0] if len(long) == 1 else ""
            long = long[1:] if paper.abstract else long
        if long:
            paper.sections.insert(0, Section(title="Introduction" if paper.sections else "Text",
                                             kind="introduction" if paper.sections else "other",
                                             paragraphs=long))
    paper.figures = sorted(figures.values(),
                           key=lambda f: (f.supplementary, int(re.sub(r"\D", "", f.label) or 0)))
    if not paper.sections:
        paper.warnings.append("No headings or text were found in this Word file.")
    return paper
