"""A real browser plays the video, asks questions and follows the links in the answers."""

import io
import json
import os
import re
import shutil
import socket
import threading
import time
from pathlib import Path

import numpy as np
import PIL.Image
import PIL.ImageFilter
import pytest
import uvicorn

from plasticity.bundle.build import sha256
from plasticity.llm import Image, LLMError
from plasticity.llm.base import Provider, Reply
from plasticity.player import create_app
from plasticity.player.voice import Voice
from plasticity.render.media import ffmpeg, grab_frame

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
    """PLASTICITY_TEST_BROWSER, else any installed headless shell when Playwright's own version is missing."""
    if os.environ.get("PLASTICITY_TEST_BROWSER"):
        return os.environ["PLASTICITY_TEST_BROWSER"]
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
    assert page.locator("#links a").all_inner_texts() == ["Fact check by AI"]
    assert "scripted-1" in page.inner_text("#model")
    page.locator("#chapters button").nth(1).click()
    until(page, "document.querySelector('video').currentTime > 29")
    until(page, "document.querySelectorAll('#chapters button')[1].getAttribute('aria-current') === 'true'")


def test_hidden_things_are_not_visible(page):
    """@relation(R-PLAY-3, scope=function)"""
    page.wait_for_function("document.querySelectorAll('[hidden]').length > 3")
    seen = "[...document.querySelectorAll('[hidden]')].filter(e => e.checkVisibility()).map(e => e.id)"
    assert page.evaluate(seen) == []


def test_question_carries_the_paused_moment_and_frame(page, server):
    """@relation(R-ASK-1, scope=function)"""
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
    """@relation(R-ASK-3, scope=function)"""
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
    """@relation(R-SAFE-2, scope=function)"""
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
    """@relation(R-ASK-5, scope=function)"""
    provider = server[1]
    provider.answer = (f"word{i} " for i in range(10_000))
    ask(page, "Long?")
    until(page, "document.querySelector('.answer')?.innerText.includes('word3')")
    page.click("#send")
    until(page, "document.getElementById('send').textContent === 'Ask'")
    assert provider.stopped.wait(3)  # the model stops, too, and costs nothing more
    assert "word3" in page.inner_text(".answer")
    assert page.text_content("#status") == "Stopped."


def test_error_is_shown_and_the_next_question_works(page, server):
    """@relation(R-PLAY-2, R-SAFE-5, scope=function)"""
    provider = server[1]
    provider.answer = LLMError("rate limited, try again later")
    ask(page, "x?")
    page.wait_for_selector(".error")
    assert page.inner_text(".error") == page.text_content("#status") == "rate limited, try again later"
    provider.answer = ["fine"]
    ask(page, "y?")
    until(page, "document.querySelectorAll('.answer')[1]?.innerText === 'fine'")


def test_keyboard(page):
    """@relation(R-PLAY-1, scope=function)"""
    page.evaluate("document.querySelector('video').play()")
    page.focus("#position")
    page.keyboard.press("/")
    assert page.evaluate("document.activeElement.id") == "question"
    assert page.evaluate("document.querySelector('video').paused") and page.input_value("#question") == ""
    page.keyboard.press("Escape")
    until(page, "!document.querySelector('video').paused")


def test_phone_has_no_sideways_scrolling(page):
    """@relation(R-PLAY-3, scope=function)"""
    page.set_viewport_size({"width": 390, "height": 800})
    assert page.evaluate("document.documentElement.scrollWidth") <= 390


def test_controls_leave_the_picture_free(page):
    video, bar = page.locator("#video").bounding_box(), page.locator(".controls").bounding_box()
    assert bar["y"] >= video["y"] + video["height"]  # captions in the picture stay readable while paused
    page.click("#play")
    until(page, "document.getElementById('play').getAttribute('aria-label') === 'Pause'")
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
    """@relation(R-ASK-2, scope=function)"""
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
    """@relation(R-ASK-6, scope=function)"""
    page.click("#mic")
    until(page, "document.getElementById('mic').textContent === 'Stop and ask'")
    time.sleep(0.8)
    page.click("#mic")
    page.wait_for_selector(".answer p")
    assert "What is that?" in page.inner_text(".ask")


