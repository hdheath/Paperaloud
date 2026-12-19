# Test results on real papers

Produced by `python scripts/check_corpus.py <folder of PDFs> --markdown <file>` on 108 PDFs from one
reference library, in three rounds. The tables show the current state. The first-run numbers, before any
fixes for that round, are given under each heading; they are the fair estimate for a paper the parser
has never seen.

What the columns mean:

- **Sections**: top-level sections found, and which standard kinds were recognised.
- **Words read**: words in the listening text with default options (no methods, references or
  supplementary legends).
- **Paragraphs cut mid-sentence**: share of paragraphs that end without closing punctuation or start
  with a lowercase word. It is a rough measure of text broken by page breaks, figures or equations,
  and it overcounts (a paragraph may properly begin "scRNA-seq data ...").
- **Flags**: automatic warnings (missing figure numbers, very short legends, leftover citations).

"No flags" means the automatic checks pass. It does not mean the text is perfect: reading the output
by ear turned up legends cut in half, legends from Extended Data figures filed under the main figure
number, and methods read as results, all in papers that had no flags. Those are fixed, and the checker
now also reports legend length so that kind of loss shows between runs. Expect more of the same on
layouts not covered here; `--outline` and a skim of the `.md` file are the quick way to spot them.

## Round 1: tuning set (40 papers)

The parser was developed against these.

| Paper | Sections | Figures | Words read | Paragraphs cut mid-sentence | Flags |
|---|---|---|---|---|---|
| Thesis proposal A | 5 (introduction) | 4 | 6,504 | 2% | none |
| Thesis proposal B | 4 (introduction) | 7 | 6,154 | 9% | none |
| AlfonsoGonzalez Hilgers 2024 | 7 (introduction) | 2 | 3,877 | 11% | none |
| Arava et al. 2003 | 6 (introduction, methods, results, discussion, conclusion) | 3 | 4,306 | 3% | none |
| Balzs et al. 2019 | 11 (introduction, results, discussion, conclusion, methods) | 3 | 3,374 | 0% | none |
| Bollon et al. 2025 | 8 (introduction, methods, results, discussion) | 5 | 4,252 | 11% | none |
| Brooks et al. 2014 | 8 (introduction, results, discussion, methods) | 5 | 3,628 | 9% | none |
| Buccitelli Selbach 2020 | 10 (introduction, conclusion) | 6 | 7,735 | 3% | none |
| Chen Guestrin 2016 | 9 (introduction, conclusion) | 13 | 6,441 | 18% | none |
| Chen et al. 2023 | 14 (introduction, results, discussion, methods) | 5 | 5,643 | 14% | none |
| Dasgupta Prensner 2024 | 22 (introduction) | 6 | 7,178 | 10% | none |
| Floor Doudna 2016 | 12 (introduction, digest, results, discussion, methods) | 7 | 6,289 | 9% | none |
| Gao et al. 2023 | 5 (introduction, results, discussion, methods) | 6 | 10,150 | 2% | none |
| Gruber Zavolan 2019 | 9 (introduction, conclusion) | 5 | 7,536 | 8% | none |
| Haberle Stark 2018 | 9 (introduction) | 4 | 8,310 | 7% | none |
| Hanahan Weinberg 2011 | 9 (introduction, conclusion) | 6 | 18,041 | 1% | none |
| Hernndez et al. 2016 | 8 (introduction, conclusion, methods) | 5 | 2,757 | 3% | none |
| Hinnebusch et al. 2016 | 6 (introduction) | 3 | 3,337 | 14% | none |
| Imielinski et al. 2012 | 9 (introduction, results, discussion, conclusion, methods) | 6 | 5,376 | 0% | none |
| Johnstone et al. 2016 | 8 (introduction, results, discussion, methods) | 6 | 7,307 | 7% | none |
| Love et al. 2014 | 7 (introduction, results, conclusion, methods) | 9 | 8,334 | 11% | none |
| Lyons et al. 2026 | 15 (digest, introduction, results, discussion, methods) | 6 | 7,558 | 4% | none |
| Mayr Bartel 2009 | 6 (introduction, results, discussion, methods) | 5 | 6,230 | 0% | none |
| Miller et al. 2022 | 8 (introduction, results, discussion, conclusion, methods) | 6 | 7,372 | 0% | none |
| Monz et al. 2025 | 10 (introduction) | 4 | 4,674 | 14% | none |
| PardoPalacios et al. 2024 | 12 (introduction, methods) | 9 | 2,877 | 6% | none |
| Perl et al. 2017 | 10 (introduction, results, discussion, conclusion, methods) | 5 | 6,601 | 6% | none |
| Pizzagalli et al. 2026 | 4 (introduction, results, discussion, methods) | 7 | 6,113 | 14% | none |
| Ritter et al. 2024 | 8 (introduction, results, discussion, methods) | 5 | 6,215 | 0% | none |
| Roach et al. 2020 | 8 (introduction, results, discussion, methods) | 5 | 6,762 | 3% | none |
| Ruggero 2026 | 7 (introduction) | 1 | 1,826 | 17% | none |
| Spies et al. 2013 | 7 (introduction, results, discussion, methods) | 5 | 7,547 | 2% | none |
| Su et al. 2024 | 12 (introduction, results, discussion, methods) | 6 | 8,070 | 2% | none |
| Tang et al. 2024 | 7 (introduction, results, discussion, methods) | 4 | 4,908 | 0% | none |
| Tian et al. 2021 | 11 (introduction, results, discussion, conclusion, methods) | 4 | 5,363 | 2% | none |
| Virtanen et al. 2020 | 13 (introduction, discussion) | 3 | 7,327 | 5% | none |
| Vogel Marcotte 2012 | 9 (introduction, conclusion) | 2 | 4,183 | 17% | none |
| Weber et al. 2022 | 10 (introduction, results, discussion, methods) | 5 | 6,362 | 11% | none |
| Xiang et al. 2017 | 6 (methods, results, discussion) | 5 | 5,156 | 8% | none |
| Zhao et al. 2017 | 8 (introduction, results, discussion, methods) | 5 | 4,136 | 7% | none |

