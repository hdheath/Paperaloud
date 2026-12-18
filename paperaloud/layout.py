"""Reading order for one PDF page, by recursive XY-cut.

A page is a set of words (boxes). To find the order a person reads them in:

1. Cut the set into horizontal strips wherever there is vertical white space.
2. Merge neighbouring strips that share a vertical white "river" (a column
   gutter). A strip with no river, such as a full-width title or figure,
   stays separate and acts as a barrier between layouts.
3. A merged group with a river is cut vertically there, and each side is
   handled the same way again. A group with no river is a single column
   and is read top to bottom.

This copes with pages whose layout changes partway down: two columns under
a full-width abstract, a narrow text column beside a wide figure and legend,
three columns, margin notes, and so on.

Drawings (figure regions) are treated as single opaque boxes so the labels
inside a plot cannot confuse the cuts.
"""
from __future__ import annotations

MIN_GUTTER = 7.0      # narrowest white river (points) accepted as a column gap
MAX_DEPTH = 12


def _yspan(w):
    """Vertical extent, shrunk so tightly-leaded lines do not touch."""
    h = w["bottom"] - w["top"]
    return w["top"] + 0.25 * h, w["bottom"] - 0.25 * h


def _strips(boxes):
    """Group boxes into horizontal strips separated by white space."""
    items = sorted(boxes, key=lambda w: _yspan(w)[0])
    strips, cur, cur_bottom = [], [], None
    for w in items:
        t, b = _yspan(w)
        if cur and t > cur_bottom:
            strips.append(cur)
            cur = []
            cur_bottom = None
        cur.append(w)
        cur_bottom = b if cur_bottom is None else max(cur_bottom, b)
    if cur:
        strips.append(cur)
    return strips


def _free(boxes, lo, hi):
    """White intervals in [lo, hi] not covered by any box."""
    spans = sorted((w["x0"], w["x1"]) for w in boxes)
    out, x = [], lo
    for a, b in spans:
        if a > x:
            out.append((x, a))
        x = max(x, b)
    if hi > x:
        out.append((x, hi))
    return out


def _intersect(f1, f2):
    out, i, j = [], 0, 0
    while i < len(f1) and j < len(f2):
        lo, hi = max(f1[i][0], f2[j][0]), min(f1[i][1], f2[j][1])
        if hi > lo:
            out.append((lo, hi))
        if f1[i][1] < f2[j][1]:
            i += 1
        else:
            j += 1
    return out


def _interior(interval, minx, maxx):
    return interval[0] > minx + 0.5 and interval[1] < maxx - 0.5


def _wide(intervals, gutter):
    return [iv for iv in intervals if iv[1] - iv[0] >= gutter]


def xy_order(boxes, gutter: float = MIN_GUTTER, depth: int = 0) -> list[list]:
    """Return the boxes as an ordered list of leaves (single-column runs)."""
    if not boxes:
        return []
    if len(boxes) == 1 or depth > MAX_DEPTH:
        return [sorted(boxes, key=lambda w: (w["top"], w["x0"]))]
    lo = min(w["x0"] for w in boxes)
    hi = max(w["x1"] for w in boxes)

    # Strips, then groups of strips that share a river.
    groups = []      # each: [boxes, free intervals, minx, maxx, number of strips]
    for strip in _strips(boxes):
        f = _free(strip, lo, hi)
        sminx = min(w["x0"] for w in strip)
        smaxx = max(w["x1"] for w in strip)
        if groups:
            g = groups[-1]
            common = _wide(_intersect(g[1], f), gutter)
            if any(_interior(iv, g[2], g[3]) or _interior(iv, sminx, smaxx) for iv in common):
                g[0].extend(strip)
                g[1] = _intersect(g[1], f)
                g[2], g[3] = min(g[2], sminx), max(g[3], smaxx)
                g[4] += 1
                continue
        groups.append([list(strip), f, sminx, smaxx, 1])

    def rivers_of(g):
        need = gutter if g[4] >= 3 else 2.5 * gutter
        return [iv for iv in _wide(g[1], need) if _interior(iv, g[2], g[3])]

    if len(groups) > 1:
        out, run = [], []
        for g in groups:
            if rivers_of(g):
                if run:
                    out.append(sorted(run, key=lambda w: (round(w["bottom"]), w["x0"])))
                    run = []
                out.extend(xy_order(g[0], gutter, depth + 1))
            else:
                run.extend(g[0])       # consecutive single-column strips are one flow
        if run:
            out.append(sorted(run, key=lambda w: (round(w["bottom"]), w["x0"])))
        return out

    g = groups[0]
    # One or two rows can have a wide gap by chance (justified text); ask for a
    # clearly wider river before calling that a column break.
    rivers = rivers_of(g)
    if not rivers:
        return [sorted(boxes, key=lambda w: (round(w["bottom"]), w["x0"]))]
    a, b = max(rivers, key=lambda iv: iv[1] - iv[0])
    mid = (a + b) / 2
    left = [w for w in boxes if (w["x0"] + w["x1"]) / 2 < mid]
    right = [w for w in boxes if (w["x0"] + w["x1"]) / 2 >= mid]
    if not left or not right:
        return [sorted(boxes, key=lambda w: (round(w["bottom"]), w["x0"]))]
    return xy_order(left, gutter, depth + 1) + xy_order(right, gutter, depth + 1)
