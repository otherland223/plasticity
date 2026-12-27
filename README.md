# explainer (working name)

A local-first pipeline for narrated, Manim-based technical explainer videos. Early work in progress:
so far it renders a scene file into one
narrated video and packs it into a bundle.

```bash
uv sync                    # add --extra voice for the local Kokoro voice
uv run explainer render examples/binary_search/video.py -q l --tts stub
```

You need Python 3.12, `ffmpeg`, cairo and pango. LaTeX is needed only for scenes that use formulas, and
`espeak-ng` only for the Kokoro voice. `--tts stub` replaces the voice with a tone of about the right
length, so drafts and CI need no model.

A render writes the video, `build/chapters.json` (start of each scene) and `build/narration.jsonl`
(every spoken line, with `t_abs`, its time in the final video).

## Bundle

`uv run explainer bundle video.py` packs the last render into one folder with everything a player needs to
answer questions about the video: the video, captions, narration in absolute time, one keyframe per chapter,
the scene source, and `anchors.json`, the place on screen of each named object and when it is there. It adds
`review/brief.md`, `review/ADJUDICATION.md`, `review/sources.json` and `doc/<name>.html` if they exist.

The names of the objects are the variable names in `construct()`. An object has no box while it moves.
`explainer validate <folder>` checks a bundle against
[the schema](src/explainer/bundle/schema.json) and against the video itself.

Tests: `uv run pytest`

## AI help

This project is written with the help of an AI coding assistant (Claude).

## Licence

MIT, see [LICENSE](LICENSE).
