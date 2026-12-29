"""What the gate does to a request and to an answer: `_wheel.request_as_before`,
`_wheel.wire_args` and `_wheel.whole_answer_as_stream`.

- A request keeps the shape providers were sent so far: the limit goes as `max_completion_tokens`,
  which OpenAI's reasoning models need, and a tool message carries no `name`.  Nothing else in it
  changes, and the request the harness holds is not touched.
- The one request built by hand carries what the harness's requests carry.
- An endpoint that answers with one JSON document where a stream was asked for is read as the
  events of that document, which say exactly what it says.  Whether it is a document is read from
  its first byte, never from its content type.  Everything else passes through as it came.
"""

from __future__ import annotations

import asyncio
import copy
import json
from collections.abc import AsyncIterator, Sequence
from typing import Any

import pytest

from tests.vu_gate_support import (
    BODY,
    DOCUMENT,
    DONE,
    END,
    EVENTS,
    FIRST,
    REPORT,
    Endpoint,
    Reply,
    _served,
    answer,
    chat_dialect,
    document,
    endpoint,
    relayed,
    wheel,
)

__all__ = ["_served", "endpoint"]

# ---------------------------------------------------------------------------
# the request
# ---------------------------------------------------------------------------


def test_the_limit_goes_under_the_name_it_went_under_in_the_same_place() -> None:
    body = {"model": "m", "max_tokens": 2048, "temperature": 1.0, "messages": []}
    held = copy.deepcopy(body)
    assert list(wheel().request_as_before(body).items()) == [
        ("model", "m"), ("max_completion_tokens", 2048), ("temperature", 1.0), ("messages", [])]
    assert body == held and list(body) == list(held)


@pytest.mark.parametrize("body", [
    {"model": "m", "max_tokens": 1, "max_completion_tokens": 2, "messages": []},
    {"model": "m", "max_completion_tokens": 2, "messages": []},
    {"model": "m", "messages": [], "stream": True, "stream_options": {"include_usage": True}},
], ids=["both", "the-new-one-alone", "neither"])
def test_a_request_with_both_limits_or_neither_is_left_alone(body: dict[str, Any]) -> None:
    assert list(wheel().request_as_before(copy.deepcopy(body)).items()) == list(body.items())


def test_only_a_tool_message_loses_its_name() -> None:
    call = {"id": "t", "type": "function", "function": {"name": "f", "arguments": "{}"}}
    messages = [
        {"role": "system", "content": "s", "name": "kept"},
        {"role": "user", "content": "u", "name": "kept"},
        {"role": "assistant", "content": None, "name": "kept", "tool_calls": [call]},
        {"role": "tool", "content": "t", "tool_call_id": "t", "name": "f"},
        {"role": "tool", "content": "t", "tool_call_id": "t"},
    ]
    body = {"model": "m", "messages": messages, "tools": [{"name": "f"}]}
    held = copy.deepcopy(body)
    sent = wheel().request_as_before(body)
    assert sent == {**held, "messages": [
        *held["messages"][:3], {"role": "tool", "content": "t", "tool_call_id": "t"},
        {"role": "tool", "content": "t", "tool_call_id": "t"}]}
    assert body == held


def test_a_relayed_request_goes_out_in_that_shape(
    endpoint: Endpoint, monkeypatch: pytest.MonkeyPatch
) -> None:
    from verifiers.v1.clients.eval import EvalClient

    sent: list[Any] = []
    real = EvalClient.relay

    async def seen(self: Any, dialect: Any, body: Any, *args: Any, **kwargs: Any) -> Any:
        sent.append(body)
        return await real(self, dialect, body, *args, **kwargs)

    monkeypatch.setattr(EvalClient, "relay", seen)
    monkeypatch.setitem(BODY, "max_tokens", 2048)
    relayed(endpoint, Reply(FIRST + END + REPORT + DONE))
    (body,) = sent
    assert body["max_completion_tokens"] == 2048 and "max_tokens" not in body
    assert body["stream"] is True and body["stream_options"] == {"include_usage": True}


