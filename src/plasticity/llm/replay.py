"""Recorded replies instead of a model, for tests and offline demos.

A folder holds one file per call: <tag>.json, then <tag>-2.json for the second call with that tag.

@relation(R-SAFE-4, scope=file)
"""

import dataclasses
import json
import threading
from pathlib import Path

from .base import LLMError, Provider, Reply


class _Counter:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.calls = {}
        self.lock = threading.Lock()

    def path(self, tag):
        with self.lock:
            self.calls[tag] = n = self.calls.get(tag, 0) + 1
        return self.folder / (f"{tag}.json" if n == 1 else f"{tag}-{n}.json")


class ReplayProvider(Provider):
    name = "replay"
    model = "replay"
    can_search = True

    def __init__(self, folder):
        self.files = _Counter(folder)
        self.requests = []

    def _complete(self, request, on_text):
        self.requests.append(request)
        path = self.files.path(request.tag)
        if not path.exists():
            raise LLMError(f"replay: no recording {path}")
        reply = Reply(**json.loads(path.read_text(encoding="utf-8")))
        if on_text and reply.text:
            on_text(reply.text)
        return reply


class Recorder(Provider):
    """Passes calls on to another provider and saves its replies for ReplayProvider."""

    def __init__(self, provider, folder):
        self.provider = provider
        self.name, self.model, self.can_search = provider.name, provider.model, provider.can_search
        self.files = _Counter(folder)
        self.files.folder.mkdir(parents=True, exist_ok=True)

    def complete(self, request, on_text=None):
        reply = self.provider.complete(request, on_text)
        self.files.path(request.tag).write_text(
            json.dumps(dataclasses.asdict(reply), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return reply
