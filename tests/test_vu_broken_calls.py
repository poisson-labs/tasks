"""What a run says it spent when its model calls break off on the way, end to end.

The harness asks for every answer as a stream, and a stream can break.  The provider bills the call
all the same, so each run here goes through the command against a model that breaks its streams, and
what the command says is held against what the model served.

- **Cut after its usage**, a call is counted like any other: the cap stops the run where it would
  have, and the dollars are those of every call served.
- **Cut before its usage**, nobody knows what it cost.  It stays out of the dollars and is counted
  by number: the amount begins `at least` and one row says how many there were, on every ending,
  in the ledger, and in whatever reads the folder later.  A whole answer cut half way through its
  document is the same.
- **A call that was refused** was never taken up, and is neither.
- An endpoint that answers whole and reports no usage stops a priced run, as one that streams does.
"""

from __future__ import annotations

import contextlib

import pytest

from tests.fd3_support import harness_env, needs_uv
from tests.fd5_support import World, world
from tests.fixtures.model_server import FixtureModel
from tests.vu_support import (
    CALL,
    CALL_TOKENS,
    MONEY_CALLS,
    MONEY_PLAN,
    NO_USAGE_STOP,
    command,
    interrupted,
    ledger,
    low_caps,
    model,
    outcome,
    result,
    row,
    run_folder,
    settings,
    summed,
    write,
)

__all__ = ["harness_env", "model", "world"]

pytestmark = [needs_uv, pytest.mark.usefixtures("harness_env")]
CAP = ("--spend-cap", f"{16 * CALL:.3f}")
NOT_COUNTED = "{} calls broke off before they said what they used"


def asked_for_streams(model: FixtureModel) -> bool:
    return all(seen.body["stream"] is True for seen in model.posts())


