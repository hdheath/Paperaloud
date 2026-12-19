"""Pronunciation rewriting and the pluggable voice engines.

No real voice is available where these tests run. They check the text handed to the voice and
the plumbing around each engine, using stand-ins for the `piper` command and the kokoro package.
"""
import os
import stat
import sys
import types
import wave

import pytest

from paperaloud import audio
from paperaloud.pronounce import hard_words, load_list, spoken, starter_list


@pytest.mark.parametrize("src,want", [
    ("eIF4E mRNA has uORFs", "E-I-F-4-E messenger RNA has upstream ORFs"),
    ("AUG and CUG start codons", "A-U-G and C-U-G start codons"),
    ("miR-21 and lncRNAs by RNA-seq", "micro RNA 21 and long non-coding RNAs by RNA seek"),
    ("the 3-prime UTR", "the 3-prime U-T-R"),
    ("MKRN1 and RBM10", "M-K-R-N-1 and R-B-M-10"),
    ("poly(A) tails and m6A", "poly-A tails and M-6-A"),
    ("a 220-nt reporter of 3 kb", "a 220-nucleotide reporter of 3 kilobases"),
    ("Xrn1−/− mice", "X-R-N-1 null mice"),
    ("eIF2α and NF-κB", "E-I-F-2 alpha and N-F kappa B"),
    ("the K700E mutation", "the K-700-E mutation"),
    ("ACGTACGTACGTACGTAC was cloned", "a sequence of 18 nucleotides was cloned"),
    ("TFs and TEs", "T-Fs and T-Es"),
    ("the AAUAAA hexamer", "the A-A-U-A-A-A hexamer"),
])
def test_spoken(src, want):
    assert spoken(src) == want


def test_ordinary_words_are_left_alone():
    s = "The RNA and DNA were mixed. A CAT assay and the TATA box. We top up the buffer in vivo."
    assert spoken(s) == s


