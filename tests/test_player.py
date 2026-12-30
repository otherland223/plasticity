"""The questions a server accepts, and what the model gets to see."""

import base64
import io
import json
import threading

import PIL.Image
import pytest
import soundfile as sf
from starlette.testclient import TestClient

from plasticity.llm import Image, LLMError
from plasticity.llm.base import Provider, Reply
from plasticity.player import Bundle, build_request, create_app
from plasticity.player.evaluate import evaluate, link_problem
from plasticity.player.voice import Voice

pytestmark = pytest.mark.render


class Fake(Provider):
    name, model = "fake", "fake-1"

    def __init__(self, *pieces, error=None, sources=()):
        self.pieces, self.error, self.sources, self.requests = pieces, error, sources, []

    def _complete(self, request, on_text):
        self.requests.append(request)
        for p in self.pieces:
            on_text(p)
        if self.error:
            raise self.error
        return Reply("".join(self.pieces), model=self.model, sources=list(self.sources))


def jpeg(size=(64, 36), kind="JPEG"):
    buffer = io.BytesIO()
    PIL.Image.new("RGB", size, "red").save(buffer, kind)
    return base64.b64encode(buffer.getvalue()).decode()


def client(folder, provider, voice=None, token=None, **kw):
    return TestClient(create_app(folder, provider, voice=voice, token=token), base_url="http://localhost:8420", **kw)


def events(response):
    assert response.status_code == 200, response.text
    blocks = [b.split("\n") for b in response.text.strip().split("\n\n")]
    return [(b[0].removeprefix("event: "), json.loads(b[1].removeprefix("data: "))) for b in blocks]


def test_answer_arrives_as_events(example_bundle):
    """@relation(R-ASK-5, scope=function)"""
    fake = Fake("It is ", "61\n\nReally.")
    body = {"t": 5, "question": " Why? ", "frame_b64": jpeg()}
    got = events(client(example_bundle, fake).post("/api/ask", json=body))
    assert got[:2] == [("text", {"text": "It is "}), ("text", {"text": "61\n\nReally."})]
    assert got[2][0] == "done" and got[2][1]["model"] == "fake-1"
    parts = fake.requests[0].messages[-1].parts
    assert parts[-1] == "<question>\nWhy?\n</question>"
    assert PIL.Image.open(io.BytesIO(next(p for p in parts if isinstance(p, Image)).data)).size == (64, 36)


def test_what_the_model_sees(example_bundle):
    """@relation(R-ASK-1, scope=function)"""
    bundle = Bundle(example_bundle)
    rows = bundle.rows
    t = rows[1]["t_abs"] + rows[1]["dur"] - 0.1
    history = [{"role": "user", "text": "Hm?", "t": 3}, {"role": "assistant", "text": "Ah."}]
    request = build_request(bundle, t, "Why?", history=history)
    moment = request.messages[-1].parts[0]
    assert "(said before) Fifteen numbers" in moment and "(being said now) Look at the middle" in moment
    assert "(not yet said) The middle of what is left" in moment
    assert "cards[10]: 61; left 65%" in moment
    assert "NUMBERS = [3" in moment and "class S01_Halving" in moment and "class S02_Counting" not in moment
    assert request.messages[0].parts == ["(paused at 0:03) Hm?"]
    frame = PIL.Image.open(io.BytesIO(request.messages[-1].parts[2].data))  # cut from the video by the server
    assert frame.size[0] == 1280
    assert "Learning goals" in request.system and rows[-1]["spoken"] in request.system
    # the first part must not depend on the question, or nothing can be cached
    assert build_request(bundle, 1, "Other?").system == request.system
    for edge in (0, bundle.duration):
        assert build_request(bundle, edge, "Start or end?").messages


@pytest.mark.parametrize("body", [
    {"question": "x"}, {"t": "5", "question": "x"}, {"t": -1, "question": "x"}, {"t": 9999, "question": "x"},
    {"t": True, "question": "x"}, {"t": 1}, {"t": 1, "question": "  "}, {"t": 1, "question": "x" * 2001}, [],
    {"t": 1, "question": "x", "frame_b64": "!!!"}, {"t": 1, "question": "x", "frame_b64": "aGVsbG8="},
    {"t": 1, "question": "x", "frame_b64": 5}, {"t": 1, "question": "x", "history": [{"role": "system", "text": "x"}]},
    {"t": 1, "question": "x", "history": "abc"}, {"t": 1, "question": "x", "frame_b64": jpeg((5000, 10))},
    {"t": 1, "question": "x", "frame_b64": jpeg(kind="GIF")}])
def test_bad_questions_never_reach_the_model(example_bundle, body):
    fake = Fake("x")
    response = client(example_bundle, fake).post("/api/ask", json=body)
    assert response.status_code == 400 and response.json()["error"]
    assert fake.requests == []


