"""A run that stops part way says how many episodes it kept.

The number in its first line and `episodes_kept` in `--json` are the good rows on disk, whichever
way it stopped: Ctrl-C, the spend cap, the token cap, or an endpoint that reports no usage.  They
are what `run --dry-run` says afterwards.  The episodes the run never came to are owed, and take
nothing away from those it kept.

Each run here has two arms of two episodes, one at a time.  It is stopped once the first arm is
whole, and stopped again, in the same folder, one episode further on.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.fd3_support import harness_env, needs_uv
from tests.fd5_support import World, world
from tests.fixtures.model_server import FixtureModel
from tests.vu_support import (
    CALL,
    CALL_TOKENS,
    arms_of,
    command,
    interrupted,
    model,
    row,
    rows_of,
    run_folder,
    settings,
    write,
)

__all__ = ["harness_env", "model", "world"]

pytestmark = [needs_uv, pytest.mark.usefixtures("harness_env")]
FIRST, SECOND = 5, 10
"""The call each stop comes at: the first of the second arm, whose episodes take four, and the
first after one more episode of it."""

Stop = Callable[[World, FixtureModel, pytest.MonkeyPatch, int, list[str]], tuple[int, list[str]]]


def by_ctrl_c(world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch, call: int,
              flags: list[str]) -> tuple[int, list[str]]:
    held = model.stalled()
    model.stall_from = call
    code, out = interrupted(world, ["run", "--yes", *flags], lambda: model.stalled() > held)
    return code, out.splitlines()


def by_a_cap(flag: str, each: float) -> Stop:
    """A cap with room for the calls before `call` and none for an episode after them."""
    def stop(world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch, call: int,
             flags: list[str]) -> tuple[int, list[str]]:
        cap = (call - 0.5) * each
        ran = command(monkeypatch, "run", "--yes", flag, f"{cap:.4f}" if each < 1 else f"{cap:.0f}",
                      *flags)
        return ran.code, ran.lines

    return stop


def by_no_usage(world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch, call: int,
                flags: list[str]) -> tuple[int, list[str]]:
    model.mode = f"fixture-no-usage-from-{call - model.calls()}"
    model.forget()
    ran = command(monkeypatch, "run", "--yes", *flags)
    return ran.code, ran.lines


STOPS: dict[str, tuple[Stop, str, int]] = {
    "interrupted": (by_ctrl_c, "interrupted", 130),
    "spend-cap": (by_a_cap("--spend-cap", CALL), "spend_cap", 3),
    "token-cap": (by_a_cap("--token-cap", CALL_TOKENS), "token_cap", 3),
    "no-usage": (by_no_usage, "no_usage", 3),
}


def good_rows(folder: Path) -> list[int]:
    """How many each arm holds, the first arm first."""
    held = {arm.name: sum(bool(one["ok"]) for one in rows_of(arm)) for arm in arms_of(folder)}
    return [held.get("depth-d1", 0), held.get("depth-d3", 0)]


@pytest.mark.parametrize("name", STOPS)
def test_a_stop_says_how_many_episodes_were_kept(
    name: str, world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import runs

    def no_estimate(*_: object, **__: object) -> None:
        raise ValueError("this test's caps are under it")

    # what a run of real size meets, on one this small: `run` refuses a cap under its estimate, and
    # keeps back what the published card says a first episode may use
    monkeypatch.setattr(runs, "estimate", no_estimate)
    monkeypatch.setattr(runs, "_reservation", lambda *_: (0.0, 0))
    stop, reason, exit_code = STOPS[name]
    write(world.work, settings(model.base_url, levels=(1, 3), attempts=2))
    folder = run_folder(world.work)

    def said_after() -> str | None:
        return row(command(monkeypatch, "run", "--dry-run").lines, "resume")

    code, lines = stop(world, model, monkeypatch, FIRST, [])
    first = next(line for line in lines if line.startswith("stopped"))
    assert code == exit_code, lines
    assert good_rows(folder) == [2, 0]
    assert "2 of 4 episodes" in first, lines
    assert str(said_after()).startswith("2 of 4 episodes kept")

    code, lines = stop(world, model, monkeypatch, SECOND, ["--json"])
    held = json.loads("\n".join(lines))
    assert code == exit_code, lines
    assert good_rows(folder) == [2, 1]
    assert (held["verdict"], held["stop"]) == ("stopped", reason)
    assert (held["episodes_kept"], held["episodes_owed"], held["episodes_total"]) == (3, 1, 4)
    assert "3 of 4 episodes" in held["sentence"], held
    assert str(said_after()).startswith("3 of 4 episodes kept")
