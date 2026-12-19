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
| Thesis proposal B | 4 (introduction) | 7 | 6,152 | 5% | none |
| AlfonsoGonzalez Hilgers 2024 | 8 (introduction, box) | 2 | 4,163 | 0% | none |
| Arava et al. 2003 | 6 (introduction, methods, results, discussion, conclusion) | 3 | 4,321 | 2% | none |
| Balzs et al. 2019 | 13 (introduction, results, discussion, conclusion, methods) | 3 | 3,374 | 0% | none |
| Bollon et al. 2025 | 8 (introduction, methods, results, discussion) | 5 | 4,253 | 11% | none |
| Brooks et al. 2014 | 8 (introduction, results, discussion, methods) | 5 | 3,632 | 9% | none |
| Buccitelli Selbach 2020 | 12 (introduction, conclusion, box) | 6 | 7,880 | 2% | none |
| Chen Guestrin 2016 | 9 (introduction, conclusion) | 13 | 6,454 | 16% | none |
| Chen et al. 2023 | 14 (introduction, results, discussion, methods) | 5 | 5,630 | 11% | none |
| Dasgupta Prensner 2024 | 22 (introduction, conclusion) | 6 | 7,389 | 8% | none |
| Floor Doudna 2016 | 11 (introduction, digest, results, discussion, methods) | 7 | 6,223 | 7% | none |
| Gao et al. 2023 | 5 (introduction, results, discussion, methods) | 6 | 10,150 | 2% | none |
| Gruber Zavolan 2019 | 9 (introduction, conclusion) | 5 | 7,849 | 10% | none |
| Haberle Stark 2018 | 11 (introduction, box) | 4 | 8,322 | 5% | none |
| Hanahan Weinberg 2011 | 9 (introduction, conclusion) | 6 | 17,984 | 0% | none |
| Hernndez et al. 2016 | 8 (introduction, conclusion, methods) | 5 | 2,760 | 3% | none |
| Hinnebusch et al. 2016 | 6 (introduction) | 3 | 3,327 | 0% | none |
| Imielinski et al. 2012 | 9 (introduction, results, discussion, conclusion, methods) | 6 | 5,375 | 0% | none |
| Johnstone et al. 2016 | 8 (introduction, results, discussion, methods) | 6 | 7,280 | 4% | none |
| Love et al. 2014 | 9 (introduction, results, conclusion, methods) | 9 | 8,338 | 11% | none |
| Lyons et al. 2026 | 16 (digest, introduction, results, discussion, methods) | 6 | 7,596 | 8% | none |
| Mayr Bartel 2009 | 8 (introduction, results, discussion, methods) | 5 | 6,234 | 0% | none |
| Miller et al. 2022 | 14 (introduction, results, discussion, conclusion, methods) | 6 | 7,376 | 0% | none |
| Monz et al. 2025 | 12 (introduction, conclusion, box) | 4 | 8,365 | 8% | none |
| PardoPalacios et al. 2024 | 12 (introduction, methods) | 9 | 2,840 | 4% | none |
| Perl et al. 2017 | 13 (introduction, results, discussion, conclusion, methods) | 5 | 6,601 | 6% | none |
| Pizzagalli et al. 2026 | 5 (introduction, results, discussion, methods) | 7 | 6,117 | 14% | none |
| Ritter et al. 2024 | 9 (introduction, results, discussion, methods) | 5 | 6,220 | 0% | none |
| Roach et al. 2020 | 8 (introduction, results, discussion, methods) | 5 | 6,730 | 3% | none |
| Ruggero 2026 | 7 (introduction) | 1 | 1,850 | 8% | none |
| Spies et al. 2013 | 7 (introduction, results, discussion, methods) | 5 | 7,552 | 2% | none |
| Su et al. 2024 | 12 (introduction, results, discussion, methods) | 6 | 8,324 | 2% | none |
| Tang et al. 2024 | 13 (introduction, results, discussion, methods) | 4 | 4,912 | 0% | none |
| Tian et al. 2021 | 16 (introduction, results, discussion, conclusion, methods) | 4 | 5,376 | 2% | none |
| Virtanen et al. 2020 | 14 (introduction, discussion, box) | 3 | 7,232 | 3% | none |
| Vogel Marcotte 2012 | 11 (introduction, conclusion, box) | 2 | 4,188 | 12% | none |
| Weber et al. 2022 | 10 (introduction, results, discussion, methods) | 5 | 6,375 | 7% | none |
| Xiang et al. 2017 | 6 (methods, results, discussion) | 5 | 5,031 | 5% | none |
| Zhao et al. 2017 | 8 (introduction, results, discussion, methods) | 5 | 4,181 | 2% | none |

