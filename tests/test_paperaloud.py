from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from paperaloud import load
from paperaloud.clean import clean_caption, clean_for_listening
from paperaloud.cli import main
from paperaloud.fetch import classify_id
from paperaloud.jats import parse_jats
from paperaloud.render import RenderOptions, build_script, chapters, to_markdown, to_text

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def sample_pdf(tmp_path_factory):
    from make_pdf import build
    p = tmp_path_factory.mktemp("pdf") / "sample.pdf"
    build(str(p))
    return p


# --- JATS -------------------------------------------------------------------

def test_jats_structure():
    p = parse_jats(FIX / "sample_jats.xml")
    assert p.title.startswith("Isoform-specific translation")
    assert p.authors == ["Harrison Heath", "Jane Doe", "Richard Roe"]
    assert p.year == "2026" and p.journal == "Journal of Test Biology"
    assert "Background." in p.abstract
    kinds = [s.kind for s in p.sections]
    assert kinds == ["introduction", "results", "discussion", "methods"]
    assert p.sections[1].subsections[0].title == "Long reads resolve full-length isoforms"
    assert p.figures[0].label == "Figure 1"
    assert "(A) Fraction of reads" in p.figures[0].caption


def test_jats_citations_dropped_and_speech():
    p = parse_jats(FIX / "sample_jats.xml")
    txt = to_text(build_script(p))
    assert "Arava" not in txt          # author-year citation removed
    assert " 1," not in txt and "ends 1" not in txt
    assert "5-prime and 3-prime ends" in txt
    assert "P less than 0.01" in txt and "n equals 3" in txt
    assert "Materials and Methods" not in txt          # methods skipped by default
    assert "Figure description. Figure 1." in txt
    # figure placed right after the paragraph that first mentions it
    assert txt.index("less polysome-associated") < txt.index("Figure description. Figure 1.")


def test_methods_option():
    p = parse_jats(FIX / "sample_jats.xml")
    txt = to_text(build_script(p, RenderOptions(include_methods=True)))
    assert "37 degrees Celsius" in txt and "10 micromolar drug" in txt


# --- cleaning -----------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("as shown before (Smith et al., 2020; Jones and Lee, 2019).", "As shown before."),
    ("as shown before [1, 3–5].", "As shown before."),
    ("in cells (Fig. 1A; Corsi et al. 2015). Next", "In cells. Next"),
    ("respectively (Figure 1 B) here", "Respectively here"),
    ("a value (P < 0.05; Supplementary Fig. S3) was", "A value (P less than 0.05) was"),
    ("the 3′ UTR is ~200 nt", "The 3-prime UTR is about 200 nucleotides"),
    ("from Friedman et al. We show", "From Friedman and colleagues. We show"),
    ("observed (Nott et al., 2003; 2004) here", "Observed here"),
    ("keep (three replicates; Figure 4) this", "Keep (three replicates) this"),
    ("them (Figure 4C, left panel) x", "Them x"),
    ("CNAs (Figure 3a, P = 0.0007) x", "CNAs (P equals 0.0007) x"),
    ("keep (Figure 2 shows the opposite trend) x", "Keep (Figure 2 shows the opposite trend) x"),
    ("nt (Figure 1E,F and discussed below) x", "Nt x"),
    ("mutations (Figure 2, Fisher’s exact test, P = 0.01) x", "Mutations (Fisher’s exact test, P equals 0.01) x"),
    ("content (Figure 2c and Additional file 1: Figure S1c) x", "Content x"),
])
def test_clean_cases(raw, expected):
    assert clean_for_listening(raw, numbered=True) == expected


def test_caption_panels():
    out = clean_caption("Title here. (A) First panel. (B) Second panel.")
    assert "Panel A: First panel." in out and "Panel B: Second panel." in out
    out = clean_caption("Overview. a | Precursor mRNAs mature. b | The poly(A) complex. c Schematic of it.")
    assert "Panel A: Precursor" in out and "Panel B: The poly(A) complex." in out
    assert "Panel C: Schematic" in out


# --- PDF ----------------------------------------------------------------------

