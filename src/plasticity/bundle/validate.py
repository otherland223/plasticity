"""Check a bundle: its schema, its files, and that the times and places in it fit the video.

@relation(R-BUN-3, scope=file)
"""

import json
import re
import tempfile
from importlib.resources import files as package_files
from pathlib import Path

from jsonschema import Draft202012Validator

from ..render.media import grab_frame, streams
from .build import KEYFRAME_WIDTH, sha256
from .phash import distance

TOLERANCE = 0.1  # seconds
MAX_HASH_DISTANCE = 6  # of 64 bits; two JPEG copies of one frame differ in 0 to 2
TEXT_FILES = {".md", ".json", ".jsonl", ".vtt", ".py", ".html", ".css", ".js", ".txt", ".svg"}
PRIVATE_PATH = re.compile(r"(?<![\w.])(/home/|/Users/|/root/|[A-Za-z]:\\Users\\)[\w.-]+")
CUE = re.compile(r"^(\d\d):(\d\d):(\d\d\.\d{3}) --> (\d\d):(\d\d):(\d\d\.\d{3})$", re.M)


def _schema(part=None):
    schema = json.loads((package_files("plasticity.bundle") / "schema.json").read_text(encoding="utf-8"))
    if part:
        return {"$defs": schema["$defs"], "$ref": f"#/$defs/{part}"}
    return schema


def _check(data, where, part=None):
    errors = Draft202012Validator(_schema(part)).iter_errors(data)
    return [f"{where}: {'/'.join(map(str, e.absolute_path)) or 'top level'}: {e.message[:200]}" for e in errors]


def validate_bundle(root):
    """Returns the list of errors; an empty list means that the bundle is valid."""
    root = Path(root)
    try:
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return [f"manifest.json: {e}"]
    errors = _check(manifest, "manifest.json")
    if errors:
        return errors  # the checks below rely on the shape
    errors = _check_files(root, manifest)
    if errors:
        return errors  # and on the files being there
    try:
        return _check_content(root, manifest)
    except (ValueError, KeyError, TypeError, ArithmeticError, RuntimeError) as e:
        return [f"unreadable content: {type(e).__name__}: {e}"]