40/40 papers with no flags.

## Round 2: second set (45 papers)

First run, before fixes: 35 of 45 with no flags.

| Paper | Sections | Figures | Words read | Paragraphs cut mid-sentence | Flags |
|---|---|---|---|---|---|
| 2014Comprehensivemolecularprofilingoflungadenocarcinomapdf | 9 (introduction, conclusion, methods) | 6 | 3,843 | 21% | none |
| Abugessaisa et al. 2017 | 10 (introduction, methods) | 2 | 942 | 5% | none |
| Agarwal Kelley 2022 | 14 (introduction, results, discussion, conclusion, methods) | 6 | 8,047 | 0% | none |
| Akirtava et al. 2025 | 9 (introduction, methods, results, discussion) | 6 | 6,011 | 3% | none |
| Anvar et al. 2018 | 15 (introduction, results, discussion, conclusion, methods) | 4 | 6,865 | 5% | none |
| Bao et al. 2023 | 8 (introduction, methods, results, discussion) | 6 | 5,421 | 2% | none |
| Bartel 2018 | 19 (introduction, conclusion) | 6 | 11,471 | 0% | none |
| CalvoRoitberg et al. 2025 | 6 (introduction, results, discussion, methods) | 6 | 7,410 | 6% | none |
| Carlyle et al. 2018 | 7 (introduction, methods, results, conclusion) | 6 | 6,053 | 5% | none |
| Chen et al. 2025 | 13 (introduction, results, discussion, methods) | 6 | 5,930 | 6% | none |
| Dong et al. 2023 | 15 (introduction, results, discussion, methods) | 5 | 6,967 | 0% | none |
| Fabbri et al. 2021 | 10 (introduction, conclusion, box) | 7 | 11,442 | 2% | none |
| GarcaRuiz et al. 2026 | 7 (introduction, discussion) | 1 | 2,037 | 5% | none |
| Hanahan 2022 | 8 (introduction, conclusion) | 6 | 9,776 | 2% | none |
| Jagannatha et al. 2024 | 8 (introduction, results, discussion, methods) | 5 | 5,027 | 0% | none |
| Jin et al. 2024 | 8 (introduction, methods, results, discussion) | 6 | 6,204 | 3% | none |
| Keil et al. 2025 | 8 (introduction, results, discussion, methods) | 4 | 4,965 | 0% | none |
| Korchak et al. 2024 | 9 (introduction, methods, results, conclusion) | 4 | 5,885 | 3% | none |
| Kovaka et al. 2019 | 14 (introduction, results, discussion, conclusion, methods) | 7 | 3,811 | 5% | none |
| Liang et al. 2017 | 8 (introduction, methods, results, discussion) | 6 | 5,358 | 9% | none |
| Lindeboom et al. 2019 | 13 (introduction, results, discussion, methods) | 13 | 4,092 | 0% | none |
| Lizio et al. 2015 | 11 (introduction, results, conclusion, methods) | 4 | 4,124 | 6% | none |
| LykkeAndersen Jensen 2015 | 8 (introduction, conclusion, box) | 6 | 7,405 | 11% | none |
| Machour et al. 2024 | 11 (introduction, results, discussion, methods) | 7 | 7,412 | 5% | none |
| Mikheenko et al. 2022 | 8 (introduction, results, discussion, methods) | 5 | 6,523 | 3% | none |
| Mudge et al. 2024 | 5 (introduction, conclusion) | 2 | 5,362 | 4% | none |
| Nanjo et al. 2022 | 6 (introduction, results, discussion, methods) | 7 | 6,848 | 4% | none |
| Niederer et al. 2022 | 9 (introduction, results, discussion, methods, digest) | 5 | 4,340 | 9% | none |
| Prjibelski et al. 2023 | 12 (introduction, methods) | 2 | 1,882 | 0% | none |
| Schlusser et al. 2024 | 15 (introduction, results, discussion, conclusion, methods) | 4 | 7,574 | 2% | none |
| Schwanhusser et al. 2011 | 4 (introduction, discussion, methods) | 5 | 3,809 | 0% | none |
| Soulette et al. 2023 | 9 (introduction, results, discussion, methods) | 6 | 5,562 | 17% | none |
| Sugimoto Ratcliffe 2022 | 13 (introduction, results, discussion, methods) | 15 | 6,018 | 9% | none |
| Svoboda et al. 2022 | 8 (introduction, methods, results, discussion) | 5 | 6,077 | 4% | none |
| Tang et al. 2020 | 11 (introduction, results, discussion, methods) | 5 | 6,281 | 0% | none |
| Thoreen et al. 2012 | 4 (introduction, methods) | 4 | 3,401 | 11% | none |
| Tian 2005 | 6 (introduction, methods, results, discussion) | 6 | 5,624 | 3% | none |
| Veiga et al. 2022 | 6 (introduction, results, discussion, methods) | 5 | 6,055 | 2% | none |
| Wang et al. 2013 | 7 (introduction, methods, results, discussion) | 6 | 4,201 | 3% | short legend(s) ['1'] |
| Wang et al. 2017 | 8 (introduction, methods, conclusion) | 2 | 1,576 | 0% | none |
| Wick 2019 | 3 (introduction) | 0 | 511 | 0% | none |
| Yang et al. 2020 | 15 (digest, introduction, results, discussion, methods) | 7 | 6,018 | 17% | none |
| Zhang et al. 2020 | 11 (introduction, methods, results, discussion) | 6 | 5,820 | 18% | none |
| Zheng et al. 2025 | 14 (introduction, results, discussion, methods) | 14 | 8,492 | 4% | none |
| Zingone et al. 2021 | 11 (introduction, results, discussion, methods) | 5 | 6,073 | 12% | none |