def wire_args_so_far(sampling: Any) -> dict[str, Any]:
    """What verifiers 0.3.1's own `SamplingConfig.wire_args()` gave for settings with no
    `max_tokens` of their own, which is how a run holds them: its limit is under `extra_body`."""
    args = sampling.model_dump(exclude_none=True)
    extra = {key: value for key, value in args.pop("extra_body", {}).items() if value is not None}
    return {**extra, **args}


@pytest.mark.parametrize(("settings", "sent"), [
    ({"temperature": 0.5, "top_p": 0.9, "reasoning_effort": "low", "max_tokens": 2048},
     {"temperature": 0.5, "top_p": 0.9, "reasoning_effort": "low", "max_completion_tokens": 2048}),
    ({"temperature": 0.5, "top_p": 0.9, "reasoning_effort": "low",
      "extra_body": {"max_completion_tokens": 2048}},
     {"temperature": 0.5, "top_p": 0.9, "reasoning_effort": "low", "max_completion_tokens": 2048}),
    ({}, {}),
    ({"temperature": 1.0, "extra_body": {"max_completion_tokens": 2048, "seed": None}},
     {"temperature": 1.0, "max_completion_tokens": 2048}),
], ids=["all-four", "all-four-as-a-run-holds-them", "none", "a-null-under-extra-body"])
def test_the_request_built_by_hand_carries_what_the_harness_sends(
    settings: dict[str, Any], sent: dict[str, Any]
) -> None:
    import verifiers.v1 as vf

    assert wheel().wire_args(vf.SamplingConfig(**settings)) == sent
    if "max_tokens" not in settings:
        assert wire_args_so_far(vf.SamplingConfig(**settings)) == sent


# ---------------------------------------------------------------------------
# a whole answer, read as a stream
# ---------------------------------------------------------------------------


def a_reply(pieces: Sequence[bytes], kind: str | None, *, breaks: bool = False,
            asked: list[int] | None = None, closed: list[bool] | None = None) -> Any:
    """A reply as verifiers' client gives one, whose pieces come as they are listed here."""
    from verifiers.v1.clients.client import RelayReply

    async def chunks() -> AsyncIterator[bytes]:
        for index, piece in enumerate(pieces):
            if asked is not None:
                asked.append(index)
            yield piece
        if breaks:
            raise ConnectionError("the connection broke")

    async def close() -> None:
        if closed is not None:
            closed.append(True)

    return RelayReply(content_type=kind, chunks=chunks(), close=close)


async def pieces_of(reply: Any) -> list[bytes]:
    return [piece async for piece in reply.chunks]


def tool_call(name: str) -> dict[str, Any]:
    return {"id": f"call-{name}", "type": "function",
            "function": {"name": name, "arguments": json.dumps({"of": name})}}


MESSAGES: dict[str, dict[str, Any]] = {
    "text": {},
    "one tool call": {"message": {"role": "assistant", "content": None,
                                  "tool_calls": [tool_call("a")]}, "finish": "tool_calls"},
    "two tool calls": {"message": {"role": "assistant", "content": None,
                                   "tool_calls": [tool_call("a"), tool_call("b")]},
                       "finish": "tool_calls"},
    "text with a tool call": {"message": {"role": "assistant", "content": "first this",
                                          "tool_calls": [tool_call("a")]},
                              "finish": "tool_calls"},
    "cut at the length limit": {"finish": "length"},
    "no usage": {"usage": None},
    "with reasoning": {"message": {"role": "assistant", "content": "ready",
                                   "reasoning_content": "thought about it"}},
}


def in_pieces(data: bytes) -> list[bytes]:
    return [data[at:at + 40] for at in range(0, len(data), 40)]


ARRIVALS = {
    "in one piece": lambda data: [data],
    "after blank lines": lambda data: [b"\n\n", b" \n" + data + b"\n"],
    "in several pieces": in_pieces,
}


