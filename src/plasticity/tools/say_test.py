"""Try pronunciations: speak each variant with the voice and print what Whisper hears.

Usage: python -m plasticity.tools.say_test [--voice am_michael] "R-one Zero" "R-one, Zero"
Use the variant that Whisper writes as intended, as spoken= or in the SPOKEN table. A comma often
fixes a name that runs together.
"""
import argparse

from ..vlib.settings import configure
from ..vlib.tts import tts
from .asr_check import SMALL_MODEL, transcriber


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--voice")
    ap.add_argument("--speed", type=float)
    ap.add_argument("text", nargs="+")
    a = ap.parse_args()
    configure(voice=a.voice, speed=a.speed)
    hear = transcriber(SMALL_MODEL)
    for text in a.text:
        print(f"{text!r}\n  -> {hear(tts(text)[0])}\n")


if __name__ == "__main__":
    main()
