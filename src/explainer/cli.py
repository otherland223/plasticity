"""The `explainer` command."""

import argparse
import subprocess
import sys

from .bundle import build_bundle, validate_bundle
from .render.stitch import QUALITIES, render


def cmd_render(a):
    r = render(a.scene_file, a.out, a.quality, a.scene, a.tts)
    print(f"{r['out']}  video={r['video']:.2f}s audio={r['audio']:.2f}s  "
          f"{len(r['chapters'])} scenes, {len(r['narration'])} narrated lines")


def cmd_validate(a):
    errors = validate_bundle(a.folder)
    for e in errors:
        print(e, file=sys.stderr)
    if errors:
        raise RuntimeError(f"{a.folder}: {len(errors)} errors")
    print(f"{a.folder}: valid")


def cmd_bundle(a):
    a.folder, warnings = build_bundle(a.scene_file, a.out, a.title, a.language)
    for w in warnings:
        print(f"warning: {w}", file=sys.stderr)
    cmd_validate(a)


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
    p = sub.add_parser("bundle", help="pack the last render and its context into one folder, and check it")
    p.add_argument("scene_file")
    p.add_argument("-o", "--out", help="output folder (default: bundle/ next to the scene file)")
    p.add_argument("--title", help="default: first line of the scene file's docstring")
    p.add_argument("--language", default="en")
    p.set_defaults(run=cmd_bundle)
    p = sub.add_parser("validate", help="check a bundle")
    p.add_argument("folder")
    p.set_defaults(run=cmd_validate)
    a = ap.parse_args(argv)
    try:
        a.run(a)
    except (RuntimeError, FileNotFoundError) as e:
        sys.exit(f"explainer: {e}")
    except subprocess.CalledProcessError as e:
        sys.exit(f"explainer: command failed with status {e.returncode}")
