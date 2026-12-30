# Plasticity

**Pause an explainer video, ask a question, and see the answer in the picture.**

[![Tests](../../actions/workflows/tests.yml/badge.svg)](../../actions/workflows/tests.yml)
[![Requirements](https://img.shields.io/badge/requirements-33-blue)](https://otherland223.github.io/plasticity/requirements/)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)

<p align="center">
<img src="docs/img/player.webp" width="900" alt="The player is paused at 0:14 in a video about binary search. The viewer asked why all of those cards can go at once. The answer gives the reason. The model drew a box around the seven cards that are smaller than 40, an arrow to card 40, and a circle around card 61. Below the video, a beam of 15 lines becomes narrow until only 61 is left. Then it opens again for one million.">
</p>

<sub>This is a real question with a real answer from Claude Opus 5.6. [Try more recorded answers in your browser.](https://otherland223.github.io/plasticity/) The label "40 is below 61" covers a part of the text "look 1". This can occur.</sub>

Plasticity makes explainer videos and plays them. Pause a video at any time and ask about the picture. A language model answers. It can draw on the picture, change the picture step by step, or show a different moment.

This works because each video has a folder with its background: the script, the sources, the code, the positions of named objects, and the record of a fact check. This folder is called a **bundle**.

You write the video in Python with [Manim](https://www.manim.community), alone or with a coding agent. Plasticity adds the voice, the fact check, the bundle and the player.

## Why

A chatbot does not have the script, the sources or the code of the video. And when AI helps to make a video, you cannot see which facts were checked. A bundle solves both problems: the model can use it, and you can read it.

## Try it

You need [uv](https://docs.astral.sh/uv/) and some system packages. On Ubuntu or Debian:

```sh
sudo apt install ffmpeg libcairo2-dev libpango1.0-dev pkg-config
```

Make the example video and start the player:

```sh
git clone https://github.com/otherland223/plasticity && cd plasticity
uv sync --extra anthropic
uv run plasticity render examples/binary_search/video.py -q m --tts stub
uv run plasticity bundle examples/binary_search/video.py
uv run plasticity serve examples/binary_search/bundle
```

Open http://localhost:8420. The option `--tts stub` replaces the voice with a tone, so you do not need a speech model. For the look of the pictures here, also install the font [Fira Sans](https://fonts.google.com/specimen/Fira+Sans).

You can watch without a key. To ask questions, you need a model:

| Option for `serve` | What you need |
|---|---|
| none (Claude) | `ANTHROPIC_API_KEY`, or a login with [`ant auth login`](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart) |
| `--llm claude-cli` | [Claude Code](https://claude.com/claude-code) with your own login, only for yourself |
| `--llm openai:<model>` | `uv sync --extra openai` and `OPENAI_API_KEY`. For a local server, set `OPENAI_BASE_URL`. |

Only `claude-cli` was tested with a real model. The other two were tested with simulated answers.

The [guide](docs/guide.md) tells you how to make your own video, use a real voice, and watch on a phone.

## The fact check

`uv run plasticity review video.py` looks for errors before you publish.

1. Two AI reviewers examine the video. One knows your sources and goals. The other sees only what a viewer sees.
2. A third AI decides about each problem.
3. You repair the video. With `--recheck`, a new reviewer examines each repair.

In the example, the first script said: "Forty is too small, so the whole left half is out." A reviewer found that the reason was missing: the list is sorted. [The record](examples/binary_search/review/round1/ADJUDICATION.md) shows all problems of the first round. [A second round](examples/binary_search/review/ADJUDICATION.md) found more.

The second round found 6 problems and accepted 5. It cost 0.74 US dollars, and the re-check cost 0.19.

**No human expert checks the facts.** All reviewers are language models and can miss the same error.

## How good are the answers?

Claude Opus 5.6 passed all [20 test questions](examples/binary_search/questions.json) on 30 December 2026. The first words came after 1.7 seconds (median). The same model judged the answers, so [read some of them](examples/binary_search/eval.json).

## Limits

- This is version 0.x with one example video of one minute. The file formats can change.
- The player works only with videos that you make with Plasticity.
- Answers can be wrong, and so can changed pictures. Drawings can cover a part of the picture.
- A picture can only change if it stood still when you paused. Photos and 3D scenes cannot change.
- Automatic tests use Linux and Chromium. Firefox was tried by hand. There were no tests on Windows, macOS, Safari or a real phone.
- Do not open the player to the internet. [SECURITY.md](SECURITY.md) gives the reasons.
- The paused picture, the conversation and the texts of the bundle go to the model that you select. With a local model, they stay on your computer.

## Related work

[ALIVE](https://arxiv.org/abs/2512.20858), [Generative Lecture](https://arxiv.org/abs/2512.21796), [Untwist](https://arxiv.org/abs/2508.17160) and the ["Huh?" button](https://arxiv.org/abs/2412.14201) answer questions about videos that exist already. Plasticity cannot do this. But it gets the names and positions of the objects that do not move.

[Code2Video](https://github.com/showlab/Code2Video), [TheoremExplainAgent](https://github.com/TIGER-AI-Lab/TheoremExplainAgent) and [Generative Manim](https://github.com/marcelo-earth/generative-manim) write the animation for you. Plasticity does not. [manim-voiceover](https://www.manim.community/plugin/manim-voiceover/) also adds speech to Manim and has more voices.

## How it was made

The maintainer set the goal, made the decisions and tried the results. AI agents (Claude Code) wrote the code, the tests and this page. Four more AI agents reviewed the repository. [CHANGES.md](CHANGES.md) lists the changes.

`tests/check.sh` does the quick checks, and `uv run pytest` does the other tests. Tests with a real model or voice are off by default.

Licence: [MIT](LICENSE). The font Fira Sans uses the [OFL](src/plasticity/player/static/fonts/OFL.txt). "Plasticity" means that the brain changes its connections when it learns.
