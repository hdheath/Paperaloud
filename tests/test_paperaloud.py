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
