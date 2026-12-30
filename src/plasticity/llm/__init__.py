"""One small interface to language models, with several backends.

    provider = get_provider("anthropic")            # or "claude-cli", "openai:llama3.3", "replay:folder"
    reply = provider.complete(Request(system="...", messages=[Message("user", ["What is this?", image])]))

The default comes from PLASTICITY_LLM, else it is `anthropic`.

@relation(R-SAFE-4, scope=file)
"""

import os

from .base import Image, LLMError, Message, Provider, Reply, Request  # noqa: F401

NAMES = ("anthropic", "claude-cli", "openai", "replay")


def get_provider(spec=None):
    """`name` or `name:model`; for replay, `replay:folder`."""
    name, _, arg = (spec or os.environ.get("PLASTICITY_LLM") or "anthropic").partition(":")
    if name == "anthropic":
        from .anthropic_api import AnthropicProvider
        return AnthropicProvider(arg or None)
    if name == "claude-cli":
        from .claude_cli import ClaudeCliProvider
        return ClaudeCliProvider(arg or None)
    if name == "openai":
        from .openai_api import OpenAIProvider
        return OpenAIProvider(arg or None)
    if name == "replay":
        from .replay import ReplayProvider
        return ReplayProvider(arg)
    raise LLMError(f"unknown LLM backend {name!r}; expected one of {', '.join(NAMES)}")
