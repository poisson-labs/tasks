"""Two cards whose decoding differs: which settings, and both values.

`init` writes different sampling settings for OpenAI and for Anthropic, so two default runs cannot
be compared, and the answer said only that the settings were not the same.

- **SN.1** the reason names each setting that differs, with each card's value in the cards' order,
  and no setting that is the same.  A setting a run left out is `not sent`, as its file has it.
- **SN.2** `init`'s own files for two providers: the defaults differ in the two settings the reason
  names, and the options `docs/config.md` gives make an OpenAI file and an Anthropic file whose
  sampling settings are equal.
- **SN.3** for a model OpenAI takes at `"none"` only, those options are refused by `doctor`, which is
  what the page says: no pair of settings compares it with an Anthropic model.
- **SN.4** `docs/config.md` says both, and `docs/commands.md` points there.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from tests.fd4_support import shipped_artifacts
from tests.fd5_support import World, calibration, config, invoke, world, write_config

__all__ = ["world"]

REPO = Path(__file__).resolve().parents[1]
BASE = {"temperature": 1.0, "top_p": 1.0, "reasoning_effort": "none", "max_tokens": 2048}
UNSENT = ["--top-p", "not sent", "--reasoning-effort", "not sent"]


def reason(a: Mapping[str, Any], b: Mapping[str, Any]) -> str:
    card = shipped_artifacts()[0]
    one, two = (dataclasses.replace(card, provenance=dataclasses.replace(
        card.provenance, decoding=dict(held))) for held in (a, b))
    answer = calibration().comparable(one, two)
    assert answer.field == "decoding", answer
    return str(answer.reason)


@pytest.mark.parametrize(("other", "said"), [
    ({"max_tokens": 4096}, "max_tokens is 2048 on one card and 4096 on the other"),
    ({"temperature": 0.7}, "temperature is 1.0 on one card and 0.7 on the other"),
    ({"top_p": "not sent"}, "top_p is 1.0 on one card and not sent on the other"),
    ({"top_p": "not sent", "reasoning_effort": "not sent"},
     "top_p is 1.0 on one card and not sent on the other, and reasoning_effort is none on one "
     "card and not sent on the other"),
])
def test_sn_1_the_reason_names_each_setting_and_both_values(
    other: dict[str, Any], said: str
) -> None:
    assert reason(BASE, {**BASE, **other}) == f"the decoding differs: {said}"


def test_sn_1_the_values_are_in_the_cards_order() -> None:
    assert reason({**BASE, "top_p": "not sent"}, BASE) == (
        "the decoding differs: top_p is not sent on one card and 1.0 on the other")


def decoding_of(world: World, flags: Sequence[str]) -> dict[str, Any]:
    made = write_config(world.work / "tasks.toml", flags)
    return dict(config().resolve_plan(made).decoding)


def test_sn_2_the_defaults_differ_and_the_pages_options_make_them_equal(world: World) -> None:
    claude = decoding_of(world, ["--provider", "anthropic", "--model", "claude-haiku-5-5"])
    default = decoding_of(world, ["--model", "gpt-5.4-mini", "--no-price"])
    said = reason(default, claude)
    assert "top_p is" in said and "reasoning_effort is" in said, said
    assert "temperature" not in said and "max_tokens" not in said, said
    unsent = decoding_of(world, ["--model", "gpt-5.4-mini", "--no-price", *UNSENT])
    sampling = calibration()._sampling_fields
    assert sampling(unsent) == sampling(claude)


@pytest.mark.parametrize(("model", "code"), [("gpt-5.4-mini", 0), ("gpt-6-luna", 4)])
def test_sn_3_a_model_taken_at_none_only_cannot_leave_the_effort_out(
    model: str, code: int, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_config(world.work / "tasks.toml",
                 ["--model", model, "--no-price", "--api-key-env", "", *UNSENT])
    ran = invoke(["doctor", "--offline"], prog="poisson-tasks", monkeypatch=monkeypatch)
    row = " ".join(next(line for line in ran.lines if line.startswith("  config ")).split())
    assert row.startswith("config ok " if code == 0 else "config not ok [decoding]"), ran


def test_sn_4_the_pages_say_it() -> None:
    page = (REPO / "docs" / "config.md").read_text(encoding="utf-8")
    section = page[page.index("### `[decoding]`"):page.index("### `[limits]`")]
    assert '--top-p "not sent" --reasoning-effort "not sent"' in section
    assert re.search(r"no pair of settings", section), section
    commands = (REPO / "docs" / "commands.md").read_text(encoding="utf-8")
    line = next(line for line in commands.splitlines() if "measured another way" in line)
    assert "config.md#decoding" in line, line
