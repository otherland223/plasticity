"""Chapter list and stills of the final video, for the companion document.

Usage (from the project directory, after a render):
    python -m plasticity.tools.doc_assets video.mp4 [--at S05_Pipeline=40,75 --at S03_Sources=0.5]
Reads build/chapters.json. Writes:
    doc/chapters.json            scene, start, start_mmss and duration of each chapter
    doc/frames/<Scene>.jpg       still from 1.3 s before the scene ends (before the fade-out)
    doc/frames/<Scene>_<t>.jpg   extra stills for --at (seconds, or a fraction < 1 of the scene)
"""
import argparse
import json
from pathlib import Path

from ..render.media import grab_frame


def mmss(t):
    return f"{int(t // 60)}:{int(t % 60):02d}"


def doc_assets(video, chapters, out, extra=None, width=1600):
    out = Path(out)
    (out / "frames").mkdir(parents=True, exist_ok=True)
    result = []
    for ch in chapters:
        scene, length = ch["scene"], ch["duration"]
        result.append({**ch, "start_mmss": mmss(ch["start"])})
        shots = [(f"{scene}.jpg", max(0.0, length - 1.3))]
        for x in (extra or {}).get(scene, []):
            sec = x * length if x < 1 else x
            shots.append((f"{scene}_{int(sec)}.jpg", sec))
        for name, sec in shots:
            grab_frame(video, ch["start"] + sec, out / "frames" / name, width)
    (out / "chapters.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--at", action="append", default=[], help="Scene=t1,t2 extra stills")
    ap.add_argument("--width", type=int, default=1600)
    a = ap.parse_args()
    extra = {k: [float(x) for x in v.split(",")] for k, v in (spec.split("=") for spec in a.at)}
    chapters = json.loads(Path("build/chapters.json").read_text(encoding="utf-8"))
    for ch in doc_assets(a.video, chapters, "doc", extra, a.width):
        print(f"{ch['start_mmss']:>6}  {ch['scene']}")


if __name__ == "__main__":
    main()
