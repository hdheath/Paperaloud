"""Bibliographic details (DOI, journal, year) from what a PDF itself carries.

Publishers usually record the DOI in the PDF's metadata or print it on the
first page. With a DOI, `fetch.lookup` can fill in the full author list and
`fetch.fetch_jats` can often get the labeled full text.
"""
from __future__ import annotations

import re

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>,;]+)", re.I)
# DOIs for a figure, supplement or dataset rather than the article itself.
_PART_SUFFIX = re.compile(r"\.(?:g|t|s|f)\d{3}$|/(?:fig|supp|table)[-\w]*$|\.(?:sa\d|\d{3})$", re.I)


def clean_doi(doi: str) -> str:
    doi = doi.strip().rstrip(".)]}'\u2019\u201d")
    doi = re.sub(r"(?i)(?:\.pdf|/full|/abstract|/epdf)$", "", doi)
    return doi


def find_doi(meta: dict, first_pages_text: str) -> str:
    """Best guess at the article's DOI, or '' if none is found."""
    for key in ("doi", "DOI", "Doi", "WPS-ARTICLEDOI", "prism:doi"):
        v = meta.get(key)
        if v and DOI_RE.search(str(v)):
            return clean_doi(DOI_RE.search(str(v)).group(1))
    for key in ("Subject", "Keywords", "Title", "Description"):
        v = str(meta.get(key) or "")
        m = DOI_RE.search(v)
        if m:
            return clean_doi(m.group(1))
    # Printed on the page. The article's own DOI is normally the first one shown
    # (in the header); a later one wins only if it is repeated more often.
    cands = [clean_doi(d) for d in DOI_RE.findall(first_pages_text)]
    cands = [d for d in cands if not _PART_SUFFIX.search(d) and len(d) > 8]
    if not cands:
        return ""
    counts: dict[str, int] = {}
    for d in cands:
        counts[d] = counts.get(d, 0) + 1
    best = max(counts, key=lambda d: (counts[d], -cands.index(d)))
    # A shorter DOI that is a prefix of the chosen one is the article's own
    # (the longer one names a figure or supplement).
    for d in counts:
        if best.startswith(d) and 10 < len(d) < len(best):
            best = d
    return best


def journal_and_year(meta: dict, first_page_text: str) -> tuple[str, str]:
    """Journal name and year from PDF metadata such as 'Cell, 144 (2011) 646-674. doi:...'."""
    journal = year = ""
    subject = str(meta.get("Subject") or "")
    m = re.match(r"\s*([A-Z][A-Za-z&:\- ]{2,60}?)\s*,\s*(?:\d+\s*\((?:19|20)\d\d\)|doi|\(?\s*(?:19|20)\d\d)", subject)
    if m:
        journal = m.group(1).strip()
    y = re.search(r"\((19|20)(\d\d)\)", subject) or re.search(r"\b(19|20)(\d\d)\b", subject)
    if y:
        year = y.group(1) + y.group(2)
    doi = find_doi(meta, "")
    if not year and doi:
        n = re.match(r"10\.1038/s\d{5}-0(\d\d)-", doi)        # Nature-family DOIs carry the year
        if n:
            year = "20" + n.group(1)
    if not year:
        m = re.search(r"(?:Published(?:\s+online)?|Accepted|\u00a9|\(c\)|Copyright)[^\n]{0,40}?\b((?:19|20)\d\d)\b",
                      first_page_text)
        if m:
            year = m.group(1)
    return journal, year
