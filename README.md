# paperaloud

Turn research papers into clean, sectioned text you can **listen to**. You can also add an optional layer where Claude explains the paper.

Read-aloud apps stumble on papers. They read citations out loud ("Smith et al., 2019; Jones, 2020"), mix up two-column layouts, read figure axis labels, and say nothing useful about the figures. paperaloud splits the paper into its real sections first, then rewrites the text so it sounds right when spoken:

| In the paper | What you hear |
|---|---|
| `…cell-type specific (Barbosa-Morais et al., 2012; Mele et al., 2015).` | `…cell-type specific.` |
| `…recoding worsens prognosis [9–11].` | `…recoding worsens prognosis.` |
| `(Figure 1—figure supplement 1A)`, `(Fig. S3; Table 2)` | *(removed)* |
| `the 3′ UTR is ~200 nt (P < 0.05, n = 3)` | `the 3-prime UTR is about 200 nucleotides (P less than 0.05, n equals 3)` |
| `10 µM`, `37°C`, `±`, `e.g.`, `et al.` | `10 micromolar`, `37 degrees Celsius`, `plus or minus`, `for example`, `and colleagues` |
| Figure legend `(A) … (B) …` | `Figure 2. … Panel A: … Panel B: …`, read right after the paragraph that first mentions it |

## What you get

1. **Basic mode** needs no account and sends nothing anywhere. It parses the paper, cleans the text, and writes:
   - `paper.html`: a **reader page** that speaks the paper in your browser. It highlights each sentence as it's read, shows each figure next to its description, and lets you tap any sentence to start there. It works on a phone. Speed, voice, and whether to read figure descriptions are adjustable.
   - `paper.listen.txt`: plain prose for any text-to-speech app (ElevenReader, Speechify, Voice Dream, NaturalReader, Apple Speak Screen)
   - `paper.md`: the same content with headings
   - `paper.epub` (with `-f epub`): one chapter per section, figures with their pictures. It opens in e-book and read-aloud apps, which keep playing with the phone locked. The browser reader page usually stops when the screen locks.
   - `paper.json` (on request): the full structure
2. **`--claude` mode** adds Claude's explanations on top. Each one is labelled as *Claude's note*, so you can always tell the authors' words from the explanation:
   - **overview**: the question the paper asks, why it matters, and a roadmap
   - **glossary**: five to eight key terms in plain language
   - **sections**: a two- or three-sentence lead-in before each section
   - **figures**: a spoken walkthrough of each figure. With `--figure-images`, Claude also *looks at the figure image*, not just the legend.
   - **`--podcast`**: a two-host conversation script, written section by section from that section's own text
3. **`--online`** (for PDFs) uses the DOI found in the PDF to look up the full author list, journal and year. If the paper is open access, it swaps in the publisher's labeled full text, which is more accurate than any PDF parse, and keeps the figure images from your PDF.

## Install

```bash
git clone https://github.com/hdheath/paperaloud && cd paperaloud
pip install -e .            # basic mode
pip install -e ".[claude]"  # adds the Anthropic SDK (optional; plain HTTPS works too)
```

## Use

```bash
# A paper from your Zotero library, by a few words from its file name
paperaloud "ritter 2024" -o ~/listen/
paperaloud "long read" --find               # just list what matches

# Or give the path
paperaloud "~/Zotero/storage/432LJVBS/Ritter et al. - 2024 - ….pdf" -o ~/listen/

# Best accuracy: fetch the labeled full text (JATS XML) by ID instead of parsing a PDF
paperaloud PMC1234567                       # a PubMed Central ID
paperaloud 10.1101/2024.01.01.123456        # a bioRxiv / medRxiv DOI (made-up example)
paperaloud pmid:12345678                    # resolved to PMC when the paper is open access

# Use the DOI in the PDF to get authors/journal/year and, if open access, the labeled full text
paperaloud paper.pdf --online

# Check what was detected before you listen
paperaloud paper.pdf --outline

# One file per section (for chapters or a playlist), with methods included
paperaloud paper.pdf --split --include-methods

# With Claude's explanations (needs an API key from console.anthropic.com)
export ANTHROPIC_API_KEY=sk-ant-...
paperaloud paper.pdf --claude --figure-images --level grad
paperaloud paper.pdf --claude --layers figures            # only the figure walkthroughs

# Podcast script plus audio made with your Mac's built-in voices
paperaloud paper.pdf --podcast --audio --voices Samantha,Daniel

# A reading list for your phone: reader pages, EPUBs and one shelf page that links them all
paperaloud "ritter 2024" "yang 2020" "spies 2013" -o ~/listen/ -f html,epub --index

# A briefing across several papers: each title, source and abstract in one file
paperaloud "ritter 2024" "niederer 2022" "lyons 2026" -o ~/listen/ --digest

# A podcast feed for a folder of audio, once the folder is online somewhere
paperaloud paper.pdf -o ~/listen/ --audio --feed https://example.org/listen
```

