"""Which refused call counts as an episode that outgrew the model's context window.

verifiers 0.5.2 ends such an episode as a finished one, and only the provider's refusal of its last
call says what happened.  A provider answers 400 for other reasons too, so the status alone does
not say it: the words do.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

from poisson_tasks import _wheel

needs_verifiers = pytest.mark.skipif(importlib.util.find_spec("verifiers") is None,
                                     reason="needs the verifiers extra")

OTHER_REASONS = {
    "a-field-it-does-not-take": (
        "Unsupported parameter: 'max_tokens' is not supported with this model. Use "
        "'max_completion_tokens' instead.", "unsupported_parameter"),
    "a-limit-too-high": (
        "max_tokens is too large: 200000. This model supports at most 128000 completion tokens.",
        "invalid_value"),
    "a-schema-it-refuses": (
        "Invalid schema for function 'lookup_order': None is not of type 'object'.",
        "invalid_function_parameters"),
}
THE_WINDOW = {
    "by-its-code": ("The request could not be handled.", "context_length_exceeded"),
    "by-its-words": (
        "This model's maximum context length is 16384 tokens. However, your request has 17002 "
        "input tokens. Please reduce the length of the input messages.", "BadRequestError"),
}


def refused(message: str, code: str) -> dict[str, Any]:
    """A saved trace whose second and last call the provider refused with 400."""
    body = json.dumps({"error": {"message": message, "code": code}})
    return {
        "stop_condition": "agent_completed",
        "calls": [
            {"usage": {"prompt_tokens": 900, "cached_input_tokens": 0, "completion_tokens": 20}},
            {"error": {"type": "ProviderError", "status_code": 400,
                       "message": f"upstream 400: {body}"}},
        ],
    }


CASES = [
    *(pytest.param(*said, 0, id=name) for name, said in OTHER_REASONS.items()),
    *(pytest.param(*said, 1, id=name) for name, said in THE_WINDOW.items()),
]


@pytest.mark.parametrize("message, code, counts", CASES)
def test_a_refusal_is_a_context_stop_by_its_words(message: str, code: str, counts: int) -> None:
    assert _wheel.is_context_stop(refused(message, code)) is bool(counts)


@needs_verifiers
@pytest.mark.parametrize("message, code, counts", CASES)
def test_the_count_of_context_stops_goes_by_the_words_too(
    message: str, code: str, counts: int, tmp_path: Path
) -> None:
    from poisson_tasks import calibration_run

    row = {"traces": [refused(message, code)]}
    (tmp_path / "traces.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    facts = calibration_run.trace_facts(tmp_path)
    assert facts == {"episodes": 1, "max_prompt_tokens": 900, "context_stops": counts}
