"""The scene base class: captions, voiceover and the stage header."""

import json
import os
from pathlib import Path

from manim import *  # noqa: F403

from .anchors import AnchorLog
from .helpers import BG, T, fit, pipeline_strip
from .settings import settings
from .shapes import ShapeLog
from .spoken import speakable
from .tts import engine, tts

SCRIPT_LOG = "script.jsonl"  # in the project directory, which is the working directory of a render
SCENE_INFO = Path("build") / "scenes"  # one file per scene: chapter title, voice, anchors and shapes


class Base(Scene):
    stage = None

    def setup(self):
        self.camera.background_color = BG
        self.cap = None
        self.cap_until = 0.0
        self.voice_from, self.voice_length = 0.0, 0.0
        self.anchored = {}
        self.anchor_log, self.shape_log = AnchorLog(), ShapeLog()

    def play(self, *args, **kwargs):
        self.snapshot()  # also before, for objects that were added or changed without animation
        super().play(*args, **kwargs)
        self.snapshot()

    def snapshot(self):
        self.anchor_log.snapshot(self)
        self.shape_log.snapshot(self)

    def anchor(self, name, mob):
        """Give an object a name of your own for the player. Variables of construct() have one already."""
        self.anchored[name] = mob

    def tear_down(self):
        super().tear_down()
        info = {"title": settings.stages_long[self.stage] if self.stage is not None else None,
                "voice": {"engine": engine(), "name": settings.voice, "speed": settings.speed},
                "anchors": self.anchor_log.finish(), "shapes": self.shape_log.finish()}
        SCENE_INFO.mkdir(parents=True, exist_ok=True)
        (SCENE_INFO / f"{type(self).__name__}.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")

    def now(self):
        return self.renderer.time

    def voice(self, text):
        """Start narration now; later say()/voice() calls wait until it has finished."""
        self.flush()
        path, dur = tts(speakable(text))
        self.add_sound(path)
        self.log_line(None, text, dur, path)
        self.cap_until = self.now() + dur + settings.hold

    def log_line(self, caption, spoken, dur, audio):
        """One row of script.jsonl. `t` is relative to the scene; the stitcher adds the absolute time."""
        row = {"scene": type(self).__name__, "t": round(self.now(), 3), "caption": caption,
               "spoken": speakable(spoken), "dur": round(dur, 3), "audio": os.path.relpath(audio)}
        with open(SCRIPT_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def say(self, s, extra=0.0, spoken=None):
        """Swap the caption and narrate it, after the previous narration has finished."""
        self.flush()
        path, dur = tts(speakable(spoken or s))
        self.voice_from, self.voice_length = self.now(), dur
        self.add_sound(path)
        self.log_line(s, spoken or s, dur, path)
        new = fit(T(s, 26, GREY_A, line_spacing=0.9), 12.8).to_edge(DOWN, buff=0.3)
        if self.cap is not None:  # sequential, so two captions never overlap on screen
            self.play(FadeOut(self.cap, shift=0.12 * UP), run_time=0.25)
        self.cap = new  # known before it appears, so that it is not taken for a part of the picture
        self.play(FadeIn(new, shift=0.12 * UP), run_time=0.35)
        self.cap_until = self.now() + dur + settings.hold + extra

    def wait_until_said(self, share):
        """Wait until this share of the current line was spoken, so that the picture does not run ahead of the voice."""
        rem = self.voice_from + share * self.voice_length - self.now()
        if rem > 1 / config.frame_rate:  # noqa: F405
            self.wait(rem)

    def flush(self):
        rem = self.cap_until - self.now()
        if rem > 0:
            self.wait(rem)

    def header(self):
        i = self.stage
        num = T(f"STAGE {i + 1}", 20, YELLOW)
        name = T(settings.stages_long[i], 38)
        title = VGroup(num, name).arrange(RIGHT, buff=0.35, aligned_edge=DOWN)
        self.title = title
        if not settings.strip:  # as long as with the strip, so the times in the video stay the same
            title.to_edge(UP, buff=0.55)
            self.play(FadeIn(num), Write(name), run_time=1.8)
            return
        old = pipeline_strip(i - 1 if i > 0 else None).to_edge(UP, buff=0.3)
        new = pipeline_strip(i).to_edge(UP, buff=0.3)
        title.next_to(new, DOWN, buff=0.32).set_x(0)  # the strip of a single stage is only a dot at the left
        self.play(FadeIn(old, shift=0.2 * DOWN), run_time=0.6)
        self.play(Transform(old, new), FadeIn(num), Write(name), run_time=1.2)
        self.strip = old

    def end(self):
        self.flush()
        self.play(*[FadeOut(m) for m in self.mobjects], run_time=0.8)
        self.cap = None
