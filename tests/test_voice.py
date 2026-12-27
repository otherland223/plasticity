"""The real voice and the real ears. They need the `voice` extra and load models, so they run only when asked for:

    EXPLAINER_VOICE_TEST=1 uv run pytest -s tests/test_voice.py
"""

import base64
import io
import json
import os
import time

import pytest
import soundfile as sf
from starlette.testclient import TestClient

from explainer.llm.base import Provider, Reply
from explainer.player import create_app
from explainer.player.voice import Voice
from explainer.tools.asr_check import norm
from explainer.vlib.tts import device

pytestmark = [pytest.mark.render,
              pytest.mark.skipif(not os.environ.get("EXPLAINER_VOICE_TEST"), reason="EXPLAINER_VOICE_TEST is not set")]
FIRST = "Because the list is sorted, everything to the left of forty is even smaller."
LIMIT = 1.5  # seconds from the first sentence of the model to its sound


class Instant(Provider):
    name = model = "instant"

    def _complete(self, request, on_text):
        on_text(FIRST + " ")
        on_text("So one look rules out eight cards. The other seven are still possible.")
        return Reply("")


@pytest.fixture(scope="module")
def client(example_bundle):
    where = device()
    voice = Voice("kokoro", "am_michael", 1.0)
    started = time.monotonic()
    voice.warm_up()
    print(f"\n{where}: models loaded in {time.monotonic() - started:.1f} s")
    with TestClient(create_app(example_bundle, Instant(), voice=voice), base_url="http://localhost") as c:
        yield c, where


def test_first_spoken_audio(client):
    c, where = client
    waits = []
    for _ in range(5):
        started = time.monotonic()
        sounds = []
        # TestClient gives the whole stream at once, so the server's own clock is used: one sentence at a time
        with c.stream("POST", "/api/ask", json={"t": 13, "question": "Why?", "tts": True}) as r:
            for line in r.iter_lines():
                if line.startswith("data: ") and "wav_b64" in line:
                    sounds.append(json.loads(line[6:]))
        total = time.monotonic() - started
        assert len(sounds) == 3
        assert sf.info(io.BytesIO(base64.b64decode(sounds[0]["wav_b64"]))).duration > 2
        waits.append(total)
    print(f"{where}: all three sentences after {sorted(waits)[2]:.2f} s (median of 5)")
    if where == "cuda":
        assert sorted(waits)[2] < LIMIT  # stricter than needed: the first sentence is only a part of it


def test_what_it_says_is_what_it_hears(client):
    c, where = client
    voice = Voice("kokoro", "am_michael", 1.0)
    said = "Why are the cards on the left ruled out?"
    started = time.monotonic()
    heard = c.post("/api/transcribe", content=voice.say(said), headers={"Content-Type": "audio/wav"}).json()["text"]
    print(f"{where}: heard {heard!r} after {time.monotonic() - started:.1f} s")
    assert norm(heard) == norm(said)
