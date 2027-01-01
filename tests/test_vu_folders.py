"""What `run` does in a folder that holds a run: finished, stopped part way, or made on another
version of verifiers.

- A finished run is finished: `run` says so again, sends nothing and changes no file.
- A resume keeps the good rows as they were written, first in the file, and asks only for what is
  owed.
- **A run is finished on the verifiers it was started on.**  Which one that was is read from the
  rows the run kept, since they are what was measured; where none names one, from the run's record;
  where that does not either, the run is let through.  A row that failed does not count, for a
  resume drops it.  A folder with episodes owed that was made on another version is refused in one
  line, before a call is sent and before anything is written, by `run`, by `runs.run_plan`, and by
  the calibration's own runner.  So is one whose rows name two versions.  The Tasks version
  alone is no reason.

The rows here are made to name `0.0.0`, which no install is.
"""

from __future__ import annotations

import dataclasses
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.fd3_support import KEY, KEY_VAR, harness_env, needs_uv
from tests.fd5_support import World, world
from tests.vu_support import (
    CALL,
    RUN_NAME,
    Finished,
    arms_of,
    change,
    change_record,
    command,
    files,
    finished,
    installed,
    on_version,
    outcome,
    plan_in,
    rewrite,
    rows_of,
)

__all__ = ["finished", "harness_env", "world"]

pytestmark = needs_uv
OTHER = "0.0.0"
UNKNOWN_TASKS = "the poisson-tasks that started it"


