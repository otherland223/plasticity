"""The M3 test: a real browser plays the video, asks questions and follows the links in the answers."""

import io
import json
import os
import re
import shutil
import socket
import threading
import time
from pathlib import Path

import PIL.Image
import pytest
import uvicorn

from explainer.bundle.build import sha256
from explainer.llm import Image, LLMError
from explainer.llm.base import Provider, Reply
from explainer.player import create_app
from explainer.player.voice import Voice
from explainer.render.media import ffmpeg

pytestmark = pytest.mark.render
playwright = pytest.importorskip("playwright.sync_api")


class Scripted(Provider):
    name, model, can_search, sources = "scripted", "scripted-1", True, []

    def __init__(self):
        self.answer, self.requests, self.stopped = ["ok"], [], threading.Event()

    def _complete(self, request, on_text):
        self.requests.append(request)
        if isinstance(self.answer, Exception):
            raise self.answer
        try:
            for piece in self.answer:
                on_text(piece)
                time.sleep(0.02)
        except BaseException:
            self.stopped.set()
            raise
        return Reply("", model=self.model, sources=self.sources)


def browser_path():
    """EXPLAINER_TEST_BROWSER, else any installed headless shell when Playwright's own version is missing."""
    if os.environ.get("EXPLAINER_TEST_BROWSER"):
        return os.environ["EXPLAINER_TEST_BROWSER"]
    cache = Path.home() / ".cache" / "ms-playwright"
    found = sorted(cache.glob("chromium_headless_shell-*/*/chrome-headless-shell"))
    return str(found[-1]) if found else None


@pytest.fixture(scope="session")
def server(example_bundle, tmp_path_factory):
    folder = tmp_path_factory.mktemp("browser") / "bundle"
    shutil.copytree(example_bundle, folder)
    # the free Chromium has no H.264 decoder, so the test plays the same video in VP9
    ffmpeg("-i", example_bundle / "video.mp4", "-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8",
           "-b:v", "500k", "-g", "15", "-c:a", "libopus", "-f", "mp4", folder / "video.mp4")
    m = json.loads((folder / "manifest.json").read_text())
    m["files"]["video.mp4"] = sha256(folder / "video.mp4")
    (folder / "manifest.json").write_text(json.dumps(m))
    provider, ears = Scripted(), Voice("stub")
    ears.listens, ears._transcribe = True, lambda path: "What is that?"
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    web = uvicorn.Server(uvicorn.Config(create_app(folder, provider, voice=ears), port=port, log_level="error"))
    thread = threading.Thread(target=web.run, daemon=True)
    thread.start()
    while not web.started:
        time.sleep(0.02)
    yield f"http://localhost:{port}", provider
    web.should_exit = True
    thread.join(5)


