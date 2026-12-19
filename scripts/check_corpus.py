"""Run paperaloud over a folder of PDFs and print one health line per paper.

    python scripts/check_corpus.py ~/Zotero/storage --out /tmp/listen

Flags papers whose output probably needs a look: no standard sections,
short figure legends, missing figure numbers, or leftover citation debris.
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from paperaloud.pdf import parse_pdf  # noqa: E402
from paperaloud.render import build_script, to_text  # noqa: E402

DEBRIS = {
    "citations": r"\((?:[^()]{0,60})(?:19|20)\d\d[a-z]?\)|\[\d+(?:[,–-]\d+)*\]|\bet al\b",
    "fig pointers": r"\((?:Fig|Supplementa|Extended Data)[^)]{0,60}\)",
    "page debris": r"\(cid|©|Downloaded from|www\.|\bdoi\b|https?:",
    "glued words": r"\b[a-z]{24,}\b",
}


def check(path: Path, outdir: Path | None):
    t = time.time()
    p = parse_pdf(str(path))
    text = to_text(build_script(p))
    if outdir:
        (outdir / (path.stem + ".listen.txt")).write_text(text, encoding="utf-8")
    kinds = [s.kind for s in p.sections]
    issues = []
    for w in p.warnings:
        m = re.match(r"About (\d+) words of sentence-like text were skipped as table content", w)
        if m:
            issues.append(f"{m.group(1)} words skipped as table content")
    if not p.title:
        issues.append("no title")
    if not p.abstract:
        issues.append("no abstract")
    if not ({"results", "discussion", "methods"} & set(kinds)) and len(p.sections) < 3:
        issues.append("no section structure")
    nums = sorted(int(re.sub(r"\D", "", f.label) or 0) for f in p.figures if not f.supplementary)
    if nums and nums != list(range(1, nums[-1] + 1)):
        missing = sorted(set(range(1, nums[-1] + 1)) - set(nums))
        issues.append(f"missing figure(s) {missing}")
    short = [f.label.split()[-1] for f in p.figures if 0 < len(f.caption.split()) < 8]
    if p.figures and not any(f.caption for f in p.figures):
        issues.append("figures have no legends in this PDF")
    if short:
        issues.append(f"short legend(s) {short}")
    words = len(text.split())
    for name, pat in DEBRIS.items():
        n = len(re.findall(pat, text))
        if n > max(3, words / 1500):
            issues.append(f"{name} x{n}")
    # Text filed under a false "References" heading (a table column, a figure label) is silent:
    # nothing else looks wrong. Main text after the reference list gives it away. (Two lists
    # alone do not: Nature papers have a second one after the Methods.)
    refs = [i for i, k in enumerate(kinds) if k == "references"]
    after = sum(len(x.all_text().split()) for x in p.sections[refs[0] + 1:]
                if x.kind in ("introduction", "results", "discussion", "conclusion", "other")) if refs else 0
    if after > 600:
        issues.append(f"reference list in an odd place ({len(refs)} found, {after} words of main text after the first)")
    tiny = sum(1 for s in p.sections for x in s.walk() if len(x.title.split()) <= 2
               and x.kind == "other" and len(x.all_text().split()) < 60)
    if tiny > 2:
        issues.append(f"{tiny} stray headings")
    paras = [x for s in p.sections if s.kind not in ("references", "acknowledgments", "figure_legends")
             for sec in s.walk() for x in sec.paragraphs]
    cut = sum(1 for x in paras if not re.search(r"[.!?:;)\]\"”’]$", x) or re.match(r"^[a-z]", x))
    p.broken = round(100 * cut / max(1, len(paras)))
    return p, words, issues, time.time() - t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder")
    ap.add_argument("--out", default=None, help="also write .listen.txt files here")
    ap.add_argument("--markdown", default=None, help="write the results as a Markdown table to this file")
    a = ap.parse_args()
    outdir = Path(a.out) if a.out else None
    if outdir:
        outdir.mkdir(parents=True, exist_ok=True)
    pdfs = sorted(Path(a.folder).expanduser().rglob("*.pdf"))
    ok = 0
    rows = []
    for f in pdfs:
        try:
            p, words, issues, dt = check(f, outdir)
        except Exception as e:  # report and keep going
            print(f"CRASH {f.name[:50]:50} {type(e).__name__}: {e}")
            continue
        ok += not issues
        kinds = list(dict.fromkeys(s.kind for s in p.sections if s.kind not in
                                   ("other", "references", "acknowledgments", "figure_legends", "supplementary")))
        rows.append(f"| {f.stem.replace('_etal_', ' et al. ').replace('_', ' ')} | {len(p.sections)} "
                    f"({', '.join(kinds) or 'topical headings'}) | {len(p.figures)} | {words:,} | "
                    f"{p.broken}% | {'; '.join(issues) or 'none'} |")
        mark = "ok   " if not issues else "CHECK"
        print(f"{mark} {f.name[:42]:42} {len(p.sections):2d} sec {len(p.figures):2d} fig "
              f"{words:6,d} w {p.broken:3d}% cut {dt:4.1f}s "
              f"{sum(len(x.caption.split()) for x in p.figures):5d} lw  {'; '.join(issues)}", flush=True)
    print(f"\n{ok}/{len(pdfs)} papers with no flags")
    if a.markdown:
        head = ("| Paper | Sections | Figures | Words read | Paragraphs cut mid-sentence | Flags |\n"
                "|---|---|---|---|---|---|\n")
        Path(a.markdown).write_text(head + "\n".join(rows) + f"\n\n{ok}/{len(pdfs)} papers with no flags.\n",
                                    encoding="utf-8")


if __name__ == "__main__":
    main()
