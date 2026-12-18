"""paperaloud: turn research papers into clean, sectioned text for listening."""
from __future__ import annotations

from pathlib import Path

from .model import Figure, Paper, Section

__version__ = "0.1.0"


def load(source: str) -> Paper:
    """Parse a PDF or JATS XML file, or fetch by PMCID / PMID / DOI."""
    p = Path(source)
    if p.exists():
        head = p.read_bytes()[:2048].lstrip()
        if p.suffix.lower() == ".pdf" or head.startswith(b"%PDF"):
            from .pdf import parse_pdf
            return parse_pdf(str(p))
        if p.suffix.lower() in (".xml", ".nxml", ".jats") or head.startswith(b"<"):
            from .jats import parse_jats
            return parse_jats(p)
        raise ValueError(f"Unsupported file type: {source} (use a PDF or JATS XML)")
    from .fetch import classify_id, fetch_jats
    if classify_id(source):
        from .jats import parse_jats
        xml, _ = fetch_jats(source)
        return parse_jats(xml)
    raise FileNotFoundError(source)


__all__ = ["load", "Paper", "Section", "Figure", "__version__"]