def test_requests_from_other_pages_are_refused(example_bundle):
    """@relation(R-SAFE-1, scope=function)"""
    fake, body = Fake("x"), {"t": 1, "question": "x"}
    c = client(example_bundle, fake)
    for origin in ("https://evil.example", "null", "http://localhost:9999"):
        assert c.post("/api/ask", json=body, headers={"Origin": origin}).status_code == 403
    assert c.post("/api/ask", content=json.dumps(body), headers={"Content-Type": "text/plain"}).status_code == 415
    assert c.post("/api/ask", content=b"x" * 7_000_000, headers={"Content-Type": "application/json"}).status_code == 413
    # another name that points to this machine (DNS rebinding)
    assert c.get("/", headers={"Host": "evil.example"}).status_code == 400
    assert fake.requests == []
    assert c.post("/api/ask", json=body, headers={"Origin": "http://localhost:8420"}).status_code == 200


def test_errors_reach_the_viewer(example_bundle):
    """@relation(R-SAFE-5, scope=function)"""
    body = {"t": 1, "question": "x"}
    got = events(client(example_bundle, Fake("Par", error=LLMError("rate limited"))).post("/api/ask", json=body))
    assert got == [("text", {"text": "Par"}), ("error", {"message": "rate limited"})]
    c = client(example_bundle, Fake(error=KeyError("secret")), raise_server_exceptions=False)
    message = "the server failed: KeyError. The terminal says more."
    assert events(c.post("/api/ask", json=body)) == [("error", {"message": message})]


def test_files(example_bundle):
    (example_bundle / "stray.txt").write_text("not listed")
    try:
        c = client(example_bundle, Fake())
        assert c.get("/bundle/manifest.json").json()["title"] == "Binary search"
        part = c.get("/bundle/video.mp4", headers={"Range": "bytes=0-99"})
        assert part.status_code == 206 and len(part.content) == 100  # seeking needs this
        for name in ("stray.txt", "../video.py", "%2e%2e/video.py", "/etc/passwd"):
            assert c.get(f"/bundle/{name}").status_code == 404, name
        assert "sandbox" in c.get("/bundle/context/adjudication.md").headers["Content-Security-Policy"]
        assert "script-src 'self'" in c.get("/").headers["Content-Security-Policy"]
    finally:
        (example_bundle / "stray.txt").unlink()


def test_link_check():
    rows = [{"t_abs": 0, "dur": 5}, {"t_abs": 20, "dur": 5}]
    assert link_problem("See [0:21](t=21).", rows, 60, link_to_line=2) is None
    assert "no link to line 2" in link_problem("See [0:01](t=1).", rows, 60, link_to_line=2)
    assert "past the end" in link_problem("See [9:00](t=540).", rows, 60)
    assert link_problem("No link.", rows, 60) is None


def test_evaluation(example_bundle):
    """@relation(R-ASK-7, scope=function)"""
    def verdict(i, correct=True):
        return {"id": i, "correct": correct, "grounded": True, "reason": "r"}

    class Judge(Provider):
        def _complete(self, request, on_text):
            assert "class S01_Halving" not in request.messages[0].parts[0]
            return Reply(json.dumps({"verdicts": [verdict(1), verdict(2, False), verdict(3)]}))

    questions = [{"line": 1, "question": "a", "expect": "x"}, {"line": 2, "question": "b", "expect": "x"},
                 {"line": 3, "question": "c", "expect": "x", "link_to_line": 1}]
    results = evaluate(example_bundle, questions, Fake("Yes."), Judge())
    assert [r["passed"] for r in results] == [True, False, False]


BLOCK = '```overlay\n[{"shape": "arrow", "anchor": "cards[10]"}, {"shape": "box", "anchor": "nothing"}]\n```'


def test_drawing_is_taken_out_of_the_text(example_bundle):
    text = f"Here.\n{BLOCK}\nMore."
    for size in (1, 3, 7, 1000):  # however the text is cut into pieces
        fake = Fake(*(text[i:i + size] for i in range(0, len(text), size)))
        got = events(client(example_bundle, fake).post("/api/ask", json={"t": 13, "question": "x"}))
        assert "".join(d["text"] for e, d in got if e == "text") == "Here.\n\nMore."
        (shapes,) = [d["shapes"] for e, d in got if e == "overlay"]
        assert len(shapes) == 1  # the object that is not on screen is left out
        bundle = Bundle(example_bundle)
        left, top, right, bottom = next(a["box"] for a in bundle.visible(13) if a["name"] == "cards[10]")
        x, y = shapes[0]["tip"]
        assert left < x < right and top < y < bottom


