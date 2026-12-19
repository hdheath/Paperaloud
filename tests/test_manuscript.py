"""Preprint-style manuscripts and small-print layouts (all content invented)."""
from collections import Counter

import pytest
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from paperaloud.clean import clean_caption
from paperaloud.model import classify_heading
from paperaloud.pdf import _body_size, _mend_breaks, _small_body_size, parse_pdf
from paperaloud.render import RenderOptions, build_script, to_markdown, to_text

W, H = letter
FILLER = ("The reporter was measured in three replicate cultures and the signal rose with dose. "
          "We then compared the two conditions across every gene in the panel and saw the same trend. ")


def _lines(c, x, y, font, size, lines, leading=None):
    c.setFont(font, size)
    for t in lines:
        c.drawString(x, y, t)
        y -= leading or size * 1.6
    return y


def _wrap(c, text, font, size, width):
    out, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if c.stringWidth(t, font, size) <= width:
            cur = t
        else:
            out.append(cur)
            cur = w
    return out + [cur]


@pytest.fixture(scope="module")
def manuscript(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("ms") / "manuscript.pdf")
    c = canvas.Canvas(path, pagesize=letter)
    c.setAuthor("Administrator")
    # Page 1: title in ordinary type, then the byline.
    y = _lines(c, 72, H - 80, "Helvetica", 12, ["QUIETSEQ: a made-up tool for counting long-",
                                               "read transcripts in test documents"])
    y = _lines(c, 72, y - 10, "Helvetica", 11, ["Ada Example, Grace Sample, Alan Placeholder"])
    _lines(c, 72, y - 10, "Helvetica", 11, ["Department of Examples, Test University, Nowhere."])
    c.showPage()
    # Page 2: headings all in one bold style.
    y = H - 80
    for head, n in [("Abstract", 3), ("Introduction", 4), ("Results", 0), ("A first finding about reporters", 3),
                    ("A second finding about dose", 3), ("Discussion", 3)]:
        y = _lines(c, 72, y, "Helvetica-Bold", 12, [head]) - 2
        if n:
            y = _lines(c, 72, y, "Helvetica", 11, _wrap(c, FILLER * n, "Helvetica", 11, W - 144), 14) - 12
        if y < 150:
            c.showPage()
            y = H - 80
    y = _lines(c, 72, y, "Helvetica-Bold", 12, ["Reference"]) - 2
    _lines(c, 72, y, "Helvetica", 11, ["1. Example, A. & Sample, G. A made-up paper. J. Test. 1, 1-2 (2020).",
                                       "2. Placeholder, A. Another made-up paper. J. Test. 2, 3-4 (2021)."], 14)
    c.showPage()
    # Page 4: a figure page with only a label.
    c.setFont("Helvetica-Bold", 15)
    c.drawString(40, H - 50, "Figure 1")
    for i in range(6):
        c.rect(80 + i * 70, 200, 50, 60 + 40 * i, fill=1)
    c.line(70, 195, 520, 195)
    c.line(70, 195, 70, 520)
    c.showPage()
    c.save()
    return path


def test_manuscript_title_byline_and_structure(manuscript):
    p = parse_pdf(manuscript)
    assert p.title == "QUIETSEQ: a made-up tool for counting long-read transcripts in test documents"
    assert p.authors == ["Ada Example", "Grace Sample", "Alan Placeholder"]      # not "Administrator"
    kinds = [s.kind for s in p.sections]
    assert kinds[:3] == ["introduction", "results", "discussion"]
    results = p.sections[1]
    assert [s.title for s in results.subsections] == ["A first finding about reporters",
                                                      "A second finding about dose"]
    assert p.sections[-1].kind == "references"            # headed "Reference"


def test_label_only_figure_page(manuscript):
    p = parse_pdf(manuscript)
    assert [f.label for f in p.figures] == ["Figure 1"]
    f = p.figures[0]
    assert f.caption == "" and f.page == 3 and f.bbox
    sc = build_script(p, RenderOptions(figures="end"))
    assert "Figure description" not in to_text(sc)        # nothing to read aloud
    assert "no legend found" in to_markdown(sc)


