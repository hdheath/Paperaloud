"""Read a saved web page of an article (.html): a journal's full-text page, a PubMed
Central or arXiv HTML page, or a snapshot kept by a reference manager.

Web pages are far easier than PDFs (headings and paragraphs are marked), but every
site wraps the article in its own menus and side panels. This reader takes the
page's main container, walks it in order, and keeps headings, paragraphs and
figure captions; navigation, reference lists, link panels and scripts are left out.
It is a general reader, not one tuned per publisher, so check --outline.
"""
from __future__ import annotations

import re
from pathlib import Path

from lxml import html as lxml_html

from .model import Figure, Paper, Section, classify_heading

_SKIP_TAGS = {"script", "style", "noscript", "nav", "aside", "footer", "form", "button", "svg", "select",
              "iframe", "template", "table", "math", "dialog", "input", "textarea", "label", "menu"}
_SKIP_CLASS = re.compile(
    r"(?:^|[\s_-])(?:nav|navbar|menu|sidebar|side-bar|toolbar|cookie|banner|footer|breadcrumb|share|social|"
    r"metrics|related|recommend|citedby|cited-by|toc|outline|pagination|advert|ads?|popup|modal|"
    r"tooltip|dropdown|skip|visually-hidden|sr-only|screen-reader|ltx_bibliography|ref-list|references|"
    r"bibliography|author-notes|affiliations?|keywords?|ltx_note|ltx_pubnotes|ltx_pubnote|ltx_role_footnote|ltx_tag|footnote)(?:$|[\s_-])", re.I)
_JUNK_TITLES = re.compile(
    r"^(?:similar articles|cited by.*|publication types|mesh terms|substances|related information|"
    r"linkout.*|full text links?|actions|page navigation|outline|figures?\s*\(\d+\)|tables?\s*\(\d+\)|"
    r"extras?\s*\(\d+\)|keywords?|research topic.*|instructions for reporting errors|reading assistant|"
    r"recommended articles|article metrics|share|download.*|permissions?|rights and permissions|"
    r"about this article|cite this article|associated data|supplementary materials?|footnotes?|"
    r"publisher.s note|links?|save|more|tools|metrics|comments?|subjects?|access this article|"
    r"grants? and funding|full text sources|other literature sources|medical|miscellaneous)$", re.I)
_BLOCK = {"p", "div", "section", "article", "ul", "ol", "table", "figure", "h1", "h2", "h3", "h4", "h5", "h6",
          "blockquote", "dl", "main", "header", "li"}
_CAPTION = re.compile(r"^\s*(Supplement(?:ary|al)\s+|Extended Data\s+)?(?:Figure|Fig\.?)\s*(S?\d+[A-Za-z]?)\s*[.:|]?\s*(.*)$",
                      re.I | re.S)


def _clean(text: str) -> str:
    text = text.replace("\u00a0", " ")
    return re.sub(r"\s+", " ", text).strip()


def _is_citation(el) -> bool:
    """A link or superscript that only points at the reference list."""
    text = _clean(el.text_content())
    if el.tag == "sup":
        return bool(re.fullmatch(r"[\[\(]?\d{1,3}(?:\s*[,\u2013\u2012-]\s*\d{1,3})*[\]\)]?", text))
    if el.tag == "a":
        href = (el.get("href") or "")
        cls = (el.get("class") or "") + " " + (el.get("data-test") or "")
        points = re.search(r"#(?:bib|ref|cite|cr|b\d|r\d|ltx_bib|core-collateral-b)", href, re.I) or \
            re.search(r"bibr|citation|ref-link|ltx_ref", cls, re.I)
        return bool(points and re.fullmatch(r"[\[\(]?\d{1,3}(?:\s*[,\u2013-]\s*\d{1,3})*[\]\)]?", text))
    return False


def _text(el) -> str:
    """Visible text of a block, without citation markers."""
    out: list[str] = []

    def rec(node):
        if not isinstance(node.tag, str):
            return
        if node.tag in _SKIP_TAGS and node.tag != "table" or _is_citation(node) or \
                (node is not el and _skipped(node)):
            if node is not el and node.tail:
                out.append(node.tail)
            if _is_citation(node):
                out.insert(len(out) - (1 if node.tail and node is not el else 0), "\u2063")
            return
        if node.text:
            out.append(node.text)
        for child in node:
            rec(child)
        if node is not el and node.tag in _BLOCK | {"br"}:
            out.append(" ")               # words in neighbouring blocks must not run together
        if node is not el and node.tail:
            out.append(node.tail)

    rec(el)
    return _clean("".join(out))