def test_links_to_web_pages(page, server):
    """@relation(R-ASK-4, scope=function)"""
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
    """@relation(R-PLAY-1, R-PLAY-4, scope=function)"""
    cards = page.locator(".card")
    assert cards.all_inner_texts() == ["40", "68", "53", "61", "15", "30", "1 million"]
    jump(page, 18.0)
    until(page, "document.querySelectorAll('.card.been').length === 2")
    dot, area = page.locator("#traveller").bounding_box(), page.locator("#map").bounding_box()
    there = (dot["x"] + dot["width"] / 2 - area["x"]) / area["width"]
    assert 2 / 8 < there < 3 / 8  # every stop has the same width; this is the third of eight
    assert "68 is too big" in page.get_attribute("#position", "aria-valuetext")
    ask(page, "Why?")
    page.wait_for_selector(".answer p")
    jump(page, 40.0)
    page.click("#asked button")
    until(page, "Math.abs(document.querySelector('video').currentTime - 18) < 0.1")
    jump(page, 40.0)
    page.mouse.click(area["x"] + area["width"] * there, area["y"] + 15)  # a click on the map goes to that moment
    until(page, "Math.abs(document.querySelector('video').currentTime - 18) < 0.3")
    assert page.evaluate("document.querySelector('video').paused")
    page.mouse.move(area["x"] + 5, area["y"] + 15)
    page.mouse.down()
    page.mouse.move(area["x"] + area["width"] - 1, area["y"] + 15, steps=4)
    page.mouse.up()
    until(page, "document.querySelectorAll('.card.been').length === 7")
    jump(page, 20.0)
    page.focus("#position")  # the keyboard moves in seconds, not along the map
    page.keyboard.press("ArrowRight")
    until(page, "Math.abs(document.querySelector('video').currentTime - 25) < 0.1")
    page.keyboard.press("Home")
    until(page, "document.querySelector('video').currentTime === 0")


def test_map_previews_the_moment_under_the_mouse(page):
    """@relation(R-PLAY-4, scope=function)"""
    area = page.locator("#map").bounding_box()
    page.mouse.move(area["x"] + area["width"] * 1.5 / 8, area["y"] + 20)
    page.wait_for_selector("#peek", state="visible")
    assert page.inner_text("#peek-text") == "40 is too small"
    until(page, "(v => v.readyState >= 2 && !v.seeking && 5 < v.currentTime && v.currentTime < 16)"
                "(document.querySelector('#peek video'))")
    assert page.evaluate("document.querySelector('#video').currentTime") == 0  # only a look, the video stays there
    page.mouse.move(area["x"], area["y"] - 200)
    page.wait_for_selector("#peek", state="hidden")


@pytest.mark.parametrize("width", [1280, 1000, 390])
def test_map_cards_stay_inside_and_apart(page, width):
    """@relation(R-PLAY-4, scope=function)"""
    page.set_viewport_size({"width": width, "height": 800})
    time.sleep(0.3)  # the cards take their places after the new size
    area = page.locator("#map").bounding_box()
    boxes = [b.bounding_box() for b in page.locator(".card").all()]
    assert boxes[0]["x"] >= area["x"] and boxes[-1]["x"] + boxes[-1]["width"] <= area["x"] + area["width"] + 1
    assert all(a["x"] + a["width"] <= b["x"] or a["y"] + a["height"] <= b["y"] or b["y"] + b["height"] <= a["y"]
               for a, b in zip(boxes, boxes[1:]))


@pytest.mark.parametrize("width, height", [(1280, 720), (1440, 814), (1920, 994), (2558, 1304)])
def test_everything_fits_on_the_screen(page, width, height):
    """@relation(R-PLAY-3, scope=function)"""
    page.set_viewport_size({"width": width, "height": height})
    assert page.evaluate("document.documentElement.scrollHeight") <= height
    video, area = page.locator("#video").bounding_box(), page.locator("#map").bounding_box()
    assert abs(video["width"] - area["width"]) < 1 and area["y"] + area["height"] <= height
    assert video["width"] / video["height"] == pytest.approx(16 / 9, rel=0.02)  # no empty bars beside the picture


