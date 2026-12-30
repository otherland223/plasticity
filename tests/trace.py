"""Every requirement that is built needs code and a test. Fails when one is missing or when a name is wrong.

A test names its requirements in a comment behind "def test_...". A source file names them in
a line "Requirements: ...".
python3 tests/trace.py               check
python3 tests/trace.py links FILE    also write a copy with links to code and tests, for the web pages
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "requirements" / "requirements.sdoc"
IDS = r"R-[A-Z]+-\d+(?:, R-[A-Z]+-\d+)*"


def places():
    """(requirement, file, first and last line of the test, or None for a source file)"""
    for f in sorted((ROOT / "tests").glob("test_*.py")):
        text = f.read_text(encoding="utf-8")
        for m in re.finditer(rf"^def test_\w+\(.*\):  # ({IDS})\n(?:(?:[ \t].*)?\n)*", text, re.M):
            first = text.count("\n", 0, m.start()) + 1
            for r in m[1].split(", "):
                yield r, f"tests/{f.name}", (first, first + m[0].rstrip().count("\n"))
    for f in sorted((ROOT / "src").rglob("*")):
        if f.suffix in (".py", ".js") and (m := re.search(rf"^(?:#|//) Requirements: ({IDS})$",
                                                           f.read_text(encoding="utf-8"), re.M)):
            for r in m[1].split(", "):
                yield r, str(f.relative_to(ROOT)), None


def main(copy=None):
    blocks = re.split(r"\n(?=\[)", SOURCE.read_text(encoding="utf-8"))
    need = {m[1]: m[2] for b in blocks if (m := re.match(r"\[REQUIREMENT\]\nUID: (.*)\nSTATUS: (.*)\n", b))}
    found, wrong = list(places()), []
    wrong += [f"{r} in {file} does not exist" for r, file, _ in found if r not in need]
    for r, status in need.items():
        if status != "Draft":
            wrong += [f"{r} has no test"] * (not any(x == r and lines for x, _, lines in found))
            wrong += [f"{r} is named in no source file"] * (not any(x == r and not lines for x, _, lines in found))
    if copy:
        for i, b in enumerate(blocks):
            if m := re.match(r"\[REQUIREMENT\]\nUID: (.*)\n", b):
                b = b.rstrip("\n") + "\nRELATIONS:"
                for r, file, lines in found:
                    if r == m[1]:
                        b += f"\n- TYPE: File\n  VALUE: {file}"
                        b += f"\n  LINE_RANGE: {lines[0]}, {lines[1]}" if lines else ""
                blocks[i] = b + "\n"
        Path(copy).write_text("\n".join(blocks), encoding="utf-8")
    print(f"{len(need)} requirements", *wrong, sep="\n")
    return bool(wrong)


sys.exit(main(sys.argv[2] if sys.argv[1:2] == ["links"] else None))