@pytest.fixture(autouse=True)
def _keyed(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(KEY_VAR, KEY)


def test_a_finished_run_is_finished(
    finished: Finished, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = finished.copy(world.work)
    served, before = finished.model.calls(), files(folder)
    ran = command(monkeypatch, "run", "--yes")
    assert ran.code == 0 and outcome(ran)[0] == "done  4 of 4 episodes, $0.012 spent", ran
    assert finished.model.calls() == served and files(folder) == before


def test_a_resume_keeps_the_good_rows_and_asks_only_for_what_is_owed(
    finished: Finished, world: World, harness_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = finished.half(world.work)
    before = {arm.name: (arm / "traces.jsonl").read_bytes() for arm in arms_of(folder)}
    kept = before["depth-d3"].splitlines(keepends=True)[0]
    served = finished.model.calls()
    ran = command(monkeypatch, "run", "--yes")
    assert ran.code == 0 and outcome(ran)[0].startswith("done  4 of 4 episodes"), ran
    assert finished.model.calls() - served == 4, "one depth 3 episode was owed"
    after = (folder / "depth-d3" / "traces.jsonl").read_bytes()
    assert after.startswith(kept) and len(after.splitlines()) == 2
    assert (folder / "depth-d1" / "traces.jsonl").read_bytes() == before["depth-d1"]


# ---------------------------------------------------------------------------
# made on another version
# ---------------------------------------------------------------------------


def started_elsewhere(version: str, tasks: str) -> str:
    return (f" was started on verifiers {version} and this install runs verifiers {installed()}, "
            "so the rest of its episodes would not be sent the way its first ones were; finish it "
            f"with {tasks}, or move the folder aside to run the plan from the start")


def two_versions(first: str, second: str) -> str:
    return (f" holds episodes made on verifiers {first} and {second}, so no version can finish it "
            "as it was started; move the folder aside to run the plan from the start")


def every_row(version: str | None) -> Callable[[Path], None]:
    return lambda folder: change(folder, lambda place, row: on_version(row, version))


def record(**fields: Any) -> Callable[[Path], None]:
    return lambda folder: change_record(folder, **fields)


def no_record(folder: Path) -> None:
    (folder / "produced_by.jsonl").unlink()


def last_row(folder: Path) -> None:
    """The last good row alone, the depth 3 one."""
    change(folder, lambda place, row: on_version(row, OTHER) if place == 2 else None)


def fail(row: dict[str, Any]) -> None:
    on_version(row, OTHER)
    row["ok"] = False
    for trace in row["traces"]:
        trace["ok"] = False


def all_failed(folder: Path) -> None:
    change(folder, lambda place, row: fail(row))


def no_rows(folder: Path) -> None:
    for arm in arms_of(folder):
        shutil.rmtree(arm)


def a_failed_row_from_elsewhere(folder: Path) -> None:
    (row,) = rows_of(folder / "depth-d3")
    failed = json.loads(json.dumps(row))
    fail(failed)
    rewrite(folder / "depth-d3", [row, failed])


@dataclasses.dataclass(frozen=True)
class State:
    """How the folder was changed, and what the refusal says after its name; `None`: let through."""

    edits: tuple[Callable[[Path], None], ...]
    refused: Callable[[], str] | None = None


STATES = {
    "as it was left": State(()),
    "every row": State((every_row(OTHER),), lambda: started_elsewhere(OTHER, UNKNOWN_TASKS)),
    "the record alone": State((record(verifiers_version=OTHER),)),
    "no record": State((no_record,)),
    "no row names one and the record names another": State(
        (every_row(None), record(verifiers_version=OTHER, poisson_tasks_version="0.1.2")),
        lambda: started_elsewhere(OTHER, "poisson-tasks 0.1.2")),
    "every row and the record": State(
        (every_row(OTHER), record(verifiers_version=OTHER, poisson_tasks_version="0.1.2")),
        lambda: started_elsewhere(OTHER, "poisson-tasks 0.1.2")),
    "nothing names one": State((every_row(None), no_record)),
    "some rows": State((last_row,), lambda: two_versions(installed(), OTHER)),
    "every row, with no record": State(
        (every_row(OTHER), no_record), lambda: started_elsewhere(OTHER, UNKNOWN_TASKS)),
    "every row, and the record says this one": State(
        (every_row(OTHER), record(poisson_tasks_version="0.1.2")),
        lambda: started_elsewhere(OTHER, UNKNOWN_TASKS)),
    "another Tasks alone": State((record(poisson_tasks_version="0.1.2"),)),
    "every row failed": State((all_failed, record(verifiers_version=OTHER))),
    "no row at all": State((no_rows, record(verifiers_version=OTHER))),
    "one failed row": State((a_failed_row_from_elsewhere,)),
}


def half_in(state: str, finished: Finished, world: World) -> Path:
    folder = finished.half(world.work)
    for edit in STATES[state].edits:
        edit(folder)
    return folder


@pytest.mark.parametrize("state", STATES)
def test_run_asks_which_verifiers_a_half_finished_run_was_made_on(
    state: str, finished: Finished, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = half_in(state, finished, world)
    before, served = files(folder), len(finished.model.posts())
    refused = STATES[state].refused
    ran = command(monkeypatch, "run", "--dry-run" if refused is None else "--yes")
    if refused is None:
        assert ran.code == 0 and ran.word == "plan", ran
    else:
        assert ran.code == 1 and ran.out == "", ran
        assert ran.err_lines == [f"error: runs/{RUN_NAME}{refused()}"], ran
    assert files(folder) == before
    assert len(finished.model.posts()) == served


@pytest.mark.parametrize("state", STATES)
def test_the_library_asks_it_too_before_it_writes(
    state: str, finished: Finished, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import runs

    folder = half_in(state, finished, world)
    plan = plan_in(world.work)
    before, served = files(folder), len(finished.model.posts())

    def go_on() -> Any:
        # a cap below one call: a run that is let through stops before it sends any
        return runs.run_plan(plan, runs.find_run(plan, "runs"),
                             caps={"spend_usd": CALL / 1000, "tokens": None}, concurrency=1)

    refused = STATES[state].refused
    if refused is None:
        assert go_on().stop_reason == "spend_cap"
    else:
        with pytest.raises(ValueError) as error:
            go_on()
        assert str(error.value).endswith(f"{RUN_NAME}{refused()}")
        assert files(folder) == before
    assert len(finished.model.posts()) == served


def run_arm(arm: str, folder: Path, finished: Finished, monkeypatch: pytest.MonkeyPatch) -> Any:
    """The calibration's own runner on one arm of the run, with no room for an episode."""
    import verifiers.v1 as vf

    from poisson_tasks import arms, calibration

    monkeypatch.setattr(calibration, "_SEEDS", (404,))
    monkeypatch.setattr(calibration, "N", 2)
    return calibration.run_arm(
        arms.arm_from_id(arm), output_dir=folder, model="fixture-reference",
        client=vf.EvalClientConfig(base_url=finished.model.base_url, api_key_var=KEY_VAR),
        budget={"tokens": 0, "wall_clock_seconds": 3600})


@pytest.mark.parametrize("arm", ["depth:d3", "depth:d8"], ids=["half-finished", "not-started"])
@pytest.mark.parametrize("state", ["every row", "every row failed", "no row at all"])
def test_the_calibrations_own_runner_asks_it_of_the_whole_run(
    state: str, arm: str, finished: Finished, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = half_in(state, finished, world)
    before, served = files(folder), len(finished.model.posts())
    refused = STATES[state].refused
    if refused is None:
        assert run_arm(arm, folder, finished, monkeypatch).stop.reason == "tokens"
    else:
        with pytest.raises(ValueError) as error:
            run_arm(arm, folder, finished, monkeypatch)
        assert str(error.value).endswith(f"{RUN_NAME}{refused()}")
        assert files(folder) == before
        assert (folder / "depth-d8").exists() is False
    assert len(finished.model.posts()) == served


def test_what_is_finished_is_not_refused(
    finished: Finished, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The whole run through `run`, and the one whole arm of a half-finished run through the
    calibration's runner."""
    folder = finished.copy(world.work)
    every_row(OTHER)(folder)
    before, served = files(folder), len(finished.model.posts())
    ran = command(monkeypatch, "run", "--yes")
    assert ran.code == 0 and outcome(ran)[0].startswith("done  4 of 4 episodes"), ran
    assert files(folder) == before

    shutil.rmtree(world.work / "runs")
    folder = half_in("every row", finished, world)
    kept = [row["id"] for row in rows_of(folder / "depth-d1")]
    ended = run_arm("depth:d1", folder, finished, monkeypatch)
    assert (ended.stop, ended.episodes_kept, ended.episodes_owed) == (None, 2, 0), ended
    assert [row["id"] for row in rows_of(folder / "depth-d1")] == kept
    assert len(finished.model.posts()) == served


@pytest.mark.parametrize("version", [None, OTHER], ids=["this-version", "another"])
def test_a_whole_row_without_its_line_end_is_a_kept_row(
    version: str | None, finished: Finished, world: World, harness_env: Path,
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run that is killed between a row and its line end leaves the row whole.  Every reader
    counts it, the one that asks for its version too."""
    folder = finished.half(world.work)
    if version is not None:
        last_row(folder)
    for arm in arms_of(folder):
        path = arm / "traces.jsonl"
        path.write_bytes(path.read_bytes().rstrip(b"\n"))
    before, served = files(folder), finished.model.calls()
    ran = command(monkeypatch, "run", "--yes")
    if version is not None:
        assert ran.code == 1 and two_versions(installed(), OTHER) in ran.err, ran
        assert files(folder) == before and finished.model.calls() == served
        return
    assert ran.code == 0 and outcome(ran)[0].startswith("done  4 of 4 episodes"), ran
    assert finished.model.calls() - served == 4, "one depth 3 episode was owed"