def test_moment_for_the_board(example_bundle):
    """@relation(R-ASK-8, scope=function)"""
    block = ('```board\n[{"at": 13, "from": 8, "caption": "Look 1", '
             '"notes": [{"anchor": "cards[10]", "text": "61"}]}]\n```')
    fake = Fake(f"Here.\n{block}\nMore.{block}")
    c = client(example_bundle, fake)
    got = events(c.post("/api/ask", json={"t": 40, "question": "x"}))
    assert "".join(d["text"] for e, d in got if e == "text") == "Here.\n\nMore."
    ((picture,),) = [d["pictures"] for e, d in got if e == "board"]  # one for an answer
    assert (picture["at"], picture["from"], len(picture["notes"])) == (13, 8, 1)
    assert "cards[10]" in fake.requests[0].system.split("<objects_in_the_video>")[-1]
    history = [{"role": "user", "text": "x", "t": 40}, {"role": "assistant", "text": "Here.", "shown": "0:13. Look 1"}]
    c.post("/api/ask", json={"t": 40, "question": "y", "history": history})
    assert "showed on the board: 0:13. Look 1) y" in fake.requests[1].messages[-1].parts[-1]


def test_changed_picture(example_bundle):
    """@relation(R-ASK-9, scope=function)"""
    steps = [{"say": "Look for 90.", "set": {"goal": {"text": "looking for 90"}}},
             {"say": "Found.", "set": {"cards[14]": {"color": "green"}}}]
    block = f'```change\n{json.dumps({"steps": steps})}\n```'
    fake = Fake(f"Here.\n{block}\nMore.{block}")
    got = events(client(example_bundle, fake).post("/api/ask", json={"t": 13, "question": "x"}))
    assert "".join(d["text"] for e, d in got if e == "text") == "Here.\n\nMore."
    (change,) = [d for e, d in got if e == "change"]  # one for an answer
    assert [s["say"] for s in change["steps"]] == ["Look for 90.", "Found."]
    assert [s["text"] for s in change["steps"][0]["changed"].values()] == ["looking for 90"]
    asked = fake.requests[0]
    moment = "".join(p for p in asked.messages[-1].parts if isinstance(p, str))
    assert '- goal: text "looking for 61" yellow' in moment.split("<objects_to_change>")[1]
    assert "Changing the picture" in asked.system


def test_a_wrong_change_leaves_only_the_words(example_bundle):
    """@relation(R-ASK-9, scope=function)"""
    fake = Fake('Here.\n```change\n{"steps": [{"say": "x", "set": {"nobody": {"color": "red"}}}]}\n```\nMore.')
    got = events(client(example_bundle, fake).post("/api/ask", json={"t": 13, "question": "x"}))
    assert not [e for e, _ in got if e in ("change", "error")]
    assert "".join(d["text"] for e, d in got if e == "text") == "Here.\n\nMore."


def test_only_pages_that_the_search_returned_become_links(example_bundle):
    """@relation(R-ASK-4, scope=function)"""
    good, other = "https://a.example/x", "https://b.example/"
    fake = Fake(f"See [A]({good}) and [invented](https://evil.example/?q=1).",
                sources=[{"url": good, "title": "A"}, {"url": good, "title": "A"}, {"url": other, "title": "B"},
                         {"url": "https://c.example/", "title": "C", "cited": True},
                         {"url": "javascript:alert(1)", "title": "D", "cited": True}])
    fake.can_search = True
    c = client(example_bundle, fake)
    got = events(c.post("/api/ask", json={"t": 1, "question": "x", "search": True}))
    assert [d["url"] for e, d in got if e == "citation"] == [good, "https://c.example/"]
    assert fake.requests[0].search and "<web_search>" in "".join(map(str, fake.requests[0].messages[-1].parts))
    events(c.post("/api/ask", json={"t": 1, "question": "x"}))
    assert not fake.requests[1].search  # never without the viewer's consent


@pytest.mark.parametrize("written, found, shown", [
    ("https://a.example/x#part", "https://a.example/x", True), ("https://a.example", "https://a.example/", True),
    ("https://a.example/x_(y)", "https://a.example/x_(y)", True),
    ("https://a.example/x?q=1", "https://a.example/x", False),
    ("https://a.example.evil.example/", "https://a.example/", False),
    ("https://a.example/", "https://a.example/x", False)])
def test_same_page_written_differently(example_bundle, written, found, shown):
    fake = Fake(f"See [it]({written}).", sources=[{"url": found, "title": found}])
    got = events(client(example_bundle, fake).post("/api/ask", json={"t": 1, "question": "x"}))
    assert [d for e, d in got if e == "citation"] == ([{"url": written, "title": "it"}] if shown else [])


