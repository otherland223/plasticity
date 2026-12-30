"""Render the scenes of a Manim file and join them into one narrated video.

Each scene's sound ends with its last voice clip, before the picture does. Joined as they are, the
voice would run ahead a little more with every scene. So each scene's sound is padded to the exact
length of its picture as PCM, and encoded only once, after joining.

@relation(R-VID-1, scope=file)
"""

import json
import os
import subprocess
import sys
from pathlib import Path

from ..script_log import absolute_rows, latest_rows
from .media import duration, ffmpeg, streams

QUALITIES = {"l": "480p15", "m": "720p30", "h": "1080p60", "k": "2160p60"}
RATE = 48000
MAX_AV_GAP = 0.1  # seconds


def render_scenes(scene_file, quality, scenes=(), tts=None, verbose=False):
    """Run Manim in the project directory. Without `scenes`, render all and drop clips of removed scenes."""
    project = scene_file.parent
    clips = project / "media" / "videos" / scene_file.stem / QUALITIES[quality]
    if not scenes:
        (project / "script.jsonl").unlink(missing_ok=True)
        for old in clips.glob("*.mp4"):
            old.unlink()
        for old in (project / "build" / "scenes").glob("*.json"):
            old.unlink()
    env = dict(os.environ)
    if tts:
        env["PLASTICITY_TTS"] = tts
    cmd = [sys.executable, "-m", "manim", "render", f"-q{quality}", "--disable_caching", "--media_dir", "media",
           scene_file.name, *(scenes or ["-a"])]
    if verbose:
        subprocess.run(cmd, cwd=project, env=env, check=True)
    else:
        done = subprocess.run(cmd, cwd=project, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if done.returncode:
            raise RuntimeError(f"Manim failed:\n{done.stdout[-4000:]}")
    found = sorted(clips.glob("*.mp4"))
    if not found:
        raise RuntimeError(f"Manim wrote no clips to {clips}")
    return found


def join(clips, out, work):
    """Join the clips into `out`. Returns the chapters: scene, start and duration in seconds."""
    work.mkdir(parents=True, exist_ok=True)
    chapters, videos, audios, start = [], [], [], 0.0
    for clip in clips:
        clip = clip.resolve()
        info = streams(clip)
        length = float(info["video"]["duration"])
        # sample positions come from absolute times, so rounding cannot add up over many scenes
        samples = round((start + length) * RATE) - round(start * RATE)
        wav = (work / f"{clip.stem}.wav").resolve()
        source = ["-i", clip] if "audio" in info else ["-f", "lavfi", "-i", f"anullsrc=r={RATE}:cl=stereo"]
        ffmpeg(*source, "-map", "0:a", "-af", f"aresample={RATE},apad=whole_len={samples},atrim=end_sample={samples}",
               "-ac", "2", "-c:a", "pcm_s16le", wav)
        videos.append(clip)
        audios.append(wav)
        chapters.append({"scene": clip.stem, "start": round(start, 3), "duration": round(length, 3)})
        start += length

    lists = []
    for name, files in (("video.txt", videos), ("audio.txt", audios)):
        quoted = [str(f).replace("'", r"'\''") for f in files]
        (work / name).write_text("".join(f"file '{q}'\n" for q in quoted), encoding="utf-8")
        lists += ["-f", "concat", "-safe", "0", "-i", work / name]
    # -16 LUFS is the usual loudness for speech; the raw voice is much quieter
    # loudnorm works in 0.1 s blocks and lengthens the sound to a full block, so trim it afterwards
    ffmpeg(*lists, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
           "-af", f"loudnorm=I=-16:TP=-1.5:LRA=11,atrim=end={start:.6f}",
           "-ar", RATE, "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out)
    return chapters


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def render(scene_file, out=None, quality="h", scenes=(), tts=None, verbose=False):
    """Render and join. Writes the video, build/chapters.json and build/narration.jsonl."""
    scene_file = Path(scene_file).resolve()
    if not scene_file.is_file():
        raise FileNotFoundError(scene_file)
    project = scene_file.parent
    out = Path(out).resolve() if out else project / f"{scene_file.stem}.mp4"
    build = project / "build"

    clips = render_scenes(scene_file, quality, scenes, tts, verbose)
    chapters = join(clips, out, build / "stitch")
    video, audio = duration(out), duration(out, "audio")
    if abs(video - audio) > MAX_AV_GAP:
        raise RuntimeError(f"{out}: video is {video:.2f} s but audio is {audio:.2f} s")

    log = project / "script.jsonl"
    rows = absolute_rows(latest_rows(log), chapters) if log.exists() else []
    (build / "chapters.json").write_text(json.dumps(chapters, indent=1) + "\n", encoding="utf-8")
    write_jsonl(build / "narration.jsonl", rows)
    (build / "render.json").write_text(json.dumps({"video": os.path.relpath(out, project)}) + "\n", encoding="utf-8")
    return {"out": out, "video": video, "audio": audio, "chapters": chapters, "narration": rows, "clips": clips}
