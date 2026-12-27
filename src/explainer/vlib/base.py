"""The scene base class: captions, voiceover and the stage header."""

import json
import os

from manim import *  # noqa: F403

from .helpers import BG, T, fit, pipeline_strip
from .settings import settings
from .spoken import speakable
from .tts import tts

SCRIPT_LOG = "script.jsonl"  # in the project directory, which is the working directory of a render


class Base(Scene):
    stage = None

    def setup(self):
        self.camera.background_color = BG
        self.cap = None
        self.cap_until = 0.0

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
        self.add_sound(path)
        self.log_line(s, spoken or s, dur, path)
        new = fit(T(s, 26, GREY_A, line_spacing=0.9), 12.8).to_edge(DOWN, buff=0.3)
        if self.cap is not None:  # sequential, so two captions never overlap on screen
            self.play(FadeOut(self.cap, shift=0.12 * UP), run_time=0.25)
        self.play(FadeIn(new, shift=0.12 * UP), run_time=0.35)
        self.cap = new
        self.cap_until = self.now() + dur + settings.hold + extra

    def flush(self):
        rem = self.cap_until - self.now()
        if rem > 0:
            self.wait(rem)

    def header(self):
        i = self.stage
        old = pipeline_strip(i - 1 if i > 0 else None).to_edge(UP, buff=0.3)
        new = pipeline_strip(i).to_edge(UP, buff=0.3)
        num = T(f"STAGE {i + 1}", 20, YELLOW)
        name = T(settings.stages_long[i], 38)
        title = VGroup(num, name).arrange(RIGHT, buff=0.35, aligned_edge=DOWN)
        title.next_to(new, DOWN, buff=0.32)
        self.play(FadeIn(old, shift=0.2 * DOWN), run_time=0.6)
        self.play(Transform(old, new), FadeIn(num), Write(name), run_time=1.2)
        self.strip, self.title = old, title

    def end(self):
        self.flush()
        self.play(*[FadeOut(m) for m in self.mobjects], run_time=0.8)
        self.cap = None
