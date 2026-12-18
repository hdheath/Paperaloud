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

## Two modes

1. **Basic mode** needs no account and doesn't send anything anywhere. It parses the paper, cleans the text, and writes it out as:
   - `paper.listen.txt`: plain prose for any text-to-speech app (ElevenReader, Speechify, Voice Dream, NaturalReader, Apple Speak Screen)
   - `paper.md`: the same content with headings
   - `paper.json`: the full structure (sections, figures, and the script)
2. **`--claude` mode** adds Claude's explanations on top. Each one is clearly labelled as *Claude's note* so you can always tell the authors' words apart from the explanation:
   - **overview**: the question the paper asks, why it matters, and a roadmap
   - **glossary**: five to eight key terms in plain language
   - **sections**: a two- or three-sentence lead-in before each section
   - **figures**: a spoken walkthrough of each figure. With `--figure-images`, Claude also *looks at the figure image*, not just the legend.
   - **`--podcast`**: a two-host conversation script, written section by section from that section's own text so it stays tied to the paper

## Install

```bash
git clone https://github.com/hdheath/paperaloud && cd paperaloud
pip install -e .            # basic mode
pip install -e ".[claude]"  # adds the Anthropic SDK (optional; plain HTTPS works too)
```

## Use

```bash
# A PDF from your Zotero library
paperaloud "~/Zotero/storage/432LJVBS/Ritter et al. - 2024 - ….pdf" -o ~/listen/

# Best accuracy: fetch the labeled full text (JATS XML) by ID instead of parsing a PDF
paperaloud PMC1234567                       # a PubMed Central ID
paperaloud 10.1101/2024.01.01.123456        # a bioRxiv / medRxiv DOI (made-up example)
paperaloud pmid:12345678                    # resolved to PMC when the paper is open access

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
```

The main options:

| Option | What it does |
|---|---|
| `--figures inline\|end\|none` | Where figure descriptions go. Default: right after the paragraph that first mentions them. |
| `--include-methods` | Read Methods too (skipped by default) |
| `--skip references,acknowledgments,…` | Section types to leave out |
| `--no-speech` | Keep symbols as written (3′, ±, µM) |
| `--level expert\|grad\|general` | Who Claude's explanations are written for |
| `--model` | Claude model (default `claude-sonnet-5-5`, or `$PAPERALOUD_MODEL`) |
| `--audio`, `--voice`, `--voices`, `--rate` | Make `.m4a` audio with macOS `say` (or espeak-ng on Linux) |

Claude's responses are cached in `~/.cache/paperaloud/`, so re-running a paper doesn't pay twice.

## Which input to use

**JATS XML beats PDF.** Open-access papers in PubMed Central, and every bioRxiv preprint, are available as XML in which every section, figure legend, and citation is already labeled. paperaloud fetches it from Europe PMC, NCBI, or bioRxiv when you give it an ID, so nothing has to be guessed. Use a PDF when that's all you have.

### How PDF parsing works

A PDF only has characters at positions, so `paperaloud/pdf.py` rebuilds the structure in stages:

1. **Columns.** Finds the column gutters on each page (two- or three-column layouts) and reads column by column. Lines that span the full width (titles, wide legends) split the page into bands. On figure-heavy pages it falls back to the paper's usual layout.
2. **Page furniture.** Drops running headers and footers, page numbers, bioRxiv line numbers, publisher cover sheets, licence lines, and DOIs.
3. **Figures.** Finds drawings (clusters of vector shapes or images) and drops the axis labels inside them. Captions are detected (`Figure 3.`, `Fig. 2 |`, …) and followed across columns and page breaks.
4. **Headings.** Matched by known names (Abstract, Results, STAR Methods, …), by font size, by bold or rarely used fonts, and by run-in bold headings ("**Polysome profiling.** We …"). Multi-line headings are merged, and the heading hierarchy comes from font size.
5. **Paragraphs.** Lines are joined with hyphenation repaired using the paper's own vocabulary. A paragraph that is interrupted by a page break, a figure, or an eLife digest box is stitched back together.

### Tested on

16 PDFs with different layouts: Cell, eLife, EMBO Journal, Genome Biology, Genome Research, PNAS, PLoS One, Nature Reviews Genetics, Science, a KDD conference paper, a bioRxiv preprint with line numbers, and two UCSC thesis proposals. For each paper, `--outline` should show the right sections, and figure legends should be complete. The weakest cases are review articles with heavy, text-laden figures (Nature Reviews, Science reviews). There, some figure text still gets through and section detection is coarser. Check `--outline`, and prefer JATS for those.

| Paper | Sections found | Figures | Words read | Notes |
|---|---|---|---|---|
| Thesis proposal A | introduction | 4 | 6,566 | good |
| Thesis proposal B | introduction | 7 | 6,242 | good |
| Arava et al. 2003 | introduction, methods, results, discussion | 3 | 4,675 | good |
| Brooks et al. 2014 | introduction, results, discussion, methods | 5 | 3,637 | good |
| Chen Guestrin 2016 | introduction, conclusion | 11 | 6,874 | good |
| Floor Doudna 2016 | introduction, digest, results, discussion, methods | 7 | 6,283 | good |
| Gruber Zavolan 2019 | — | 5 | 6,608 | no standard headings (review layout); 1 legend(s) incomplete |
| Hinnebusch et al. 2016 | — | 1 | 2,621 | no standard headings (review layout) |
| Johnstone et al. 2016 | introduction, results, discussion, methods | 6 | 6,522 | 2 legend(s) incomplete |
| Love et al. 2014 | introduction, results, conclusion, methods | 9 | 8,237 | good |
| Mayr Bartel 2009 | introduction, results, discussion | 5 | 6,219 | good |
| Ritter et al. 2024 | introduction, results, discussion, methods | 5 | 5,951 | good |
| Roach et al. 2020 | introduction, results, discussion, methods | 5 | 6,743 | good |
| Spies et al. 2013 | introduction, results, discussion, methods | 3 | 7,640 | good |
| Tang et al. 2024 | introduction, results, discussion, methods | 4 | 4,907 | good |
| Zhao et al. 2017 | introduction, results, discussion, methods | 5 | 4,176 | good |

## Limitations

- Scanned PDFs with no text layer need OCR first (`ocrmypdf in.pdf out.pdf`).
- Equations are skipped rather than read.
- Tables are skipped. Their legends aren't read.
- Claude's notes are explanations, not peer review. They're told to stay within the text and to say when they're inferring, but treat them like a knowledgeable colleague's take.

## Development

```bash
pip install -e ".[dev]"
pytest                      # builds a synthetic two-column PDF and a JATS fixture
```

Code layout: `model.py` (Paper/Section/Figure), `jats.py`, `pdf.py`, `clean.py` (citations and speech), `render.py` (txt/md/json/chapters), `claude.py` (explanation layers), `podcast.py`, `audio.py`, `fetch.py`, `cli.py`.
