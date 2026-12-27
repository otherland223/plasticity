"""A small local server: the player page, the files of one bundle, and answers to questions as a stream of events.

It listens on this machine only. Asking costs money or quota, so requests from other web pages are refused:
the host must be local, and a browser's Origin must be this server.
"""

import asyncio
import base64
import binascii
import io
import json
import threading
import time
from importlib.resources import files
from pathlib import Path

import PIL.Image
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from ..llm import Image, LLMError
from .context import Bundle, build_request

MAX_BODY = 6_000_000
MAX_QUESTION = 2000
MAX_HISTORY = 12  # messages
MAX_HISTORY_TEXT = 6000
MAX_AT_ONCE = 3
PAGE_POLICY = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self'; "
               "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
# pages inside a bundle may come from anyone: no scripts, and no access to this server's API
BUNDLE_POLICY = "sandbox allow-popups allow-popups-to-escape-sandbox"


class BadRequest(ValueError):
    pass


class Stopped(Exception):
    """The viewer closed the page or pressed Stop."""


def parse_question(body, duration):
    """Check the request of the browser. Returns the arguments for build_request()."""
    if not isinstance(body, dict):
        raise BadRequest("expected an object")
    t, question = body.get("t"), body.get("question")
    if isinstance(t, bool) or not isinstance(t, (int, float)) or not 0 <= t <= duration + 1:
        raise BadRequest("t must be a time in the video")
    if not isinstance(question, str) or not question.strip() or len(question) > MAX_QUESTION:
        raise BadRequest(f"the question must have 1 to {MAX_QUESTION} characters")
    history = []
    for h in body.get("history") or []:
        if not isinstance(h, dict) or h.get("role") not in ("user", "assistant") or not isinstance(h.get("text"), str):
            raise BadRequest("bad history")
        at = h.get("t")
        history.append({"role": h["role"], "text": h["text"][:MAX_HISTORY_TEXT],
                        "t": at if isinstance(at, (int, float)) and 0 <= at <= duration + 1 else None})
    history = history[-MAX_HISTORY:]
    while history and history[0]["role"] != "user":
        history.pop(0)
    return {"t": t, "question": question.strip(), "history": history, "frame": _frame(body.get("frame_b64"))}


def _frame(data):
    if data is None:
        return None
    if not isinstance(data, str):
        raise BadRequest("frame_b64 must be text")
    try:
        raw = base64.b64decode(data.split(",", 1)[-1], validate=True)
        with PIL.Image.open(io.BytesIO(raw), formats=["JPEG", "PNG"]) as im:
            if max(im.size) > 4096:
                raise BadRequest("the frame is too large")
            kind = f"image/{im.format.lower()}"
            im.verify()
    except BadRequest:
        raise
    except (binascii.Error, OSError, SyntaxError, ValueError, PIL.Image.DecompressionBombError) as e:
        raise BadRequest("the frame is not a JPEG or PNG picture") from e
    return Image(raw, kind)


def sse(event, data):
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def create_app(bundle_dir, provider, effort="low", hosts=("localhost", "127.0.0.1")):
    bundle = Bundle(bundle_dir)
    allowed = {"manifest.json", *bundle.manifest["files"]}
    static = Path(str(files("explainer.player") / "static"))
    slots = asyncio.Semaphore(MAX_AT_ONCE)

    async def page(request):
        return FileResponse(static / "index.html", headers={"Content-Security-Policy": PAGE_POLICY})

    async def bundle_file(request):
        name = request.path_params["name"]
        if name not in allowed:
            return JSONResponse({"error": "not in the bundle"}, 404)
        headers = {"Content-Security-Policy": BUNDLE_POLICY, "X-Content-Type-Options": "nosniff"}
        kind = "text/plain; charset=utf-8" if name.endswith((".md", ".py", ".jsonl")) else None
        return FileResponse(bundle.root / name, headers=headers, media_type=kind)

    async def info(request):
        return JSONResponse({"backend": provider.name, "model": provider.model})

    async def ask(request):
        origin = request.headers.get("origin")
        if origin is not None and origin != f"{request.url.scheme}://{request.headers['host']}":
            return JSONResponse({"error": "requests from other pages are not allowed"}, 403)
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            return JSONResponse({"error": "expected application/json"}, 415)
        raw = b""
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > MAX_BODY:
                return JSONResponse({"error": "the request is too large"}, 413)
        try:
            args = parse_question(json.loads(raw), bundle.duration)
        except BadRequest as e:
            return JSONResponse({"error": str(e)}, 400)
        except ValueError:
            return JSONResponse({"error": "not JSON"}, 400)
        return StreamingResponse(answer(args), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    async def answer(args):
        loop, queue, stop = asyncio.get_running_loop(), asyncio.Queue(), threading.Event()

        def on_text(text):
            if stop.is_set():
                raise Stopped  # ends the call to the model, too
            loop.call_soon_threadsafe(queue.put_nowait, sse("text", {"text": text}))

        def work():
            started = time.monotonic()
            reply = provider.complete(build_request(bundle, effort=effort, **args), on_text)
            return sse("done", {"model": reply.model, "seconds": round(time.monotonic() - started, 1),
                                "input_tokens": reply.input_tokens, "cached_tokens": reply.cached_tokens,
                                "output_tokens": reply.output_tokens, "cost_usd": reply.cost_usd})

        async def run():
            try:
                async with slots:
                    if stop.is_set():
                        return
                    last = await run_in_threadpool(work)
            except Stopped:
                return
            except LLMError as e:
                last = sse("error", {"message": str(e)})
            except Exception as e:  # the viewer must not wait forever
                last = sse("error", {"message": f"the server failed: {type(e).__name__}"})
                queue.put_nowait(last)
                queue.put_nowait(None)
                raise
            queue.put_nowait(last)
            queue.put_nowait(None)

        task = asyncio.create_task(run())
        try:
            while (event := await queue.get()) is not None:
                yield event
        finally:
            stop.set()
            if task.done() and not task.cancelled():
                task.exception()  # mark it as seen; the viewer got the error event

    return Starlette(
        routes=[Route("/", page), Route("/api/info", info), Route("/api/ask", ask, methods=["POST"]),
                Route("/bundle/{name:path}", bundle_file), Mount("/static", StaticFiles(directory=static))],
        middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=list(hosts))])


def serve(bundle_dir, provider, port=8420, effort="low"):
    import uvicorn

    uvicorn.run(create_app(bundle_dir, provider, effort), host="127.0.0.1", port=port, log_level="warning",
                timeout_graceful_shutdown=2)
