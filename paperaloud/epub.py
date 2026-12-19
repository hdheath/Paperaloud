"""Write the paper as an EPUB: one chapter per section, figures with their pictures.

An EPUB opens in any e-book or read-aloud app (Apple Books, Voice Dream,
Speechify, ElevenReader, Kindle via Send-to-Kindle ...), which keeps playing with
the phone locked - something the browser reader page cannot do. The text is the
same cleaned text as the listening script, but written for the eye (3′ stays 3′);
the read-aloud app does its own pronunciation.
"""
from __future__ import annotations

import base64
import re
import uuid
import zipfile
from datetime import datetime, timezone
from html import escape as _escape
from pathlib import Path

from .model import Paper
from .render import RenderOptions, build_script



def escape(text: str) -> str:
    """HTML-escape, and drop characters that XML does not allow at all."""
    return _escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", text))


_CSS = """body{font-family:serif;line-height:1.5;margin:1em}
h1{font-size:1.4em;line-height:1.25}h2{font-size:1.2em;margin-top:1.5em}h3{font-size:1.05em}
p{margin:0 0 .8em;text-align:left}.meta{color:#555;font-size:.9em}
figure{margin:1.2em 0;padding:.6em;border:1px solid #ccc}figure img{max-width:100%}
figcaption{font-size:.92em}.note{border-left:3px solid #999;padding-left:.8em;font-style:italic}
"""

_XHTML = ('<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
          '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" '
          'lang="en" xml:lang="en">\n<head><meta charset="utf-8"/><title>{title}</title>'
          '<link rel="stylesheet" type="text/css" href="style.css"/></head>\n<body>\n{body}\n</body>\n</html>\n')


def _chapters(paper: Paper, opts: RenderOptions) -> list[dict]:
    """Group the script's blocks into chapters at each top-level heading."""
    display = RenderOptions(**{**opts.__dict__, "speech": False})
    chapters = [{"title": "Start", "blocks": []}]
    for b in build_script(paper, display).blocks:
        if b.kind == "heading":
            chapters.append({"title": b.text, "blocks": []})
        chapters[-1]["blocks"].append(b)
    return [c for c in chapters if c["blocks"]]


def to_epub(paper: Paper, path: str | Path, opts: RenderOptions | None = None,
            pdf_path: str | None = None, images: bool = True) -> Path:
    """Write ``paper`` to ``path`` as an EPUB 3 file and return the path."""
    from .player import figure_jpeg
    opts = opts or RenderOptions()
    path = Path(path)
    figs = {f.label: f for f in paper.figures}
    title = paper.title or path.stem
    book_id = "urn:uuid:" + str(uuid.uuid5(uuid.NAMESPACE_URL, (paper.doi or title) + "|paperaloud"))
    files: list[tuple[str, bytes, str]] = []      # (name, data, media type)
    nav, spine = [], []
    n_img = 0
    for ci, ch in enumerate(_chapters(paper, opts)):
        out = []
        for b in ch["blocks"]:
            text = escape(b.text)
            if b.kind == "title":
                out.append(f"<h1>{text}</h1>")
            elif b.kind == "meta":
                out.append(f'<p class="meta">{text}</p>')
            elif b.kind == "heading":
                out.append(f"<h2>{text}</h2>")
            elif b.kind == "subheading":
                out.append(f"<h3>{text}</h3>")
            elif b.kind == "figure":
                label, _, rest = b.text.partition(". ")
                img = ""
                if images and pdf_path and label in figs:
                    data = figure_jpeg(pdf_path, figs[label])
                    if data:
                        n_img += 1
                        name = f"fig{n_img}.jpg"
                        files.append((name, base64.b64decode(data), "image/jpeg"))
                        img = f'<img src="{name}" alt="{escape(label)}"/>'
                out.append(f"<figure>{img}<figcaption><b>{escape(label)}.</b> {escape(rest)}</figcaption></figure>")
            elif b.kind == "note":
                out.append(f'<p class="note"><b>{escape(opts.note_label)}:</b> {text}</p>')
            else:
                out.append(f"<p>{text}</p>")
        name = f"ch{ci:02d}.xhtml"
        ctitle = title if ci == 0 and ch["title"] == "Start" else ch["title"]
        files.append((name, _XHTML.format(title=escape(ctitle), body="\n".join(out)).encode("utf-8"),
                      "application/xhtml+xml"))
        nav.append((name, "Title and abstract" if ch["title"] == "Start" else ch["title"]))
        spine.append(name)

    nav_body = ('<nav epub:type="toc" id="toc"><h1>Contents</h1><ol>'
                + "".join(f'<li><a href="{n}">{escape(t)}</a></li>' for n, t in nav) + "</ol></nav>")
    files.append(("nav.xhtml", _XHTML.format(title="Contents", body=nav_body).encode("utf-8"),
                  "application/xhtml+xml"))
    files.append(("style.css", _CSS.encode("utf-8"), "text/css"))

    def item_id(name: str) -> str:
        return re.sub(r"[^A-Za-z0-9]", "_", name)

    manifest = "\n".join(
        f'    <item id="{item_id(n)}" href="{n}" media-type="{mt}"'
        + (' properties="nav"' if n == "nav.xhtml" else "") + "/>"
        for n, _, mt in files)
    authors = "\n".join(f"    <dc:creator>{escape(a)}</dc:creator>" for a in paper.authors[:12])
    when = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    opf = f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="bookid">{book_id}</dc:identifier>
    <dc:title>{escape(title)}</dc:title>
    <dc:language>en</dc:language>
{authors}
    <dc:source>{escape(paper.doi or '')}</dc:source>
    <dc:description>{escape((paper.abstract or '')[:1500])}</dc:description>
    <meta property="dcterms:modified">{when}</meta>
  </metadata>
  <manifest>
{manifest}
  </manifest>
  <spine>
{chr(10).join(f'    <itemref idref="{item_id(n)}"/>' for n in spine)}
  </spine>
</package>
"""
    container = ('<?xml version="1.0"?>\n<container version="1.0" '
                 'xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n  <rootfiles>\n'
                 '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>\n'
                 '  </rootfiles>\n</container>\n')
    with zipfile.ZipFile(path, "w") as z:
        # The mimetype entry must come first and be stored uncompressed.
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", container, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/content.opf", opf, compress_type=zipfile.ZIP_DEFLATED)
        for name, data, _ in files:
            z.writestr("OEBPS/" + name, data, compress_type=zipfile.ZIP_DEFLATED)
    return path
