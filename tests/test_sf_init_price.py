"""`init` with options says when it has no price for the model.

- **SP.1** on a provider that is paid for, a model with no price gets one `price` line: it names the
  model, `--price` and `--price-read-on`, and the tokens the run stops at.
- **SP.2** a model with a price, a provider whose question about the price is not asked (`ollama`,
  `vllm`), `--no-price`, and the questions, which say it themselves, print no such line.
- **SP.3** what the line says to do works: the options it names, given with `--force`, write the price.
"""

from __future__ import annotations

import tomllib

import pytest

from tests.fd5_support import Answers, Ran, World, invoke, world

__all__ = ["world"]

PROG = "poisson-tasks"
QUIET = ["init", "--yes", "--no-fetch", "--no-check-key"]
COMPATIBLE = ["--provider", "openai-compatible", "--base-url", "http://127.0.0.1:9/v1",
              "--api-key-env", ""]


def price_lines(ran: Ran) -> list[str]:
    return [" ".join(line.split()) for line in ran.lines if line.startswith("  price ")]


@pytest.mark.parametrize("flags", [
    ["--model", "gpt-6-sol"], ["--provider", "anthropic", "--model", "claude-opus-5-6"],
    [*COMPATIBLE, "--model", "gpt-6-luna"],
], ids=["openai", "anthropic", "openai-compatible"])
@pytest.mark.parametrize("cap", [None, 750_000])
def test_sp_1_a_model_with_no_price_is_said(
    flags: list[str], cap: int | None, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    more = [] if cap is None else ["--token-cap", str(cap)]
    ran = invoke([*QUIET, *flags, *more], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    (line,) = price_lines(ran)
    model = flags[flags.index("--model") + 1]
    for word in (model, "--price ", "--price-read-on ", f"{cap or 2_000_000:,} tokens"):
        assert word in line, (word, line)


@pytest.mark.parametrize("flags", [
    [], ["--provider", "anthropic", "--model", "claude-haiku-5-5"],
    ["--model", "gpt-6-sol", "--price", "2,0.2,10", "--price-read-on", "2026-12-25"],
    ["--model", "gpt-6-sol", "--no-price"], ["--provider", "ollama"],
    ["--provider", "vllm", "--model", "my-model"],
], ids=["a published price", "Anthropic's", "a given price", "--no-price", "ollama", "vllm"])
def test_sp_2_nothing_is_said_where_nothing_is_missing(
    flags: list[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = invoke([*QUIET, *flags], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0 and price_lines(ran) == [], ran


def test_sp_2_the_questions_say_it_themselves(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Enter at every question but the third, the model's name."""
    ran = invoke(["init", "--no-check-key"], prog=PROG, monkeypatch=monkeypatch,
                 stdin=Answers(["", "", "gpt-6-sol"]))
    assert ran.code == 0 and price_lines(ran) == [], ran
    assert "leave it blank for no price" in ran.err, ran


def test_sp_3_what_it_says_to_do_writes_the_price(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    said = invoke([*QUIET, "--model", "gpt-6-sol"], prog=PROG, monkeypatch=monkeypatch)
    assert "init --force" in price_lines(said)[0], said
    ran = invoke([*QUIET, "--force", "--model", "gpt-6-sol", "--price", "2,0.2,10",
                  "--price-read-on", "2026-12-25"], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    held = tomllib.loads((world.work / "tasks.toml").read_text(encoding="utf-8"))
    assert held["model"]["price"] == {"input": 2.0, "cached_input": 0.2, "output": 10.0,
                                      "read_on": "2026-12-25"}
