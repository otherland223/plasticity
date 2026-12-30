"""Where the named objects of a scene are on screen, and when.

Before and after every animation the scene base class takes a snapshot of the objects held in the variables of
`construct()`. A box is listed only for the time in which it does not change: while an object moves
or fades in, it has no box, so nobody can point at a place where it is not.

@relation(R-BUN-2, scope=file)
"""

import sys

from manim import DR, UL, Group, MathTex, Mobject, Text, VGroup
from manim.mobject.text.tex_mobject import SingleStringMathTex

MAX_CHILDREN = 60
MAX_TEXT = 80


def text_of(mob):
    """The words and formulas drawn inside an object."""
    if isinstance(mob, Text):
        return mob.original_text
    if isinstance(mob, (MathTex, SingleStringMathTex)):
        return mob.tex_string
    return " ".join(filter(None, (text_of(m) for m in mob.submobjects)))


def construct_locals(scene):
    """The variables of the running construct(), found by walking up the call stack."""
    frame = sys._getframe(1)
    while frame:
        if frame.f_code.co_name == "construct" and frame.f_locals.get("self") is scene:
            return dict(frame.f_locals)
        frame = frame.f_back
    return {}


def named_objects(scene):
    """{name: object}. A row of alike objects also gives its members: cards, cards[0], cards[1], ..."""
    found = {k: v for k, v in construct_locals(scene).items() if isinstance(v, Mobject) and not k.startswith("_")}
    # a loop variable that points into another variable would be a second, changing name for the same thing
    inside = {id(m) for v in found.values() for m in v.get_family()[1:]}
    found = {k: v for k, v in found.items() if id(v) not in inside}
    if getattr(scene, "title", None) is not None:
        found.setdefault("title", scene.title)
    named = {}
    for name, mob in found.items():
        named[name] = mob
        kids = mob.submobjects
        if type(mob) in (VGroup, Group) and 2 <= len(kids) <= MAX_CHILDREN and len({type(k) for k in kids}) == 1:
            named.update({f"{name}[{i}]": k for i, k in enumerate(kids)})
    named.update(scene.anchored)
    return named


class AnchorLog:
    def __init__(self):
        self.done = []
        self.open = {}  # name -> anchor whose box has not changed since t0

    def snapshot(self, scene):
        now = round(scene.renderer.time, 3)
        seen = {}
        shown = {id(m) for m in scene.get_mobject_family_members()}
        for name, mob in named_objects(scene).items():
            box = self.box(scene.camera, mob, shown)
            if box:
                seen[name] = (box, text_of(mob)[:MAX_TEXT])
        for name, a in list(self.open.items()):
            if name in seen and (a["box"], a["text"]) == seen[name]:
                a["t1"] = now
                del seen[name]
            else:
                self.close(name)
        for name, (box, text) in seen.items():
            self.open[name] = {"name": name, "text": text, "t0": now, "t1": now, "box": box}

    def close(self, name):
        a = self.open.pop(name)
        if a["t1"] > a["t0"]:
            self.done.append(a)

    def finish(self):
        for name in list(self.open):
            self.close(name)
        return sorted(self.done, key=lambda a: (a["t0"], a["name"]))

    @staticmethod
    def box(camera, mob, shown):
        """[left, top, right, bottom] as fractions of the frame, or None if the object is not visible."""
        parts = [m for m in mob.get_family() if id(m) in shown and m.has_points()
                 and (m.get_fill_opacity() > 0 or m.get_stroke_opacity() > 0)]
        if not parts:
            return None
        cx, cy = camera.frame_center[:2]
        w, h = camera.frame_width, camera.frame_height
        lo = [p.get_corner(UL) for p in parts]
        hi = [p.get_corner(DR) for p in parts]
        box = [min(p[0] for p in lo) - cx, cy - max(p[1] for p in lo),
               max(p[0] for p in hi) - cx, cy - min(p[1] for p in hi)]
        box = [round(float(min(1, max(0, v / s + 0.5))), 4) for v, s in zip(box, (w, h, w, h))]
        return box if box[2] > box[0] and box[3] > box[1] else None