44/45 papers with no flags.

The paper still flagged has a figure legend that really is one sentence long.

## Round 3: held-out set (23 papers)

First run, before fixes: 20 of 23 with no flags.

| Paper | Sections | Figures | Words read | Paragraphs cut mid-sentence | Flags |
|---|---|---|---|---|---|
| 2014Apromoterlevelmammalianexpres | 13 (introduction, conclusion, methods) | 16 | 4,618 | 0% | none |
| AlfonsoGonzalez et al. 2023 | 17 (digest, introduction, results, discussion, methods) | 12 | 8,421 | 9% | none |
| Burri Zavolan 2021 | 7 (introduction, results, discussion, methods) | 6 | 5,709 | 19% | none |
| Celik Mortazavi 2022 | 9 (introduction, methods, results, discussion) | 6 | 3,561 | 10% | none |
| Chan et al. 2022 | 13 (introduction, results, discussion, methods) | 18 | 5,201 | 0% | none |
| Demircioglu et al. 2019 | 15 (digest, introduction, results, discussion, methods) | 10 | 5,402 | 3% | none |
| Garcia et al. 2026 | 11 (digest, introduction, results, methods, discussion) | 10 | 5,621 | 3% | none |
| Gruber et al. 2014 | 8 (introduction, results, discussion, methods) | 5 | 5,094 | 0% | none |
| Ly et al. 2026 | 9 (introduction, results, discussion, methods) | 5 | 4,959 | 7% | none |
| PardoPalacios et al. 2024 | 13 (results, discussion, methods) | 14 | 7,407 | 6% | none |
| Plassmeyer et al. 2025 | 17 (digest, introduction, results, discussion, methods) | 7 | 8,915 | 8% | none |
| Sample et al. 2019 | 14 (introduction, results, discussion, methods) | 4 | 5,332 | 5% | none |
| Strayer et al. 2024 | 14 (introduction, results, discussion, methods) | 8 | 8,260 | 2% | none |
| Suga et al. 2025 | 8 (introduction, methods, results, discussion) | 5 | 2,146 | 3% | none |
| Verhagen et al. 2026 | 19 (introduction, results, discussion, methods) | 18 | 9,871 | 6% | none |
| Vogel et al. 2010 | 6 (introduction, results, methods) | 4 | 4,328 | 2% | none |
| Wang et al. 2016 | 9 (introduction, results, discussion, methods) | 6 | 6,890 | 2% | none |
| West et al. 2025 | 9 (introduction, methods, results, discussion) | 6 | 10,787 | 2% | none |
| Wieder et al. 2024 | 13 (introduction, results, discussion, methods) | 4 | 4,865 | 7% | none |
| Xia et al. 2014 | 8 (introduction, results, discussion, methods) | 6 | 6,304 | 13% | none |
| Xu et al. 2025 | 12 (introduction, results, discussion, conclusion, methods) | 7 | 6,360 | 0% | none |
| Zhang et al. 2024 | 14 (introduction, results, discussion, methods) | 13 | 6,062 | 2% | none |
| Zhang et al. 2025 | 10 (introduction, results, discussion, methods) | 7 | 3,676 | 0% | figures have no legends in this PDF |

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

