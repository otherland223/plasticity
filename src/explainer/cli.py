"""The `explainer` command."""

import argparse
import subprocess
import sys

from .render.stitch import QUALITIES, render


def cmd_render(a):
    r = render(a.scene_file, a.out, a.quality, a.scene, a.tts)
    print(f"{r['out']}  video={r['video']:.2f}s audio={r['audio']:.2f}s  "
          f"{len(r['chapters'])} scenes, {len(r['narration'])} narrated lines")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="explainer", description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("render", help="render a scene file into one narrated video")
    p.add_argument("scene_file")
    p.add_argument("-o", "--out", help="output mp4 (default: next to the scene file)")
    p.add_argument("-q", "--quality", choices=QUALITIES, default="h", help="l=480p15 m=720p30 h=1080p60 k=2160p60")
    p.add_argument("-s", "--scene", action="append", default=[],
                   help="render only this scene again, then join it with the existing clips (repeatable)")
    p.add_argument("--tts", choices=["kokoro", "stub"], help="voice (default: $EXPLAINER_TTS, else kokoro)")
    p.set_defaults(run=cmd_render)
    a = ap.parse_args(argv)
    try:
        a.run(a)
    except (RuntimeError, FileNotFoundError) as e:
        sys.exit(f"explainer: {e}")
    except subprocess.CalledProcessError as e:
        sys.exit(f"explainer: command failed with status {e.returncode}")
