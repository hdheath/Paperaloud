"""paperaloud: turn research papers into clean, sectioned text for listening."""
from __future__ import annotations

from pathlib import Path

from .model import Figure, Paper, Section

__version__ = "0.1.0"


def load(source: str, online: bool = False, log=None) -> Paper:
    """Parse a PDF or JATS XML file, or fetch by PMCID / PMID / DOI.

    With online=True and a PDF, the DOI found in the PDF is used to look up the
    full author list, journal and year, and, when the paper is open access, to
    use the publisher's labeled full text (JATS) in place of the PDF's text.
    Figure positions still come from the PDF so figure images stay available.
    """
    log = log or (lambda m: None)
    p = Path(source)
    if p.exists():
        head = p.read_bytes()[:2048].lstrip()
        if p.suffix.lower() == ".pdf" or head.startswith(b"%PDF"):
            from .pdf import parse_pdf
            paper = parse_pdf(str(p))
            return _go_online(paper, log) if online else paper
        if p.suffix.lower() in (".html", ".htm", ".xhtml") or head[:200].lower().startswith(
                (b"<!doctype html", b"<html")):
            from .htmlin import parse_html
            return parse_html(p)
        if p.suffix.lower() == ".docx":
            from .docx import parse_docx
            return parse_docx(p)
        if p.suffix.lower() in (".xml", ".nxml", ".jats") or head.startswith(b"<"):
            from .jats import parse_jats
            return parse_jats(p)
        raise ValueError(f"Unsupported file type: {source} (use a PDF, a Word .docx, a saved .html page or JATS XML)")
    from .fetch import classify_id, fetch_jats
    if classify_id(source):
        from .jats import parse_jats
        xml, _ = fetch_jats(source)
        return parse_jats(xml)
    raise FileNotFoundError(source)


def _go_online(pdf_paper: Paper, log) -> Paper:
    from .fetch import FetchError, fetch_jats, lookup
    from .jats import parse_jats
    if not pdf_paper.doi:
        pdf_paper.warnings.append("Online lookup skipped: no DOI found in the PDF.")
        return pdf_paper
    try:
        rec = lookup(pdf_paper.doi)
    except Exception as e:          # offline, blocked, or the service is down
        pdf_paper.warnings.append(f"Online lookup failed ({e}); used the PDF only.")
        return pdf_paper
    if rec:
        pdf_paper.authors = rec.get("authors") or pdf_paper.authors
        pdf_paper.journal = rec.get("journal") or pdf_paper.journal
        pdf_paper.year = rec.get("year") or pdf_paper.year
        if rec.get("title") and len(rec["title"]) > 10:
            pdf_paper.title = rec["title"]
        log(f"  found {pdf_paper.doi}: {pdf_paper.journal} {pdf_paper.year}")
    is_preprint = pdf_paper.doi.startswith(("10.1101/", "10.64898/"))
    if not (rec.get("pmcid") or is_preprint):
        return pdf_paper
    try:
        xml, where = fetch_jats(rec.get("pmcid") or pdf_paper.doi)
        jats = parse_jats(xml)
    except (FetchError, ValueError, Exception) as e:
        pdf_paper.warnings.append(f"Labeled full text not available ({e}); used the PDF.")
        return pdf_paper
    if len(jats.sections) < 2 or sum(len(s.all_text().split()) for s in jats.sections) < 500:
        pdf_paper.warnings.append("Labeled full text was incomplete; used the PDF.")
        return pdf_paper
    # Keep what only the PDF knows: where each figure is on the page.
    where_fig = {f.label: f for f in pdf_paper.figures}
    for f in jats.figures:
        src = where_fig.get(f.label)
        if src:
            f.page, f.bbox = src.page, src.bbox
    jats.doi = jats.doi or pdf_paper.doi
    jats.authors = jats.authors or pdf_paper.authors
    jats.journal = jats.journal or pdf_paper.journal
    jats.year = jats.year or pdf_paper.year
    jats.source_format = "jats+pdf"
    jats.warnings.append(f"Text taken from the labeled full text ({where}); figure positions from the PDF.")
    log(f"  using labeled full text from {where}")
    return jats


__all__ = ["load", "Paper", "Section", "Figure", "__version__"]
