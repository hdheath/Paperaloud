"""Heuristic parser for research-paper PDFs.

PDFs have no real structure, only positioned characters, so this module
rebuilds it in stages:

1. Words with font name and size are extracted from each page.
2. Column gutters are found per page, so two- and three-column layouts are
   read column by column. Lines that cross a gutter (titles, wide captions)
   are kept as full-width lines and split the page into bands.
3. Running headers, footers and page numbers are dropped.
4. Lines are classified as headings, figure captions, body text, or small
   in-figure / table text (dropped).
5. Body lines are joined into paragraphs, with hyphenation repaired.

JATS XML is always more accurate. Use this when only a PDF is available.
"""
from __future__ import annotations

import re
import statistics
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import logging
import os

import pdfplumber
from pdfplumber.utils import extract_words as _pdf_extract_words

logging.getLogger("pdfminer").setLevel(logging.ERROR)

from .layout import xy_order
from .meta import find_doi, journal_and_year
from .model import Figure, Paper, Section, classify_heading

_DEBUG = False
X_TOL = 1.0          # word gap tolerance; the default (3) glues words together in many PDFs

CAPTION_RE = re.compile(
    r"^(?:Supplementa(?:ry|l)\s+|Extended\s+Data\s+|Appendix\s+)?(?:Figure|Fig\.?|FIGURE|FIG\.?)\s*"
    r"(S?\d{1,2})(?:\s*[.:|]|\s+(?=[A-Z(0-9\u03b1-\u03c9])|\s*$)"
)
# "Box 1 | Clocking mRNA turnover", "Box 2. Promoter dominance" (review journals)
BOX_RE = re.compile(r"^(?:Box|BOX)\s+(\d{1,2})\s*(?:[|.:]\s*(?=\S)|$)")
TABLE_RE = re.compile(r"^(?:Supplementary\s+)?(?:Table|TABLE)\s+S?\d+\b")
NUMBERED_HEADING_RE = re.compile(r"^(?:\d{1,2}(?:\.\d{1,2}){0,2}\.?|[IVX]{1,4}\.)\s+[A-Z]")
DOI_LINE_RE = re.compile(r"^(?:DOI|doi|https?://)\S*[:\s]*\S*$")
BOILERPLATE_RE = re.compile(
    r"open access|research article|submit your next manuscript|check for updates|"
    r"creative commons|this article is licensed|reprints and permissions|"
    r"continued on next page|figure supplement is available|downloaded from|"
    r"these authors contributed|contributed equally to this|there are amendments to this paper|"
    r"a correction to this article|^\W*corresponding authors?\b|^\W*present address|"
    r"^received:|^accepted:|^published:|^published online|^received \d|^accepted \d|^editor:|^copyright|^citation:|^competing interests:$|"
    r"access the most recent version|published by cold spring harbor|issn \d{4}-|"
    r"email alerting|this article cites \d+ articles|^©|^\(c\) \d{4}|all rights reserved|"
    r"originally published online|terms of service|permissions\s*$|view the article online|"
    r"^(?:reviews?|articles?|research|perspectives?|resource|letters?|reports?|analysis|primer|"
    r"feature|opinion|commentary|editorial|news\s*&\s*views|brief communication|leading edge|"
    r"open|open access|progress|minireview|mini-review|review article|research paper|original article|"
    r"short report|technical report|methodology|software|correspondence)$|"
    r"biorxiv preprint|not certified by peer review|no reuse allowed|"
    r"\b(?:19|20)\d\d\b.{0,12}\b(?:elsevier|inc\.?|ltd\.?|press|society|association)\b|^https?://",
    re.I)
BOLD_RE = re.compile(r"bold|black|heavy|semibold|demi|-b$|\.b$|,b$|medi|cmbx|cmb\d", re.I)

MAJOR_WORDS = (
    "abstract", "summary", "introduction", "background", "results", "discussion",
    "references and notes", "reference", "highlights", "key points", "research in context",
    "abbreviations", "declarations", "declaration of competing interest", "declaration of interests",
    "urls", "web resources", "accession codes", "additional files", "additional file", "quantification and statistical analysis",
    "experimental model and subject details", "experimental model and study participant details",
    "key resources table", "data access", "accession numbers", "data deposition", "material and methods", "materials & methods",
    "methods summary", "online content", "supplemental information", "supplementary materials",
    "supplementary material", "conflict of interest", "conflicts of interest", "author information",
    "additional information", "reporting summary", "data and code availability", "data and materials availability",
    "acknowledgment", "acknowledgement", "contributions", "ethics declarations", "star★methods", "star ★ methods",
    "conclusion", "conclusions", "methods", "materials and methods", "references",
    "acknowledgments", "acknowledgements", "experimental procedures", "star methods",
    "supplementary", "supporting information", "author contributions", "funding",
    "results and discussion", "method details", "online methods", "bibliography",
    "literature cited", "competing interests", "declaration of interests",
    "data availability", "code availability", "significance", "highlights",
    "specific aims", "research strategy", "keywords", "figure legends", "figure captions",
    "supplementary figure legends", "supplementary information", "abbreviations",
    "background & summary", "background and summary", "data records", "technical validation",
    "usage notes", "data description", "implementation", "availability and implementation",
    "main", "main text", "limitations of the study", "resource availability",
    "elife digest", "digest", "author summary", "significance statement", "editor's summary",
    "plain language summary", "lay summary", "in brief", "graphical abstract",
)


@dataclass
class Line:
    page: int
    top: float
    bottom: float
    x0: float
    x1: float
    words: list = field(default_factory=list)
    size: float = 0.0
    font: str = ""
    bold: bool = False          # whole line bold
    bold_prefix: str = ""       # run-in bold heading at line start, if any
    col: int = -1               # -1 = full width
    fig: float = 0.0            # fraction of words inside a drawing
    run: int = 1                # length of the same-style run this line belongs to
    color: str = ""             # text colour, if the whole line shares one
    kind: str = "body"

    @property
    def text(self) -> str:
        return " ".join(w["text"] for w in self.words)

    @property
    def height(self) -> float:
        return self.bottom - self.top


def _color_key(c) -> str:
    """A comparable name for a PDF colour value (grey, RGB or CMYK)."""
    if c is None:
        return "k"
    try:
        vals = [round(float(v), 1) for v in (c if isinstance(c, (list, tuple)) else [c])]
    except (TypeError, ValueError):
        return "k"
    if vals in ([0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0, 1.0]):
        return "k"
    return ",".join(str(v) for v in vals)


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("\u02b9", "\u2032").replace("\u00b4", "\u2032")    # prime look-alikes
    s = s.replace("\u2010", "-").replace("\u2011", "-")              # typographic hyphens
    if "\x00" in s:
        # PDFs exported from Google Docs lose the "tt" ligature to a NUL: "be\x00er", "pa\x00ern".
        s = re.sub(r"(?<=[A-Za-z])\x00(?=[A-Za-z])", "tt", s)
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", s)      # other control characters
    # A soft hyphen that made it into the PDF is a printed hyphen: some journals (Nature Reviews)
    # set every hyphen that way, "RNA\u00adbinding" included. Line-end ones are rejoined later.
    return s.replace("\u00ad", "-")


def _is_bold(font: str) -> bool:
    name = font.split("+", 1)[-1]
    return bool(BOLD_RE.search(name))


def _make_line(page_no, words) -> Line:
    words = sorted(words, key=lambda w: w["x0"])
    sizes = [round(w["size"], 1) for w in words for _ in range(max(1, len(w["text"])))]
    fonts = Counter()
    for w in words:
        fonts[w["fontname"]] += len(w["text"])
    ln = Line(page=page_no, top=min(w["top"] for w in words), bottom=max(w["bottom"] for w in words),
              x0=words[0]["x0"], x1=max(w["x1"] for w in words), words=words)
    ln.size = Counter(sizes).most_common(1)[0][0]
    ln.fig = sum(1 for w in words if w.get("fig")) / len(words)
    colors = {w.get("color", "") for w in words}
    ln.color = colors.pop() if len(colors) == 1 else "mixed"
    ln.font = fonts.most_common(1)[0][0]
    bold_flags = [_is_bold(w["fontname"]) for w in words]
    ln.bold = all(bold_flags)
    if bold_flags and bold_flags[0] and not ln.bold:
        k = 0
        while k < len(words) and bold_flags[k]:
            k += 1
        prefix = " ".join(w["text"] for w in words[:k])
        rest = words[k]["text"] if k < len(words) else ""
        if 1 <= k <= 14 and (re.search(r"[.:]$", prefix) or (k >= 2 and rest[:1].isupper())):
            ln.bold_prefix = prefix
    return ln


_LIGATURES = {"fi", "fl", "ff", "ffi", "ffl", "\ufb01", "\ufb02", "\ufb00", "\ufb03", "\ufb04"}


def _merge_ligatures(row: list) -> list:
    """Glue a ligature set in its own font back onto its word, going by the gaps.

    "identi" + "fi" + "ed" arrive as three words with no space between them, while
    "new" + "fi" + "ltered" has a real space on the left. The geometry settles what
    the letters alone cannot ("newfiltered" or "new filtered").
    """
    if not any(w["text"] in _LIGATURES for w in row):
        return row
    ws = sorted(row, key=lambda w: w["x0"])
    out: list = []
    glue_next = False
    for w in ws:
        tight = 0.12 * w["size"]
        if out and (glue_next or w["text"] in _LIGATURES) and \
                -0.6 * w["size"] < w["x0"] - out[-1]["x1"] < tight and \
                abs(w["size"] - out[-1]["size"]) < 1.0 and \
                min(w["bottom"], out[-1]["bottom"]) - max(w["top"], out[-1]["top"]) > 0:
            prev = out[-1]
            out[-1] = dict(prev, text=prev["text"] + w["text"], x1=max(prev["x1"], w["x1"]),
                           top=min(prev["top"], w["top"]) if w["text"] not in _LIGATURES else prev["top"],
                           bottom=max(prev["bottom"], w["bottom"]) if w["text"] not in _LIGATURES else prev["bottom"])
            glue_next = w["text"] in _LIGATURES
            continue
        out.append(w)
        glue_next = w["text"] in _LIGATURES
    return out


def _group_lines(page_no, words, tol=2.5) -> list[Line]:
    """Group words that share a baseline into lines."""
    words = sorted(words, key=lambda w: (round(w["bottom"], 0), w["x0"]))
    rows: list[list] = []
    for w in words:
        placed = False
        for row in rows[-4:]:
            ref = row[0]
            same_base = abs(w["bottom"] - ref["bottom"]) <= tol and abs(w["size"] - ref["size"]) < 1.6
            # A word in another font (code, symbols) can sit a few points lower or higher.
            overlap = min(w["bottom"], ref["bottom"]) - max(w["top"], ref["top"])
            shifted = abs(w["size"] - ref["size"]) < 1.0 and \
                overlap > 0.55 * min(w["bottom"] - w["top"], ref["bottom"] - ref["top"]) and \
                any(abs(w["x0"] - r["x1"]) < 0.8 * w["size"] or abs(r["x0"] - w["x1"]) < 0.8 * w["size"]
                    for r in row)
            if same_base or shifted:
                row.append(w)
                placed = True
                break
        if not placed:
            rows.append([w])
    # A raised glyph (a ligature in another font) can start a row before the word to its
    # left has been seen; join rows that turn out to be one line.
    merged_rows: list[list] = []
    for row in rows:
        target = None
        for other in merged_rows[-4:]:
            ot, ob = min(w["top"] for w in other), max(w["bottom"] for w in other)
            rt, rb = min(w["top"] for w in row), max(w["bottom"] for w in row)
            overlap = min(ob, rb) - max(ot, rt)
            if overlap <= 0.6 * min(ob - ot, rb - rt) or abs(other[0]["size"] - row[0]["size"]) >= 1.0:
                continue
            ox0, ox1 = min(w["x0"] for w in other), max(w["x1"] for w in other)
            rx0, rx1 = min(w["x0"] for w in row), max(w["x1"] for w in row)
            gap = max(rx0 - ox1, ox0 - rx1)
            if -0.5 < gap < 0.8 * row[0]["size"]:
                target = other
                break
        if target is not None:
            target.extend(row)
        else:
            merged_rows.append(row)
    rows = [_merge_ligatures(r) for r in merged_rows]
    rows = _attach_scripts(rows)
    out = []
    for row in rows:
        # A big horizontal gap inside a row means two separate items (e.g. table cells).
        row = _apply_scripts(sorted(row, key=lambda w: w["x0"]))
        if not row:
            continue
        chunk = [row[0]]
        for w in row[1:]:
            if w["x0"] - max(chunk[-1]["x1"], chunk[-1].get("_gap_x1", 0)) > max(18, 2.5 * w["size"]):
                out.append(_make_line(page_no, chunk))
                chunk = [w]
            else:
                chunk.append(w)
        out.append(_make_line(page_no, chunk))
    return out


_CITE_SUP = re.compile(r"\d{1,3}(?:\s?[,\u2013\u2014-]\s?\d{1,3})*[,\u2013-]?")
_UNITS = frozenset("cm mm m km nm µm μm s min h ml l µl μl g kg mg µg μg mol mmol m2 cm2".split())


