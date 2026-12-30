"""A small local server: the player page, the files of one bundle, and answers to questions as a stream of events.

It listens on this machine only, unless `serve --host` says otherwise; then a secret token is needed. Asking costs
money or quota, so requests from other web pages are refused: the host must be local (or the token right), and a
browser's Origin must be this server.
"""

import asyncio
import base64
import binascii
import io
import json
import logging
import queue
import re
import secrets
import socket
import subprocess
import threading
import time
from dataclasses import replace
from importlib.resources import files
from pathlib import Path

import anyio.to_thread
import PIL.Image
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import HTTPConnection
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from ..llm import Image, LLMError
from .board import read_board
from .change import read_change
from .context import Bundle, build_request
from .overlay import BlockFilter, place, read_shapes
from .voice import SOUND_TYPES, Sentences

log = logging.getLogger("plasticity")
MAX_BODY = 6_000_000
MAX_QUESTION = 2000
MAX_HISTORY = 12  # messages
MAX_HISTORY_TEXT = 6000
MAX_SHOWN = 1200
MAX_AT_ONCE = 3
PAGE_POLICY = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; "
               "media-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
# pages inside a bundle may come from anyone: no scripts, and no access to this server's API
BUNDLE_POLICY = "sandbox allow-popups allow-popups-to-escape-sandbox"


WEB_LINK = re.compile(r"\[([^\]\n]*)\]\((https?://(?:[^\s()]|\([^\s()]*\))+)\)")  # as in answer.js
WEB_ADDRESS = re.compile(r"https?://[^\s\"<>]+$")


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
                        "t": at if isinstance(at, (int, float)) and 0 <= at <= duration + 1 else None,
                        "shown": shown[:MAX_SHOWN] if isinstance(shown := h.get("shown"), str) else ""})
    history = history[-MAX_HISTORY:]
    while history and history[0]["role"] != "user":
        history.pop(0)
    return {"t": t, "question": question.strip(), "history": history, "frame": _frame(body.get("frame_b64")),
            "search": body.get("search") is True, "aloud": body.get("tts") is True}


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


class Token:
    """Lets in only browsers that opened the page once with ?token=..., which then keep it in a cookie.

    @relation(R-SAFE-1, scope=class)
    """

    COOKIE = "plasticity_token"

    def __init__(self, app, token):
        self.app, self.token = app, token

    def _right(self, given):
        return secrets.compare_digest((given or "").encode(), self.token.encode())

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = HTTPConnection(scope)
        if scope["path"] == "/" and self._right(request.query_params.get("token")):
            response = RedirectResponse("/", 303, {"Referrer-Policy": "no-referrer"})
            response.set_cookie(self.COOKIE, self.token, httponly=True, samesite="strict", max_age=7 * 86400)
        elif self._right(request.cookies.get(self.COOKIE)):
            response = self.app
        else:
            response = PlainTextResponse("Open the address with the token that `plasticity serve` printed.", 401)
        await response(scope, receive, send)


def _refusal(request, kinds):
    """Why this request may not cost anything, as (status, text), or None.

    @relation(R-SAFE-1, scope=function)
    """
    origin = request.headers.get("origin")
    if origin is not None and origin != f"{request.url.scheme}://{request.headers['host']}":
        return 403, "requests from other pages are not allowed"
    if request.headers.get("content-type", "").split(";")[0] not in kinds:
        return 415, f"expected {' or '.join(kinds)}"
    return None


async def _body(request):
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_BODY:
            return None
    return raw


