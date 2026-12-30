"""The board: moments of the video that an answer shows in the large picture area, with notes in the free space.

The model writes a fenced block. The server checks it, moves each moment to a time when the named objects are really
there, and chooses where the lines to the notes run. The page only plays, draws and writes at these places.

@relation(R-ASK-8, scope=file)
"""

import json
import math
from itertools import product

from .overlay import MAX_BLOCK, MAX_SHAPES, _no_constant, _target, place, valid_shapes

MAX_PICTURES = 2
MAX_NOTES = {1: 3, 2: 2}  # for each picture: how many fit beside one, and below each of two
MAX_NOTE, MAX_CAPTION = 90, 80  # characters
MAX_CLIP, MIN_CLIP = 20, 0.5  # seconds
NEAR = 4  # seconds that a moment may move to find its objects
SETTLED = 0.1  # seconds after an object appears and before it goes
LANES = [round(0.12 + 0.04 * i, 2) for i in range(18)]  # free heights for a line; captions are often below them
CLEAR = 0.03  # between a line and the objects it passes
APART = 0.24  # between two lines, so that the notes at their ends do not touch


def read_board(block, bundle, now):
    """The pictures in a block, checked and placed. An empty list if nothing in it can be shown."""
    if len(block) > MAX_BLOCK:
        return []
    try:
        data = json.loads(block, parse_constant=_no_constant)
    except (ValueError, RecursionError):
        return []
    if isinstance(data, dict):
        data = data.get("pictures", [data])
    if not isinstance(data, list):
        return []
    wanted = [p for p in data if isinstance(p, dict) and _time(p.get("at", now), bundle.duration)][:MAX_PICTURES]
    return [_picture(p, bundle, now, alone=len(wanted) == 1) for p in wanted]


def _time(value, duration):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= duration


def _text(value, limit):
    text = " ".join(value.split()) if isinstance(value, str) else ""
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _list(value):
    return value if isinstance(value, list) else []


def _names(item):
    anchor = item.get("anchor", [])
    return [anchor] if isinstance(anchor, str) else anchor


def _picture(p, bundle, now, alone):
    # a note is a shape without a form of its own, so the same check fits
    shapes = valid_shapes(_list(p.get("shapes"))[:MAX_SHAPES])
    notes = [{k: n[k] for k in ("anchor", "box") if k in n} | {"shape": "box", "text": _text(n.get("text"), MAX_NOTE)}
             for n in _list(p.get("notes")) if isinstance(n, dict)]
    notes = [n for n in notes if n["text"] and valid_shapes([{**n, "text": ""}])][:MAX_NOTES[1 if alone else 2]]
    at = _settle(float(p.get("at", now)), {n for s in shapes + notes for n in _names(s)}, bundle.anchors)
    at = min(at, bundle.duration - 0.1)
    if abs(at - now) > 0.5:  # the model saw only the paused picture, so elsewhere it can point only at known objects
        shapes, notes = [[s for s in items if "anchor" in s] for items in (shapes, notes)]
    visible = bundle.visible(at)
    out = {"at": round(at, 2), "caption": _text(p.get("caption"), MAX_CAPTION), "shapes": place(shapes, visible),
           "notes": _place_notes(notes, visible) if alone else _notes_below(notes, visible)}
    start = p.get("from")
    if alone and _time(start, bundle.duration) and start <= at - MIN_CLIP:
        out["from"] = round(max(start, at - MAX_CLIP), 2)
    return out


def _settle(at, names, anchors):
    """The time closest to `at`, within a few seconds, at which most of the named objects stand still on screen."""
    spans = [(a["t0"] + SETTLED, a["t1"] - SETTLED, a["name"]) for a in anchors if a["name"] in names]
    spans = [s for s in spans if s[0] <= s[1]]
    times = {at, *(min(max(at, t0), t1) for t0, t1, _ in spans)}
    times = [t for t in times if abs(t - at) <= NEAR]
    return min(times, key=lambda t: (-len({n for t0, t1, n in spans if t0 <= t <= t1}), abs(t - at)))


def _place_notes(notes, visible):
    boxes = {a["name"]: a["box"] for a in visible}
    found = [(n["text"], box) for n in notes if (box := _target(n, boxes))]
    if not found:
        return []
    costs = [[_cost(box, lane, boxes.values()) for lane in LANES] for _, box in found]
    best, chosen = math.inf, None
    for lanes in product(range(len(LANES)), repeat=len(found)):
        heights = [LANES[i] for i in lanes]
        if any(abs(a - b) < APART - 1e-6 for i, a in enumerate(heights) for b in heights[:i]):
            continue
        cost = sum(c[i] for c, i in zip(costs, lanes)) + 2 * _crossings([b for _, b in found], heights)
        if cost < best:
            best, chosen = cost, heights
    return [{"text": text, "box": [round(v, 4) for v in box], "lane": lane}
            for (text, box), lane in zip(found, chosen)]


def _notes_below(notes, visible):
    """For each of two pictures: the lines run to the left or right edge, and down there to the notes."""
    boxes = {a["name"]: a["box"] for a in visible}
    found = sorted(((box, n["text"]) for n in notes if (box := _target(n, boxes))), key=lambda f: f[0][0] + f[0][2])
    placed = []
    for i, (box, text) in enumerate(found):
        side = ("left", "right")[i if len(found) > 1 else box[0] + box[2] > 1]
        turned = [box, *boxes.values()] if side == "right" else [_mirror(b) for b in (box, *boxes.values())]
        lane = min(LANES, key=lambda lane: _cost(turned[0], lane, turned[1:]))
        placed.append({"text": text, "box": [round(v, 4) for v in box], "lane": lane, "side": side})
    return placed


def _mirror(box):
    return [1 - box[2], box[1], 1 - box[0], box[3]]


def _cost(box, lane, others):
    """A line goes up or down from the object to the lane and then to the right. What does it cross?"""
    middle = (box[0] + box[2]) / 2
    down, across = _line(box, lane)
    crossed = 0
    for o in others:
        around = o[0] <= box[0] and o[1] <= box[1] and o[2] >= box[2] and o[3] >= box[3]
        part = box[0] <= o[0] and box[1] <= o[1] and box[2] >= o[2] and box[3] >= o[3]
        if not around and not part:
            crossed += (o[0] < middle < o[2] and o[1] < down[1] and down[0] < o[3]) or (
                o[1] - CLEAR < lane < o[3] + CLEAR and o[2] > across)
    return crossed + 0.5 * (down[1] - down[0])


def _line(box, lane):
    """The heights between which the line goes up or down, and where it turns to the right."""
    if lane < box[1]:
        return (lane, box[1]), (box[0] + box[2]) / 2
    if lane > box[3]:
        return (box[3], lane), (box[0] + box[2]) / 2
    return (lane, lane), box[2]


def _crossings(boxes, lanes):
    lines = [(*_line(b, lane), lane) for b, lane in zip(boxes, lanes)]
    return sum(turn_b < turn_a and down_a[0] < lane_b < down_a[1]
               for i, (down_a, turn_a, _) in enumerate(lines) for j, (_, turn_b, lane_b) in enumerate(lines) if i != j)
