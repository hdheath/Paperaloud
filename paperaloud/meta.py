"""Bibliographic details (DOI, journal, year) from what a PDF itself carries.

Publishers usually record the DOI in the PDF's metadata or print it on the
first page. With a DOI, `fetch.lookup` can fill in the full author list and
`fetch.fetch_jats` can often get the labeled full text.
"""
from __future__ import annotations

import re

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>,;]+)", re.I)
# DOIs for a figure, supplement or dataset rather than the article itself.
_PART_SUFFIX = re.compile(r"\.(?:g|t|s|f)\d{3}$|/(?:fig|supp|table)[-\w]*$|\.sa\d$|"
                          r"^10\.7554/elife\.\d+\.\d{3}$", re.I)


def clean_doi(doi: str) -> str:
    doi = doi.strip()
    if ")" in doi and "(" not in doi.split(")")[0]:
        doi = doi.split(")")[0]           # "...0588)onFebruary11": text glued on after a bracket
    doi = doi.rstrip(".)]}'\u2019\u201d")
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


# DOI prefixes of journals common in molecular biology and genomics. The DOI is the most
# dependable clue a PDF carries about where it was published.
_DOI_JOURNALS = [
    (r"10\.1101/gr\.", "Genome Research"), (r"10\.1101/gad\.", "Genes & Development"),
    (r"10\.1261/rna", "RNA"), (r"10\.(?:1101|64898)/", "bioRxiv"),
    (r"10\.1016/j\.cell\.", "Cell"), (r"10\.1016/j\.molcel\.", "Molecular Cell"),
    (r"10\.1016/j\.cels\.", "Cell Systems"), (r"10\.1016/j\.celrep\.", "Cell Reports"),
    (r"10\.1016/j\.crmeth\.", "Cell Reports Methods"), (r"10\.1016/j\.xgen\.", "Cell Genomics"),
    (r"10\.1016/j\.tcb\.", "Trends in Cell Biology"), (r"10\.1016/j\.tig\.", "Trends in Genetics"),
    (r"10\.1016/j\.tibs\.", "Trends in Biochemical Sciences"), (r"10\.1016/j\.ebiom\.", "eBioMedicine"),
    (r"10\.1016/j\.ccell\.", "Cancer Cell"), (r"10\.1016/j\.ajhg\.", "American Journal of Human Genetics"),
    (r"10\.1038/s41586", "Nature"), (r"10\.1038/nature\d", "Nature"),
    (r"10\.1038/s41467|10\.1038/ncomms", "Nature Communications"), (r"10\.1038/s41592|10\.1038/nmeth", "Nature Methods"),
    (r"10\.1038/s41587|10\.1038/nbt", "Nature Biotechnology"), (r"10\.1038/s41588|10\.1038/ng\.", "Nature Genetics"),
    (r"10\.1038/s41576|10\.1038/nrg", "Nature Reviews Genetics"),
    (r"10\.1038/s41580|10\.1038/nrm", "Nature Reviews Molecular Cell Biology"),
    (r"10\.1038/s41568|10\.1038/nrc", "Nature Reviews Cancer"),
    (r"10\.1038/s41594|10\.1038/nsmb", "Nature Structural & Molecular Biology"),
    (r"10\.1038/s41556|10\.1038/ncb", "Nature Cell Biology"), (r"10\.1038/s41388|10\.1038/onc", "Oncogene"),
    (r"10\.1038/s41598|10\.1038/srep", "Scientific Reports"), (r"10\.1038/s44319", "EMBO Reports"),
    (r"10\.1038/msb|10\.15252/msb", "Molecular Systems Biology"), (r"10\.15252/embj|10\.1038/s44318", "The EMBO Journal"),
    (r"10\.1186/s13059|10\.1186/gb", "Genome Biology"), (r"10\.1186/s12864", "BMC Genomics"),
    (r"10\.1186/s12859", "BMC Bioinformatics"), (r"10\.1093/nargab", "NAR Genomics and Bioinformatics"),
    (r"10\.1093/narcan", "NAR Cancer"), (r"10\.1093/nar/", "Nucleic Acids Research"),
    (r"10\.1093/bioinformatics", "Bioinformatics"), (r"10\.1093/jnci", "Journal of the National Cancer Institute"),
    (r"10\.7554/elife", "eLife"), (r"10\.1371/journal\.pone", "PLOS ONE"),
    (r"10\.1371/journal\.pgen", "PLOS Genetics"), (r"10\.1371/journal\.pcbi", "PLOS Computational Biology"),
    (r"10\.1371/journal\.pbio", "PLOS Biology"), (r"10\.1126/sciadv", "Science Advances"),
    (r"10\.1126/science", "Science"), (r"10\.1073/pnas", "PNAS"),
    (r"10\.1158/2159-8290", "Cancer Discovery"), (r"10\.1158/0008-5472", "Cancer Research"),
    (r"10\.1172/jci", "Journal of Clinical Investigation"), (r"10\.26508/lsa", "Life Science Alliance"),
    (r"10\.1021/acs\.jproteome", "Journal of Proteome Research"), (r"10\.1091/mbc", "Molecular Biology of the Cell"),
    (r"10\.21105/joss", "Journal of Open Source Software"), (r"10\.1080/15476286", "RNA Biology"),
    (r"10\.1145/", "ACM"),
]
_TEXT_JOURNALS = [
    (r"\bGenome Res(?:earch|\.)", "Genome Research"), (r"\bbioRxiv preprint\b", "bioRxiv"),
    (r"\bNucleic Acids Research\b", "Nucleic Acids Research"), (r"\bGenome Biology\b", "Genome Biology"),
    (r"\bMolecular Cell\b", "Molecular Cell"), (r"\bCell Systems\b", "Cell Systems"),
    (r"\bNATURE COMMUNICATIONS\b|\bNature Communications\b", "Nature Communications"),
    (r"\bNature Methods\b", "Nature Methods"), (r"\bProc(?:eedings)?\.? Natl\.? Acad\.? Sci|\bPNAS\b", "PNAS"),
    (r"\beLife\b", "eLife"), (r"\bPLo[Ss] O(?:NE|ne)\b", "PLOS ONE"),
    (r"pnas\.org", "PNAS"), (r"\bSCIENCE ADVANCES\b|\bSci\. Adv\.", "Science Advances"),
    (r"sciencemag\.org|\bscience\.org\b|\bSCIENCE\s+VOL\b", "Science"),
]


def journal_from_doi(doi: str) -> str:
    low = (doi or "").lower()
    for pat, name in _DOI_JOURNALS:
        if re.match(pat, low):
            return name
    return ""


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
    if not journal:
        journal = journal_from_doi(doi or find_doi(meta, first_page_text) or "")
    if not journal:
        for pat, name in _TEXT_JOURNALS:
            if re.search(pat, first_page_text[:6000]):
                journal = name
                break
    if not year:
        m = re.search(r"published\s+online\s+(?:\w+\s+\d{1,2},\s+)?((?:19|20)\d\d)", first_page_text, re.I)
        if m:
            year = m.group(1)
    if not year:
        m = re.match(r"D:((?:19|20)\d\d)", str(meta.get("CreationDate") or ""))
        if m:
            year = m.group(1)             # when the PDF was made: nearly always the publication year
    return journal, year