The main options:

| Option | What it does |
|---|---|
| `-f txt,md,html,json` | Which files to write (default `txt,md,html`) |
| `--online` | Look up the DOI for authors/journal/year; use labeled full text if open access |
| `--no-images` | Leave figure images out of the reader page |
| `--figures inline\|end\|none` | Where figure descriptions go. Default: right after the paragraph that first mentions them. |
| `--include-methods` | Read Methods too (skipped by default) |
| `--no-boxes` | Leave out boxes, the titled asides in review articles (read after the main text by default) |
| `--supplementary-figures` | Also read legends of supplementary and Extended Data figures found in the PDF (skipped by default) |
| `--skip references,acknowledgments,…` | Section types to leave out |
| `--no-speech` | Keep symbols as written (3′, ±, µM) |
| `--level expert\|grad\|general` | Who Claude's explanations are written for |
| `--model` | Claude model (default `claude-sonnet-5-5`, or `$PAPERALOUD_MODEL`) |
| `--audio`, `--voice`, `--voices`, `--rate` | Make `.m4a` audio with macOS `say` (or espeak-ng on Linux). If `ffmpeg` is installed, each section becomes a chapter mark you can skip between. |
| `--engine say\|espeak\|piper\|kokoro\|command` | Which voice makes the audio (see "Voices and pronunciation") |
| `--pronounce FILE`, `--no-pronounce` | Your own pronunciation list; or switch pronunciation rewriting off |
| `--abbreviations first\|once\|all\|none` | How often the paper's own abbreviations are said in full (default: first time in each section) |
| `--hard-words` | List the terms a voice will probably get wrong and write a list file to fill in |
| `--spoken-text` | Also write `.spoken.txt`: exactly what the voice is given |
| `--library FOLDER`, `--find` | Where to search when you give words instead of a file (default `~/Zotero/storage`, or `$PAPERALOUD_LIBRARY`). Only file names are read. |
| `--index` | Also write `index.html` in the output folder: a shelf page linking every reader page there, with authors, journal and length |
| `--skip-bracketed` | Leave out `[bracketed notes]` (placeholders and to-dos in your own draft) |
| `--digest` | Also write `digest.listen.txt` and `digest.md` covering all the papers given |
| `--feed URL` | Write `feed.xml` for the audio in the output folder. The folder has to be reachable at URL for a podcast app to use it. |

Claude's responses are cached in `~/.cache/paperaloud/`, so re-running a paper doesn't pay twice.

## Which input to use

**Labeled full text (JATS XML) beats PDF.** Open-access papers in PubMed Central, and bioRxiv preprints, are available as XML in which every section, figure legend, and citation is already labeled. Give paperaloud an ID (`PMC…`, `pmid:…`, a DOI), or add `--online` to a PDF run, and it uses that text when it can. Use the PDF alone when that's all there is.

**Word files (.docx) work too**, which is handy for listening to your own draft. Headings, figure legends and body text come straight from the document's styles, tracked deletions are left out, and `--skip-bracketed` drops `[bracketed notes]` such as placeholders and to-dos.

```bash
paperaloud "Research Strategy draft.docx" -o ~/listen/ --skip-bracketed
```

