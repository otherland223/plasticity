"""Tile frames from each rendered scene into contact sheets, to check the layout by eye.

Usage: python -m plasticity.tools.contact_sheet <scene_video_dir> <out_dir> [--at 0.3,0.6,0.9]
Look for: overlaps, text off the frame, captions on content, labels on arrows, text too small to read,
and elements left over from an earlier step.
"""
import argparse
from pathlib import Path

from PIL import Image

from ..render.media import duration, grab_frame

COLS, ROWS, WIDTH = 2, 3, 854


def contact_sheets(src, out, fractions=(0.3, 0.6, 0.9)):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    frames = []
    for clip in sorted(Path(src).glob("*.mp4")):
        length = duration(clip)
        for fr in fractions:
            png = out / f"{clip.stem}_{fr:.2f}.png"
            grab_frame(clip, length * fr, png, WIDTH)
            frames.append(png)
    sheets, per = [], COLS * ROWS
    for i in range(0, len(frames), per):
        images = [Image.open(p) for p in frames[i:i + per]]
        w, h = images[0].size
        sheet = Image.new("RGB", (w * COLS, h * ROWS))
        for k, im in enumerate(images):
            sheet.paste(im, ((k % COLS) * w, (k // COLS) * h))
        sheets.append(out / f"sheet_{i // per:02d}.png")
        sheet.save(sheets[-1])
    return sheets


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("--at", default="0.3,0.6,0.9", help="fractions of each scene")
    a = ap.parse_args()
    for sheet in contact_sheets(a.src, a.out, [float(x) for x in a.at.split(",")]):
        print(sheet)


if __name__ == "__main__":
    main()
