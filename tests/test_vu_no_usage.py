"""A run whose endpoint does not say what it used.

A cap is held by adding up what each answer reports, so an answer that reports nothing leaves it
blind.  A usage of zeros is no report either: no answered call used nothing.

- **With a price in the settings** the first such answer stops the run: no call is sent after the
  ones in flight, `run` says why and what would let it go on, exits 3 and shows no dollar figure it
  does not know.  A price of 0 is a price.  Where nothing was left to stop, the run is done.
- **The stop is not remembered.**  `run` again in the folder keeps what was kept and stops at the
  next such answer; it goes on to its end once the endpoint reports usage, or once the price is
  taken out of the settings.  What it says it spent then begins `at least`.
- **With no price** the run goes on, and says once that its token cap cannot be held.
- **Only an answer counts**: a call that failed, or was cut on its way, is tried again and changes
  none of this.
- How many answers reported nothing is in `run --json`, always, and in the ledger's lines, only
  where there are some; the guided session's home shows no dollars for such a run.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.fd3_support import harness_env, needs_uv
from tests.fd5_support import Ran, World, world
from tests.fd9_support import Keys, in_session
from tests.fixtures.model_server import FixtureModel
from tests.vu_support import (
    CALL_TOKENS,
    MONEY_PLAN,
    NO_USAGE_STOP,
    RUN_NAME,
    TO_GO_ON,
    command,
    copy_before,
    interrupted,
    ledger,
    model,
    outcome,
    result,
    row,
    rows_of,
    run_folder,
    settings,
    summed,
    write,
)

__all__ = ["harness_env", "model", "world"]

SENDS_NO_MORE = "an answer reported no usage, so the run sends no more"
CANNOT_HOLD = ("an answer reported no usage, so the token cap of 500,000 cannot be held; "
               "Ctrl-C stops the run")
REFUSED = "the endpoint reports no usage, so the run sends no more"
THREE = {"attempts": 3, "concurrency": 3}
"""Three episodes of two calls, all in flight at once."""


def runs_episodes(test: Any) -> Any:
    """For a test whose run starts the harness."""
    return needs_uv(pytest.mark.usefixtures("harness_env")(test))


def notes(ran: Ran) -> list[str]:
    """The run's own notes that an answer reported nothing.  A call the stop refused is told of by
    verifiers' own line, as a call a cap refused is."""
    return [line for line in ran.err_lines if line.startswith("note: an answer reported no usage")]


def count_on_lines(folder: Path) -> list[int]:
    """The answers with no usage each ledger line names; a line with none has no such key."""
    held = [line["answers_without_usage"] for line in ledger(folder)
            if "answers_without_usage" in line]
    assert all(isinstance(count, int) and count > 0 for count in held), held
    return held


def log(folder: Path) -> str:
    return (folder / "run.log").read_text(encoding="utf-8")


@pytest.mark.parametrize("mode", ["fixture-no-usage", "fixture-zero-usage"],
                         ids=["no-usage", "zeros"])
