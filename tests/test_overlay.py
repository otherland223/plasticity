"""Drawings and speech: what comes out for good, broken and hostile input."""

import json
import math
import random

import pytest

from plasticity.player.overlay import MAX_SHAPES, BlockFilter, place, read_shapes
from plasticity.player.voice import Sentences, spoken

ANCHORS = [{"name": "a", "box": [0.4, 0.4, 0.5, 0.5]}, {"name": "b", "box": [0.6, 0.4, 0.7, 0.5]},
           {"name": "row", "box": [0.1, 0.38, 0.9, 0.52]}, {"name": "corner", "box": [0.0, 0.0, 0.05, 0.05]},
           {"name": "low", "box": [0.95, 0.95, 1.0, 1.0]}, {"name": "all", "box": [0.0, 0.0, 1.0, 1.0]}]


def shapes(*items):
    return place(read_shapes(json.dumps(items)), ANCHORS)


@pytest.mark.parametrize("side", [None, "left", "right", "above", "below"])
@pytest.mark.parametrize("name", [a["name"] for a in ANCHORS])
def test_arrow_ends_inside_its_object(name, side):
    """@relation(R-ASK-2, scope=function)"""
    (arrow,) = shapes({"shape": "arrow", "anchor": name, "text": "here", **({"from": side} if side else {})})
    left, top, right, bottom = next(a["box"] for a in ANCHORS if a["name"] == name)
    assert left < arrow["tip"][0] < right and top < arrow["tip"][1] < bottom
    assert all(0 <= v <= 1 for v in (*arrow["tail"], *arrow["at"]))


def test_group_of_objects():
    (box,) = shapes({"shape": "box", "anchor": ["a", "b", "missing"]})
    assert box["box"][0] < 0.4 and box["box"][2] > 0.7
    assert shapes({"shape": "box", "anchor": ["missing"]}) == []


def test_arrow_comes_from_the_free_side():
    above = {"name": "above", "box": [0.3, 0.2, 0.6, 0.38]}
    (arrow,) = place(read_shapes('[{"shape": "arrow", "anchor": "a"}]'), [*ANCHORS[:3], above])
    assert arrow["tail"][1] > 0.5


@pytest.mark.parametrize("block", [
    "", "x", "[", "null", "7", "[1, null, []]", '[{"shape": "arrow"}]', '[{"shape": "star", "anchor": "a"}]',
    '[{"shape": "box", "anchor": "a", "box": [0, 0, 1, 1]}]', '[{"shape": "box", "box": [0, 0, NaN, 1]}]',
    '[{"shape": "box", "box": [0, 0, 1e999, 1]}]', '[{"shape": "box", "box": [0.5, 0.5, 0.1, 0.9]}]',
    '[{"shape": "box", "box": [0, 0, 1]}]', '[{"shape": "label", "anchor": "a"}]',
    '[{"shape": "box", "anchor": "a", "onclick": "x"}]',
    '[{"shape": "box", "anchor": "a", "text": "' + "x" * 61 + '"}]',
    "[" * 100_000, "[" * 5000, " " * 30_000 + "[]"])
def test_broken_blocks_draw_nothing(block):
    """@relation(R-ASK-2, scope=function)"""
    assert place(read_shapes(block), ANCHORS) == []


def test_number_of_shapes_is_limited():
    assert len(shapes(*[{"shape": "circle", "anchor": "a"}] * 50)) == MAX_SHAPES


