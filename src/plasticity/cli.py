"""The `plasticity` command."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from .bundle import build_bundle, validate_bundle
from .llm import get_provider
from .llm.replay import Recorder
from .player import voice
from .player.evaluate import evaluate
from .player.server import serve
from .render.stitch import QUALITIES, render
from .review import recheck, review


def cmd_render(a):
    r = render(a.scene_file, a.out, a.quality, a.scene, a.tts, a.verbose)
    print(f"{r['out']}  video={r['video']:.2f}s audio={r['audio']:.2f}s  "
          f"{len(r['chapters'])} scenes, {len(r['narration'])} narrated lines")


def cmd_review(a):
    provider = get_provider(a.llm)
    if a.record:
        provider = Recorder(provider, a.record)
    r = (recheck if a.recheck else review)(a.scene_file, provider)
    c = r["counts"]
    print(f"{r['status']}: {c['findings']} findings, {c['accepted'] + c['modified']} accepted, "
          f"{c['rejected']} rejected, {c['missed_by_both']} missed by both. See review/ADJUDICATION.md")


def cmd_serve(a):
    errors = validate_bundle(a.folder)
    if errors:
        raise RuntimeError(f"{a.folder} is not a valid bundle: {errors[0]}")
    engine = a.tts or ("kokoro" if voice.installed() else "off")
    if engine == "kokoro" and not voice.installed():
        raise RuntimeError("the voice is not installed: uv sync --extra voice")
    m = json.loads((Path(a.folder) / "manifest.json").read_text(encoding="utf-8"))
    speaker = None if engine == "off" else voice.Voice(engine, m["voice"]["name"], m["voice"]["speed"], m["language"])
    serve(a.folder, get_provider(a.llm), a.host, a.port, a.effort, speaker)


def cmd_eval(a):
    questions = json.loads(Path(a.questions).read_text(encoding="utf-8"))
    results = evaluate(a.folder, questions, get_provider(a.llm), get_provider(a.judge or a.llm), a.effort)
    for n, r in enumerate(results, 1):
        print(f"{'pass' if r['passed'] else 'FAIL'}  {n}. {r['question']}")
        if not r["passed"]:
            print(f"      answer: {r['answer']}\n      {r['link_problem'] or r['reason']}")
    blocks, shapes, drawn = (sum(r[k] if k != "drawn" else len(r[k]) for r in results)
                             for k in ("overlay_blocks", "shapes", "drawn"))
    print(f"{blocks} drawings with {shapes} valid shapes, {drawn} of them on objects or places that exist")
    if a.out:
        Path(a.out).write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    passed, first = sum(r["passed"] for r in results), sorted(r["first_text"] or r["seconds"] for r in results)
    print(f"{passed} of {len(results)} passed; first words after {first[len(first) // 2]} s (median)")
    if passed < a.need * len(results):
        raise RuntimeError(f"fewer than {a.need:.0%} passed")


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
    ap = argparse.ArgumentParser(prog="plasticity", description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("render", help="render a scene file into one narrated video")
    p.add_argument("scene_file")
    p.add_argument("-o", "--out", help="output mp4 (default: next to the scene file)")
    p.add_argument("-q", "--quality", choices=QUALITIES, default="h", help="l=480p15 m=720p30 h=1080p60 k=2160p60")
    p.add_argument("-s", "--scene", action="append", default=[],
                   help="render only this scene again, then join it with the existing clips (repeatable)")
    p.add_argument("--tts", choices=["kokoro", "stub"], help="voice (default: $PLASTICITY_TTS, else kokoro)")
    p.add_argument("-v", "--verbose", action="store_true", help="show all messages of Manim")
    p.set_defaults(run=cmd_render)
    p = sub.add_parser("review", help="fact review of the last render: two reviewers and a blind adjudicator")
    p.add_argument("scene_file")
    p.add_argument("--llm", help="anthropic[:model], claude-cli[:model], openai:model or replay:folder "
                                 "(default: $PLASTICITY_LLM, else anthropic)")
    p.add_argument("--recheck", action="store_true",
                   help="after your changes: check that each required one was made, and what is new")
    p.add_argument("--record", metavar="FOLDER", help="save the replies, to use them later with replay:FOLDER")
    p.set_defaults(run=cmd_review)
    p = sub.add_parser("bundle", help="pack the last render and its context into one folder, and check it")
    p.add_argument("scene_file")
    p.add_argument("-o", "--out", help="output folder (default: bundle/ next to the scene file)")
    p.add_argument("--title", help="default: first line of the scene file's docstring")
    p.add_argument("--language", default="en")
    p.set_defaults(run=cmd_bundle)
    p = sub.add_parser("validate", help="check a bundle")
    p.add_argument("folder")
    p.set_defaults(run=cmd_validate)
    p = sub.add_parser("serve", help="play a bundle on this machine and answer questions about it")
    p.add_argument("folder")
    p.add_argument("--llm", help="see `plasticity review --help`")
    p.add_argument("--effort", choices=["low", "medium", "high"], default="low", help="low answers fastest")
    p.add_argument("--tts", choices=["kokoro", "stub", "off"],
                   help="voice for answers read aloud (default: kokoro if it is installed)")
    p.add_argument("--host", default="127.0.0.1",
                   help="0.0.0.0 opens it to your local network, with a secret address and a QR code")
    p.add_argument("--port", type=int, default=8420)
    p.set_defaults(run=cmd_serve)
    p = sub.add_parser("eval", help="ask a list of questions about a bundle and check the answers")
    p.add_argument("folder")
    p.add_argument("questions", help="for example examples/binary_search/questions.json")
    p.add_argument("--llm", help="see `plasticity review --help`")
    p.add_argument("--judge", help="another model for the verdicts (default: the same)")
    p.add_argument("--effort", choices=["low", "medium", "high"], default="low")
    p.add_argument("--need", type=float, default=0.9, help="share that must pass (default: 0.9)")
    p.add_argument("-o", "--out", help="save the answers and verdicts as JSON")
    p.set_defaults(run=cmd_eval)
    a = ap.parse_args(argv)
    try:
        a.run(a)
    except (RuntimeError, FileNotFoundError) as e:
        sys.exit(f"plasticity: {e}")
    except subprocess.CalledProcessError as e:
        sys.exit(f"plasticity: command failed with status {e.returncode}")