def test_phone_shows_the_new_answer(page, server):
    """@relation(R-PLAY-3, scope=function)"""
    page.set_viewport_size({"width": 390, "height": 800})
    server[1].answer = ["A long line of text. " * 60]
    ask(page, "First?")
    until(page, "document.querySelector('.answer p') && document.getElementById('send').textContent === 'Ask'")
    server[1].answer = ["Short."]
    ask(page, "Second?")
    until(page, "document.querySelectorAll('.answer p').length === 2")
    controls, field = page.locator(".controls").bounding_box(), page.locator("form").bounding_box()
    asked, answer = page.locator(".ask").nth(1).bounding_box(), page.locator(".answer").nth(1).bounding_box()
    assert controls["y"] + controls["height"] <= asked["y"] + 1
    assert answer["y"] + 20 < field["y"]


def test_full_screen_keeps_the_controls(page):
    """@relation(R-PLAY-1, scope=function)"""
    page.focus("#start")
    page.keyboard.press("Enter")
    until(page, "!document.querySelector('video').paused")
    page.wait_for_selector("#start", state="hidden")
    assert page.evaluate("document.activeElement.id") == "play"
    page.focus("#full")
    page.keyboard.press("Enter")
    until(page, "document.fullscreenElement?.className === 'stage'")
    page.click("#play")
    until(page, "document.querySelector('video').paused")
    assert page.is_visible("#map")
    page.keyboard.press("/")  # the question field is not part of the full screen
    until(page, "!document.fullscreenElement && document.activeElement.id === 'question'")


def test_captions_can_be_turned_on(page):
    """@relation(R-PLAY-1, scope=function)"""
    mode = "document.querySelector('video').textTracks[0].mode"
    assert page.evaluate(mode) == "disabled"
    page.focus("#cc")
    page.keyboard.press("Enter")
    until(page, f"{mode} === 'showing' && document.querySelector('video').textTracks[0].cues?.length === 8")


def test_screen_reader_hears_the_answer_once_and_the_drawing(page, server):
    """@relation(R-PLAY-2, scope=function)"""
    server[1].answer = ["See [0:05](t=5) first.\n\n", *["More text. "] * 30, *ARROW[:1]]
    jump(page, 13.0)
    ask(page, "Which?")
    page.wait_for_selector(".answer .seek")
    page.focus(".answer .seek")
    assert page.inner_text("#status") == "The answer is on its way."
    until(page, "document.getElementById('status').textContent.includes('More text.')")
    assert page.evaluate("document.activeElement.className") == "seek"  # new text did not take the focus away
    assert "an arrow, “<b>61</b>”" in page.locator("article .unseen").text_content()


def board(*pictures):
    return ["First.\n```board\n", json.dumps(pictures), "\n```\nThen more."]


CLIP = {"at": 13, "from": 11.5, "caption": "The first look", "shapes": [{"shape": "circle", "anchor": "cards[7]"}],
        "notes": [{"anchor": "cards[10]", "text": "<b>Sixty-one</b> is to the right."}]}
SHOWN = "document.querySelectorAll('#board figure.still').length"