def _check_files(root, m):
    errors = []
    listed = m["files"]
    named = [m["video"]["path"], m["narration"], m["captions"], m["anchors"], m["prompt_prefix"],
             *m["context"].values(), *(c["keyframe"]["path"] for c in m["chapters"])]
    if "shapes" in m:
        named.append(m["shapes"])
    errors += [f"{f}: named in the manifest but not in its file list" for f in named if f not in listed]
    present = set()
    for p in root.rglob("*"):
        rel = p.relative_to(root).as_posix()
        if p.is_symlink():
            errors.append(f"{rel}: is a symbolic link")
        elif p.is_file() and rel != "manifest.json":
            present.add(rel)
    errors += [f"{f}: missing" for f in sorted(set(listed) - present)]
    errors += [f"{f}: not in the file list" for f in sorted(present - set(listed))]
    for f in sorted(present & set(listed)):
        if sha256(root / f) != listed[f]:
            errors.append(f"{f}: content does not match its SHA-256")
    for f in ["manifest.json", *sorted(present)]:
        if Path(f).suffix in TEXT_FILES:
            for n, line in enumerate((root / f).read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                hit = PRIVATE_PATH.search(line)
                if hit:
                    errors.append(f"{f}:{n}: contains a private path ({hit[0]})")
    return errors


def _loose_ends(s):
    """Numbers in the shapes of a scene that point to nothing."""
    ok = (all(i < len(s["paths"]) for leaf in s["leaves"] for outlines, _ in leaf["pieces"] for i in outlines)
          and all(i < len(s["leaves"]) for a in s["states"] for i in a["leaves"])
          and all(a["names"] < len(s["names"]) for a in s["states"])
          and all(i < len(a["leaves"]) for a in s["states"] for at in s["names"][a["names"]].values() for i in at))
    return [] if ok else ["a number points to nothing"]


def _check_content(root, m):
    errors = []
    length = m["video"]["duration"]
    video = root / m["video"]["path"]
    found = streams(video)
    if set(found) != {"video", "audio"}:
        return [f"{m['video']['path']}: needs one picture and one sound stream, has {sorted(found)}"]
    for kind, s in found.items():
        if abs(float(s["duration"]) - length) > TOLERANCE:
            errors.append(f"{kind} is {float(s['duration']):.2f} s long, the manifest says {length:.2f} s")
    if (found["video"]["width"], found["video"]["height"]) != (m["video"]["width"], m["video"]["height"]):
        errors.append("the size of the picture differs from the manifest")

    chapters, end = {}, 0.0
    for c in m["chapters"]:
        if c["scene"] in chapters:
            errors.append(f"chapter {c['scene']}: listed twice")
        chapters[c["scene"]] = (c["start"], c["start"] + c["duration"])
        if abs(c["start"] - end) > TOLERANCE:
            errors.append(f"chapter {c['scene']}: starts at {c['start']} s, the one before ends at {end:.3f} s")
        if not c["start"] <= c["keyframe"]["t"] <= c["start"] + c["duration"]:
            errors.append(f"chapter {c['scene']}: its keyframe is outside the chapter")
        end = c["start"] + c["duration"]
    if abs(end - length) > TOLERANCE:
        errors.append(f"the chapters end at {end:.2f} s, the video at {length:.2f} s")

    def inside(scene, t0, t1):
        return scene in chapters and chapters[scene][0] - 0.01 <= t0 <= t1 <= chapters[scene][1] + 0.01

    rows, before = [], -1.0
    for n, line in enumerate((root / m["narration"]).read_text(encoding="utf-8").splitlines(), 1):
        row = json.loads(line)
        bad = _check(row, f"{m['narration']}:{n}", "narration_row")
        errors += bad
        if bad:
            continue
        rows.append(row)
        if row["t_abs"] <= before:
            errors.append(f"{m['narration']}:{n}: t_abs does not increase")
        if not inside(row["scene"], row["t_abs"], row["t_abs"] + row["dur"]):
            errors.append(f"{m['narration']}:{n}: is outside its chapter {row['scene']}")
        before = row["t_abs"]

    times = [s["t"] for s in m.get("journey", {}).get("stops", [])]
    if any(b <= a for a, b in zip(times, times[1:])) or (times and times[-1] > length):
        errors.append("journey: its stops must be in order and inside the video")
    if any(s["band"][0] >= s["band"][1] for s in m.get("journey", {}).get("stops", [])):
        errors.append("journey: the lower edge of a band must be below the upper one")

    captions = (root / m["captions"]).read_text(encoding="utf-8")
    cues = [int(h) * 3600 + int(mi) * 60 + float(s) for h, mi, s, *_ in CUE.findall(captions)]
    if not captions.startswith("WEBVTT") or len(cues) != len(rows) or \
            any(abs(c - r["t_abs"]) > 0.01 for c, r in zip(cues, rows)):
        errors.append(f"{m['captions']}: does not match the narration")

    anchors = json.loads((root / m["anchors"]).read_text(encoding="utf-8"))
    for i, a in enumerate(anchors):
        bad = _check(a, f"{m['anchors']}[{i}]", "anchor")
        errors += bad
        if not bad and not (a["box"][0] < a["box"][2] and a["box"][1] < a["box"][3]):
            errors.append(f"{m['anchors']}[{i}]: {a['name']} has an empty box")
        if not bad and not (a["t0"] < a["t1"] and inside(a["scene"], a["t0"], a["t1"])):
            errors.append(f"{m['anchors']}[{i}]: {a['name']} is outside its chapter {a['scene']}")

    if "shapes" in m:
        for scene, s in json.loads((root / m["shapes"]).read_text(encoding="utf-8")).items():
            bad = _check(s, f"{m['shapes']}: {scene}", "scene_shapes") or _loose_ends(s)
            errors += [b if b.startswith(m["shapes"]) else f"{m['shapes']}: {scene}: {b}" for b in bad]
            if not bad and not all(inside(scene, a["t0"], a["t1"]) for a in s["states"]):
                errors.append(f"{m['shapes']}: {scene}: a state is outside the chapter")

    if "sources" in m["context"]:
        sources = json.loads((root / m["context"]["sources"]).read_text(encoding="utf-8"))
        for i, s in enumerate(sources):
            errors += _check(s, f"{m['context']['sources']}[{i}]", "source")

    with tempfile.TemporaryDirectory() as tmp:
        for c in m["chapters"]:
            still = Path(tmp) / "still.jpg"
            grab_frame(video, c["keyframe"]["t"], still, KEYFRAME_WIDTH)
            d = distance(root / c["keyframe"]["path"], still)
            if d > MAX_HASH_DISTANCE:
                errors.append(f"{c['keyframe']['path']}: is not the frame at {c['keyframe']['t']} s ({d} of 64 bits)")
    return errors
