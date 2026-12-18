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
    pending = []     # one-sided strips (a heading, a short last line) not yet placed

    def absorb(g, strip, f, sminx, smaxx):
        g[0].extend(strip)
        g[1] = _intersect(g[1], f)
        g[2], g[3] = min(g[2], sminx), max(g[3], smaxx)
        g[4] += 1

    prev_bottom = None
    for strip in _strips(boxes):
        f = _free(strip, lo, hi)
        sminx = min(w["x0"] for w in strip)
        smaxx = max(w["x1"] for w in strip)
        stop = min(w["top"] for w in strip)
        sbottom = max(w["bottom"] for w in strip)
        # After a clear vertical gap, a strip may open a new layout even if it also
        # fits the one above (a heading beside the first line of the next column).
        after_gap = prev_bottom is not None and stop - prev_bottom > 1.2 * (sbottom - stop)
        prev_bottom = sbottom
        item = (strip, f, sminx, smaxx)
        if not groups:
            groups.append([list(strip), f, sminx, smaxx, 1])
            continue
        g = groups[-1]
        gf, gmin, gmax = g[1], g[2], g[3]
        for p in pending:                 # strips waiting to be placed count as part of the group
            gf = _intersect(gf, p[1])
            gmin, gmax = min(gmin, p[2]), max(gmax, p[3])
        common = _wide(_intersect(gf, f), gutter)
        fits_group = any(_interior(iv, gmin, gmax) or _interior(iv, sminx, smaxx) for iv in common)
        two_sided = any(_interior(iv, sminx, smaxx) for iv in common)
        if fits_group and two_sided and not after_gap:
            for p in pending:
                absorb(g, *p)
            pending = []
            absorb(g, *item)
        elif fits_group:
            # Text on one side of the river only. It may belong to this layout or
            # be the heading of the next one; wait for the next strip to decide.
            pending.append(item)
        else:
            # A new layout starts here. Trailing one-sided strips that share a river
            # with it (typically a heading) go with the new group.
            carry = []
            while pending:
                p = pending[-1]
                shared = _wide(_intersect(p[1], f), gutter)
                if any(_interior(iv, sminx, smaxx) for iv in shared):
                    carry.insert(0, pending.pop())
                else:
                    break
            for p in pending:
                absorb(g, *p)
            pending = []
            if carry:
                first = carry[0]
                ng = [list(first[0]), first[1], first[2], first[3], 1]
                for p in carry[1:]:
                    absorb(ng, *p)
                absorb(ng, *item)
                groups.append(ng)
            else:
                groups.append([list(strip), f, sminx, smaxx, 1])
    for p in pending:
        absorb(groups[-1], *p)

    def rivers_of(g):
        # A river counts only if several rows have text on both sides of it. One
        # justified line with a wide word gap, sitting under some short lines, is not
        # a column break. A very wide river needs less support.
        strips = _strips(g[0])
        out = []
        for iv in _wide(g[1], gutter):
            if not _interior(iv, g[2], g[3]):
                continue
            both = sum(1 for st in strips
                       if any(w["x1"] <= iv[0] + 0.5 for w in st) and any(w["x0"] >= iv[1] - 0.5 for w in st))
            if both >= 3 or (both >= 1 and iv[1] - iv[0] >= 2.5 * gutter) or \
                    (both == 0 and iv[1] - iv[0] >= 2.5 * gutter and len(strips) >= 4):
                out.append(iv)
        return out

    def halves(g):
        """Split a group at its widest river: (left boxes, right boxes, river)."""
        rv = rivers_of(g)
        if not rv:
            return None
        a, b = max(rv, key=lambda iv: iv[1] - iv[0])
        mid = (a + b) / 2
        left = [w for w in g[0] if (w["x0"] + w["x1"]) / 2 < mid]
        right = [w for w in g[0] if (w["x0"] + w["x1"]) / 2 >= mid]
        return (left, right, (a, b)) if left and right else None

    if len(groups) > 1:
        out, run = [], []
        skip = False
        for gi, g in enumerate(groups):
            if skip:
                skip = False
                continue
            if rivers_of(g):
                if run:
                    out.append(sorted(run, key=lambda w: (round(w["bottom"]), w["x0"])))
                    run = []
                # A left column that carries on below, squeezed beside a wide figure:
                #     AAAA  BBBB
                #     AA  [figure]
                # is read A, the narrow part of A, then B.
                up = halves(g)
                down = halves(groups[gi + 1]) if gi + 1 < len(groups) else None
                if up and down:
                    (l1, r1, (a1, b1)), (l2, r2, _) = up, down
                    l2_text = [w for w in l2 if "pseudo" not in w]
                    if l2_text and len(l2_text) == len(l2) and len(_strips(l2)) >= 3 \
                            and abs(min(w["x0"] for w in l2) - min(w["x0"] for w in l1)) <= 8 \
                            and max(w["x1"] for w in l2) <= a1 + 2 \
                            and min(w["x0"] for w in r2) < a1 and max(w["x1"] for w in r2) > b1:
                        out.extend(xy_order(l1, gutter, depth + 1))
                        out.extend(xy_order(l2, gutter, depth + 1))
                        out.extend(xy_order(r1, gutter, depth + 1))
                        out.extend(xy_order(r2, gutter, depth + 1))
                        skip = True
                        continue
                out.extend(xy_order(g[0], gutter, depth + 1))
            else:
                run.extend(g[0])       # consecutive single-column strips are one flow
        if run:
            out.append(sorted(run, key=lambda w: (round(w["bottom"]), w["x0"])))
        return out

    g = groups[0]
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
