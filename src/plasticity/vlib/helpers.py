"""Text, boxes and other small drawing helpers."""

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
