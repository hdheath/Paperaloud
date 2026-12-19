"""Write a shelf page (index.html) linking every reader page in a folder.

One bookmark on your phone then opens the whole reading list. Titles come
from each reader page; authors, journal, year and length come from the
matching .json file when it is there.
"""
from __future__ import annotations

import json
import re
from html import escape, unescape
from pathlib import Path
from urllib.parse import quote

_PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Papers to listen to</title>
<style>
:root{{--bg:#faf8f5;--fg:#1d1b19;--muted:#6b655e;--line:#e3ded6;--accent:#b4521a}}
@media (prefers-color-scheme:dark){{:root{{--bg:#161514;--fg:#ece7e0;--muted:#a39b91;--line:#2e2b28;--accent:#f0a36b}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:17px/1.5 Georgia,serif}}
main{{max-width:720px;margin:0 auto;padding:20px 18px 60px}}
h1{{font-size:1.4rem}}
a.card{{display:block;padding:14px 4px;border-top:1px solid var(--line);color:inherit;text-decoration:none}}
a.card b{{display:block;color:var(--accent);font-weight:600;line-height:1.3}}
a.card span{{display:block;color:var(--muted);font:14px system-ui,sans-serif;margin-top:4px}}
.more{{font:14px system-ui,sans-serif;color:var(--muted);margin:2px 0 12px}}
.more a{{color:var(--muted)}}
</style></head><body><main>
<h1>Papers to listen to</h1>
<p class="more">{count} paper{plural}. Tap one to open its reader page.</p>
{cards}
</main></body></html>
"""


def _info(page: Path) -> dict:
    head = page.read_text(encoding="utf-8", errors="replace")[:4000]
    m = re.search(r"<title>(.*?)</title>", head, re.S)
    info = {"title": unescape(m.group(1)).strip() if m else page.stem, "by": "", "extras": []}
    side = page.with_suffix(".json")
    if side.exists():
        try:
            d = json.loads(side.read_text(encoding="utf-8"))
            authors = d.get("authors") or []
            who = authors[0] + (" et al." if len(authors) > 1 else "") if authors else ""
            where = " ".join(str(x) for x in (d.get("journal"), d.get("year")) if x)
            words = sum(len(" ".join(s.get("paragraphs", [])).split())
                        + sum(len(" ".join(x.get("paragraphs", [])).split()) for x in s.get("subsections", []))
                        for s in d.get("sections", [])
                        if s.get("kind") not in ("references", "methods", "acknowledgments", "supplementary"))
            mins = f"about {max(1, round(words / 150))} min" if words else ""
            info["by"] = " · ".join(x for x in (who, where, mins) if x)
        except (ValueError, OSError):
            pass
    for ext, label in ((".epub", "EPUB"), (".listen.m4a", "audio"), (".podcast.m4a", "podcast audio"),
                       (".listen.txt", "text")):
        f = page.with_name(page.stem + ext)
        if f.exists():
            info["extras"].append((label, f.name))
    return info


def write_index(folder: Path | str) -> Path | None:
    """Create index.html in ``folder``; returns None when there are no reader pages."""
    folder = Path(folder)
    def is_reader(p: Path) -> bool:
        text = p.read_text(encoding="utf-8", errors="replace")
        return "paperaloud reader" in text[:2000] or '<script id="data" type="application/json">' in text
    pages = sorted((p for p in folder.glob("*.html") if p.name != "index.html" and is_reader(p)),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    if not pages:
        return None
    cards = []
    for p in pages:
        i = _info(p)
        extras = " · ".join(f'<a href="{quote(n)}">{escape(l)}</a>' for l, n in i["extras"])
        cards.append(f'<a class="card" href="{quote(p.name)}"><b>{escape(i["title"])}</b>'
                     + (f'<span>{escape(i["by"])}</span>' if i["by"] else "") + "</a>"
                     + (f'<div class="more">Also: {extras}</div>' if extras else ""))
    out = folder / "index.html"
    out.write_text(_PAGE.format(count=len(pages), plural="" if len(pages) == 1 else "s",
                                cards="\n".join(cards)), encoding="utf-8")
    return out
