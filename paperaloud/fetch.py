"""Fetch JATS full text (the best input) by PMCID, PMID, or DOI.

Sources, in order:
* bioRxiv / medRxiv DOIs (10.1101/...) -> the preprint server's JATS XML
* anything else -> Europe PMC open-access full text, then NCBI PMC efetch

Only open-access articles have full text available this way. For anything
else, use the PDF.
"""
from __future__ import annotations

import re

import requests

UA = {"User-Agent": "paperaloud/0.1 (research paper reader; https://github.com/hdheath/paperaloud)"}
TIMEOUT = 40


class FetchError(RuntimeError):
    pass


def classify_id(s: str) -> tuple[str, str] | None:
    s = s.strip()
    m = re.fullmatch(r"(?i)(?:pmcid:\s*)?(PMC\d+)", s)
    if m:
        return "pmcid", m.group(1).upper()
    m = re.fullmatch(r"(?i)(?:pmid:\s*)(\d{5,9})", s) or re.fullmatch(r"(\d{6,9})", s)
    if m:
        return "pmid", m.group(1)
    m = re.search(r"(10\.\d{4,9}/[^\s?#]+)", s)
    if m and (s.lower().startswith(("10.", "doi:", "https://doi.org", "http://doi.org",
                                    "https://www.biorxiv.org", "https://www.medrxiv.org"))):
        doi = m.group(1)
        doi = re.sub(r"(v\d+)?(\.full(\.pdf)?|\.abstract)?$", "", doi) if "10.1101/" in doi else doi
        return "doi", doi.rstrip(".")
    return None


def _get(url, **kw) -> requests.Response:
    r = requests.get(url, headers=UA, timeout=TIMEOUT, **kw)
    if r.status_code != 200:
        raise FetchError(f"{url} returned HTTP {r.status_code}")
    return r


def _europepmc_search(query: str) -> dict | None:
    r = _get("https://www.ebi.ac.uk/europepmc/webservices/rest/search",
             params={"query": query, "format": "json", "resultType": "core", "pageSize": 1})
    hits = r.json().get("resultList", {}).get("result", [])
    return hits[0] if hits else None


def pmcid_to_jats(pmcid: str) -> bytes:
    errors = []
    try:
        r = _get(f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML")
        if b"<body" in r.content:
            return r.content
        errors.append("Europe PMC: no body text")
    except Exception as e:
        errors.append(f"Europe PMC: {e}")
    try:
        r = _get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
                 params={"db": "pmc", "id": pmcid.replace("PMC", ""), "rettype": "xml"})
        if b"<body" in r.content:
            return r.content
        errors.append("NCBI: full text not available for download (publisher restriction?)")
    except Exception as e:
        errors.append(f"NCBI: {e}")
    raise FetchError(f"No open full text for {pmcid}. " + "; ".join(errors))


def biorxiv_jats(doi: str) -> bytes:
    for server in ("biorxiv", "medrxiv"):
        try:
            data = _get(f"https://api.biorxiv.org/details/{server}/{doi}").json()
        except Exception:
            continue
        coll = data.get("collection") or []
        if coll:
            url = coll[-1].get("jatsxml")
            if url:
                return _get(url).content
    raise FetchError(f"bioRxiv/medRxiv has no JATS XML for {doi}")


def fetch_jats(identifier: str) -> tuple[bytes, str]:
    """Return (xml bytes, description) for a PMCID, PMID or DOI."""
    kind = classify_id(identifier)
    if not kind:
        raise FetchError(f"Not a PMCID, PMID or DOI: {identifier}")
    k, v = kind
    if k == "pmcid":
        return pmcid_to_jats(v), v
    if k == "doi" and v.startswith("10.1101/"):
        try:
            return biorxiv_jats(v), f"bioRxiv {v}"
        except FetchError:
            pass   # published version may be in PMC
    q = f'EXT_ID:{v} AND SRC:MED' if k == "pmid" else f'DOI:"{v}"'
    hit = _europepmc_search(q)
    if not hit:
        raise FetchError(f"Europe PMC has no record for {identifier}")
    pmcid = hit.get("pmcid")
    if not pmcid:
        raise FetchError(f"{identifier} is not open access in PubMed Central; use the PDF instead.")
    return pmcid_to_jats(pmcid), pmcid


def lookup(doi: str) -> dict:
    """Bibliographic record for a DOI from Europe PMC (authors, journal, year, PMCID).

    Returns {} when the DOI is unknown there. Raises FetchError on network trouble.
    """
    try:
        hit = _europepmc_search(f'DOI:"{doi}"')
    except requests.RequestException as e:
        raise FetchError(str(e)) from e
    if not hit:
        return {}
    authors = []
    for a in (hit.get("authorList") or {}).get("author", []) or []:
        name = " ".join(x for x in (a.get("firstName"), a.get("lastName")) if x) or a.get("fullName") \
            or a.get("collectiveName")
        if name:
            authors.append(name)
    journal = ((hit.get("journalInfo") or {}).get("journal") or {}).get("title", "") or \
        (hit.get("bookOrReportDetails") or {}).get("publisher", "")
    return {
        "title": (hit.get("title") or "").rstrip("."),
        "authors": authors,
        "journal": journal,
        "year": str(hit.get("pubYear") or (hit.get("journalInfo") or {}).get("yearOfPublication") or ""),
        "pmcid": hit.get("pmcid", ""),
        "open_access": hit.get("isOpenAccess") == "Y",
        "source": hit.get("source", ""),
    }
