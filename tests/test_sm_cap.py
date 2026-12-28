"""`card --compare OTHER_RUN` on two runs whose caps on model calls differ.

- **SM8.1**: a cap on model calls that differs alone is `ok`, and is named first with both values,
  in the line, in `compare.md` and in `--json`'s `differences`;
- **SM8.2**: with one model on both, a shift is said to be the settings';
- **SM8.3**: anything that refused a comparison before still does, in the same words, with the cap
  beside it.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.cs_support import SENT, with_plan
from tests.fd3_support import needs_uv
from tests.fd4_support import RunFolders, fd4_runs
from tests.fd5_support import World, world
from tests.test_cs_compare import (
    ONE_MODEL,
    TWO_MODELS,
    compare,
    named_first,
    refused,
)
from tests.test_o2_run import OwnRun, own_run

__all__ = ["fd4_runs", "own_run", "world"]

CAP = (("max_model_calls", "32", "16"),)

Make = Callable[..., Path]


@pytest.fixture()
def make(fd4_runs: RunFolders, own_run: OwnRun, world: World) -> Make:
    """A copy of a scenario's run folder, or of the run on your own tools, under a name."""

    def copy(scenario: str, name: str, **changes: Any) -> Path:
        source = own_run.folder if scenario == "own" else fd4_runs[scenario].folder
        return with_plan(source, world.tmp / "runs" / name, **changes)

    return copy


def _said(a: str, b: str, meaning: str) -> str:
    return (f"the cap on model calls differs: {a} ran with max_model_calls 32, {b} with "
            f"max_model_calls 16; {meaning}: compare.md sets them side by side")


@needs_uv
def test_sm8_1_a_cap_that_differs_alone_is_named_first(
    make: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = (make("strict", "a", decoding=SENT),
            make("qwen", "b", decoding=SENT, max_model_calls=16))
    answer = compare(a, b, monkeypatch)
    named_first(answer, _said("a", "b", TWO_MODELS), "a", "b", CAP, ["max_model_calls"])
    turned = compare(make("qwen", "turned/b", decoding=SENT, max_model_calls=16),
                     make("strict", "turned/a", decoding=SENT), monkeypatch)
    assert turned.document["sentence"].startswith(
        "the cap on model calls differs: b ran with max_model_calls 16, a with max_model_calls 32;")


@needs_uv
def test_sm8_2_with_one_model_a_shift_is_the_settings(
    make: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = make("strict", "a"), make("strict_again", "b", max_model_calls=16)
    named_first(compare(a, b, monkeypatch), _said("a", "b", ONE_MODEL), "a", "b", CAP,
                ["max_model_calls"])


@needs_uv
@pytest.mark.parametrize("other", ["first_look", "leaky", "train", "generator_0"])
def test_sm8_3_the_cap_hides_no_refusal(
    other: str, make: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    a = make("strict", "a", decoding=SENT)
    alone = make(other, "alone/b", decoding=SENT)
    beside = make(other, "beside/b", decoding=SENT, max_model_calls=16)
    assert refused(compare(a, alone, monkeypatch)) == refused(compare(a, beside, monkeypatch))
