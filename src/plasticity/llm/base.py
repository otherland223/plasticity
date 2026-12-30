import base64
import json
import socket
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from jsonschema import Draft202012Validator


class LLMError(RuntimeError):
    """The model could not be reached, refused, or gave no usable answer."""


@dataclass(frozen=True)
class Image:
    data: bytes
    media_type: str = "image/jpeg"

    @classmethod
    def load(cls, path):
        types = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
        return cls(Path(path).read_bytes(), types[Path(path).suffix.lower()])

    @property
    def base64(self):
        return base64.standard_b64encode(self.data).decode("ascii")


@dataclass(frozen=True)
class Message:
    role: str  # "user" or "assistant"
    parts: list  # str and Image


@dataclass(frozen=True)
class Request:
    system: str  # the part that stays the same between calls; backends cache it where they can
    messages: list
    schema: dict | None = None  # JSON Schema: the reply is then `reply.data`, checked against it
    search: bool = False  # let the model search the web, where the backend can
    # with search: let it open pages, too. Never with texts from strangers: an address can carry data away
    fetch: bool = False
    stop: threading.Event | None = None  # when it is set, the answer is no longer wanted
    effort: str = "medium"  # low, medium, high
    max_tokens: int = 64000
    tag: str = ""  # names the call in recordings


@dataclass
class Reply:
    text: str
    data: object = None
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0  # part of input_tokens
    searches: int = 0
    # web pages that a search or a fetch really returned: {"url", "title"}, and "cited" if the backend says so
    sources: list = field(default_factory=list)
    cost_usd: float | None = None  # None if the backend does not say
    extra: dict = field(default_factory=dict)


@contextmanager
def cut_when_stopped(stop, response):
    """End an HTTP answer as soon as `stop` is set. A silent model sends nothing for a long time, so waiting for its
    next word would let it work, and cost, for an answer that nobody wants.

    @relation(R-ASK-5, scope=function)
    """
    if stop is None:
        yield
        return
    done = threading.Event()

    def watch():
        while not done.wait(0.1):
            if stop.is_set():
                # closing alone does not wake a thread that waits for data
                try:
                    response.extensions["network_stream"].get_extra_info("socket").shutdown(socket.SHUT_RDWR)
                except (OSError, KeyError, AttributeError):
                    response.close()
                return

    threading.Thread(target=watch, daemon=True).start()
    try:
        yield
        if stop.is_set():  # some servers' answers just end here, without an error
            raise LLMError("stopped")
    except LLMError:
        raise
    except Exception as e:
        if stop.is_set():
            raise LLMError("stopped") from e
        raise
    finally:
        done.set()


class Provider:
    name = ""
    model = ""
    can_search = False
    attempts = 2  # for a reply that does not fit the schema

    def complete(self, request, on_text=None):
        """Answer the request. `on_text` gets the pieces of the answer as they arrive."""
        if not request.schema:
            return self._complete(request, on_text)
        problem = None
        for _ in range(self.attempts):
            reply = self._complete(request, on_text)
            try:
                if reply.data is None:
                    reply.data = parse_json(reply.text)
            except ValueError as e:
                problem = f"not JSON: {e}"
                continue
            error = next(Draft202012Validator(request.schema).iter_errors(reply.data), None)
            if error is None:
                return reply
            problem = f"{'/'.join(map(str, error.absolute_path)) or 'top level'}: {error.message[:300]}"
        raise LLMError(f"{self.name}: the reply does not fit the schema after {self.attempts} attempts ({problem})")

    def _complete(self, request, on_text):
        raise NotImplementedError


def parse_json(text):
    """JSON, also when a model wraps it in a Markdown fence."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
    return json.loads(text)
