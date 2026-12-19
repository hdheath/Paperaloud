#!/usr/bin/env python3
"""Find text that a PDF parse silently dropped.

For every prose-like line on every page (seven words or more, mostly letters), check whether
its four-word sequences turn up anywhere in the parse: title, abstract, sections, references,
figure legends. Pages where a lot is missing are listed, and --show prints the missing lines.

Tables, boxes, author lists and affiliations are left out on purpose, so they show up here;
what you are looking for is ordinary paragraphs of the paper among the missing lines.

    python scripts/coverage.py paper.pdf                 # one line per paper
    python scripts/coverage.py papers/*.pdf
    python scripts/coverage.py paper.pdf --show 4        # missing lines on page 4
"""
import argparse
import logging
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
logging.getLogger("pdfminer").setLevel(logging.ERROR)
import paperaloud.pdf as P  # noqa: E402


def toks(t):
    return re.findall(r"[a-z]{2,}", t.lower())


def grams(w, n=4):
    return [" ".join(w[i:i + n]) for i in range(len(w) - n + 1)]


def prose(t):
    return len(t.split()) >= 7 and sum(c.isalpha() or c == " " for c in t) > 0.8 * len(t)


def measure(path):
    """Return (percent found, {page: (found, total, [missing lines])})."""
    raw = {}
    orig = P._order_page

    def hook(i, *a, **k):
        lines = orig(i, *a, **k)
        raw[i] = [l.text for l in lines]
        return lines

    P._order_page = hook
    try:
        p = P.parse_pdf(path)
    finally:
        P._order_page = orig
    ours = " ".join([p.title, p.abstract, " ".join(p.authors)]
                    + [sec.title + " " + " ".join(sec.paragraphs) for s in p.sections for sec in s.walk()]
                    + [f.caption for f in p.figures])
    have = set(grams(toks(ours)))
    pages, tot, hit = {}, 0, 0
    for n in sorted(raw):
        found = total = 0
        missing = []
        for t in raw[n]:
            if not prose(t):
                continue
            g = grams(toks(t))
            h = sum(x in have for x in g)
            found += h
            total += len(g)
            if g and h < 0.5 * len(g):
                missing.append(t)
        pages[n + 1] = (found, total, missing)
        tot += total
        hit += found
    return 100 * hit / max(1, tot), pages


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pdfs", nargs="+")
    ap.add_argument("--show", type=int, default=None, metavar="PAGE", help="print the missing lines on this page")
    ap.add_argument("--min-missing", type=int, default=150,
                    help="list a page when this many word sequences are missing (default 150)")
    a = ap.parse_args()
    for f in a.pdfs:
        try:
            pct, pages = measure(f)
        except Exception as e:      # report and keep going
            print(f"{os.path.basename(f)[:44]:44} could not be read: {e}")
            continue
        worst = [f"p{n}:{100 * fo // max(1, to)}% (-{to - fo})" for n, (fo, to, _) in pages.items()
                 if to - fo > a.min_missing]
        print(f"{os.path.basename(f)[:44]:44} {pct:5.1f}%  {'  '.join(worst)}", flush=True)
        if a.show:
            for t in pages.get(a.show, (0, 0, []))[2]:
                print("   ", t[:110])


if __name__ == "__main__":
    main()