def test_legend_title_and_body_in_different_sizes(tmp_path):
    path = str(tmp_path / "legend.pdf")
    c = canvas.Canvas(path, pagesize=letter)
    y = _lines(c, 72, H - 80, "Times-Bold", 12, ["Results"]) - 2
    y = _lines(c, 72, y, "Times-Roman", 10, _wrap(c, FILLER * 8, "Times-Roman", 10, W - 144), 13)
    c.rect(120, 330, 300, 150, fill=1)
    y = _lines(c, 150, 310, "Times-Bold", 9, ["Fig. 1. Dose changes the reporter signal"], 12)
    _lines(c, 150, y, "Times-Roman", 10, ["(A) Design of the reporter used in every panel here.",
                                          "(B) Signal in the three replicate cultures by dose."], 13)
    c.showPage()
    c.save()
    p = parse_pdf(path)
    cap = p.figures[0].caption
    assert cap.startswith("Dose changes the reporter signal") and "(B) Signal" in cap
    assert "signal. Panel A: Design" in clean_caption(cap)


def test_body_size_ignores_heavy_small_print():
    words = [{"text": "x" * 100, "size": 7.5}] * 12 + [{"text": "x" * 100, "size": 9.5}] * 8 + \
            [{"text": "x" * 100, "size": 14.0}]
    assert _body_size(words) == 9.5
    assert _small_body_size(words, 9.5) == 7.5
    assert _body_size([{"text": "x" * 100, "size": 10.0}] * 5 + [{"text": "x" * 10, "size": 12.0}]) == 10.0


@pytest.mark.parametrize("title,kind", [
    ("Reference", "references"), ("References and notes", "references"),
    ("Methods summary", "methods"), ("Material and methods", "methods"),
    ("Experimental model and subject details", "methods"),
    ("Outlook", "conclusion"), ("Summary", "abstract"), ("Online content", "acknowledgments"),
    ("Data availability", "acknowledgments"), ("Supplementary materials", "supplementary"),
])
def test_more_headings(title, kind):
    assert classify_heading(title) == kind


def test_mend_breaks():
    vocab = Counter({"carcinogenesis": 3, "long-read": 4, "read": 9})
    assert _mend_breaks("impedes carcino- genesis in long- read data", vocab) == \
        "impedes carcinogenesis in long-read data"


def test_library_search(tmp_path):
    from paperaloud.library import looks_like_query, search
    for key, name in [("AB12", "Wick - 2019 - Badread simulation of error-prone long reads.pdf"),
                      ("CD34", "Çelik and Mortazavi - 2022 - Analysis of long reads with LAPA.pdf"),
                      ("EF56", "Çelik and Mortazavi - 2022 - Analysis of long reads with LAPA.pdf"),
                      ("GH78", "notes.txt")]:
        (tmp_path / key).mkdir()
        (tmp_path / key / name).write_bytes(b"%PDF-1.4")
    assert [p.name[:4] for p in search("long reads", tmp_path)] == ["Wick", "Çeli"]   # duplicate dropped
    assert search("celik 2022", tmp_path)[0].parent.name in ("CD34", "EF56")           # accents folded
    assert search("ritter", tmp_path) == []
    assert looks_like_query("ritter 2024") and not looks_like_query("paper.pdf")
    assert not looks_like_query("12345678")


def test_cli_finds_paper_by_words(tmp_path, sample_pdf, capsys):
    import shutil
    from paperaloud.cli import main
    lib = tmp_path / "lib" / "ZZ99"
    lib.mkdir(parents=True)
    shutil.copy(sample_pdf, lib / "Example et al. - 2026 - A made-up test paper.pdf")
    assert main(["made-up 2026", "--library", str(tmp_path / "lib"), "--outline"]) == 0
    got = capsys.readouterr()
    assert "Found Example" in got.err
    assert main(["nosuchword", "--library", str(tmp_path / "lib"), "--outline"]) == 1


def test_feed(tmp_path):
    import json
    from xml.etree import ElementTree as ET
    from paperaloud.feed import write_feed
    (tmp_path / "paper one.listen.m4a").write_bytes(b"0" * 10)
    (tmp_path / "paper one.podcast.m4a").write_bytes(b"0" * 20)
    (tmp_path / "paper one.json").write_text(json.dumps(
        {"title": "A & B in <cells>", "authors": ["Ada Example", "Grace Sample"], "journal": "J. Test.",
         "year": 2026, "abstract": "We tested it."}))
    root = ET.parse(write_feed(tmp_path, "https://example.org/papers")).getroot()
    items = root.findall("./channel/item")
    assert len(items) == 2
    titles = sorted(i.findtext("title") for i in items)
    assert titles == ["A & B in <cells> (discussion)", "A & B in <cells> (full text)"]
    enc = items[0].find("enclosure")
    assert enc.get("url").startswith("https://example.org/papers/paper%20one.") and enc.get("type") == "audio/mp4"
    assert "Ada Example et al., J. Test. 2026. We tested it." == items[0].findtext("description")


