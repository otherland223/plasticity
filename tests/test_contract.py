"""Real calls to a real model. They cost money, so they run only when asked for:

    PLASTICITY_CONTRACT=claude-cli:claude-haiku-5-5 uv run pytest tests/test_contract.py
"""

import io
import os

import PIL.Image
import pytest

from plasticity.llm import Image, Message, Request, get_provider

SPECS = os.environ.get("PLASTICITY_CONTRACT", "").split()
pytestmark = pytest.mark.skipif(not SPECS, reason="PLASTICITY_CONTRACT is not set")


@pytest.fixture(params=SPECS or ["none"])
def provider(request):
    return get_provider(request.param)


def red_picture():
    buffer = io.BytesIO()
    PIL.Image.new("RGB", (200, 100), (220, 20, 20)).save(buffer, "JPEG")
    return Image(buffer.getvalue())


def test_text_and_picture_and_history(provider):
    pieces = []
    talk = [Message("user", ["My name is Ada."]), Message("assistant", ["Hello Ada."]),
            Message("user", ["What is my name, and which colour is this picture?", red_picture()])]
    reply = provider.complete(Request("Answer in one short sentence.", talk, effort="low"), pieces.append)
    assert "Ada" in reply.text and "red" in reply.text.lower()
    assert "".join(pieces) == reply.text
    assert reply.input_tokens and reply.output_tokens


def test_json_with_search(provider):
    if not provider.can_search:
        pytest.skip("no web search")
    schema = {"type": "object", "properties": {"title": {"type": "string"}, "url": {"type": "string"}},
              "required": ["title", "url"], "additionalProperties": False}
    ask = Message("user", ["Search the web for the home page of the Python language. Give its title and URL."])
    reply = provider.complete(Request("Use the search tool.", [ask], schema=schema, search=True, effort="low"))
    assert "python.org" in reply.data["url"] and reply.searches >= 1
    assert any("python.org" in s["url"] for s in reply.sources)