@pytest.mark.parametrize("arrives", ARRIVALS)
@pytest.mark.parametrize("name", MESSAGES)
def test_the_events_made_of_a_document_say_what_it_says(name: str, arrives: str) -> None:
    dialect, held = chat_dialect(), answer(**MESSAGES[name])
    reply = a_reply(ARRIVALS[arrives](json.dumps(held).encode()), DOCUMENT)
    events = asyncio.run(pieces_of(wheel().whole_answer_as_stream(reply, dialect)))
    parser = dialect.stream_parser()
    for event in events:
        parser.feed(event)
    assert dialect.is_terminal_event(events[-1])
    read = parser.finish().model_dump(exclude={"raw"})
    assert read == dialect.parse_response(dialect.validate_response(held)).model_dump(
        exclude={"raw"})
    calls = read["message"]["tool_calls"] or []
    assert len(calls) == len(MESSAGES[name].get("message", {}).get("tool_calls", []))


@pytest.mark.parametrize("kind", [DOCUMENT, "text/plain", EVENTS, None])
def test_a_document_is_known_by_its_body_under_any_content_type(
    kind: str | None, endpoint: Endpoint
) -> None:
    call = relayed(endpoint, Reply(document(), kind))
    assert call.told[-1][0] == "after"
    assert call.passed.startswith(b"data: ") and call.passed.endswith(DONE)
    assert call.kind == relayed(endpoint, Reply(document(), kind), gates=0).kind


STREAM = [FIRST, END, REPORT, DONE]
AS_THEY_CAME: dict[str, tuple[list[bytes], str | None]] = {
    "a stream": (STREAM, EVENTS),
    "a stream typed as a document": (STREAM, DOCUMENT),
    "a stream with no type": (STREAM, None),
    "a stream that opens with a comment": ([b": ping\n\n", *STREAM], EVENTS),
    "an error body": ([b'{"error": {"message": "no", "code": 7}}'], DOCUMENT),
    "JSON with no choices": ([b'\n{"object": "list",', b' "data": []}'], DOCUMENT),
    "an empty body": ([], DOCUMENT),
    "a blank body": ([b"\n", b" "], DOCUMENT),
    "a document cut": ([document()[:60]], DOCUMENT),
}


@pytest.mark.parametrize("name", AS_THEY_CAME)
def test_anything_else_passes_as_it_came(name: str) -> None:
    pieces, kind = AS_THEY_CAME[name]
    reply = wheel().whole_answer_as_stream(a_reply(pieces, kind), chat_dialect())
    assert reply.content_type == kind
    assert b"".join(asyncio.run(pieces_of(reply))) == b"".join(pieces)


@pytest.mark.parametrize("kind", [EVENTS, DOCUMENT, None])
def test_a_streams_event_is_passed_on_before_the_next_is_asked_for(kind: str | None) -> None:
    asked: list[int] = []
    reply = wheel().whole_answer_as_stream(a_reply(STREAM, kind, asked=asked), chat_dialect())
    assert asked == [], "nothing is read before the reader asks"

    async def read() -> None:
        for index, piece in enumerate(STREAM):
            assert await anext(reply.chunks) == piece
            assert asked == list(range(index + 1))

    asyncio.run(read())


def test_a_connection_that_breaks_inside_a_document_reaches_the_reader(endpoint: Endpoint) -> None:
    reply = wheel().whole_answer_as_stream(
        a_reply([document()[:60]], DOCUMENT, breaks=True), chat_dialect())
    with pytest.raises(ConnectionError):
        asyncio.run(pieces_of(reply))
    call = relayed(endpoint, Reply(document()[:60], DOCUMENT, breaks=True))
    assert call.raised is not None and call.closed >= 1


def test_a_reply_keeps_its_own_close() -> None:
    closed: list[bool] = []
    reply = wheel().whole_answer_as_stream(
        a_reply([document()], DOCUMENT, closed=closed), chat_dialect())
    asyncio.run(reply.close())
    assert closed == [True]
