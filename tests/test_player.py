"""The questions a server accepts, and what the model gets to see."""

import base64
import io
import json

import PIL.Image
import pytest
from starlette.testclient import TestClient

from explainer.llm import Image, LLMError
from explainer.llm.base import Provider, Reply
from explainer.player import Bundle, build_request, create_app
from explainer.player.evaluate import evaluate, link_problem

pytestmark = pytest.mark.render


class Fake(Provider):
    name, model = "fake", "fake-1"

    def __init__(self, *pieces, error=None):
        self.pieces, self.error, self.requests = pieces, error, []

    def _complete(self, request, on_text):
        self.requests.append(request)
        for p in self.pieces:
            on_text(p)
        if self.error:
            raise self.error
        return Reply("".join(self.pieces), model=self.model)


def jpeg(size=(64, 36), kind="JPEG"):
    buffer = io.BytesIO()
    PIL.Image.new("RGB", size, "red").save(buffer, kind)
    return base64.b64encode(buffer.getvalue()).decode()


def client(folder, provider, **kw):
    return TestClient(create_app(folder, provider), base_url="http://localhost:8420", **kw)


def events(response):
    assert response.status_code == 200, response.text
    blocks = [b.split("\n") for b in response.text.strip().split("\n\n")]
    return [(b[0].removeprefix("event: "), json.loads(b[1].removeprefix("data: "))) for b in blocks]


def test_answer_arrives_as_events(example_bundle):
    fake = Fake("It is ", "61\n\nReally.")
    body = {"t": 5, "question": " Why? ", "frame_b64": jpeg()}
    got = events(client(example_bundle, fake).post("/api/ask", json=body))
    assert got[:2] == [("text", {"text": "It is "}), ("text", {"text": "61\n\nReally."})]
    assert got[2][0] == "done" and got[2][1]["model"] == "fake-1"
    parts = fake.requests[0].messages[-1].parts
    assert parts[-1] == "<question>\nWhy?\n</question>"
    assert PIL.Image.open(io.BytesIO(next(p for p in parts if isinstance(p, Image)).data)).size == (64, 36)


def test_what_the_model_sees(example_bundle):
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
    body = {"t": 1, "question": "x"}
    got = events(client(example_bundle, Fake("Par", error=LLMError("rate limited"))).post("/api/ask", json=body))
    assert got == [("text", {"text": "Par"}), ("error", {"message": "rate limited"})]
    c = client(example_bundle, Fake(error=KeyError("secret")), raise_server_exceptions=False)
    assert events(c.post("/api/ask", json=body)) == [("error", {"message": "the server failed: KeyError"})]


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
