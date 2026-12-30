"""What the reviewers get to see: the script with line numbers, and one frame for each line.

@relation(R-REV-1, scope=file)
"""

import hashlib
import json
import tempfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import PIL.Image
from PIL import ImageDraw, ImageFont

from ..llm import Image
from ..render.media import duration, grab_frame

TILE = 854
COLS, ROWS = 2, 3
MAX_CLOSE_UPS = 20
EARLIER = (0.2, 0.4, 0.6, 0.8)  # shares of a line


def clock(t):
    return f"{int(t // 60)}:{int(t % 60):02d}"


@dataclass
class Material:
    project: Path
    scene_file: Path
    video: Path
    rows: list  # narration rows, each with its line number under "id"

    @classmethod
    def load(cls, scene_file):
        scene_file = Path(scene_file).resolve()
        project, build = scene_file.parent, scene_file.parent / "build"
        if not (build / "render.json").exists():
            raise RuntimeError(f"No render found in {build}. Run `plasticity render` first; a draft (-q l) is enough.")
        video = project / json.loads((build / "render.json").read_text(encoding="utf-8"))["video"]
        text = (build / "narration.jsonl").read_text(encoding="utf-8")
        rows = [{**json.loads(line), "id": f"L{n:02d}"} for n, line in enumerate(text.splitlines(), 1)]
        if not rows:
            raise RuntimeError("the video has no narration to review")
        return cls(project, scene_file, video, rows)

    def read(self, name):
        path = self.project / name
        return path.read_text(encoding="utf-8") if path.exists() else None

    @property
    def lines(self):
        return [[r["scene"], r["caption"], r["spoken"]] for r in self.rows]

    def script(self, changed=()):
        out, scene = [], None
        for r in self.rows:
            if r["scene"] != scene:
                scene = r["scene"]
                out.append(f"\n## {scene}")
            caption = (r["caption"] or "").replace("\n", " / ")
            mark = " CHANGED" if r["id"] in changed else ""
            out.append(f"{r['id']}{mark} [{r['t_abs']:.1f} s] voice: {r['spoken']}")
            out.append(f"    caption: {caption or '(none)'}")
        return "\n".join(out).strip()

    def sheets(self, ids=None, during=()):
        """Frames at the end of each line, six to a picture, labelled with line number and time.

        The lines in `during` also get frames from earlier moments, to show when something happens."""
        rows = [r for r in self.rows if ids is None or r["id"] in ids]
        wanted = []
        for r in rows:
            wanted += [(f"{r['id']}  {share:.0%} of the line is said", r["t_abs"] + share * r["dur"])
                       for share in EARLIER if r["id"] in during]
            wanted.append((f"{r['id']}  {clock(r['t_abs'])}, end of the line", r["t_abs"] + r["dur"] - 0.05))
        frames = self._frames(wanted, TILE)
        sheets, per = [], COLS * ROWS
        for i in range(0, len(frames), per):
            tiles = frames[i:i + per]
            w, h = tiles[0].size
            sheet = PIL.Image.new("RGB", (w * min(COLS, len(tiles)), h * -(-len(tiles) // COLS)))
            for k, tile in enumerate(tiles):
                sheet.paste(tile, ((k % COLS) * w, (k // COLS) * h))
            sheets.append(_encode(sheet))
        return sheets

    def close_ups(self, times):
        """[(time, picture)] of the moments that findings point at."""
        length = duration(self.video)
        chosen = sorted({round(min(max(t, 0), length - 0.1), 1) for t in times})[:MAX_CLOSE_UPS]
        frames = self._frames([(clock(t), t) for t in chosen], 1280)
        return list(zip(chosen, map(_encode, frames)))

    def _frames(self, wanted, width):
        frames = []
        with tempfile.TemporaryDirectory() as tmp:
            for i, (label, t) in enumerate(wanted):
                path = Path(tmp) / f"{i}.png"
                grab_frame(self.video, t, path, width)
                with PIL.Image.open(path) as im:
                    frames.append(_label(im.convert("RGB"), label))
        return frames


def script_hash(lines):
    """Changes when a word of the captions or of the voice changes, not when the timing does."""
    return hashlib.sha256(json.dumps(lines, ensure_ascii=False).encode()).hexdigest()


def _label(im, text):
    bar = 30
    out = PIL.Image.new("RGB", (im.width, im.height + bar), "white")
    out.paste(im, (0, bar))
    ImageDraw.Draw(out).text((8, 3), text, fill="black", font=ImageFont.load_default(20))
    return out


def _encode(im):
    buffer = BytesIO()
    im.save(buffer, "JPEG", quality=85)
    return Image(buffer.getvalue())
