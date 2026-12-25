"""The plan says when its figure and the cap leave a charge out: OpenAI's cache writes.

OpenAI bills a cache write at 1.25 times the uncached input rate on GPT-5.6 and later (its pages,
read on 2026-12-25).  A run prices input, cached input and output, and its traces hold no count of
cache writes, so the figure, the spend and the cap can be under OpenAI's bill.

- **SW.1** the plan has one `cache` line for a model that bills them, with a price, at OpenAI's
  own address: the figure and the cap leave them out, by a quarter of the input cost at most.
- **SW.2** no such line for a model that does not bill them, with no price, or at another address.
- **SW.3** nothing else of the plan moves, and `--json` keeps its keys and figures.
- **SW.4** the most it can add is what the line says: a bill with every uncached token written to the
  cache is a quarter of the input cost over the run's own dollars, never more.
- **SW.5** the docs say so, with the way to make the cap hold.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.fd5_support import Ran, World, invoke, world, write_config

__all__ = ["world"]

PROG = "poisson-tasks"
REPO = Path(__file__).resolve().parents[1]
PRICE = ["--price", "2,0.2,10", "--price-read-on", "2026-12-25"]
BILLED = ("gpt-6-luna", "gpt-6-sol", "gpt-5.6", "gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna")
NOT_BILLED = ("gpt-5.5", "gpt-5.4-mini", "gpt-5-nano", "gpt-4.1", "gpt-6-luna-next")


def plan(world: World, monkeypatch: pytest.MonkeyPatch, flags: list[str], *more: str) -> Ran:
    write_config(world.work / "tasks.toml", ["--recipe", "first-look", *flags])
    ran = invoke(["run", "--dry-run", "--offline", *more], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    return ran


def said(ran: Ran) -> list[str]:
    return [" ".join(line.split()) for line in ran.lines if line.startswith("  cache ")]


@pytest.mark.parametrize("model", BILLED)
def test_sw_1_the_plan_says_what_it_leaves_out(
    model: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (line,) = said(plan(world, monkeypatch, ["--model", model, *PRICE]))
    for words in (model, "cache writes", "not in this figure or the cap", "a quarter of the input cost"):
        assert words in line, (words, line)


@pytest.mark.parametrize("flags", [
    *(["--model", model, *PRICE] for model in NOT_BILLED),
    ["--model", "gpt-6-luna", "--no-price"],
    ["--provider", "openai-compatible", "--base-url", "http://127.0.0.1:9/v1", "--api-key-env", "",
     "--model", "gpt-6-luna", *PRICE],
    ["--provider", "anthropic", "--model", "claude-haiku-5-5"],
], ids=[*NOT_BILLED, "no price", "another address", "anthropic"])
def test_sw_2_nothing_is_said_where_nothing_is_left_out(
    flags: list[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert said(plan(world, monkeypatch, flags)) == []


def test_sw_3_nothing_else_of_the_plan_moves(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = plan(world, monkeypatch, [])
    labels = [line[2:].split("  ")[0] for line in ran.lines if line.startswith("  ")]
    assert labels == ["tasks", "model", "calls", "cost", "cache", "estimate", "harness",
                      "folder"], ran
    plain = plan(world, monkeypatch, ["--base-url", "http://127.0.0.1:9/v1", *PRICE])
    ours = plan(world, monkeypatch, PRICE)
    kept = [line for line in ours.lines if not line.startswith(("  cache ", "  model "))]
    assert kept == [line for line in plain.lines if not line.startswith("  model ")]
    held = json.loads(plan(world, monkeypatch, [], "--json").out)
    assert set(held) == {"schema", "verdict", "sentence", "episodes", "left", "model", "folder",
                         "estimate", "cap"}


def test_sw_4_a_quarter_of_the_input_cost_is_the_most() -> None:
    from poisson_tasks import calibration

    rates = {"input_rate": 2.0, "cached_input_rate": 0.2, "output_rate": 10.0}
    million = 1_000_000
    for uncached, cached in ((million, 0), (600_000, 400_000), (0, million)):
        figures = {"prompt_tokens": uncached, "cached_input_tokens": cached,
                   "completion_tokens": 50_000}
        ours = calibration.dollars(figures, rates)
        bill = calibration.dollars(figures, {**rates, "input_rate": 2.5})
        assert ours is not None and bill is not None
        assert bill - ours == pytest.approx(uncached * 2.0 / million / 4)
        assert bill <= ours * 1.25


def test_sw_5_the_docs_say_so() -> None:
    before = (REPO / "docs" / "before-a-run.md").read_text(encoding="utf-8")
    config = (REPO / "docs" / "config.md").read_text(encoding="utf-8")
    for page, words in ((before, ("cap", "25%")), (config, ("cap", "25%", "1.25 times", "`input`"))):
        told = [part for part in page.split("\n\n") if "cache write" in part]
        assert any(all(word in part for word in words) for part in told), told
