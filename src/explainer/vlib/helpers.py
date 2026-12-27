"""Text, boxes, tokens, bars and other small drawing helpers."""

import numpy as np
from manim import *  # noqa: F403

from .settings import settings

BG = "#0b0d12"
FONT = "Fira Sans"
MONO = "DejaVu Sans Mono"


def T(s, size=32, color=WHITE, **kw):
    return Text(s, font=FONT, font_size=size, color=color, **kw)


def M(s, size=24, color=WHITE, **kw):
    return Text(s, font=MONO, font_size=size, color=color, **kw)


def fit(m, w):
    if m.width > w:
        m.scale_to_fit_width(w)
    return m


def box(label, w=2.4, h=0.8, color=BLUE_C, size=26, mono=False, text_color=WHITE):
    r = RoundedRectangle(corner_radius=0.12, width=w, height=h, stroke_color=color,
                         fill_color=interpolate_color(ManimColor(BG), ManimColor(color), 0.15), fill_opacity=1)
    t = (M if mono else T)(label, size, text_color)
    fit(t, w - 0.25)
    if t.height > h - 0.15:
        t.scale_to_fit_height(h - 0.15)
    t.move_to(r)
    return VGroup(r, t)


def doc_icon(color=BLUE_C, s=0.3):
    r = Rectangle(width=s * 0.78, height=s, stroke_color=color, stroke_width=1.5,
                  fill_color=color, fill_opacity=0.2)
    lines = VGroup(*[Line(LEFT * s * 0.22, RIGHT * s * 0.22, stroke_width=1, color=color)
                     for _ in range(3)]).arrange(DOWN, buff=s * 0.14).move_to(r)
    return VGroup(r, lines)


def person(color=GREY_A, s=1.0):
    head = Circle(radius=0.16 * s, color=color, fill_opacity=1, stroke_width=0)
    body = RoundedRectangle(corner_radius=0.14 * s, width=0.55 * s, height=0.4 * s,
                            color=color, fill_opacity=1, stroke_width=0)
    body.next_to(head, DOWN, buff=0.05 * s)
    return VGroup(head, body)


def vec_col(vals, cell=0.22):
    g = VGroup()
    for v in vals:
        c = interpolate_color(ManimColor(BLUE_D), ManimColor(RED_D), (v + 1) / 2)
        g.add(Square(cell, stroke_width=0.8, stroke_color=GREY_B, fill_color=c, fill_opacity=0.95))
    return g.arrange(DOWN, buff=0)


def tok_box(s, color=BLUE_C, size=30, h=0.62):
    full = M("H" + s.strip() + "y", size)
    t = VGroup(*full[1:-1])
    r = RoundedRectangle(corner_radius=0.08, width=max(0.5, t.width + 0.28), height=h,
                         stroke_color=color, stroke_width=2, fill_color=color, fill_opacity=0.2)
    full.shift(r.get_center() - full.get_center())
    t.shift((r.get_center()[0] - t.get_center()[0]) * RIGHT)
    return VGroup(r, t)


def tok_row(tokens, colors=None, size=30, buff=0.08):
    colors = colors or [BLUE_C]
    return VGroup(*[tok_box(t, colors[i % len(colors)], size) for i, t in enumerate(tokens)]
                  ).arrange(RIGHT, buff=buff)


def prob_bars(items, maxw=3.6, size=24, color=BLUE_C, hl=None):
    k = maxw / 0.45
    rows = VGroup()
    for i, (w, p) in enumerate(items):
        y = -i * 0.48
        bar = Rectangle(width=max(0.03, p * k), height=0.32, stroke_width=0,
                        fill_color=YELLOW if w == hl else color, fill_opacity=0.85)
        bar.move_to([0, y, 0], aligned_edge=LEFT)
        lab = M(w, size)
        lab.move_to([-0.2 - lab.width / 2, y, 0])
        pct = T(f"{p * 100:.0f}%", size - 4, GREY_B).next_to(bar, RIGHT, buff=0.15)
        rows.add(VGroup(lab, bar, pct))
    return rows


def grow_bars(rows, **kw):
    return LaggedStart(*[AnimationGroup(FadeIn(r[0]), GrowFromEdge(r[1], LEFT), FadeIn(r[2]))
                         for r in rows], lag_ratio=0.15, **kw)


def pipeline_strip(active=None, width=12.4, size=14):
    n = len(settings.stages)
    xs = np.linspace(-width / 2, width / 2, n)
    line = Line([xs[0], 0, 0], [xs[-1], 0, 0], stroke_width=2, color=GREY_D)
    dots, labels = VGroup(), VGroup()
    for i, (x, name) in enumerate(zip(xs, settings.stages)):
        cur = i == active
        done = active is not None and i < active
        col = YELLOW if cur else (BLUE_C if done else GREY_C if active is None else GREY_D)
        d = Dot([x, 0, 0], radius=0.1 if cur else 0.065, color=col)
        lcol = YELLOW if cur else (GREY_B if done or active is None else GREY_D)
        lab = T(name, size, lcol).next_to(d, DOWN, buff=0.12)
        dots.add(d)
        labels.add(lab)
    return VGroup(line, dots, labels)


def att_grid(W, cell=0.5, color=YELLOW):
    """Lower-triangular attention pattern; the masked future (upper triangle) is grey."""
    n = len(W)
    g = VGroup()
    for i in range(n):
        for j in range(n):
            sq = Square(cell, stroke_width=1, stroke_color=GREY_D)
            if j <= i:
                sq.set_fill(color, opacity=0.06 + 0.94 * W[i][j])
            else:
                sq.set_fill(GREY_E, opacity=0.5)
            g.add(sq)
    return g.arrange_in_grid(n, n, buff=0)
