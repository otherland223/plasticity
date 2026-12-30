"""An answer changes the picture in steps. The scene of these tests is written by hand, so each number is known."""

import copy
import json
from types import SimpleNamespace

import pytest

from plasticity.player.change import Picture, Refused, build_change, read_change

BLUE, WHITE = "#58c4dd", "#ffffff"


def text(x, y, words, w=0.6, color=WHITE):
    return {"kind": "text", "at": [x, y], "size": [w, 0.3], "pieces": [[[0], [color, 1, "", 0, 0]]], "text": words,
            "font": "Fira Sans", "em": 28}


def shape(x, y, w, h):
    return {"kind": "shape", "at": [x, y], "size": [w, h], "pieces": [[[0], [BLUE, 1, BLUE, 1, 0.04]]]}


# two bars that stand on y = 0, a number on each, and two circles with a line between them
LEAVES = [shape(-4, 0.5, 1, 1), shape(-2, 1, 1, 2), text(-4, 1.25, "1"), text(-2, 2.25, "2"),
          shape(2, 0, 0.8, 0.8), shape(5, 0, 0.8, 0.8),
          {"kind": "line", "at": [3.5, 0], "size": [2.2, 0], "pieces": [[[0], ["", 0, WHITE, 1, 0.04]]],
           "ends": [[2.4, 0], [4.6, 0]]}]
NAMES = {"bars": [0, 1], "bars[0]": [0], "bars[1]": [1], "one": [2], "two": [3], "a": [4], "b": [5], "link": [6]}
SCENE = {"paths": ["M0 0l10 0l0 10z"], "leaves": LEAVES, "names": [NAMES],
         "states": [{"t0": 0, "t1": 5, "view": [0, 0, 14.222, 8], "leaves": list(range(7)), "names": 0,
                     "axes": {"ax": [-5, 0, 1, 1]}}]}


@pytest.fixture
def picture():
    return Picture(copy.deepcopy(SCENE), SCENE["states"][0])


def bundle(scene=SCENE):
    return SimpleNamespace(duration=10, picture=lambda t: Picture(copy.deepcopy(scene), scene["states"][0]))


def middle(picture, name):
    x0, y0, x1, y1 = picture.box(name)
    return (x0 + x1) / 2, (y0 + y1) / 2


def test_a_bar_grows_on_its_base_and_takes_its_number_along(picture):
    """@relation(R-ASK-9, scope=function)"""
    before = picture.box("one")[1] - picture.box("bars[0]")[3]
    picture.step({"say": "x", "set": {"bars[0]": {"stretch": [1, 3], "fixed": "bottom"}}})
    assert picture.box("bars[0]") == pytest.approx((-4.5, 0, -3.5, 3))
    assert picture.box("one")[1] - picture.box("bars[0]")[3] == pytest.approx(before)
    assert middle(picture, "two") == pytest.approx((-2, 2.25))


def test_a_copy_leaves_the_labels_of_its_original_alone(picture):
    """@relation(R-ASK-9, scope=function)"""
    new = {"kind": "copy", "of": "bars[1]", "stretch": [1, 2], "at": {"axes": [5, 2]}}
    picture.step({"say": "x", "add": {"new": new}})
    assert middle(picture, "two") == pytest.approx((-2, 2.25))
    assert middle(picture, "new") == pytest.approx((0, 2))


def test_a_line_stays_at_its_objects(picture):
    """@relation(R-ASK-9, scope=function)"""
    picture.step({"say": "x", "set": {"b": {"at": {"of": "a", "side": "above", "gap": 1.2}}}})
    (x0, y0), (x1, y1) = picture.find("link")[0].ends
    assert x0 == pytest.approx(2, abs=0.05) and x1 == pytest.approx(2, abs=0.05)
    assert picture.box("a")[3] <= min(y0, y1) + 0.05 and max(y0, y1) <= picture.box("b")[1] + 0.05


def test_new_words_do_not_cover_other_words(picture):
    """@relation(R-ASK-9, scope=function)"""
    note = {"kind": "text", "text": "more", "at": {"of": "bars[0]", "side": "above"}}
    picture.step({"say": "x", "add": {"note": note}})
    a, b = picture.box("note"), picture.box("one")
    assert a[0] >= b[2] or a[2] <= b[0] or a[1] >= b[3] or a[3] <= b[1]


