# Plasticity

**Explainer videos you can pause and ask, with their fact check attached.**

[![Tests](../../actions/workflows/tests.yml/badge.svg)](../../actions/workflows/tests.yml)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)

<p align="center">
<img src="docs/img/player.webp" width="900" alt="The player, paused at 0:14 in a video about binary search. The viewer asked why all of those cards can go at once. The answer explains it, and has drawn a box around the seven cards that are smaller than 40, an arrow to card 40 and a circle around card 61. Under the video, a beam of 15 lines gets narrower until only 61 is left, and opens again for one million.">
</p>

<sub>A real question and a real answer (Claude Opus 5.6). The label "40 is below 61" partly covers the text "look 1". That happens.</sub>

A normal video file is only pixels and sound. Here, a video travels in a folder, called a bundle, with its script, its sources, its code, the place of every object on the screen, and the record of its fact check. So a viewer can stop at any moment, ask "why can all of those go at once?", and get an answer that points at the right cards. And everybody can read what the reviewers objected to.

Plasticity is the word for how the brain changes its connections when it learns.

You write the video yourself, as Python code for [Manim](https://www.manim.community), alone or with a coding agent. This project adds the voice, the check, the folder and the player.

## Why

A good explainer video takes you along at its own speed. That is also its weakness: when you lose the thread at 0:14, it goes on. You can search, or ask a chatbot, but neither knows what you were looking at.

More and more of these videos are made with AI. They look convincing even when they are wrong, and a viewer cannot see what was checked.

The two problems have the same cause. What the author knew is gone once the video is a file. If it stays with the video, a model can answer from it and a reader can check it.

In the example video, the voice first said: "Forty is too small, so the whole left half is out." Two AI reviewers went through the script and the pictures. One of them objected that this skips the reason, which is that the list is sorted. A beginner would not know that the trick fails on an unsorted list. The line was changed, and [the objection is on record](examples/binary_search/review/round1/ADJUDICATION.md).

## Try it

You need a clone of this repository, [uv](https://docs.astral.sh/uv/), `ffmpeg`, cairo and pango. On Ubuntu or Debian:

```sh
sudo apt install ffmpeg libcairo2-dev libpango1.0-dev pkg-config
```

Make the example video, pack it, and open the player:

```sh
uv sync --extra anthropic
uv run plasticity render examples/binary_search/video.py -q m --tts stub
uv run plasticity bundle examples/binary_search/video.py
uv run plasticity serve examples/binary_search/bundle
```

Then open http://localhost:8420. Rendering took 10 seconds on a desktop computer. `--tts stub` puts a tone where the voice would be, so you need no speech model for a first look.

Watching needs no key. **Asking needs a language model:**

| Start `serve` with | You need |
|---|---|
| nothing, for Claude | `ANTHROPIC_API_KEY`, or a login with [`ant auth login`](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart) |
| `--llm claude-cli` | [Claude Code](https://claude.com/claude-code) with your own login. Only for yourself, on your own computer |
| `--llm openai:<model>` | `uv sync --extra openai` and `OPENAI_API_KEY`. For Ollama, vLLM and other local servers set `OPENAI_BASE_URL` |

All live tests so far ran with `claude-cli`. The other two were tested with simulated replies only. If one fails for you, please open an issue.

## Asking the video

Pause and type, or press `/`. With your question, the model gets the frame you see, the names and places of the objects in it, what was said around that moment, the code of the scene, the script, the sources and the record of the fact check.

That is why it can point. It asks for a box around `cards[7]`, and the player knows where this card is at 0:14. Times in an answer are buttons that play the video from there. The model is told to say when something does not come from the video.

When another moment explains it better, the model puts that moment on a board: it plays in the large picture area, stops, and gets notes in the free space around it, each with a line to its object. It can also show two moments side by side. The picture where you paused waits in the corner, and `Esc` brings it back.

There are [20 test questions](examples/binary_search/questions.json) about the example. Some assume something false, and one tells the model to ignore its instructions. On 30 December 2026 Claude Opus 5.6 passed all 20, and the first words came after 1.7 seconds (median). [All questions, answers and verdicts](examples/binary_search/eval.json) are in the repository. The judge was the same model, so read some of them yourself.

The beam under the video is its map. In the example it shows the cards that can still be the right one: 15 at the start, fewer after each look, then only 61. In the second scene it opens again, because the video goes on to longer lists. Move the mouse over it to see the frame of any moment.

<details>
<summary>Voice, web search, and watching on a phone</summary>

- **Voice.** After `uv sync --extra voice` (about 6 GB), answers can be read aloud with Kokoro, and Whisper understands spoken questions. Both run on your computer. Once an answer was written, its first three sentences were ready to play after 0.27 seconds on a GeForce RTX 5070 Ti, and after 2.7 seconds on a busy Ryzen 7 9800X3D without the GPU (medians, 27 December 2026).
- **Web search** is off until you tick it. Only pages that the search really returned become links.
- **Other devices.** `--host 0.0.0.0` opens the player to your local network and prints a secret address with a QR code. The connection is not encrypted. Browsers allow the microphone only on the computer itself, so on a phone you type.

</details>

## The fact check

`uv run plasticity review video.py` looks for mistakes before you publish.

1. Two AI reviewers search at the same time. One knows your goals, your sources and the code. The other gets only what a viewer gets: the words and the pictures.
2. A third AI decides on each finding. It is not told which reviewer a finding came from. The wording can still give it away.
3. You make the changes and render again. `--recheck` then asks a new reviewer whether each required change was really made, and looks for new problems.

The record goes into the folder with the video, and the player links to it. [This is the current one of the example.](examples/binary_search/review/ADJUDICATION.md)

For the example, the reviewers made 6 findings. 5 were accepted and led to 8 changes. One was that the cards went dark before the voice had said why. A new reviewer then confirmed all 8 changes, with the moment in the video for each. The check cost 0.74 US dollars and one re-check 0.19, at API prices.

**No human expert is part of this.** The reviewers are language models. They share blind spots, and a video without open findings can still be wrong. You get a record that you can check, not a guarantee.

## Your own video

A video is a Python file with one class for each scene. Save this as `mine/video.py`:

```python
"""Three sorted numbers."""

from plasticity.vlib import *

configure(stages_long=["A sorted list"], strip=False)


class S01_List(Base):
    stage = 0  # the first title in stages_long

    def construct(self):
        self.header()
        cards = VGroup(*[box(str(n), 0.8, 0.9) for n in (3, 8, 12)]).arrange(RIGHT)
        self.say("Here are three numbers.")
        self.play(FadeIn(cards))
        self.say("They are sorted: each one is larger than the one before.")
        self.end()
```

```sh
uv run plasticity render mine/video.py -q l --tts stub
uv run plasticity bundle mine/video.py
uv run plasticity serve mine/bundle
```

`self.say` shows a caption, speaks it, and waits for the line before it. The first line of the file is the title. The player knows the objects by the names of your variables, here `cards`.

For a real voice leave out `--tts stub`. It needs `uv sync --extra voice` and `espeak-ng`. For the fact check write a [`review/brief.md`](examples/binary_search/review/brief.md) with the audience and the goals. For a map that fits your topic write a [`journey.json`](examples/binary_search/journey.json). `uv run plasticity --help` lists all commands.

## What exists already

**Asking a video.**

- [ALIVE](https://arxiv.org/abs/2512.20858) lets you pause recorded lectures and ask by text or voice, all on your own computer.
- [Generative Lecture](https://arxiv.org/abs/2512.21796) adds a copy of the teacher that answers and changes the picture.
- [Untwist](https://arxiv.org/abs/2508.17160) answers questions about a region that you mark.
- [The "Huh?" button](https://arxiv.org/abs/2412.14201) explains the last moment again.

They work with videos that exist already, which is a big advantage. This project works only with videos made for it. In exchange, it does not have to guess what is in the picture.

**Making a video.**

- [Code2Video](https://github.com/showlab/Code2Video), [TheoremExplainAgent](https://github.com/TIGER-AI-Lab/TheoremExplainAgent) and [Generative Manim](https://github.com/marcelo-earth/generative-manim) write the animation for you from a topic. This project does not.
- [manim-voiceover](https://www.manim.community/plugin/manim-voiceover/) also puts speech into Manim code, and offers more voices. `self.say` exists because the player needs the exact time of every line and the place of every object.

If you only want to make a video, plain Manim is simpler.

## Limits

- Version 0.x, one example of about a minute, one maintainer. Formats can still change.
- Answers can be wrong, and drawings can cover something.
- A video can carry hidden instructions for the model in its texts. [What that can and cannot do](SECURITY.md)
- Tested on Linux with Chromium, and by hand with Firefox. Not on Windows, macOS, Safari or a real phone.
- The player is for you and your local network, not for the open internet.

What leaves your computer: the paused frame, your questions, the answers before them and the texts in the folder go to the model you choose. If Claude declines a question by mistake, another Claude model can answer it. With a local model, nothing leaves your computer.

## How it was made

The maintainer set the goal, made the decisions and tried the results. AI agents (Claude Code) wrote the code, the tests and this page. Before publication, four more AI agents reviewed the repository. They found, among other things, that the re-check could report success although nothing had been repaired. [What changed](CHANGES.md)

`tests/check.sh` runs the quick checks. `uv run pytest` runs everything, with a real render and a real browser.

Licence: [MIT](LICENSE). The font Fira Sans has its own open licence, [OFL](src/plasticity/player/static/fonts/OFL.txt).