def _skipped(el) -> bool:
    if el.tag in _SKIP_TAGS:
        return True
    marks = " ".join(filter(None, (el.get("class"), el.get("id"), el.get("role"))))
    if el.get("aria-hidden") == "true" or el.get("hidden") is not None:
        return True
    return bool(marks and el.tag not in ("body", "main", "article") and _SKIP_CLASS.search(marks)) or \
        el.get("role") in ("navigation", "banner", "complementary", "contentinfo", "search", "dialog")


def _meta(doc, *names) -> list[str]:
    out = []
    for n in names:
        for m in doc.xpath(f"//meta[translate(@name,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')='{n}']"):
            v = _clean(m.get("content") or "")
            if v:
                out.append(v)
    return out


def _page_authors(doc) -> list[str]:
    """Author names from the page itself, when the citation meta tags are missing."""
    def tidy(t):
        t = re.sub(r"\s+", " ", re.sub(r"[*\u2020\u2021\u00a7#\d]+", " ", t)).strip(" ,;")
        return t if 1 < len(t.split()) <= 6 and not re.search(r"@|\b(?:University|Institute|Department)\b", t) else ""

    # ScienceDirect and others: one element per author with given name and surname inside
    names = []
    for sur in doc.xpath("//*[contains(concat(' ', normalize-space(@class), ' '), ' surname ')]"):
        box = sur.getparent()
        given = box.xpath(".//*[contains(@class, 'given-name')]") if box is not None else []
        name = tidy(((given[0].text_content() + " ") if given else "") + sur.text_content())
        if name and name not in names:
            names.append(name)
    if names:
        return names
    # arXiv (LaTeXML): one span with the names separated by commas
    for el in doc.xpath("//*[contains(@class, 'ltx_personname')]"):
        for sup in el.xpath(".//sup"):
            sup.text = " "
        for part in re.split(r",|\band\b|\n", el.text_content()):
            name = tidy(part)
            if name and name not in names:
                names.append(name)
    return names