def test_the_model_reads_what_can_be_changed(picture):
    """@relation(R-ASK-9, scope=function)"""
    lines = "\n".join(picture.describe())
    assert '- one: text "1" white' in lines and "- link: line white from a to b" in lines


def block(*steps):
    return json.dumps({"steps": list(steps)})


GOOD = {"say": "Two becomes red.", "set": {"two": {"color": "red", "text": "2!"}}}


def test_steps_for_the_page():
    """@relation(R-ASK-9, scope=function)"""
    out = read_change(block(GOOD, {"say": "Gone.", "set": {"a": {"opacity": 0}}}), bundle(), 3)
    assert [s["say"] for s in out["steps"]] == ["Two becomes red.", "Gone."] and len(out["leaves"]) == 7
    assert set(out["steps"][0]["changed"]) == {3} and out["steps"][0]["changed"][3]["text"] == "2!"
    assert json.loads(json.dumps(out))["at"] == 3


def test_a_long_text_can_become_another_long_text(picture):
    """@relation(R-ASK-9, scope=function)"""
    long = "one line of the request\n" * 4
    with pytest.raises(Refused):
        picture.step({"say": "x", "set": {"one": {"text": long}}})
    picture.find("one")[0].text = long
    picture.step({"say": "x", "set": {"one": {"text": long.replace("one", "two")}}})
    assert picture.find("one")[0].words.count("\n") == 3


@pytest.mark.parametrize("bad", [
    {"say": "x", "set": {"nobody": {"color": "red"}}},
    {"say": "x", "set": {"two": {"color": "javascript:1"}}},
    {"say": "x", "set": {"two": {"at": {"of": "nobody", "side": "left"}}}},
    {"say": "x", "set": {"two": {"at": {"axes": [1e9, 0]}}}},
    {"say": "x", "set": {"two": {"opacity": "much"}}},
    {"say": "x", "set": {"two": {"scale": float("nan")}}},
    {"say": "x", "set": {"two": {"onclick": "x"}}},
    {"say": "x", "set": {"two": {"text": "y" * 500}}},
    {"say": "x" * 999, "set": {"two": {"color": "red"}}},
    {"say": "x", "add": {"two": {"kind": "text", "text": "again", "at": {"of": "a", "side": "left"}}}},
    {"say": "x", "add": {"new": {"kind": "script", "text": "x", "at": {"of": "a", "side": "left"}}}},
    {"say": "x", "add": {"new": {"kind": "copy", "of": "new"}}},
    {"say": "x", "run": "ls"},
    {"say": 5},
    [],
    None,
])
def test_one_wrong_step_shows_nothing(bad):
    """A half right picture would be a wrong picture.

    @relation(R-ASK-9, scope=function)
    """
    with pytest.raises((Refused, ValueError)):
        build_change(block(GOOD, bad), bundle(), 3)
    assert read_change(block(GOOD, bad), bundle(), 3) is None


@pytest.mark.parametrize("bad", [
    "", "{", "[]", "5", '{"steps": []}', '{"steps": {}}', "[" * 100_000, block(*[GOOD] * 50),
])
def test_a_broken_block_shows_nothing(bad):
    """@relation(R-ASK-9, scope=function)"""
    assert read_change(bad, bundle(), 3) is None


def test_a_broken_bundle_shows_nothing():
    """@relation(R-ASK-9, scope=function)"""
    for part in ({"paths": []}, {"leaves": LEAVES[:2]}, {"names": []}, {"names": [{"two": [99]}]}):
        assert read_change(block(GOOD), bundle({**SCENE, **part}), 3) is None
    evil = copy.deepcopy(SCENE)
    evil["leaves"][0]["pieces"][0][1][0] = "url(https://evil.example/x)"
    assert read_change(block(GOOD), bundle(evil), 3) is None
    assert read_change(block(GOOD), SimpleNamespace(duration=10, picture=lambda t: None), 3) is None
