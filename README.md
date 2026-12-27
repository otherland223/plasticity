# explainer (working name)

A local-first pipeline for narrated, Manim-based technical explainer videos. Early work in progress:
so far it renders a scene file into one
narrated video, reviews its facts, and packs it into a bundle.

```bash
uv sync                    # add --extra voice for the local Kokoro voice
uv run explainer render examples/binary_search/video.py -q l --tts stub
```

You need Python 3.12, `ffmpeg`, cairo and pango. LaTeX is needed only for scenes that use formulas, and
`espeak-ng` only for the Kokoro voice. `--tts stub` replaces the voice with a tone of about the right
length, so drafts and CI need no model.

A render writes the video, `build/chapters.json` (start of each scene) and `build/narration.jsonl`
(every spoken line, with `t_abs`, its time in the final video).

## Fact review

`uv run explainer review video.py` looks for errors in the last render (a draft is enough):

1. Two AI reviewers search for problems at the same time. One knows the brief, the sources and the scene code. The
   other gets only what a viewer gets: the narration and one frame per line.
2. A third AI decides on every finding. It does not know which reviewer a finding came from.
3. The result is `review/ADJUDICATION.md`: every finding, the decision, the reason, the evidence, and the list of
   changes. It goes into the bundle, so viewers can read it too.

You make the changes, render again, and run `explainer review video.py --recheck`: a new reviewer checks the changed
lines. `explainer bundle` warns if the narration is not the one that was reviewed. The review needs `review/brief.md`
([example](examples/binary_search/review/brief.md), and
[the review of that example](examples/binary_search/review/ADJUDICATION.md)). No human expert is part of it, and errors can remain.

| `--llm` | Needs | Web search |
|---|---|---|
| `anthropic` (default) | `uv sync --extra anthropic`, then `ant auth login` or `ANTHROPIC_API_KEY` ([`ant` CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)) | yes |
| `openai:<model>` | `uv sync --extra openai`, `OPENAI_API_KEY`; for Ollama, vLLM and others `OPENAI_BASE_URL` | no, and the report says so |
| `claude-cli` | the `claude` command and your own login; for personal use on your own machine | yes |

## Bundle

`uv run explainer bundle video.py` packs the last render into one folder with everything a player needs to
answer questions about the video: the video, captions, narration in absolute time, one keyframe per chapter,
the scene source, and `anchors.json`, the place on screen of each named object and when it is there. It adds
`review/brief.md`, `review/ADJUDICATION.md`, `review/sources.json` and `doc/<name>.html` if they exist.

The names of the objects are the variable names in `construct()`. An object has no box while it moves.
`explainer validate <folder>` checks a bundle against
[the schema](src/explainer/bundle/schema.json) and against the video itself.

Tests: `uv run pytest`. The tests make no model calls, except `tests/test_contract.py` when you set
`EXPLAINER_CONTRACT`.

## AI help

This project is written with the help of an AI coding assistant (Claude).

## Licence

MIT, see [LICENSE](LICENSE).
