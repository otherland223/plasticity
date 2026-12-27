# explainer (working name)

A local-first pipeline for narrated, Manim-based technical explainer videos. Early work in progress:
so far it renders a scene file into one narrated video.

```bash
uv sync                    # add --extra voice for the local Kokoro voice
uv run explainer render examples/binary_search/video.py -q l --tts stub
```

You need Python 3.12, `ffmpeg`, cairo and pango. LaTeX is needed only for scenes that use formulas, and
`espeak-ng` only for the Kokoro voice. `--tts stub` replaces the voice with a tone of about the right
length, so drafts and CI need no model.

A render writes the video, `build/chapters.json` (start of each scene) and `build/narration.jsonl`
(every spoken line, with `t_abs`, its time in the final video).

Tests: `uv run pytest`

## AI help

This project is written with the help of an AI coding assistant (Claude).

## Licence

MIT, see [LICENSE](LICENSE).
