"""Text-to-speech with a content-addressed cache in <project>/audio.

PLASTICITY_TTS     kokoro (default) | stub
PLASTICITY_DEVICE  auto (default) | cpu | cuda

The stub writes a quiet tone as long as the text would take to say. It needs no model, so it is used
in CI and for fast layout drafts.

@relation(R-VID-2, scope=file)
"""

import hashlib
import os
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

from .settings import settings

SAMPLE_RATE = 24000
MIN_FREE_VRAM = 2 * 1024**3  # below this, use the CPU and leave the GPU to other jobs
_kokoro = None


def device():
    """cuda or cpu, for the voice and for Whisper."""
    import torch

    wanted = os.environ.get("PLASTICITY_DEVICE", "auto")
    if wanted != "auto":
        return wanted
    if not torch.cuda.is_available():
        return "cpu"
    free, _total = torch.cuda.mem_get_info()
    return "cuda" if free >= MIN_FREE_VRAM else "cpu"


def _synth_kokoro(text):
    global _kokoro
    if _kokoro is None:
        try:
            from kokoro import KPipeline
        except ImportError as e:
            raise RuntimeError("The Kokoro voice is not installed. Install the 'voice' extra "
                               "(uv sync --extra voice), or use the stub voice (--tts stub).") from e
        # On first use Kokoro installs a small spaCy model with `uv pip`, which looks for a virtual
        # environment in the working directory. Point it at the one that is running.
        if sys.prefix != sys.base_prefix:
            os.environ["VIRTUAL_ENV"] = sys.prefix
        # the first letter of a Kokoro voice name is its language code (a = US, b = British English)
        _kokoro = KPipeline(lang_code=settings.voice[0], repo_id="hexgrad/Kokoro-82M", device=device())
    return np.concatenate([r.audio.numpy() for r in _kokoro(text, voice=settings.voice, speed=settings.speed)])


def _synth_stub(text):
    seconds = max(0.6, 0.36 * len(text.split())) / settings.speed
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    fade = np.clip(np.minimum(t, seconds - t) / 0.01, 0, 1)
    return (0.1 * np.sin(2 * np.pi * 220 * t) * fade).astype(np.float32)


BACKENDS = {"kokoro": _synth_kokoro, "stub": _synth_stub}


def engine():
    name = os.environ.get("PLASTICITY_TTS", "kokoro")
    if name not in BACKENDS:
        raise ValueError(f"PLASTICITY_TTS={name!r}, expected one of {sorted(BACKENDS)}")
    return name


def tts(text):
    """Synthesize `text`. Returns (absolute path of the wav, seconds)."""
    backend = engine()
    key = hashlib.sha1(f"{backend}|{settings.voice}|{settings.speed}|{text}".encode()).hexdigest()[:16]
    path = Path.cwd() / "audio" / f"{key}.wav"
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        audio = BACKENDS[backend](text)
        tmp = path.with_suffix(".part")  # an interrupted write must not leave a broken cache entry
        sf.write(tmp, audio, SAMPLE_RATE, format="WAV")
        tmp.replace(path)
    return str(path), sf.info(path).duration