def test_user_list_wins_and_can_protect(tmp_path):
    f = tmp_path / "mine.txt"
    f.write_text("# my lab's way\nuORF = you-orf\nHNRNPA1 = H-N-R-N-P A-1\nUTR =\n", encoding="utf-8")
    mine = load_list(f)
    assert spoken("a uORF in the UTR of HNRNPA1", mine) == "a you-orf in the UTR of H-N-R-N-P A-1"
    (tmp_path / "bad.txt").write_text("no equals sign here\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_list(tmp_path / "bad.txt")


def test_hard_words_and_starter_list():
    text = "DaPars and RiboNN were run. DaPars found more. The mRNA and MKRN1 are covered already."
    found = dict((t, n) for t, n, _ in hard_words(text))
    assert found == {"DaPars": 2, "RiboNN": 1}
    assert "# DaPars =" in starter_list(text)
    assert hard_words(text, {"DaPars": "dap-ars", "RiboNN": "ribo N-N"}) == []


def _wav(path, rate=22050):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(b"\x00\x00" * (rate // 10))


@pytest.fixture
def clean_choice():
    old_c, old_p = dict(audio.CHOICE), dict(audio.PRONOUNCE)
    yield
    audio.CHOICE.clear(); audio.CHOICE.update(old_c)
    audio.PRONOUNCE.clear(); audio.PRONOUNCE.update(old_p)


def test_piper_engine_gets_the_spoken_text(tmp_path, monkeypatch, clean_choice):
    """A stand-in `piper` records what it is given; the real program is not installed here."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    seen = tmp_path / "seen.txt"
    fake = bindir / "piper"
    fake.write_text(f"""#!{sys.executable}
import sys, wave
args = sys.argv[1:]
open({str(seen)!r}, "a").write(" ".join(args) + "\\n" + sys.stdin.read() + "\\n")
out = args[args.index("-f") + 1]
with wave.open(out, "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050); w.writeframes(b"\\0\\0" * 2205)
""")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", str(bindir) + os.pathsep + os.environ["PATH"])
    monkeypatch.delenv("PAPERALOUD_TTS_CMD", raising=False)
    audio.CHOICE.update(engine="piper", model=None)
    audio.PRONOUNCE.update(on=True, user={"DaPars": "dap-ars"})
    out = tmp_path / "a.wav"
    audio._speak_to_wav("DaPars maps the 3-prime UTR of each mRNA.", "en_US-lessac-high", out, 170)
    log = seen.read_text()
    assert "-m en_US-lessac-high" in log and "--length-scale 1.00" in log
    assert "dap-ars maps the 3-prime U-T-R of each messenger RNA." in log
    assert out.exists()
    audio.PRONOUNCE.update(on=False)
    audio._speak_to_wav("each mRNA", "en_US-lessac-high", out, None)
    assert "each mRNA" in seen.read_text()


def test_kokoro_engine_writes_a_wav(tmp_path, monkeypatch, clean_choice):
    """A stand-in kokoro package with the documented interface: KPipeline(lang_code)(text, voice, speed, split_pattern)."""
    np = pytest.importorskip("numpy")
    calls = []

    class KPipeline:
        def __init__(self, lang_code):
            calls.append(("init", lang_code))

        def __call__(self, text, voice, speed, split_pattern):
            calls.append((text, voice, round(speed, 2)))
            for para in text.split("\n"):
                yield para, "", np.zeros(2400, dtype="float32")

    monkeypatch.setitem(sys.modules, "kokoro", types.SimpleNamespace(KPipeline=KPipeline))
    audio._KOKORO.clear()
    audio.CHOICE.update(engine="kokoro")
    out = tmp_path / "k.wav"
    audio._speak_to_wav("The uORF represses translation.", None, out, None)
    assert calls[0] == ("init", "a") and calls[1] == ("The upstream ORF represses translation.", "af_heart", 1.0)
    with wave.open(str(out)) as w:
        assert w.getframerate() == 24000 and w.getnframes() > 2400


def test_engine_errors_are_plain(monkeypatch, clean_choice, tmp_path):
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.delenv("PAPERALOUD_TTS_CMD", raising=False)
    audio.CHOICE.update(engine="piper")
    with pytest.raises(RuntimeError, match="pip install piper-tts"):
        audio.engine()
    audio.CHOICE.update(engine="command")
    with pytest.raises(RuntimeError, match="PAPERALOUD_TTS_CMD"):
        audio.engine()


def test_reader_page_speaks_the_rewritten_text(sample_pdf):
    """The page shows the text as written and hands the browser's voice the spoken form."""
    from paperaloud import load
    from paperaloud.player import build_blocks
    from paperaloud.render import RenderOptions
    paper = load(sample_pdf)
    paper.sections[0].paragraphs.insert(0, "The uORF in each mRNA was mapped by RNA-seq.")
    pairs = [p for b in build_blocks(paper, RenderOptions(), None, images=False) for p in b["s"]]
    shown, said = next(p for p in pairs if "uORF" in p[0])
    assert "uORF" in shown and "mRNA" in shown
    assert said == "The upstream ORF in each messenger RNA was mapped by RNA seek."
    pairs = [p for b in build_blocks(paper, RenderOptions(), None, images=False, pronounce=False) for p in b["s"]]
    assert next(p for p in pairs if "uORF" in p[0])[1].startswith("The uORF in each mRNA")


def test_paper_abbreviations_are_found():
    from paperaloud.pronounce import find_abbreviations
    paras = ["Transcripts with a premature termination codon (PTC) are removed by nonsense-mediated decay (NMD).",
             "We differentiated neural progenitor cells (NPCs) and counted open reading frames (ORFs).",
             "Cells were grown (see Methods) at high density (HD) in panel (A) for five (5) days."]
    found = find_abbreviations(paras, "LPR, light polyribosome; HPR: heavy polyribosome.")
    assert found == {"LPR": "light polyribosome", "HPR": "heavy polyribosome",
                     "PTC": "premature termination codon", "NMD": "nonsense-mediated decay",
                     "NPC": "neural progenitor cell", "ORF": "open reading frame", "HD": "high density"}


def test_abbreviations_are_said_in_full_where_a_listener_needs_them():
    from paperaloud.pronounce import expand_abbreviations
    abbr = {"NPC": "neural progenitor cell", "HPR": "heavy polyribosome", "UTR": "untranslated region"}
    text = ("Section: Results.\nWe made neural progenitor cells (NPCs). NPCs grew well. HPR transcripts were long. "
            "The UTR was short.\nSection: Discussion.\nIn NPCs the HPR set changed. NPCs again.")
    out = expand_abbreviations(text, abbr)
    assert "neural progenitor cells, or NPCs." in out and "NPCs grew well" in out      # defined here: not repeated
    assert "Heavy polyribosome, or HPR, transcripts were long" in out                   # first use, starts a sentence
    assert "The UTR was short" in out                                                   # known to the field: left alone
    assert "In neural progenitor cells, or NPCs, the heavy polyribosome, or HPR, set changed. NPCs again." in out
    once = expand_abbreviations(text, abbr, "once")
    assert "In NPCs the HPR set changed" in once
    assert expand_abbreviations(text, abbr, "none") == text
    assert "In neural progenitor cells the heavy polyribosome set" in expand_abbreviations(text, abbr, "all")


def test_defined_acronyms_are_spelled():
    assert spoken("ARE and FASE sets", abbreviations={"ARE": "AU-rich element", "FASE": "fraction-associated skipped exon"}) \
        == "A-R-E and F-A-S-E sets"
    assert spoken("ARE and FASE sets") == "ARE and FASE sets"
