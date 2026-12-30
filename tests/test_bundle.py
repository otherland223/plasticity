"""The bundle passes its schema, its keyframes are the right frames, and damage is found."""

import json
import random
import re
import shutil

import numpy as np
import pytest
from PIL import Image

from plasticity.bundle import build_bundle, validate_bundle
from plasticity.bundle.build import _journey, keyframe_offset, sha256
from plasticity.bundle.phash import distance
from plasticity.render.media import grab_frame
from plasticity.render.stitch import render

pytestmark = pytest.mark.render


@pytest.fixture(scope="session")
def bundle(result):
    project = result["out"].parent
    (project / "doc" / "frames").mkdir(parents=True)
    Image.new("RGB", (8, 8)).save(project / "doc" / "frames" / "a.png")
    (project / "doc" / "video.html").write_text(
        '<img src="frames/a.png"><a href="#x">x</a><a href="https://example.org">y</a><a href="../video.mp4">z</a>')
    (project / "review" / "findings_A.json").write_text("[]")  # must stay out
    folder, warnings = build_bundle(project / "video.py")
    return folder, warnings


def manifest(folder):
    return json.loads((folder / "manifest.json").read_text())


def test_valid_and_complete(bundle):
    """@relation(R-BUN-1, scope=function)"""
    folder, warnings = bundle
    assert validate_bundle(folder) == []
    # no warning about the review: the published audit trail of the example belongs to exactly this narration
    assert warnings == ["companion page links to ../video.mp4, which is not in the bundle"]
    assert {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()} == {
        "manifest.json", "video.mp4", "narration.jsonl", "captions.vtt", "anchors.json", "shapes.json",
        "prompt_prefix.md",
        "context/brief.md", "context/scenes.py", "context/script.md", "context/sources.json",
        "context/adjudication.md", "context/review.json",
        "companion/index.html", "companion/frames/a.png", "keyframes/S01_Halving.jpg", "keyframes/S02_Counting.jpg"}
    assert manifest(folder)["title"] == "Binary search"
    assert [c["title"] for c in manifest(folder)["chapters"]] == ["Halve the search", "Count the looks"]


def test_keyframes_match_the_stills_of_each_scene(bundle, result, tmp_path):
    """The keyframe is cut from the joined video at chapter start + x, the still from the scene's own clip at x.

    @relation(R-BUN-1, scope=function)
    """
    folder, _ = bundle
    stills = {}
    for clip, ch in zip(result["clips"], result["chapters"]):
        stills[ch["scene"]] = tmp_path / f"{ch['scene']}.jpg"
        grab_frame(clip, keyframe_offset(ch["duration"]), stills[ch["scene"]], 1280)
    for ch in manifest(folder)["chapters"]:
        for scene, still in stills.items():
            d = distance(folder / ch["keyframe"]["path"], still)
            assert d <= 6 if scene == ch["scene"] else d >= 12, (ch["scene"], scene, d)


def test_building_twice_gives_the_same_bundle(bundle, tmp_path):
    """@relation(R-BUN-5, scope=function)"""
    folder, _ = bundle
    again, _ = build_bundle(folder.parent / "video.py", tmp_path / "again")
    assert manifest(again) == manifest(folder)


def test_anchor_box_is_where_the_object_is(bundle, tmp_path):
    """@relation(R-BUN-2, scope=function)"""
    folder, _ = bundle
    found = [a for a in json.loads((folder / "anchors.json").read_text()) if a["name"] == "cards[10]"]
    assert found[-1]["text"] == "61"
    frame = tmp_path / "f.png"
    grab_frame(folder / "video.mp4", found[-1]["t1"] - 0.2, frame)
    rgb = np.asarray(Image.open(frame).convert("RGB")).astype(int)
    green = (rgb[..., 1] > 130) & (rgb[..., 1] - rgb[..., 2] > 50) & (rgb[..., 1] - rgb[..., 0] > 30)
    ys, xs = np.nonzero(green)  # only the found card has a green border
    h, w = green.shape
    seen = [xs.min() / w, ys.min() / h, (xs.max() + 1) / w, (ys.max() + 1) / h]
    assert np.allclose(seen, found[-1]["box"], atol=0.012)


