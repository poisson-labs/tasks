"""What the tests of the gate over model calls share (`tests/test_vu_gate.py`,
`tests/test_vu_answers.py`): a small server that sends one reply exactly as it is written here, and
one call through verifiers' own client under the gate, with everything the gate told and passed on.

The client's `relay` is called directly, as verifiers calls it for a call that streams: the harness
the package pins may not ask for a stream itself, and the gate has to be right on both of the
client's methods whichever one the harness uses.

A reply is a content type and bytes.  One that breaks off is announced longer than it is, so the
connection ends in the middle of it.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

KEY_VAR = "FIXTURE_API_KEY"
ANSWERS_AS = "answers-as-this"
USAGE = {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100,
         "prompt_tokens_details": {"cached_tokens": 400}}
USED = (600, 400, 100)
"""`USAGE` as verifiers records it: input less the cached part, cached input, output."""
EVENTS, DOCUMENT = "text/event-stream", "application/json"
BODY = {"model": "asked-for-this", "stream": True, "stream_options": {"include_usage": True},
        "messages": [{"role": "user", "content": "hi"}]}

_HEAD = {"id": "c1", "object": "chat.completion.chunk", "created": 1, "model": ANSWERS_AS}


def event(value: Any) -> bytes:
    text = value if isinstance(value, bytes) else json.dumps(value).encode()
    return b"data: " + text + b"\n\n"


def chunk(delta: dict[str, Any], finish: str | None = None, **more: Any) -> bytes:
    return event({**_HEAD, "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
                  **more})


FIRST = chunk({"role": "assistant", "content": "ready"})
END = chunk({}, "stop")
REPORT = event({**_HEAD, "choices": [], "usage": USAGE})
ZEROS = event({**_HEAD, "choices": [], "usage": dict.fromkeys(
    ("prompt_tokens", "completion_tokens", "total_tokens"), 0)})
RUNNING = chunk({"role": "assistant", "content": "ready"},
                usage={**USAGE, "completion_tokens": 1, "total_tokens": 1001})
"""The first event of a stream that carries the usage so far on every event."""
BROKEN = event(b"{broken")
FAILED = event({"error": {"message": "upstream died"}})
DONE = event(b"[DONE]")


def with_a_null_error(stream: bytes) -> bytes:
    """The same events, each with `"error": null` in it, as some endpoints write every one."""
    return b"".join(
        one + b"\n\n" if one == DONE.strip() else event(
            {**json.loads(one.removeprefix(b"data: ")), "error": None})
        for one in stream.split(b"\n\n") if one)


def answer(message: dict[str, Any] | None = None, *, finish: str = "stop",
           usage: dict[str, Any] | None = USAGE) -> dict[str, Any]:
    """A whole chat completion."""
    held: dict[str, Any] = {
        "id": "c1", "object": "chat.completion", "created": 1, "model": ANSWERS_AS,
        "choices": [{"index": 0, "finish_reason": finish,
                     "message": message or {"role": "assistant", "content": "ready"}}],
    }
    if usage is not None:
        held["usage"] = usage
    return held


def document(**kwargs: Any) -> bytes:
    return json.dumps(answer(**kwargs)).encode()


@dataclasses.dataclass(frozen=True)
class Reply:
    """What the server sends: a content type (`None`: no such header), the bytes, whether the
    connection breaks after them, and the status."""

    data: bytes
    kind: str | None = EVENTS
    breaks: bool = False
    status: int = 200


class Endpoint:
    """A server on 127.0.0.1 that sends `reply` to every request, and counts them."""

    def __init__(self) -> None:
        self.reply = Reply(b"")
        self.served = 0
        endpoint = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                pass

            def do_POST(self) -> None:
                endpoint.served += 1
                self.rfile.read(int(self.headers.get("content-length") or 0))
                reply = endpoint.reply
                self.send_response(reply.status)
                if reply.kind is not None:
                    self.send_header("Content-Type", reply.kind)
                self.send_header("Content-Length",
                                 str(len(reply.data) + (50 if reply.breaks else 0)))
                self.end_headers()
                self.wfile.write(reply.data)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, args=(0.02,),
                                        daemon=True)
        self._thread.start()
        self.base_url = f"http://127.0.0.1:{self._server.server_address[1]}/v1"

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(10)


@pytest.fixture(scope="module")
def _served() -> Iterator[Endpoint]:
    made = Endpoint()
    try:
        yield made
    finally:
        made.close()


@pytest.fixture
def endpoint(_served: Endpoint, monkeypatch: pytest.MonkeyPatch) -> Endpoint:
    monkeypatch.setenv(KEY_VAR, "sk-made-up-0123456789")
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy",
                 "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    return _served


def wheel() -> Any:
    import importlib

    return importlib.import_module("poisson_tasks._wheel")


def chat_dialect() -> Any:
    """verifiers' reader of the chat completions format."""
    from verifiers.v1.dialects import DIALECTS

    (found,) = [dialect for dialect in DIALECTS if type(dialect).__name__ == "ChatDialect"]
    return found