40/40 papers with no flags.

## Round 2: second set (45 papers)

First run, before fixes: 35 of 45 with no flags.

| Paper | Sections | Figures | Words read | Paragraphs cut mid-sentence | Flags |
|---|---|---|---|---|---|
| 2014Comprehensivemolecularprofilingoflungadenocarcinomapdf | 9 (introduction, conclusion, methods) | 6 | 3,840 | 21% | none |
| Abugessaisa et al. 2017 | 7 (introduction, methods) | 2 | 940 | 9% | none |
| Agarwal Kelley 2022 | 8 (introduction, results, discussion, conclusion, methods) | 6 | 8,043 | 0% | none |
| Akirtava et al. 2025 | 9 (introduction, methods, results, discussion) | 6 | 6,006 | 3% | none |
| Anvar et al. 2018 | 10 (introduction, results, discussion, conclusion, methods) | 4 | 6,865 | 3% | none |
| Bao et al. 2023 | 7 (introduction, methods, results, discussion) | 6 | 5,401 | 2% | none |
| Bartel 2018 | 19 (introduction, conclusion) | 6 | 11,471 | 0% | none |
| CalvoRoitberg et al. 2025 | 6 (introduction, results, discussion, methods) | 6 | 7,413 | 6% | none |
| Carlyle et al. 2018 | 7 (introduction, methods, results, conclusion) | 6 | 6,041 | 7% | none |
| Chen et al. 2025 | 13 (introduction, results, discussion, methods) | 6 | 5,852 | 5% | none |
| Dong et al. 2023 | 14 (introduction, results, discussion, methods) | 5 | 6,967 | 0% | none |
| Fabbri et al. 2021 | 9 (introduction, conclusion) | 7 | 11,739 | 5% | none |
| GarcaRuiz et al. 2026 | 7 (introduction, discussion) | 1 | 2,034 | 5% | none |
| Hanahan 2022 | 8 (introduction, conclusion) | 6 | 9,790 | 7% | none |
| Jagannatha et al. 2024 | 8 (introduction, results, discussion, methods) | 5 | 5,107 | 0% | none |
| Jin et al. 2024 | 7 (introduction, methods, results, discussion) | 6 | 6,155 | 3% | none |
| Keil et al. 2025 | 8 (introduction, results, discussion, methods) | 4 | 5,019 | 0% | none |
| Korchak et al. 2024 | 9 (introduction, methods, results, conclusion) | 4 | 5,905 | 4% | none |
| Kovaka et al. 2019 | 5 (introduction, results, discussion, conclusion, methods) | 7 | 3,811 | 5% | none |
| Liang et al. 2017 | 8 (introduction, methods, results, discussion) | 6 | 5,353 | 9% | none |
| Lindeboom et al. 2019 | 13 (introduction, results, discussion, methods) | 13 | 4,092 | 0% | none |
| Lizio et al. 2015 | 7 (introduction, results, conclusion, methods) | 4 | 4,123 | 7% | none |
| LykkeAndersen Jensen 2015 | 7 (introduction, conclusion) | 6 | 7,382 | 14% | none |
| Machour et al. 2024 | 11 (introduction, results, discussion, methods) | 7 | 7,397 | 5% | none |
| Mikheenko et al. 2022 | 7 (introduction, results, discussion, methods) | 5 | 6,509 | 1% | none |
| Mudge et al. 2024 | 5 (introduction, conclusion) | 2 | 4,977 | 0% | none |
| Nanjo et al. 2022 | 6 (introduction, results, discussion, methods) | 7 | 6,842 | 4% | none |
| Niederer et al. 2022 | 9 (introduction, results, discussion, methods) | 5 | 4,380 | 9% | none |
| Prjibelski et al. 2023 | 12 (introduction, methods) | 2 | 1,859 | 0% | none |
| Schlusser et al. 2024 | 8 (introduction, results, discussion, conclusion, methods) | 4 | 7,569 | 2% | none |
| Schwanhusser et al. 2011 | 4 (introduction, discussion, methods) | 5 | 3,806 | 0% | none |
| Soulette et al. 2023 | 9 (introduction, results, discussion, methods) | 6 | 5,552 | 17% | none |
| Sugimoto Ratcliffe 2022 | 13 (introduction, results, discussion, methods) | 15 | 6,018 | 7% | none |
| Svoboda et al. 2022 | 8 (introduction, methods, results, discussion) | 5 | 6,071 | 4% | none |
| Tang et al. 2020 | 11 (introduction, results, discussion, methods) | 5 | 6,271 | 0% | none |
| Thoreen et al. 2012 | 4 (introduction, methods) | 4 | 3,147 | 15% | none |
| Tian 2005 | 6 (introduction, methods, results, discussion) | 6 | 5,619 | 3% | none |
| Veiga et al. 2022 | 6 (introduction, results, discussion, methods) | 5 | 6,051 | 2% | none |
| Wang et al. 2013 | 7 (introduction, methods, results, discussion) | 6 | 4,196 | 3% | short legend(s) ['1'] |
| Wang et al. 2017 | 8 (introduction, methods, conclusion) | 2 | 1,571 | 0% | none |
| Wick 2019 | 3 (introduction) | 0 | 504 | 0% | none |
| Yang et al. 2020 | 15 (digest, introduction, results, discussion, methods) | 7 | 5,507 | 19% | none |
| Zhang et al. 2020 | 12 (introduction, methods, results, discussion) | 6 | 5,589 | 19% | none |
| Zheng et al. 2025 | 14 (introduction, results, discussion, methods) | 14 | 8,482 | 4% | none |
| Zingone et al. 2021 | 4 (introduction, results, discussion, methods) | 5 | 6,044 | 17% | none |

