"""Write a podcast feed (RSS) for a folder of audio files made with --audio.

A podcast app can subscribe to the feed once the folder is served over the web
(any static host, a home server, or a shared cloud folder with direct links).
The feed lists every .m4a / .mp3 / .wav in the folder. Titles and descriptions
come from the matching .json file that paperaloud writes next to each paper.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape

_TYPES = {".m4a": "audio/mp4", ".mp3": "audio/mpeg", ".wav": "audio/wav"}


def _meta(audio: Path) -> dict:
    """Title and summary for an audio file, from the paper's .json if it is there."""
    stem = re.sub(r"\.(?:listen|podcast)$", "", audio.stem)
    kind = "Discussion" if audio.stem.endswith(".podcast") else "Full text"
    info = {"title": stem.replace("_", " "), "summary": "", "kind": kind}
    if stem == "digest":
        info = {"title": "Paper briefing", "summary": "Titles and abstracts of the papers in this folder.",
                "kind": "Briefing"}
    j = audio.with_name(stem + ".json")
    if j.exists():
        try:
            d = json.loads(j.read_text(encoding="utf-8"))
            info["title"] = d.get("title") or info["title"]
            who = (d.get("authors") or [""])[0]
            where = " ".join(str(x) for x in (d.get("journal"), d.get("year")) if x)
            lead = ", ".join(x for x in (f"{who} et al." if who and len(d.get("authors") or []) > 1 else who,
                                         where) if x)
            info["summary"] = (lead.rstrip(".") + ". " if lead else "") + (d.get("abstract") or "")
        except (ValueError, OSError):
            pass
    return info


def write_feed(folder: Path | str, base_url: str, title: str = "Papers, read aloud") -> Path:
    """Create ``feed.xml`` in ``folder``; ``base_url`` is where the folder will be served from."""
    folder = Path(folder)
    base = base_url.rstrip("/") + "/"
    files = sorted((f for f in folder.iterdir() if f.suffix.lower() in _TYPES),
                   key=lambda f: f.stat().st_mtime, reverse=True)
    items = []
    for f in files:
        m = _meta(f)
        when = format_datetime(datetime.fromtimestamp(f.stat().st_mtime, tz=timezone.utc))
        url = base + quote(f.name)
        items.append(
            "    <item>\n"
            f"      <title>{escape(m['title'])} ({m['kind'].lower()})</title>\n"
            f"      <description>{escape(m['summary'][:3000])}</description>\n"
            f"      <enclosure url=\"{escape(url)}\" length=\"{f.stat().st_size}\" "
            f"type=\"{_TYPES[f.suffix.lower()]}\"/>\n"
            f"      <guid isPermaLink=\"false\">{escape(f.name)}</guid>\n"
            f"      <pubDate>{when}</pubDate>\n"
            "    </item>")
    xml = ("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
           "<rss version=\"2.0\" xmlns:itunes=\"http://www.itunes.com/dtds/podcast-1.0.dtd\">\n"
           "  <channel>\n"
           f"    <title>{escape(title)}</title>\n"
           f"    <link>{escape(base)}</link>\n"
           "    <description>Research papers turned into audio with paperaloud.</description>\n"
           "    <language>en</language>\n"
           "    <itunes:block>Yes</itunes:block>\n"
           + "\n".join(items) + ("\n" if items else "") +
           "  </channel>\n</rss>\n")
    out = folder / "feed.xml"
    out.write_text(xml, encoding="utf-8")
    return out