def test_board_plays_a_moment_and_gives_the_place_back(page, server):
    """@relation(R-ASK-8, scope=function)"""
    server[1].answer = board(CLIP)
    jump(page, 40.0)
    ask(page, "Where was that?")
    page.wait_for_selector("#board .frame video")
    until(page, SHOWN + " === 1")
    assert abs(page.evaluate("document.querySelector('#board video').currentTime") - 13) < 0.1
    assert page.evaluate("document.querySelector('#video').currentTime") == 40  # the viewer's place is kept
    assert page.locator("#board .notes li").inner_text() == "<b>Sixty-one</b> is to the right."
    assert page.locator("#board .drawing .mark").count() == 2 and page.locator("#board .lines path").count() == 1
    assert "board" not in page.inner_text(".answer")
    area = page.locator("#screen").bounding_box()
    until(page, "document.getElementById('video').getBoundingClientRect().width < 300")
    small, note = page.locator("#video").bounding_box(), page.locator("#board .notes li").bounding_box()
    frame = page.locator("#board .frame").bounding_box()
    assert note["x"] >= frame["x"] + frame["width"] and note["y"] + note["height"] <= small["y"]  # in the free space
    assert small["x"] + small["width"] == pytest.approx(area["x"] + area["width"], abs=2)
    page.click("#back")
    page.wait_for_selector("#board", state="hidden")
    until(page, f"document.getElementById('video').getBoundingClientRect().width > {area['width'] - 2}")
    assert page.evaluate("(v => v.paused && v.currentTime)(document.querySelector('#video'))") == 40
    until(page, "document.getElementById('send').textContent === 'Ask'")
    page.click(".recall")  # the small picture in the conversation brings it back
    until(page, SHOWN + " === 1")
    page.keyboard.press("Escape")
    page.wait_for_selector("#board", state="hidden")
    assert page.evaluate("document.querySelector('#video').paused")
    page.click(".recall")
    page.wait_for_selector("#board .go")
    page.click("#board .go")
    page.wait_for_selector("#board", state="hidden")
    until(page, "(v => !v.paused && v.currentTime > 11.4 && v.currentTime < 20)(document.querySelector('#video'))")


def test_board_compares_two_moments(page, server):
    """@relation(R-ASK-8, scope=function)"""
    late = {"at": 29, "caption": "At the end", "notes": [{"anchor": "cards[10]", "text": "Only this one is left."}]}
    server[1].answer = board({**CLIP, "at": 9}, late)
    ask(page, "Compare?")
    until(page, SHOWN + " === 2")
    a, b = [f.bounding_box() for f in page.locator("#board .frame").all()]
    assert a["x"] + a["width"] <= b["x"] and a["y"] == b["y"] and a["width"] > 350
    corner = page.locator("#back").bounding_box()
    for note in page.locator("#board .notes li").all():
        box = note.bounding_box()
        assert box["y"] >= a["y"] + a["height"] and box["y"] + box["height"] <= corner["y"]
    until(page, "document.getElementById('send').textContent === 'Ask'")
    ask(page, "And the second one?")
    until(page, "document.querySelectorAll('.answer').length === 2")
    until(page, "document.getElementById('send').textContent === 'Ask'")
    assert "At the end. Only this one is left." in server[1].requests[1].messages[-1].parts[-1]


def test_board_on_a_phone(page, server):
    """@relation(R-ASK-8, R-PLAY-3, scope=function)"""
    page.set_viewport_size({"width": 360, "height": 740})
    server[1].answer = board(CLIP)
    ask(page, "Where?")
    until(page, SHOWN + " === 1")
    assert page.evaluate("document.documentElement.scrollWidth") <= 360
    mark, frame = page.locator("#board .mark").first.bounding_box(), page.locator("#board .frame").bounding_box()
    there = (mark["x"] + mark["width"] / 2 - frame["x"]) / frame["width"]
    assert there == pytest.approx(0.5, abs=0.02)  # the circle is around the middle card here, too
    assert abs((mark["y"] + mark["height"] / 2 - frame["y"]) / frame["height"] - 0.4625) < 0.02
    assert page.locator("#board .number").inner_text() == "1" and page.locator("#board .notes li").is_visible()
    until(page, "document.getElementById('send').textContent === 'Ask'")
    player, answer = page.locator(".player").bounding_box(), page.locator(".answer").bounding_box()
    assert player["y"] + player["height"] <= answer["y"] and answer["y"] < 640
    page.click("#back")
    page.wait_for_selector("#video", state="visible")


def test_board_does_not_move_by_itself_when_the_reader_switched_that_off(page, server):
    """@relation(R-ASK-8, scope=function)"""
    page.emulate_media(reduced_motion="reduce")
    server[1].answer = board(CLIP)
    ask(page, "Where?")
    until(page, SHOWN + " === 1")
    assert page.evaluate("document.querySelector('#board video').played.length") == 0
    page.focus("#board .again")
    page.keyboard.press("Enter")
    until(page, "document.querySelector('#board video').played.length > 0")
    assert page.evaluate("document.activeElement.className") == "again"


