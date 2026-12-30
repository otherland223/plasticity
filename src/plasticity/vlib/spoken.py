"""Caption text -> text that the voice reads correctly."""

import re

# (regex, replacement), applied in order. A video adds its own with SPOKEN.extend([...]).
SPOKEN = [
    (r"\n", " "),
    (r"~", "about "),
    (r"(\d)\s*×", r"\1 times"),
    (r"×", " times "),
    (r"\bo1\b", "o-one"),
    (r"\bMLP\b", "M L P"),
    (r"\bMCP\b", "M C P"),
    (r"\bRLHF\b", "R L H F"),
    (r"\bDPO\b", "D P O"),
    (r"\bRLAIF\b", "R L A I F"),
    (r"\bHTML\b", "H T M L"),
    (r"\bPII\b", "P I I"),
    (r"\bLLM\b", "L L M"),
    (r"\bGPUs\b", "G P Us"),
    (r"\bpretrained\b", "pre-trained"),
    (r"\bpretraining\b", "pre-training"),
    (r"Byte-Pair Encoding", "byte pair encoding"),
]


def speakable(text):
    for pattern, replacement in SPOKEN:
        text = re.sub(pattern, replacement, text)
    return re.sub(r"\s+", " ", text).strip()
