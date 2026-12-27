"""Voice <-> text check: transcribe every narration clip with Whisper and diff it against the
intended spoken text and the on-screen caption.

Usage (from the project directory):  python -m explainer.tools.asr_check [script.jsonl] > review/asr.md

Every word-level difference is listed, not only lines above an error-rate threshold: one garbled
word in a 30-word line (e.g. "n eight n's" heard as "and ... ends") is only ~4% WER and used to slip
through. Harmless differences are normalised away first: digits vs number words ("22" / "twenty two",
"20%" / "twenty percent"), letter-digit names ("n8n" / "n eight n"), spelled acronyms ("C I" / "CI",
"P Rs" / "PRs"), and spacing, hyphens and apostrophes inside a word ("allow list", "non-profit", "ad's").
What remains is real or worth a listen; Whisper also mishears names, so judge each one.
"""
import difflib
import os
import re
import sys

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from ..script_log import latest_rows

ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen " \
       "sixteen seventeen eighteen nineteen".split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def num_words(n):
    """Integer 0..999999 as English words (no 'and'), the way Kokoro reads digits."""
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("" if n % 10 == 0 else " " + ONES[n % 10])
    if n < 1000:
        return ONES[n // 100] + " hundred" + ("" if n % 100 == 0 else " " + num_words(n % 100))
    return num_words(n // 1000) + " thousand" + ("" if n % 1000 == 0 else " " + num_words(n % 1000))


def _digits(m):
    t = m.group(0)
    if "." in t:  # 7.0.2, 125.7 -> digit by digit around the dots
        return " point ".join(" ".join(num_words(int(c)) for c in part) if len(part) > 3 else num_words(int(part))
                              for part in t.split(".") if part)
    n = int(t)
    if 1900 <= n <= 2099:  # years: twenty twenty-six
        return num_words(n // 100) + " " + (num_words(n % 100) if n % 100 >= 10 else "oh " + num_words(n % 100))
    return num_words(n) if n < 1000000 else " ".join(num_words(int(c)) for c in t)


def norm(s):
    """Lowercase word list with digits spelled out and spelled acronyms joined."""
    s = s.lower().replace("’", "'").replace("%", " percent")
    s = re.sub(r"(?<![a-z0-9])\.(?=[a-z])|(?<=[a-z])\.(?=[a-z])", " dot ", s)  # agents.md, .ts -> dot
    s = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", s)          # n8n -> n 8 n
    s = re.sub(r"\d+(?:\.\d+)*", _digits, s)
    s = re.sub(r"\b([a-z])-(?=[a-z]\b)", r"\1 ", s)                    # R-L-H-F -> R L H F
    s = re.sub(r"[^a-z' ]+", " ", s)
    out, run = [], False
    for w in s.split():
        single = len(w) == 1
        if single and run:          # join runs of single letters: c i -> ci, l l m -> llm
            out[-1] += w
            continue
        if run and re.fullmatch(r"[a-z]s|'s", w) and len(out[-1]) <= 3:   # p rs -> prs
            out[-1] += w.strip("'")
            run = False
            continue
        run = single and w not in ("a",)
        out.append(w)
    return " ".join(out).replace("pre trained", "pretrained").replace("pre training", "pretraining").split()


def squash(words):
    return "".join(words).replace("'", "")


def diffs(ref, hyp):
    """Word-level differences that survive squashing spaces/apostrophes (allow list == allowlist)."""
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=ref, b=hyp, autojunk=False).get_opcodes():
        if op != "equal" and squash(ref[i1:i2]) != squash(hyp[j1:j2]):
            out.append((" ".join(ref[i1:i2]), " ".join(hyp[j1:j2])))
    return out


def heard_wrong(ref, hyp, cap):
    """Differences from the intended speech that the caption doesn't explain either.
    A spoken= respelling (JSON -> "Jason", YAML -> "yammel") is transcribed back in the caption's
    form, so heard words that match the caption are fine."""
    if not cap:
        return diffs(ref, hyp)
    cap_s = " " + " ".join(cap) + " "
    return [(a, b) for a, b in diffs(ref, hyp) if not (b and f" {b} " in cap_s)]


SMALL_MODEL = "openai/whisper-small.en"
CONFIRM_MODEL = "openai/whisper-large-v3-turbo"


def transcriber(model):
    """A function: path of a sound file -> the text Whisper hears."""
    import torch
    from transformers import pipeline
    cpu = os.environ.get("EXPLAINER_DEVICE") == "cpu" or not torch.cuda.is_available()
    asr = pipeline("automatic-speech-recognition", model=model, device=-1 if cpu else 0)

    def hear(path):
        audio, sr = sf.read(path)
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        audio = resample_poly(audio, 16000, sr).astype(np.float32)
        return asr({"raw": audio, "sampling_rate": 16000})["text"].strip()

    return hear


def wer(ref, hyp):
    sm = difflib.SequenceMatcher(a=ref, b=hyp, autojunk=False)
    errs = sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in sm.get_opcodes() if op != "equal")
    return errs / max(1, len(ref))


def main():
    rows = latest_rows(sys.argv[1] if len(sys.argv) > 1 else "script.jsonl")
    hear = transcriber(SMALL_MODEL)
    flagged, diverge = [], []
    for r in rows:
        heard = hear(r["audio"])
        ref, hyp = norm(r["spoken"]), norm(heard)
        d = heard_wrong(ref, hyp, norm(r["caption"] or ""))
        if d:
            flagged.append((r, heard, wer(ref, hyp), d))
        cap = (r["caption"] or "").replace("\n", " ")
        if cap and squash(norm(cap)) != squash(norm(r["spoken"])):
            diverge.append((r, cap))
    if flagged:  # second opinion from a larger model, only on flagged lines (cheap)
        hear = transcriber(CONFIRM_MODEL)
        confirmed = []
        for r, heard, e, d in flagged:
            heard2 = hear(r["audio"])
            d2 = heard_wrong(norm(r["spoken"]), norm(heard2), norm(r["caption"] or ""))
            both = [x for x in d if any(x[0] == y[0] for y in d2)]
            confirmed.append((r, heard, e, d, heard2, both))
        flagged = confirmed
    flagged.sort(key=lambda x: (-len(x[5]), -len(x[3])))
    print(f"# Voice / text check\n\n{len(rows)} narration lines, Whisper small.en. Every remaining word "
          f"difference is listed (digits, acronym spelling, spacing and apostrophes are normalised away).\n")
    print(f"## Audio doesn't match intended text ({len(flagged)} lines)\n")
    print("BOTH MODELS = a second, larger Whisper heard the same difference: almost always a real TTS problem, fix it\n"
          "(spoken= or SPOKEN table, then say_test). 'small model only' is usually a Whisper slip; skim it.\n")
    for r, heard, e, d, heard2, both in flagged:
        ds = " · ".join(f"**{a or '∅'}** → **{b or '∅'}**" for a, b in d)
        tag = "BOTH MODELS" if both else "small model only"
        print(f"- **{r['scene']} @{r['t']:.0f}s** [{tag}] ({ds}), WER {e:.2f}  `{r['audio']}`\n"
              f"  - intended: {r['spoken']}\n  - heard:    {heard}\n"
              f"  - heard ({CONFIRM_MODEL.split('/')[-1]}): {heard2}")
    print(f"\n## Caption differs from voice ({len(diverge)})\n")
    print("Check each for a difference in MEANING (not just wording).\n")
    for r, cap in diverge:
        print(f"- **{r['scene']} @{r['t']:.0f}s**\n  - caption: {cap}\n  - voice:   {r['spoken']}")


if __name__ == "__main__":
    main()
