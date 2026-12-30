"""The two-scene example renders, picture and sound match, and absolute times are right."""

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from plasticity.render.media import duration, ffmpeg, streams
from plasticity.render.stitch import join
from plasticity.tools.contact_sheet import contact_sheets
from plasticity.tools.doc_assets import doc_assets

pytestmark = pytest.mark.render


def sound(path, rate=8000):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.float32), rate


def test_picture_and_sound_have_the_same_length(result):
    """@relation(R-VID-1, scope=function)"""
    assert set(streams(result["out"])) == {"video", "audio"}
    assert abs(result["video"] - result["audio"]) <= 0.1
    assert abs(sum(c["duration"] for c in result["chapters"]) - result["video"]) <= 0.1


def test_absolute_times_increase(result):
    """@relation(R-VID-1, scope=function)"""
    lines = (result["out"].parent / "build" / "narration.jsonl").read_text().splitlines()
    rows = [json.loads(line) for line in lines]
    assert len(rows) == 8
    assert {r["scene"] for r in rows} == {"S01_Halving", "S02_Counting"}
    times = [r["t_abs"] for r in rows]
    assert all(b > a for a, b in zip(times, times[1:]))
    # a line starts only after the one before it has been spoken
    assert all(b["t_abs"] >= a["t_abs"] + a["dur"] for a, b in zip(rows, rows[1:]))
    assert rows[-1]["t_abs"] + rows[-1]["dur"] <= result["video"]
    assert not any(Path(r["audio"]).is_absolute() for r in rows)


def test_each_line_is_heard_at_its_absolute_time(result):
    """@relation(R-VID-1, scope=function)"""
    wave, rate = sound(result["out"])
    loud = np.abs(wave) > 0.02
    for r in result["narration"]:
        t = r["t_abs"]
        before = loud[int((t - 0.2) * rate):int((t - 0.05) * rate)]
        after = loud[int((t + 0.05) * rate):int((t + 0.2) * rate)]
        assert before.mean() < 0.05 and after.mean() > 0.5, f"line at {t} s starts at another time"


def test_silent_scene_keeps_later_scenes_aligned(tmp_path):
    """@relation(R-VID-1, scope=function)"""
    clips = []
    for name, tone in (("A", None), ("B", "sine=f=220:d=0.5")):
        clip = tmp_path / f"{name}.mp4"
        audio = ["-f", "lavfi", "-i", tone] if tone else []
        ffmpeg("-f", "lavfi", "-i", "color=black:s=64x64:r=15:d=2", *audio, "-pix_fmt", "yuv420p", clip)
        clips.append(clip)
    out = tmp_path / "out.mp4"
    assert [c["start"] for c in join(clips, out, tmp_path / "work")] == [0.0, 2.0]
    assert abs(duration(out) - duration(out, "audio")) <= 0.1
    wave, rate = sound(out)
    assert abs(np.argmax(np.abs(wave) > 0.02) / rate - 2.0) < 0.05


def test_contact_sheets_and_doc_assets(result, tmp_path):
    assert len(contact_sheets(result["clips"][0].parent, tmp_path / "sheets")) == 1
    chapters = doc_assets(result["out"], result["chapters"], tmp_path / "doc", {"S01_Halving": [0.5]})
    assert chapters[0]["start_mmss"] == "0:00"
    assert len(list((tmp_path / "doc" / "frames").glob("*.jpg"))) == 3
