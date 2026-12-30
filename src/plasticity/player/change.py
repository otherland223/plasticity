"""Changing the picture: an answer moves, recolours, adds and removes things in the picture, step by step.

The model writes what is true after each step. This module knows the outlines of the paused picture, applies the steps
to them and calculates every place. The page only draws the results and the movement between them. A wrong name or value
refuses the whole block: a missing step would make the steps after it false.

@relation(R-ASK-9, scope=file)
"""

import json
import math
import re
from copy import deepcopy
from functools import cache
from importlib.resources import files

import PIL.ImageFont

from .overlay import MAX_BLOCK, _no_constant

MAX_STEPS, MAX_ADDED, MAX_SAY, MAX_LABEL, MAX_POINTS = 8, 40, 160, 80, 80
COLORS = {"white": "#ffffff", "grey": "#888888", "blue": "#58c4dd", "green": "#83c167", "red": "#fc6255",
          "yellow": "#f7d96f", "orange": "#ff862f", "purple": "#b189c6"}
KINDS = {"text", "line", "arrow", "box", "circle", "dot", "curve", "copy"}
SIDES = {"left": (-1, 0), "right": (1, 0), "above": (0, 1), "below": (0, -1), "on": (0, 0)}
FIXED = {"center": (0, 0), "left": (-1, 0), "right": (1, 0), "top": (0, 1), "bottom": (0, -1)}
SETTABLE = {"at", "text", "color", "opacity", "stretch", "fixed", "scale", "from", "to"}
ADDABLE = SETTABLE | {"kind", "of", "around", "like", "size", "points"}
GAP, NEAR = 0.25, 0.35
EM = 0.01353  # units of the scene for one step of the font size
WIDER = 1.4  # how much the view may grow to hold what an answer adds
PATH = re.compile(r"[Mlcz\d\s-]*")
NAME = re.compile(r"\w[\w .\[\]-]{0,59}")
COLOR = re.compile(r"(#[0-9a-f]{6})?")


class Refused(ValueError):
    pass


@cache
def _font():
    return PIL.ImageFont.truetype(str(files("plasticity.player") / "static" / "fonts" / "FiraSans-Regular.woff2"), 1000)


def text_size(text, em, font=""):
    lines = text.split("\n")
    wide = max(0.6 * len(x) if "mono" in font.lower() else _font().getlength(x) / 1000 for x in lines)
    return wide * em * EM, (0.75 + 1.25 * (len(lines) - 1)) * em * EM


def _number(v, low=-math.inf, high=math.inf):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high or not math.isfinite(v):
        raise Refused(f"{v!r} is not a number in the range")
    return float(v)


def _pair(v):
    if not isinstance(v, list) or len(v) != 2:
        raise Refused("two numbers are needed")
    return v


def _mix(boxes):
    boxes = list(boxes)
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def color_name(value):
    rgb = [int(value[i:i + 2], 16) for i in (1, 3, 5)]
    if max(rgb) - min(rgb) < 25:
        return "white" if min(rgb) > 225 else "grey"
    return min(COLORS, key=lambda c: sum((a - int(COLORS[c][i:i + 2], 16)) ** 2 for a, i in zip(rgb, (1, 3, 5))))


class Leaf:
    """A text, a line, or one piece of a shape. The places are those of the scene, with y pointing up."""

    def __init__(self, kind, x=0.0, y=0.0, w=0.0, h=0.0, **more):
        self.kind, self.x, self.y, self.w, self.h = kind, x, y, w, h
        self.pieces, self.text, self.font, self.em, self.ends = [], None, "", 26.0, None
        self.sx = self.sy = self.strength = 1.0
        self.color = self.words = None  # what an answer changed; None: as in the video
        self.held = [None, None]  # the objects at the two ends of a line, and where on them it ends
        self.around = False
        self.__dict__.update(more)

    @property
    def box(self):
        return [self.x - self.w / 2, self.y - self.h / 2, self.x + self.w / 2, self.y + self.h / 2]

    @property
    def full(self):
        return max((max(s[1], s[3]) for _, s in self.pieces), default=1.0)

    @property
    def opacity(self):
        return min(1.0, self.full * self.strength)

    @property
    def is_text(self):
        return self.kind == "text"

    def own_color(self):
        if self.color:
            return self.color
        for _, (fill, solid, stroke, _, _) in self.pieces:
            return color_name(stroke if stroke and not (self.is_text and fill) else fill) if stroke or fill else "white"
        return "white"

    def set_ends(self, a, b):
        self.ends = [list(a), list(b)]
        self.x, self.y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        self.w, self.h = abs(a[0] - b[0]), abs(a[1] - b[1])

    def move(self, dx, dy):
        self.x, self.y = self.x + dx, self.y + dy
        if self.ends:
            self.ends = [[x + dx, y + dy] for x, y in self.ends]

    def state(self):
        out = {"x": self.x, "y": self.y, "w": self.w, "h": self.h, "sx": self.sx, "sy": self.sy, "o": self.strength}
        out = {k: round(v, 3) for k, v in out.items()}
        if self.color:
            out["color"] = COLORS[self.color]
        if self.words is not None:
            out.update(text=self.words, em=round(self.em * EM, 4))
        if self.ends:
            out["ends"] = [[round(v, 3) for v in p] for p in self.ends]
        return out