A re-run after the later fixes below used the 42 papers whose PMC text was still on hand: median recall 92%, precision 89%, 35 of 42 above 80%. (The two runs used slightly different sets of papers, so the counts are not directly comparable.)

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

After these fixes the median share of PubMed Central text found is still 92% (the median paper was not affected), but the worst cases moved up. `scripts/check_corpus.py` now flags main text that sits after the reference list, which would have caught the table fault.

## Check for silently dropped text

`scripts/coverage.py` asks a different question from the flags: of the prose-like lines printed in the PDF, how many turn up anywhere in the parse? It needs no second copy of the paper, so it ran on all three sets (107 papers; the 47 MB one was left out for time).

Almost everything it reported missing was left out on purpose: tables, boxes, author lists, affiliations and licence notes. It also found two real faults, both on the first page of a Nature letter (Thoreen 2012), and both are fixed:

- three bold lines in the middle of the abstract were taken as a heading, which cut the abstract short;
- a 239-word paragraph was thrown out as "front matter" because it held one web address and the word "received".

A first-page paragraph that is cut in two by the affiliations at the foot of the page is now put back together (Virtanen 2020 and eight other papers gained a sentence or two).

Run it on your own paper when a parse looks short:

```bash
python scripts/coverage.py paper.pdf            # share of prose lines found, and pages with a lot missing
python scripts/coverage.py paper.pdf --show 4   # the missing lines on page 4
```

## Later additions

- Boxes in review articles ("Box 1 | ...") are found by their tinted or outlined background, or by their smaller type, and read as sections of their own after the main text. Eight papers in these sets have boxes that are now read.
- Soft hyphens stored in the PDF are kept as hyphens. Nature Reviews sets every hyphen that way; before, "mRNA-level" came out as "mRNAlevel".
- Saved web pages (.html) are accepted as input. Tried on three pages only: ScienceDirect, arXiv and PubMed.

The tables above were regenerated after all of these changes.
