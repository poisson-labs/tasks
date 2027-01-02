"""A failed call is marked as an error on every format of tool file, for the user's own agent.

- **SQ11.1**: `ToolSession.call` marks it, and its text is the format's own as it was;
- **SQ11.2**: a transcript an earlier release kept, whose object does not have the mark on an
  OpenAI or an OpenAPI tool, is judged as it was, and on an MCP tool it is still no answer of ours.

That the server hands the mark on is held over the wire by `tests/test_ty_serve.py`.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.o2_support import acme, acme_flows, make, simulator

SHAPES = ("openai", "openapi-3.0", "mcp")


def _bundle(shape: str) -> Any:
    return make(acme(shape), "faults", 2, flows=acme_flows(shape))


def _answers(bundle: Any) -> list[dict[str, Any]]:
    from poisson_tasks.agent_session import ToolSession

    session = ToolSession(bundle)
    return [session.call(name, arguments) for name, arguments in bundle.reference_calls]


@pytest.mark.parametrize("shape", SHAPES)
def test_sq11_1_every_failed_call_is_marked(shape: str) -> None:
    bundle = _bundle(shape)
    sim = simulator()
    state, texts, failed = sim.start(bundle), [], []
    for call in bundle.reference_calls:
        state, answer = sim.step(bundle, state, call)
        texts.append(answer.text)
        failed.append(answer.code is not None)
    given = _answers(bundle)
    assert [answer["text"] for answer in given] == texts
    assert [answer["is_error"] for answer in given] == failed and sum(failed) == 2


@pytest.mark.parametrize("shape", SHAPES)
def test_sq11_2_a_kept_transcript_is_judged_as_it_was(shape: str) -> None:
    from poisson_tasks import transcripts

    bundle = _bundle(shape)
    now = _answers(bundle)
    for answers, ours in ((now, True), ([{**each, "is_error": False} for each in now],
                                       shape != "mcp"),
                          ([{**each, "is_error": True} for each in now], False)):
        given = transcripts._answers_given(bundle, bundle.reference_calls)
        assert all(transcripts._is_answer(json.dumps(held), each)
                   for held, each in zip(answers, given, strict=True)) is ours
