"""The text of a release, from CHANGES.md. Usage: python3 tests/notes.py 0.1.0"""

import re
import sys
from pathlib import Path

text = (Path(__file__).resolve().parents[1] / "CHANGES.md").read_text(encoding="utf-8")
found = re.search(rf"^## {re.escape(sys.argv[1])}, (.*)\n(.*?)(?=^## |\Z)", text, re.M | re.S)
if not found or "not released" in found[1]:
    sys.exit(f"CHANGES.md needs a part '## {sys.argv[1]}, <date>'")
print(found[2].strip())
