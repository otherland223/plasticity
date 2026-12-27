"""Binary search.

A small original example in two scenes, also used as the render test.

    explainer render examples/binary_search/video.py -q l --tts stub
"""

from explainer.vlib import *

configure(
    stages=["Halving", "Counting"],
    stages_long=["Halve the search", "Count the looks"],
)

NUMBERS = [3, 8, 12, 17, 21, 26, 34, 40, 47, 53, 61, 68, 75, 82, 90]
TARGET = 61


class S01_Halving(Base):
    stage = 0

    def construct(self):
        self.header()
        cards = VGroup(*[box(str(n), 0.74, 0.9, BLUE_C, 26) for n in NUMBERS]).arrange(RIGHT, buff=0.1)
        cards.move_to(0.3 * UP)
        goal = T(f"looking for {TARGET}", 30, YELLOW).move_to(1.6 * UP)
        self.say("Fifteen numbers, sorted. We are looking for sixty-one.")
        self.play(LaggedStart(*[FadeIn(c, shift=0.2 * UP) for c in cards], lag_ratio=0.05), FadeIn(goal))

        lines = [
            "Look at the middle one. Forty is too small,\nso the whole left half is out.",
            "The middle of what is left is sixty-eight.\nToo big, so the right part is out.",
            "Fifty-three is too small. One card is left.",
            "Sixty-one. Found in four looks.",
        ]
        lo, hi = 0, len(NUMBERS) - 1
        for line in lines:
            mid = (lo + hi) // 2
            self.say(line)
            self.play(cards[mid][0].animate.set_stroke(YELLOW, 6), run_time=0.5)
            if NUMBERS[mid] == TARGET:
                self.play(cards[mid][0].animate.set_stroke(GREEN, 6), run_time=0.5)
                break
            out = range(lo, mid + 1) if NUMBERS[mid] < TARGET else range(mid, hi + 1)
            self.play(*[cards[i].animate.set_opacity(0.15) for i in out], run_time=0.7)
            lo, hi = (mid + 1, hi) if NUMBERS[mid] < TARGET else (lo, mid - 1)
        self.end()


class S02_Counting(Base):
    stage = 1

    def construct(self):
        self.header()
        self.say("Every look removes at least half of what is left.")
        left = [15, 7, 3, 1]
        bars = VGroup()
        for i, n in enumerate(left):
            bar = Rectangle(width=n * 0.4, height=0.5, stroke_width=0, fill_color=BLUE_C, fill_opacity=0.85)
            bar.move_to([-3.2, 1.5 - 0.8 * i, 0], aligned_edge=LEFT)
            label = T(f"look {i + 1}", 24, GREY_B).move_to([-4.3, bar.get_y(), 0])
            count = T(f"{n} left", 24).next_to(bar, RIGHT, buff=0.25)
            bars.add(VGroup(label, bar, count))
        self.play(FadeIn(bars[0]))
        for prev, row in zip(bars, bars[1:]):
            self.play(TransformFromCopy(prev[1], row[1]), FadeIn(row[0]), FadeIn(row[2]), run_time=0.6)
        self.say("So a list twice as long costs only one more look.\nA million sorted numbers need at most twenty.")
        result = T("1,000,000 numbers: at most 20 looks", 32, YELLOW).move_to(1.9 * DOWN)
        self.play(Write(result))
        self.end()