class Picture:
    """One calm moment of a scene. `scene` is an entry of shapes.json, `state` one of its states."""

    def __init__(self, scene, state):
        self.view, self.axes = state["view"], state["axes"]
        self.leaves = [self._leaf(scene["leaves"][i], scene["paths"]) for i in state["leaves"]]
        self.names = {n: [self.leaves[i] for i in at] for n, at in scene["names"][state["names"]].items()}
        self.added = set()
        for leaf in self.leaves:
            if leaf.ends:
                leaf.held = [self._holder(leaf, p) for p in leaf.ends]

    @staticmethod
    def _leaf(data, paths):
        pieces = []
        for outlines, style in data["pieces"]:
            d = "".join(paths[i] for i in outlines)
            if not PATH.fullmatch(d) or not (COLOR.fullmatch(style[0]) and COLOR.fullmatch(style[2])):
                raise Refused("the outlines are broken")
            pieces.append((d, style))
        more = {k: data[k] for k in ("text", "font", "em") if k in data}
        if "ends" in data:
            more["ends"] = [list(p) for p in data["ends"]]
        return Leaf(data["kind"], *data["at"], *data["size"], pieces=pieces, **more)

    # what there is

    def box(self, name):
        return _mix(leaf.box for leaf in self.find(name))

    def find(self, name):
        if not isinstance(name, str):
            raise Refused("a name is a text")
        if name in self.names:
            return self.names[name]
        if name == "all":
            return self.leaves
        if m := re.fullmatch(r"(.+)\[(\d{1,3})\.\.(\d{1,3})\]", name):
            many = [f"{m[1]}[{i}]" for i in range(int(m[2]), int(m[3]) + 1)]
            if many and all(n in self.names for n in many):
                return list(dict.fromkeys(leaf for n in many for leaf in self.names[n]))
        raise Refused(f"there is no {name}")

    def _holder(self, line, p):
        """The object at whose edge a line of the video ends, and the place there as shares of its box."""
        best = None
        for name, leaves in self.names.items():
            if line in leaves or any(leaf.ends for leaf in leaves):
                continue
            b = _mix(leaf.box for leaf in leaves)
            if (b[2] - b[0]) * (b[3] - b[1]) > 0.3 * self.view[2] * self.view[3]:
                continue
            outside = math.hypot(max(b[0] - p[0], 0, p[0] - b[2]), max(b[1] - p[1], 0, p[1] - b[3]))
            inside = max(0, min(p[0] - b[0], b[2] - p[0], p[1] - b[1], b[3] - p[1]))
            if outside <= NEAR and (best is None or (outside + inside, -len(leaves)) < best[0]):
                best = ((outside + inside, -len(leaves)), name, self._share(b, p))
        return best and [best[1], best[2]]

    @staticmethod
    def _share(b, p):
        return [(p[0] - b[0]) / max(b[2] - b[0], 0.01), (p[1] - b[1]) / max(b[3] - b[1], 0.01)]

    def frame_of(self, leaves):
        """A shape with one text in it, such as a card. Returns (shape, text) or None."""
        if len(leaves) == 2 and {leaf.kind for leaf in leaves} == {"shape", "text"}:
            shape, text = sorted(leaves, key=lambda leaf: leaf.is_text)
            if shape.box[0] <= text.x <= shape.box[2] and shape.box[1] <= text.y <= shape.box[3]:
                return shape, text
        return None

    def describe(self):
        """The objects for the model, one in a line. Two names for the same thing give one line."""
        seen, out = set(), []
        for name, leaves in self.names.items():
            key = tuple(map(id, leaves))
            parent = name.rsplit("[", 1)[0]
            if key in seen or (parent != name and self.frame_of(self.names.get(parent, []))):
                continue
            seen.add(key)
            x0, y0, x1, y1 = _mix(leaf.box for leaf in leaves)
            card, one = self.frame_of(leaves), leaves[0] if len(leaves) == 1 else None
            kind = "box" if card else one.kind if one else "axes" if name in self.axes else "group"
            words = (card[1] if card else one).text if card or (one and one.is_text) else ""
            part = [f"- {name}: {kind}"]
            if words:
                part.append(json.dumps(words, ensure_ascii=False))
            if kind not in ("group", "axes"):
                part.append((card[0] if card else one).own_color())
            if one and one.ends:
                a, b = (h[0] if h else "a free place" for h in one.held)
                part.append(f"from {a} to {b}")
            part.append(f"at ({(x0 + x1) / 2:.1f}, {(y0 + y1) / 2:.1f}), {x1 - x0:.1f} wide, {y1 - y0:.1f} high")
            if (strong := max(leaf.opacity for leaf in leaves)) < 0.5:
                part.append(f"faded to {strong:.2f}")
            out.append(" ".join(part))
        return out

    # what changes

    def step(self, step):
        if not isinstance(step, dict) or not set(step) <= {"say", "set", "add"}:
            raise Refused("a step has say, set and add")
        self.touched, self.adding = [], False
        held = {h[0]: self.box(h[0]) for leaf in self.leaves for h in leaf.held if h}
        changes, new = step.get("set") or {}, step.get("add") or {}
        if not isinstance(changes, dict) or not isinstance(new, dict):
            raise Refused("set and add are objects")
        for name, wish in changes.items():
            if name not in new:
                self._change(self.find(name), wish, SETTABLE)
        for name, wish in new.items():
            self.adding = True
            self._add(name, wish)
            self.adding = False
            if name in changes:  # made and changed in one step
                self._change(self.names[name], changes[name], SETTABLE)
        self._follow({n: b for n, b in held.items() if b != self.box(n)})
        for leaf in self.touched:
            if leaf.opacity > 0.05:
                self._stay_in_view(leaf)

    def _change(self, leaves, wish, allowed):
        if not isinstance(wish, dict) or not set(wish) <= allowed:
            raise Refused(f"unknown property in {wish}")
        self.touched += leaves
        if "text" in wish:
            self._write(leaves, wish["text"])
        if "scale" in wish or "stretch" in wish:
            self._resize(leaves, wish)
        if "color" in wish:
            if wish["color"] not in COLORS:
                raise Refused(f"unknown colour {wish['color']}")
            only_text = all(leaf.is_text for leaf in leaves)
            for leaf in leaves:
                if only_text or not leaf.is_text:
                    leaf.color = wish["color"]
        if "opacity" in wish:
            value = _number(wish["opacity"], 0, 1)
            for leaf in leaves:
                leaf.strength = 1.0 if value == 1 and leaf.full > 0.5 else value / leaf.full
        if "from" in wish or "to" in wish:
            if len(leaves) != 1 or not leaves[0].ends:
                raise Refused("only a straight line has from and to")
            self._connect(leaves[0], wish)
        if "at" in wish:
            self._place(leaves, wish["at"])

    def _write(self, leaves, text):
        texts = [leaf for leaf in leaves if leaf.is_text]
        text = str(text).strip() if isinstance(text, (str, int, float)) else ""
        old = texts[0].text or "" if texts else ""  # a long text can become another long text
        most, lines = max(MAX_LABEL, int(1.3 * len(old))), max(3, old.count("\n") + 2)
        if len(texts) != 1 or not text or len(text) > most or text.count("\n") >= lines:
            raise Refused(f"a text needs one place and 1 to {most} characters")
        leaf, card = texts[0], self.frame_of(leaves)
        leaf.words = text
        leaf.w, leaf.h = text_size(text, leaf.em, leaf.font)
        room = card[0].w - 0.2 if card else self.view[2] - 0.4
        if leaf.w > room:
            if room / leaf.w < 0.55:
                raise Refused(f"{text!r} does not fit")
            leaf.em *= room / leaf.w
            leaf.w, leaf.h = text_size(text, leaf.em, leaf.font)

    def _resize(self, leaves, wish):
        b, side = _mix(leaf.box for leaf in leaves), wish.get("fixed", "center")
        if side not in FIXED:
            raise Refused(f"unknown side {side}")
        cx = (b[0] + b[2]) / 2 + FIXED[side][0] * (b[2] - b[0]) / 2
        cy = (b[1] + b[3]) / 2 + FIXED[side][1] * (b[3] - b[1]) / 2
        same = _number(wish.get("scale", 1), 0.1, 10)
        fx, fy = (same * _number(v, 0, 50) for v in _pair(wish.get("stretch", [1, 1])))
        # a copy still lies on its original here, whose labels are not its own
        beside = [] if self.adding else [(o, d) for d in range(4) for o in self._labels(b, d) if o not in leaves]
        for leaf in leaves:
            leaf.move((leaf.x - cx) * (fx - 1), (leaf.y - cy) * (fy - 1))
            if leaf.ends:
                (ax, ay), (bx, by) = leaf.ends
                x, y = leaf.x, leaf.y
                leaf.set_ends(*[(x + (px - x) * fx, y + (py - y) * fy) for px, py in ((ax, ay), (bx, by))])
                continue
            kx, ky = (same, same) if leaf.is_text else (fx, fy)  # letters are never stretched
            leaf.w, leaf.h = leaf.w * kx, leaf.h * ky
            leaf.sx, leaf.sy = leaf.sx * kx, leaf.sy * ky
            if leaf.is_text:
                leaf.em *= same
        after = _mix(leaf.box for leaf in leaves)
        for label, d in beside:  # the number at the end of a bar moves with this end
            label.move(*((after[d] - b[d], 0) if d % 2 == 0 else (0, after[d] - b[d])))
            self.touched.append(label)

    def _labels(self, b, d):
        """The texts directly beside one side of a box: 0 left, 1 bottom, 2 right, 3 top."""
        for o in self.leaves:
            near = o.box[(d + 2) % 4] - b[d] if d > 1 else b[d] - o.box[(d + 2) % 4]
            other = 1 - d % 2
            if o.is_text and -0.05 <= near <= 0.45 and b[other] - 0.1 <= (o.x, o.y)[other] <= b[other + 2] + 0.1:
                yield o

    def _axes(self, p, name=None):
        if not self.axes or (name and name not in self.axes):
            raise Refused("there are no such axes")
        x, y, ux, uy = self.axes[name or next(iter(self.axes))]
        a, b = _pair(p)
        return (None if a is None else x + _number(a) * ux), (None if b is None else y + _number(b) * uy)

    def _place(self, leaves, at):
        if not isinstance(at, dict) or not set(at) <= {"of", "side", "gap", "axes", "in", "between"}:
            raise Refused(f"unknown place {at}")
        b = _mix(leaf.box for leaf in leaves)
        x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        if "axes" in at:
            to = self._axes(at["axes"], at.get("in"))
            spots = [(x if to[0] is None else to[0], y if to[1] is None else to[1])]
        elif "between" in at:
            p, q = (self.box(n) for n in _pair(at["between"]))
            spots = [((p[0] + p[2] + q[0] + q[2]) / 4, (p[1] + p[3] + q[1] + q[3]) / 4)]
        else:
            r, gap = self.box(at.get("of")), _number(at.get("gap", GAP), -2, 10)
            if at.get("side", "on") not in SIDES:
                raise Refused(f"unknown side {at['side']}")
            dx, dy = SIDES[at.get("side", "on")]
            mx, my = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
            w, h = (r[2] - r[0] + b[2] - b[0]) / 2, (r[3] - r[1] + b[3] - b[1]) / 2
            wider = (0, 0.25, 0.5) if dx or dy else (0,)
            spots = [(mx + dx * (w + gap + more), my + dy * (h + gap + more)) for more in wider]
        texts = [leaf for leaf in leaves if leaf.is_text]
        best = min(spots, key=lambda s: self._covered(texts, leaves, s[0] - x, s[1] - y))  # the first of the best
        for leaf in leaves:
            leaf.move(best[0] - x, best[1] - y)
            leaf.held = [None, None]

    def _covered(self, texts, own, dx=0.0, dy=0.0):
        """How many other texts these texts would touch."""
        boxes = [[t.box[0] + dx, t.box[1] + dy, t.box[2] + dx, t.box[3] + dy] for t in texts]
        return sum(b[0] < o.box[2] and o.box[0] < b[2] and b[1] < o.box[3] and o.box[1] < b[3]
                   for b in boxes for o in self.leaves
                   if (o.is_text or o.words) and o not in own and o.opacity > 0.3)

    def _connect(self, line, wish):
        ends = []
        for i, key in enumerate(("from", "to")):
            end = wish.get(key, (line.held[i] or [line.ends[i]])[0])
            if isinstance(end, dict):
                p = self._axes(end.get("axes"), end.get("in"))
                if None in p:
                    raise Refused("an end needs both numbers")
                ends.append((None, p))
            elif isinstance(end, str):
                b = self.box(end)
                ends.append((end, ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)))
            else:
                ends.append((None, tuple(end)))
        (n1, a), (n2, b) = ends
        a, b = (self._edge(n, p, other) if n else p for (n, p), other in (((n1, a), b), ((n2, b), a)))
        line.set_ends(a, b)
        line.held = [[n, None] if n else None for n in (n1, n2)]

    def _edge(self, name, middle, other):
        """Where the straight way from an object to another place leaves the object."""
        b = self.box(name)
        dx, dy = other[0] - middle[0], other[1] - middle[1]
        far = math.hypot(dx, dy)
        if far < 1e-6:
            return middle
        w, h = (b[2] - b[0]) / 2, (b[3] - b[1]) / 2
        if max(w, h) < 0.15:  # a dot: the line goes to its middle
            return middle
        t = min(w / abs(dx) if dx else math.inf, h / abs(dy) if dy else math.inf) + 0.08 / far
        t = min(t, 0.45)
        return middle[0] + dx * t, middle[1] + dy * t

    def _follow(self, moved):
        """Lines stay at the objects that moved."""
        for leaf in self.leaves:
            if not leaf.ends or not any(h and h[0] in moved for h in leaf.held):
                continue
            if any(h and h[1] is None for h in leaf.held):
                self._connect(leaf, {})
            else:
                ends = []
                for h, p in zip(leaf.held, leaf.ends):
                    if h and h[0] in moved:
                        b = self.box(h[0])
                        p = (b[0] + h[1][0] * (b[2] - b[0]), b[1] + h[1][1] * (b[3] - b[1]))
                    ends.append(p)
                (a, b), (c, d) = leaf.ends, ends
                turn = math.atan2(b[1] - a[1], b[0] - a[0]) - math.atan2(d[1] - c[1], d[0] - c[0])
                if all(leaf.held) and math.cos(turn) < 0.75:  # it now leaves from other sides of its objects
                    self._connect(leaf, {})
                else:
                    leaf.set_ends(*ends)
            self.touched.append(leaf)

    def _add(self, name, wish):
        if name in self.names or name == "all" or not NAME.fullmatch(name) or len(self.added) >= MAX_ADDED:
            raise Refused(f"cannot add {name!r}")
        if not isinstance(wish, dict) or wish.get("kind") not in KINDS or not set(wish) <= ADDABLE:
            raise Refused(f"cannot add {wish}")
        kind, rest = wish["kind"], {k: v for k, v in wish.items() if k in SETTABLE}
        if kind == "copy":
            leaves = [deepcopy(leaf) for leaf in self.find(wish.get("of"))]
            for leaf in leaves:
                leaf.held, leaf.start = [None, None], leaf.state()
        elif kind in ("line", "arrow"):
            leaves = [Leaf(kind, ends=[[0.0, 0.0], [0.0, 0.0]], em=26.0)]
            if not {"from", "to"} <= set(rest) or "at" in rest:
                raise Refused("a line needs from and to")
        elif kind == "text":
            leaves = [Leaf("text", em=self._size_near(rest.get("at")))]
            if "text" not in rest:
                raise Refused("a text needs its words")
        elif kind == "curve":
            points = wish.get("points")
            if not isinstance(points, list) or not 2 <= len(points) <= MAX_POINTS:
                raise Refused("a curve needs 2 to 80 points")
            points = [self._axes(p) for p in points]
            if any(None in p for p in points):
                raise Refused("a point needs two numbers")
            b = _mix([x, y, x, y] for x, y in points)
            x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            points = [[round(px - x, 3), round(py - y, 3)] for px, py in points]
            leaves = [Leaf("curve", x, y, b[2] - b[0], b[3] - b[1], points=points)]
        else:
            leaves = self._frame(kind, wish, rest)
        self.names[name] = leaves
        self.leaves += leaves
        self.added.add(name)
        self._change(leaves, rest, SETTABLE)
        if kind not in ("copy", "line", "arrow", "curve") and "at" not in rest and "around" not in wish:
            raise Refused(f"{name} needs a place")

    def _frame(self, kind, wish, rest):
        """A box, circle or dot, with a text in it if one is given."""
        frame, em = Leaf(kind), self._size_near(rest.get("at"))
        if "around" in wish:
            names = wish["around"] if isinstance(wish["around"], list) else [wish["around"]]
            b = _mix(self.box(n) for n in names) if names else self.box(None)
            x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            frame = Leaf(kind, x, y, b[2] - b[0] + 0.24, b[3] - b[1] + 0.24, around=True)
        elif "like" in wish:
            b = self.box(wish["like"])
            frame.w, frame.h = b[2] - b[0], b[3] - b[1]
        elif "size" in wish:
            if not self.axes:
                raise Refused("a size needs axes")
            _, _, ux, uy = next(iter(self.axes.values()))
            w, h = (_number(v, 0) for v in _pair(wish["size"]))
            frame.w, frame.h = w * abs(ux), h * abs(uy)
        elif kind == "dot":
            frame.w = frame.h = 0.18
        elif "text" in rest:
            w, h = text_size(str(rest["text"]), em)
            frame.w, frame.h = w + 0.5, h + 0.4
        else:
            frame.w = frame.h = 0.7
        if kind == "circle":
            frame.w = frame.h = max(frame.w, frame.h)
        if "text" not in rest:
            return [frame]
        if kind == "dot" or frame.around:
            raise Refused("write next to it with a text of its own")
        return [Leaf("shape", frame.x, frame.y, frame.w, frame.h, form=kind), Leaf("text", frame.x, frame.y, em=em)]

    def _size_near(self, at):
        """New words are as large as the words next to them."""
        near = self.find(at["of"]) if isinstance(at, dict) and "of" in at else []
        sizes = [leaf.em for leaf in near if leaf.is_text] or [leaf.em for leaf in self.leaves if leaf.is_text]
        sizes.sort()
        return min(max(sizes[len(sizes) // 2], 18.0), 40.0) if sizes else 26.0

    def _stay_in_view(self, leaf):
        cx, cy, w, h = self.view
        b = leaf.box
        need = max((cx - b[0]) * 2 / w, (b[2] - cx) * 2 / w, (cy - b[1]) * 2 / h, (b[3] - cy) * 2 / h)
        if need > WIDER:
            raise Refused("something leaves the picture")
        if need > 1:
            self.view = [cx, cy, round(w * (need + 0.03), 3), round(h * (need + 0.03), 3)]


def read_change(block, bundle, now):
    """The steps in a block as drawings, or None if anything in it is wrong."""
    try:
        return build_change(block, bundle, now)
    except (Refused, KeyError, IndexError, TypeError, AttributeError, RecursionError):
        return None


def build_change(block, bundle, now):
    """As read_change(), but says with Refused what is wrong."""
    if len(block) > MAX_BLOCK:
        raise Refused("the block is too long")
    try:
        data = json.loads(block, parse_constant=_no_constant)
    except (ValueError, RecursionError) as e:
        raise Refused(f"not JSON: {e}") from e
    steps = data.get("steps") if isinstance(data, dict) else None
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        raise Refused(f"1 to {MAX_STEPS} steps are needed")
    at = _number(data.get("at", now), 0, bundle.duration)
    picture = bundle.picture(at)
    if picture is None:
        raise Refused("the shapes of this moment are not known")
    ids = {id(leaf): i for i, leaf in enumerate(picture.leaves)}
    first = [_drawing(leaf) for leaf in picture.leaves]
    before, out = {i: leaf.state() for i, leaf in enumerate(picture.leaves)}, []
    for step in steps:
        picture.step(step)
        say = step.get("say")
        say = " ".join(say.split()) if isinstance(say, str) else ""
        if not say or len(say) > MAX_SAY:
            raise Refused("each step says one short sentence")
        changed = {}
        for leaf in picture.leaves:
            if id(leaf) not in ids:
                ids[id(leaf)] = len(first)
                first.append({**_drawing(leaf), "new": True})
            i, state = ids[id(leaf)], leaf.state()
            if before.get(i) != state:
                changed[i] = before[i] = state
        out.append({"say": say, "changed": changed})
    return {"at": round(at, 2), "view": picture.view, "leaves": first, "steps": out}


def _drawing(leaf):
    out = {"kind": getattr(leaf, "form", leaf.kind), **getattr(leaf, "start", leaf.state())}
    if leaf.pieces:
        out["pieces"] = [[d, *style] for d, style in leaf.pieces]
    if leaf.font:
        out["mono"] = "mono" in leaf.font.lower()
    if leaf.around:
        out["around"] = True
    if "\n" in (leaf.text or ""):
        out["left"] = True
    if hasattr(leaf, "points"):
        out["points"] = leaf.points
    return out