@pytest.fixture(scope="session")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch(executable_path=browser_path(), args=[
            "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])  # a microphone that beeps
        yield b
        b.close()


@pytest.fixture
def page(browser, server):
    url, provider = server
    provider.answer, provider.requests, provider.sources = ["ok"], [], []
    provider.stopped.clear()
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    page.set_default_timeout(15000)
    problems = []
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
    page.goto(url)
    page.wait_for_selector("body[data-ready]")
    until(page, "document.querySelector('video').readyState >= 2")
    yield page
    page.close()
    assert problems == []


def until(page, condition, seconds=15):
    """Playwright's wait_for_function needs eval, which the page's security policy forbids."""
    end = time.monotonic() + seconds
    while not page.evaluate(condition):
        assert time.monotonic() < end, f"never true: {condition}"
        time.sleep(0.03)


def jump(page, t):
    page.evaluate("t => new Promise(r => { const v = document.querySelector('video');"
                  "v.addEventListener('seeked', r, {once: true}); v.currentTime = t; })", t)


def ask(page, text):
    page.fill("#question", text)
    page.press("#question", "Enter")


def test_page_shows_the_video(page):
    assert page.title() == "Binary search"
    assert page.locator("#chapters button").all_inner_texts()[1].split("\n")[0] == "Count the looks"
    assert page.locator("#links a").all_inner_texts() == ["Facts reviewed"]
    assert "scripted-1" in page.inner_text("#model")
    page.locator("#chapters button").nth(1).click()
    until(page, "document.querySelector('video').currentTime > 29")
    until(page, "document.querySelectorAll('#chapters button')[1].getAttribute('aria-current') === 'true'")


def test_question_carries_the_paused_moment_and_frame(page, server):
    provider = server[1]
    jump(page, 24.0)
    page.evaluate("document.querySelector('video').play()")
    ask(page, "What is this?")
    page.wait_for_selector(".answer p")
    assert page.evaluate("document.querySelector('video').paused")
    parts = provider.requests[0].messages[-1].parts
    assert re.search(r"<paused_at>0:2[45] ", parts[0])
    picture = next(p for p in parts if isinstance(p, Image))
    frame = PIL.Image.open(io.BytesIO(picture.data)).convert("L")
    assert frame.size == (854, 480)
    assert max(frame.getdata()) > 200  # a real frame, not a black canvas


def test_time_links_play_the_video_from_there(page, server):
    server[1].answer = ["See [0:3", "3](t=3", "3) and **the ", "chart**, not [9:59](t=599)."]
    ask(page, "Where?")
    until(page, "document.querySelector('.answer')?.innerText.includes('9:59')")
    assert page.inner_text(".answer") == "See 0:33 and the chart, not 9:59."
    links = page.locator(".answer .seek")
    assert links.all_inner_texts() == ["0:33"]  # 9:59 is after the end, so it is only text
    links.click()
    until(page, "document.querySelector('video').currentTime >= 33 && !document.querySelector('video').paused")
    assert page.evaluate("document.querySelector('video').currentTime") < 37


def test_an_answer_cannot_add_markup(page, server):
    text = "<img src=x onerror=\"document.title='owned'\"> [x](javascript:alert(1)) `<b>`\n- one\n- two"
    server[1].answer = [text]
    ask(page, "<script>document.title='owned'</script>")
    page.wait_for_selector(".answer li")
    assert page.title() == "Binary search"
    assert page.locator("#log img, #log script, #log a, #log b").count() == 0
    assert "<img src=x" in page.inner_text(".answer") and "<script>" in page.inner_text(".ask")
    assert page.locator(".answer li").all_inner_texts() == ["one", "two"]


def test_follow_up_questions_carry_the_conversation(page, server):
    provider = server[1]
    jump(page, 12.0)
    ask(page, "First?")
    until(page, "document.querySelector('.answer p') && document.getElementById('send').textContent === 'Ask'")
    jump(page, 20.0)
    ask(page, "Second?")
    until(page, "document.querySelectorAll('.answer p').length === 2")
    talk = provider.requests[1].messages
    assert [m.role for m in talk] == ["user", "assistant", "user"]
    assert talk[0].parts == ["(paused at 0:12) First?"] and talk[1].parts == ["ok"]


def test_stop(page, server):
    provider = server[1]
    provider.answer = (f"word{i} " for i in range(10_000))
    ask(page, "Long?")
    until(page, "document.querySelector('.answer')?.innerText.includes('word3')")
    page.click("#send")
    until(page, "document.getElementById('send').textContent === 'Ask'")
    assert provider.stopped.wait(3)  # the model stops, too, and costs nothing more
    assert "word3" in page.inner_text(".answer")


def test_error_is_shown_and_the_next_question_works(page, server):
    provider = server[1]
    provider.answer = LLMError("rate limited, try again later")
    ask(page, "x?")
    page.wait_for_selector(".error")
    assert page.inner_text(".error") == "rate limited, try again later"
    provider.answer = ["fine"]
    ask(page, "y?")
    until(page, "document.querySelectorAll('.answer')[1]?.innerText === 'fine'")


def test_keyboard(page):
    page.evaluate("document.querySelector('video').play()")
    page.keyboard.press("/")
    assert page.evaluate("document.activeElement.id") == "question"
    assert page.evaluate("document.querySelector('video').paused") and page.input_value("#question") == ""
    page.keyboard.press("Escape")
    until(page, "!document.querySelector('video').paused")


def test_phone_has_no_sideways_scrolling(page):
    page.set_viewport_size({"width": 390, "height": 800})
    assert page.evaluate("document.documentElement.scrollWidth") <= 390


def test_controls_leave_the_picture_free(page):
    video, bar = page.locator("#video").bounding_box(), page.locator(".controls").bounding_box()
    assert bar["y"] >= video["y"] + video["height"]  # captions in the picture stay readable while paused
    page.click("#play")
    until(page, "document.getElementById('play').textContent === 'Pause'")
    assert not page.evaluate("document.querySelector('video').paused")
    page.click("#video")
    until(page, "document.querySelector('video').paused")
    page.locator("#position").fill("20")
    until(page, "document.getElementById('now').textContent === '0:20'")
    assert page.inner_text("#moment") == "0:20"
    page.click("#mute")
    assert page.evaluate("document.querySelector('video').muted")


ARROW = ['Look here.\n```overlay\n[{"shape": "arrow", "anchor": "cards[10]", "text": "<b>61</b>"}]\n```\n', "Yes."]


def test_arrow_lands_on_the_object_in_the_picture(page, server, example_bundle):
    server[1].answer = ARROW
    jump(page, 13.0)
    ask(page, "Which one?")
    page.wait_for_selector("#drawing .mark")
    # where the tip is on the screen, compared with where the card is
    tip = page.evaluate("""() => { const p = document.querySelector('#drawing .mark');
        const [, x, y] = p.getAttribute('d').match(/L([\\d.]+) ([\\d.]+)/).map(Number);
        const q = new DOMPoint(x, y).matrixTransform(p.getScreenCTM()); return [q.x, q.y]; }""")
    video = page.locator("#video").bounding_box()
    box = next(a["box"] for a in json.loads((example_bundle / "anchors.json").read_text())
               if a["name"] == "cards[10]" and a["t0"] <= 13 <= a["t1"])
    assert video["x"] + box[0] * video["width"] < tip[0] < video["x"] + box[2] * video["width"]
    assert video["y"] + box[1] * video["height"] < tip[1] < video["y"] + box[3] * video["height"]
    assert page.locator("#drawing text").text_content() == "<b>61</b>" and page.locator("#drawing b").count() == 0
    assert "overlay" not in page.inner_text(".answer")
    page.click("#play")
    until(page, "!document.querySelector('#drawing .mark')")  # it belongs to the paused picture only
    page.click(".redraw")
    page.wait_for_selector("#drawing .mark")
    assert abs(page.evaluate("document.querySelector('video').currentTime") - 13) < 0.1


def test_answer_read_aloud(page, server):
    server[1].answer = ["One two three four. ", "Five six seven."]
    page.check("#aloud")
    ask(page, "Say it?")
    page.wait_for_selector("#quiet", state="visible")
    page.click("#quiet")
    page.wait_for_selector("#quiet", state="hidden")
    ask(page, "Again?")
    page.wait_for_selector("#quiet", state="visible")
    page.click("#play")  # the video and the voice never talk at the same time
    page.wait_for_selector("#quiet", state="hidden")


def test_spoken_question(page, server):
    page.click("#mic")
    until(page, "document.getElementById('mic').textContent === 'Stop and ask'")
    time.sleep(0.8)
    page.click("#mic")
    page.wait_for_selector(".answer p")
    assert "What is that?" in page.inner_text(".ask")


def test_links_to_web_pages(page, server):
    provider = server[1]
    provider.sources = [{"url": "https://real.example/a_(b)", "title": "A page"}]
    provider.answer = ["See [this](https://real.example/a_(", "b)#c) and [that](https://made-up.example/)."]
    page.check("#search")
    ask(page, "Who?")
    page.wait_for_selector(".sources")
    links = page.locator("article a")
    assert [a.get_attribute("href") for a in links.all()] == ["https://real.example/a_(b)#c"] * 2
    assert "real.example" in page.inner_text(".sources") and "that" in page.inner_text(".answer")
    assert provider.requests[0].search


def test_journey(page, server):
    assert page.locator(".stop").all_inner_texts()[:4] == ["15 left", "7 left", "3 left", "1 left"]
    jump(page, 17.0)
    until(page, "document.querySelector('.stop.here')?.textContent === '3 left'")
    assert page.locator(".stop.been").count() == 2
    dot, path = page.locator("#traveller").bounding_box(), page.locator("#path").bounding_box()
    assert abs(dot["x"] + dot["width"] / 2 - path["x"] - path["width"] * 17 / 52.53) < 3
    ask(page, "Why?")
    page.wait_for_selector(".answer p")
    jump(page, 40.0)
    page.click("#asked button")
    until(page, "Math.abs(document.querySelector('video').currentTime - 17) < 0.1")
    box = page.locator("#position").bounding_box()  # a click on the map goes to that moment
    page.mouse.click(path["x"] + path["width"] * 0.5, box["y"] + 20)
    until(page, "Math.abs(document.querySelector('video').currentTime - 26.3) < 0.6")
