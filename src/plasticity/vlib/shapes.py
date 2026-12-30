"""The picture of every calm moment as shapes, so that an answer can move and change the things in it.

A snapshot is a list of leaves in drawing order. A leaf is a text, a line, or one piece of another shape. Names point to
leaves: a group has all the leaves inside it. Outlines are stored once, relative to the middle of their leaf, in
thousandths of a unit, with y pointing down as in SVG. Pictures from files and scenes in 3D have no outlines: such a
moment is left out.

@relation(R-BUN-6, scope=file)
"""

import json

import numpy as np
from manim import Axes, Group, ImageMobject, Line, MathTex, Text, ThreeDScene, VGroup
from manim.mobject.text.tex_mobject import SingleStringMathTex

from .anchors import named_objects, text_of

FINE = 1000  # steps in one unit
MAX_NAMED = 40  # members of a group that get names of their own
DEEP = 3  # levels of groups in groups that get names


def outline(points, middle):
    """The SVG path of cubic curves, with short relative numbers."""
    p = np.rint((points[:, :2] - middle) * FINE).astype(int) * [1, -1]
    out, at, start = [], None, None
    for a, b, c, d in p[:len(p) // 4 * 4].reshape(-1, 4, 2):
        if at is None or abs(a - at).max() > 1:
            if at is not None and abs(at - start).max() <= 1:
                out.append("z")
            out.append(f"M{a[0]} {a[1]}")
            at = start = a
        b, c, d = b - at, c - at, d - at
        # both handles on the straight way to the end: a line
        if abs(b[0] * d[1] - b[1] * d[0]) + abs(c[0] * d[1] - c[1] * d[0]) <= 2 * (abs(d).sum() + 1):
            out.append(f"l{d[0]} {d[1]}")
        else:
            out.append(f"c{b[0]} {b[1]} {c[0]} {c[1]} {d[0]} {d[1]}")
        at = at + d
    if at is not None and abs(at - start).max() <= 1:
        out.append("z")
    return "".join(out)


def style(mob):
    fill, stroke = float(mob.get_fill_opacity()), float(mob.get_stroke_opacity())
    width = float(mob.get_stroke_width())
    return [mob.get_fill_color().to_hex().lower() if fill > 0 else "", round(fill, 3),
            mob.get_stroke_color().to_hex().lower() if stroke > 0 and width > 0 else "",
            round(stroke, 3) if width > 0 else 0, round(width * 0.01, 4)]


def is_text(mob):
    return isinstance(mob, (Text, SingleStringMathTex)) and not (isinstance(mob, MathTex) and len(mob.submobjects) > 1)


def names_of(scene):
    """{name: object}, also for the members of groups and for the parts of a formula."""
    found = {}

    def add(name, mob, level):
        found.setdefault(name, mob)
        kids = mob.submobjects
        grouped = type(mob) in (VGroup, Group) or isinstance(mob, MathTex)
        if grouped and level < DEEP and 2 <= len(kids) <= MAX_NAMED:
            for i, k in enumerate(kids):
                add(f"{name}[{i}]", k, level + 1)

    for name, mob in named_objects(scene).items():
        add(name, mob, name.count("["))
    return found


class Table:
    """Equal things are stored once."""

    def __init__(self):
        self.rows, self.index = [], {}

    def put(self, row):
        key = json.dumps(row)
        if key not in self.index:
            self.index[key] = len(self.rows)
            self.rows.append(row)
        return self.index[key]


class ShapeLog:
    def __init__(self):
        self.paths, self.leaves, self.names = Table(), Table(), Table()
        self.states, self.cache = [], {}

    def snapshot(self, scene):
        now = round(scene.renderer.time, 3)
        state = self._state(scene)
        last = self.states[-1] if self.states else None
        if last and {k: v for k, v in last.items() if k not in ("t0", "t1")} == state:
            last["t1"] = now
            return
        self.states.append({"t0": now, "t1": now, **(state or {"leaves": None})})

    def finish(self):
        states = [s for s in self.states if s["leaves"] is not None and s["t1"] > s["t0"]]
        return {"paths": self.paths.rows, "leaves": self.leaves.rows, "names": self.names.rows, "states": states}

    def _state(self, scene):
        if isinstance(scene, ThreeDScene):
            return None
        said = getattr(scene, "cap", None)  # the words of the narration change with the answer, so they stay out
        silent = {id(m) for m in said.get_family()} if said is not None else set()
        roots = self._roots(scene)
        leaves, place, done = [], {}, set()
        for mob in scene.camera.get_mobjects_to_display(scene.mobjects):
            if isinstance(mob, ImageMobject):
                return None
            if id(mob) in silent or id(mob) in done:
                continue
            root = roots.get(id(mob), mob)
            family = [m for m in root.get_family() if len(m.points)]
            done.update(id(m) for m in root.get_family())
            leaf = self._leaf(root, family)
            if leaf:
                for m in root.get_family():
                    place[id(m)] = len(leaves)
                leaves.append(self.leaves.put(leaf))
        names, axes = {}, {}
        for name, mob in names_of(scene).items():
            inside = sorted({place[id(m)] for m in mob.get_family() if id(m) in place})
            if inside:
                names[name] = inside
                if isinstance(mob, Axes):
                    (x, y), (x1, _), (_, y1) = (mob.c2p(*p)[:2] for p in ((0, 0), (1, 0), (0, 1)))
                    axes[name] = [round(float(v), 4) for v in (x, y, x1 - x, y1 - y)]
        cx, cy = scene.camera.frame_center[:2]
        view = [round(float(v), 3) for v in (cx, cy, scene.camera.frame_width, scene.camera.frame_height)]
        return {"view": view, "leaves": leaves, "names": self.names.put(names), "axes": axes}

    @staticmethod
    def _roots(scene):
        """Texts, and lines with their tips, stay in one piece."""
        roots = {}
        for top in scene.mobjects:
            for m in top.get_family():
                if (is_text(m) or isinstance(m, Line)) and id(m) not in roots:
                    for part in m.get_family():
                        roots[id(part)] = m
        return roots

    def _leaf(self, root, family):
        family = [m for m in family
                  if m.get_fill_opacity() > 0 or (m.get_stroke_opacity() > 0 and m.get_stroke_width() > 0)]
        if not family:
            return None
        low = np.min([m.points[:, :2].min(axis=0) for m in family], axis=0)
        high = np.max([m.points[:, :2].max(axis=0) for m in family], axis=0)
        middle = (low + high) / 2
        pieces = []
        for m in family:
            key = np.rint((m.points[:, :2] - middle) * FINE).astype(np.int32).tobytes()
            if key not in self.cache:
                self.cache[key] = self.paths.put(outline(m.points, middle))
            s = style(m)
            if pieces and pieces[-1][1] == s:
                pieces[-1][0].append(self.cache[key])
            else:
                pieces.append([[self.cache[key]], s])
        leaf = {"kind": "shape", "at": [round(float(v), 3) for v in middle],
                "size": [round(float(v), 3) for v in high - low], "pieces": pieces}
        if is_text(root):
            leaf.update(kind="text", text=text_of(root), font=getattr(root, "font", None) or "math",
                        em=round(float(root.font_size), 2))
        elif isinstance(root, Line) and getattr(root, "path_arc", 0) == 0:
            leaf.update(kind="arrow" if root.has_tip() else "line",
                        ends=[[round(float(v), 3) for v in p[:2]] for p in (root.get_start(), root.get_end())])
        return leaf