def test_digest(manuscript, sample_pdf, tmp_path):
    from paperaloud.cli import main
    from paperaloud.digest import build_digest
    papers = [parse_pdf(manuscript), parse_pdf(str(sample_pdf))]
    papers[0].overview = "This one is about a made-up tool."
    text, md = build_digest(papers)
    assert text.startswith("Paper briefing. 2 papers.") and "Paper 2 of 2." in text
    assert "Ada Example and colleagues" in text and "Claude's note. This one is about" in text
    assert md.count("\n## ") == 2 and "min to listen in full" in md
    assert main([manuscript, str(sample_pdf), "-o", str(tmp_path), "-f", "txt", "--digest"]) == 0
    assert (tmp_path / "digest.listen.txt").exists() and (tmp_path / "digest.md").exists()


@pytest.fixture(scope="module")
def nature_style(tmp_path_factory):
    """Main text at 9.5 pt, a two-column legend at 7 pt, and an Extended Data figure with the same number."""
    path = str(tmp_path_factory.mktemp("nat") / "nature.pdf")
    c = canvas.Canvas(path, pagesize=letter)
    y = _lines(c, 40, H - 60, "Helvetica-Bold", 11, ["Results"]) - 2
    _lines(c, 40, y, "Times-Roman", 9.5, _wrap(c, FILLER * 9 + "See Fig. 1 and Extended Data Fig. 1.",
                                               "Times-Roman", 9.5, W - 80), 12)
    c.rect(60, 330, 480, 160, fill=1)
    legend = ("Fig. 1 | Dose changes the reporter signal. a, Design of the reporter used in every panel. "
              "b, Signal in three replicate cultures by dose. c, The same cultures after washing, shown with "
              "the untreated control and a second batch of cells that were grown apart from the rest. "
              "d, Summary of all doses in one panel. Bars show the mean of the replicate cultures and "
              "the error bars show their spread across the three batches.")
    rows = _wrap(c, legend, "Helvetica", 7, 252)
    half = (len(rows) + 1) // 2
    _lines(c, 40, 310, "Helvetica", 7, rows[:half], 10)
    _lines(c, 306, 310, "Helvetica", 7, rows[half:], 10)
    c.showPage()
    c.rect(60, 430, 480, 300, fill=1)
    _lines(c, 40, 410, "Helvetica", 7, ["Extended Data Fig. 1 | A longer legend for the extra figure. a, This legend",
                                        "is longer than the one for the main figure with the same number, and it used",
                                        "to replace it. b, More words about panels that only appear in this figure,",
                                        "with enough detail to outweigh the main legend by a comfortable margin here."], 10)
    c.showPage()
    c.save()
    return path


def test_two_column_legend_and_extended_data(nature_style):
    p = parse_pdf(nature_style)
    figs = {f.label: f for f in p.figures}
    assert set(figs) == {"Figure 1", "Extended Data Figure 1"}
    main = figs["Figure 1"].caption
    assert main.startswith("Dose changes the reporter signal")
    assert "second batch of cells that were grown apart" in main and main.endswith("three batches")   # both blocks
    assert figs["Extended Data Figure 1"].caption.startswith("A longer legend")
    text = to_text(build_script(p))
    assert "Figure 1. Dose changes" in text and "A longer legend" not in text           # extras are not read by default
    assert "A longer legend" in to_text(build_script(p, RenderOptions(supplementary_figures=True)))
    assert "Bars show" not in " ".join(s.all_text() for s in p.sections)               # legend text stays out of the body