def test_moving_objects_have_no_box_and_plain_scenes_are_allowed(tmp_path):
    """@relation(R-BUN-2, scope=function)"""
    (tmp_path / "video.py").write_text("""
from plasticity.vlib import *

class S01_Move(Base):
    def construct(self):
        dot = Square(1, fill_opacity=1).shift(3 * LEFT)
        self.add(dot)
        self.anchor("the square", dot)
        self.wait(1)
        self.play(dot.animate.shift(6 * RIGHT), run_time=1)
        self.wait(1)

class S02_PlainScene(Scene):
    def construct(self):
        self.wait(1)
""")
    render(tmp_path / "video.py", quality="l", tts="stub")
    folder, warnings = build_bundle(tmp_path / "video.py")
    assert validate_bundle(folder) == []
    assert "S02_PlainScene has no anchors (its class does not use the Base scene)" in warnings
    assert manifest(folder)["chapters"][1]["title"] == "Plain Scene"
    square = [a for a in json.loads((folder / "anchors.json").read_text()) if a["name"] == "the square"]
    # still from 0 to 1 s on the left, moving, still from 2 to 3 s on the right
    assert [a["t1"] for a in square] == pytest.approx([1, 3], abs=0.1)
    assert square[1]["t0"] == pytest.approx(2, abs=0.1)
    assert square[0]["box"][2] < 0.5 < square[1]["box"][0]


