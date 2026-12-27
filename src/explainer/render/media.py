"""Thin wrappers around the ffmpeg and ffprobe binaries."""

import json
import subprocess


def ffmpeg(*args):
    cmd = ["ffmpeg", "-y", "-nostdin", "-v", "error", *map(str, args)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError(f"ffmpeg failed: {' '.join(cmd)}\n{p.stderr.strip()}")


def streams(path):
    """{'video': {...}, 'audio': {...}} with ffprobe's fields for the first stream of each type."""
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)],
                         check=True, capture_output=True, text=True).stdout
    found = {}
    for s in json.loads(out)["streams"]:
        found.setdefault(s["codec_type"], s)
    return found


def duration(path, kind="video"):
    return float(streams(path)[kind]["duration"])


def grab_frame(video, t, out, width=None):
    """Save the frame at `t` seconds as an image."""
    scale = ["-vf", f"scale={width}:-1"] if width else []
    ffmpeg("-ss", f"{max(0.0, t):.3f}", "-i", video, "-frames:v", "1", *scale, "-q:v", "3", out)
