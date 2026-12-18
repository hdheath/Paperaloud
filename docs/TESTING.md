# Test results on real papers

Produced by `python scripts/check_corpus.py <folder of PDFs> --markdown docs/TESTING.md` on 40 PDFs:
research articles, reviews, a conference paper, a bioRxiv preprint and two thesis proposals.

What the columns mean:

- **Sections**: top-level sections found, and which standard kinds were recognised.
- **Paragraphs cut mid-sentence**: share of paragraphs that end without closing punctuation or start
  with a lowercase word. It is a rough measure of text broken by page breaks, figures or equations.
  Methods sections with many equations push it up.
- **Flags**: automatic warnings (missing figure numbers, very short legends, leftover citations).
  "none" means nothing tripped. It does not mean the output was read by a person.

| Paper | Sections | Figures | Words read | Paragraphs cut mid-sentence | Flags |
|---|---|---|---|---|---|
| Thesis proposal A | 5 (introduction) | 4 | 6,504 | 2% | none |
| Thesis proposal B | 5 (introduction) | 7 | 6,175 | 9% | none |
| AlfonsoGonzalez Hilgers 2024 | 5 (introduction) | 2 | 3,873 | 11% | none |
| Arava et al. 2003 | 4 (introduction, methods, results, discussion) | 3 | 4,650 | 5% | none |
| Balzs et al. 2019 | 6 (introduction, results, discussion, conclusion, methods) | 3 | 3,372 | 0% | none |
| Bollon et al. 2025 | 9 (introduction, methods, results, discussion) | 5 | 4,232 | 11% | none |
| Brooks et al. 2014 | 8 (introduction, results, discussion, methods) | 5 | 3,624 | 5% | none |
| Buccitelli Selbach 2020 | 8 (introduction, conclusion) | 6 | 7,767 | 24% | none |
| Chen Guestrin 2016 | 9 (introduction, conclusion) | 13 | 6,558 | 18% | none |
| Chen et al. 2023 | 11 (introduction, results, discussion, methods) | 5 | 5,565 | 13% | none |
| Dasgupta Prensner 2024 | 23 (introduction, conclusion) | 6 | 7,547 | 15% | none |
| Floor Doudna 2016 | 10 (introduction, digest, results, discussion, methods) | 7 | 6,316 | 7% | none |
| Gao et al. 2023 | 4 (introduction, results, discussion, methods) | 6 | 10,145 | 1% | none |
| Gruber Zavolan 2019 | 7 (introduction, conclusion) | 5 | 7,628 | 20% | none |
| Haberle Stark 2018 | 6 (introduction) | 4 | 8,309 | 8% | none |
| Hanahan Weinberg 2011 | 7 (introduction, conclusion) | 6 | 18,050 | 1% | none |
| Hernndez et al. 2016 | 3 (introduction, methods) | 5 | 2,755 | 11% | none |
| Hinnebusch et al. 2016 | 3 (introduction) | 3 | 3,317 | 0% | none |
| Imielinski et al. 2012 | 5 (introduction, results, discussion, conclusion) | 6 | 5,397 | 2% | none |
| Johnstone et al. 2016 | 7 (introduction, results, discussion, methods) | 6 | 7,164 | 4% | none |
| Love et al. 2014 | 5 (introduction, results, conclusion, methods) | 9 | 8,334 | 12% | none |
| Lyons et al. 2026 | 7 (digest, introduction, results, discussion, methods) | 6 | 7,644 | 3% | none |
| Mayr Bartel 2009 | 4 (introduction, results, discussion) | 5 | 6,243 | 0% | none |
| Miller et al. 2022 | 6 (introduction, results, discussion, conclusion, methods) | 6 | 7,399 | 0% | none |
| Monz et al. 2025 | 7 (introduction, conclusion) | 4 | 8,363 | 11% | none |
| PardoPalacios et al. 2024 | 9 (introduction, methods) | 7 | 2,879 | 6% | none |
| Perl et al. 2017 | 6 (introduction, results, discussion, conclusion, methods) | 5 | 6,599 | 8% | none |
| Pizzagalli et al. 2026 | 4 (introduction, results, discussion, methods) | 7 | 6,106 | 6% | none |
| Ritter et al. 2024 | 8 (introduction, results, discussion, methods) | 5 | 5,954 | 0% | none |
| Roach et al. 2020 | 6 (introduction, results, discussion, methods) | 5 | 6,715 | 2% | none |
| Ruggero 2026 | 7 (introduction) | 1 | 1,826 | 31% | none |
| Spies et al. 2013 | 6 (introduction, results, discussion, methods) | 5 | 7,543 | 16% | none |
| Su et al. 2024 | 10 (introduction, results, discussion, methods) | 6 | 8,005 | 13% | none |
| Tang et al. 2024 | 5 (introduction, results, discussion, methods) | 4 | 4,906 | 0% | none |
| Tian et al. 2021 | 6 (introduction, results, discussion, conclusion, methods) | 4 | 5,345 | 7% | none |
| Virtanen et al. 2020 | 6 (introduction, discussion) | 3 | 7,273 | 8% | none |
| Vogel Marcotte 2012 | 9 (introduction, conclusion) | 2 | 4,194 | 33% | none |
| Weber et al. 2022 | 4 (introduction, results, discussion) | 5 | 8,770 | 9% | none |
| Xiang et al. 2017 | 5 (methods, results, discussion) | 5 | 5,110 | 12% | none |
| Zhao et al. 2017 | 7 (introduction, results, discussion, methods) | 5 | 4,164 | 4% | none |

40/40 papers with no flags.

## Later rounds

After the 40 papers above, the parser was run on papers it had not been tuned on.

- **Second set (45 papers).** First run: 35 with no flags. After fixes: 44. The one left is a legend that really is one sentence long.
- **Third set (23 papers, held out).** First run: 20 with no flags. The three flagged: a tool paper with leftover figure pointers, a 2010 paper with one figure legend not found, and a Word-style preprint whose title was not found (since fixed; its figures have no legends in the PDF).

Problems the flags did not catch on first run, found by reading the outlines: a Nature article with no figures detected and a short Nature letter with a body sentence taken as a heading. Both came from the main text size being misjudged when small print outweighs it, and both are fixed. Expect similar surprises on layouts not listed here; `--outline` is the quick way to see them.

After the fixes that followed, the third set stands at 22 of 23. The one flagged is the preprint whose figures have no legends in the PDF. All three sets were re-run after every change; nothing in the first two sets regressed.