**Saved web pages (.html) work as well**, for example a Zotero snapshot or a page saved from the browser. The article's own headings give the structure, which avoids most PDF layout problems. In a check on one Cell Reports Methods paper, the web page and the PDF gave nearly the same text (about 95% shared each way).

```bash
paperaloud "saved article.html" -o ~/listen/
```

### Voices and pronunciation

A voice reads what it is given, and scientific text is full of things voices get wrong: "miRNA", "eIF4E", "RNA-seq", "AUG". Before any audio is made, paperaloud rewrites such terms into something every voice says properly. The `.listen.txt` you read is not changed.

| Written | Given to the voice |
|---|---|
| `eIF4E mRNA has uORFs` | E-I-F-4-E messenger RNA has upstream ORFs |
| `miR-21 and lncRNAs by RNA-seq` | micro RNA 21 and long non-coding RNAs by RNA seek |
| `AUG and CUG start codons` | A-U-G and C-U-G start codons |
| `MKRN1 and RBM10` | M-K-R-N-1 and R-B-M-10 |
| `a 220-nt reporter`, `150 kDa`, `Xrn1−/−` | a 220-nucleotide reporter, 150 kilodaltons, X-R-N-1 null |
| a 40-letter primer sequence | a sequence of 40 nucleotides |

Three layers do this: your own list, a built-in list of about 300 molecular biology and genomics terms (`paperaloud/pronounce.py`), and general rules (gene symbols with no vowel are spelled out, short motifs are spelled, long sequences are replaced by their length).

**The paper's own abbreviations.** Most papers define their shorthand as they go ("neural progenitor cells (NPCs)") or in an Abbreviations list. paperaloud collects those definitions and uses them in two ways. An acronym the paper defines is spelled out letter by letter ("A-R-E", not the word "are"). And because a listener cannot glance back, the full form is spoken the first time the abbreviation comes up in each section: "heavy polyribosome-associated, or H-P-R, transcripts". Change how often with `--abbreviations first|once|all|none`. Abbreviations everyone in the field knows (mRNA, UTR, ORF) are not spelled out again. `--hard-words` prints the definitions it found, so you can check them.

**Make it say things your way.** Every lab says some things differently ("you-orf" or "upstream ORF"?). Put your choices in a list, one per line:

```
# ~/.paperaloud/pronounce.txt   (used for every paper; or pass a file with --pronounce)
uORF = you-orf
HNRNPA1 = H-N-R-N-P A-1
DaPars = dap-ars
UTR =                # nothing after the = sign: leave this term exactly as written
```

The reader page (`.html`) uses the same rewriting for what your browser's voice says, while showing the text as written.

To find out what a paper needs, run `paperaloud paper.pdf --hard-words`. It lists the terms no layer covers (tool names, unusual gene symbols) and writes `paper.pronounce.txt` with them, ready to fill in. `--spoken-text` writes exactly what the voice will be given, so you can check it by eye or paste it into another read-aloud app.

**Choose a voice.**

| Engine | What it is | Setup |
|---|---|---|
| `say` (default on a Mac) | The Mac's own voices | For better quality, download an "Enhanced" or "Premium" voice in System Settings → Accessibility → Spoken Content → System Voice → Manage Voices, then `--voice "Ava (Premium)"` |
| `kokoro` | Natural-sounding open model that runs on your computer | `pip install kokoro soundfile` and `brew install espeak-ng`; then `--engine kokoro --voice af_heart` |
| `piper` | Fast, light local voices | `pip install piper-tts`, download a voice with `python3 -m piper.download_voices en_US-lessac-high`; then `--engine piper --voice en_US-lessac-high` |
| `command` | Anything else, including cloud voices | `export PAPERALOUD_TTS_CMD='mytts --in {text} --out {out} --voice {voice}'` (must write a WAV file) |

```bash
paperaloud paper.pdf --audio --engine kokoro --voice af_heart --rate 180
```

Kokoro and Piper run entirely on your computer, so an unpublished draft never leaves it. A cloud voice through `command` sends the text to that company.

