"""LR.1 to LR.5: `init`'s OpenAI default and price table, the card recipe's refusal, and what the
`anthropic` preset leaves unsent.

The invariants.
- **LR.1** `init` on the `openai` preset with no `--model` writes `model = "gpt-6-luna"` and the
  price 0.10, 0.01, 0.50 dollars per million tokens of input, cached input and output, read on
  2026-11-15.  gpt-5-nano-2025-08-07, the default until now, is retired by OpenAI on 2026-12-11.
- **LR.2** `config.PUBLISHED_PRICES` is exactly gpt-6-luna and claude-haiku-5-5 (0.10 / 0.01 /
  0.50, read 2026-11-15) and gpt-5-nano-2025-08-07 (0.05 / 0.005 / 0.40, read 2026-09-25); each is
  prefilled only on the one preset that serves it (`config.PUBLISHED_PRICE_PRESETS`); a model
  outside the table is prefilled nowhere; a given `--price` wins; `--no-price` writes none.
- **LR.3** a settings file with the `card` recipe and a `generator_version` other than `"4"` is
  refused, naming the card recipe and `"4"`, and no longer saying where the published cards were
  measured (they were measured at `"0"`, so the old sentence was untrue).  Retrofitted on main for
  generator 4: 0.4.3 shipped this at `"3"`, its generator's label.
- **LR.4** on `--provider anthropic`, `init` writes `top_p = "not sent"` and
  `reasoning_effort = "not sent"` and prints a `decoding` row naming both beside "not sent";
  `--top-p` and `--reasoning-effort` still set either; every other preset writes `1.0` and `"low"`
  and no such row.  Current Claude models refuse a request carrying both `temperature` and
  `top_p`.
- **LR.5** a run on a file `init` wrote for `anthropic` sends a body with `temperature` and with
  neither `top_p` nor `reasoning_effort` (lane V: a run needs the extra).

Every `init` here is the command, in this process, with no fetch and no key check; what it wrote is
read back from the file with `tomllib`.  LR.5 runs against the fixture model, which records every
request body.  No model is called and no key is read.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import World, config, error_lines, invoke, prog, world

__all__ = ["prog", "world"]

QUIET = ["init", "--yes", "--no-fetch", "--no-check-key"]
LUNA, HAIKU, NANO = "gpt-6-luna", "claude-haiku-5-5", "gpt-5-nano-2025-08-07"
NOT_SENT = "not sent"

TABLE = {
    LUNA: (0.10, 0.01, 0.50, "2026-11-15", "openai"),
    HAIKU: (0.10, 0.01, 0.50, "2026-11-15", "anthropic"),
    NANO: (0.05, 0.005, 0.40, "2026-09-25", "openai"),
}
"""The price table this release ships: per million tokens of input, cached input and output, the
date each was read, and the preset that serves the model."""

UNSENT_TOP_P = re.compile(r"top_p[^.]{0,80}not sent|not sent[^.]{0,80}top_p")
UNSENT_EFFORT = re.compile(
    r"reasoning[ _]effort[^.]{0,80}not sent|not sent[^.]{0,80}reasoning[ _]effort")


def written(world: World) -> dict[str, Any]:
    return tomllib.loads((world.work / "tasks.toml").read_text(encoding="utf-8"))


def said(ran: Any) -> str:
    return " ".join((ran.out + ran.err).split())


def price_of(table: dict[str, Any]) -> tuple[float, float, float, str] | None:
    price = table["model"].get("price")
    if price is None:
        return None
    return (price["input"], price["cached_input"], price["output"], price["read_on"])


# ---------------------------------------------------------------------------
# LR.1
# ---------------------------------------------------------------------------


def test_lr_1_init_on_openai_writes_gpt_6_luna_and_its_price(
    prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = invoke(QUIET, prog=prog, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    table = written(world)
    assert table["model"]["provider"] == "openai"
    assert table["model"]["name"] == LUNA
    assert price_of(table) == (0.10, 0.01, 0.50, "2026-11-15")
    assert "gpt-5-nano" not in (world.work / "tasks.toml").read_text(encoding="utf-8")


def test_lr_1_the_openai_presets_default_model_is_gpt_6_luna() -> None:
    assert config().PRESETS["openai"].default_model == LUNA
    assert config().config_from_init_args([]).model.name == LUNA


# ---------------------------------------------------------------------------
# LR.2
# ---------------------------------------------------------------------------


def test_lr_2_the_price_table_is_exactly_three_models_with_their_read_dates() -> None:
    table = config().PUBLISHED_PRICES
    assert set(table) == set(TABLE)
    for model, (given, cached, output, read_on, _) in TABLE.items():
        row = table[model]
        assert (row.input, row.cached_input, row.output, row.read_on) == (
            given, cached, output, read_on), model


def test_lr_2_each_model_is_prefilled_only_on_the_preset_that_serves_it() -> None:
    presets = config().PUBLISHED_PRICE_PRESETS
    assert {model: presets[model] for model in TABLE} == {
        model: row[4] for model, row in TABLE.items()}
    for model, row in TABLE.items():
        for preset in sorted(config().PRESETS):
            found = config().published_price(preset, model)
            if preset == row[4]:
                assert found is not None and found.input == row[0], (model, preset)
            else:
                assert found is None, (model, preset)


@pytest.mark.parametrize(
    ("flags", "expected"),
    [
        ([], (0.10, 0.01, 0.50, "2026-11-15")),
        (["--model", NANO], (0.05, 0.005, 0.40, "2026-09-25")),
        (["--provider", "anthropic", "--model", HAIKU], (0.10, 0.01, 0.50, "2026-11-15")),
        (["--model", "gpt-4o-mini"], None),
        (["--provider", "ollama", "--model", LUNA], None),
        (["--provider", "vllm", "--model", HAIKU], None),
        (["--price", "1,0.1,5", "--price-read-on", "2026-12-01"], (1.0, 0.1, 5.0, "2026-12-01")),
        (["--no-price"], None),
    ],
    ids=["openai-default", "openai-nano", "anthropic-haiku", "outside-the-table",
         "luna-on-ollama", "haiku-on-vllm", "a-given-price-wins", "no-price"],
)
def test_lr_2_init_prefills_from_the_table_and_nothing_else(
    flags: list[str], expected: Any, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = invoke([*QUIET, *flags], prog="poisson-tasks", monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    assert price_of(written(world)) == expected


# ---------------------------------------------------------------------------
# LR.3
# ---------------------------------------------------------------------------


def card_settings(world: World, version: str) -> Path:
    path = world.work / "tasks.toml"
    made = config().config_from_init_args(["--recipe", "card"])
    text = config().dump_config(made)
    table = tomllib.loads(text)
    assert "tasks" in table, text
    text = text.replace("[tasks]\n", f'[tasks]\ngenerator_version = "{version}"\n', 1)
    assert tomllib.loads(text)["tasks"]["generator_version"] == version
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize("version", ["0", "2", "3"])
def test_lr_3_the_card_recipe_refuses_another_generator_version_and_says_what_is_true(
    version: str, prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    card_settings(world, version)
    before = sorted(p.name for p in world.work.iterdir())
    ran = invoke(["generate"], prog=prog, monkeypatch=monkeypatch)
    assert ran.code == 1, ran
    (line,) = error_lines(ran)
    assert "card recipe" in line and '"4"' in line, line
    assert "published cards were measured" not in ran.err + ran.out
    assert sorted(p.name for p in world.work.iterdir()) == before


def test_lr_3_the_card_recipe_takes_its_own_version() -> None:
    made = config().config_from_init_args(["--recipe", "card"])
    text = config().dump_config(made).replace("[tasks]\n", '[tasks]\ngenerator_version = "4"\n', 1)
    assert config().loads_config(text).tasks.generator_version == "4"


# ---------------------------------------------------------------------------
# LR.4
# ---------------------------------------------------------------------------


def test_lr_4_init_on_anthropic_writes_neither_field_and_says_so(
    prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = invoke([*QUIET, "--provider", "anthropic", "--model", HAIKU], prog=prog,
                 monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    decoding = written(world)["decoding"]
    assert decoding["top_p"] == NOT_SENT and decoding["reasoning_effort"] == NOT_SENT
    assert decoding["temperature"] == 1.0
    rows = [line for line in ran.out.splitlines() if line.strip().startswith("decoding")]
    assert len(rows) == 1, ran
    row = " ".join(rows[0].split())
    assert UNSENT_TOP_P.search(row) and UNSENT_EFFORT.search(row), row


def test_lr_4_a_flag_still_sets_either_on_anthropic(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = invoke([*QUIET, "--provider", "anthropic", "--model", HAIKU, "--top-p", "0.99",
                  "--reasoning-effort", "low"], prog="poisson-tasks", monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    decoding = written(world)["decoding"]
    assert (decoding["top_p"], decoding["reasoning_effort"]) == (0.99, "low")
    assert not [line for line in ran.out.splitlines() if line.strip().startswith("decoding")]


@pytest.mark.parametrize(
    "flags",
    [
        [],
        ["--provider", "ollama"],
        ["--provider", "vllm", "--model", "m"],
        ["--provider", "openai-compatible", "--model", "m", "--base-url",
         "https://x.example/v1", "--api-key-env", "X_API_KEY", "--no-price"],
    ],
    ids=["openai", "ollama", "vllm", "another-endpoint"],
)
def test_lr_4_every_other_preset_writes_1_and_low_and_no_decoding_row(
    flags: list[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = invoke([*QUIET, *flags], prog="poisson-tasks", monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    decoding = written(world)["decoding"]
    assert (decoding["temperature"], decoding["top_p"], decoding["reasoning_effort"]) == (
        1.0, 1.0, "low" if flags else "none")
    assert NOT_SENT not in ran.out + ran.err
    said = [line for line in ran.out.splitlines() if line.strip().startswith("decoding")]
    assert [" ".join(line.split()) for line in said] == ([] if flags else [
        'decoding the reasoning effort is "none", so gpt-6-luna runs with no reasoning: OpenAI '
        "takes its tool calls on Chat Completions, the interface every run uses, at no other "
        "effort"])


# ---------------------------------------------------------------------------
# LR.5 (needs the extra: a run)
# ---------------------------------------------------------------------------


def test_lr_5_a_run_on_inits_anthropic_file_sends_temperature_and_neither_field(
    world: World, monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    from tests.fd3_support import KEY, KEY_VAR, have_uv, stub_bin
    from tests.fd5_support import FIXTURE_PRICE
    from tests.fixtures.model_server import FixtureModel

    if not have_uv():
        pytest.skip("the `null` harness launches its program through uv")
    import os

    stubs = stub_bin(tmp_path_factory.mktemp("stub-bin"))
    monkeypatch.setenv("PATH", f"{stubs}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv(KEY_VAR, KEY)
    model = FixtureModel(slow_seconds=1.0)
    model.start()
    try:
        made = invoke([*QUIET, "--provider", "anthropic", "--model", "fixture-reference",
                       "--base-url", model.base_url, "--api-key-env", KEY_VAR,
                       "--recipe", "custom", "--knob", "depth", "--levels", "1",
                       "--tasks-per-level", "1", "--attempts", "1", "--concurrency", "1",
                       "--price", FIXTURE_PRICE, "--price-read-on", "2026-11-15",
                       "--spend-cap", "100"], prog="poisson-tasks", monkeypatch=monkeypatch)
        assert made.code == 0, made
        assert written(world)["decoding"]["top_p"] == NOT_SENT
        ran = invoke(["run", "--yes"], prog="poisson-tasks", monkeypatch=monkeypatch)
        assert ran.code == 0, ran
        bodies = [seen.body for seen in model.requests
                  if seen.method == "POST" and seen.path.endswith("/chat/completions")]
    finally:
        model.close()
    assert bodies, "the run made no model call"
    for body in bodies:
        assert isinstance(body, dict) and body.get("temperature") == 1.0, body
        assert "top_p" not in body, body
        assert "reasoning_effort" not in body, body