def test_equations_and_small_fixes():
    from paperaloud.clean import clean_for_listening as clean
    from paperaloud.pdf import _restore_hyphens, _byline_names
    math = "We add the term. [ l (y, y ˆ) + g f (x) + h f (x)] + Ω(f) where g = ∂ l (y, y ˆ) and h = ∂ l (y, y ˆ) hold. We then prune."
    assert clean(math) == "We add the term. Equation omitted. We then prune."
    assert "Equation omitted" not in clean("We used n = 3 replicates and P < 0.05 as the cutoff (t = 2.1, df = 4).")
    assert clean("ends (Figure-1.a). Next (Zhang et al., Chu et al.) done.") == "Ends. Next done."
    assert "5-prime and 3-prime ends" in clean("with 5 and 3′ ends")
    assert clean("As shown in Figure 2 c, cells grew.") == "As shown in Figure 2c, cells grew."
    vocab = Counter({"full-length": 5, "fulllength": 1})
    assert _restore_hyphens("only fulllength reads", vocab) == "only full-length reads"
    assert _byline_names("Ada Example o , Grace M Sample ,a,b, * and ALAN PLACEHOLDER") == \
        ["Ada Example", "Grace M Sample", "Alan Placeholder"]
    assert _byline_names("Department of Examples, Test University, Nowhere") == []


