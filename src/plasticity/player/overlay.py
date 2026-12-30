"""Drawings on the paused picture.

The model writes a fenced block with a list of shapes. The server takes the block out of the text, checks every shape,
looks up the named objects and calculates where everything goes. The page only draws lines and text at these places.
All coordinates are shares of the width and the height, from the left and the top.

@relation(R-ASK-2, scope=file)
"""

import json

from jsonschema import Draft202012Validator

OPEN, CLOSE = {"```overlay": "overlay", "```board": "board", "```change": "change"}, "```"
MAX_SHAPES = 12
MAX_BLOCK = 20_000  # characters
MAX_TEXT = 60
NAME = {"type": "string", "minLength": 1, "maxLength": 200}
SHARE = {"type": "number", "minimum": 0, "maximum": 1}
SHAPE = {
    "type": "object", "required": ["shape"], "additionalProperties": False,
    "properties": {
        "shape": {"enum": ["arrow", "circle", "box", "label"]},
        "anchor": {"oneOf": [NAME, {"type": "array", "items": NAME, "minItems": 1, "maxItems": 40}]},
        "box": {"type": "array", "prefixItems": [SHARE] * 4, "minItems": 4, "maxItems": 4},
        "text": {"type": "string", "maxLength": MAX_TEXT},
        "from": {"enum": ["left", "right", "above", "below"]}},
    "oneOf": [{"required": ["anchor"]}, {"required": ["box"]}],
}
_check = Draft202012Validator(SHAPE)

LINE = 0.055  # height of a line of text; the page uses the same value
LETTER = 0.016  # width of a letter
ARROW = {"left": (-0.09, 0), "right": (0.09, 0), "above": (0, -0.13), "below": (0, 0.13)}
PAD = (0.008, 0.014)  # between an object and the line around it


class BlockFilter:
    """Splits streamed text into the part to show and complete blocks of the kinds in OPEN."""

    def __init__(self):
        self.buffer, self.inside = "", None  # the kind of block, while one is open

    def feed(self, piece):
        """Returns (text to show, list of (kind, content))."""
        self.buffer += piece
        text, blocks = "", []
        while True:
            if self.inside:
                end = self.buffer.find(CLOSE)
                if end < 0:
                    self.buffer = self.buffer[:MAX_BLOCK + 1]  # too long is refused later; do not keep it all
                    return text, blocks
                blocks.append((self.inside, self.buffer[:end]))
                self.buffer, self.inside = self.buffer[end + len(CLOSE):], None
            else:
                start, mark = min(((at, m) for m in OPEN if (at := self.buffer.find(m)) >= 0), default=(-1, ""))
                if start < 0:
                    # keep the end back if it could be the start of a block
                    keep = max((n for m in OPEN for n in range(1, len(m)) if self.buffer.endswith(m[:n])), default=0)
                    cut = len(self.buffer) - keep
                    text, self.buffer = text + self.buffer[:cut], self.buffer[cut:]
                    return text, blocks
                text += self.buffer[:start]
                self.buffer, self.inside = self.buffer[start + len(mark):], OPEN[mark]

    def end(self):
        """The text that was held back. A block that never closed is dropped."""
        text, self.buffer = "" if self.inside else self.buffer, ""
        return text


def read_shapes(block):
    """The valid shapes in a block. Everything else is left out."""
    if len(block) > MAX_BLOCK:
        return []
    try:
        shapes = json.loads(block, parse_constant=_no_constant)
    except (ValueError, RecursionError):
        return []
    if isinstance(shapes, dict):
        shapes = shapes.get("shapes", [shapes])
    if not isinstance(shapes, list):
        return []
    return valid_shapes(shapes[:MAX_SHAPES])


def valid_shapes(shapes):
    shapes = [s for s in shapes if _check.is_valid(s)]
    return [s for s in shapes if s["shape"] != "label" or s.get("text", "").strip()]


def _no_constant(name):
    raise ValueError(f"{name} is not JSON")