def create_app(bundle_dir, provider, effort="low", voice=None, token=None, hosts=("localhost", "127.0.0.1")):
    """`voice` is a Voice or None. With a `token`, only browsers that know it get anything."""
    bundle = Bundle(bundle_dir)
    allowed = {"manifest.json", *bundle.manifest["files"]}
    static = Path(str(files("plasticity.player") / "static"))
    slots = asyncio.Semaphore(MAX_AT_ONCE)
    listens = bool(voice and voice.listens)

    async def page(request):
        return FileResponse(static / "index.html", headers={"Content-Security-Policy": PAGE_POLICY,
                                                            "Referrer-Policy": "no-referrer"})

    async def bundle_file(request):
        name = request.path_params["name"]
        if name not in allowed:
            return JSONResponse({"error": "not in the bundle"}, 404)
        headers = {"Content-Security-Policy": BUNDLE_POLICY, "X-Content-Type-Options": "nosniff"}
        kind = "text/plain; charset=utf-8" if name.endswith((".md", ".py", ".jsonl")) else None
        return FileResponse(bundle.root / name, headers=headers, media_type=kind)

    async def info(request):
        return JSONResponse({"backend": provider.name, "model": provider.model, "search": provider.can_search,
                             "speaks": voice is not None, "listens": listens})

    async def transcribe(request):
        if not listens:
            return JSONResponse({"error": "spoken questions are off"}, 404)
        if refusal := _refusal(request, list(SOUND_TYPES)):
            return JSONResponse({"error": refusal[1]}, refusal[0])
        if (raw := await _body(request)) is None:
            return JSONResponse({"error": "the recording is too long"}, 413)
        try:
            async with slots:
                text = await run_in_threadpool(voice.hear, raw, request.headers["content-type"].split(";")[0])
        except (ValueError, subprocess.TimeoutExpired):
            return JSONResponse({"error": "there is no sound in the recording"}, 400)
        return JSONResponse({"text": text[:MAX_QUESTION]})

    async def ask(request):
        if refusal := _refusal(request, ["application/json"]):
            return JSONResponse({"error": refusal[1]}, refusal[0])
        if (raw := await _body(request)) is None:
            return JSONResponse({"error": "the request is too large"}, 413)
        try:
            args = parse_question(json.loads(raw), bundle.duration)
        except BadRequest as e:
            return JSONResponse({"error": str(e)}, 400)
        except (ValueError, RecursionError):
            return JSONResponse({"error": "not JSON"}, 400)
        args["search"] = args["search"] and provider.can_search
        args["aloud"] = args["aloud"] and voice is not None
        return StreamingResponse(answer(args), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    async def answer(args):
        """@relation(R-ASK-5, R-SAFE-5, scope=function)"""
        loop, events, stop = asyncio.get_running_loop(), asyncio.Queue(), threading.Event()

        def send(event, data):
            loop.call_soon_threadsafe(events.put_nowait, sse(event, data))

        def work():
            answering = Answering(bundle, args, send, stop, voice)
            started = time.monotonic()
            try:
                request = replace(build_request(bundle, effort=effort, **args), stop=stop)
                reply = provider.complete(request, answering.on_text)
                answering.finish(reply)
            finally:
                answering.close()
            send("done", {"model": reply.model, "seconds": round(time.monotonic() - started, 1),
                          "input_tokens": reply.input_tokens, "cached_tokens": reply.cached_tokens,
                          "output_tokens": reply.output_tokens, "searches": reply.searches,
                          "cost_usd": reply.cost_usd})

        async def run():
            try:
                async with slots:
                    if not stop.is_set():
                        # when the viewer stops, the place is free at once, even if the model is silent
                        await anyio.to_thread.run_sync(work, abandon_on_cancel=True)
            except Stopped:
                pass
            except LLMError as e:
                send("error", {"message": str(e)})
            except Exception as e:  # the viewer must not wait forever
                log.exception("a question failed")
                send("error", {"message": f"the server failed: {type(e).__name__}. The terminal says more."})
                raise
            finally:
                loop.call_soon(events.put_nowait, None)

        task = asyncio.create_task(run())
        try:
            while (event := await events.get()) is not None:
                yield event
        finally:
            stop.set()
            task.cancel()
            task.add_done_callback(lambda t: t.cancelled() or t.exception())  # seen: the viewer got the error event

    middleware = [Middleware(TrustedHostMiddleware, allowed_hosts=list(hosts))]
    if token:
        middleware.append(Middleware(Token, token=token))
    return Starlette(
        routes=[Route("/", page), Route("/api/info", info), Route("/api/ask", ask, methods=["POST"]),
                Route("/api/transcribe", transcribe, methods=["POST"]),
                Route("/bundle/{name:path}", bundle_file), Mount("/static", StaticFiles(directory=static))],
        middleware=middleware)


def _page(url):
    """The address without the place on the page, to compare two of them."""
    return url.split("#")[0].rstrip("/")


class Answering:
    """Turns the text of the model into events: text, drawings, moments for the board, sound and links to web pages."""

    def __init__(self, bundle, args, send, stop, voice):
        self.bundle, self.now, self.anchors = bundle, args["t"], bundle.visible(args["t"])
        self.send, self.stop = send, stop
        self.blocks, self.text, self.shown = BlockFilter(), "", set()
        self.sentences, self.to_say, self.speaker = Sentences(), queue.Queue(), None
        if args["aloud"]:
            self.voice = voice
            self.speaker = threading.Thread(target=self._speak, daemon=True)
            self.speaker.start()

    def on_text(self, piece):
        if self.stop.is_set():
            raise Stopped  # ends the call to the model, too
        text, blocks = self.blocks.feed(piece)
        self._show(text)
        for kind, block in blocks:
            if kind in self.shown:
                continue  # one of each kind for an answer
            if kind == "board":
                found = {"pictures": read_board(block, self.bundle, self.now)}
            elif kind == "change":
                found = read_change(block, self.bundle, self.now) or {}
            else:
                found = {"shapes": place(read_shapes(block), self.anchors)}
            if any(found.values()):
                self.shown.add(kind)
                self.send(kind, found)

    def _show(self, text):
        if text:
            self.text += text
            self.send("text", {"text": text})
            if self.speaker:
                for s in self.sentences.feed(text):
                    self.to_say.put(s)

    def finish(self, reply):
        """@relation(R-ASK-4, scope=function)"""
        self._show(self.blocks.end())
        linked, seen = {_page(url): (url, title) for title, url in WEB_LINK.findall(self.text)}, set()
        for s in reply.sources:  # only pages that a search returned; the model could make up an address
            page = _page(s["url"])
            if (s.get("cited") or page in linked) and page not in seen and WEB_ADDRESS.match(s["url"]):
                seen.add(page)
                url, title = linked.get(page, (s["url"], ""))  # as the answer writes it, so that the page finds it
                if s["title"] != s["url"]:
                    title = s["title"]
                self.send("citation", {"url": url, "title": (title or url)[:200]})
        if self.speaker:
            for s in self.sentences.end():
                self.to_say.put(s)
            self.to_say.put(None)
            self.speaker.join()

    def close(self):
        self.to_say.put(None)

    def _speak(self):
        while (sentence := self.to_say.get()) is not None:
            if self.stop.is_set():
                return
            try:
                sound = self.voice.say(sentence)
            except Exception as e:  # the written answer is still good
                self.send("audio", {"error": f"the voice failed: {type(e).__name__}"})
                return
            self.send("audio", {"wav_b64": base64.b64encode(sound).decode(), "text": sentence})


def lan_address():
    """The address of this machine in the local network. Nothing is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # an address for documentation; connect() only picks the route
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def serve(bundle_dir, provider, host="127.0.0.1", port=8420, effort="low", voice=None):
    import uvicorn

    app, extra = None, {}
    address = f"http://localhost:{port}"
    if host not in ("127.0.0.1", "localhost"):
        import segno

        token = secrets.token_urlsafe(24)
        # any name is fine here: a page that points its own name to this machine does not have the cookie
        extra = {"token": token, "hosts": ["*"]}
        address = f"http://{lan_address() if host == '0.0.0.0' else host}:{port}/?token={token}"
        segno.make(address).terminal(compact=True)
        print("Anyone in your network with this address can ask questions at your cost. Every start changes it.")
    app = create_app(bundle_dir, provider, effort, voice, **extra)
    print(f"{address}\nanswers from {provider.name} ({provider.model}). Stop with Ctrl+C.", flush=True)
    if voice:
        threading.Thread(target=voice.warm_up, daemon=True).start()
    uvicorn.run(app, host=host, port=port, log_level="warning", timeout_graceful_shutdown=2)