**What has and has not been checked.** The pronunciation rewriting is tested as text. The Kokoro and Piper engines were written from their documentation and tested only against stand-ins, because neither could be installed where this was built, and nobody has yet listened to the result. Expect to adjust a few entries once you hear it.

### How PDF parsing works

A PDF only has characters at positions, so `paperaloud/pdf.py` rebuilds the structure in stages:

1. **Reading order** (`layout.py`). Each page is cut into horizontal strips, strips that share a column gutter are grouped, and each group is split at the gutter and handled again (a recursive XY-cut). This copes with layouts that change partway down a page: two columns under a full-width abstract, a narrow text column beside a wide figure, three columns, margin notes. Sideways (landscape) pages are turned upright first.
2. **Figures.** Drawings are found as clusters of vector shapes or images, and treated as solid blocks so axis labels can't confuse the layout. Labels inside them are dropped. Boxed text (an abstract in a frame) is recognised as text.
3. **Legends.** A legend starts at a line like `Figure 3.` / `Fig. 2 |` / `Figure 8:` and is collected by position: the nearest lines below in the legend's type size, across column and page breaks. A legend whose title and body are set in different sizes is kept together, and a legend set in two columns under a wide figure (Nature-family journals) is followed into its second column. "Extended Data Fig. 3" and "Supplementary Figure 3" are kept apart from Figure 3. In manuscripts that put each figure on its own page labelled only "Figure 3", the page is still picked up so the picture appears in the reader, with or without a legend.
4. **Small type.** Superscript citation numbers are removed. Subscripts and exponents are glued back onto their word (`tRNAi`, `10^5`). Words set in small capitals stay in the line.
5. **Page furniture.** Running headers and footers, page numbers, manuscript line numbers, publisher cover sheets, tables of contents, licence lines and banner words ("REVIEWS", "OPEN") are dropped.
6. **Type sizes.** The main text size is the largest size that is still very common, so long methods and reference sections in small print don't get mistaken for the body. Inside Methods, References and the sections after them, lines are judged against the small-print size instead.
7. **Headings.** Found by known names (Abstract, Results, STAR Methods…), type size, bold or rarely used fonts, and text colour. Run-in headings ("**Cell culture.** HEK293 cells…") are split off, including ones that wrap onto two lines. In reviews, which have no standard headings, the largest repeated heading style marks the top-level sections.
8. **Paragraphs.** Lines are joined with hyphenation repaired from the paper's own vocabulary, ligatures rejoined by the gaps on the page (`speci fi c` → `specific`, but `new fi ltered` → `new filtered`), and drop capitals put back. Paragraphs cut by a page break, figure or box are stitched together.
9. **Boxes.** In review journals a box (`Box 1 | …`) is found by its tinted or outlined background, or failing that by its smaller type, and read as its own section after the main text, so it no longer interrupts the paragraph it sits in. A box that is really a table is skipped.
10. **Details.** Title, abstract, DOI, journal and year come from the page and the PDF's metadata. For Word-style preprints the title is the first block on page 1 above the author list, and junk metadata authors ("Administrator") are ignored.

Pages are read in parallel, so a figure-heavy paper takes a few seconds on a laptop.

### Tested on

108 PDFs from one working reference library, in three rounds:

| Round | Papers | No flags from the checker |
|---|---|---|
| Tuning set (the parser was developed against these) | 40 | 40 |
| Second set, first run before any fixes | 45 | 35 (78%) |
| Second set, after fixes | 45 | 44 |
| Third set, first run before any fixes (true held-out) | 23 | 20 (87%) |
| Third set, after fixes | 23 | 22 |

The "first run" rows are the honest estimate of what to expect on a paper the parser has never seen: roughly four in five come out clean, and the rest usually have one visible problem (a missing legend, a title not found, headings in the wrong place). "No flags" means the automatic checks pass; it does not mean every paragraph is perfect. Around 5-10% of paragraphs in a typical two-column paper are still cut at a page or column break.

