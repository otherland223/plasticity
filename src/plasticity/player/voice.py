"""Answers read aloud, and spoken questions. Both run on this machine.

@relation(R-ASK-6, scope=file)
"""

import io
import re
import subprocess
import tempfile
import threading
from importlib.util import find_spec
from pathlib import Path

import soundfile as sf

from ..vlib.settings import configure
from ..vlib.spoken import speakable
from ..vlib.tts import BACKENDS, SAMPLE_RATE

MAX_SECONDS = 60  # of a spoken question
# the reader ffmpeg must use for each type; it must not guess, because some formats can open other files
SOUND_TYPES = {"audio/webm": "matroska", "audio/ogg": "ogg", "audio/mp4": "mov", "audio/wav": "wav"}

SENTENCE_END = re.compile(r"(?<=[.!?:…])[\"')*]*\s+|\n+")
NO_END = re.compile(r"(?:^|\s)(?:e\.g|i\.e|etc|vs|Dr|Mr|Mrs|Ms|St|Fig|approx|ca)\.$|^\s*\d+\.$")  # or "1." of a list
SMALL = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉", "01234567890123456789")


class Sentences:
    """Cuts streamed text into sentences, so that the first one can be spoken while the rest is written."""

    def __init__(self):
        self.buffer = ""

    def feed(self, piece):
        self.buffer += piece
        out, start = [], 0
        for m in SENTENCE_END.finditer(self.buffer):
            sentence = self.buffer[start:m.start()]
            open_link = sentence.count("[") > sentence.count("]") or sentence.count("(") > sentence.count(")")
            if "\n" not in m.group() and (NO_END.search(sentence) or open_link):
                continue
            out.append(sentence)
            start = m.end()
        self.buffer = self.buffer[start:]
        return [s for s in map(spoken, out) if s]

    def end(self):
        rest, self.buffer = spoken(self.buffer), ""
        return [rest] if rest else []


def _time(m):
    minutes, seconds = int(m[1]), int(m[2])
    parts = [f"{n} {unit}{'' if n == 1 else 's'}" for n, unit in ((minutes, "minute"), (seconds, "second")) if n]
    return " ".join(parts) or "the start"


def spoken(text):
    """What to say for a piece of an answer: no markup, and symbols as words."""
    text = re.sub(r"\[([^\]\n]*)\]\([^)\n]*\)", r"\1", text)
    text = re.sub(r"^\s*(?:[-*•]|#+)\s+", "", text, flags=re.M)
    text = re.sub(r"[*`]", "", text)
    text = re.sub(r"\b(\d{1,2}):([0-5]\d)\b", _time, text)
    text = re.sub(r"log([₀-₉]+)", lambda m: f"log {m[1].translate(SMALL)} of", text)
    text = re.sub(r"(?<=\w)([⁰¹²³⁴-⁹]+)", lambda m: f" to the power of {m[1].translate(SMALL)}", text)
    text = re.sub(r"\s*≤\s*", " is at most ", re.sub(r"\s*≥\s*", " is at least ", text))
    text = re.sub(r"\s*[→⇒]\s*", " to ", text).replace("≈", "about ").translate(SMALL)
    text = speakable(text)
    return text if re.search(r"\w", text) else ""


def installed():
    return bool(find_spec("kokoro") and find_spec("transformers"))


class Voice:
    """One voice and one listener. Each does one thing at a time."""

    def __init__(self, engine, voice=None, speed=None, language="en"):
        configure(voice=voice, speed=speed)
        self.engine = engine
        self.language = language
        self.listens = engine == "kokoro"  # the stub needs no models, so it has no ears
        self._speaking, self._hearing = threading.Lock(), threading.Lock()
        self._transcribe = None

    def warm_up(self):
        """Load the models, so that the first answer does not wait for them."""
        self.say("Ready.")
        if self.listens:
            with self._hearing:
                self._load()

    def say(self, text):
        """The sound of the text, as the bytes of a WAV file."""
        with self._speaking:
            audio = BACKENDS[self.engine](text)
        out = io.BytesIO()
        sf.write(out, audio, SAMPLE_RATE, format="WAV", subtype="PCM_16")
        return out.getvalue()

    def _load(self):
        if self._transcribe is None:
            from ..tools.asr_check import SMALL_MODEL, transcriber

            self._transcribe = transcriber(SMALL_MODEL if self.language == "en" else SMALL_MODEL.removesuffix(".en"))
        return self._transcribe

    def hear(self, data, kind):
        """The text of a recording. Raises ValueError if it is not a sound of this type."""
        with tempfile.TemporaryDirectory() as tmp:
            source, wav = Path(tmp) / "in", Path(tmp) / "out.wav"
            source.write_bytes(data)
            done = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file",
                                   "-f", SOUND_TYPES[kind], "-i", source, "-vn", "-t", str(MAX_SECONDS),
                                   "-ac", "1", "-ar", "16000", wav], capture_output=True, timeout=30)
            if done.returncode or not wav.exists() or sf.info(wav).duration < 0.2:
                raise ValueError("no sound in the recording")
            with self._hearing:
                return self._load()(str(wav))