44/45 papers with no flags.

The paper still flagged has a figure legend that really is one sentence long.

## Round 3: held-out set (23 papers)

First run, before fixes: 20 of 23 with no flags.

| Paper | Sections | Figures | Words read | Paragraphs cut mid-sentence | Flags |
|---|---|---|---|---|---|
| FANTOM 2014 (promoter atlas) | 13 (introduction, conclusion, methods) | 16 | 4,592 | 4% | none |
| AlfonsoGonzalez et al. 2023 | 13 (digest, introduction, results, discussion, methods) | 12 | 8,722 | 12% | none |
| Burri Zavolan 2021 | 7 (introduction, results, discussion, methods) | 6 | 5,706 | 19% | none |
| Celik Mortazavi 2022 | 9 (introduction, methods, results, discussion) | 6 | 3,579 | 14% | none |
| Chan et al. 2022 | 13 (introduction, results, discussion, methods) | 18 | 5,073 | 0% | none |
| Demircioglu et al. 2019 | 15 (digest, introduction, results, discussion, methods) | 10 | 5,355 | 5% | none |
| Garcia et al. 2026 | 11 (digest, introduction, results, methods, discussion) | 10 | 5,614 | 3% | none |
| Gruber et al. 2014 | 8 (introduction, results, discussion, methods) | 5 | 5,090 | 0% | none |
| Ly et al. 2026 | 9 (introduction, results, discussion, methods) | 5 | 4,974 | 9% | none |
| PardoPalacios et al. 2024 | 14 (results, discussion, methods) | 14 | 7,470 | 8% | none |
| Plassmeyer et al. 2025 | 17 (digest, introduction, results, discussion, methods) | 7 | 8,803 | 10% | none |
| Sample et al. 2019 | 14 (introduction, results, discussion, methods) | 4 | 5,332 | 6% | none |
| Strayer et al. 2024 | 14 (introduction, results, discussion, methods) | 8 | 8,265 | 3% | none |
| Suga et al. 2025 | 8 (introduction, methods, results, discussion) | 5 | 2,143 | 3% | none |
| Verhagen et al. 2026 | 19 (introduction, results, discussion, methods) | 18 | 9,867 | 6% | none |
| Vogel et al. 2010 | 6 (introduction, results, methods) | 4 | 4,376 | 2% | none |
| Wang et al. 2016 | 9 (introduction, results, discussion, methods) | 6 | 6,933 | 4% | none |
| West et al. 2025 | 9 (introduction, methods, results, discussion) | 6 | 10,782 | 2% | none |
| Wieder et al. 2024 | 7 (introduction, results, discussion, methods) | 4 | 4,861 | 6% | none |
| Xia et al. 2014 | 8 (introduction, results, discussion, methods) | 6 | 6,291 | 16% | none |
| Xu et al. 2025 | 12 (introduction, results, discussion, conclusion, methods) | 7 | 6,356 | 0% | none |
| Zhang et al. 2024 | 14 (introduction, results, discussion, methods) | 13 | 6,060 | 0% | none |
| Zhang et al. 2025 | 10 (introduction, results, discussion, methods) | 7 | 3,672 | 0% | figures have no legends in this PDF |

