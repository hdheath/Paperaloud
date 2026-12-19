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


# Pronunciation: on by default; "user" is the reader's own term list (see pronounce.py).
PRONOUNCE: dict = {"on": True, "user": {}, "abbr": {}}

# Set by the command line: which engine to use (None = pick one), and the Piper voice model.
CHOICE: dict = {"engine": None, "model": None}
ENGINES = ("say", "espeak", "piper", "kokoro", "command")


def engine() -> str | None:
    """Return the TTS engine we can use, or None."""
    want = CHOICE["engine"]
    if want == "piper":
        if not shutil.which("piper"):
            raise RuntimeError("--engine piper: the `piper` command was not found. Install it with "
                               "`pip install piper-tts`, then download a voice (see the README).")
        return "piper"
    if want == "kokoro":
        return "kokoro"
    if want == "command" and not os.environ.get("PAPERALOUD_TTS_CMD"):
        raise RuntimeError("--engine command needs PAPERALOUD_TTS_CMD, e.g. "
                           "PAPERALOUD_TTS_CMD='mytts --in {text} --out {out}'")
    if want == "say" and not shutil.which("say"):
        raise RuntimeError("--engine say: the `say` command is only on macOS.")
    if want == "espeak":
        found = next((n for n in ("espeak-ng", "espeak") if shutil.which(n)), None)
        if not found:
            raise RuntimeError("--engine espeak: espeak-ng was not found.")
        return found
    custom = os.environ.get("PAPERALOUD_TTS_CMD")
    if custom and want in (None, "command"):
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
    if PRONOUNCE["on"]:
        from .pronounce import spoken
        text = spoken(text, PRONOUNCE["user"], abbreviations=PRONOUNCE.get("abbr"))
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
        tf.write(text)
        txt = tf.name
    try:
        if eng == "custom":
            cmd = os.environ["PAPERALOUD_TTS_CMD"].format(text=shlex.quote(txt), out=shlex.quote(str(out)),
                                                         voice=shlex.quote(voice or ""))
            subprocess.run(cmd, shell=True, check=True)
        elif eng == "piper":
            # Piper reads the text on standard input. -m takes a voice name or an .onnx file.
            model = CHOICE["model"] or voice
            if not model:
                raise RuntimeError("Piper needs a voice: --voice en_US-lessac-high (or a path to an .onnx file).")
            cmd = ["piper", "-m", str(model), "-f", str(out)]
            if rate:
                cmd += ["--length-scale", f"{170.0 / rate:.2f}"]     # 1.0 is the voice's own pace, about 170 wpm
            with open(txt, encoding="utf-8") as fh:
                subprocess.run(cmd, stdin=fh, check=True, stdout=subprocess.DEVNULL)
        elif eng == "kokoro":
            _kokoro_to_wav(text, voice, out, rate)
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


_KOKORO: dict = {}


def _kokoro_to_wav(text: str, voice: str | None, out: Path, rate: int | None) -> None:
    """Speak with the Kokoro model (pip install kokoro soundfile). The model is loaded once."""
    try:
        import numpy as np
        from kokoro import KPipeline
    except ImportError as e:
        raise RuntimeError("--engine kokoro needs the kokoro package: pip install kokoro soundfile "
                           "(and `brew install espeak-ng` on a Mac).") from e
    voice = voice or "af_heart"
    lang = voice[0] if voice[:1] in "abefhijpz" else "a"       # voice names start with their language letter
    if lang not in _KOKORO:
        _KOKORO[lang] = KPipeline(lang_code=lang)
    pieces = []
    for _, _, audio in _KOKORO[lang](text, voice=voice, speed=(rate / 170.0 if rate else 1.0), split_pattern=r"\n+"):
        arr = audio.detach().cpu().numpy() if hasattr(audio, "detach") else np.asarray(audio)
        pieces.append(np.asarray(arr, dtype="float32").reshape(-1))
        pieces.append(np.zeros(int(0.25 * 24000), dtype="float32"))          # a breath between paragraphs
    data = np.concatenate(pieces) if pieces else np.zeros(1, dtype="float32")
    pcm = (np.clip(data, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(pcm.tobytes())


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


def _wav_seconds(p: Path) -> float:
    with wave.open(str(p), "rb") as w:
        return w.getnframes() / float(w.getframerate() or 1)


def _to_m4a(wav: Path, chapters: list[tuple[float, str]] | None = None, title: str = "") -> Path:
    """Convert to .m4a. With ffmpeg and a chapter list, the file gets chapter marks
    (one per section) that podcast and audiobook apps can jump between."""
    m4a = wav.with_suffix(".m4a")
    if chapters and len(chapters) > 1 and shutil.which("ffmpeg"):
        total = _wav_seconds(wav)
        esc = lambda t: re.sub(r"([=;#\\\n])", r"\\\1", t)
        meta = [";FFMETADATA1"] + ([f"title={esc(title)}"] if title else [])
        for i, (start, name) in enumerate(chapters):
            end = chapters[i + 1][0] if i + 1 < len(chapters) else total
            meta += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(start * 1000)}",
                     f"END={int(max(end, start + 0.001) * 1000)}", f"title={esc(name)}"]
        mf = wav.with_suffix(".ffmeta")
        mf.write_text("\n".join(meta) + "\n", encoding="utf-8")
        try:
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-i", str(mf),
                            "-map_metadata", "1", "-map_chapters", "1", "-c:a", "aac", "-b:a", "64k",
                            str(m4a)], check=True)
            wav.unlink()
            return m4a
        except subprocess.CalledProcessError:
            pass                      # fall back to a plain conversion below
        finally:
            mf.unlink(missing_ok=True)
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
    """Read plain text aloud into one audio file. Returns the file written.

    The text is cut at its "Section: ..." lines so that each section can become a
    chapter mark in the audio file (when ffmpeg is installed).
    """
    parts = re.split(r"(?m)^(?=Section: )", text)
    first_line = text.strip().split("\n", 1)[0].strip().rstrip(".")
    chunks: list[tuple[str, str | None]] = []        # (text, chapter name starting here)
    for k, part in enumerate(parts):
        if not part.strip():
            continue
        m = re.match(r"Section: (.+?)\.?\s*$", part.strip().split("\n", 1)[0])
        name = m.group(1) if m else ("Start" if k == 0 else None)
        for j, c in enumerate(_chunks(part)):
            chunks.append((c, name if j == 0 else None))
    gap = 0.35
    with tempfile.TemporaryDirectory() as td:
        wavs, marks, clock = [], [], 0.0
        for i, (c, name) in enumerate(chunks):
            w = Path(td) / f"{i:04d}.wav"
            _speak_to_wav(c, voice, w, rate)
            if name:
                marks.append((clock, name))
            clock += _wav_seconds(w) + gap
            wavs.append(w)
            if i % 10 == 0:
                log(f"  audio: {i + 1}/{len(chunks)}")
        out = out_base.parent / (out_base.name + ".wav")
        _join_wavs(wavs, out, gap_s=gap)
    return _to_m4a(out, marks, title=first_line)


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
