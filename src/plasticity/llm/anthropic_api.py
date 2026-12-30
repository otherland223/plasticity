"""Claude through the Anthropic API. Needs the `anthropic` extra and an API key or `ant auth login`."""

from .base import Image, LLMError, Provider, Reply, cut_when_stopped

DEFAULT_MODEL = "claude-opus-5-6"
MAX_SEARCHES = 15
SIGN_IN = ("Claude needs a key: set ANTHROPIC_API_KEY or run `ant auth login`, then start again. "
           "For another model start with --llm, for example --llm claude-cli or --llm openai:<model>.")
MAX_RESUMES = 8


class AnthropicProvider(Provider):
    name = "anthropic"
    can_search = True

    def __init__(self, model=None, client=None):
        self.model = model or DEFAULT_MODEL
        if client is None:
            try:
                import anthropic
            except ImportError as e:
                raise LLMError("the Anthropic backend is not installed: uv sync --extra anthropic") from e
            client = anthropic.Anthropic()
        self.client = client

    def _params(self, request):
        """@relation(R-SAFE-3, scope=function)"""
        config = {"effort": request.effort}
        if request.schema:
            config["format"] = {"type": "json_schema", "schema": request.schema}
        params = {
            "model": self.model,
            "max_tokens": request.max_tokens,
            "system": [{"type": "text", "text": request.system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": m.role, "content": [_block(p) for p in m.parts]} for m in request.messages],
            "output_config": config,
            # a request that a safety classifier declines by mistake is answered by another model
            "betas": ["server-side-fallback-2026-07-01"],
            "fallbacks": "default",
        }
        if request.search:
            params["tools"] = [{"type": "web_search_20260318", "name": "web_search", "max_uses": MAX_SEARCHES}]
            if not request.fetch:
                params["tools"][0]["allowed_callers"] = ["direct"]  # otherwise the model writes and runs code for it
            else:
                params["tools"].append({"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": MAX_SEARCHES})
        return params

    def _complete(self, request, on_text):
        """@relation(R-SAFE-5, scope=function)"""
        import anthropic

        params = self._params(request)
        reply = Reply("", model=self.model)
        try:
            for _ in range(MAX_RESUMES):
                with (self.client.beta.messages.stream(**params) as stream,
                      cut_when_stopped(request.stop, getattr(stream, "response", None))):
                    for text in stream.text_stream:
                        if on_text:
                            on_text(text)
                    message = stream.get_final_message()
                _count(reply, message.usage)
                reply.sources += _sources(message.content)
                if message.stop_reason != "pause_turn":  # a long search is resumed by sending it back unchanged
                    break
                params["messages"] = [*params["messages"], {"role": "assistant", "content": message.content}]
                if getattr(message, "container", None):
                    params["container"] = message.container.id
        except anthropic.AuthenticationError as e:
            raise LLMError(SIGN_IN) from e
        except anthropic.RateLimitError as e:
            raise LLMError("anthropic: rate limited, try again later") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"anthropic: {e.status_code}: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise LLMError(f"anthropic: no connection: {e}") from e
        except anthropic.AnthropicError as e:
            raise LLMError(f"anthropic: {e}") from e
        except TypeError as e:  # this is how the SDK says that there are no credentials at all
            if "authentication" not in str(e):
                raise
            raise LLMError(SIGN_IN) from e

        reply.model = message.model
        texts = [b.text for b in message.content if b.type == "text"]
        if message.stop_reason == "schema_enforcement_failed":
            return reply  # empty, so complete() tries once more
        if message.stop_reason != "end_turn":
            raise LLMError(f"anthropic: the answer stopped early ({message.stop_reason})")
        # with a schema, blocks before the last one are remarks around the searches
        reply.text = (texts[-1] if texts else "") if request.schema else "".join(texts)
        return reply


def _block(part):
    if isinstance(part, Image):
        return {"type": "image", "source": {"type": "base64", "media_type": part.media_type, "data": part.base64}}
    return {"type": "text", "text": part}


def _sources(blocks):
    """The pages that searches and fetches returned, and the ones a text cites."""
    out = []
    for b in blocks:
        if b.type == "web_search_tool_result" and isinstance(b.content, list):
            out += [{"url": r.url, "title": r.title} for r in b.content]
        elif b.type == "web_fetch_tool_result" and getattr(b.content, "url", None):
            out.append({"url": b.content.url, "title": b.content.url})
        elif b.type == "text":
            cited = [c for c in getattr(b, "citations", None) or [] if getattr(c, "url", None)]
            out += [{"url": c.url, "title": c.title or c.url, "cited": True} for c in cited]
    return out


def _count(reply, usage):
    cached = usage.cache_read_input_tokens or 0
    reply.input_tokens += usage.input_tokens + (usage.cache_creation_input_tokens or 0) + cached
    reply.cached_tokens += cached
    reply.output_tokens += usage.output_tokens
    if getattr(usage, "server_tool_use", None):
        reply.searches += usage.server_tool_use.web_search_requests or 0
