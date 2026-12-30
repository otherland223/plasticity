"""Apply caption changes (e.g. an adjudicated change list) by rewriting whole self.say(...) calls.

Multi-line captions are split across string literals in the source, so plain find/replace is fragile.
This finds the one say() call whose caption starts with a given prefix (via the AST) and replaces it.

    from plasticity.tools.set_say import SayEditor
    ed = SayEditor("video.py")
    ed.set("Now every token is a vector", "New caption line 1\\nline 2", spoken="optional pronunciation")
    ed.save()
"""
import ast


class SayEditor:
    def __init__(self, path):
        self.path = path
        self.src = open(path, encoding="utf-8").read()

    def set(self, prefix, caption, spoken=None):
        tree = ast.parse(self.src)
        lines = self.src.split("\n")
        hits = [n for n in ast.walk(tree)
                if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "say" and n.args
                and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)
                and n.args[0].value.startswith(prefix)]
        if len(hits) != 1:
            raise ValueError(f"{len(hits)} say() calls start with {prefix!r}")
        n = hits[0]
        first = lines[n.lineno - 1]
        indent = first[:len(first) - len(first.lstrip())]
        pad = indent + " " * len("self.say(")
        parts = caption.split("\n")
        cap = repr(parts[0]) if len(parts) == 1 else repr(parts[0] + "\n") + "\n" + pad + repr(parts[1])
        new = f"{indent}self.say({cap}"
        if spoken:
            new += f",\n{pad}spoken={spoken!r}"
        lines[n.lineno - 1:n.end_lineno] = (new + ")").split("\n")
        self.src = "\n".join(lines)

    def replace(self, old, new, count=1):
        """Exact replacement for non-caption edits; fails loudly if the match count is wrong."""
        if self.src.count(old) != count:
            raise ValueError(f"expected {count} match(es) for {old[:60]!r}, found {self.src.count(old)}")
        self.src = self.src.replace(old, new)

    def save(self):
        ast.parse(self.src)
        open(self.path, "w", encoding="utf-8").write(self.src)
