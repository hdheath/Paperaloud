"""Unit tests for reading order and the text repairs in the PDF parser."""
from __future__ import annotations

from collections import Counter

from paperaloud.layout import xy_order
from paperaloud.pdf import (_apply_scripts, _attach_scripts, _fix_hyphen_slips, _fix_ligatures,
                            _looks_like_name, _readable)


def box(text, x0, x1, top, h=9):
    return {"text": text, "x0": x0, "x1": x1, "top": top, "bottom": top + h}


def column(prefix, x0, x1, top, n, step=12):
    return [box(f"{prefix}{i}", x0, x1, top + i * step) for i in range(n)]


def order(boxes):
    return [w["text"] for leaf in xy_order(boxes) for w in leaf]


def test_two_columns_under_full_width_title():
    boxes = [box("TITLE", 50, 550, 40)] + column("L", 50, 290, 80, 6) + column("R", 310, 550, 80, 6)
    got = order(boxes)
    assert got[0] == "TITLE"
    assert got[1:7] == [f"L{i}" for i in range(6)]
    assert got[7:] == [f"R{i}" for i in range(6)]


def test_layout_changes_partway_down_the_page():
    # Two columns on top; below, a narrow text column beside a wide figure legend.
    top = column("L", 50, 290, 60, 5) + column("R", 310, 550, 60, 5)
    bar = [box("BAR", 50, 550, 130)]
    bottom = column("N", 50, 200, 160, 6) + column("CAP", 215, 550, 160, 6)
    got = order(top + bar + bottom)
    assert got.index("L4") < got.index("R0") < got.index("BAR") < got.index("N0")
    assert got.index("N5") < got.index("CAP0")       # narrow column read fully before the legend


def test_three_columns():
    boxes = column("A", 40, 200, 50, 5) + column("B", 215, 375, 50, 5) + column("C", 390, 550, 50, 5)
    got = order(boxes)
    assert got == [f"A{i}" for i in range(5)] + [f"B{i}" for i in range(5)] + [f"C{i}" for i in range(5)]


def test_single_column_stays_one_leaf():
    leaves = xy_order(column("P", 50, 550, 50, 10))
    assert len(leaves) == 1 and [w["text"] for w in leaves[0]] == [f"P{i}" for i in range(10)]


def word(text, x0, x1, top, size, font="Body"):
    return {"text": text, "x0": x0, "x1": x1, "top": top, "bottom": top + size, "size": size,
            "fontname": font}


def test_superscript_citations_are_dropped_and_subscripts_glued():
    line = [word("cancer", 50, 80, 100, 9), word("cells", 83, 105, 100, 9), word(".", 120, 122, 100, 9),
            word("Met-tRNA", 130, 170, 100, 9), word("binds", 180, 205, 100, 9),
            word("10", 210, 220, 100, 9), word("cells", 230, 250, 100, 9)]
    sup_cite = [word("12,13", 106, 118, 99, 5.5)]
    sub = [word("i", 170.5, 173, 105, 5.5)]
    exponent = [word("5", 220.5, 224, 99, 5.5)]
    rows = _attach_scripts([line, sup_cite, sub, exponent])
    assert len(rows) == 1
    text = " ".join(w["text"] for w in _apply_scripts(sorted(rows[0], key=lambda w: w["x0"])))
    assert "12,13" not in text
    assert "Met-tRNAi" in text
    assert "10^5" in text


def test_ligature_and_hyphen_repairs():
    assert _fix_ligatures("speci fi cally in fl uence the fi rst ef fi ciency") == \
        "specifically influence the first efficiency"
    vocab = Counter({"wide": 3, "initiation": 2})
    assert _fix_hyphen_slips("Genome-w ide and pre-i nitiation", vocab) == "Genome-wide and pre-initiation"


def test_label_rows_are_not_prose():
    assert not _readable("RBBP6 CPSF3 PPP1CA PCF11 NUDT21 PABPC1 CSTF3 CPSF7 CPSF4 PAPOLG CPSF1")
    assert _readable("We measured the translation of each isoform in the polysome fractions.")


def test_author_names():
    assert _looks_like_name("Davide Ruggero") and _looks_like_name("Jennifer A. Doudna")
    assert _looks_like_name("Fergal J. Martin and Adam Frankish")
    assert not _looks_like_name("Key Points") and not _looks_like_name("Results and discussion")
    assert not _looks_like_name("Splicing and translation")


def test_heading_above_a_new_layout_goes_with_it():
    # Top band: a narrow info column beside a wide abstract. Below: a heading in the
    # left column, then two-column text. The heading must be read after the abstract.
    info = column("I", 40, 140, 100, 8)
    abstract = column("ABS", 210, 560, 100, 8)
    heading = [box("HEAD", 40, 110, 230)]
    body = column("L", 40, 290, 245, 5) + column("R", 305, 560, 245, 5)
    got = order(info + abstract + heading + body)
    assert got.index("ABS7") < got.index("HEAD") < got.index("L0") < got.index("R0")


def test_short_last_line_stays_with_its_column():
    left = column("L", 50, 290, 60, 6)
    right = column("R", 310, 550, 60, 4)            # right column ends earlier
    bar = [box("BAR", 50, 550, 150)]
    got = order(left + right + bar)
    assert got.index("L5") < got.index("R0") and got.index("R3") < got.index("BAR")
