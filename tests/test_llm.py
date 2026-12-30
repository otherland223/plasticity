import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace as NS

import pytest

from plasticity.llm import Image, LLMError, Message, Request, get_provider
from plasticity.llm.anthropic_api import AnthropicProvider
from plasticity.llm.base import Provider, Reply, parse_json
from plasticity.llm.claude_cli import ClaudeCliProvider
from plasticity.llm.openai_api import OpenAIProvider
from plasticity.llm.replay import Recorder, ReplayProvider

SCHEMA = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"], "additionalProperties": False}
ASK = Request("Be brief.", [Message("user", ["What is this?", Image(b"jpg")])], tag="t")
ASK_JSON = Request("Be brief.", [Message("user", ["2+3?"])], schema=SCHEMA, search=True, fetch=True, tag="t")


class Scripted(Provider):
    name = "scripted"

    def __init__(self, *texts):
        self.texts = list(texts)

    def _complete(self, request, on_text):
        return Reply(self.texts.pop(0))


def test_json_reply_is_checked_and_asked_for_again():
    """@relation(R-SAFE-4, scope=function)"""
    assert Scripted('{"n": "five"}', '```json\n{"n": 5}\n```').complete(ASK_JSON).data == {"n": 5}
    with pytest.raises(LLMError, match="n: 'five' is not of type 'integer'"):
        Scripted('{"n": "five"}', '{"n": "five"}').complete(ASK_JSON)
    with pytest.raises(LLMError, match="not JSON"):
        Scripted("no", "").complete(ASK_JSON)
    assert parse_json(' {"a": 1} ') == {"a": 1}


def test_get_provider(monkeypatch, tmp_path):
    """@relation(R-SAFE-4, scope=function)"""
    monkeypatch.setenv("PLASTICITY_LLM", "claude-cli:claude-haiku-5-5")
    assert get_provider().model == "claude-haiku-5-5"
    assert get_provider("claude-cli").model == "claude-opus-5-6"
    with pytest.raises(LLMError, match="unknown"):
        get_provider("nope")
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    with pytest.raises(LLMError, match="name a model"):
        get_provider("openai")


def test_record_and_replay(tmp_path):
    """@relation(R-SAFE-4, scope=function)"""
    recorder = Recorder(Scripted('{"n": 1}', '{"n": 2}'), tmp_path)
    recorder.complete(ASK_JSON)
    recorder.complete(ASK_JSON)
    replay = ReplayProvider(tmp_path)
    assert [replay.complete(ASK_JSON).data["n"] for _ in range(2)] == [1, 2]
    with pytest.raises(LLMError, match="no recording"):
        replay.complete(ASK_JSON)


# ---------------------------------------------------------------- Anthropic

class FakeClaude:
    """Stands in for anthropic.Anthropic() and plays back messages."""

    def __init__(self, *messages):
        self.messages, self.calls = list(messages), []
        self.beta = NS(messages=NS(stream=self.stream))

    def stream(self, **params):
        self.calls.append(params)
        message = self.messages.pop(0)
        texts = [b.text for b in message.content if b.type == "text"]

        class Stream:
            text_stream = texts
            __enter__ = lambda s: s  # noqa: E731
            __exit__ = lambda s, *a: None  # noqa: E731
            get_final_message = lambda s: message  # noqa: E731
        return Stream()


def claude_says(*texts, stop="end_turn", container=None):
    return NS(content=[NS(type="text", text=t) for t in texts], stop_reason=stop, model="m", container=container,
              usage=NS(input_tokens=10, output_tokens=5, cache_read_input_tokens=100, cache_creation_input_tokens=None,
                       server_tool_use=NS(web_search_requests=2)))


