"""Make audio files with the computer's built-in voices (no account needed).

* macOS: the `say` command (pick voices with `say -v '?'`).
* Linux: `espeak-ng` or `espeak`.

Narration uses one voice; a podcast script alternates two voices. Pieces are
joined as WAV with Python's standard library, then converted to .m4a with
macOS `afconvert` or `ffmpeg` when available (smaller files for your phone).

The voices are basic. For natural voices, open the .listen.txt in an app like
ElevenReader or Speechify, or paste the podcast script into a TTS service.
"""
from __future__ import annotations

import os
import platform
import re
import shlex
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

DEFAULT_VOICES = {"Darwin": ("Samantha", "Daniel"), "Linux": ("en-us", "en-gb")}


def engine() -> str | None:
    """Return the TTS command we can use, or None."""
    custom = os.environ.get("PAPERALOUD_TTS_CMD")
    if custom:
        return "custom"
    if platform.system() == "Darwin" and shutil.which("say"):
        return "say"
    for name in ("espeak-ng", "espeak"):
        if shutil.which(name):
            return name
    return None


def _chunks(text: str, limit: int = 3000) -> list[str]:
    """Split on paragraph/sentence boundaries so each TTS call stays small."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    out, cur = [], ""
    for p in paras:
        pieces = [p] if len(p) <= limit else re.split(r"(?<=[.!?])\s+", p)
        for piece in pieces:
            if len(cur) + len(piece) + 2 > limit and cur:
                out.append(cur)
                cur = ""
            cur = (cur + "\n\n" + piece).strip()
    if cur:
        out.append(cur)
    return out


def _speak_to_wav(text: str, voice: str | None, out: Path, rate: int | None) -> None:
    eng = engine()
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
        tf.write(text)
        txt = tf.name
    try:
        if eng == "custom":
            cmd = os.environ["PAPERALOUD_TTS_CMD"].format(text=shlex.quote(txt), out=shlex.quote(str(out)),
                                                         voice=shlex.quote(voice or ""))
            subprocess.run(cmd, shell=True, check=True)
        elif eng == "say":
            cmd = ["say", "-f", txt, "-o", str(out), "--file-format=WAVE", "--data-format=LEI16@22050"]
            if voice:
                cmd += ["-v", voice]
            if rate:
                cmd += ["-r", str(rate)]
            subprocess.run(cmd, check=True)
        elif eng:
            cmd = [eng, "-f", txt, "-w", str(out)]
            if voice:
                cmd += ["-v", voice]
            if rate:
                cmd += ["-s", str(rate)]
            subprocess.run(cmd, check=True)
        else:
            raise RuntimeError("No text-to-speech engine found (macOS `say`, or install espeak-ng).")
    finally:
        os.unlink(txt)


def _join_wavs(parts: list[Path], out: Path, gap_s: float = 0.35) -> None:
    params = None
    with wave.open(str(out), "wb") as dst:
        for p in parts:
            with wave.open(str(p), "rb") as src:
                if params is None:
                    params = src.getparams()
                    dst.setparams(params)
                    silence = b"\x00" * int(params.framerate * gap_s) * params.sampwidth * params.nchannels
                elif (src.getframerate(), src.getsampwidth(), src.getnchannels()) != \
                        (params.framerate, params.sampwidth, params.nchannels):
                    raise RuntimeError(f"Audio format mismatch in {p}")
                dst.writeframes(src.readframes(src.getnframes()))
                dst.writeframes(silence)


def _to_m4a(wav: Path) -> Path:
    m4a = wav.with_suffix(".m4a")
    if shutil.which("afconvert"):
        subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", str(wav), str(m4a)], check=True)
    elif shutil.which("ffmpeg"):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-c:a", "aac",
                        "-b:a", "64k", str(m4a)], check=True)
    else:
        return wav
    wav.unlink()
    return m4a


def narrate(text: str, out_base: Path, voice: str | None = None, rate: int | None = None,
            log=print) -> Path:
    """Read plain text aloud into one audio file. Returns the file written."""
    chunks = _chunks(text)
    with tempfile.TemporaryDirectory() as td:
        wavs = []
        for i, c in enumerate(chunks):
            w = Path(td) / f"{i:04d}.wav"
            _speak_to_wav(c, voice, w, rate)
            wavs.append(w)
            if i % 10 == 0:
                log(f"  audio: {i + 1}/{len(chunks)}")
        out = out_base.parent / (out_base.name + ".wav")
        _join_wavs(wavs, out)
    return _to_m4a(out)


def voice_dialogue(turns: list[tuple[str, str]], out_base: Path, voices: tuple | None = None,
                   rate: int | None = None, log=print) -> Path:
    """Voice a two-host script, alternating voices by speaker."""
    voices = voices or DEFAULT_VOICES.get(platform.system(), (None, None))
    speakers: dict[str, str | None] = {}
    with tempfile.TemporaryDirectory() as td:
        wavs = []
        for i, (sp, line) in enumerate(turns):
            if sp not in speakers:
                speakers[sp] = voices[len(speakers) % len(voices)]
            w = Path(td) / f"{i:04d}.wav"
            _speak_to_wav(line, speakers[sp], w, rate)
            wavs.append(w)
            if i % 20 == 0:
                log(f"  audio: line {i + 1}/{len(turns)}")
        out = out_base.parent / (out_base.name + ".wav")
        _join_wavs(wavs, out, gap_s=0.25)
    return _to_m4a(out)
