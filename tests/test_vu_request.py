"""A request keeps the shape providers were sent so far: `_wheel.request_as_before`.

The limit goes as `max_completion_tokens`, which OpenAI's reasoning models need, and a tool message
carries no `name`.  Nothing else in the request changes, and the one the harness holds is not
touched.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from tests.vu_support import wheel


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