Layouts covered: Cell, Molecular Cell, Cell Systems, eLife, EMBO Journal, Genome Biology, Genome Research, PNAS, PLoS One, Nature, Nature Methods, Nature Biotechnology, Nature Communications, Nature Reviews, Science, Trends, Oncogene, NAR, JNCI, Scientific Reports, BMC Genomics, Molecular Systems Biology, a KDD conference paper, NIH author manuscripts, bioRxiv preprints (typeset and Word-style), and two thesis proposals. Per-paper results for the tuning set are in [docs/TESTING.md](docs/TESTING.md).

To check your own library:

```bash
python scripts/check_corpus.py ~/Zotero/storage --out /tmp/listen
```

It prints one line per paper and flags the ones worth a look (missing figure numbers, short legends, leftover citations). `scripts/coverage.py paper.pdf` lists pages where printed text did not reach the parse, and `--show N` prints the missing lines; tables, boxes and affiliations are expected there, ordinary paragraphs are not.

To measure one paper against a trusted copy of its text (for example PubMed Central's full text saved as a `.txt` file):

```bash
python scripts/compare_text.py paper.pdf reference.txt --missing
```

Across 45 papers also held by PubMed Central the median was 92% of the reference's six-word sequences recovered. Most of the rest was tables, equations and supplementary descriptions, which are skipped on purpose or are not in the PDF.

## Limitations

- The EPUB is built to the EPUB 3 layout and its files are checked for well-formed XML, but it has not been run through `epubcheck` or opened in a reader app yet.
- **Not yet run for real:** `--claude`, `--podcast`, `--online` and fetching by ID have only been tested against stand-ins (no API key or outside network was available where this was built). `--audio` has only been tested with a fake voice command (the Kokoro and Piper engines only against stand-ins), and `--feed` has not been tried in a podcast app.
- Journal and year come from the DOI, the PDF's metadata and the first page. The year can be off by one (the "published online" or acceptance year), and less common journals are left blank.
- Author lists come from the line under the title. They can be incomplete when the list wraps or is set in an unusual way; `--online` gives the full list.
- The reader page uses your browser's voices. On an iPhone, speech stops when the screen locks. For locked-screen listening, use `--audio` files or a read-aloud app with the `.listen.txt`.
- Scanned PDFs with no text layer need OCR first (`ocrmypdf in.pdf out.pdf`).
- Tables are skipped. If a lot of sentence-like text is skipped as table content, a note says so.
- Web-page input is a general reader, not tuned per publisher. It was tried on three saved pages (ScienceDirect, arXiv, PubMed). A PubMed page holds only the abstract. Pages that load their text with scripts after opening may come out empty; a browser "Save as" or Zotero snapshot usually keeps the text.
- Word input reads paragraphs only: text inside tables and text boxes is not read, and figure pictures are not extracted. Displayed equations come out of a PDF as scattered symbols; in the listening text, sentences that are mostly symbols are replaced by "Equation omitted." Light notation in ordinary sentences is kept, and some equation debris still gets through in math-heavy papers.
- Labels inside multi-panel figures are occasionally taken for subsection headings.
- Large PDFs with very detailed vector figures are slow: one 47 MB paper took over three minutes.
- Papers with no headings at all (short letters, one-page notes) come out as a single "Introduction".
- Reviews with text-heavy figures are the hardest PDFs. Check `--outline`.
- Claude's notes are explanations, not peer review. They're told to stay within the text and to say when they're inferring.

## Development

```bash
pip install -e ".[dev]"
pytest                      # builds a synthetic two-column PDF and a JATS fixture
```

Code layout: `model.py` (Paper/Section/Figure), `jats.py`, `docx.py`, `htmlin.py`, `pdf.py` and `layout.py` (PDF parsing), `meta.py` (DOI/journal/year), `clean.py` (citations and speech), `render.py` (txt/md/json/chapters), `player.py` (HTML reader), `epub.py`, `digest.py`, `feed.py`, `library.py`, `claude.py` (explanation layers), `podcast.py`, `audio.py`, `fetch.py`, `cli.py`.