@runs_episodes
def test_a_priced_run_stops_at_the_first_answer_that_reports_no_usage_and_can_go_on(
    mode: str, world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.mode = mode
    write(world.work, settings(model.base_url, **THREE))
    stopped = command(monkeypatch, "run", "--yes")
    folder = run_folder(world.work)
    first = model.calls()
    assert stopped.code == 3, stopped
    assert 1 <= first <= 3
    lines = outcome(stopped)
    assert lines[0] == (f"stopped  {NO_USAGE_STOP}: 0 of 3 episodes kept, what was spent is not "
                        "known; the rest are owed"), stopped
    assert row(lines, "folder") == f"runs/{RUN_NAME}"
    assert row(lines, "to go on") == TO_GO_ON
    assert lines[-1] == "next: poisson-tasks run"
    assert "$" not in "\n".join(lines) and row(lines, "not counted") is None
    assert notes(stopped) == [f"note: {SENDS_NO_MORE}"]
    assert log(folder).count(SENDS_NO_MORE) == 1 and REFUSED in log(folder)
    assert sum(count_on_lines(folder)) == first

    # the same endpoint again: it stops again, and says so in the document too
    kept = [line for arm in folder.glob("*/traces.jsonl") for line in
            arm.read_bytes().splitlines() if json.loads(line)["ok"]]
    again = command(monkeypatch, "run", "--yes", "--json")
    held = result(again)
    assert again.code == 3, again
    assert (held["verdict"], held["stop"], held["episodes_owed"]) == ("stopped", "no_usage", 3)
    assert held["answers_without_usage"] == model.calls() == sum(count_on_lines(folder))
    assert (held["calls_broken_off"], held["spend"]) == (0, 0)
    assert kept == [line for arm in folder.glob("*/traces.jsonl") for line in
                    arm.read_bytes().splitlines() if json.loads(line)["ok"]]

    quiet = model.calls()
    if mode == "fixture-no-usage":
        # the endpoint reports usage now
        model.mode = None
        ended = command(monkeypatch, "run", "--yes")
        spent = f"at least ${(model.calls() - quiet) * 0.001:.4f} spent"
        assert outcome(ended)[0] == f"done  3 of 3 episodes, {spent}", ended
    else:
        # nothing counts what it spends: the price goes, and the same folder goes on
        write(world.work, settings(model.base_url, price=None, **THREE))
        ended = command(monkeypatch, "run", "--yes")
        assert outcome(ended)[0] == "done  3 of 3 episodes, the tokens used are not known", ended
        assert notes(ended) == [f"note: {CANNOT_HOLD}"]
    assert ended.code == 0
    assert model.calls() - quiet == 6
    assert [path.name for path in (world.work / "runs").iterdir()] == [RUN_NAME]
    sent = model.calls()
    assert outcome(command(monkeypatch, "run", "--yes"))[0] == outcome(ended)[0]
    assert model.calls() == sent


@runs_episodes
def test_a_price_of_nothing_is_a_price(
    world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.mode = "fixture-no-usage"
    write(world.work, settings(model.base_url, price=(0.0, 0.0, 0.0), **THREE))
    held = result(command(monkeypatch, "run", "--yes", "--json"))
    assert (held["verdict"], held["stop"]) == ("stopped", "no_usage")
    assert 1 <= model.calls() <= 3


@runs_episodes
def test_what_was_counted_before_the_stop_is_said_as_at_least(
    world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.mode = "fixture-no-usage-from-9"
    write(world.work, settings(model.base_url, **MONEY_PLAN))
    stopped = command(monkeypatch, "run", "--yes")
    folder = run_folder(world.work)
    assert stopped.code == 3, stopped
    served = model.calls()
    assert 9 <= served <= 11
    assert outcome(stopped)[0] == (f"stopped  {NO_USAGE_STOP}: 3 of 6 episodes kept, at least "
                                   "$0.0080 spent; the rest are owed"), stopped
    assert notes(stopped) == [f"note: {SENDS_NO_MORE}"]
    assert sum(count_on_lines(folder)) == served - 8
    assert summed(folder, "dollars") == pytest.approx(0.008)
    assert not any("calls_broken_off" in line for line in ledger(folder))


@runs_episodes
def test_a_run_with_nothing_left_to_stop_is_done(
    world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.mode = "fixture-no-usage-from-2"
    write(world.work, settings(model.base_url))
    done = command(monkeypatch, "run", "--yes")
    assert done.code == 0, done
    assert outcome(done)[0] == "done  1 of 1 episodes, at least $0.0010 spent", done
    held = result(command(monkeypatch, "run", "--yes", "--json"))
    assert held["verdict"] == "done" and "stop" not in held
    assert (held["answers_without_usage"], held["calls_broken_off"]) == (1, 0)


@runs_episodes
def test_the_way_on_without_a_price_leaves_out_a_dollar_cap_that_was_typed(
    world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The next line gives the cap again, for an endpoint that reports usage by then.  Without a
    price that cap is refused, so the other way on says to leave it out."""
    model.mode = "fixture-no-usage"
    write(world.work, settings(model.base_url, **THREE))
    stopped = command(monkeypatch, "run", "--yes", "--spend-cap", "1")
    lines = outcome(stopped)
    assert stopped.code == 3, stopped
    assert row(lines, "to go on") == f"{TO_GO_ON}, and leave out --spend-cap"
    assert lines[-1] == "next: poisson-tasks run --spend-cap 1.0"


@runs_episodes
def test_with_no_price_the_run_goes_on_and_says_once_that_its_cap_cannot_be_held(
    world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.mode = "fixture-no-usage"
    write(world.work, settings(model.base_url, price=None, levels=(1, 3), attempts=2,
                               concurrency=2))
    done = command(monkeypatch, "run", "--yes")
    folder = run_folder(world.work)
    assert done.code == 0, done
    assert outcome(done)[0] == "done  4 of 4 episodes, the tokens used are not known", done
    assert notes(done) == [f"note: {CANNOT_HOLD}"]
    assert log(folder).count(CANNOT_HOLD) == 1
    assert sum(count_on_lines(folder)) == model.calls() == 12
    held = result(command(monkeypatch, "run", "--yes", "--json"))
    assert held["verdict"] == "done" and "stop" not in held
    assert (held["answers_without_usage"], held["calls_broken_off"]) == (12, 0)

    # its card knows no cost, and says so where it would print one
    card = command(monkeypatch, "card")
    assert card.code == 0, card
    assert "$" not in str(row(card.lines, "run"))
    page = (folder / "card" / "card.md").read_text(encoding="utf-8")
    cells = json.loads((folder / "card" / "artifact.json").read_text(encoding="utf-8"))["cells"]
    assert "Some answers in this run reported no usage." in page
    assert all(cell["tokens_median"] is None and cell["dollars"] is None for cell in cells)


@runs_episodes
def test_ctrl_c_keeps_the_count_of_the_episodes_it_abandons(
    world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.mode, model.stall_from = "fixture-no-usage", 4
    write(world.work, settings(model.base_url, price=None, **THREE))
    folder = run_folder(world.work)

    def kept() -> int:
        arm = folder / "depth-d1"
        return len(rows_of(arm)) if (arm / "traces.jsonl").is_file() else 0

    # the three answers are in the run's hands once each episode has ended or waits for its next:
    # on a slow machine one may have had two of them, and be over
    code, out = interrupted(world, ["run", "--yes"], lambda: model.stalled() + kept() == 3)
    assert code == 130, out
    assert model.calls() == 3
    assert sum(count_on_lines(folder)) == 3
    assert f"stopped  interrupted: {kept()} of 3 episodes kept" in out, out


@pytest.mark.parametrize("mode", ["fixture-500-first-try", "fixture-cut-first-try"],
                         ids=["refused", "cut-on-its-way"])
@runs_episodes
def test_a_call_that_failed_or_was_cut_is_no_answer(
    mode: str, world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.mode = mode
    write(world.work, settings(model.base_url, attempts=1))
    done = command(monkeypatch, "run", "--yes", "--json")
    held = result(done)
    assert (done.code, held["verdict"]) == (0, "done") and "stop" not in held, done
    assert held["answers_without_usage"] == 0
    assert not any("usage" in line for line in done.err_lines)
    assert len(model.posts()) == 4, "each of the two requests was tried twice"
    assert held["tokens"] == 2 * CALL_TOKENS
    assert count_on_lines(run_folder(world.work)) == []


@pytest.mark.parametrize("key", ["answers_without_usage", "calls_broken_off"])
def test_the_home_screen_shows_no_dollars_it_does_not_know(
    key: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks.folder import read_folder

    folder = copy_before("run-before", world.work)

    def shown() -> tuple[float | None, str]:
        (facts,) = read_folder(world.work / "tasks.toml").runs
        home = in_session(Keys(["runs", "quit"]), monkeypatch).out
        return facts.spent_usd, home

    spent, home = shown()
    assert spent == pytest.approx(0.24) and "$0.24" in home
    path = folder / "spend.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    lines[3] = json.dumps({**json.loads(lines[3]), key: 1})
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    spent, home = shown()
    assert spent is None
    assert f"{RUN_NAME}   8 of 8" in home and "$0.2" not in home and "$0.0" not in home