22/23 papers with no flags.

The paper still flagged is a Word-style preprint whose figures sit on pages of their own with no legends
in the PDF; the figures are picked up for the reader page but there is nothing to read aloud.

One paper in this set (47 MB, very dense vector figures) takes over three minutes; nearly all of that
is spent inside the PDF library.

## Check against PubMed Central

For 45 papers in these sets that are in PubMed Central, the parse was compared with PMC's own full text
(`scripts/compare_text.py`): the share of the reference's six-word sequences that also occur in the parse,
with bare numbers left out so citation markers don't count.

- Recall: median 92%; 39 of the 45 are above 80%.
- Precision: median 89%.

This is a strict measure, and most of the gap is not lost text. The longest missing stretches were
tables, antibody and primer lists, equations, and descriptions of supplementary files (skipped on purpose
or not in the PDF at all). The four papers near 60-70% are a method paper full of equations and three
Nature papers whose PMC copy is the author manuscript with the full online Methods, which the journal PDF
does not contain. The parse in turn holds the abstract, digest and acknowledgements, which the
reference text leaves out.

The comparison did find one real fault that no other check had caught: in a Nature Communications paper
a table caption inside small-print Methods switched the parser into "table" mode and it never came back,
losing about 1,400 words of Methods and the whole reference list. That paper went from 72% to 87%.

## Later fixes found by comparing against other copies of the same paper

Comparing the PDF parse with the publisher's web page (one paper) and with PubMed Central text (the 45 papers above) exposed four faults that the per-paper flags had not caught. All are fixed and have tests where a small invented PDF could reproduce them.

| Fault | Example | Effect of the fix |
|---|---|---|
| Legend ends with "(legend continued on next page)" and the rest was dropped | Yang 2020, Plassmeyer 2025 | about 630 legend words recovered in Yang 2020 |
| Legend carries on at the foot of the next page (Elsevier) | Zhang 2020 | about 320 legend words recovered |
| Wide table over two text columns: a column headed "Reference" was taken as the reference list, hiding everything after it | Agarwal 2022, Monz 2025, Dasgupta 2024 | Agarwal 2022 went from 52% to 91% of the PubMed Central text; Monz 2025 from 4,674 to 8,363 words |
| A page that is mostly a plot was taken for a table of contents and dropped | Su 2024 | about 240 words of Results recovered |

After these fixes the median share of PubMed Central text found is still 92% (the median paper was not affected), but the worst cases moved up.