def test_refuses_to_replace_a_folder_that_is_not_a_bundle(bundle, tmp_path):
    (tmp_path / "precious.txt").write_text("x")
    with pytest.raises(RuntimeError, match="not a bundle"):
        build_bundle(bundle[0].parent / "video.py", tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["precious.txt"]


# ---------------------------------------------------------------- damaged bundles

def edit(name, change):
    """Change a text file and its checksum, so that only the content check can find the damage."""
    def damage(folder):
        path = folder / name
        path.write_text(change(path.read_text()))
        if name != "manifest.json":
            m = manifest(folder)
            m["files"][name] = sha256(path)
            (folder / "manifest.json").write_text(json.dumps(m))
    return damage


def edit_json(name, change):
    def apply(text):
        data = json.loads(text)
        change(data)
        return json.dumps(data)
    return edit(name, apply)


def swap_keyframes(folder):
    a, b = folder / "keyframes/S01_Halving.jpg", folder / "keyframes/S02_Counting.jpg"
    shutil.copy(a, b)
    edit_json("manifest.json", lambda m: m["files"].update({"keyframes/S02_Counting.jpg": sha256(b)}))(folder)


DAMAGE = {
    "unknown field": (edit_json("manifest.json", lambda m: m.update(extra=1)), "extra"),
    "wrong schema version": (edit_json("manifest.json", lambda m: m.update(schema="plasticity.bundle/2")), "schema"),
    "absolute path": (edit_json("manifest.json", lambda m: m.update(narration="/etc/passwd")), "narration"),
    "path out of the bundle": (edit_json("manifest.json", lambda m: m.update(captions="../captions.vtt")), "captions"),
    "not json": (edit("manifest.json", lambda s: s[:50]), "manifest.json"),
    "missing file": (lambda f: (f / "captions.vtt").unlink(), "captions.vtt: missing"),
    "stray file": (lambda f: (f / "render.log").write_text("x"), "render.log: not in the file list"),
    "changed file": (lambda f: (f / "captions.vtt").write_text("WEBVTT"), "SHA-256"),
    "symbolic link": (lambda f: (f / "link").symlink_to("/etc/hosts"), "symbolic link"),
    "private path": (edit("context/brief.md", lambda s: s + "see /home/someone/notes"), "brief.md:12"),
    "times go back": (edit("narration.jsonl", lambda s: "\n".join(reversed(s.splitlines()))), "does not increase"),
    "bad narration row": (edit("narration.jsonl", lambda s: s.replace('"spoken"', '"said"')), "spoken"),
    "captions shifted": (edit("captions.vtt", lambda s: re.sub(r"00:00:(\d\d)", "00:01:\\1", s)), "captions.vtt"),
    "box off the frame": (edit_json("anchors.json", lambda a: a[0]["box"].__setitem__(2, 1.5)), "anchors.json[0]"),
    "box in no chapter": (edit_json("anchors.json", lambda a: a[0].update(t1=999)), "outside its chapter"),
    "stops go back": (edit_json("manifest.json", lambda m: m["journey"]["stops"].reverse()), "in order"),
    "stop after the end": (edit_json("manifest.json", lambda m: m["journey"]["stops"][-1].update(t=999)), "in order"),
    "stop too high": (edit_json("manifest.json", lambda m: m["journey"]["stops"][0].update(band=[0, 2])), "journey"),
    "beam upside down": (edit_json("manifest.json", lambda m: m["journey"]["stops"][0].update(band=[1, 0])), "edge of"),
    "gap between chapters": (edit_json("manifest.json", lambda m: m["chapters"][1].update(start=99.0)), "starts at 99"),
    "wrong duration": (edit_json("manifest.json", lambda m: m["video"].update(duration=50)), "50.00"),
    "wrong keyframe": (swap_keyframes, "is not the frame at"),
    "bad source status": (edit_json("context/sources.json", lambda s: s[0].update(status="sure")), "sources.json[0]"),
}


@pytest.mark.parametrize("name", DAMAGE)
def test_damage_is_found(bundle, tmp_path, name):
    """@relation(R-BUN-3, scope=function)"""
    folder = tmp_path / "bundle"
    shutil.copytree(bundle[0], folder)
    damage, message = DAMAGE[name]
    damage(folder)
    errors = validate_bundle(folder)
    assert any(message in e for e in errors), errors


def test_random_manifests_never_crash_the_validator(bundle, tmp_path):
    """@relation(R-BUN-3, scope=function)"""
    folder = tmp_path / "b"
    shutil.copytree(bundle[0], folder)
    good, rng = (folder / "manifest.json").read_text(), random.Random(3)
    odd = [None, True, -1, 1e308, 10**400, "", "../x", "/etc/passwd", "x\0y", [], {}, [[]], {"t": 1}]
    refused = 0
    for _ in range(120):
        node = data = json.loads(good)
        while True:  # walk to a random place and put something else there
            keys = list(node) if isinstance(node, dict) else range(len(node))
            key = rng.choice(keys)
            if isinstance(node[key], (dict, list)) and node[key] and rng.random() < 0.7:
                node = node[key]
                continue
            node[key] = rng.choice([v for v in odd if v != node[key]])
            break
        (folder / "manifest.json").write_text(json.dumps(data))
        refused += bool(validate_bundle(folder))  # must not raise; some changes, like another title, are fine
    assert refused > 100


def test_journey(bundle):
    """@relation(R-PLAY-1, R-PLAY-4, scope=function)"""
    m = json.loads((bundle[0] / "manifest.json").read_text())
    rows = [json.loads(line) for line in (bundle[0] / "narration.jsonl").read_text().splitlines()]
    assert [s["t"] for s in m["journey"]["stops"]] == [r["t_abs"] for r in rows]


@pytest.mark.parametrize("stops", [[9], [0], [2, 1], [1, 1]])
def test_wrong_journey_is_refused(tmp_path, stops):
    """@relation(R-BUN-3, scope=function)"""
    path = tmp_path / "journey.json"
    path.write_text(json.dumps({"stops": [{"line": n, "label": "x", "band": [0, 1]} for n in stops]}))
    with pytest.raises(RuntimeError, match="journey.json"):
        _journey(path, [{"t_abs": i} for i in range(8)])


def test_shapes_of_the_calm_moments(bundle):
    """@relation(R-BUN-6, scope=function)"""
    shapes = json.loads((bundle[0] / "shapes.json").read_text())
    assert set(shapes) == {"S01_Halving", "S02_Counting"}
    s = shapes["S01_Halving"]
    state = next(a for a in s["states"] if a["t0"] <= 13 <= a["t1"])
    (card,) = [i for i in s["names"][state["names"]]["cards[10]"] if s["leaves"][state["leaves"][i]]["kind"] == "text"]
    assert s["leaves"][state["leaves"][card]]["text"] == "61"
    captions = {row["caption"] for row in map(json.loads, (bundle[0] / "narration.jsonl").read_text().splitlines())}
    seen = {leaf.get("text", "") for part in shapes.values() for leaf in part["leaves"]}
    assert not captions & seen and "looking for 61" in seen  # the caption is not a part of the picture


@pytest.mark.parametrize("change", [
    lambda s: s["states"][0]["leaves"].append(9999),
    lambda s: s["leaves"][0]["pieces"][0][1].__setitem__(0, "url(https://evil.example)"),
    lambda s: s["paths"].__setitem__(0, '"><script>'),
    lambda s: s["states"][0].update(t1=500),
])
def test_wrong_shapes_are_found(bundle, tmp_path, change):
    """@relation(R-BUN-6, R-BUN-3, scope=function)"""
    copy = shutil.copytree(bundle[0], tmp_path / "bundle")
    shapes = json.loads((copy / "shapes.json").read_text())
    change(shapes["S01_Halving"])
    (copy / "shapes.json").write_text(json.dumps(shapes))
    m = json.loads((copy / "manifest.json").read_text())
    m["files"]["shapes.json"] = sha256(copy / "shapes.json")
    (copy / "manifest.json").write_text(json.dumps(m))
    errors = validate_bundle(copy)
    assert errors and all("shapes.json" in e for e in errors)
