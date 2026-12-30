"""Binary search.

A small original example in two scenes, also used as the render test.

    plasticity render examples/binary_search/video.py -q l --tts stub
"""

from plasticity.vlib import *

configure(
    stages=["Halving", "Counting"],
    stages_long=["Halve the search", "Count the looks"],
    strip=False,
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

        lines = [  # with the share of the line that is said before the cards go dark: first the reason, then the effect
            ("Look at the middle one. Forty is too small. The list is sorted,\n"
            "so the whole left half is even smaller: all of it is out.", 0.5),
            ("The middle of what is left is sixty-eight.\nToo big, so the right part is out.", 0.65),
            ("Fifty-three is too small. One card is left.", 0.55),
            ("Sixty-one. Found in four looks.\nLooking for forty would have taken only one.", 0),
        ]
        lo, hi = 0, len(NUMBERS) - 1
        counter = None
        for i, (line, reason) in enumerate(lines, 1):
            mid = (lo + hi) // 2
            self.say(line)
            new = T(f"look {i}", 30, YELLOW).move_to(1.1 * DOWN)
            gone = [FadeOut(counter)] if counter else []
            self.play(cards[mid][0].animate.set_stroke(YELLOW, 6), FadeIn(new), *gone, run_time=0.5)
            counter = new
            if NUMBERS[mid] == TARGET:
                self.play(cards[mid][0].animate.set_stroke(GREEN, 6), run_time=0.5)
                break
            self.wait_until_said(reason)
            out = range(lo, mid + 1) if NUMBERS[mid] < TARGET else range(mid, hi + 1)
            self.play(*[cards[k].animate.set_opacity(0.15) for k in out], run_time=0.7)
            lo, hi = (mid + 1, hi) if NUMBERS[mid] < TARGET else (lo, mid - 1)
        self.end()


class S02_Counting(Base):
    stage = 1

    def construct(self):
        self.header()
        self.say("This is binary search: every look removes at least half of what is left,\n"
                 "so fifteen numbers need at most four looks.")
        left = [15, 7, 3, 1]
        bars = VGroup()
        for i, n in enumerate(left):
            bar = Rectangle(width=n * 0.4, height=0.5, stroke_width=0, fill_color=BLUE_C, fill_opacity=0.85)
            bar.move_to([-3.2, 1.5 - 0.8 * i, 0], aligned_edge=LEFT)
            label = T(f"before look {i + 1}", 24, GREY_B).next_to(bar, LEFT, buff=0.25)
            count = T(f"{n} left", 24).next_to(bar, RIGHT, buff=0.25)
            bars.add(VGroup(label, bar, count))
        self.play(FadeIn(bars[0]))
        for prev, row in zip(bars, bars[1:]):
            self.play(TransformFromCopy(prev[1], row[1]), FadeIn(row[0]), FadeIn(row[2]), run_time=0.6)
        self.say("Double the list to thirty: one look leaves at most fifteen.\n"
                 "So a list twice as long costs only one more look.")
        self.play(FadeOut(bars))
        doubling = self.table(["15", "30", "60"], [4, 5, 6]).move_to(0.9 * UP)
        steps = VGroup(*[T("twice as long: + 1 look", 22, TEAL).next_to(row, RIGHT, buff=0.6) for row in doubling[1:]])
        self.play(FadeIn(doubling[0]))
        for row, step in zip(doubling[1:], steps):
            self.play(FadeIn(row, shift=0.2 * DOWN), FadeIn(step), run_time=0.7)
        self.say("A thousand numbers: six looks leave at most fifteen, so ten are enough.\n"
                 "Double a thousand ten times and you pass a million: at most twenty looks.")
        result = self.table(["1,000", "1,000,000"], [10, 20]).move_to(1.4 * DOWN)
        result.shift((doubling[0][1].get_left()[0] - result[0][1].get_left()[0]) * RIGHT)  # the columns line up
        result[1].set_color(YELLOW)
        reasons = VGroup(*[T(text, 22, TEAL).next_to(row, RIGHT, buff=0.6)
                           for text, row in zip(["6 looks down to 15, + 4", "10 doublings: + 10 looks"], result)])
        self.play(FadeIn(result[0], shift=0.2 * DOWN), FadeIn(reasons[0]))
        self.wait_until_said(0.5)
        self.play(FadeIn(result[1], shift=0.2 * DOWN), FadeIn(reasons[1]))
        self.end()

    def table(self, numbers, looks):
        rows = VGroup()
        for i, (n, k) in enumerate(zip(numbers, looks)):
            left = T(f"{n} numbers", 28)
            left.move_to([-0.3, -0.6 * i, 0], aligned_edge=RIGHT)
            right = T(f"at most {k} looks", 28).move_to([0.3, -0.6 * i, 0], aligned_edge=LEFT)
            rows.add(VGroup(left, right))
        return rows