def test_the_cap_and_the_dollars_hold_every_call_cut_after_its_usage(
    world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    low_caps(monkeypatch)
    model.mode = "fixture-stream-cut-after-usage"
    write(world.work, settings(model.base_url, **MONEY_PLAN))
    ran = command(monkeypatch, "run", "--yes", *CAP, "--json")
    held, folder, served = result(ran), run_folder(world.work), model.calls()
    assert asked_for_streams(model)
    assert (ran.code, held["verdict"], held["stop"]) == (3, "stopped", "spend_cap"), ran
    assert 16 <= served <= 18 < MONEY_CALLS
    assert held["spend"] == pytest.approx(served * CALL)
    assert summed(folder, "dollars") == pytest.approx(served * CALL)
    assert held["tokens"] == summed(folder, "tokens") == served * CALL_TOKENS
    assert (held["calls_broken_off"], held["answers_without_usage"]) == (0, 0)

    # the screen, from the same folder: its cap is reached, so nothing more is sent
    again = command(monkeypatch, "run", "--yes", *CAP)
    lines = outcome(again)
    assert model.calls() == served
    assert lines[0].startswith("stopped  the spend cap: "), again
    assert f" of 6 episodes, ${served * CALL:.3f} spent of $0.016; " in lines[0], again
    assert "at least" not in again.out and row(lines, "not counted") is None


@pytest.mark.parametrize(("mode", "recorded"), [
    ("fixture-stream-cut-before-usage", False), ("fixture-stream-cut-before-usage", True),
    ("fixture-cut-first-try", False),
], ids=["a-stream", "a-stream-under-a-second-gate", "a-document"])
def test_the_calls_that_broke_off_uncounted_are_said_beside_the_dollars(
    mode: str, recorded: bool, world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import calibration

    low_caps(monkeypatch)
    model.mode = mode
    write(world.work, settings(model.base_url, **MONEY_PLAN))
    with calibration.answers_recorded() if recorded else contextlib.nullcontext():
        ran = command(monkeypatch, "run", "--yes", *CAP, "--json")
    held, folder, served = result(ran), run_folder(world.work), model.calls()
    assert asked_for_streams(model)
    assert (ran.code, held["verdict"], held["stop"]) == (3, "stopped", "spend_cap"), ran
    counted, over = divmod(summed(folder, "tokens"), CALL_TOKENS)
    assert over == 0 and 16 <= counted <= 18
    assert held["spend"] == pytest.approx(counted * CALL)
    # each of these requests was billed twice, but for those the cap refused a second try
    broken = served - counted
    assert broken >= 10
    assert held["calls_broken_off"] == broken == summed(folder, "calls_broken_off")
    assert held["answers_without_usage"] == 0

    again = command(monkeypatch, "run", "--yes", *CAP)
    lines = outcome(again)
    assert model.calls() == served
    assert f" episodes, at least ${counted * CALL:.3f} spent of $0.016; " in lines[0], again
    assert row(lines, "not counted") == NOT_COUNTED.format(broken)
    assert again.out.count("not counted") == 1


def test_one_call_cut_once_is_said_by_the_finished_run_and_by_all_that_read_it_later(
    world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.mode = "fixture-stream-cut-once-2"
    write(world.work, settings(model.base_url))
    ran = command(monkeypatch, "run", "--yes")
    assert ran.code == 0, ran
    assert model.calls() == 3, "the second of its two calls was made twice"
    first = outcome(ran)
    assert first[0] == "done  1 of 1 episodes, at least $0.0020 spent", ran
    assert row(first, "not counted") == "1 call broke off before it said what it used"

    again = command(monkeypatch, "run", "--yes")
    assert (again.code, outcome(again)) == (0, first), again
    card = command(monkeypatch, "card")
    assert card.code == 0 and "at least $0.0020 spent" in str(row(card.lines, "run")), card
    assert model.calls() == 3


def test_an_episode_whose_only_call_broke_off_is_in_the_ledger_and_the_next_run_still_says_it(
    world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two episodes, their first calls on the way together, and a cap of one call: one is answered,
    which reaches the cap, and the other breaks off, so its second try is refused."""
    low_caps(monkeypatch)
    model.mode, model.together = "fixture-stream-cut-once-2", 2
    write(world.work, settings(model.base_url, attempts=2, concurrency=2))
    ran = command(monkeypatch, "run", "--yes", "--spend-cap", f"{CALL}", "--json")
    held, folder = result(ran), run_folder(world.work)
    assert (held["stop"], held["episodes_kept"], model.calls()) == ("spend_cap", 0, 2), ran
    lines = ledger(folder)
    assert sorted((line["tokens"], line.get("calls_broken_off", 0)) for line in lines) == [
        (0, 1), (CALL_TOKENS, 0)]
    assert held["calls_broken_off"] == 1

    model.mode = None
    ended = command(monkeypatch, "run", "--yes")
    assert ended.code == 0 and model.calls() == 2 + 4, ended
    assert outcome(ended)[0] == "done  2 of 2 episodes, at least $0.0050 spent"
    assert row(outcome(ended), "not counted") == "1 call broke off before it said what it used"


def test_ctrl_c_counts_the_calls_that_had_begun_and_not_ended(
    world: World, model: FixtureModel
) -> None:
    """Three episodes at once.  One has an answer and a second call streaming; the other two have
    only the call that is streaming."""
    model.open_from = 2
    write(world.work, settings(model.base_url, attempts=3, concurrency=3))
    code, out = interrupted(world, ["run", "--yes"], lambda: model.held_open() == 3)
    assert code == 130, out
    assert model.calls() == 4
    assert sorted((line["tokens"], line.get("calls_broken_off", 0))
                  for line in ledger(run_folder(world.work))) == [(0, 1), (0, 1), (CALL_TOKENS, 1)]
    lines = out.splitlines()
    assert any(line.startswith("stopped  interrupted: 0 of 3 episodes kept, at least $0.0010 spent")
               for line in lines), out
    assert row(lines, "not counted") == NOT_COUNTED.format(3)


def test_a_call_the_endpoint_refused_did_not_break_off(
    world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.mode = "fixture-500-first-try"
    write(world.work, settings(model.base_url))
    ran = command(monkeypatch, "run", "--yes")
    assert len(model.posts()) == 4 and asked_for_streams(model)
    assert outcome(ran)[0] == "done  1 of 1 episodes, $0.0020 spent", ran
    assert row(outcome(ran), "not counted") is None
    held = result(command(monkeypatch, "run", "--yes", "--json"))
    assert (held["calls_broken_off"], held["answers_without_usage"]) == (0, 0)
    assert not any("calls_broken_off" in line for line in ledger(run_folder(world.work)))


@pytest.mark.parametrize("mode", ["fixture-no-usage", "fixture-zero-usage"],
                         ids=["no-usage", "zeros"])
def test_a_whole_answer_to_a_request_for_a_stream_stops_a_priced_run_when_it_reports_no_usage(
    mode: str, world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.mode, model.whole = mode, True
    write(world.work, settings(model.base_url, attempts=3, concurrency=3))
    ran = command(monkeypatch, "run", "--yes")
    assert asked_for_streams(model)
    assert ran.code == 3 and 1 <= model.calls() <= 3, ran
    lines = outcome(ran)
    assert lines[0] == (f"stopped  {NO_USAGE_STOP}: 0 of 3 episodes kept, what was spent is not "
                        "known; the rest are owed"), ran
    assert row(lines, "not counted") is None
    assert summed(run_folder(world.work), "answers_without_usage") == model.calls()
