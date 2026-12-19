"""Find a paper's PDF in a reference library by a few words, e.g. "ritter 2024".

Zotero stores each attachment as ``storage/<KEY>/<Author et al. - Year - Title>.pdf``,
so the file names alone are enough to search by author, year and title words.
Nothing in the library is opened or changed; only file names are read.
"""
from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path


def default_library() -> Path | None:
    """$PAPERALOUD_LIBRARY, else ~/Zotero/storage if it exists."""
    env = os.environ.get("PAPERALOUD_LIBRARY")
    if env:
        return Path(env).expanduser()
    z = Path.home() / "Zotero" / "storage"
    return z if z.is_dir() else None


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def search(query: str, root: Path | str | None = None, limit: int = 12) -> list[Path]:
    """PDFs under ``root`` whose file name contains every word of ``query``.

    Best matches first: words matched as whole words beat partial ones, then
    shorter names (a more specific hit), then name order.
    """
    root = Path(root).expanduser() if root else default_library()
    if not root or not root.is_dir():
        return []
    words = _fold(query).split()
    if not words:
        return []
    hits = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for fn in filenames:
            if not fn.lower().endswith(".pdf"):
                continue
            name = _fold(fn[:-4])
            if all(w in name for w in words):
                tokens = set(name.split())
                whole = sum(w in tokens for w in words)
                hits.append((-whole, len(name), fn.lower(), Path(dirpath) / fn))
    hits.sort()
    seen, out = set(), []
    for _, _, fn, p in hits:
        if fn not in seen:              # the same paper filed twice
            seen.add(fn)
            out.append(p)
    return out[:limit]


def looks_like_query(source: str) -> bool:
    """True for input that is neither a path nor an identifier: plain words to search for."""
    if os.sep in source or source.lower().endswith((".pdf", ".xml", ".nxml", ".jats", ".docx", ".html", ".htm")):
        return False
    return bool(re.search(r"[A-Za-z]{2,}", source))
