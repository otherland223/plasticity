"""Every requirement that is built needs code and a test. Fails when one is missing or when a marker is wrong.

The links are the markers of StrictDoc, such as "@relation" with (R-ASK-1, scope=function). StrictDoc makes the links
on the web pages from them. It reads them only in some places and ignores all others without a word:
- Python: in the docstring of the file (scope=file), the class (scope=class) or the function (scope=function).
- JavaScript and CSS: in a comment at the start of a line (scope=file, or range_start and range_end).
"""
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "requirements" / "requirements.sdoc"
MARK = r"@relation\((R-[A-Z]+-\d+(?:, R-[A-Z]+-\d+)*), scope=(\w+)\)"
SCOPES = {ast.Module: "file", ast.ClassDef: "class", ast.FunctionDef: "function", ast.AsyncFunctionDef: "function"}


def markers(path, text):
    """The (requirements, scope) that StrictDoc sees in a file."""
    if path.suffix == ".py":
        for node in ast.walk(ast.parse(text)):
            if type(node) in SCOPES:
                for ids, scope in re.findall(rf"^\s*{MARK}$", ast.get_docstring(node) or "", re.M):
                    if scope == SCOPES[type(node)]:
                        yield ids.split(", "), scope
    else:
        for ids, scope in re.findall(rf"^(?://|/\*) {MARK}(?: \*/)?$", text, re.M):
            if scope in ("file", "range_start", "range_end"):
                yield ids.split(", "), scope


def main():
    blocks = re.split(r"\n(?=\[)", SOURCE.read_text(encoding="utf-8"))
    need = {m[1]: m[2] for b in blocks if (m := re.match(r"\[REQUIREMENT\]\nUID: (.*)\nSTATUS: (.*)\n", b))}
    code, tests, wrong = set(), set(), []
    for path in sorted([*(ROOT / "src").rglob("*.*"), *(ROOT / "tests").glob("test_*.py")]):
        if path.suffix not in (".py", ".js", ".css"):
            continue
        name, text = path.relative_to(ROOT), path.read_text(encoding="utf-8")
        found = list(markers(path, text))
        if len(found) != text.count("@relation("):
            wrong.append(f"{name}: StrictDoc ignores {text.count('@relation(') - len(found)} of the markers")
        if re.search(r"(?:#|//|/\*) *(?:Requirements?: *)?R-[A-Z]+-\d", text):
            wrong.append(f"{name} names a requirement in an ordinary comment")
        for ids, _ in found:
            wrong += [f"{r} in {name} does not exist" for r in ids if r not in need]
            (tests if path.name.startswith("test_") else code).update(ids)
    for r, status in need.items():
        if status != "Draft":
            wrong += [f"{r} has no test"] * (r not in tests) + [f"{r} is in no source file"] * (r not in code)
    print(f"{len(need)} requirements", *wrong, sep="\n")
    return bool(wrong)


sys.exit(main())
