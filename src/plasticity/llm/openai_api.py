"""Any server with the OpenAI chat API: OpenAI, Ollama, vLLM and others. Needs the `openai` extra.

OPENAI_BASE_URL chooses the server, for example http://localhost:11434/v1 for Ollama.
These servers have no common web search, so reviews with them check facts from memory only and say so.

@relation(R-SAFE-4, scope=file)
"""

import os

from .base import Image, LLMError, Provider, Reply, cut_when_stopped


class OpenAIProvider(Provider):
    name = "openai"
    can_search = False

    def __init__(self, model=None, client=None):
        self.model = model or os.environ.get("OPENAI_MODEL")
        if not self.model:
            raise LLMError("name a model for the openai backend, for example openai:llama3.3")
        if client is None:
            try:
                import openai
            except ImportError as e:
                raise LLMError("the OpenAI backend is not installed: uv sync --extra openai") from e
            # local servers need no key, but the client insists on one
            key = os.environ.get("OPENAI_API_KEY") or ("none" if os.environ.get("OPENAI_BASE_URL") else None)
            if not key:
                raise LLMError("openai: set OPENAI_API_KEY, or OPENAI_BASE_URL for a local server")
            client = openai.OpenAI(api_key=key)
        self.client = client

    def _complete(self, request, on_text):
        import openai

        params = {"model": self.model, "stream": True, "stream_options": {"include_usage": True},
                  "messages": [{"role": "system", "content": request.system},
                               *({"role": m.role, "content": _content(m)} for m in request.messages)]}
        if request.schema:
            params["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "reply", "schema": request.schema, "strict": True}}
        reply, pieces, finish = Reply("", model=self.model), [], None
        try:
            stream = self.client.chat.completions.create(**params)
            with cut_when_stopped(request.stop, getattr(stream, "response", None)):
                for chunk in stream:
                    if chunk.usage:
                        reply.input_tokens = chunk.usage.prompt_tokens
                        reply.output_tokens = chunk.usage.completion_tokens
                        details = getattr(chunk.usage, "prompt_tokens_details", None)
                        reply.cached_tokens = (details and details.cached_tokens) or 0
                    for choice in chunk.choices:
                        finish = choice.finish_reason or finish
                        if choice.delta.content:
                            pieces.append(choice.delta.content)
                            if on_text:
                                on_text(choice.delta.content)
        except openai.OpenAIError as e:
            raise LLMError(f"openai: {e}") from e
        if finish not in ("stop", None):
            raise LLMError(f"openai: the answer stopped early ({finish})")
        reply.text = "".join(pieces)
        return reply


def _content(message):
    if all(isinstance(p, str) for p in message.parts):
        return "\n\n".join(message.parts)  # some servers take only plain text here
    return [{"type": "image_url", "image_url": {"url": f"data:{p.media_type};base64,{p.base64}"}}
            if isinstance(p, Image) else {"type": "text", "text": p} for p in message.parts]
