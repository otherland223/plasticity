"""Read script.jsonl, the narration log that a render writes.

@relation(R-VID-1, scope=file)
"""

import json


def latest_rows(path):
    """Rows of the most recent render of each scene, in scene order.

    Rendering a single scene again appends to the log. A new render starts where the scene name
    changes or where the scene clock goes backwards.
    """
    with open(path, encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    renders, prev = [], None
    for r in rows:
        if prev is None or r["scene"] != prev["scene"] or r["t"] < prev["t"]:
            renders.append([])
        renders[-1].append(r)
        prev = r
    last = {group[0]["scene"]: group for group in renders}
    return [r for scene in sorted(last) for r in last[scene]]


def absolute_rows(rows, chapters):
    """Add `t_abs`, the time in the final video, to each row. Scenes without a clip are dropped."""
    start = {c["scene"]: c["start"] for c in chapters}
    return [{**r, "t_abs": round(start[r["scene"]] + r["t"], 3)} for r in rows if r["scene"] in start]