def test_anthropic_request_and_reply():
    fake, pieces = FakeClaude(claude_says("A red ", "square")), []
    reply = AnthropicProvider(client=fake).complete(ASK, pieces.append)
    assert (reply.text, pieces) == ("A red square", ["A red ", "square"])
    assert (reply.input_tokens, reply.cached_tokens, reply.output_tokens) == (110, 100, 5)
    call = fake.calls[0]
    assert call["model"] == "claude-opus-5-6" and "tools" not in call
    assert call["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert call["messages"][0]["content"][1]["source"] == {"type": "base64", "media_type": "image/jpeg", "data": "anBn"}


def test_anthropic_resumes_a_long_search_and_reads_the_last_block():
    paused = claude_says("Let me search.", stop="pause_turn", container=NS(id="c1"))
    fake = FakeClaude(paused, claude_says("I found it.", '{"n": 5}'))
    reply = AnthropicProvider(client=fake).complete(ASK_JSON)
    assert reply.data == {"n": 5} and reply.searches == 4
    first, second = fake.calls
    assert [t["name"] for t in first["tools"]] == ["web_search", "web_fetch"]
    assert first["output_config"]["format"]["schema"] == SCHEMA
    assert second["messages"][-1] == {"role": "assistant", "content": paused.content}  # unchanged, nothing added
    assert second["container"] == "c1" and len(first["messages"]) == 1


def test_anthropic_early_stops():
    with pytest.raises(LLMError, match="refusal"):
        AnthropicProvider(client=FakeClaude(claude_says(stop="refusal"))).complete(ASK)
    failed = claude_says('{"n"', stop="schema_enforcement_failed")
    assert AnthropicProvider(client=FakeClaude(failed, claude_says('{"n": 1}'))).complete(ASK_JSON).data == {"n": 1}


# ---------------------------------------------------------------- OpenAI-compatible

def test_openai_request_and_reply():
    """@relation(R-SAFE-4, scope=function)"""
    calls = []

    def create(**params):
        calls.append(params)
        for text, finish in (('{"n":', None), (" 5}", "stop")):
            yield NS(usage=None, choices=[NS(delta=NS(content=text), finish_reason=finish)])
        yield NS(usage=NS(prompt_tokens=7, completion_tokens=3, prompt_tokens_details=None), choices=[])

    provider = OpenAIProvider("llama", client=NS(chat=NS(completions=NS(create=create))))
    reply = provider.complete(ASK_JSON)
    assert reply.data == {"n": 5} and (reply.input_tokens, reply.output_tokens) == (7, 3)
    assert calls[0]["messages"] == [{"role": "system", "content": "Be brief."}, {"role": "user", "content": "2+3?"}]
    assert calls[0]["response_format"]["json_schema"]["schema"] == SCHEMA
    assert not provider.can_search


# ---------------------------------------------------------------- claude command

def fake_command(tmp_path, body):
    """An executable that stands in for `claude` and saves what it was given."""
    script = tmp_path / "claude"
    script.write_text(f"#!{sys.executable}\nimport json, os, sys\n"
                      f"given = {{'args': sys.argv[1:], 'stdin': sys.stdin.read(), 'cwd': os.listdir('.')}}\n"
                      f"open({str(tmp_path / 'given.json')!r}, 'w').write(json.dumps(given))\n{body}\n")
    script.chmod(0o755)
    return str(script)


def test_claude_command(tmp_path):
    body = """
for t in ("Hel", "lo"):
    print(json.dumps({"type": "stream_event", "event": {"delta": {"type": "text_delta", "text": t}}}))
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "Hello", "total_cost_usd": 0.5,
    "modelUsage": {"m": {"inputTokens": 1, "cacheCreationInputTokens": 2, "cacheReadInputTokens": 4,
                         "outputTokens": 8, "webSearchRequests": 3}}}))"""
    pieces = []
    reply = ClaudeCliProvider(command=fake_command(tmp_path, body)).complete(ASK, pieces.append)
    assert (reply.text, pieces, reply.cost_usd) == ("Hello", ["Hel", "lo"], 0.5)
    assert (reply.input_tokens, reply.cached_tokens, reply.output_tokens, reply.searches) == (7, 4, 8, 3)
    given = json.loads((tmp_path / "given.json").read_text())
    assert given["cwd"] == []  # no project files in reach
    args = given["args"]
    assert "--safe-mode" in args and args[args.index("--tools") + 1] == ""
    blocks = json.loads(given["stdin"])["message"]["content"]
    assert [b["type"] for b in blocks] == ["text", "image"]


def test_claude_command_errors(tmp_path):
    with pytest.raises(LLMError, match="not installed"):
        ClaudeCliProvider(command=str(tmp_path / "missing")).complete(ASK)
    with pytest.raises(LLMError, match="exit status 3.*not logged in"):
        command = fake_command(tmp_path, "sys.stderr.write('not logged in'); sys.exit(3)")
        ClaudeCliProvider(command=command).complete(ASK)
    body = 'print(json.dumps({"type": "result", "subtype": "error_max_turns", "is_error": True}))'
    with pytest.raises(LLMError, match="error_max_turns"):
        ClaudeCliProvider(command=fake_command(tmp_path, body)).complete(ASK)


def test_claude_command_gets_the_conversation(tmp_path):
    body = 'print(json.dumps({"type": "result", "subtype": "success", "result": "ok"}))'
    talk = [Message("user", ["first"]), Message("assistant", ["answer"]), Message("user", ["second"])]
    ClaudeCliProvider(command=fake_command(tmp_path, body)).complete(Request("s", talk))
    blocks = json.loads(json.loads((tmp_path / "given.json").read_text())["stdin"])["message"]["content"]
    assert "user: first\n\nassistant: answer" in blocks[0]["text"] and blocks[1]["text"] == "second"


def test_only_a_review_may_open_pages():
    """The texts of a bundle can come from strangers, and an address can carry data away.

    @relation(R-SAFE-3, scope=function)
    """
    fake = FakeClaude(claude_says("ok"))
    AnthropicProvider(client=fake).complete(Request("s", [Message("user", ["q"])], search=True))
    tool, = fake.calls[0]["tools"]
    assert tool["name"] == "web_search" and tool["allowed_callers"] == ["direct"]  # and it runs no code
    args = ClaudeCliProvider()._args(Request("s", [], search=True))
    assert args[args.index("--tools") + 1] == args[args.index("--allowedTools") + 1] == "WebSearch"


def test_no_credentials_gives_a_helpful_message(monkeypatch, tmp_path):
    """@relation(R-SAFE-5, scope=function)"""
    import anthropic
    for name in [k for k in os.environ if k.startswith("ANTHROPIC")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    with pytest.raises(LLMError, match="--llm claude-cli"):
        AnthropicProvider(client=anthropic.Anthropic()).complete(Request("s", [Message("user", ["q"])]))


def test_stop_ends_a_silent_command(tmp_path):
    """@relation(R-ASK-5, scope=function)"""
    silent = tmp_path / "claude"
    silent.write_text("#!/bin/sh\nexec sleep 60\n")
    silent.chmod(0o755)
    stop, started = threading.Event(), time.monotonic()
    threading.Timer(0.3, stop.set).start()
    with pytest.raises(LLMError):
        ClaudeCliProvider(command=str(silent)).complete(Request("s", [Message("user", ["q"])], stop=stop))
    assert time.monotonic() - started < 5


@pytest.fixture
def silent_server():
    """Starts an answer, and then says nothing until the other side hangs up."""
    hung_up = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.flush()
            self.connection.settimeout(20)
            try:
                if self.connection.recv(1) == b"":
                    hung_up.set()
            except OSError:
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", hung_up
    server.shutdown()


@pytest.mark.parametrize("name", ["anthropic", "openai"])
def test_stop_ends_a_silent_connection(silent_server, name):
    """@relation(R-ASK-5, scope=function)"""
    import anthropic
    import openai
    url, hung_up = silent_server
    provider = (AnthropicProvider(client=anthropic.Anthropic(api_key="x", base_url=url)) if name == "anthropic"
                else OpenAIProvider("m", client=openai.OpenAI(api_key="x", base_url=url)))
    stop, started = threading.Event(), time.monotonic()
    threading.Timer(0.5, stop.set).start()
    with pytest.raises(LLMError):
        provider.complete(Request("s", [Message("user", ["q"])], stop=stop))
    assert hung_up.wait(3) and time.monotonic() - started < 5
