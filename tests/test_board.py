"""The board: which moments and notes come out for good, broken and hostile input."""

import json
import math
import random
from types import SimpleNamespace

import pytest

from plasticity.player.board import APART, MAX_CLIP, MAX_NOTE, read_board

CARDS = [{"name": f"c{i}", "text": "", "t0": 5.0, "t1": 20.0, "box": [0.1 + 0.1 * i, 0.4, 0.18 + 0.1 * i, 0.5]}
         for i in range(8)]
LATE = {"name": "late", "text": "", "t0": 30.0, "t1": 40.0, "box": [0.2, 0.2, 0.4, 0.3]}


class Video(SimpleNamespace):
    duration, anchors = 60.0, [*CARDS, LATE]

    def visible(self, t):
        return [a for a in self.anchors if a["t0"] <= t <= a["t1"]]


def board(*pictures, now=10.0):
    return read_board(json.dumps(pictures), Video(), now)


def test_moment_with_clip_drawing_and_notes():
    """@relation(R-ASK-8, scope=function)"""
    (p,) = board({"at": 12, "from": 6, "caption": " The  first look ", "shapes": [{"shape": "circle", "anchor": "c2"}],
                  "notes": [{"anchor": "c3", "text": "Why"}, {"anchor": "gone", "text": "x"}, {"anchor": "c1"}]})
    assert (p["at"], p["from"], p["caption"]) == (12, 6, "The first look")
    assert [s["shape"] for s in p["shapes"]] == ["circle"]
    assert [(n["text"], n["box"]) for n in p["notes"]] == [("Why", [0.4, 0.4, 0.48, 0.5])]


def test_without_a_time_it_is_the_paused_moment():
    (p,) = board({"notes": [{"box": [0.1, 0.1, 0.2, 0.2], "text": "here"}]}, now=17.5)
    assert p["at"] == 17.5 and len(p["notes"]) == 1 and "from" not in p


def test_places_are_not_guessed_in_a_picture_the_model_did_not_see():
    (p,) = board({"at": 35, "shapes": [{"shape": "box", "box": [0, 0, 0.5, 0.5]}],
                  "notes": [{"box": [0.1, 0.1, 0.2, 0.2], "text": "guess"}, {"anchor": "late", "text": "known"}]})
    assert p["shapes"] == [] and [n["text"] for n in p["notes"]] == ["known"]


@pytest.mark.parametrize("at, moved", [(28.0, 30.1), (42.0, 39.9), (33.0, 33.0), (24.0, 24.0)])
def test_moment_moves_a_little_to_where_its_object_is(at, moved):
    (p,) = board({"at": at, "notes": [{"anchor": "late", "text": "x"}]})
    assert p["at"] == pytest.approx(moved)
    assert bool(p["notes"]) == (moved != 24.0)  # too far away: the note is left out, the moment stays


def test_two_moments_stand_still():
    pictures = board({"at": 6, "from": 5}, {"at": 35, "from": 31}, {"at": 50})
    assert [p["at"] for p in pictures] == [6, 35] and not any("from" in p for p in pictures)


def test_long_clips_and_texts_are_cut():
    (p,) = board({"at": 50, "from": 1, "caption": "x " * 100, "notes": []})
    assert p["at"] - p["from"] == MAX_CLIP and len(p["caption"]) <= 80
    (p,) = board({"at": 10, "notes": [{"anchor": "c1", "text": "long " * 50}]})
    assert len(p["notes"][0]["text"]) <= MAX_NOTE and p["notes"][0]["text"].endswith("…")


def test_lines_keep_apart_and_avoid_the_neighbours():
    (p,) = board({"at": 10, "notes": [{"anchor": n, "text": n} for n in ("c0", "c1", "c5")]})
    lanes = [n["lane"] for n in p["notes"]]
    assert all(abs(a - b) >= APART - 1e-6 for i, a in enumerate(lanes) for b in lanes[:i])
    assert all(not 0.4 <= lane <= 0.5 for lane in lanes)  # not through the other cards in the row


def test_notes_below_two_pictures_go_to_their_side():
    one = {"at": 10, "notes": [{"anchor": n, "text": n} for n in ("c6", "c1")]}
    a, b = board(one, {"at": 10, "notes": [{"anchor": "c6", "text": "x"}]})
    assert [(n["text"], n["side"]) for n in a["notes"]] == [("c1", "left"), ("c6", "right")]
    assert b["notes"][0]["side"] == "right" and not 0.4 <= b["notes"][0]["lane"] <= 0.5


@pytest.mark.parametrize("block", [
    "", "x", "[", "null", "7", "[1, null, []]", '[{"at": -1}]', '[{"at": 61}]', '[{"at": "5"}]', '[{"at": true}]',
    '[{"at": NaN}]', '[{"at": 1e999}]', "[" * 100_000, " " * 30_000 + "[]"])
def test_broken_blocks_show_nothing(block):
    """@relation(R-ASK-8, scope=function)"""
    assert read_board(block, Video(), 10.0) == []


def test_anything_gives_only_checked_values():
    rng, shown = random.Random(3), 0

    def odd():
        return rng.choice([None, True, -1, 0, 10, 12.5, 35, 1e9, "c1", "late", "x" * 200, [], {}, ["c1", "c2"],
                           [0.1, 0.1, 0.3, 0.3], [0.5, 2, -1, "a"], "arrow", "box", "<b>x</b>"])

    def thing():
        keys = rng.sample(["shape", "anchor", "box", "text", "from", "onclick"], rng.randrange(1, 5))
        return {k: odd() for k in keys}

    for _ in range(3000):
        picture = {k: rng.choice([odd, lambda: [thing() for _ in range(rng.randrange(6))]])()
                   for k in rng.sample(["at", "from", "caption", "shapes", "notes"], rng.randrange(1, 6))}
        for p in board(*[picture] * rng.randrange(1, 4), now=rng.uniform(0, 60)):
            shown += 1
            assert set(p) <= {"at", "from", "caption", "shapes", "notes"} and 0 <= p.get("from", 0) <= p["at"] <= 60
            for n in p["notes"]:
                assert set(n) - {"side"} == {"text", "box", "lane"}
                assert all(math.isfinite(v) and 0 <= v <= 1 for v in n["box"])
    assert shown > 800