def test_pdf_structure(sample_pdf):
    p = load(str(sample_pdf))
    assert p.title == "Isoform-specific translation in a test cell line"
    kinds = [s.kind for s in p.sections]
    assert "introduction" in kinds and "results" in kinds and "discussion" in kinds
    assert "references" in kinds
    res = [s for s in p.sections if s.kind == "results"][0]
    assert res.subsections and res.subsections[0].title == "Long reads resolve isoforms"
    assert p.abstract.startswith("Alternative untranslated regions")
    assert [f.label for f in p.figures] == ["Figure 1"]
    assert "Error bars show" in p.figures[0].caption


def test_pdf_reading_order_and_cleanup(sample_pdf):
    p = load(str(sample_pdf))
    txt = to_text(build_script(p))
    assert txt.index("COLUMN-ONE-MARKER") < txt.index("COLUMN-TWO-MARKER")
    assert "Journal of Test Biology 12:345" not in txt    # running header removed
    assert "Page 1 of 3" not in txt                       # footer removed
    assert "translation" in txt and "trans- lation" not in txt and "trans-lation" not in txt
    assert "Relative TE" not in txt                        # in-figure label dropped
    assert "A paper about translation" not in txt          # references skipped
    assert "[1, 2]" not in txt and "Smith" not in txt


# --- rendering and CLI --------------------------------------------------------

def test_markdown_and_chapters():
    p = parse_jats(FIX / "sample_jats.xml")
    sc = build_script(p)
    md = to_markdown(sc)
    assert md.startswith("# Isoform-specific") and "## Results" in md and "### Long reads" in md
    names = [n for n, _ in chapters(sc)]
    assert names[0].startswith("01 ") and any("Results" in n for n in names)


def test_cli_outputs(tmp_path, sample_pdf):
    rc = main([str(FIX / "sample_jats.xml"), str(sample_pdf), "-o", str(tmp_path),
               "-f", "txt,md,json", "--split"])
    assert rc == 0
    assert (tmp_path / "sample_jats.listen.txt").exists()
    assert (tmp_path / "sample.md").exists()
    data = json.loads((tmp_path / "sample_jats.json").read_text())
    assert data["title"].startswith("Isoform") and data["script"]
    assert list((tmp_path / "sample_jats_sections").glob("*.txt"))