def figures(usage: Any) -> tuple[int, int, int]:
    return (usage.prompt_tokens, usage.cached_input_tokens or 0, usage.completion_tokens)


Told = list[tuple[Any, ...]]


def recorder(told: Told, *, level: int = 0, raises: str | None = None) -> dict[str, Any]:
    """The four callbacks, each writing what it was told: `("before",)`, `("used", figures)`,
    `("broke_off",)` and `("after", the answering model, whether it reported a usage)`, with the
    gate's level last when there are two.  The one named `raises` raises after writing."""
    mark = (level,) if level else ()

    def tell(name: str, *facts: Any) -> None:
        told.append((name, *facts, *mark))
        if name == raises:
            raise RuntimeError(f"raised in {name}")

    return {
        "before": lambda session: tell("before"),
        "used": lambda session, usage: tell("used", figures(usage)),
        "broke_off": lambda session: tell("broke_off"),
        "after": lambda session, response: tell(
            "after", response.model, wheel().reports_usage(response.usage)),
    }


@dataclasses.dataclass
class Call:
    """One call: what the gate told in order, the bytes and the content type the reader got, how
    many times the reply under the gate was closed, and the exception the reader met."""

    told: Told
    passed: bytes = b""
    kind: str | None = None
    closed: int = 0
    raised: Exception | None = None


def relayed(endpoint: Endpoint, reply: Reply, *, gates: int = 1, raises: str | None = None,
            stop_after: int | None = None, dialect: Any = None) -> Call:
    """One call of `EvalClient.relay` under `gates` gates, its reply read as verifiers reads one:
    chunk by chunk to its end, or until `stop_after` of them, and then closed."""
    import verifiers.v1 as vf
    from verifiers.v1.clients.eval import EvalClient

    endpoint.reply = reply
    call = Call([])
    real = EvalClient.relay

    async def watched(self: Any, *args: Any, **kwargs: Any) -> Any:
        under = await real(self, *args, **kwargs)

        async def close() -> None:
            call.closed += 1
            await under.close()

        return dataclasses.replace(under, close=close)

    async def read() -> None:
        client = EvalClient(vf.EvalClientConfig(base_url=endpoint.base_url, api_key_var=KEY_VAR))
        got = await client.relay(dialect or chat_dialect(), dict(BODY), session_id="s1")
        call.kind = got.content_type
        try:
            count = 0
            async for piece in got.chunks:
                call.passed += piece
                count += 1
                if count == stop_after:
                    break
        finally:
            await got.close()

    EvalClient.relay = watched  # type: ignore[method-assign]
    try:
        with contextlib.ExitStack() as opened:
            for level in range(1, gates + 1):
                opened.enter_context(wheel().model_calls(**recorder(
                    call.told, level=level if gates > 1 else 0, raises=raises)))
            try:
                asyncio.run(read())
            except Exception as error:  # noqa: BLE001 - what the reader met, for the test to look at
                call.raised = error
    finally:
        EvalClient.relay = real  # type: ignore[method-assign]
    return call