def _attach_scripts(rows: list[list]) -> list[list]:
    """Fold small raised, lowered or in-line words into the text line they belong to.

    Superscript citation numbers, subscripts (tRNAi, log2), exponents and
    small-capital words are extracted by the PDF library as separate tiny
    rows. Each is attached to the larger row it overlaps and tagged, so the
    line reads correctly and citation markers can be removed.
    """
    if len(rows) < 2:
        return rows
    info = []
    for r in rows:
        sizes = sorted(w["size"] for w in r)
        info.append({"size": sizes[len(sizes) // 2], "top": min(w["top"] for w in r),
                     "bottom": max(w["bottom"] for w in r), "x0": min(w["x0"] for w in r),
                     "x1": max(w["x1"] for w in r), "n": len(r)})
    absorbed = set()
    for i, (r, a) in enumerate(zip(rows, info)):
        if a["n"] > 6:
            continue
        best, best_ov = None, 0.0
        for j, b in enumerate(info):
            if j == i or j in absorbed or b["size"] < a["size"] * 1.18 or b["n"] < max(2, a["n"]):
                continue
            if b["size"] > 2.2 * a["size"] and b["n"] < 3:
                continue                      # a drop capital, not a text line
            ov = min(a["bottom"], b["bottom"]) - max(a["top"], b["top"])
            if ov < 0.5 * (a["bottom"] - a["top"]):
                continue
            if a["x1"] < b["x0"] - b["size"] or a["x0"] > b["x1"] + b["size"]:
                continue
            if ov > best_ov:
                best, best_ov = j, ov
        if best is None:
            continue
        b = info[best]
        for w in r:
            w = dict(w)
            if b["bottom"] - w["bottom"] > 0.15 * b["size"]:
                w["_script"] = "sup"
            elif w["bottom"] - b["bottom"] > 0.08 * b["size"] or w["top"] - b["top"] > 0.3 * b["size"]:
                w["_script"] = "sub"
            else:
                w["_script"] = "inline"
            rows[best].append(w)
        absorbed.add(i)
    return [r for i, r in enumerate(rows) if i not in absorbed]


def _apply_scripts(row: list) -> list:
    """Drop superscript citation markers; glue other super/subscripts to their word."""
    if not any("_script" in w for w in row):
        return row
    out: list = []
    for w in row:
        kind = w.get("_script")
        if kind in (None, "inline"):
            out.append(w)
            continue
        text = w["text"]
        prev = out[-1] if out else None
        close = prev is not None and w["x0"] - prev["x1"] < 0.3 * prev["size"]
        if kind == "sup" and text == "0" and prev is not None and re.search(r"(?:^|[^\d.])[35]$", prev["text"]):
            merged = dict(prev)                            # a prime drawn as a raised zero: 3′ UTR
            merged["text"] = prev["text"] + "\u2032"
            merged["x1"] = max(prev["x1"], w["x1"])
            out[-1] = merged
            continue
        if kind == "sup":
            if re.fullmatch(r"[*\u2020\u2021\u00a7\u00b6#,]+", text):
                if out:
                    out[-1] = dict(out[-1], _gap_x1=max(out[-1].get("_gap_x1", 0), w["x1"]))
                continue                                   # footnote and affiliation marks
            if _CITE_SUP.fullmatch(text):
                ptext = prev["text"] if prev else ""
                if (prev is not None and prev.get("_refnum")) or re.search(
                        r"(?i)^\(?(?:figs?|figures?|tables?|refs?|box|eqs?|equations?)\.?$", ptext):
                    w = dict(w)
                    w["_refnum"] = True
                    out.append(w)                          # "Fig. 2", "Refs 7,42" set in small type
                    continue
                is_number = bool(re.search(r"\d$", ptext)) or ptext.lower() in _UNITS
                is_symbol = len(ptext) == 1 and ptext.isalpha()   # m6A, x2
                if not (close and (is_number or is_symbol)):
                    if out:     # remember the space it took, so the line is not split at the hole
                        out[-1] = dict(out[-1], _gap_x1=max(out[-1].get("_gap_x1", 0), w["x1"]))
                    continue                               # a citation marker
                if is_number and not is_symbol and ptext.lower() not in _UNITS and not (
                        re.search(r"(?:^|[^\d.])(?:10|2)$", ptext)
                        or (re.fullmatch(r"\d{1,3}", ptext) and re.fullmatch(r"\d", text))):
                    if out:
                        out[-1] = dict(out[-1], _gap_x1=max(out[-1].get("_gap_x1", 0), w["x1"]))
                    continue                               # "0.9" + 22: a citation after a number
                if is_number and re.fullmatch(r"\d+", text) and not ptext.lower() in _UNITS:
                    text = "^" + text                      # an exponent: 10^5
        if prev is not None and close and (len(text) <= 3 or re.fullmatch(r"[\^\d+\u2212-]+", text)):
            merged = dict(prev)
            merged["text"] = prev["text"] + text
            merged["x1"] = max(prev["x1"], w["x1"])
            out[-1] = merged
        else:
            out.append(w)
    return out


def _find_gutters(words, width, body_size) -> list[float]:
    """Return x positions of column gutters on a page (empty = single column)."""
    body = [w for w in words if abs(w["size"] - body_size) <= 1.2 and len(w["text"]) > 1]
    if len(body) < 60:
        return []
    W = int(width) + 1
    cover = [0] * W
    for w in body:
        for x in range(max(0, int(w["x0"])), min(W, int(w["x1"]) + 1)):
            cover[x] += 1
    lo, hi = int(width * 0.22), int(width * 0.78)
    limit = max(2, int(0.015 * len(body)))
    gutters = []
    x = lo
    while x < hi:
        if cover[x] <= limit:
            start = x
            while x < hi and cover[x] <= limit:
                x += 1
            if x - start >= 5:
                mid = (start + x) / 2
                left = sum(1 for w in body if w["x1"] <= mid)
                right = sum(1 for w in body if w["x0"] >= mid)
                if left >= 0.15 * len(body) and right >= 0.15 * len(body):
                    gutters.append(mid)
        x += 1
    # Merge gutters that are close together.
    merged = []
    for g in gutters:
        if merged and g - merged[-1] < 40:
            continue
        merged.append(g)
    return merged


def _rows(words, tol=2.5) -> list[list]:
    """Group words that share a baseline (across the whole page width)."""
    rows: list[list] = []
    for w in sorted(words, key=lambda w: (w["bottom"], w["x0"])):
        for row in rows[-6:]:
            if abs(w["bottom"] - row[0]["bottom"]) <= tol and abs(w["size"] - row[0]["size"]) < 1.6:
                row.append(w)
                break
        else:
            rows.append([w])
    return rows


def _order_page(page_no, words, width, body_size, doc_gutters=None, regions=None) -> list[Line]:
    """Words of one page -> lines in reading order."""
    if os.environ.get("PAPERALOUD_LAYOUT") == "gutter":
        return _order_page_gutters(page_no, words, width, body_size, doc_gutters)
    regions = regions or []
    normal, pseudo = [], []
    if regions:
        long_total = 0
        per_region: dict[int, list] = defaultdict(list)
        for w in words:
            idx = next((k for k, (x0, t, x1, b) in enumerate(regions)
                        if x0 <= (w["x0"] + w["x1"]) / 2 <= x1 and t <= (w["top"] + w["bottom"]) / 2 <= b), None)
            if idx is None:
                normal.append(w)
            else:
                per_region[idx].append(w)
        outside = list(normal)
        for idx, ws in per_region.items():
            lines = _group_lines(page_no, ws)
            short = [l for l in lines if len(l.words) < 9]
            long_ = [l for l in lines if len(l.words) >= 9]
            n_long = sum(len(l.words) for l in long_)
            if n_long > 0.4 * len(words) or (n_long >= 40 and n_long > 0.6 * len(ws)):
                for w in ws:
                    w["fig"] = False
                normal.extend(ws)          # this "figure" is really a text frame or boxed text
                continue
            for l in long_:
                normal.extend(l.words)     # captions or text that sit inside the drawing's box
            # A short piece that continues a text line just outside the box is text too.
            keep_short = []
            for l in short:
                joined = any(abs(w["bottom"] - l.bottom) < 2 and
                             (0 <= w["x0"] - l.x1 < 0.7 * l.size or 0 <= l.x0 - w["x1"] < 0.7 * l.size)
                             for w in outside)
                if joined or CAPTION_RE.match(l.text):
                    normal.extend(l.words)
                else:
                    keep_short.append(l)
            short = keep_short
            if short:
                x0, t, x1, b = regions[idx]
                pseudo.append({"x0": x0, "x1": x1, "top": t, "bottom": b, "pseudo": short})
    else:
        normal = list(words)
    out: list[Line] = []
    for k, leaf in enumerate(xy_order(normal + pseudo)):
        items = []
        plain = [w for w in leaf if "pseudo" not in w]
        if plain:
            items.extend(_group_lines(page_no, plain))
        for w in leaf:
            if "pseudo" in w:
                for l in w["pseudo"]:
                    l.fig = 1.0
                    items.append(l)
        for l in items:
            l.col = k
        items.sort(key=lambda l: (l.top, l.x0))
        out.extend(items)
    return out


def _order_page_gutters(page_no, words, width, body_size, doc_gutters=None) -> list[Line]:
    sizes = Counter()
    for w in words:
        sizes[round(w["size"] * 2) / 2] += len(w["text"])
    page_size = sizes.most_common(1)[0][0] if sizes else body_size
    gutters = _find_gutters(words, width, page_size)
    if not gutters and doc_gutters:
        # Figure-heavy page with little text: reuse the document's column layout
        # if the body text on this page respects it.
        body = [w for w in words if abs(w["size"] - body_size) <= 1.2]
        ok = []
        for g in doc_gutters:
            crossing = sum(1 for w in body if w["x0"] < g - 1 and w["x1"] > g + 1)
            left = sum(1 for w in body if w["x1"] <= g)
            right = sum(1 for w in body if w["x0"] >= g)
            if body and crossing <= max(2, 0.03 * len(body)) and left and right:
                ok.append(g)
        gutters = ok
    if not gutters:
        lines = _group_lines(page_no, words)
        return sorted(lines, key=lambda l: (l.top, l.x0))

    # A row is full-width if a word crosses a gutter, or if the text on both
    # sides of the gutter is closer together than a normal column gap
    # (a wide caption or title that happens to break near the gutter).
    rows = _rows(words)
    for row in rows:
        row.sort(key=lambda w: w["x0"])

    def side_gap(row, g):
        left = [w for w in row if w["x1"] <= g + 1]
        right = [w for w in row if w["x0"] >= g - 1]
        if left and right:
            return right[0]["x0"] - max(w["x1"] for w in left)
        return None

    typical = {}
    for g in gutters:
        gs = [side_gap(r, g) for r in rows if len(r) > 3
              and not any(w["x0"] < g - 1 and w["x1"] > g + 1 for w in r)]
        gs = [x for x in gs if x is not None and x > 0]
        gs.sort()
        typical[g] = gs[len(gs) // 4] if gs else 10.0
        if _DEBUG:
            print("gutter", g, "typical gap", typical[g], gs[:10])

    span_words, col_words = [], defaultdict(list)
    for row in rows:
        span = False
        for g in gutters:
            if any(w["x0"] < g - 1 and w["x1"] > g + 1 for w in row):
                span = True
                break
            gap = side_gap(row, g)
            if gap is not None and gap < 0.6 * typical[g]:
                span = True
                break
        if span:
            span_words.extend(row)
        else:
            for w in row:
                col_words[sum(1 for g in gutters if w["x0"] >= g)].append(w)
    spans = _group_lines(page_no, span_words) if span_words else []
    for s in spans:
        s.col = -1
    col_lines = []
    for col, ws in col_words.items():
        for ln in _group_lines(page_no, ws):
            ln.col = col
            col_lines.append(ln)
    # Reading order: split the page into vertical bands at each full-width line;
    # within a band read column 0 top-to-bottom, then column 1, and so on.
    spans.sort(key=lambda l: l.top)
    ordered = []
    cuts = [s.top for s in spans] + [float("inf")]
    prev = -1.0
    remaining = sorted(col_lines, key=lambda l: (l.top, l.x0))
    for i, cut in enumerate(cuts):
        band = [l for l in remaining if prev <= l.top < cut]
        remaining = [l for l in remaining if not (prev <= l.top < cut)]
        band.sort(key=lambda l: (l.col, l.top, l.x0))
        ordered.extend(band)
        if i < len(spans):
            ordered.append(spans[i])
            prev = spans[i].top
    ordered.extend(remaining)
    return ordered


def _turn_box(box, direction: str, W: float, H: float):
    """Map a box on a sideways page into upright reading coordinates."""
    x0, t, x1, b = box
    if direction == "ccw":            # text runs up the page
        return (H - b, x0, H - t, x1)
    return (t, W - x1, b, W - x0)     # text runs down the page


def _sideways_chars(page):
    """If most text on the page is rotated 90 degrees, return it turned upright."""
    chars = page.chars
    if len(chars) < 40:
        return None
    side = [c for c in chars if not c.get("upright", True)]
    if len(side) < 0.6 * len(chars):
        return None
    ccw = sum(1 for c in side if c.get("matrix") and c["matrix"][1] > 0)
    direction = "ccw" if ccw >= len(side) / 2 else "cw"
    W, H = float(page.width), float(page.height)
    out = []
    for c in side:
        x0, t, x1, b = _turn_box((c["x0"], c["top"], c["x1"], c["bottom"]), direction, W, H)
        d = dict(c)
        size = round(b - t, 2)        # the type size is the box's extent across the line
        d.update(size=size, x0=x0, x1=x1, top=t, bottom=b, doctop=t, upright=True,
                 width=x1 - x0, height=b - t, matrix=(size, 0.0, 0.0, size, x0, H - b))
        out.append(d)
    return out, direction


def _panels(page) -> list[tuple]:
    """Large tinted or outlined rectangles: the background of a box in a review article."""
    W, H = float(page.width), float(page.height)
    out = []
    try:
        for o in page.rects + page.curves:
            w, h = o["x1"] - o["x0"], o["bottom"] - o["top"]
            if w > 100 and h > 60 and w * h < 0.9 * W * H:
                out.append((float(o["x0"]), float(o["top"]), float(o["x1"]), float(o["bottom"])))
    except Exception:
        return []
    return out[:40]


def _figure_regions(page) -> list[tuple]:
    """Find areas of a page that are drawings (vector figures or images).

    Graphic objects are painted onto a coarse grid; connected areas holding many
    objects (or a large image) are treated as figures, and text inside them is
    dropped as in-figure labels.
    """
    W, H = float(page.width), float(page.height)
    objs = []
    try:
        for o in page.curves + page.rects + page.lines:
            w, h = o["x1"] - o["x0"], o["bottom"] - o["top"]
            if w * h > 0.5 * W * H:
                continue                      # page background / frame
            if h < 2 and w > 0.45 * W:
                continue                      # horizontal rules
            if w < 2 and h > 0.45 * H:
                continue                      # vertical rules
            objs.append((o["x0"], o["top"], o["x1"], o["bottom"], 1))
        for im in page.images:
            w, h = im["x1"] - im["x0"], im["bottom"] - im["top"]
            if w * h > 0.015 * W * H:
                objs.append((im["x0"], im["top"], im["x1"], im["bottom"], 40))
    except Exception:
        return []
    if not objs:
        return []
    cell = 6.0
    nx, ny = int(W / cell) + 2, int(H / cell) + 2
    grid = [[0] * nx for _ in range(ny)]
    for x0, t, x1, b, wt in objs:
        for gy in range(max(0, int(t / cell)), min(ny, int(b / cell) + 1)):
            row = grid[gy]
            for gx in range(max(0, int(x0 / cell)), min(nx, int(x1 / cell) + 1)):
                row[gx] += wt
    seen = [[False] * nx for _ in range(ny)]
    regions = []
    for y in range(ny):
        for x in range(nx):
            if grid[y][x] and not seen[y][x]:
                stack, cells, weight = [(y, x)], 0, 0
                seen[y][x] = True
                bx0, by0, bx1, by1 = x, y, x, y
                while stack:
                    cy, cx = stack.pop()
                    cells += 1
                    weight += grid[cy][cx]
                    bx0, by0, bx1, by1 = min(bx0, cx), min(by0, cy), max(bx1, cx), max(by1, cy)
                    for dy in (-1, 0, 1):
                        for dx in (-1, 0, 1):
                            yy, xx = cy + dy, cx + dx
                            if 0 <= yy < ny and 0 <= xx < nx and grid[yy][xx] and not seen[yy][xx]:
                                seen[yy][xx] = True
                                stack.append((yy, xx))
                area = (bx1 - bx0 + 1) * (by1 - by0 + 1) * cell * cell
                rw, rh = (bx1 - bx0 + 1) * cell, (by1 - by0 + 1) * cell
                if weight >= 60 and area > 0.02 * W * H and min(rw, rh) >= 40:   # not a rule or border
                    regions.append((bx0 * cell - 2, by0 * cell - 2, (bx1 + 1) * cell + 2, (by1 + 1) * cell + 2))
    return regions


def _in_regions(w, regions) -> bool:
    cx, cy = (w["x0"] + w["x1"]) / 2, (w["top"] + w["bottom"]) / 2
    return any(x0 <= cx <= x1 and t <= cy <= b for x0, t, x1, b in regions)


def _strip_line_numbers(lines: list[Line], paper: Paper) -> list[Line]:
    """Remove manuscript line numbers (common in bioRxiv preprints)."""
    num = re.compile(r"\d{1,4}")
    starts = [l for l in lines if len(l.words) > 1 and num.fullmatch(l.words[0]["text"])]
    alone = [l for l in lines if len(l.words) == 1 and num.fullmatch(l.words[0]["text"])]
    if len(alone) >= max(30, 0.2 * len(lines)):
        # Numbers sit in their own margin column: drop them if they count upwards.
        vals = [int(l.text) for l in alone]
        rising = sum(1 for a, b in zip(vals, vals[1:]) if b == a + 1)
        if rising > 0.6 * len(vals):
            ids = {id(l) for l in alone}
            lines = [l for l in lines if id(l) not in ids]
            paper.warnings.append("Manuscript line numbers were detected and removed.")
            return lines
    if len(starts) < 0.3 * len(lines) or len(starts) < 30:
        return lines
    out = []
    for l in lines:
        if num.fullmatch(l.words[0]["text"]):
            if len(l.words) == 1:
                continue
            l.words = l.words[1:]
            l.x0 = l.words[0]["x0"]
            l.bold = all(_is_bold(w["fontname"]) for w in l.words)
        out.append(l)
    paper.warnings.append("Manuscript line numbers were detected and removed.")
    return out


def _strip_contents_pages(lines: list[Line], paper: Paper) -> list[Line]:
    """Drop table-of-contents pages (theses, proposals, long reports)."""
    by_page: dict[int, list[Line]] = defaultdict(list)
    for l in lines:
        by_page[l.page].append(l)
    drop = set()
    entry = re.compile(r"(?:(?:\.\s?){3,}|…|\s)\s*(?:\d{1,3}(?:\s?[-–]\s?\d{1,3})?|[ivxl]{1,5})$")
    for page in sorted(by_page):
        ls = by_page[page]
        if page > 12 or len(ls) < 4:
            continue
        entries = sum(1 for l in ls if re.search(r"(?:\.\s?){4,}", l.text) or (
            len(l.words) <= 18 and (entry.search(l.text.strip())
                                    or re.fullmatch(r"[\d.\s-]+", l.text.strip()))))
        titled = any(re.fullmatch(r"(?:table of )?contents|list of (?:figures|tables)", l.text.strip().lower())
                     for l in ls)
        frac = entries / len(ls)
        # A page that is mostly a plot has many number-only lines (axis ticks) but also real
        # paragraphs; a contents page has none.
        prose = sum(1 for l in ls if len(l.words) >= 9 and not entry.search(l.text.strip())
                    and not re.search(r"(?:\.\s?){4,}", l.text))
        if not titled and prose >= 6:
            continue
        if titled or frac >= 0.6 or (page - 1 in drop and frac >= 0.35):
            drop.add(page)
    if drop:
        paper.warnings.append("Skipped the table of contents.")
        return [l for l in lines if l.page not in drop]
    return lines


def _mark_heading_fonts(lines: list[Line], all_words) -> None:
    """Treat rarely used, non-italic fonts as heading styles.

    Many publisher PDFs use subset fonts with names like "AdvPSHN-H" that say
    nothing about weight, so a font that appears in under 4% of the text and is
    used for whole short lines is treated like bold.
    """
    chars = Counter()
    for w in all_words:
        chars[w["fontname"]] += len(w["text"])
    total = sum(chars.values()) or 1
    rare = {f for f, n in chars.items() if n / total < 0.04
            and not re.search(r"ital|obliq|it$|-i$|math|symbol|cmmi|cmsy", f.split("+")[-1], re.I)}
    for l in lines:
        if not l.bold and len(l.words) <= 16 and all(w["fontname"] in rare for w in l.words) \
                and l.font in rare and chars[l.font] > 20:
            l.bold = True
    # Run-in headings set in such a font: "Cell culture. HEK293 cells were ..."
    for l in lines:
        if l.bold or l.bold_prefix or len(l.words) < 3:
            continue
        k = 0
        while k < len(l.words) and l.words[k]["fontname"] in rare:
            k += 1
        if 1 <= k <= 14 and k < len(l.words):
            prefix = " ".join(w["text"] for w in l.words[:k])
            if re.search(r"[.:]$", prefix) and chars[l.words[0]["fontname"]] > 20:
                l.bold_prefix = prefix
    # Headings set in a colour (common in Cell Press and Trends journals).
    colour = Counter()
    for w in all_words:
        colour[w.get("color", "k")] += len(w["text"])
    main = colour.most_common(1)[0][0] if colour else "k"
    for l in lines:
        if not l.bold and l.color not in (main, "mixed", "") and 2 <= len(l.words) <= 16 \
                and colour[l.color] < 0.06 * sum(colour.values()):
            l.bold = True


def _body_size(all_words) -> float:
    c = Counter()
    for w in all_words:
        c[round(w["size"] * 2) / 2] += len(w["text"])
    if not c:
        return 10.0
    top, n = c.most_common(1)[0]
    # References, methods and author lists in small type can outweigh the main
    # text; the main text is the largest size that is still very common.
    rivals = [s for s, k in c.items() if k >= 0.4 * n and top < s <= top + 3]
    pick = max(rivals) if rivals else top
    # The bins are half a point wide; report the exact size most used within the chosen bin.
    fine = Counter()
    for w in all_words:
        if abs(w["size"] - pick) <= 0.26:
            fine[round(w["size"], 1)] += len(w["text"])
    return fine.most_common(1)[0][0] if fine else pick


def _byline_names(text: str) -> list[str]:
    """Author names from a byline such as 'Ada Example1,2*, Grace Sample3 and Alan Placeholder1'."""
    text = re.sub(r"(?<=[a-zé.])(?:\d{1,2}|[*†‡§¶#,]|\s(?=\d))+(?=\s|,|$)", ",", text)   # affiliation marks
    text = re.sub(r"[*†‡§¶#✉]|\bORCID\b|\(\w\)", " ", text)
    text = re.sub(r"(?<![A-Za-z.'’-])[a-z](?:\s?,\s?[a-z])*(?![A-Za-z.'’-])", ",", text)   # lone letter marks

    names = []
    for part in re.split(r",|;| and | & |\band\b", text):
        part = re.sub(r"\s+", " ", part).strip(" .·•")
        part = re.sub(r"^(?:By|by|and|&)\s+", "", part)
        if re.fullmatch(r"et al\.?", part):
            continue
        if part.isupper() and len(part) > 5:
            part = " ".join(w if len(w) <= 2 else w.capitalize() for w in part.split())
        if part:
            names.append(part)
    if re.search(r"\b(?:Universit|Institut|Department|School|College|Cent(?:er|re)|Hospital|Laborator|"
                 r"Faculty|Division|Program|Foundation|Academy|Consortium)", text):
        return []                        # an affiliation line
    good = [n for n in names if _looks_like_name(n) and not re.search(r"\d", n)]
    return good if names and len(good) >= max(1, 0.6 * len(names)) else []


def _find_byline(p1: list, title_lines: list, page_height: float) -> list[str]:
    """The author list printed under the title on the first page."""
    if not title_lines:
        return []
    bottom = max(l.bottom for l in title_lines)
    below = sorted((l for l in p1 if l.top >= bottom - 1 and l.top < bottom + 0.3 * page_height
                    and id(l) not in {id(t) for t in title_lines}), key=lambda l: (l.top, l.x0))
    for k, l in enumerate(below[:8]):
        block = [l]
        for nx in below[k + 1:k + 8]:
            if abs(nx.size - l.size) < 0.4 and nx.font == l.font and nx.top - block[-1].bottom < 1.5 * l.height:
                block.append(nx)
            else:
                break
        # Longest run of lines from here that still reads as names.
        for n in range(len(block), 0, -1):
            names = _byline_names(" ".join(x.text for x in block[:n]))
            if len(names) >= 2 or (names and n == 1 and k == 0 and len(l.words) <= 5):
                return names
    return []


def _mend_breaks(text: str, vocab: Counter) -> str:
    """'long- read' -> 'long-read', 'carcino- genesis' -> 'carcinogenesis' in titles."""
    def fix(m):
        a, b = m.group(1), m.group(2)
        if vocab[(a + b).lower()] > vocab[(a + "-" + b).lower()]:
            return a + b
        return a + "-" + b
    return re.sub(r"\b([A-Za-z]{2,})- ([a-z]{2,})\b", fix, text)


def _join_title(a: str, b: str) -> str:
    """Join a heading that wraps onto a second line, mending a word split by a hyphen."""
    return a + " " + b


def _small_body_size(all_words, body: float) -> float | None:
    """The type size of a paper's small-print sections (methods, references), if it has them."""
    c = Counter()
    for w in all_words:
        c[round(w["size"] * 2) / 2] += len(w["text"])
    small = [(k, s) for s, k in c.items() if s <= body - 1.0 and k >= 0.2 * c.get(body, 1)]
    return max(small)[1] if small else None


def _strip_running(lines: list[Line], heights: dict, n_pages: int) -> list[Line]:
    """Remove running headers, footers and page numbers."""
    def key(l):
        t = re.sub(r"\d+", "#", l.text.lower())
        t = re.sub(r"\s+", " ", t).strip()
        return re.sub(r"^[#\s|·•-]+|[#\s|·•-]+$", "", t)

    def at_edge(l):
        h = heights[l.page]
        return l.top < 0.085 * h or l.bottom > 0.925 * h

    edge_pages: dict[str, set] = defaultdict(set)
    anywhere: dict[tuple, set] = defaultdict(set)
    for l in lines:
        k = key(l)
        if not k:
            continue
        if at_edge(l):
            edge_pages[k].add(l.page)
        if len(l.words) <= 20:
            anywhere[(k, round(l.top / 12))].add(l.page)
    thresh = max(2, int(0.25 * n_pages))
    repeat = max(3, int(0.3 * n_pages))
    out = []
    for l in lines:
        k = key(l)
        edge = at_edge(l)
        if edge and (len(edge_pages[k]) >= thresh or re.fullmatch(r"[\d\s|.\-–of]+", l.text.strip())):
            continue
        if edge and re.search(r"\b(page|pp?\.)\s*\d+|\d+\s+of\s+\d+|doi\.org|©|copyright|www\.", l.text, re.I) \
                and len(l.text.split()) < 25:
            continue
        # The same short line at the same height on many pages is page furniture
        # even when it is not at the very edge.
        if k and len(l.words) <= 20 and len(k) > 5 and not CAPTION_RE.match(l.text.strip()) \
                and not TABLE_RE.match(l.text.strip()) and \
                len(anywhere[(k, round(l.top / 12))] | anywhere.get((k, round(l.top / 12) + 1), set())
                    | anywhere.get((k, round(l.top / 12) - 1), set())) >= repeat:
            continue
        out.append(l)
    return out


def _looks_like_heading(l: Line, body: float, prev: Line | None, nxt: Line | None) -> int:
    """Return 0 (not a heading), 1 (major section) or 2 (subsection)."""
    text = l.text.strip()
    words = text.split()
    if not words or len(words) > 16 or len(text) < 3 or not re.search(r"[A-Za-z]{3,}", text):
        return 0
    if BOILERPLATE_RE.search(text):
        return 0
    if l.size < body - 0.7:
        return 0   # smaller than the text: a figure label or table cell
    if re.search(r"[*†‡§¶]|@|\bet al\b", text) or (
            text.count(",") >= 2 and sum(w[:1].isupper() for w in words) >= 0.7 * len(words)):
        return 0   # an author list or affiliation line
    if CAPTION_RE.match(text) or TABLE_RE.match(text):
        return 0
    low = re.sub(r"^[\dIVX.\s]+", "", text.lower()).strip(" .:")
    if text.endswith(",") or text.endswith(";"):
        return 0
    if low in MAJOR_WORDS:
        # Must look set apart: bold, bigger, all caps, or on its own.
        if l.bold or l.size >= body + 0.4 or text.isupper() or len(words) <= 4:
            return 1
    bigger = l.size >= body + 0.9
    styled = l.bold or (text.isupper() and len(words) <= 8)
    if not (bigger or styled):
        return 0
    if text.endswith(".") and not styled and len(words) > 6:
        return 0
    if not re.match(r"^[\dIVX]|^[A-Z(]|^[α-ω]|^[a-z]+[A-Z0-9]", text):
        return 0
    if nxt is None:
        return 0
    if len(nxt.words) < 5 and not (nxt.bold and nxt.size >= body - 1) and not nxt.bold_prefix \
            and not (nxt.font == l.font and abs(nxt.size - l.size) < 0.3):
        return 0   # headings are followed by text; figure labels are followed by more labels
    if len(nxt.words) < 5 and (nxt.size < l.size - 1.5 or re.match(r"[\d(\[]", nxt.text.strip())) \
            and len(words) <= 4:
        return 0   # a label on a figure, with more labels after it
    if sum(c.isalpha() for c in text) < 0.5 * len(text.replace(" ", "")):
        return 0   # equations, numbers
    if nxt is not None and nxt.size < body - 1.5 and nxt.size < l.size - 2:
        return 0   # probably a label inside a figure
    if getattr(l, "run", 1) >= 4:
        return 0   # four or more lines in the same style form a paragraph (e.g. a bold abstract)
    if bigger and l.size >= body + 2.5 and len(words) <= 8:
        return 1
    return 2


_PRIME_FIX = re.compile(
    r"\b([35])(?:\s?[09])?\s(?=(?:UTRs?|untranslated|ends?|leaders?|terminal|terminus|termini|"
    r"splice|cap|regions?|flanking|most|isoforms?|extensions?|truncat\w*|RACE|seq|tags?|"
    r"tails?|exons?|sites?|bias|biased|coverage|processing)\b)")


def _fix_primes(text: str) -> str:
    """PDFs often drop the prime in 3′ UTR (or render it as a separate '0')."""
    text = re.sub(r"\b([35])\s?[09]\s?(?=-)", r"\1′", text)
    text = re.sub(r"\b([35])\s?9\s(?=(?:splice|ss|UTR|end|exon|terminal|cap|most)\b)", r"\1′ ", text)
    text = re.sub(r"\b([35]) ′(?=[ -])", r"\1′", text)       # prime set in a symbol font
    text = re.sub(r"\b([35])\s?\u00a2", "\\1\u2032", text)   # prime that extracts as a cent sign
    return _PRIME_FIX.sub(r"\1′ ", text)


_NOT_NAMES = frozenset("key points highlights summary abstract introduction background brief significance "
                       "main text results methods discussion overview graphical author in monitoring editor "
                       "editors reviewing corresponding senior handling academic article research open "
                       "access original report letter review communicated edited".split())


def _looks_like_name(text: str) -> bool:
    """'Davide Ruggero', 'Jennifer A. Doudna': two to four capitalised name-like words."""
    if re.search(r",| and | & ", text):
        people = [p for p in re.split(r",| and | & ", text) if p.strip()]
        return 1 < len(people) <= 8 and all(_looks_like_name(p.strip()) for p in people)
    parts = text.split()
    if not 2 <= len(parts) <= 5:
        return False
    if any(p.lower().strip(".") in _NOT_NAMES for p in parts):
        return False
    word = (r"[A-Z\u00c0-\u00de][a-z\u00df-\u00ff\u0100-\u017f]+"
            r"(?:[-'\u2019][A-Za-z\u00c0-\u017f][a-z\u00df-\u00ff\u0100-\u017f]+)*")
    ok = [bool(re.fullmatch(rf"{word}|O['\u2019]{word}|[A-Z]\.?(?:-?[A-Z]\.?)?", p)) for p in parts]
    particle = [p in ("de", "la", "van", "von", "der", "den", "di", "del", "da", "dos", "du", "le", "bin", "al", "ten")
                for p in parts]
    return all(o or q for o, q in zip(ok, particle)) and ok[0] and ok[-1] and sum(ok) >= 2


def _style(l: Line) -> tuple:
    """Heading style: type size, font, and whether it is set in capitals."""
    letters = [c for c in l.text if c.isalpha()]
    caps = bool(letters) and sum(c.isupper() for c in letters) > 0.8 * len(letters)
    return (round(l.size * 2) / 2, l.font, caps)


def _gather_caption(start: Line, by_page: dict, consumed: set, body: float, heights: dict,
                    line_gap: float = 3.0, one_page: bool = False) -> list[Line]:
    """Collect the lines of a figure legend by position, not reading order.

    Starting from the "Figure N." line, repeatedly take the nearest line just
    below (or continuing on the same baseline) that overlaps the legend
    horizontally and is set in the legend's type size.
    """
    csize = start.size
    small = csize < body - 0.3

    def size_ok(l):
        return abs(l.size - csize) <= 0.4 or (small and l.size < body - 0.3 and abs(l.size - csize) <= 1.0)

    got = [start]
    consumed.add(id(start))
    x0, x1 = start.x0, start.x1
    last = start
    jumped = False
    continued = False
    foot_run: set = set()
    # Author manuscripts often set the legend title in one size and the legend
    # itself, starting "(A) ...", in another directly underneath.
    title_end = start
    for l in sorted(by_page.get(start.page, []), key=lambda l: l.top):     # a title may wrap
        if id(l) not in consumed and l is not title_end and abs(l.size - csize) <= 0.2 and \
                l.font == start.font and abs(l.x0 - start.x0) < 3 and \
                -1 <= l.top - title_end.bottom < 1.2 * start.height:
            title_end = l
    for l in by_page.get(start.page, []):
        if id(l) in consumed or size_ok(l) or abs(l.x0 - start.x0) >= 3 or \
                not -1 <= l.top - title_end.bottom < 1.2 * start.height or abs(l.size - csize) > 1.6:
            continue
        if re.match(r"\(?[Aa]\)[ ,]|\([Aa][-–,]", l.text.strip()) or \
                (start.bold and not l.bold and l.size < csize):
            if title_end is not start:
                # take the wrapped title lines now, in their own size
                for t in sorted(by_page.get(start.page, []), key=lambda t: t.top):
                    if id(t) not in consumed and t.font == start.font and abs(t.size - start.size) <= 0.2 \
                            and abs(t.x0 - start.x0) < 3 and start.top < t.top <= title_end.top:
                        got.append(t)
                        consumed.add(id(t))
                        x0, x1 = min(x0, t.x0), max(x1, t.x1)
                last = title_end
            if title_end.words and title_end.words[-1]["text"][-1:].isalnum():
                title_end.words[-1] = dict(title_end.words[-1], text=title_end.words[-1]["text"] + ".")
            csize = l.size
            small = csize < body - 0.3
            break
    while True:
        page_lines = by_page.get(last.page, [])
        best = None
        for l in page_lines:
            if id(l) in consumed or not size_ok(l) or not l.text.strip():
                continue
            same_row = abs(l.bottom - last.bottom) < 2.5 and l.x0 >= last.x1 - 1 and \
                l.x0 - last.x1 < 0.8 * csize
            reach = max(2.2 * max(l.height, 6), line_gap + 0.6 * csize) if small else \
                max(0.9 * l.height, line_gap + 0.6 * csize)
            # Tight leading plus a raised glyph (a ligature, a prime) can make lines overlap a little.
            below = -0.35 * csize <= l.top - last.bottom < reach and l.bottom > last.bottom + 2 and \
                min(l.x1, x1) - max(l.x0, x0) > 0
            if not (same_row or below):
                continue
            key = (0 if same_row else 1, l.top, l.x0)
            if best is None or key < best[0]:
                best = (key, l)
        if best is None and small and not jumped and len(got) >= 3:
            # Legends under a wide figure are often set in two columns: carry on at the
            # top of the block to the right, level with where the legend began.
            side = [l for l in page_lines if id(l) not in consumed and size_ok(l) and l.x0 > x1 + 4
                    and start.top - 2 <= l.top <= start.top + 2.5 * csize and len(l.words) >= 3
                    and not CAPTION_RE.match(l.text.strip()) and not TABLE_RE.match(l.text.strip())]
            first = min(side, key=lambda l: (l.x0, l.top)) if side else None
            # The two halves of a legend are equally wide; a glossary or note beside it is not.
            if first is not None and last.page == start.page and \
                    0.7 * (x1 - x0) <= first.x1 - first.x0 <= 1.3 * (x1 - x0) and \
                    first.x0 - x1 < 0.25 * (x1 - x0):
                best = ((2, first.top, first.x0), first)
                jumped = True
                x0, x1 = first.x0, first.x1
        if best is None and one_page:
            break
        if best is None and not continued:
            # Cell Press: "(legend continued on next page)", with the rest set as a block of
            # small print on the following page, starting at the next panel letter.
            marker = last if "continued on next page" in last.text.lower() else next(
                (l for l in by_page.get(last.page, []) if id(l) not in consumed
                 and "continued on next page" in l.text.lower() and -2 <= l.top - last.bottom < 40), None)
            if marker is not None:
                consumed.add(id(marker))
                if marker in got:
                    got.remove(marker)
                    last = got[-1] if got else start
                rest = [l for l in by_page.get(marker.page + 1, []) if id(l) not in consumed
                        and abs(l.size - csize) <= 1.0 and l.size < body - 0.3
                        and re.match(r"\(?[A-Z](?:\s?[\u2013-]\s?[A-Z])?\)", l.text.strip())]
                if rest:
                    first = min(rest, key=lambda l: (l.top, l.x0))
                    best = (None, first)
                    continued = True
                    x0, x1 = first.x0, first.x1
        if best is None and not continued and last.bottom > 0.8 * heights[last.page] and (
                small or not re.search(r"[.!?)\]]$", last.text.strip())):
            # The legend may run on at the top of the next page.
            nxt = [l for l in by_page.get(last.page + 1, []) if id(l) not in consumed and size_ok(l)
                   and l.top < 0.25 * heights[l.page] and len(l.words) > 3]
            if nxt and BOX_RE.match(min(nxt, key=lambda l: (l.top, l.x0)).text.strip()):
                nxt = []                   # a box at the top of the next page is not this legend
            if nxt:
                best = (None, min(nxt, key=lambda l: (l.top, l.x0)))
            elif last.x1 - last.x0 > 0.9 * (x1 - x0) and not continued:
                # Elsevier: a full-width legend that fills the foot of its page carries on as a
                # block of the same small print at the foot of the next page.
                foot = sorted((l for l in by_page.get(last.page + 1, []) if id(l) not in consumed
                               and abs(l.size - csize) <= 0.3 and l.size < body - 0.3),
                              key=lambda l: -l.top)
                run = []
                for l in foot:
                    if not run and l.bottom < 0.85 * heights[l.page]:
                        break
                    if run and run[-1].top - l.bottom > line_gap + 4:
                        break
                    run.append(l)
                if len(run) >= 2 and not CAPTION_RE.match(run[-1].text.strip()) \
                        and max(l.x1 - l.x0 for l in run) > 0.9 * (x1 - x0) \
                        and not any(CAPTION_RE.match(l.text.strip()) for l in run):
                    first = run[-1]
                    above = [l for l in by_page.get(last.page + 1, []) if l.bottom <= first.top + 1
                             and first.top - l.bottom < line_gap + 1 and abs(l.size - csize) <= 0.3]
                    if not above:
                        best = (None, first)
                        continued = True
                        foot_run = {id(l) for l in run}
                        x0, x1 = first.x0, first.x1
        if best is None:
            break
        l = best[1]
        text = l.text.strip()
        if len(text) <= 3 and l.x1 - l.x0 < 2.5 * csize and best[0] is not None:
            consumed.add(id(l))         # a stray glyph between two lines ("=" set in a symbol font)
            continue
        if CAPTION_RE.match(text) or TABLE_RE.match(text) or (BOX_RE.match(text) and l is not start):
            break
        if foot_run and id(l) not in foot_run:
            break
        if continued and not foot_run and best[0] is not None and not re.match(r"\(?[A-Z](?:\s?[\u2013-]\s?[A-Z]| and [A-Z])?\)", text) \
                and (re.search(r"[.!?)]$", last.text.strip()) and last.x1 < x1 - 3 * csize
                     or l.top - last.bottom > line_gap + 1.5):
            break                       # the continued block is over; what follows is other small print
        low = text.lower().strip(" .:")
        if not small and start.bold and not l.bold and l.top - last.bottom > line_gap + 1.5:
            break                       # an all-bold legend followed, after a gap, by body text
        if low in MAJOR_WORDS or (
                not small and (l.bold or l.size > csize + 0.3) and len(l.words) <= 14
                and l.font != last.font and l.top - last.bottom > line_gap + 2):
            break                       # a heading in body-size type ends the legend
        got.append(l)
        consumed.add(id(l))
        x0, x1 = min(x0, l.x0), max(x1, l.x1)
        last = l
        if len(got) > 120:
            break
    return got


def _readable(text: str) -> bool:
    """Reject fragments that are figure labels, table cells or equations."""
    words = text.split()
    letters = sum(c.isalpha() for c in text)
    if letters < 0.55 * len(text.replace(" ", "")):
        return False
    if len(words) < 6 and not re.search(r"[.!?:)]$", text):
        return False
    if len(words) >= 8:
        # Prose is full of small function words; rows of gene names and axis labels are not.
        glue = sum(1 for w in words if w.lower().strip(".,;:()") in _FUNCTION_WORDS)
        if glue < 0.06 * len(words) or (glue < 0.1 * len(words) and not re.search(r"[.!?]", text)):
            return False
    return True


def _box_is_prose(text: str) -> bool:
    """A box that is really a table or a list of abbreviations is not worth reading out."""
    words = text.split()
    glue = sum(1 for w in words if w.lower().strip(".,;:()") in _FUNCTION_WORDS)
    return _readable(text) and glue >= 0.2 * len(words)


_HYPHEN_SLIP = re.compile(r"\b(\w+)-\s?([a-z])\s([a-z]{2,})\b")


def _fix_hyphen_slips(text: str, vocab: Counter) -> str:
    """Repair 'Genome-w ide' / 'pre-i nitiation', where the PDF misplaces a space."""
    def fix(m):
        joined = m.group(2) + m.group(3)
        if m.group(2) != "a" or (vocab[joined] > 0 and vocab[joined] >= vocab[m.group(3)]):
            return f"{m.group(1)}-{joined}"
        return m.group(0)
    return _HYPHEN_SLIP.sub(fix, text)


_LIG = re.compile(r"(\b\w+)?(\s)(ffi|ffl|fi|fl|ff)\s(\w+)")
_LIG_STARTS = ("first", "find", "final", "field", "figure", "file", "filter", "fit", "five", "fix",
               "flow", "fluor", "flank", "flex", "fly", "flies", "flat", "flag", "fluid", "flux",
               "fine", "finite", "fiber", "fibr", "fidel", "fill", "film", "firm", "fish", "fiss",
               "flash", "fluct", "flip", "float", "fig", "fifty", "fifth", "finish", "finger")


def _fix_ligatures(text: str) -> str:
    """Rejoin words broken around fi/fl ligatures: 'speci fi cally', 'in fl uence', 'the fi rst'."""
    def fix(m):
        prev, sp, lig, nxt = m.group(1), m.group(2), m.group(3), m.group(4)
        tail = (lig + nxt).lower()
        if prev is None or tail.startswith(_LIG_STARTS) and len(prev) <= 6 and \
                prev.lower() in _FUNCTION_WORDS:
            return f"{prev or ''}{sp}{lig}{nxt}"
        return f"{prev}{lig}{nxt}"
    # A ligature right before a line-end hyphen: "ef fi - ciency", "signi fi - cant".
    text = re.sub(r"(\b\w+)\s(ffi|ffl|fi|fl|ff)\s?-\s(?=[a-z])", r"\1\2", text)
    return _LIG.sub(fix, text)


_FUNCTION_WORDS = frozenset(
    "the a an of to in and is was for with that this by on at as we our are were be or from their "
    "its these those which not can has have had also most more two each when where while into "
    "one three four may will than then but if it they he she his her all any both such no".split())


_HYPHEN_MAPS: dict[int, dict] = {}


def _restore_hyphens(text: str, vocab: Counter) -> str:
    """'fulllength' -> 'full-length' when the paper mostly writes it with the hyphen.

    Some PDFs drop a hyphen from the text layer here and there; the paper's own
    usage elsewhere says which spelling is meant.
    """
    table = _HYPHEN_MAPS.get(id(vocab))
    if table is None:
        table = {}
        for word, n in vocab.items():
            if n >= 2 and word.count("-") == 1:
                a, b = word.split("-")
                if len(a) >= 2 and len(b) >= 3 and a.isalpha() and b.isalpha() and vocab[a + b] < n:
                    table[a + b] = word
        _HYPHEN_MAPS.clear()
        _HYPHEN_MAPS[id(vocab)] = table
    if not table:
        return text

    def fix(m):
        w = m.group(0)
        t = table.get(w.lower())
        if not t:
            return w
        cut = t.index("-")
        return w[:cut] + "-" + w[cut:]
    return re.sub(r"\b[A-Za-z]{6,}\b", fix, text)


def _join_lines(lines: list[str], vocab: Counter) -> str:
    text = _fix_ligatures(_fix_hyphen_slips(_fix_primes(_join_lines_raw(lines, vocab)), vocab))
    return _restore_hyphens(text, vocab)


def _join_lines_raw(lines: list[str], vocab: Counter) -> str:
    out = ""
    for ln in lines:
        ln = ln.strip()
        if not ln:
            continue
        if not out:
            out = ln
            continue
        m = re.search(r"(\w+)-$", out)
        if m and re.match(r"^[a-z]", ln):
            first = re.match(r"^(\w+)", ln).group(1)
            joined = m.group(1) + first
            hyph = m.group(1) + "-" + first
            # Keep the hyphen only if the hyphenated form is used elsewhere in the paper.
            if vocab[hyph.lower()] > vocab[joined.lower()]:
                out = out + ln
            else:
                out = out[:-1] + ln
        else:
            out = out + " " + ln
    return re.sub(r"\s+", " ", out).strip()


def _drop_false_spaces(page):
    """Remove space characters that sit between two touching letters.

    Some PDFs carry a space glyph inside words ("r efer ence"); the letters on
    either side touch, so the space is not a real word gap.
    """
    chars = page.chars
    false_keys = set()
    gaps = []
    for i, c in enumerate(chars):
        if c["text"] != " ":
            continue
        prev = next((chars[j] for j in range(i - 1, max(-1, i - 4), -1) if chars[j]["text"].strip()), None)
        nxt = next((chars[j] for j in range(i + 1, min(len(chars), i + 4)) if chars[j]["text"].strip()), None)
        if prev is None or nxt is None:
            continue
        same_line = min(prev["bottom"], nxt["bottom"]) - max(prev["top"], nxt["top"]) > 0.5 * min(
            prev["bottom"] - prev["top"], nxt["bottom"] - nxt["top"])
        if not same_line:
            continue
        gap = (nxt["x0"] - prev["x1"]) / prev["size"]
        gaps.append(gap)
        if -0.5 < gap < 0.16:
            false_keys.add((round(c["x0"], 2), round(c["top"], 2)))
    if len(false_keys) < 10 or len(false_keys) < 0.05 * len(gaps):
        return page                 # none, or so few that they may be genuine tight spaces
    gaps.sort()
    if gaps[len(gaps) // 2] < 0.22 or len(false_keys) > 0.45 * len(gaps):
        return page                 # tightly set type: these small gaps are the real spaces
    return page.filter(lambda o: not (o.get("object_type") == "char" and o.get("text") == " "
                                      and (round(o["x0"], 2), round(o["top"], 2)) in false_keys))


def _read_pages(path: str, indices: list[int], x_tol: float = X_TOL, fix_spaces: bool = False) -> list[dict]:
    """Extract words and figure regions for some pages (runs in a worker process)."""
    logging.getLogger("pdfminer").setLevel(logging.ERROR)
    out = []
    with pdfplumber.open(path) as pdf:
        for i in indices:
            page = pdf.pages[i]
            rec = {"index": i, "rotated": False, "regions": [], "words": [], "panels": [],
                   "width": float(page.width), "height": float(page.height)}
            try:
                page = page.dedupe_chars(tolerance=1)
                regions = _figure_regions(page)
                rec["panels"] = _panels(page)
                page = _drop_false_spaces(page)
                turned = _sideways_chars(page)
                if turned:
                    # A landscape page (usually a full-page figure with its legend).
                    chars, direction = turned
                    ws = _pdf_extract_words(chars, x_tolerance=x_tol, y_tolerance=2,
                                            extra_attrs=["fontname", "size", "non_stroking_color"])
                    regions = [_turn_box(r, direction, page.width, page.height) for r in regions]
                    rec["rotated"] = True
                    rec["width"], rec["height"] = rec["height"], rec["width"]
                else:
                    ws = page.extract_words(x_tolerance=x_tol, y_tolerance=2, use_text_flow=False,
                                            extra_attrs=["fontname", "size", "non_stroking_color"])
                keep = []
                for w in ws:
                    if not w.get("upright", True):
                        continue
                    text = _norm(re.sub(r"\(cid:\d+\)", "", w["text"]))
                    if not text.strip():
                        continue
                    keep.append({"text": text, "x0": float(w["x0"]), "x1": float(w["x1"]),
                                 "top": float(w["top"]), "bottom": float(w["bottom"]),
                                 "fontname": w["fontname"], "size": float(w["size"]),
                                 "color": _color_key(w.get("non_stroking_color")),
                                 "fig": bool(regions) and _in_regions(w, regions)})
                rec["regions"] = regions
                rec["words"] = keep
            except Exception as e:      # a damaged page should not stop the paper
                rec["error"] = str(e)
            out.append(rec)
            page.flush_cache() if hasattr(page, "flush_cache") else None
    return out


def _read_all_pages(path: str, n_pages: int, x_tol: float = X_TOL, fix_spaces: bool = False) -> list[dict]:
    """Read every page, using several processes for long or figure-heavy papers."""
    try:
        workers = int(os.environ.get("PAPERALOUD_WORKERS", "0")) or min(os.cpu_count() or 1, 8)
    except ValueError:
        workers = 1
    workers = min(workers, max(1, n_pages // 3))
    if workers > 1:
        try:
            import concurrent.futures as cf
            # One page per task, so slow figure-heavy pages spread across the workers.
            with cf.ProcessPoolExecutor(max_workers=workers) as ex:
                parts = list(ex.map(_read_pages, [path] * n_pages, [[k] for k in range(n_pages)],
                                    [x_tol] * n_pages, [fix_spaces] * n_pages))
            return sorted((r for part in parts for r in part), key=lambda r: r["index"])
        except Exception:
            pass                        # fall back to one process
    return _read_pages(path, list(range(n_pages)), x_tol, fix_spaces)


def _shattered(records: list[dict]) -> float:
    """Share of words that are stray single letters: a sign that words were split apart."""
    n = bad = 0
    for rec in records:
        for w in rec["words"]:
            t = w["text"]
            if t.isalpha():
                n += 1
                if len(t) == 1 and t not in "aAI":
                    bad += 1
    return bad / n if n > 200 else 0.0


def parse_pdf(path, max_pages: int | None = None) -> Paper:
    paper = Paper(source_format="pdf")
    all_words, per_page, widths, heights = [], [], {}, {}
    page_regions: dict[int, list] = {}
    page_panels: dict[int, list] = {}
    rotated_pages: set[int] = set()
    cap_page: dict[str, int] = {}
    with pdfplumber.open(path) as pdf:
        meta = pdf.metadata or {}
        n_pages = len(pdf.pages[:max_pages] if max_pages else pdf.pages)
    for rec in _read_all_pages(str(path), n_pages):
        i = rec["index"]
        if rec.get("error"):
            paper.warnings.append(f"page {i + 1}: could not read ({rec['error']})")
        if rec["rotated"]:
            rotated_pages.add(i)
        page_regions[i] = rec["regions"]
        page_panels[i] = [] if rec["rotated"] else rec.get("panels", [])
        per_page.append(rec["words"])
        all_words.extend(rec["words"])
        widths[i], heights[i] = rec["width"], rec["height"]
    if not all_words:
        paper.warnings.append("No text layer found. This PDF may be a scan; run OCR first "
                              "(for example `ocrmypdf in.pdf out.pdf`).")
        return paper

    # Publisher cover sheets ("Downloaded from ...", "Email alerting service") come first.
    cover_text = ""
    if per_page:
        p0 = " ".join(w["text"] for w in per_page[0]).lower()
        markers = sum(m in p0 for m in ("downloaded from", "email alerting", "this article cites",
                                         "most recent version", "terms of service", "permissions",
                                         "subscribe to", "creative commons license", "references"))
        if markers >= 3 and len(per_page) > 2:
            all_words = [w for ws in per_page[1:] for w in ws]
            cover_text = " ".join(w["text"] for w in per_page[0])      # still holds the DOI and journal
            per_page[0] = []
            paper.warnings.append("Skipped a publisher cover page.")

    body = _body_size(all_words)
    main_body = body
    small_body = _small_body_size(all_words, body)
    vocab = Counter(w["text"].lower().strip(".,;:()[]") for w in all_words)

    gutter_sets = Counter()
    for i, ws in enumerate(per_page):
        g = _find_gutters(ws, widths[i], body) if ws else []
        if g:
            gutter_sets[tuple(round(x / 4) * 4 for x in g)] += 1
    doc_gutters = list(gutter_sets.most_common(1)[0][0]) if gutter_sets else None

    lines: list[Line] = []
    for i, ws in enumerate(per_page):
        if ws:
            lines.extend(_order_page(i, ws, widths[i], body, doc_gutters, page_regions.get(i)))
    lines = _strip_running(lines, heights, len(per_page))
    lines = _strip_line_numbers(lines, paper)
    lines = _strip_contents_pages(lines, paper)
    _mark_heading_fonts(lines, all_words)

    # Title: the largest real text on the first page (skipping banners like "REVIEWS").
    first_page = min(l.page for l in lines) if lines else 0
    p1 = [l for l in lines if l.page == first_page and len(l.text) > 3]
    title_lines: list[Line] = []
    # A title recorded in the PDF's metadata is trusted when the same words are on page 1.
    squash = lambda t: re.sub(r"[^a-z0-9]+", "", t.lower())
    mt = str(meta.get("Title") or "").strip()
    if 2 <= len(mt.split()) <= 45 and len(mt) > 12 and not re.search(r"\.\.|\.(?:pdf|docx?|indd|tex)$|_", mt):
        want = squash(mt)
        for k, l in enumerate(p1):
            if not want.startswith(squash(l.text)) or len(squash(l.text)) < 6:
                continue
            block, got = [l], squash(l.text)
            for nx in p1[k + 1:]:
                if len(got) >= len(want):
                    break
                if want.startswith(got + squash(nx.text)):
                    block.append(nx)
                    got += squash(nx.text)
                else:
                    break
            if len(got) >= 0.9 * len(want):
                paper.title = _fix_ligatures(_fix_primes(" ".join(x.text for x in block)))
                title_lines = block
                break
    for big in sorted({round(l.size, 1) for l in p1 if l.size >= body + 1.5 and not paper.title}, reverse=True):
        tl = sorted((l for l in p1 if abs(l.size - big) < 0.6), key=lambda l: l.top)
        blocks = [[tl[0]]]
        for l in tl[1:]:
            if l.top - blocks[-1][-1].bottom < 2.2 * l.height:
                blocks[-1].append(l)
            else:
                blocks.append([l])
        for block in blocks:
            text = " ".join(l.text for l in block)
            top_size = big == max(round(l.size, 1) for l in p1)
            if (3 if not top_size else 2) <= len(text.split()) <= 45 and not BOILERPLATE_RE.search(text) and \
                    not re.fullmatch(r"[A-Z\s&:|-]{3,40}", text.strip()) and \
                    not _looks_like_name(text.strip(" *†‡0123456789,")) and \
                    not (text.count(",") >= 3 and _looks_like_name(text.split(",")[0].strip(" *0123456789"))):
                paper.title = _fix_ligatures(_fix_primes(text))
                title_lines = block
                break
        if paper.title:
            break
    if not paper.title:
        # Thesis / proposal title pages: the title sits above "A proposal submitted ...".
        for k, l in enumerate(p1):
            if re.match(r"^A (?:proposal|dissertation|thesis)\b", l.text):
                block = []
                for prev in reversed(p1[:k]):
                    if re.fullmatch(r"[A-Z ]{4,}", prev.text.replace(",", "").strip()) and \
                            re.search(r"UNIVERSITY|SANTA|CALIFORNIA|INSTITUTE|COLLEGE", prev.text.replace(" ", "")):
                        break
                    block.insert(0, prev)
                if block and len(" ".join(x.text for x in block).split()) >= 3:
                    paper.title = _fix_primes(" ".join(x.text for x in block))
                    title_lines = block
                break
    if not paper.title:
        # Word-style manuscripts: a bold title in body-size type at the top of page 1.
        top = [l for l in p1 if l.top < 0.45 * heights[first_page]]
        for k, l in enumerate(top):
            if l.bold and len(l.words) >= 4 and not BOILERPLATE_RE.search(l.text) \
                    and not CAPTION_RE.match(l.text):
                block = [l]
                for nx in top[k + 1:]:
                    if nx.bold and nx.font == l.font and nx.top - block[-1].bottom < 2.2 * l.height:
                        block.append(nx)
                    else:
                        break
                text = " ".join(x.text for x in block)
                if 5 <= len(text.split()) <= 45:
                    paper.title = _fix_primes(text)
                    title_lines = block
                break
    byline = ""
    if not paper.title:
        # Plain manuscripts (preprints from Word): the title is simply the first
        # thing on page 1, in ordinary type, with the author list right under it.
        def namey(t):
            parts = [re.sub(r"[\d*†‡§,\s]+$|^[\d*†‡§,\s]+", "", p) for p in re.split(r",| and | & ", t)]
            parts = [p for p in parts if p]
            return len(parts) >= 2 and sum(_looks_like_name(p) for p in parts) >= 0.6 * len(parts)
        top = [l for l in sorted(p1, key=lambda l: l.top)
               if l.size >= body - 1.5 and not BOILERPLATE_RE.search(l.text)
               and not re.search(r"bioRxiv|medRxiv|peer review|license|preprint|doi\.org", l.text)]
        for k, l in enumerate(top[:6]):
            if len(l.words) < 3 or namey(l.text):
                continue
            block = [l]
            for nx in top[k + 1:]:
                if abs(nx.size - l.size) < 0.3 and nx.font == l.font and \
                        nx.top - block[-1].bottom < 2.2 * l.height and not namey(nx.text):
                    block.append(nx)
                else:
                    break
            after = top[k + len(block)] if k + len(block) < len(top) else None
            text = " ".join(x.text for x in block)
            if after is not None and namey(after.text) and 4 <= len(text.split()) <= 45 and len(block) <= 4:
                paper.title = _fix_ligatures(_fix_primes(text))
                title_lines = block
                byline = after.text
            break
    if not paper.title and meta.get("Title") and len(str(meta["Title"])) > 15:
        paper.title = str(meta["Title"]).strip()
    if meta.get("Author"):
        paper.authors = [a.strip() for a in re.split(r";|,| and ", str(meta["Author"])) if a.strip()
                         and not re.fullmatch(r"(?i)admin(?:istrator)?|user|owner|author|unknown|"
                                              r"microsoft(?: office user)?|[a-z0-9._-]+|\W*", a.strip())]
    if not paper.authors and byline:
        paper.authors = [a for a in (re.sub(r"[\d*†‡§,\s]+$|^[\d*†‡§,\s]+", "", p)
                                     for p in re.split(r",| and | & ", byline)) if a]
    printed = _find_byline(p1, title_lines, heights[first_page]) if title_lines else []
    if printed and (len(printed) > len(paper.authors) or not paper.authors):
        first = paper.authors[0].split()[-1].lower() if paper.authors else ""
        fold = lambda t: unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
        if not first or any(fold(first) in fold(n) for n in printed[:3]):
            paper.authors = printed
    early = cover_text + " " + " ".join(w["text"] for ws in per_page[:2] for w in ws)
    paper.doi = find_doi(meta, early)
    paper.journal, paper.year = journal_and_year(
        dict(meta, doi=paper.doi) if paper.doi else meta,
        cover_text + " " + " ".join(w["text"] for w in (per_page[first_page] if per_page else [])))
    title_tops = {(l.page, round(l.top)) for l in title_lines}

    # Style runs: consecutive lines in the same font and size with normal spacing.
    def same_style(a, b):
        return a.page == b.page and a.font == b.font and a.bold == b.bold and \
            a.color == b.color and abs(a.size - b.size) < 0.3 and \
            -1.5 <= b.top - a.bottom < 1.6 * max(a.height, 1) and a.col == b.col
    i = 0
    while i < len(lines):
        j = i
        while j + 1 < len(lines) and same_style(lines[j], lines[j + 1]):
            j += 1
        for k in range(i, j + 1):
            lines[k].run = j - i + 1
        i = j + 1

    # Heading styles. When a paper has no Introduction/Results/Discussion headings
    # (reviews, perspectives), the largest heading style used several times marks
    # the top-level sections.
    style_count: Counter = Counter()
    has_standard = False
    for k, l in enumerate(lines):
        if (l.page, round(l.top)) in title_tops or not l.text.strip():
            continue
        prev = lines[k - 1] if k else None
        nxt = lines[k + 1] if k + 1 < len(lines) else None
        low = re.sub(r"^[\dIVX.\s]+", "", l.text.lower()).strip(" .:")
        if low in ("results", "discussion", "methods", "materials and methods", "method details",
                   "results and discussion", "experimental procedures", "star methods",
                   "online methods"):
            has_standard = True
        if l.size >= body - 0.7 and _looks_like_heading(l, body, prev, nxt):
            style_count[_style(l)] += 1
    review_major = None
    if not has_standard:
        often = [st for st, n in style_count.items() if n >= 3]
        if often:
            review_major = max(often, key=lambda st: (st[0], st[2], style_count[st]))

    # Walk the lines in reading order and build sections, paragraphs and captions.
    sections: list[Section] = []
    figures: dict[str, Figure] = {}
    front: list[list[str]] = [[]]
    cur: Section | None = None
    cur_sub: Section | None = None
    para: list[str] = []
    caption: tuple[str, list[str], float, Line] | None = None   # (label, lines, size, last line)
    in_table = False
    boxes: list[Section] = []
    table_box = None            # [page, top, bottom] of the table being skipped, or just skipped
    table_prose = 0
    head_size: dict[int, float] = {}
    head_style: dict[int, tuple] = {}
    last: Line | None = None
    gaps = [b.top - a.bottom for a, b in zip(lines, lines[1:])
            if a.page == b.page and a.col == b.col and abs(a.size - body) < 0.6
            and abs(b.size - body) < 0.6 and 0 <= b.top - a.bottom < body * 2]
    line_gap = statistics.median(gaps) if gaps else body * 0.3

    def target() -> Section | None:
        return cur_sub or cur

    dangling: list = []         # [section, text, page] of a paragraph cut off by a page/column break
    resume: list = []           # section to put the current paragraph back into

    def flush_para():
        nonlocal para
        if para:
            text = _join_lines(para, vocab)
            t = resume[0] if resume else target()
            if t is None:
                front[-1].append(text)
            elif text and (t.kind == "references" or _readable(text) or resume):
                t.paragraphs.append(text)
                if t.kind not in ("references", "acknowledgments", "supplementary") \
                        and not re.search(r"[.!?:;)\]\"”’]$", text) \
                        and len(text.split()) > 12:
                    dangling[:] = [t, text, last.page if last else 0, cur, cur_sub,
                                   last.col if last else -1]
                    heading_since_dangling[0] = False
                elif resume or (dangling and dangling[0] is t):
                    dangling.clear()
        resume.clear()
        para = []

    def flush_caption():
        nonlocal caption
        if caption:
            label, cl, _, _ = caption
            text = _join_lines(cl, vocab)
            text = CAPTION_RE.sub("", text, count=1).strip(" .:|")
            key = "Figure " + label
            if key not in figures or len(text) > len(figures[key].caption):
                title = re.split(r"(?<=[a-z0-9)])\.\s", text, maxsplit=1)[0]
                figures[key] = Figure(label=key, caption=text, title=title if len(title) < 200 else "")
        caption = None

    dropcap: list = []
    heading_since_dangling = [False]
    skip_block = None
    consumed: set[int] = set()
    by_page: dict[int, list[Line]] = defaultdict(list)
    for l in lines:
        by_page[l.page].append(l)

    # Small print at the foot of a column: a few lines are footnotes, a lot is a text box.
    foot_words: Counter = Counter()
    for l in lines:
        if l.size <= main_body - 0.9 and l.top > 0.72 * heights[l.page]:
            foot_words[(l.page, l.col)] += len(l.words)
    small_zone = False
    for idx, l in enumerate(lines):
        body = main_body
        if id(l) in consumed:
            continue          # already taken as part of a figure legend
        text = l.text.strip()
        if re.fullmatch(r"(?:[A-Za-z] ){3,}[A-Za-z]", text):
            # Letter-spaced headings: "A B S T R A C T", "a r t i c l e i n f o".
            text = text.replace(" ", "")
            if text.lower() in ("articleinfo", "articlehistory"):
                skip_block = (l.page, l.col)
                last = l
                continue
            l.bold = True
        if skip_block is not None:
            if skip_block == (l.page, l.col) and l.size < body - 0.5:
                last = l
                continue      # the "article info" box: dates, keywords
            skip_block = None
        if not text or (l.page, round(l.top)) in title_tops:
            last = l
            continue
        if len(text) == 1 and text.isupper() and l.size > 1.8 * body:
            dropcap[:] = [text, l.page]     # a drop capital; rejoin it with the next line
            continue
        if len(text) <= 2 and not text.isalnum() or (len(text) <= 2 and l.size < body - 1) or \
                (len(text) <= 5 and not any(ch.isalnum() for ch in text)):
            continue          # stray glyphs (superscript primes, symbols); keep `last` unchanged
        nxt = lines[idx + 1] if idx + 1 < len(lines) else None
        new_block = (last is None or l.page != last.page or l.col != last.col
                     or l.top - last.bottom > line_gap + body * 0.55 or l.top < last.top - 5)

        # Continue an open caption.
        # A heading that wraps onto further lines.
        if last is not None and last.kind == "heading" and not caption and target() is not None \
                and not para and not target().paragraphs and not target().subsections \
                and l.font == last.font and l.bold == last.bold and l.color == last.color \
                and abs(l.size - last.size) < 0.3 and l.page == last.page \
                and -1.5 <= l.top - last.bottom < 1.2 * l.height and len(target().title.split()) < 20 \
                and not re.match(r"\d{1,2}\.\d{1,2}\.?\s+[A-Z]", text) \
                and last.text.lower().strip(" .:") not in MAJOR_WORDS:
            t = target()
            t.title = _fix_primes(_join_title(t.title, text))
            if t is cur and not cur_sub:
                t.kind = classify_heading(t.title)
            l.kind = "heading"
            last = l
            continue

        m = CAPTION_RE.match(text)
        if m and l.size <= body + 0.5 and \
                (new_block or l.size < body - 0.3 or l.bold or _is_bold(l.words[0]["fontname"])
                 or (last is not None and last.page == l.page and last.size < body - 1.5
                     and not re.match(r"\S+\s*\S+\s*[),;]", text))        # follows figure labels
                 or (not re.match(r"\S+\s*\S+\s*[),;]", text) and any(
                     -4 <= l.top - r[3] < 40 and min(r[2], l.x1) > max(r[0], l.x0)
                     for r in page_regions.get(l.page) or []))):     # sits right under a drawing
            flush_para()
            label = m.group(1).upper()
            # "Extended Data Fig. 3" and "Supplementary Figure 3" are not Figure 3.
            prefix = text[:m.start(1)].lower()
            if "extended" in prefix:
                key = "Extended Data Figure " + label
            elif "supplement" in prefix or "appendix" in prefix:
                key = "Figure " + (label if label.startswith("S") else "S" + label)
            else:
                key = "Figure " + label
            child = re.match(r"\s*[\u2014\u2013-]\s*figure\s+supplement\s+(\d+)", text[m.end(1):], re.I)
            if child:                       # eLife: "Figure 1—figure supplement 2."
                key = f"Figure {label} supplement {child.group(1)}"
            cap_lines = _gather_caption(l, by_page, consumed, body, heights, line_gap)
            cap_page.setdefault(key, (l.page, l.top))
            ctext = _join_lines([x.text.strip() for x in cap_lines], vocab)
            ctext = CAPTION_RE.sub("", ctext, count=1).strip(" .:|")
            ctext = re.sub(r"^[\u2014\u2013-]\s*figure\s+supplement\s+\d+\s*[.:|]?\s*", "", ctext, flags=re.I)
            if key not in figures or len(ctext) > len(figures[key].caption):
                ftitle = re.split(r"(?<=[a-z0-9)])\.\s", ctext, maxsplit=1)[0]
                figures[key] = Figure(label=key, caption=ctext, title=ftitle if len(ftitle) < 200 else "")
            in_table = False
            last = l
            continue
        bm = BOX_RE.match(text)
        under = None
        if bm:
            under = min((x for x in by_page.get(l.page, []) if x is not l and id(x) not in consumed
                         and 0 <= x.top - l.bottom < 2.5 * l.height and x.x0 < l.x1 and x.x1 > l.x0
                         and len(x.words) >= 3), key=lambda x: (x.top, x.x0), default=None)
        panel = None
        if bm and len(l.words) <= 25 and not in_table:
            # The surest sign of a box is its tinted or outlined background, with the title at the top.
            fits = [r for r in page_panels.get(l.page, []) if r[0] - 4 <= l.x0 and l.x1 <= r[2] + 4
                    and r[1] - 4 <= l.top <= r[1] + 45]
            panel = min(fits, key=lambda r: (r[2] - r[0]) * (r[3] - r[1])) if fits else None
        if panel is not None:
            inside = [x for x in lines[idx + 1:] if x.page == l.page and id(x) not in consumed
                      and panel[0] - 2 <= (x.x0 + x.x1) / 2 <= panel[2] + 2
                      and panel[1] - 2 <= (x.top + x.bottom) / 2 <= panel[3] + 2]
            figgy = sum(1 for x in inside if x.fig > 0.5)
            if figgy > 0.6 * len(inside):
                panel = None            # the outline was taken for a drawing; go by type size instead
        if panel is not None:
            if sum(len(x.words) for x in inside) >= 25:
                title_lines = [l]
                while inside and inside[0].font == l.font and abs(inside[0].size - l.size) < 0.2 \
                        and 0 <= inside[0].top - title_lines[-1].bottom < 0.8 * l.height and len(title_lines) < 3:
                    title_lines.append(inside.pop(0))
                keep = [x for x in inside if x.fig <= 0.5 and x.size >= min(main_body, l.size) - 2.2
                        and not CAPTION_RE.match(x.text.strip())]
                for x in title_lines + inside:
                    consumed.add(id(x))
                btitle = _join_lines([x.text.strip() for x in title_lines], vocab)
                btitle = re.sub(r"^(?:Box|BOX)\s+(\d+)\s*[|.:]?\s*", r"Box \1. ", btitle).strip(" .")
                btext = _join_lines(
                    [x.text.strip() + ("." if x.bold and len(x.words) <= 9 and x.text.strip()[-1:].isalnum()
                                       and k + 1 < len(keep) and not keep[k + 1].bold else "")
                     for k, x in enumerate(keep)], vocab)
                btext = btext[:1].upper() + btext[1:]
                if len(btext.split()) >= 25 and _box_is_prose(btext):
                    boxes.append(Section(title=btitle, kind="box", paragraphs=[btext]))
                continue
        if bm and len(l.words) <= 25 and l.size < main_body + 0.5 and not in_table and \
                under is not None and under.size < main_body - 0.3 and \
                abs(under.size - l.size) <= 1.1 and (l.size < main_body - 0.1 or l.bold):
            # A box in a review: a titled aside in smaller type. Collected by position like a
            # legend, so it neither interrupts the paragraph around it nor gets lost.
            nxt = under
            box_lines = _gather_caption(l, by_page, consumed, max(main_body, l.size + 0.5), heights,
                                        line_gap, one_page=True)
            title_n = 1
            while title_n < len(box_lines) and abs(box_lines[title_n].size - l.size) < 0.2 \
                    and box_lines[title_n].bold == l.bold and title_n < 3 \
                    and abs(box_lines[title_n].size - nxt.size) > 0.2:
                title_n += 1
            btitle = _join_lines([x.text.strip() for x in box_lines[:title_n]], vocab)
            btitle = re.sub(r"^(?:Box|BOX)\s+(\d+)\s*[|.:]?\s*", r"Box \1. ", btitle).strip(" .")
            body_lines = box_lines[title_n:]
            btext = _join_lines(
                [x.text.strip() + ("." if x.bold and len(x.words) <= 9 and x.text.strip()[-1:].isalnum()
                                   and k + 1 < len(body_lines) and not body_lines[k + 1].bold else "")
                 for k, x in enumerate(body_lines)], vocab)     # a bold sub-heading inside the box
            btext = btext[:1].upper() + btext[1:]       # a small-caps first word comes out lower case
            if len(btext.split()) >= 25 and _box_is_prose(btext):
                boxes.append(Section(title=btitle, kind="box", paragraphs=[btext]))
            continue                # (`last` stays: the text around the box carries on)
        if TABLE_RE.match(text) and new_block:
            flush_para()
            in_table = True
            table_box = [l.page, l.top, l.bottom]
            last = l
            continue
        if in_table and len(text.split()) <= 5 and \
                re.sub(r"^[\dIVX.\s]+", "", text.lower()).strip(" .:") in MAJOR_WORDS and \
                not any(o is not l and abs(o.top - l.top) < 3 and abs(o.size - l.size) < 0.2
                        and o.bold == l.bold and len(o.words) <= 5
                        for o in by_page.get(l.page, [])):
            # "References", "Discussion": the table is over. (A column header such as
            # "Reference" shares its row with the other column headers and does not count.)
            in_table = False
        if in_table:
            if (abs(l.size - body) < 0.4 or (small_zone and small_body and abs(l.size - small_body) < 0.4
                                             and l.fig <= 0.5)) \
                    and len(text.split()) > 6 and (
                        new_block
                        # A paragraph carried over from the previous page starts mid-flow, so it
                        # is not a "new block"; a full line of prose outside the table's box is.
                        or (l.fig <= 0.5 and l.x1 - l.x0 > 170 and len(text.split()) >= 8
                            and sum(ch.isalpha() or ch == " " for ch in text) > 0.85 * len(text))):
                in_table = False
            else:
                if l.fig <= 0.5 and len(l.words) >= 8 and l.x1 - l.x0 > 170 and (
                        abs(l.size - main_body) < 0.4
                        or (small_zone and small_body and abs(l.size - small_body) < 0.4)):
                    table_prose += len(l.words)      # looked like text, treated as table
                if table_box and l.page == table_box[0]:
                    table_box[2] = max(table_box[2], l.bottom)
                last = l
                continue
        elif table_box and l.page == table_box[0] and table_box[1] <= l.top <= table_box[2] + 2 \
                and abs(l.size - main_body) >= 0.4 and len(l.words) <= 8:
            # A wide table over two text columns: its right-hand columns come up in reading
            # order only after the text under its left half. Still table, still skipped.
            continue

        # Methods and the sections after them are often set in smaller type;
        # judge their lines against that size, not the main text's.
        if cur is not None and cur.kind in ("methods", "references", "acknowledgments", "supplementary"):
            small_zone = True
        elif cur is not None and cur.kind in ("introduction", "results", "discussion", "conclusion",
                                              "abstract", "digest"):
            small_zone = False
        # (an odd heading in between, such as a stray banner, does not end the small print)
        body = small_body if (small_body and cur is not None and l.size < main_body - 0.7 and
                              small_zone) else main_body
        # A reference list with no heading (Nature letters): small print starting "1. Surname, A."
        if small_body and l.size <= main_body - 0.7 and cur is not None and \
                not any(x.kind == "references" for x in sections) and \
                new_block and re.match(
                    r"^(?:1\.\s+)?[A-Z][\w'’-]+(?:\s(?:de|van|von|der|la|[\w'’-]+)){0,3},\s+[A-Z]\."
                    r"(?:\s?[A-Z]\.)*\s*(?:,|&|et al|and\b)", text) and \
                len(re.findall(r"\((?:19|20)\d\d\)|\b(?:19|20)\d\d[;.]",
                               " ".join(x.text for x in lines[idx:idx + 12]))) >= 2:
            flush_para()
            cur = Section(title="References", kind="references")
            head_size[id(cur)] = l.size
            head_style[id(cur)] = _style(l)
            sections.append(cur)
            cur_sub = None
            dangling.clear()
            body = small_body
        if not small_zone and l.size < main_body - 0.5 and len(l.words) < 9 and not in_table and \
                (cur is None or cur.kind not in ("references", "acknowledgments", "supplementary", "methods")):
            # Text inside a plot (axis titles, a legend box headed "Methods") comes as a cluster
            # of short lines in small type; a real heading in small type is followed by prose.
            near = [x for x in lines[max(0, idx - 3):idx] + lines[idx + 1:idx + 4]
                    if x.page == l.page and id(x) not in consumed]
            if sum(1 for x in near if x.size < main_body - 0.5 and
                   (len(x.words) < 9 or x.size < main_body - 2)) >= 4:
                continue            # (`last` stays: the paragraph around the plot carries on)
        low = re.sub(r"^[\dIVX.\s]+", "", text.lower()).strip(" .:")
        keyword_head = low in MAJOR_WORDS and new_block and l.size >= main_body - 3 and \
            (l.bold or l.size >= body + 0.4 or text.isupper() or len(text.split()) <= 4)

        if keyword_head and low in ("background", "introduction", "abstract", "main") and \
                any(x.kind in ("results", "discussion", "methods") for x in sections):
            keyword_head = False       # the word again later on (a figure label), not the section
            if len(text.split()) <= 2:
                last = l
                continue
        # Drop small text (in-figure labels, footnotes, table cells) and lone glyphs.
        if l.fig > 0.5 and len(l.words) < 9 and not keyword_head:
            last = l
            continue          # a label inside a figure
        in_refs = cur is not None and cur.kind == "references" and not cur_sub
        if not keyword_head and len(text) <= 2:
            last = l
            continue
        if not keyword_head and l.size < body - 1.2 and not (in_refs and l.size >= body - 3.5):
            last = l
            continue
        if DOI_LINE_RE.match(text) or (BOILERPLATE_RE.search(text) and
                                       (len(text.split()) < 20 or re.match(r"^(?:©|\(c\))", text)
                                        or re.search(r"ISSN|www\.", text))):
            last = l
            continue

        level = 1 if keyword_head else (
            _looks_like_heading(l, body, last, nxt) if new_block or l.bold else 0)
        if level and not keyword_head and not new_block and last is not None and last.kind != "heading" \
                and abs(l.size - last.size) < 0.3 and len(last.words) >= 5 \
                and not re.search(r"[.!?:)\]]$", last.text.strip()):
            # Bold type picking up in the middle of a sentence (a bold abstract with a few
            # words in another font) is still that sentence, not a heading.
            level = 0
        if level and not keyword_head and len(l.words) <= 7 and any(
                0 <= r[1] - l.bottom < 30 and l.x0 >= r[0] - 5 and l.x1 <= r[2] + 5
                for r in page_regions.get(l.page) or []) and \
                not (nxt is not None and nxt.page == l.page and 0 <= nxt.top - l.bottom < 1.5 * l.height
                     and len(nxt.words) >= 6):
            last = l
            continue               # a panel title sitting on top of a drawing
        if level and not keyword_head and l.bold_prefix and not l.bold and \
                len(text) - len(l.bold_prefix) > 3:
            level = 0              # a run-in heading with text after it; handled below
        if (level or keyword_head) and l.page == first_page and not sections and len(text.split()) <= 2 \
                and low in ("method", "methods", "software", "research", "resource", "review",
                            "article", "letter", "report", "brief report", "short communication"):
            last = l
            continue               # the article-type banner ("METHOD"), not a section
        if level and not keyword_head and len(text.split()) <= 3 and \
                (l.top < 0.08 * heights[l.page] or l.bottom > 0.94 * heights[l.page]) and \
                low in ("article", "articles", "review", "reviews", "review article", "research article",
                        "research", "resource", "letter", "letters", "report", "reports", "analysis",
                        "perspective", "perspectives", "brief communication", "technical report",
                        "open access", "article in press", "method", "software", "short report"):
            last = l
            continue               # a running banner at the page edge ("ARTICLE"), on any page
        if level and not keyword_head and l.page == first_page and (
                (paper.authors and paper.authors[0].split()[-1] in text and len(text.split()) <= 14)
                or (not sections and _looks_like_name(text))):
            if not paper.authors:
                paper.authors = [text.strip()]
            last = l
            continue               # the author line, set in a heading-like style
        if level and not keyword_head and cur is not None and \
                cur.kind in ("references", "figure_legends", "abstract"):
            if cur.kind == "abstract":
                # Abstracts have no subsections, so styled lines there are text. A clearly
                # larger heading, though, is the first section of the paper.
                level = level if l.size >= body + 0.9 and len(text.split()) <= 12 else 0
            else:
                last = l
                continue           # stray bold text (figure labels) inside references / legends
        if level and not keyword_head and l.page == first_page and len(text.split()) <= 9 and re.search(
                r"\b(?:University|Universit[éa]t|Institute|Department|College|School of|Hospital|Laborator(?:y|ies)|"
                r"Center for|Centre for)\b|@\w+\.", text):
            last = l
            continue               # an affiliation or e-mail line in the author block
        if level and paper.journal and re.sub(r"\W+", "", text.lower()) == re.sub(r"\W+", "", paper.journal.lower()):
            last = l
            continue               # the journal's name, printed as a banner
        if level and paper.title and len(text) > 12 and \
                re.sub(r"\W+", "", text.lower()) in re.sub(r"\W+", "", paper.title.lower()):
            last = l
            continue               # the title repeated on a later page
        if level:
            # Merge a heading that wraps onto two lines.
            if last is not None and last.kind == "heading" and abs(l.size - last.size) < 0.3 \
                    and l.font == last.font and last.text.lower().strip(" .:") not in MAJOR_WORDS \
                    and l.top - last.bottom < l.height * 1.2 and target() is not None and not para \
                    and not target().paragraphs and not target().subsections and not keyword_head \
                    and not re.match(r"\d{1,2}\.\d{1,2}\.?\s+[A-Z]", text):     # "3.1 ..." starts its own
                t = target()
                t.title = _join_title(t.title, text)
                if t is cur and not cur_sub:
                    t.kind = classify_heading(t.title)
                l.kind = "heading"
                last = l
                continue
            flush_para()
            title = _fix_primes(text)          # first, so "3 ′ UTR ..." is not read as section 3
            title = re.sub(r"^(?:\d{1,2}(?:\.\d{1,2}){0,2}\.?|[IVX]{1,4}\.)\s+(?![′'’]|UTR|untranslated|end\b|prime)",
                           "", title).strip(" .:")
            title = _fix_ligatures(_fix_hyphen_slips(title, vocab))
            if (title.isupper() and title.lower() in MAJOR_WORDS) or \
                    len(re.findall(r"[a-z][A-Z]", title)) >= 2 and title.lower() in MAJOR_WORDS:
                title = title.capitalize()      # also small caps that extract as "acKNOWleDGMeNts"
            kind = classify_heading(title)
            cur_size = head_size.get(id(cur), 0) if cur else 0
            if keyword_head or cur is None:
                is_major = True
            elif review_major is not None:
                is_major = _style(l) == review_major
            elif cur_size > l.size + 0.5:
                is_major = False
            elif _style(l) == head_style.get(id(cur)):
                is_major = True        # set exactly like the current top-level heading: a sibling
            elif cur.title.lower() in MAJOR_WORDS and l.size <= cur_size + 0.3 and kind == "other":
                is_major = False
            elif re.match(r"^\d{1,2}\.?\s", text) and not re.match(r"^\d+\.\d", text):
                is_major = True
            else:
                is_major = level == 1 and l.size >= cur_size - 0.3
            if is_major:
                cur = Section(title=title, kind=kind)
                head_size[id(cur)] = l.size
                head_style[id(cur)] = _style(l)
                sections.append(cur)
                cur_sub = None
            else:
                cur_sub = Section(title=title, kind=cur.kind)
                cur.subsections.append(cur_sub)
            heading_since_dangling[0] = True
            l.kind = "heading"
            last = l
            continue

        # A run-in heading that wrapped: the first line was taken as a heading,
        # and this line starts with the rest of it in the same bold font.
        if l.bold_prefix and last is not None and last.kind == "heading" and cur_sub is not None \
                and not cur_sub.paragraphs and not para and l.page == last.page \
                and 0 <= l.top - last.bottom < 1.3 * l.height \
                and (l.words[0]["fontname"] == last.words[0]["fontname"]
                     or (_is_bold(l.words[0]["fontname"]) and _is_bold(last.words[0]["fontname"]))):
            cur_sub.title = (cur_sub.title + " " + l.bold_prefix).strip(" .:")
            rest = text[len(l.bold_prefix):].strip()
            para = [rest] if rest else []
            l.kind = "body"
            last = l
            continue

        # Run-in bold heading ("Polysome profiling. We measured ...").
        after_head = last is not None and last.kind == "heading"
        para_start = not para or bool(_ENDS.search(para[-1]))
        if l.bold_prefix and (new_block or after_head or para_start) and cur is not None and l.run < 3 \
                and cur.kind not in ("references", "abstract"):
            flush_para()
            title = l.bold_prefix.strip(" .:")
            cur_sub = Section(title=title, kind=cur.kind)
            cur.subsections.append(cur_sub)
            rest = text[len(l.bold_prefix):].strip()
            para = [rest] if rest else []
            last = l
            continue

        if body == main_body and l.size <= main_body - 0.9 and l.top > 0.72 * heights[l.page] \
                and foot_words.get((l.page, l.col), 999) <= 130 \
                and not (cur is not None and cur.kind in ("references", "acknowledgments")):
            last = l
            continue               # footnotes under the text: addresses, licence, "published online"
        # Paragraph breaks: vertical gap or first-line indent.
        indent = last is not None and l.page == last.page and l.col == last.col and \
            l.x0 - last.x0 > body * 0.6 and l.x0 - last.x0 < body * 4 and last.kind != "heading"
        if dropcap and dropcap[1] == l.page and text[:1].islower() and abs(l.size - body) < 1.5:
            text = dropcap[0] + text
            dropcap.clear()
        if new_block or indent:
            flush_para()
            # Resume a paragraph that was interrupted by a page break, box or figure.
            open_end = dangling and re.search(
                r"\b(?:the|a|an|of|and|or|in|to|with|for|by|on|at|from|that|which|as|is|are|was|"
                r"were|between|into|than|its|their|this|these)$", dangling[1])
            col_top = dangling and l.top < 0.25 * heights[l.page] and \
                (l.page != dangling[2] or l.col != dangling[5])
            if heading_since_dangling[0]:
                open_end = col_top = False     # across a heading, only a lowercase start counts
            if dangling and new_block and (re.match(r"^[a-z(]", text) or open_end or col_top) \
                    and l.page - dangling[2] <= 1 \
                    and not (cur is not None and cur.kind == "references") \
                    and not re.match(r"^(?:eLife|mRNA|miRNA|lncRNA|iPSC|e\.g\.)\b", text) \
                    and abs(l.size - body) < 0.6:
                sec, prev_text, _, saved_cur, saved_sub, _ = dangling
                if sec.paragraphs and sec.paragraphs[-1] == prev_text:
                    sec.paragraphs.pop()
                    resume[:] = [sec]
                    cur, cur_sub = saved_cur, saved_sub   # back to the main text flow
                    para = [prev_text]
                    dangling.clear()
        para.append(text)
        l.kind = "body"
        last = l

    flush_para()
    flush_caption()

    # Abstract: a section titled Abstract/Summary, else the longest front-matter paragraph.
    for s in sections:
        if s.kind == "abstract" and s.paragraphs:
            paper.abstract = " ".join(s.paragraphs)
            break
    if not paper.abstract:
        # Front matter, plus anything in untitled/odd sections before the first real section.
        pool = list(front[0])
        for s in sections:
            if s.kind != "other":
                break
            for sec in s.walk():
                pool.extend(sec.paragraphs)
        if any(len(p.split()) >= 60 for p in front[0]):
            pool = list(front[0])          # text above the first heading
        elif not has_standard:
            # Reviews: look no further than the first section (often under a banner heading).
            first = next((x for x in sections if x.kind == "other"), None)
            pool = list(front[0]) + ([p for sec in first.walk() for p in sec.paragraphs][:3] if first else [])
        labelled = [p for p in pool if re.match(r"^(?:Abstract|ABSTRACT|Summary|SUMMARY)\b", p)
                    and len(p.split()) >= 40]
        firsts = [p for p in front[0] if len(p.split()) >= 60 and not _front_matter_junk(p)]
        cand = labelled or [p for p in pool if len(p.split()) >= 80]
        if cand or firsts:
            # A labelled abstract wins; otherwise the first substantial paragraph above
            # the first heading; otherwise the longest early paragraph.
            paper.abstract = max(labelled, key=len) if labelled else \
                (firsts[0] if firsts else max(cand, key=len))
            for s in sections:      # don't read it twice
                for sec in s.walk():
                    if paper.abstract in sec.paragraphs:
                        sec.paragraphs.remove(paper.abstract)
    if boxes:
        # Boxes are read after the main text, before the methods and back matter.
        at = next((i for i, x in enumerate(sections)
                   if x.kind in ("methods", "references", "acknowledgments", "supplementary")), len(sections))
        sections[at:at] = boxes
    paper.sections = [s for s in sections if s.kind != "abstract" or not paper.abstract
                      or " ".join(s.paragraphs) != paper.abstract]
    _rejoin_split_paragraphs(sections)
    if table_prose > 250:
        paper.warnings.append(f"About {table_prose} words of sentence-like text were skipped as table content. "
                              "That is expected for tables with long text cells; if the text after a "
                              "table seems to be missing, this is where it went.")
    for s in paper.sections:
        _prune_subsections(s)
    # A very short "heading" that interrupts a sentence is a label from a figure
    # (an axis title, a gene name), not a heading: put the text back together.
    for s in paper.sections:
        i = 0
        while i < len(s.subsections):
            sub = s.subsections[i]
            host = s.subsections[i - 1] if i > 0 else s
            before = host.paragraphs[-1] if host.paragraphs else ""
            if len(sub.title.split()) <= 3 and sub.paragraphs and before and not sub.subsections \
                    and not re.search(r"[.!?:)\]\"”’]$", before.strip()) \
                    and sub.title.lower().strip(" .:") not in MAJOR_WORDS:
                host.paragraphs[-1] = _join_lines([before, sub.paragraphs[0]], vocab)
                host.paragraphs.extend(sub.paragraphs[1:])
                del s.subsections[i]
                continue
            i += 1

    for sec in paper.sections:
        if sec.kind == "digest":         # the publisher's summary page: keep the points, not the credits
            sec.paragraphs = [p for p in sec.paragraphs if not re.search(
                r"Correspondence\b|Lead Contact|doi\.org/|^[A-Z][\w’'-]+ et al\., (?:19|20)\d\d, |"
                r"\bGraphical Abstract\b|^Authors\b|\bSee also\b", p)]
    if paper.title:
        paper.title = _mend_breaks(_fix_ligatures(paper.title), vocab)
        paper.title = re.sub(r"\b([35]) ?[’'] ?(?=UTR|untranslated|end\b)", r"\1′ ", paper.title)

    def polish(sec):
        t = _mend_breaks(_fix_ligatures(_fix_primes(sec.title)).strip(), vocab)
        t = re.sub(r"\b([35]) ?[’'] ?(?=UTR|untranslated|end\b|splice|ss\b)", r"\1′ ", t)
        if re.match(r"[a-z]{3,}\b", t) and not re.match(r"[a-z]+[A-Z0-9]", t.split()[0]):
            t = t[0].upper() + t[1:]            # "acknowledgements" set in small caps
        sec.title = t
        for sub in sec.subsections:
            polish(sub)
    for s in paper.sections:
        polish(s)
    # "Results" printed in the same style as its own subheadings: the headings that
    # follow an empty Results (up to the next standard section) belong to it.
    nested: list[Section] = []
    seen_results = False
    back_matter = False
    for s in paper.sections:
        seen_results = seen_results or s.kind in ("results", "discussion", "conclusion")
        host = nested[-1] if nested else None
        if seen_results and s.kind in ("methods", "references", "acknowledgments", "supplementary"):
            back_matter = True
        if host is not None and s.kind == "other" and back_matter and host.kind != "methods":
            # After the paper proper has ended, odd headings ("Authors' disclosures",
            # "Note", "Consent") are back matter, not something to read out.
            s.kind = "acknowledgments"
            for sub in s.subsections:
                sub.kind = "acknowledgments"
            nested.append(s)
        elif host is not None and s.kind == "other" and host.kind == "methods" and seen_results:
            # Untitled-kind headings after Methods (reagents, protocols) are methods too.
            s.kind = "methods"
            for sub in s.subsections:
                sub.kind = "methods"
            if host.title.lower().strip() in MAJOR_WORDS and not s.subsections:
                host.subsections.append(s)
            else:
                nested.append(s)
        elif host is not None and s.kind == "other" and host.kind in ("results", "methods") \
                and not host.paragraphs and not s.subsections \
                and all(sub.kind == host.kind and not sub.subsections for sub in host.subsections) \
                and getattr(host, "_adopting", not host.subsections):
            host._adopting = True
            s.kind = host.kind
            host.subsections.append(s)
        else:
            nested.append(s)
    for s in nested:
        s.__dict__.pop("_adopting", None)
    paper.sections = nested
    paper.sections = [s for s in paper.sections
                      if s.subsections or sum(len(p.split()) for p in s.paragraphs) >= 15
                      or (s.paragraphs and s.kind in ("references", "acknowledgments"))]
    # Many journals (Genome Research, PNAS, Nature) print the introduction without a heading.
    # Collect text that comes before the first recognised section and call it the Introduction.
    first_known = next((i for i, s in enumerate(paper.sections) if s.kind != "other"),
                       len(paper.sections))
    lead = paper.sections[:first_known]
    has_intro = any(s.kind == "introduction" for s in paper.sections)
    # A first-page paragraph cut off by the affiliations at the foot of the page carries on at
    # the top of the next page, starting in lower case: put the two halves together.
    fr = front[0]
    i = 0
    while i < len(fr):
        if len(fr[i].split()) >= 25 and not _ENDS.search(fr[i]) and not _front_matter_junk(fr[i]) \
                and fr[i][:120] not in paper.abstract:
            j = next((k for k in range(i + 1, min(i + 5, len(fr))) if re.match(r"[a-z]", fr[k])
                      and not _front_matter_junk(fr[k])), None)
            if j is not None:
                fr[i] = fr[i] + " " + fr.pop(j)
                continue
        i += 1
    pool = [p for p in front[0]]
    for x in lead:
        for sec in x.walk():
            pool.extend(sec.paragraphs)
    abstract_core = re.sub(r"^(abstract|summary)[\s.:]+", "", paper.abstract, flags=re.I)[:200]
    intro = [p for p in pool if len(p.split()) >= 25 and not _front_matter_junk(p)
             and abstract_core[:120] not in p and p[:120] not in paper.abstract]
    if review_major is not None or (not has_standard and len(lead) > 2):
        # A review: keep its own headings; text before the first one is the introduction.
        opening = [p for p in front[0] if len(p.split()) >= 25 and not _front_matter_junk(p)
                   and abstract_core[:120] not in p and p[:120] not in paper.abstract]
        while paper.sections and paper.sections[0].kind == "other" and \
                len(paper.sections[0].all_text().split()) < 40:
            paper.sections.pop(0)          # title-page lines styled like headings
        if not has_intro and sum(len(p.split()) for p in opening) >= 50:
            paper.sections.insert(0, Section(title="Introduction", kind="introduction",
                                             paragraphs=opening))
    elif not has_intro and sum(len(p.split()) for p in intro) >= 120 and first_known < len(paper.sections):
        paper.sections = [Section(title="Introduction", kind="introduction", paragraphs=intro)] + \
            paper.sections[first_known:]
        paper.warnings.append("The introduction had no heading; text before the first section "
                              "is shown as 'Introduction'.")
    elif lead and sum(len(x.all_text().split()) for x in lead) < 250:
        paper.sections = paper.sections[first_known:]
    if has_intro and paper.abstract and paper.sections and paper.sections[0].kind == "introduction" \
            and paper.sections[0].title.lower().strip() not in ("introduction", "main"):
        # A lead-in paragraph between the abstract and a first heading such as "Background".
        opening = [p for p in front[0] if len(p.split()) >= 50 and not _front_matter_junk(p)
                   and _readable(p)
                   and abstract_core[:120] not in p and p[:120] not in paper.abstract]
        if opening and paper.sections[0].paragraphs[:1] != opening[:1]:
            paper.sections[0].paragraphs[:0] = opening
    if paper.sections and paper.sections[0].kind == "introduction":
        _rejoin_split_paragraphs(paper.sections[:1])     # an unheaded introduction is assembled late
    paper.abstract = re.sub(r"^(?:(?:abstract|summary)\b)?[\s.:|]+", "", paper.abstract, flags=re.I)
    # Manuscripts put each figure on a page of its own, labelled just "Figure 3",
    # with the legends (if any) elsewhere in the text.
    label_pages: dict[str, int] = {}
    for pg, pl in by_page.items():
        regs = page_regions.get(pg) or []
        if not regs:
            continue
        for l in pl:
            m = re.fullmatch(r"(?:Figure|Fig\.?|FIGURE)\s*(\d{1,2})\.?", l.text.strip())
            if m and (l.top < 0.2 * heights[pg] or l.bottom > 0.85 * heights[pg]):
                label_pages.setdefault("Figure " + m.group(1), pg)
    for key, pg in label_pages.items():
        if key not in figures:
            figures[key] = Figure(label=key, caption="")
            cap_page[key] = (pg, heights[pg])
        elif not page_regions.get(cap_page.get(key, (None, 0))[0]):
            cap_page[key] = (pg, heights[pg])
    paper.figures = sorted(figures.values(), key=_fig_sort_key)
    for f in paper.figures:
        if f.label in cap_page:
            pg, top = cap_page[f.label]
            f.page = pg
            regs = page_regions.get(pg) or []
            if regs and pg not in rotated_pages:
                # Prefer drawings above the caption; otherwise take them all.
                above = [r for r in regs if r[3] <= top + 5] or regs
                f.bbox = [min(r[0] for r in above), min(r[1] for r in above),
                          max(r[2] for r in above), max(r[3] for r in above)]

    found = [s for s in paper.sections if s.kind != "other"]
    if not found:
        paper.warnings.append("No standard section headings recognised; the paper is shown as "
                              "untitled blocks. The JATS XML version will be more accurate.")
    if paper.sections and not any(s.kind == "references" for s in paper.sections):
        paper.warnings.append("No References section found; citations may remain in the text.")
    return paper


_JUNK_RE = re.compile(
    # Capitalised on purpose: "the university", "we received" and "accepted" are ordinary prose.
    r"\b(?:University|UNIVERSITY|Department|DEPARTMENT|Institute|INSTITUTE|Laboratory of|School of|Hospital|"
    r"Center for|Centre for|[Cc]orrespond|[Ee]-?mail|[Tt]hese authors contributed|[Ee]qual contribution|"
    r"[Pp]resent address|ORCID|Received|RECEIVED|Accepted|ACCEPTED|[Pp]ublished online|[Kk]eywords|KEYWORDS|"
    r"Edited by|Reviewed by|Article history|ARTICLE HISTORY)\b|@")


def _front_matter_junk(p: str) -> bool:
    """Affiliations, author lists and article metadata that sit above the introduction."""
    words = p.split()
    if p.count(",") >= 4 and sum(w[:1].isupper() or w in ",&" for w in words) > 0.75 * len(words):
        return True                    # a list of names
    marks = len(_JUNK_RE.findall(p))
    hits = marks + len(re.findall(r"www\.|https?:", p))
    # Web addresses in a long paragraph of prose ("mRNAs listed at http://...") are not metadata.
    return (hits >= 2 and hits >= len(words) / 50 and (marks or len(words) < 60)) \
        or (hits == 1 and len(words) < 60)


_ENDS = re.compile(r"[.!?:;)\]\"”’]$")
_LOWER_OK = re.compile(r"^(?:mRNAs?|uORFs?|miRNAs?|lncRNAs?|siRNAs?|shRNAs?|cDNAs?|tRNAs?|rRNAs?|snRNAs?|"
                       r"eIF\w*|p\d+|i[A-Z]\w*|[a-z]+[A-Z0-9]\w*|[a-z]-\w+|de novo|in (?:vivo|vitro|situ|silico))\b")


def _rejoin_split_paragraphs(sections: list[Section]) -> None:
    """Stitch paragraphs that a page break, figure or box cut in two.

    A paragraph that starts with a lowercase word continues an earlier one
    that stopped without closing punctuation. The pieces can be a few
    paragraphs apart, or on either side of a heading that the page layout
    put between them.
    """
    flat: list[tuple[Section, str]] = []
    for s in sections:
        if s.kind in ("references", "figure_legends", "box"):
            continue
        for sec in s.walk():
            for p in sec.paragraphs:
                flat.append((sec, p))
    removed: set[int] = set()
    texts = [p for _, p in flat]
    for i, (sec, p) in enumerate(flat):
        if not re.match(r"^[a-z(]", p) or _LOWER_OK.match(p):
            continue
        for j in range(i - 1, max(-1, i - 5), -1):
            if j in removed:
                continue
            if not _ENDS.search(texts[j]) and len(texts[j].split()) > 8:
                joined = texts[j]
                if joined.endswith("-") and re.match(r"^[a-z]", p):
                    joined = joined[:-1] + p
                else:
                    joined = joined + " " + p
                texts[j] = joined
                removed.add(i)
                break
    # A paragraph that stops mid-sentence is continued by the next one in the same
    # section, even when that begins with a capital (a gene name, a number).
    for i in range(len(flat) - 1):
        if i in removed or (i + 1) in removed or flat[i][0] is not flat[i + 1][0]:
            continue
        a, b = texts[i], texts[i + 1]
        if len(a.split()) > 12 and not _ENDS.search(a) and re.search(r"[a-z0-9,]$|[A-Z0-9]$", a) \
                and len(b.split()) > 3:
            texts[i + 1] = (a[:-1] + b) if a.endswith("-") and b[:1].islower() else (a + " " + b)
            removed.add(i)
    # Write the results back.
    by_sec: dict[int, list[str]] = defaultdict(list)
    order: dict[int, Section] = {}
    for i, (sec, _) in enumerate(flat):
        order[id(sec)] = sec
        if i not in removed:
            by_sec[id(sec)].append(texts[i])
    for sid, sec in order.items():
        sec.paragraphs = by_sec.get(sid, [])


def _prune_subsections(sec: Section) -> None:
    """Drop empty or tiny subsections (usually stray figure labels).

    Their text, if any, is merged into the previous subsection or the parent,
    so nothing the authors wrote is lost.
    """
    kept: list[Section] = []
    for sub in sec.subsections:
        _prune_subsections(sub)
        words = sum(len(p.split()) for p in sub.paragraphs)
        if not sub.subsections and words < 25 and sec.kind not in ("references",):
            dest = kept[-1] if kept else sec
            dest.paragraphs.extend(sub.paragraphs)
            continue
        kept.append(sub)
    sec.subsections = kept


def _fig_sort_key(f: Figure):
    child = re.match(r"Figure (\S+) supplement (\d+)", f.label)
    if child:
        return (3, int(re.sub(r"\D", "", child.group(1)) or 0), child.group(2).zfill(3))
    num = f.label.split()[-1]
    supp = 2 if f.label.startswith("Extended") else int(num.upper().startswith("S"))
    digits = re.sub(r"\D", "", num) or "0"
    return (supp, int(digits), num)