def test_compare_text_script(manuscript, tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("compare_text", "scripts/compare_text.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    ours = mod.parsed_text(manuscript)
    r, p = mod.score(ours, ours)
    assert r == 100 and p == 100
    r, p = mod.score(ours, ours + " " + "an extra passage that the parse does not hold at all " * 8)
    assert r < 100 and p == 100
    assert mod.missing(ours, ours + " " + " ".join(f"word{i}" for i in range(60)))


def test_epub(nature_style, tmp_path):
    import zipfile
    from xml.etree import ElementTree as ET
    from paperaloud.epub import to_epub
    p = parse_pdf(nature_style)
    p.title = "Dose & signal <in> cells"
    out = to_epub(p, tmp_path / "paper.epub", pdf_path=nature_style)
    z = zipfile.ZipFile(out)
    first = z.infolist()[0]
    assert first.filename == "mimetype" and first.compress_type == zipfile.ZIP_STORED
    assert z.read("mimetype") == b"application/epub+zip"
    names = z.namelist()
    for n in names:
        if n.endswith((".xhtml", ".opf", ".xml")):
            ET.fromstring(z.read(n))                     # well-formed
    opf = z.read("OEBPS/content.opf").decode()
    assert "Dose &amp; signal &lt;in&gt; cells" in opf and 'properties="nav"' in opf
    assert any(n.endswith(".jpg") for n in names)        # the figure picture is inside
    body = "".join(z.read(n).decode() for n in names if n.startswith("OEBPS/ch"))
    assert "<figcaption><b>Figure 1.</b> Dose changes" in body and "<h2>Results</h2>" in body
    assert "A longer legend" not in body                 # extended data stays out by default


def test_table_does_not_swallow_what_follows(tmp_path):
    path = str(tmp_path / "table.pdf")
    c = canvas.Canvas(path, pagesize=letter)
    y = _lines(c, 72, H - 80, "Helvetica-Bold", 12, ["Results"]) - 2
    y = _lines(c, 72, y, "Helvetica", 11, _wrap(c, FILLER * 6, "Helvetica", 11, W - 144), 14) - 14
    y = _lines(c, 72, y, "Helvetica", 11, ["Table 1. Doses used in each culture"], 14)
    for row in ["Culture    Dose    Batch", "A          1.0     one", "B          2.0     two"]:
        y = _lines(c, 72, y, "Helvetica", 11, [row], 14)
    # No extra space before what follows: neither line starts a "new block".
    y = _lines(c, 72, y, "Helvetica", 11, _wrap(c, "After the table the text simply carries on with a full line "
                                                "of ordinary prose about the cultures, which must not be lost. " * 3,
                                                "Helvetica", 11, W - 144), 14)
    y = _lines(c, 72, y, "Helvetica-Bold", 12, ["References"], 14)
    _lines(c, 72, y, "Helvetica", 11, ["Example A, Sample G. A made-up paper about reporter cultures. J Test. 2020;1:1-2.",
                                       "Placeholder A. Another made-up paper about doses and batches. J Test. 2021;2:3-4."], 14)
    c.showPage()
    c.save()
    p = parse_pdf(path)
    body = " ".join(s.all_text() for s in p.sections if s.kind != "references")
    assert "which must not be lost" in body and "2.0" not in body        # prose kept, cells dropped
    refs = [s for s in p.sections if s.kind == "references"]
    assert refs and "Another made-up paper" in refs[0].all_text()


def test_audio_chapters(tmp_path, monkeypatch):
    import shutil
    import subprocess
    import sys
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("needs ffmpeg")
    from paperaloud.audio import narrate
    fake = tmp_path / "fake_tts.py"
    fake.write_text("import sys, wave\n"
                    "w = wave.open(sys.argv[1], 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)\n"
                    "w.writeframes(b'\\x00\\x00' * 4000); w.close()\n")
    monkeypatch.setenv("PAPERALOUD_TTS_CMD", f"{sys.executable} {fake} {{out}}")
    text = "A made-up title.\n\nBy nobody.\n\nSection: Introduction.\n\nSome words.\n\nSection: Results.\n\nMore words.\n"
    out = narrate(text, tmp_path / "paper.listen", log=lambda m: None)
    assert out.suffix == ".m4a"
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_chapters", "-of", "csv=p=0", str(out)],
                           capture_output=True, text=True).stdout
    names = [line.rsplit(",", 1)[-1] for line in probe.strip().splitlines()]
    assert names == ["Start", "Introduction", "Results"]


def test_shelf_page(manuscript, sample_pdf, tmp_path):
    from paperaloud.cli import main
    (tmp_path / "notes.html").write_text("<html><title>not a reader</title></html>")
    assert main([manuscript, str(sample_pdf), "-o", str(tmp_path), "-f", "epub", "--index"]) == 0
    page = (tmp_path / "index.html").read_text()
    assert page.count('class="card"') == 2 and "not a reader" not in page
    assert "QUIETSEQ" in page and "Ada Example et al." in page and ">EPUB</a>" in page


def test_control_characters():
    from paperaloud.pdf import _norm
    from paperaloud.epub import escape
    assert _norm("a be\x00er pa\x00ern\x07 here") == "a better pattern here"
    assert escape("a <b> \x01c") == "a &lt;b&gt; c"


def test_legend_continued_on_next_page(tmp_path):
    """Cell Press style: the legend stops at "(legend continued on next page)" and the remaining
    panels sit in small print at the foot of the following page, above other small print."""
    path = str(tmp_path / "continued.pdf")
    c = canvas.Canvas(path, pagesize=letter)
    body = _wrap(c, FILLER * 9, "Times-Roman", 10, W - 144)
    y = _lines(c, 72, H - 80, "Times-Bold", 12, ["Results"]) - 2
    _lines(c, 72, y, "Times-Roman", 10, body[:8], 13)
    c.rect(120, 250, 300, 300, fill=1)
    y = _lines(c, 72, 130, "Times-Bold", 7.5, ["Figure 1. Dose changes the reporter signal"], 9.5)
    y = _lines(c, 72, y, "Times-Roman", 7.5, ["(A) Design of the reporter used in every panel of this figure and the next one.",
                                              "(B) Signal in the three replicate cultures, plotted by dose given."], 9.5)
    _lines(c, 400, y, "Times-Italic", 7.5, ["(legend continued on next page)"])
    c.showPage()
    y = _lines(c, 72, H - 80, "Times-Roman", 10, body[8:30], 13)
    y = _lines(c, 72, 160, "Times-Roman", 7.5, ["(C) The same measurement repeated in a second cell line with matched doses.",
                                                "Bars show the mean of the replicates.",
                                                "(D and E) Controls without the reporter gave no signal at any dose."], 9.5)
    _lines(c, 72, y - 14, "Times-Roman", 7.5, ["Present address: an institute that has nothing to do with the legend above."], 9.5)
    c.showPage()
    c.save()
    p = parse_pdf(path)
    cap = p.figures[0].caption
    assert "(B) Signal" in cap and "(C) The same measurement" in cap and "(D and E) Controls" in cap
    assert "continued" not in cap and "Present address" not in cap
    text = " ".join(q for s in p.sections for t in s.walk() for q in t.paragraphs)
    assert "second cell line" not in text


def test_wide_table_over_two_columns(tmp_path):
    """A table across both text columns: its right half comes up in reading order after the
    text under its left half, and a column called "Reference" is not the reference list."""
    path = str(tmp_path / "wide.pdf")
    c = canvas.Canvas(path, pagesize=letter)
    colw = (W - 144 - 20) / 2
    left, right = 72, 72 + colw + 20
    body = _wrap(c, FILLER * 12, "Times-Roman", 10, colw)
    y = _lines(c, left, H - 80, "Times-Bold", 12, ["Results"]) - 2
    _lines(c, left, y, "Times-Roman", 10, body[:40], 13)
    _lines(c, right, H - 80, "Times-Roman", 10, body[40:86], 13)
    c.showPage()
    y = _lines(c, left, H - 80, "Times-Roman", 8, ["Table 1. Genes examined in this made-up study"], 12)
    xs = [left, left + 110, right + 20, right + 170]
    rows = [("Gene name", "Tissue", "Proposed function", "Reference")] + \
           [(g, "liver", "Not known", str(n)) for g, n in zip(["AAA1", "BBB2", "CCC3", "DDD4"], [12, 14, 15, 19])]
    for k, row in enumerate(rows):
        for x, cell in zip(xs, row):
            _lines(c, x, y, "Times-Bold" if k == 0 else "Times-Roman", 8, [cell])
        y -= 11
    under = _wrap(c, "Below the table the left column carries on with ordinary prose about the genes. " * 4
                  + "The sentence that crosses the columns starts here and", "Times-Roman", 10, colw)
    _lines(c, left, y - 14, "Times-Roman", 10, under, 13)
    over = _wrap(c, "finishes on the right, under the other half of the table. " + FILLER * 2, "Times-Roman", 10, colw)
    yr = _lines(c, right, y - 14, "Times-Roman", 10, over, 13) - 8
    yr = _lines(c, right, yr, "Times-Bold", 12, ["Discussion"]) - 2
    _lines(c, right, yr, "Times-Roman", 10, _wrap(c, "The made-up genes behave much as expected in every tissue. " * 4,
                                                   "Times-Roman", 10, colw), 13)
    c.showPage()
    c.save()
    p = parse_pdf(path)
    assert not any(s.kind == "references" for s in p.sections)
    assert [s.kind for s in p.sections] == ["results", "discussion"]
    text = p.sections[0].all_text()
    assert "starts here and finishes on the right" in text
    assert "Not known" not in text and "Proposed function" not in text


def test_coverage_script(manuscript):
    import importlib.util
    import pathlib
    spec = importlib.util.spec_from_file_location(
        "coverage_script", pathlib.Path(__file__).parent.parent / "scripts" / "coverage.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    pct, pages = mod.measure(manuscript[0] if isinstance(manuscript, tuple) else manuscript)
    assert pct > 90 and pages


def test_box_in_a_review(tmp_path):
    """A box (a titled aside in smaller type) becomes its own section, read after the main text,
    and the paragraph it interrupts carries on."""
    path = str(tmp_path / "box.pdf")
    c = canvas.Canvas(path, pagesize=letter)
    body = _wrap(c, FILLER * 10, "Times-Roman", 10, W - 144)
    y = _lines(c, 72, H - 80, "Times-Bold", 12, ["Results"]) - 2
    y = _lines(c, 72, y, "Times-Roman", 10, body[:10] + ["The sentence that the box interrupts starts on this line and"], 13) - 10
    y = _lines(c, 72, y, "Times-Roman", 9, ["Box 1 | Measuring the signal in culture"], 11.5)
    y = _lines(c, 72, y, "Times-Bold", 8.5, ["Absolute and relative values"], 11)
    aside = _wrap(c, "Absolute values are given in molecules per cell, whereas relative values compare two "
                  "conditions and need no calibration at all. " * 4, "Times-Roman", 8.5, W - 144)
    y = _lines(c, 72, y, "Times-Roman", 8.5, aside, 11) - 12
    y = _lines(c, 72, y, "Times-Roman", 10, ["carries on below the box without losing a single word of it."] + body[10:16], 13) - 6
    y = _lines(c, 72, y, "Times-Bold", 12, ["References"], 14)
    _lines(c, 72, y, "Times-Roman", 10, ["Example A, Sample G. A made-up paper about reporter cultures. J Test. 2020;1:1-2.",
                                         "Placeholder A. Another made-up paper about doses and batches. J Test. 2021;2:3-4."], 13)
    c.showPage()
    c.save()
    p = parse_pdf(path)
    kinds = [s.kind for s in p.sections]
    assert kinds == ["results", "box", "references"]
    box = p.sections[1]
    assert box.title == "Box 1. Measuring the signal in culture"
    assert box.paragraphs[0].startswith("Absolute and relative values. Absolute values are given")
    text = p.sections[0].all_text()
    assert "starts on this line and carries on below the box" in text and "molecules per cell" not in text