def changed(*steps):
    return ["First.\n```change\n", json.dumps({"steps": steps}), "\n```\nThen more."]


STEPS = ({"say": "Now <b>90</b> is wanted.", "set": {"goal": {"text": "looking for 90"}}},
         {"say": "A copy of 90 goes down.",
          "add": {"found": {"kind": "copy", "of": "cards[14]", "color": "green",
                            "at": {"of": "cards[14]", "side": "below", "gap": 0.6}}}},
         {"say": "All others are out.", "set": {"cards[0..13]": {"opacity": 0.15}}})
STEP = "document.querySelector('#board .scene')?.dataset.step === '%d'"


def test_changed_picture_plays_and_gives_the_place_back(page, server):
    """@relation(R-ASK-9, scope=function)"""
    server[1].answer = changed(*STEPS)
    jump(page, 13.0)
    ask(page, "What about 90?")
    until(page, STEP % 1)
    say = page.locator("#board figcaption strong")
    assert say.inner_text() == "Now <b>90</b> is wanted."
    assert "looking for 90" in page.locator("#board .scene text:visible").all_text_contents()
    until(page, STEP % 2)  # it goes on by itself
    assert "not fact-checked" in page.inner_text("#board small")
    page.click("#board .dot:nth-of-type(3)")
    until(page, STEP % 3)
    assert page.get_attribute("#board .dot:nth-of-type(3)", "aria-current") == "step"
    page.keyboard.press("ArrowLeft")
    until(page, STEP % 2)
    assert "change" not in page.inner_text(".answer")
    assert "All others are out." in page.locator(".unseen").last.inner_text()
    until(page, "document.getElementById('send').textContent === 'Ask'")
    ask(page, "And then?")
    until(page, "document.querySelectorAll('.answer').length === 2")
    assert "3. All others are out." in server[1].requests[1].messages[-1].parts[-1]
    page.click("#back")
    page.wait_for_selector("#board", state="hidden")
    assert page.evaluate("(v => v.paused && v.currentTime)(document.querySelector('#video'))") == 13


def test_redrawn_picture_is_the_picture_of_the_video(page, server, example_bundle, tmp_path):
    """@relation(R-ASK-9, R-BUN-6, scope=function)"""
    page.emulate_media(reduced_motion="reduce")
    server[1].answer = changed({"say": "Nothing moves.", "set": {"cards[3]": {"opacity": 0.15}}})
    jump(page, 13.0)
    ask(page, "x")
    until(page, STEP % 1)
    drawn = PIL.Image.open(io.BytesIO(page.locator("#board .frame").screenshot())).convert("L")
    grab_frame(example_bundle / "video.mp4", 13.0, tmp_path / "real.png")
    real = PIL.Image.open(tmp_path / "real.png").convert("L").resize(drawn.size)
    w, h = drawn.size
    top = (0, 0, w, int(h * 0.78))  # without the caption
    a, b = (np.asarray(i.crop(top).filter(PIL.ImageFilter.GaussianBlur(2)), float) for i in (drawn, real))
    assert np.corrcoef(a.ravel(), b.ravel())[0, 1] > 0.97


def test_changed_picture_without_movement_and_on_a_phone(page, server):
    """@relation(R-ASK-9, R-PLAY-3, scope=function)"""
    page.emulate_media(reduced_motion="reduce")
    page.set_viewport_size({"width": 360, "height": 740})
    server[1].answer = changed({**STEPS[0], "say": "A long sentence for the smallest of all screens. " * 3}, *STEPS[1:])
    jump(page, 13.0)
    ask(page, "What about 90?")
    until(page, STEP % 1)
    page.wait_for_timeout(2500)
    assert page.evaluate(STEP % 1)  # the viewer decides when it goes on
    assert page.evaluate("document.documentElement.scrollWidth") <= 360
    until(page, "document.getElementById('send').textContent === 'Ask'")
    frame, words = page.locator("#board .frame").bounding_box(), page.locator("#board figcaption").bounding_box()
    answer = page.locator(".answer").bounding_box()
    assert words["y"] >= frame["y"] + frame["height"] - 1 and words["y"] + words["height"] <= answer["y"]
