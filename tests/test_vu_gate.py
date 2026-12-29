"""The gate every model call passes, `_wheel.model_calls`: what it tells of a call, and when.

A spend cap is held by what the gate tells, so each way a call can end is one case here, called
through verifiers' own client against a server on this machine that sends exactly that reply
(`tests/vu_gate_support.py`).

- A call gets exactly one of these: `used` and then `after` (an answer with its usage); `after`
  alone (an answer with none, or with a usage of zeros); `used` alone (the usage came and the
  answer did not end); `broke_off` alone (the endpoint took the call up and it ended with neither);
  or none of them (it was never taken up, or its body ended by itself and holds no answer).
- `before` comes first, and one that raises keeps the call from being sent.
- What the reader gets is what the endpoint sent, and the endpoint's reply is closed.
- An exception from any of the four reaches the caller.  One from the reader of the stream's
  events does not: the bytes still pass.
- Two gates open at once are each told once.
- The client's two methods are what they were once the gate is closed, however it is closed.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from tests.vu_gate_support import (
    ANSWERS_AS,
    BODY,
    BROKEN,
    DOCUMENT,
    DONE,
    END,
    FAILED,
    FIRST,
    KEY_VAR,
    REPORT,
    RUNNING,
    USED,
    ZEROS,
    Endpoint,
    Reply,
    _served,
    chat_dialect,
    document,
    endpoint,
    recorder,
    relayed,
    wheel,
    with_a_null_error,
)

__all__ = ["_served", "endpoint"]

ANSWERED = [("used", USED), ("after", ANSWERS_AS, True)]
NO_USAGE = [("after", ANSWERS_AS, False)]
ONLY_USED = [("used", USED)]
BROKE_OFF = [("broke_off",)]
NOTHING: list[tuple[Any, ...]] = []

WHOLE = FIRST + END + REPORT + DONE
HALF = document()[:60]
ZERO_USAGE = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

ENDS: dict[str, tuple[Reply, list[tuple[Any, ...]]]] = {
    # an answer
    "a stream to its end": (Reply(WHOLE), ANSWERED),
    "a running usage on every event": (Reply(RUNNING + REPORT + DONE), ANSWERED),
    "a whole stream with no usage": (Reply(FIRST + END + DONE), NO_USAGE),
    "a whole stream with a usage of zeros": (Reply(FIRST + END + ZEROS + DONE), NO_USAGE),
    "a stream whose events each hold a null error": (Reply(with_a_null_error(WHOLE)), ANSWERED),
    # the usage came, the end did not
    "cut after its usage": (Reply(FIRST + END + REPORT), ONLY_USED),
    "an error event after its usage": (Reply(FIRST + REPORT + FAILED), ONLY_USED),
    "an event that is not JSON after its usage": (Reply(FIRST + REPORT + BROKEN + END + DONE),
                                                  ONLY_USED),
    "the connection breaks after its usage": (Reply(FIRST + REPORT, breaks=True), ONLY_USED),
    # neither came
    "cut before its usage": (Reply(FIRST + END), BROKE_OFF),
    "an event that is not JSON before its usage": (Reply(FIRST + BROKEN + END + REPORT + DONE),
                                                   BROKE_OFF),
    "the connection breaks inside the first event": (Reply(FIRST[:40], breaks=True), BROKE_OFF),
    "the connection breaks inside a document": (Reply(HALF, DOCUMENT, breaks=True), BROKE_OFF),
    "a document cut whose reply ends in good order": (Reply(HALF, DOCUMENT), BROKE_OFF),
    # never taken up, or no answer in it
    "a reply with no event in it": (Reply(b": ping\n\n"), NOTHING),
    "an error event first, and events of an answer after it": (Reply(FAILED + WHOLE), NOTHING),
    "an error event first": (Reply(FAILED), NOTHING),
    "an error body": (Reply(b'{"error": {"message": "no", "code": 7}}', DOCUMENT), NOTHING),
    "JSON that is no answer": (Reply(b'{"object": "list", "data": []}', DOCUMENT), NOTHING),
    "an empty body": (Reply(b"", DOCUMENT), NOTHING),
}


@pytest.mark.parametrize("name", ENDS)
def test_each_way_a_call_ends_is_told_once_as_what_it_was(name: str, endpoint: Endpoint) -> None:
    reply, told = ENDS[name]
    call = relayed(endpoint, reply)
    assert call.told == [("before",), *told]
    assert call.passed == (b"" if reply.breaks and call.passed == b"" else reply.data)
    assert call.closed >= 1
    assert (call.raised is not None) is reply.breaks


@pytest.mark.parametrize(("usage", "told"), [
    ({}, ANSWERED), ({"usage": None}, NO_USAGE), ({"usage": ZERO_USAGE}, NO_USAGE),
], ids=["with its usage", "with none", "with a usage of zeros"])
def test_a_whole_document_is_told_as_a_stream_is(
    usage: dict[str, Any], told: list[tuple[Any, ...]], endpoint: Endpoint
) -> None:
    call = relayed(endpoint, Reply(document(**usage), DOCUMENT))
    assert call.told == [("before",), *told]
    assert call.closed >= 1 and call.raised is None


@pytest.mark.parametrize(("after", "told"), [(1, BROKE_OFF), (3, ONLY_USED)],
                         ids=["before its usage", "after its usage"])
def test_a_reader_that_stops_early_is_told_by_what_had_come(
    after: int, told: list[tuple[Any, ...]], endpoint: Endpoint
) -> None:
    call = relayed(endpoint, Reply(WHOLE), stop_after=after)
    assert call.told == [("before",), *told]
    assert call.passed == b"".join([FIRST, END, REPORT][:after])
    assert call.closed >= 1


def test_a_refused_call_is_told_as_none_of_them(endpoint: Endpoint) -> None:
    call = relayed(endpoint, Reply(b'{"error": {"message": "overloaded"}}', DOCUMENT, status=500))
    assert call.told == [("before",)]
    assert call.raised is not None


def test_a_call_that_is_stopped_is_not_sent(endpoint: Endpoint) -> None:
    served = endpoint.served
    call = relayed(endpoint, Reply(WHOLE), raises="before")
    assert str(call.raised) == "raised in before"
    assert call.told == [("before",)]
    assert endpoint.served == served


@pytest.mark.parametrize(("raises", "reply"), [
    ("used", Reply(WHOLE)), ("used", Reply(FIRST + REPORT)), ("broke_off", Reply(FIRST)),
    ("after", Reply(WHOLE)), ("after", Reply(document(), DOCUMENT)),
], ids=["used", "used-of-a-cut-stream", "broke_off", "after", "after-of-a-document"])
def test_an_exception_from_a_callback_reaches_the_caller(
    raises: str, reply: Reply, endpoint: Endpoint
) -> None:
    call = relayed(endpoint, reply, raises=raises)
    assert str(call.raised) == f"raised in {raises}"
    assert [told[0] for told in call.told].count(raises) == 1
    assert call.closed >= 1


def test_an_answer_that_cannot_be_put_together_broke_off(endpoint: Endpoint) -> None:
    """The reader of the events fails at the last one: the bytes still pass, and nobody is told
    that the call was answered."""
    real = chat_dialect()

    class Unreadable:
        def __init__(self) -> None:
            self._parser = real.stream_parser()

        def __getattr__(self, name: str) -> Any:
            return getattr(self._parser, name)

        def finish(self) -> Any:
            raise ValueError("no answer in these events")

    class Dialect:
        def __getattr__(self, name: str) -> Any:
            return getattr(real, name)

        def stream_parser(self) -> Any:
            return Unreadable()

    call = relayed(endpoint, Reply(WHOLE), dialect=Dialect())
    assert call.told == [("before",), *BROKE_OFF]
    assert (call.passed, call.raised) == (WHOLE, None)


@pytest.mark.parametrize("name", [
    "a stream to its end", "cut after its usage", "cut before its usage",
    "a document cut whose reply ends in good order",
])
def test_two_open_gates_are_each_told_once(name: str, endpoint: Endpoint) -> None:
    reply, told = ENDS[name]
    call = relayed(endpoint, reply, gates=2)
    for level in (1, 2):
        assert [one[:-1] for one in call.told if one[-1] == level] == [("before",), *told]
    assert call.passed == reply.data


def test_the_clients_other_method_is_told_the_same(endpoint: Endpoint) -> None:
    import verifiers.v1 as vf
    from verifiers.v1.clients.eval import EvalClient

    body = {key: value for key, value in BODY.items() if not key.startswith("stream")}
    client = EvalClient(vf.EvalClientConfig(base_url=endpoint.base_url, api_key_var=KEY_VAR))

    def asked(reply: Reply, raises: str | None = None) -> tuple[list[tuple[Any, ...]], str]:
        endpoint.reply, told, error = reply, [], ""
        with wheel().model_calls(**recorder(told, raises=raises)):
            try:
                asyncio.run(client.get_response(chat_dialect(), dict(body), vf.SamplingConfig(),
                                                session_id="s1"))
            except Exception as raised:  # noqa: BLE001 - looked at below
                error = str(raised)
        return told, error

    assert asked(Reply(document(), DOCUMENT)) == ([("before",), *ANSWERED], "")
    assert asked(Reply(document(usage=None), DOCUMENT)) == ([("before",), *NO_USAGE], "")
    assert asked(Reply(HALF, DOCUMENT, breaks=True))[0] == [("before",)]
    served = endpoint.served
    assert asked(Reply(document(), DOCUMENT), raises="before")[1] == "raised in before"
    assert endpoint.served == served
    for name in ("used", "after"):
        assert asked(Reply(document(), DOCUMENT), raises=name)[1] == f"raised in {name}"


@pytest.mark.parametrize("raising", [False, True], ids=["closed", "after-an-exception"])
def test_the_gate_puts_both_methods_back(raising: bool) -> None:
    from verifiers.v1.clients.eval import EvalClient

    real = EvalClient.get_response, EvalClient.relay
    try:
        with wheel().model_calls():
            inside = EvalClient.get_response, EvalClient.relay
            if raising:
                raise RuntimeError("stopped")
    except RuntimeError:
        pass
    assert (EvalClient.get_response, EvalClient.relay) == real
    assert inside[0] is not real[0] and inside[1] is not real[1]