def test_answer_is_read_aloud_sentence_by_sentence(example_bundle):
    """@relation(R-ASK-6, scope=function)"""
    fake = Fake("It is **six", "ty-one**. See [0:33](t=33). ", BLOCK, " Really")
    c = client(example_bundle, fake, voice=Voice("stub"))
    got = events(c.post("/api/ask", json={"t": 13, "question": "x", "tts": True}))
    sound = [d for e, d in got if e == "audio"]
    assert [d["text"] for d in sound] == ["It is sixty-one.", "See 33 seconds.", "Really"]
    assert sf.info(io.BytesIO(base64.b64decode(sound[0]["wav_b64"]))).duration > 0.5
    assert got[-1][0] == "done" and "<read_aloud>" in "".join(map(str, fake.requests[0].messages[-1].parts))
    assert not [1 for e, _ in events(c.post("/api/ask", json={"t": 13, "question": "x"})) if e == "audio"]


def test_first_sentence_is_spoken_while_the_model_still_writes(example_bundle):
    """@relation(R-ASK-6, scope=function)"""
    spoken = threading.Event()

    class Slow(Fake):
        def _complete(self, request, on_text):
            on_text("First. ")
            assert spoken.wait(5)  # would time out if the voice waited for the whole answer
            on_text("Second.")
            return Reply("")

    class Listener(Voice):
        def say(self, text):
            spoken.set()
            return super().say(text)

    got = events(client(example_bundle, Slow(), voice=Listener("stub")).post(
        "/api/ask", json={"t": 1, "question": "x", "tts": True}))
    assert [d["text"] for e, d in got if e == "audio"] == ["First.", "Second."] and got[-1][0] == "done"


def test_broken_voice_does_not_break_the_answer(example_bundle):
    class Broken(Voice):
        def say(self, text):
            raise RuntimeError("no memory")

    got = events(client(example_bundle, Fake("A. B. C."), voice=Broken("stub")).post(
        "/api/ask", json={"t": 1, "question": "x", "tts": True}))
    assert [e for e, _ in got if e != "text"] == ["audio", "done"]
    assert "RuntimeError" in next(d for e, d in got if e == "audio")["error"]


def test_spoken_question(example_bundle):
    """@relation(R-ASK-6, scope=function)"""
    class Ears(Voice):
        def __init__(self):
            super().__init__("stub")
            self.listens, self._transcribe = True, lambda path: f"{sf.info(path).samplerate} Hz"

    c = client(example_bundle, Fake(), voice=Ears())
    wav = Voice("stub").say("some words here")
    assert c.get("/api/info").json()["listens"]
    assert c.post("/api/transcribe", content=wav, headers={"Content-Type": "audio/wav"}).json() == {"text": "16000 Hz"}
    playlist = b"#EXTM3U\n#EXTINF:1,\nfile:///etc/passwd\n"  # ffmpeg must not follow this to other files
    for kind in ("audio/wav", "audio/webm", "audio/ogg", "audio/mp4"):
        assert c.post("/api/transcribe", content=playlist, headers={"Content-Type": kind}).status_code == 400
    assert c.post("/api/transcribe", content=wav, headers={"Content-Type": "audio/x-mpegurl"}).status_code == 415
    assert c.post("/api/transcribe", content=wav, headers={
        "Content-Type": "audio/wav", "Origin": "https://evil.example"}).status_code == 403
    off = client(example_bundle, Fake())
    assert off.post("/api/transcribe", content=wav, headers={"Content-Type": "audio/wav"}).status_code == 404


def test_network_access_needs_the_token(example_bundle):
    """@relation(R-SAFE-1, scope=function)"""
    fake, body = Fake("x"), {"t": 1, "question": "x"}
    c = client(example_bundle, fake, token="right")
    for path in ("/", "/?token=wrong", "/?token=", "/bundle/manifest.json", "/bundle/manifest.json?token=right",
                 "/api/info", "/static/player.js"):
        assert c.get(path).status_code == 401, path
    assert c.post("/api/ask", json=body).status_code == 401
    assert c.get("/", headers={"Cookie": "plasticity_token=wrong"}).status_code == 401
    assert fake.requests == []
    first = c.get("/?token=right", follow_redirects=False)
    assert first.status_code == 303 and first.headers["location"] == "/"  # the token leaves the address bar
    assert "HttpOnly" in first.headers["set-cookie"] and "samesite=strict" in first.headers["set-cookie"].lower()
    assert c.get("/").status_code == 200 and c.post("/api/ask", json=body).status_code == 200


def test_all_text_arrives_in_order(example_bundle):
    fake = Fake(*(f"{i}. " for i in range(50)))
    got = events(client(example_bundle, fake).post("/api/ask", json={"t": 1, "question": "x"}))
    assert "".join(d["text"] for e, d in got if e == "text") == "".join(f"{i}. " for i in range(50))
