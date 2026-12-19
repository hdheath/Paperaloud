#!/usr/bin/env python3
"""Score a parsed PDF against a trusted copy of the same paper's text.

    python scripts/compare_text.py paper.pdf reference.txt

The reference can be the publisher's or PubMed Central's full text saved as plain
text. Both texts are reduced to lowercase words (bare numbers dropped), and the score is the share of
six-word sequences they have in common:

- recall: how much of the reference the PDF parse recovered
- precision: how much of the parse is also in the reference

It is a strict measure. A changed hyphen or a dropped citation number breaks every
six-word sequence that touches it, and references usually include tables and
supplementary descriptions that paperaloud skips on purpose. With --missing, the
longest stretches of the reference that the parse lacks are printed.
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from paperaloud.pdf import parse_pdf  # noqa: E402

N = 6


def words(t: str) -> list[str]:
    # Bare numbers are left out: citation markers ("[12]", superscripts) differ between copies.
    return [w for w in re.findall(r"[a-z0-9]+", t.lower()) if not w.isdigit()]


def grams(w: list[str]) -> list[str]:
    return [" ".join(w[i:i + N]) for i in range(len(w) - N + 1)]


def parsed_text(pdf: str) -> str:
    p = parse_pdf(pdf)
    body = [sec.title + " " + " ".join(sec.paragraphs)
            for s in p.sections if s.kind != "references" for sec in s.walk()]
    return " ".join([p.title, p.abstract] + body + [f.caption for f in p.figures])


def score(ours: str, truth: str) -> tuple[float, float]:
    og, tg = grams(words(ours)), grams(words(truth))
    oset, tset = set(og), set(tg)
    recall = 100 * sum(g in oset for g in tg) / max(1, len(tg))
    precision = 100 * sum(g in tset for g in og) / max(1, len(og))
    return recall, precision


def missing(ours: str, truth: str, top: int = 5, min_len: int = 25) -> list[str]:
    oset = set(grams(words(ours)))
    w, run, out = words(truth), [], []
    for i in range(len(w) - N + 1):
        if " ".join(w[i:i + N]) not in oset:
            run.append(w[i])
        else:
            if len(run) > min_len:
                out.append(" ".join(run))
            run = []
    if len(run) > min_len:
        out.append(" ".join(run))
    return sorted(out, key=len, reverse=True)[:top]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pdf")
    ap.add_argument("reference", help="plain-text file with the trusted text")
    ap.add_argument("--missing", action="store_true", help="show the longest stretches the parse lacks")
    a = ap.parse_args()
    logging.getLogger("pdfminer").setLevel(logging.ERROR)
    ours = parsed_text(a.pdf)
    truth = Path(a.reference).read_text(encoding="utf-8", errors="replace")
    r, p = score(ours, truth)
    print(f"recall {r:.1f}%   precision {p:.1f}%   ({len(words(truth)):,} reference words, {len(words(ours)):,} parsed)")
    if a.missing:
        for m in missing(ours, truth):
            print("\nMISSING:", m[:400])
    return 0


if __name__ == "__main__":
    sys.exit(main())
