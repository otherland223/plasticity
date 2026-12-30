import json

import pytest

from plasticity.script_log import absolute_rows, latest_rows
from plasticity.tools.asr_check import diffs, norm
from plasticity.tools.set_say import SayEditor
from plasticity.vlib.spoken import speakable
from plasticity.vlib.tts import tts


def row(scene, t, spoken="x"):
    return {"scene": scene, "t": t, "caption": None, "spoken": spoken, "dur": 1.0, "audio": "a.wav"}


def test_speakable():
    assert speakable("An LLM is\n3× faster") == "An L L M is 3 times faster"


def test_latest_rows_keeps_the_last_render_of_each_scene(tmp_path):
    log = tmp_path / "script.jsonl"
    rows = [row("S02", 0, "old"), row("S02", 5, "old"), row("S01", 0), row("S02", 0, "older"), row("S02", 0.5, "older"),
            row("S02", 0, "new")]
    log.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert [(r["scene"], r["spoken"]) for r in latest_rows(log)] == [("S01", "x"), ("S02", "new")]


def test_absolute_rows():
    """@relation(R-VID-1, scope=function)"""
    chapters = [{"scene": "S01", "start": 0.0, "duration": 10.0}, {"scene": "S02", "start": 10.0, "duration": 5.0}]
    rows = absolute_rows([row("S01", 1), row("S02", 2.5), row("S99_removed", 0)], chapters)
    assert [r["t_abs"] for r in rows] == [1.0, 12.5]


def test_stub_voice_is_cached_and_longer_for_longer_text(tmp_path, monkeypatch):
    """@relation(R-VID-2, scope=function)"""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PLASTICITY_TTS", "stub")
    path, short = tts("one two three")
    assert tts("one two three") == (path, short)
    assert tts("one two three four five six")[1] > short
    assert len(list((tmp_path / "audio").iterdir())) == 2


def test_unknown_voice_backend(monkeypatch):
    monkeypatch.setenv("PLASTICITY_TTS", "nope")
    with pytest.raises(ValueError, match="nope"):
        tts("x")


def test_asr_diff_ignores_spelling_but_not_words():
    """@relation(R-VID-3, scope=function)"""
    assert diffs(norm("22 PRs in the allowlist"), norm("twenty two P Rs in the allow list")) == []
    assert diffs(norm("the left half"), norm("the last half")) == [("left", "last")]


def test_say_editor(tmp_path):
    f = tmp_path / "video.py"
    f.write_text('class S:\n    def construct(self):\n        self.say("Old line\\n"\n                 "two")\n')
    ed = SayEditor(f)
    ed.set("Old line", "New", spoken="new")
    ed.save()
    assert 'self.say(\'New\',\n                 spoken=\'new\')' in f.read_text()
    with pytest.raises(ValueError):
        ed.set("missing", "x")
