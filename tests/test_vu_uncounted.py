"""What a run says of calls it could not count, and when a card's driver has nothing left to run.

A call that broke off may have been billed.  Where the endpoint had said what it used, the run's
ledger holds it though no saved row does; where it had not, the run says how many such calls there
were.  The harness here never streams, so no run of its own meets either: a gate around the run's
tells it of one more call.
"""

from __future__ import annotations

import importlib.util
import json
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.fd3_support import KEY, KEY_VAR, harness_env, needs_uv
from tests.fd5_support import World, world
from tests.fixtures.model_server import FixtureModel
from tests.vu_support import (
    CALL_TOKENS,
    Finished,
    command,
    finished,
    ledger,
    model,
    outcome,
    result,
    row,
    rows_of,
    run_folder,
    settings,
    wheel,
    write,
)

__all__ = ["finished", "harness_env", "model", "world"]

pytestmark = pytest.mark.skipif(importlib.util.find_spec("verifiers") is None,
                                reason="needs the verifiers extra")

USAGE = SimpleNamespace(prompt_tokens=600, cached_input_tokens=400, completion_tokens=100)
"""What one call of the fixture model uses, in verifiers' names."""


def one_more_call(monkeypatch: pytest.MonkeyPatch, name: str, *facts: Any) -> None:
    """The run is told, before its first call, of a call of the same episode that ended as `name`."""
    module, told = wheel(), []
    real = module.model_calls

    def model_calls(**own: Callable[..., None]) -> Any:
        def before(session: str) -> None:
            if not told:
                told.append(session)
                own[name](session, *facts)
            own["before"](session)

        return real(**{**own, "before": before})

    monkeypatch.setattr(module, "model_calls", model_calls)


@needs_uv
@pytest.mark.usefixtures("harness_env")
def test_a_call_cut_after_its_usage_is_in_the_ledger_and_in_no_row(
    world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(world.work, settings(model.base_url))
    one_more_call(monkeypatch, "used", USAGE)
    held = result(command(monkeypatch, "run", "--yes", "--json"))
    folder = run_folder(world.work)
    (episode,) = rows_of(folder / "depth-d1")
    assert len(episode["traces"][0]["calls"]) == model.calls() == 2
    assert [line["tokens"] for line in ledger(folder)] == [3 * CALL_TOKENS]
    assert (held["tokens"], held["spend"]) == (3 * CALL_TOKENS, pytest.approx(0.003))
    assert (held["answers_without_usage"], held["calls_broken_off"]) == (0, 0)


@needs_uv
@pytest.mark.usefixtures("harness_env")
def test_a_call_that_broke_off_is_counted_by_number(
    world: World, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(world.work, settings(model.base_url))
    one_more_call(monkeypatch, "broke_off")
    held = result(command(monkeypatch, "run", "--yes", "--json"))
    assert (held["verdict"], held["calls_broken_off"], held["answers_without_usage"]) == (
        "done", 1, 0)
    assert held["sentence"] == "1 of 1 episodes, at least $0.0020 spent"
    (line,) = ledger(run_folder(world.work))
    assert line["calls_broken_off"] == 1 and "answers_without_usage" not in line


@needs_uv
@pytest.mark.parametrize(("calls", "said"), [
    (0, None),
    (1, "1 call broke off before it said what it used"),
    (14, "14 calls broke off before they said what they used"),
])
def test_run_says_how_many_calls_broke_off(
    calls: int, said: str | None, finished: Finished, world: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(KEY_VAR, KEY)
    path = finished.copy(world.work) / "spend.jsonl"
    first, *rest = path.read_text(encoding="utf-8").splitlines()
    counted = {"calls_broken_off": calls} if calls else {}
    path.write_text("\n".join([json.dumps({**json.loads(first), **counted}), *rest]) + "\n",
                    encoding="utf-8")
    lines = outcome(command(monkeypatch, "run", "--yes"))
    spent = "at least $0.012 spent" if calls else "$0.012 spent"
    assert lines[0] == f"done  4 of 4 episodes, {spent}"
    assert row(lines, "not counted") == said


@needs_uv
def test_a_second_ctrl_c_leaves_the_same_document_as_the_first(
    finished: Finished, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import runs

    def stopped_at_once(*args: Any, **kwargs: Any) -> Any:
        raise KeyboardInterrupt

    monkeypatch.setenv(KEY_VAR, KEY)
    folder = finished.half(world.work)
    monkeypatch.setattr(runs, "run_plan", stopped_at_once)
    ran = command(monkeypatch, "run", "--yes", "--json")
    held = result(ran)
    assert (ran.code, held["verdict"], held["stop"]) == (130, "stopped", "interrupted")
    assert held["folder"] == folder.name
    assert (held["episodes_kept"], held["episodes_owed"], held["episodes_total"]) == (3, 1, 4)
    assert held["tokens"] == sum(line["tokens"] for line in ledger(folder))
    assert (held["answers_without_usage"], held["calls_broken_off"]) == (0, 0)


# ---------------------------------------------------------------------------
# the drivers of the published cards
# ---------------------------------------------------------------------------

PASSED = {"passed": True}
STATES: dict[str, tuple[dict[str, Any], bool]] = {
    "nothing run yet": ({}, True),
    "phase 1 judged and passed": ({"phase1.json": PASSED}, True),
    "phase 1 stopped it": ({"phase1.json": {"passed": False}}, False),
    "a cap stopped it": ({"phase1.json": PASSED, "status.json": {"verdict": "stopped"}}, True),
    "finished": ({"phase1.json": PASSED, "status.json": {"verdict": "done"}}, False),
}


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("driver", ["card", "probe"])
def test_a_driver_owes_only_what_it_would_run(driver: str, state: str, tmp_path: Path) -> None:
    """No episode is in the folder in any of these states: a finished run is not run again even
    where some of its episodes failed, so it owes none, whatever its rows say."""
    from poisson_tasks import card_run, knob_probe
    from poisson_tasks.arms import arm_from_id

    written, owes = STATES[state]
    for name, held in written.items():
        phase = {"phase": driver} if name == "status.json" else {}
        (tmp_path / name).write_text(json.dumps({**held, **phase}), encoding="utf-8")

    def plan(seeds: Any, attempts: int) -> Any:
        """The four fields of a plan that say what is owed."""
        return SimpleNamespace(arms=[arm_from_id("depth:d1")], seeds=list(seeds),
                               attempts=attempts, own=None)

    if driver == "card":
        design: Any = card_run.Design(arms=("depth:d1",), phase1_seeds=(404,), seeds=(405,),
                                      attempts=1)
        found = card_run._owes(tmp_path, design, lambda arms, seeds, attempts, own: plan(
            seeds, attempts))
    else:
        design = knob_probe.Design(arms=("shape:w1",), phase1_seeds=(404,), probe_seeds=(405,),
                                   attempts=1)
        found = knob_probe._owes(tmp_path, design, plan)
    assert found is owes