def place(shapes, anchors):
    """Turn shapes into lines and text places. `anchors` are the objects on screen; unknown names are left out."""
    boxes = {a["name"]: a["box"] for a in anchors}
    placed = []
    for s in shapes:
        box = _target(s, boxes)
        if box is None:
            continue
        others = [b for b in boxes.values() if not _inside(box, b) and not _inside(b, box)]
        others += [p["area"] for p in placed]
        text = " ".join(s.get("text", "").split())
        width = max(len(text), 2) * LETTER
        out = {"shape": s["shape"], "box": box, "text": text}
        if s["shape"] == "arrow":
            sides = [s["from"]] if "from" in s else ["above", "below", "left", "right"]
            tail, tip, at = min((_arrow(box, side, width if text else 0) for side in sides),
                                key=lambda a: _crowded(a, others))
            out.update(tip=tip, tail=tail, at=at)
        elif s["shape"] == "label":
            out["at"] = _on_screen([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2], width)
        else:
            out["box"] = box = [max(box[0] - PAD[0], 0), max(box[1] - PAD[1], 0),
                                min(box[2] + PAD[0], 1), min(box[3] + PAD[1], 1)]
            middle = (box[0] + box[2]) / 2
            spots = [_on_screen([middle, y], width) for y in (box[1] - LINE * 0.7, box[3] + LINE * 0.7)]
            out["at"] = min(spots, key=lambda at: _crowded((at, at, at), others, width))
        x, y = out["at"]
        out["area"] = [x - width / 2, y - LINE / 2, x + width / 2, y + LINE / 2]
        placed.append(out)
    return [{k: [round(v, 4) for v in value] if isinstance(value, list) else value
             for k, value in p.items() if k != "area"} for p in placed]


def _target(shape, boxes):
    if "box" in shape:
        box = shape["box"]
    else:
        names = [shape["anchor"]] if isinstance(shape["anchor"], str) else shape["anchor"]
        found = [boxes[n] for n in names if n in boxes]
        if not found:
            return None
        box = [min(b[0] for b in found), min(b[1] for b in found), max(b[2] for b in found), max(b[3] for b in found)]
    box = [min(max(v, 0), 1) for v in box]
    return box if box[0] < box[2] and box[1] < box[3] else None


def _arrow(box, side, text_width):
    """(tail, tip, place of the text). The tip is inside the box, near the edge it comes from."""
    dx, dy = ARROW[side]
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    if dx:
        x = box[0] if dx < 0 else box[2]
        tip = [x - (1 if dx > 0 else -1) * min(0.012, (box[2] - box[0]) / 4), y]
    else:
        y = box[1] if dy < 0 else box[3]
        tip = [x, y - (1 if dy > 0 else -1) * min(0.02, (box[3] - box[1]) / 4)]
    tail = [min(max(x + dx, 0.01), 0.99), min(max(y + dy, 0.02), 0.98)]
    sign = [(d > 0) - (d < 0) for d in (dx, dy)]
    at = [tail[0] + sign[0] * (text_width / 2 + 0.01), tail[1] + sign[1] * LINE * 0.6]
    return tail, tip, _on_screen(at, text_width)


def _on_screen(at, width):
    return [min(max(at[0], width / 2 + 0.01), max(0.99 - width / 2, 0.5)), min(max(at[1], LINE), 1 - LINE)]


def _crowded(arrow, others, width=0.0):
    """How many other things an arrow or a text would cover; a short arrow at the edge counts, too."""
    tail, tip, at = arrow
    area = [min(tail[0], at[0] - width / 2), min(tail[1], at[1] - LINE / 2),
            max(tail[0], at[0] + width / 2), max(tail[1], at[1] + LINE / 2)]
    hits = sum(a[0] < area[2] and area[0] < a[2] and a[1] < area[3] and area[1] < a[3]
               for a in ([o[0], o[1], o[2], o[3]] for o in others))
    length = abs(tail[0] - tip[0]) + abs(tail[1] - tip[1])
    return hits + (0 if tail == tip or length > 0.08 else 5)


def _inside(inner, outer):
    return (outer[0] <= inner[0] + 1e-6 and outer[1] <= inner[1] + 1e-6
            and outer[2] >= inner[2] - 1e-6 and outer[3] >= inner[3] - 1e-6)
