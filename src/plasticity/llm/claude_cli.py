"""Claude through the `claude` command, with the login of the person who runs it.

For your own use on your own machine only. A public service must use an API key.
"""

import json
import subprocess
import tempfile
import threading

from .base import Image, LLMError, Provider, Reply

DEFAULT_MODEL = "claude-opus-5-6"
TIMEOUT = 1800


class ClaudeCliProvider(Provider):
    name = "claude-cli"
    can_search = True

    def __init__(self, model=None, command="claude"):
        self.model = model or DEFAULT_MODEL
        self.command = command

    def _args(self, request):
        """@relation(R-SAFE-3, scope=function)"""
        tools = ("WebSearch,WebFetch" if request.fetch else "WebSearch") if request.search else ""
        args = [self.command, "-p", "--model", self.model, "--effort", request.effort,
                # no CLAUDE.md, memory, plugins or MCP servers: the model knows only what the request says
                "--safe-mode", "--strict-mcp-config", "--no-session-persistence",
                "--tools", tools, "--system-prompt", request.system,
                "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                "--include-partial-messages"]
        if tools:
            args += ["--allowedTools", tools]
        if request.schema:
            args += ["--json-schema", json.dumps(request.schema)]
        return args

    def _complete(self, request, on_text):
        # an empty working directory, so there are no project files to find
        """@relation(R-ASK-5, scope=function)"""
        with tempfile.TemporaryDirectory(prefix="plasticity-llm-") as cwd, tempfile.TemporaryFile("w+") as stderr:
            try:
                p = subprocess.Popen(self._args(request), cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=stderr, text=True, encoding="utf-8")
            except FileNotFoundError as e:
                raise LLMError(f"the `{self.command}` command is not installed") from e
            timer = threading.Timer(TIMEOUT, p.kill)
            timer.start()
            if request.stop:  # a model that thinks or searches sends no text for a long time
                threading.Thread(target=lambda: request.stop.wait(TIMEOUT) and p.kill(), daemon=True).start()
            result, sources = None, []
            try:
                try:
                    p.stdin.write(json.dumps({"type": "user", "message": {
                        "role": "user", "content": _content(request.messages)}}) + "\n")
                    p.stdin.close()
                except BrokenPipeError:
                    pass  # it ended early; its error output says why
                for line in p.stdout:
                    event = json.loads(line) if line.startswith("{") else {}
                    if event.get("type") == "result":
                        result = event
                    elif event.get("type") == "user":
                        sources += _sources(event.get("tool_use_result"))
                    elif on_text and event.get("type") == "stream_event":
                        delta = event["event"].get("delta", {})
                        if delta.get("type") == "text_delta":
                            on_text(delta["text"])
                p.wait()
            finally:
                timer.cancel()
                if p.poll() is None:
                    p.kill()
                    p.wait()
                p.stdout.close()
            stderr.seek(0)
            errors = stderr.read().strip()[-500:]
        if result is None:
            raise LLMError(f"claude-cli: no result (exit status {p.returncode}) {errors}")
        if result.get("is_error") or result.get("subtype") != "success":
            raise LLMError(f"claude-cli: {result.get('subtype')}: {str(result.get('result') or errors)[:500]}")
        used = result.get("modelUsage", {})
        cached = sum(u.get("cacheReadInputTokens", 0) for u in used.values())
        return Reply(
            result.get("result") or "", data=result.get("structured_output"), model=self.model,
            input_tokens=sum(u.get("inputTokens", 0) + u.get("cacheCreationInputTokens", 0)
                             for u in used.values()) + cached,
            output_tokens=sum(u.get("outputTokens", 0) for u in used.values()), cached_tokens=cached,
            searches=sum(u.get("webSearchRequests", 0) for u in used.values()), sources=sources,
            cost_usd=result.get("total_cost_usd"))


def _sources(result):
    """The pages in the result of a WebSearch or WebFetch call."""
    if not isinstance(result, dict):
        return []
    pages = [page for r in result.get("results") or [] if isinstance(r, dict) for page in r.get("content") or []]
    return [{"url": p["url"], "title": str(p.get("title") or p["url"])} for p in [*pages, result]
            if isinstance(p, dict) and isinstance(p.get("url"), str)]


def _content(messages):
    """The command takes one user message, so an earlier conversation goes in as a transcript."""
    blocks = []
    if len(messages) > 1:
        lines = [f"{m.role}: " + " ".join(p for p in m.parts if isinstance(p, str)) for m in messages[:-1]]
        blocks.append({"type": "text", "text": "<conversation_so_far>\n" + "\n\n".join(lines)
                       + "\n</conversation_so_far>"})
    for part in messages[-1].parts:
        if isinstance(part, Image):
            blocks.append({"type": "image", "source": {"type": "base64", "media_type": part.media_type,
                                                       "data": part.base64}})
        else:
            blocks.append({"type": "text", "text": part})
    return blocks
