# Guide

## Use the player

Press `/` to type a question, and `Esc` to continue the video.

- **Times** in an answer are buttons. Click one to play the video from there.
- **The board** shows a different moment, or two side by side, with notes. Press `Esc` to go back to your picture.
- **A changed picture** plays step by step when you ask "what if" or "what happens when". The numbers and the arrow keys go to one step. The AI makes it for your question, and nobody checked its facts.
- **The map** below the video shows the topic. In the example, it shows how many cards can still be the correct one. Move the mouse along it to see each moment.

## Make your own video

1. Save this code as `mine/video.py`. A video is a Python file with one class for each scene.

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

2. Make the video and the bundle, and start the player:

   ```sh
   uv run plasticity render mine/video.py -q l --tts stub
   uv run plasticity bundle mine/video.py
   uv run plasticity serve mine/bundle
   ```

The first line of the file is the title. `self.say` waits for the last sentence to end, then shows and speaks the new one. The model knows the objects by the names of your variables, here `cards`.

You can add these parts:

| Part | What to do |
|---|---|
| A real voice | Install `espeak-ng` and run `uv sync --extra voice`. Then do not use `--tts stub`. |
| A fact check | Write a [`review/brief.md`](../examples/binary_search/review/brief.md) with the audience and the goals. |
| A map of your topic | Write a [`journey.json`](../examples/binary_search/journey.json). |

The command `uv run plasticity --help` shows all commands.

## Voice, web search and other devices

**Voice.** Install the voice package with `uv sync --extra voice`. It needs approximately 6 GB. Then Kokoro reads the answers aloud, and Whisper changes your spoken questions into text. Both operate on your computer.

The table shows the median time from the end of a written answer until its first three sentences were ready to play. The date of the test was 27 December 2026.

| Computer | Time |
|---|---|
| GeForce RTX 5070 Ti | 0.27 seconds |
| Ryzen 7 9800X3D without the GPU, with other programs in operation | 2.7 seconds |

**Web search.** The web search is off until you select it. The player makes links only to pages that the search found.

**Other devices.** The option `--host 0.0.0.0` opens the player to your local network. The command shows a secret address and a QR code. The connection is not encrypted. Browsers permit the microphone only on the computer that runs the player. On a phone, type your questions.
