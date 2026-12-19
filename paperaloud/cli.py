"""Command-line interface.

    paperaloud paper.pdf                      # -> paper.listen.txt and paper.md
    paperaloud PMC1234567 --claude            # fetch JATS, add Claude's explanations
    paperaloud papers/*.pdf -o out/ --split   # one file per section, for chapters
    paperaloud paper.pdf --outline            # just show what was detected
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from . import __version__, load
from .render import DEFAULT_SKIP, RenderOptions, build_script, chapters, to_json, to_markdown, to_text


def _slug(s: str, n: int = 60) -> str:
    s = re.sub(r"[^A-Za-z0-9 _.-]+", "", s).strip().replace(" ", "_")
    return s[:n] or "paper"


def print_outline(paper, out=sys.stdout):
    print(f"Title:    {paper.title or '(not found)'}", file=out)
    if paper.authors:
        print(f"Authors:  {', '.join(paper.authors[:6])}{' ...' if len(paper.authors) > 6 else ''}", file=out)
    print(f"Source:   {paper.source_format}", file=out)
    print(f"Abstract: {len(paper.abstract.split())} words", file=out)
    for s in paper.sections:
        n = sum(len(p.split()) for p in s.paragraphs)
        print(f"  [{s.kind:>15}] {s.title}  ({n} words)", file=out)
        for sub in s.subsections:
            n = len(sub.all_text().split())
            print(f"  {'':>17}  - {sub.title}  ({n} words)", file=out)
    print(f"Figures:  " + (", ".join(f"{f.label} ({len(f.caption.split())} words)" for f in paper.figures)
                          or "none found"), file=out)
    for w in paper.warnings:
        print(f"Note:     {w}", file=out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="paperaloud",
        description="Turn research papers (PDF or JATS XML) into clean, sectioned text for listening.")
    ap.add_argument("inputs", nargs="+", help="PDF or JATS XML files, or a PMCID / PMID / DOI to fetch")
    ap.add_argument("-o", "--outdir", default=None, help="output folder (default: next to each input)")
    ap.add_argument("-f", "--format", action="append", default=None,
                    help="comma list of txt, md, html, epub, json (default: txt,md,html). "
                         "html is a reader page that speaks the paper in your browser; "
                         "epub opens in e-book and read-aloud apps")
    ap.add_argument("--no-images", action="store_true",
                    help="leave figure images out of the html reader (smaller file)")
    ap.add_argument("--outline", action="store_true", help="print the detected structure and exit")
    ap.add_argument("--split", action="store_true", help="also write one .txt per top-level section")
    ap.add_argument("--figures", choices=["inline", "end", "none"], default="inline",
                    help="where figure descriptions go (default: inline, after first mention)")
    ap.add_argument("--include-methods", action="store_true", help="read the Methods section too")
    ap.add_argument("--skip-bracketed", action="store_true",
                    help="leave out [bracketed notes], e.g. placeholders and to-dos in your own draft")
    ap.add_argument("--supplementary-figures", action="store_true",
                    help="also read the legends of supplementary figures (Figure S1 ...) found in the PDF")
    ap.add_argument("--no-boxes", action="store_true",
                    help="leave out boxes (the titled asides in review articles)")
    ap.add_argument("--skip", default=",".join(DEFAULT_SKIP),
                    help=f"section kinds to leave out (default: {','.join(DEFAULT_SKIP)})")
    ap.add_argument("--online", action="store_true",
                    help="for PDFs: use the DOI to look up authors/journal/year and, for open-access "
                         "papers, use the publisher's labeled full text instead of the PDF's text")
    ap.add_argument("--no-speech", action="store_true",
                    help="keep symbols as written (3′, ±, µM) instead of spelling them out")

    g = ap.add_argument_group("Claude interpretation layer (needs ANTHROPIC_API_KEY)")
    g.add_argument("--claude", action="store_true", help="add Claude's notes (all layers)")
    g.add_argument("--layers", default="overview,sections,figures,glossary",
                   help="which notes: overview, sections, figures, glossary")
    g.add_argument("--level", choices=["expert", "grad", "general"], default="grad",
                   help="who the explanations are for (default: grad)")
    g.add_argument("--figure-images", action="store_true",
                   help="send each figure image (PDF input) so Claude can describe what it actually shows")
    g.add_argument("--model", default=None, help="Claude model (default: $PAPERALOUD_MODEL or claude-sonnet-5-5)")
    g.add_argument("--workers", type=int, default=4, help="parallel Claude requests (default 4)")
    g.add_argument("--podcast", action="store_true",
                   help="also write a two-host podcast script (.podcast.txt) grounded in each section")
    g.add_argument("--minutes-per-section", type=float, default=2.5,
                   help="podcast length per section (default 2.5)")

    a = ap.add_argument_group("audio (uses your computer's built-in voices: macOS `say` or espeak-ng)")
    a.add_argument("--audio", action="store_true",
                   help="also make audio: the narration, and the podcast if --podcast is on")
    a.add_argument("--engine", choices=["say", "espeak", "piper", "kokoro", "command"], default=None,
                   help="which voice engine: say (macOS), espeak, piper or kokoro (natural local voices, "
                        "installed separately), or command (your own, from PAPERALOUD_TTS_CMD). Default: say or espeak")
    a.add_argument("--voice", default=None,
                   help="narration voice (say: see `say -v '?'`; piper: a voice name or .onnx file; kokoro: e.g. af_heart)")
    a.add_argument("--pronounce", metavar="FILE", default=None,
                   help="your own pronunciation list, one 'term = how to say it' per line "
                        "(default: ~/.paperaloud/pronounce.txt if it exists)")
    a.add_argument("--abbreviations", choices=["first", "once", "all", "none"], default="first",
                   help="say the paper's own abbreviations in full: the first time in each section (default), "
                        "once in the paper, always, or never")
    a.add_argument("--no-pronounce", action="store_true",
                   help="send the text to the voice as written (no pronunciation rewriting)")
    a.add_argument("--spoken-text", action="store_true",
                   help="also write NAME.spoken.txt: exactly what the voice is given, to check or to paste into another app")
    a.add_argument("--hard-words", action="store_true",
                   help="list the terms a voice will probably get wrong and write NAME.pronounce.txt to fill in")
    a.add_argument("--voices", default=None, help="two podcast voices, comma-separated (e.g. Samantha,Daniel)")
    a.add_argument("--rate", type=int, default=None, help="speaking rate in words per minute")
    a.add_argument("--feed", metavar="URL", default=None,
                   help="write feed.xml (a podcast feed) for the audio in the output folder; "
                        "URL is the web address the folder will be served from")
    a.add_argument("--feed-title", default="Papers, read aloud", help="name of the podcast feed")
    ap.add_argument("--library", default=None,
                    help="folder of PDFs to search when an input is words rather than a file, "
                         "e.g. `paperaloud \"ritter 2024\"` (default: $PAPERALOUD_LIBRARY or ~/Zotero/storage)")
    ap.add_argument("--digest", action="store_true",
                    help="also write digest.listen.txt and digest.md: a briefing with every input "
                         "paper's title, source and abstract (plus Claude's overview with --claude)")
    ap.add_argument("--index", action="store_true",
                    help="also write index.html in the output folder: a shelf page linking every "
                         "reader page there (one bookmark for the whole reading list)")
    ap.add_argument("--find", action="store_true",
                    help="only list the library PDFs that match the words given, then exit")
    ap.add_argument("--version", action="version", version=f"paperaloud {__version__}")
    args = ap.parse_args(argv)
    args.format = ",".join(args.format) if args.format else "txt,md,html"   # -f txt -f epub works too

    formats = {f.strip() for f in args.format.split(",") if f.strip()}
    if args.index:
        formats.update({"html", "json"})
        if not args.outdir:
            print("error: --index needs -o FOLDER", file=sys.stderr)
            return 2
    if args.feed:
        formats.add("json")             # the feed takes titles and summaries from it
        if not args.outdir:
            print("error: --feed needs -o FOLDER (the folder you will put online)", file=sys.stderr)
            return 2
    if args.no_boxes:
        args.skip += ",box"
    opts = RenderOptions(skip=tuple(x.strip() for x in args.skip.split(",") if x.strip()),
                         include_methods=args.include_methods, figures=args.figures,
                         supplementary_figures=args.supplementary_figures,
                         skip_bracketed=args.skip_bracketed,
                         speech=not args.no_speech)
    client = None
    if args.podcast and not args.claude:
        args.claude = True
        args.layers = args.layers if "--layers" in (argv or sys.argv) else "overview,figures"
    if args.audio:
        from . import audio as _au
        _au.CHOICE.update(engine=args.engine)
        try:
            found = _au.engine()
        except RuntimeError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        if not found:
            print("error: --audio needs a voice: macOS `say`, espeak-ng, or --engine piper / kokoro "
                  "(see \"Voices\" in the README)", file=sys.stderr)
            return 2
    if args.claude:
        from .claude import Client, DEFAULT_MODEL, ClaudeError
        try:
            client = Client(model=args.model or DEFAULT_MODEL)
        except ClaudeError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2

    status = 0
    from .fetch import classify_id
    from .library import default_library, looks_like_query, search
    inputs = []
    for src in args.inputs:
        if not args.find and (Path(src).exists() or classify_id(src) or not looks_like_query(src)):
            inputs.append(src)
            continue
        root = args.library or default_library()
        if not root:
            print(f"error: {src!r} is not a file; to search by words, pass --library FOLDER "
                  "or set PAPERALOUD_LIBRARY", file=sys.stderr)
            status = 1
            continue
        hits = search(src, root)
        if args.find or len(hits) != 1:
            print(f"{len(hits)} match(es) for {src!r} in {root}:", file=sys.stderr if not args.find else sys.stdout)
            for h in hits:
                print(f"  {h}", file=sys.stderr if not args.find else sys.stdout)
            if not args.find:
                print("  add a word (author, year or a title word) to pick one, or pass the path."
                      if hits else "  nothing found; check the spelling or pass the path.", file=sys.stderr)
                status = 1
            continue
        print(f"Found {hits[0].name}", file=sys.stderr)
        inputs.append(str(hits[0]))
    papers = []
    for src in inputs:
        print(f"Reading {src} ...", file=sys.stderr)
        try:
            paper = load(src, online=args.online, log=lambda m: print(m, file=sys.stderr))
        except Exception as e:
            print(f"  error: {e}", file=sys.stderr)
            status = 1
            continue
        if args.outline:
            print_outline(paper)
            print()
            continue
        papers.append(paper)
        if client:
            from .claude import annotate
            layers = tuple(x.strip() for x in args.layers.split(",") if x.strip())
            pdf_path = src if src.lower().endswith(".pdf") else None
            annotate(paper, client, layers=layers, level=args.level, pdf_path=pdf_path,
                     use_images=args.figure_images, workers=args.workers,
                     include_methods=args.include_methods,
                     log=lambda m: print(m, file=sys.stderr))
        sc = build_script(paper, opts)

        p = Path(src)
        base = p.stem if p.exists() else _slug(src)
        outdir = Path(args.outdir) if args.outdir else (p.parent if p.exists() else Path.cwd())
        outdir.mkdir(parents=True, exist_ok=True)
        stem = outdir / base
        written = []
        if "txt" in formats:
            f = stem.with_suffix(".listen.txt")
            f.write_text(to_text(sc, opts), encoding="utf-8")
            written.append(f)
        if "md" in formats:
            f = stem.with_suffix(".md")
            f.write_text(to_markdown(sc, opts), encoding="utf-8")
            written.append(f)
        if "html" in formats:
            from .player import to_html
            f = stem.with_suffix(".html")
            pdf_for_images = src if (p.exists() and src.lower().endswith(".pdf")) else None
            from .pronounce import load_list as _load_terms
            f.write_text(to_html(paper, opts, pdf_for_images, images=not args.no_images,
                                 pronounce=False if args.no_pronounce else _load_terms(args.pronounce)),
                         encoding="utf-8")
            written.append(f)
        if "epub" in formats:
            from .epub import to_epub
            pdf_for_images = src if (p.exists() and src.lower().endswith(".pdf")) else None
            written.append(to_epub(paper, stem.with_suffix(".epub"), opts, pdf_for_images,
                                   images=not args.no_images))
        if "json" in formats:
            f = stem.with_suffix(".json")
            f.write_text(to_json(paper, sc), encoding="utf-8")
            written.append(f)
        if args.split:
            d = outdir / f"{base}_sections"
            d.mkdir(exist_ok=True)
            for name, part in chapters(sc):
                f = d / f"{_slug(name)}.txt"
                f.write_text(to_text(part, opts), encoding="utf-8")
                written.append(f)
        if args.podcast:
            from .podcast import build_podcast, to_script_text
            turns = build_podcast(paper, client, level=args.level,
                                  minutes_per_section=args.minutes_per_section,
                                  include_methods=args.include_methods, workers=args.workers,
                                  log=lambda m: print(m, file=sys.stderr))
            f = stem.with_suffix(".podcast.txt")
            f.write_text(to_script_text(turns, paper.title), encoding="utf-8")
            written.append(f)
        if args.spoken_text or args.hard_words or args.audio:
            from . import audio as _audio
            from .pronounce import (expand_abbreviations, hard_words, load_list, paper_abbreviations, spoken,
                                    starter_list)
            user_terms = load_list(args.pronounce)
            abbr = paper_abbreviations(paper)
            _audio.PRONOUNCE.update(on=not args.no_pronounce, user=user_terms, abbr=abbr)
            _audio.CHOICE.update(engine=args.engine)
            listen_text = to_text(sc, opts)
            if not args.no_pronounce:
                listen_text = expand_abbreviations(listen_text, {a: l for a, l in abbr.items() if a not in user_terms},
                                                   args.abbreviations)
            if args.spoken_text:
                f = Path(str(stem) + ".spoken.txt")
                f.write_text(listen_text if args.no_pronounce else spoken(listen_text, user_terms, abbreviations=abbr),
                             encoding="utf-8")
                written.append(f)
            if args.hard_words:
                if abbr:
                    print(f"  the paper defines {len(abbr)} abbreviations: "
                          + ", ".join(f"{a} = {l}" for a, l in list(abbr.items())[:12])
                          + (" ..." if len(abbr) > 12 else ""), file=sys.stderr)
                hard = hard_words(listen_text, user_terms, limit=40, abbreviations=abbr)
                if hard:
                    print("  terms a voice may get wrong (times used): "
                          + ", ".join(f"{t} ({n})" for t, n, _ in hard[:25]), file=sys.stderr)
                    f = Path(str(stem) + ".pronounce.txt")
                    f.write_text(starter_list(listen_text, user_terms, limit=40), encoding="utf-8")
                    written.append(f)
                else:
                    print("  no uncovered terms found", file=sys.stderr)
        if args.audio:
            from .audio import narrate, voice_dialogue
            log = lambda m: print(m, file=sys.stderr)
            written.append(narrate(listen_text, Path(str(stem) + ".listen"), voice=args.voice,
                                   rate=args.rate, log=log))
            if args.podcast and turns:
                voices = tuple(v.strip() for v in args.voices.split(",")) if args.voices else None
                written.append(voice_dialogue(turns, Path(str(stem) + ".podcast"), voices=voices,
                                              rate=args.rate, log=log))
        words = sum(len(b.text.split()) for b in sc.blocks)
        print(f"  {len(paper.sections)} sections, {len(paper.figures)} figures, "
              f"~{words:,} words (~{words / 150:.0f} min at 150 wpm)", file=sys.stderr)
        for w in paper.warnings:
            print(f"  note: {w}", file=sys.stderr)
        for f in written:
            print(f"  wrote {f}", file=sys.stderr)
    if args.digest and papers:
        from .digest import build_digest
        folder = Path(args.outdir) if args.outdir else Path.cwd()
        folder.mkdir(parents=True, exist_ok=True)
        text, md = build_digest(papers, speech=not args.no_speech)
        (folder / "digest.listen.txt").write_text(text, encoding="utf-8")
        (folder / "digest.md").write_text(md, encoding="utf-8")
        print(f"wrote {folder / 'digest.listen.txt'} and digest.md ({len(papers)} papers)", file=sys.stderr)
        if args.audio:
            from .audio import narrate
            print(f"wrote {narrate(text, folder / 'digest', voice=args.voice, rate=args.rate)}", file=sys.stderr)
    if args.index:
        from .index import write_index
        f = write_index(args.outdir)
        if f:
            print(f"wrote {f}", file=sys.stderr)
    if args.feed:
        from .feed import write_feed
        f = write_feed(args.outdir, args.feed, args.feed_title)
        print(f"wrote {f}", file=sys.stderr)
    if client and client.calls:
        u = client.usage
        print(f"Claude: {client.calls} requests, {u['input_tokens']:,} input / "
              f"{u['output_tokens']:,} output tokens", file=sys.stderr)
    return status


if __name__ == "__main__":
    sys.exit(main())