def parse_html(path: str | Path) -> Paper:
    data = Path(path).read_bytes()
    doc = lxml_html.fromstring(data)
    paper = Paper(source_format="html")

    title = _meta(doc, "citation_title", "dc.title")
    paper.title = title[0] if title else ""
    authors = _meta(doc, "citation_author")
    if not authors:
        joined = _meta(doc, "citation_authors")
        authors = [a.strip() for a in joined[0].split(";") if a.strip()] if joined else []
    if not authors:
        authors = _page_authors(doc)
    # "Rivera, Ana" -> "Ana Rivera", so the byline reads naturally aloud
    paper.authors = [" ".join(reversed([x.strip() for x in a.split(",", 1)])) if a.count(",") == 1 else a
                     for a in authors]
    paper.journal = (_meta(doc, "citation_journal_title") or [""])[0]
    paper.doi = (_meta(doc, "citation_doi", "dc.identifier") or [""])[0].replace("doi:", "").strip()
    if not paper.doi.startswith("10."):
        paper.doi = ""
    date = (_meta(doc, "citation_publication_date", "citation_date", "citation_online_date", "dc.date") or [""])[0]
    m = re.search(r"(?:19|20)\d\d", date)
    paper.year = m.group(0) if m else ""

    # The container with the most paragraph text is the article.
    cands = doc.xpath("//article|//main|//*[@role='main']|//*[@id='main-content']|//body")
    def weight(c):
        return sum(len((p.text_content() or "").split()) for p in c.iter("p", "div") if p.tag == "p" or not len(p))
    root = max(cands, key=weight) if cands else doc
    for c in cands:                      # prefer the tightest container that still holds most of the text
        if c is not root and root in list(c.iterancestors()):
            continue
        if c is not root and c in list(root.iterdescendants()) and weight(c) >= 0.8 * weight(root):
            root = c

    figures: dict[str, Figure] = {}
    front: list[str] = []
    cur: Section | None = None
    sub: Section | None = None
    seen_text: set[str] = set()

    def add_figure(text: str) -> bool:
        m = _CAPTION.match(text)
        if not m or len(text.split()) < 3:
            return False
        num = m.group(2).upper()
        pre = (m.group(1) or "").lower()
        key = ("Extended Data Figure " + num if pre.startswith("extended")
               else "Figure " + (num if not pre or num.startswith("S") else "S" + num))
        legend = m.group(3).strip()
        if key not in figures or len(legend) > len(figures[key].caption):
            first = re.split(r"(?<=[a-z0-9)])\.\s", legend, maxsplit=1)[0]
            figures[key] = Figure(label=key, caption=legend, title=first if len(first) < 200 else "")
        return True

    def add_para(text: str) -> None:
        nonlocal cur, sub
        if len(text) < 2 or text in seen_text:
            return
        seen_text.add(text)
        if cur is None:
            front.append(text)
        else:
            (sub or cur).paragraphs.append(text)

    def walk(el):
        nonlocal cur, sub
        if not isinstance(el.tag, str) or _skipped(el):
            return
        tag = el.tag
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            text = _text(el).strip(" .:")
            text = re.sub(r"^(?:[IVX]{1,4}(?:-[A-Z])?|\d+(?:\.\d+)*)\.?\s+(?=[A-Z])", "", text)   # "III-A Method"
            if not text:
                return
            if tag == "h1":
                if not paper.title:
                    paper.title = re.sub(r"^(?:Article|Review|Resource|Report)(?=[A-Z])", "", text)
                return
            if tag == "h2" or cur is None:
                cur = Section(title=text, kind=classify_heading(text))
                paper.sections.append(cur)
                sub = None
            else:
                sub = Section(title=text, kind=cur.kind)
                cur.subsections.append(sub)
            return
        if tag == "figure" or (tag in ("div", "span") and re.search(r"\bcaption\b|ltx_caption", el.get("class") or "")):
            caps = el.xpath(".//figcaption") or \
                el.xpath(".//*[contains(concat(' ', normalize-space(@class), ' '), ' caption ') or "
                         "contains(@class, 'captions') or contains(@class, 'ltx_caption')]") or [el]
            text = _text(caps[0])
            m = re.search(r"(?:Supplement(?:ary|al)\s+|Extended Data\s+)?(?:Figure|Fig\.)\s*S?\d", text)
            if m and m.start() > 0 and tag == "figure":
                text = text[m.start():]          # "Download high-res image ... Figure 1. ..."
            if not add_figure(text) and tag != "figure":
                add_para(text)
            return
        if tag == "figcaption":
            add_figure(_text(el))
            return
        if tag in ("p", "li", "blockquote", "dd"):
            if tag == "li" and el.xpath(".//p|.//ul|.//ol"):
                for child in el:
                    walk(child)
                return
            text = _text(el)
            if text and not add_figure(text) if _CAPTION.match(text) and len(text.split()) > 12 else text:
                if not (_CAPTION.match(text) and len(text.split()) > 12):
                    add_para(text)
            return
        if tag in ("div", "section", "span") and not any(c.tag in _BLOCK for c in el.iterdescendants()
                                                         if isinstance(c.tag, str)):
            text = _text(el)
            if len(text.split()) >= 12:          # a paragraph marked up as a bare <div>
                if not (_CAPTION.match(text) and add_figure(text)):
                    add_para(text)
            return
        for child in el:
            walk(child)

    walk(root)

    if not paper.title:
        paper.title = _clean(doc.findtext(".//title") or "") or Path(path).stem
    paper.title = re.sub(r"\s+[-|\u2013]\s+(?:PubMed|PMC|ScienceDirect|Nature|bioRxiv|arXiv).*$", "", paper.title)

    kept = []
    for s in paper.sections:
        s.subsections = [x for x in s.subsections if x.paragraphs and not _JUNK_TITLES.match(x.title)]
        if _JUNK_TITLES.match(s.title) or not (s.paragraphs or s.subsections):
            continue
        if paper.journal and s.title.lower() == paper.journal.lower():
            continue                      # the journal's name set as a heading
        if s.kind == "abstract" and not paper.abstract:
            paper.abstract = " ".join(s.paragraphs)
            continue
        if s.kind == "references":
            continue                      # reference lists are not read; keeping them out avoids link debris
        kept.append(s)
    paper.sections = kept
    long = [t for t in front if len(t.split()) >= 30]
    if long and not paper.abstract:
        paper.abstract = long.pop(0)
    if long and paper.sections and paper.sections[0].kind != "introduction":
        paper.sections.insert(0, Section(title="Introduction", kind="introduction", paragraphs=long))
    elif long and not paper.sections:
        paper.sections.append(Section(title="Text", kind="other", paragraphs=long))
    paper.figures = sorted(figures.values(),
                           key=lambda f: (f.supplementary, int(re.sub(r"\D", "", f.label) or 0)))
    if not paper.sections:
        paper.warnings.append("No article text was found on this page (it may hold only the abstract, "
                              "or load its text with scripts).")
    return paper