def test_claude_layer_fake(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPERALOUD_FAKE_CLAUDE", "1")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    rc = main([str(FIX / "sample_jats.xml"), "-o", str(tmp_path), "--claude"])
    assert rc == 0
    txt = (tmp_path / "sample_jats.listen.txt").read_text()
    assert "Claude's note." in txt and "End of note." in txt
    assert txt.count("Claude's note.") >= 2      # overview and the figure (sections here are too short)


def test_claude_requires_key(monkeypatch, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("PAPERALOUD_FAKE_CLAUDE", raising=False)
    assert main([str(FIX / "sample_jats.xml"), "--claude"]) == 2
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err


@pytest.mark.parametrize("s,kind", [
    ("PMC6739133", ("pmcid", "PMC6739133")),
    ("pmid:31345678", ("pmid", "31345678")),
    ("10.1101/2023.01.01.522000v2", ("doi", "10.1101/2023.01.01.522000")),
    ("https://doi.org/10.7554/eLife.10921", ("doi", "10.7554/eLife.10921")),
    ("not-an-id", None),
])
def test_classify_id(s, kind):
    assert classify_id(s) == kind


def test_podcast_and_audio_fake(tmp_path, monkeypatch):
    """Podcast script with a fake Claude, voiced by a fake TTS command that writes silent WAVs."""
    import wave
    monkeypatch.setenv("PAPERALOUD_FAKE_CLAUDE", "1")
    monkeypatch.setenv("HOME", str(tmp_path))
    tts = tmp_path / "fake_tts.py"
    tts.write_text(
        "import sys, wave\n"
        "w = wave.open(sys.argv[2], 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)\n"
        "w.writeframes(b'\\x00\\x00' * 800); w.close()\n")
    monkeypatch.setenv("PAPERALOUD_TTS_CMD", f"python3 {tts} {{text}} {{out}}")
    rc = main([str(FIX / "sample_jats.xml"), "-o", str(tmp_path), "--podcast", "--audio"])
    assert rc == 0
    script = (tmp_path / "sample_jats.podcast.txt").read_text()
    assert script.startswith("Isoform-specific")
    audio = list(tmp_path.glob("sample_jats.listen.*"))
    audio = [a for a in audio if a.suffix in (".wav", ".m4a")]
    assert audio, "narration audio not written"
    pod = [a for a in tmp_path.glob("sample_jats.podcast.*") if a.suffix in (".wav", ".m4a")]
    assert pod


def test_parse_dialogue():
    from paperaloud.podcast import parse_dialogue
    turns = parse_dialogue("ALEX: Hello there.\nSAM: Hi!\ncontinued line\n**ALEX:** Bye.")
    assert turns == [("ALEX", "Hello there."), ("SAM", "Hi! continued line"), ("ALEX", "Bye.")]


def test_find_doi_and_year():
    from paperaloud.meta import find_doi, journal_and_year
    assert find_doi({"doi": "10.1038/s41576-019-0145-z"}, "") == "10.1038/s41576-019-0145-z"
    assert find_doi({"Subject": "Cell, 144 (2011) 646-674. doi:10.1016/j.cell.2011.02.013"}, "") == \
        "10.1016/j.cell.2011.02.013"
    text = "PLOS ONE doi:10.1371/journal.pone.0087361 ... doi:10.1371/journal.pone.0087361.g001 ..."
    assert find_doi({}, text) == "10.1371/journal.pone.0087361"
    assert find_doi({}, "see https://doi.org/10.1172/JCI199838. Related: 10.1172/JCI207335.") == \
        "10.1172/JCI199838"
    assert find_doi({}, "no identifier here") == ""
    assert journal_and_year({"Subject": "Cell, 144 (2011) 646-674. doi:10.1016/j.cell.2011.02.013"}, "") == \
        ("Cell", "2011")
    assert journal_and_year({"Subject": "Nature Methods, doi:10.1038/s41592-019-0686-2"}, "x 2001 y") == \
        ("Nature Methods", "2019")


class _Resp:
    def __init__(self, status=200, content=b"", data=None):
        self.status_code, self.content, self._data = status, content, data
        self.text = content.decode("utf-8", "ignore") if content else ""

    def json(self):
        return self._data


def test_online_lookup_swaps_in_jats(monkeypatch, sample_pdf):
    """With --online, a PDF whose DOI resolves to open full text is read from the JATS."""
    import paperaloud
    from paperaloud import fetch
    from paperaloud.pdf import parse_pdf
    jats = (FIX / "sample_jats.xml").read_bytes()
    calls = []

    def fake_get(url, **kw):
        calls.append(url)
        if "search" in url:
            return _Resp(data={"resultList": {"result": [{
                "title": "Isoform-specific translation of long-read transcripts in A549 cells.",
                "authorList": {"author": [{"firstName": "Harrison", "lastName": "Heath"},
                                          {"firstName": "Jane", "lastName": "Doe"},
                                          {"firstName": "Richard", "lastName": "Roe"}]},
                "journalInfo": {"journal": {"title": "Journal of Test Biology"}},
                "pubYear": "2026", "pmcid": "PMC0000001", "isOpenAccess": "Y"}]}})
        if "fullTextXML" in url:
            return _Resp(content=jats.replace(b"<p>These results suggest", b"<p>" + b"More text. " * 300 + b"These results suggest"))
        return _Resp(status=404)

    monkeypatch.setattr(fetch.requests, "get", fake_get)
    pdf_paper = parse_pdf(str(sample_pdf))
    pdf_paper.doi = "10.0000/test.2026.001"
    out = paperaloud._go_online(pdf_paper, lambda m: None)
    assert out.source_format == "jats+pdf"
    assert out.authors[0] == "Harrison Heath" and out.year == "2026"
    assert out.figures[0].page is not None          # position carried over from the PDF
    assert any("fullTextXML" in u for u in calls)


def test_online_lookup_fails_soft(monkeypatch, sample_pdf):
    import paperaloud
    from paperaloud import fetch
    from paperaloud.pdf import parse_pdf

    def boom(url, **kw):
        raise fetch.requests.ConnectionError("offline")

    monkeypatch.setattr(fetch.requests, "get", boom)
    p = parse_pdf(str(sample_pdf))
    p.doi = "10.0000/test"
    out = paperaloud._go_online(p, lambda m: None)
    assert out.source_format == "pdf" and any("Online lookup failed" in w for w in out.warnings)