def _anything(rng, depth=0):
    """Random JSON made of pieces that look almost right."""
    kinds = ["name", "number", "word", "text", "odd"] + ["list", "shape", "dict"] * (depth < 4)
    kind = rng.choice(kinds)
    if kind == "name":
        return rng.choice([a["name"] for a in ANCHORS] + ["", "missing", "a" * 300])
    if kind == "number":
        return rng.choice([0, 1, -1, 0.5, rng.random(), 1e308, -1e-308, 10**400, 2])
    if kind == "word":
        return rng.choice(["arrow", "circle", "box", "label", "left", "above", "star"])
    if kind == "text":
        letters = [*range(32, 127), 0, 10, 0x202E, 0x1F600, 0xD7FF]
        return "".join(chr(rng.choice(letters)) for _ in range(rng.randrange(80)))
    if kind == "odd":
        return rng.choice([None, True, False, [], {}])
    if kind == "list":
        return [_anything(rng, depth + 1) for _ in range(rng.randrange(6))]
    if kind == "dict":
        return {str(_anything(rng, 9)): _anything(rng, depth + 1) for _ in range(rng.randrange(4))}
    places = [{"anchor": rng.choice(["a", "b", "all", ["a", "low"]])}, {"box": sorted(rng.random() for _ in range(4))}]
    right = {"shape": rng.choice(["arrow", "circle", "box", "label"]), "text": rng.choice(["", "hi", "a b"]),
             **rng.choice(places)}
    for key in ("shape", "anchor", "box", "text", "from", "extra"):
        if rng.random() < 0.12:
            right[key] = _anything(rng, depth + 1)
    return right


def test_random_blocks_never_crash_and_never_draw_outside():
    """@relation(R-ASK-2, scope=function)"""
    rng, drawn = random.Random(1), 0
    for _ in range(4000):
        value = _anything(rng) if rng.random() < 0.3 else [_anything(rng) for _ in range(rng.randrange(1, 15))]
        block = json.dumps(value)
        if rng.random() < 0.2:  # cut or damaged
            i = rng.randrange(len(block) + 1)
            block = block[:i] + rng.choice(["", "}", "]", '"', "\\"]) + block[i + rng.randrange(3):]
        out = place(read_shapes(block), ANCHORS)
        assert len(out) <= MAX_SHAPES
        for s in out:
            drawn += 1
            assert set(s) <= {"shape", "box", "text", "tip", "tail", "at"} and len(s["text"]) <= 60
            for v in (*s["box"], *s.get("tip", []), *s.get("tail", []), *s["at"]):
                assert math.isfinite(v) and 0 <= v <= 1
    assert drawn > 800  # the test reaches the part after the checks


def test_filter_gives_the_same_result_for_any_cut():
    rng = random.Random(2)
    parts = ["Text. ", "```overlay\n[1]\n```", "```python\nx\n```", "``", "`a`", "```over", "\n", "```overlay",
             "```board\n{}\n```", "```b"]
    for _ in range(500):
        text = "".join(rng.choices(parts, k=rng.randrange(1, 7)))
        results = set()
        for size in (1, 2, 5, len(text)):
            f, shown, blocks = BlockFilter(), "", []
            for i in range(0, len(text), size):
                t, b = f.feed(text[i:i + size])
                shown, blocks = shown + t, blocks + b
            results.add((shown + f.end(), tuple(blocks)))
        assert len(results) == 1, text


@pytest.mark.parametrize("text, said", [
    ("**Yes.** It is `61`.", "Yes. It is 61."), ("- one", "one"), ("See [1:05](t=65).", "See 1 minute 5 seconds."),
    ("log₂(8)", "log 2 of(8)"), ("2²⁰ looks", "2 to the power of 20 looks"), ("[a page](https://x.example)", "a page"),
    ("***", ""), ("n ≤ 4", "n is at most 4")])
def test_spoken_form(text, said):
    assert spoken(text) == said


def test_sentences():
    text = "It is 61. That is 3.5 times, e.g. here. Is it? See [0:05. x](t=5) now.\n\n1. First\n2. Second"
    for size in (1, 4, 1000):
        s, out = Sentences(), []
        for i in range(0, len(text), size):
            out += s.feed(text[i:i + size])
        assert out + s.end() == ["It is 61.", "That is 3.5 times, e.g. here.", "Is it?", "See 5 seconds. x now.",
                                 "1. First", "2. Second"]
