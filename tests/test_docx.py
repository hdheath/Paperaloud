"""Word input (all content invented)."""
import pytest

docx = pytest.importorskip("docx")

from paperaloud import load
from paperaloud.render import RenderOptions, build_script, to_text

BODY = ("Translation of the reporter was measured in three replicate cultures and the signal rose with dose. "
        "We then compared the two conditions across every gene in the panel and saw the same trend.")


@pytest.fixture(scope="module")
def draft(tmp_path_factory):
    path = tmp_path_factory.mktemp("docx") / "aims draft.docx"
    d = docx.Document()
    d.add_paragraph("A made-up proposal about reporter cultures", style="Title")
    d.add_heading("Abstract", level=1)
    d.add_paragraph("This invented abstract says what the proposal is about in a sentence or two, no more.")
    d.add_heading("Specific Aims", level=1)
    d.add_paragraph(BODY + " [TODO: add the pilot numbers here]")
    d.add_heading("Aim 1: measure the dose response", level=2)
    d.add_paragraph("In Aim 1 we will repeat the measurement at five doses (Fig. 1).")
    d.add_heading("Research Strategy", level=1)
    p = d.add_paragraph("We expect the signal to saturate")
    # a tracked deletion: must not be read
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    dele = OxmlElement("w:del")
    r = OxmlElement("w:r")
    dt = OxmlElement("w:delText")
    dt.text = " OLD WORDING"
    r.append(dt)
    dele.append(r)
    p._p.append(dele)
    p.add_run(" at the highest dose.")
    d.add_paragraph("Figure 1. Dose response of the reporter. (A) Design. (B) Signal by dose.")
    bold = d.add_paragraph()
    bold.add_run("References").bold = True
    d.add_paragraph("Example A, Sample G. A made-up paper. J Test. 2020;1:1-2.")
    d.save(str(path))
    return path


def test_docx_structure(draft):
    p = load(str(draft))
    assert p.source_format == "docx"
    assert p.title == "A made-up proposal about reporter cultures"
    assert p.abstract.startswith("This invented abstract")
    assert [s.title for s in p.sections] == ["Specific Aims", "Research Strategy", "References"]
    assert [s.title for s in p.sections[0].subsections] == ["Aim 1: measure the dose response"]
    assert p.sections[-1].kind == "references"            # a bold line used as a heading
    assert p.sections[1].paragraphs == ["We expect the signal to saturate at the highest dose."]   # deletion gone
    assert [f.label for f in p.figures] == ["Figure 1"]
    assert p.figures[0].caption.startswith("Dose response of the reporter")


def test_docx_listening_text(draft):
    p = load(str(draft))
    text = to_text(build_script(p, RenderOptions()))
    assert "Specific Aims" in text and "Figure 1. Dose response" in text
    assert "J Test" not in text                           # references are not read
    assert "TODO: add the pilot numbers" in text          # bracketed notes are kept by default
    quiet = to_text(build_script(p, RenderOptions(skip_bracketed=True)))
    assert "TODO" not in quiet and "the same trend." in quiet


def test_docx_cli(draft, tmp_path):
    from paperaloud.cli import main
    assert main([str(draft), "-o", str(tmp_path), "-f", "txt,md,html,epub", "--skip-bracketed"]) == 0
    stem = tmp_path / "aims draft"
    for ext in (".listen.txt", ".md", ".html", ".epub"):
        assert stem.with_name(stem.name + ext).exists()
    assert "TODO" not in (tmp_path / "aims draft.listen.txt").read_text()
