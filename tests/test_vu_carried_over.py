"""Folders and files that Tasks 0.7.1 made, on this install's verifiers.

`tests/fixtures/vu/` holds them as 0.7.1 left them, made on verifiers 0.3.1.  Each test works on a
copy, with a model listening where the folder's settings say it is, so that a call that should not
be sent would be answered and counted.

- A finished run is finished: `run` sends nothing and changes no file.
- A half-finished one is refused by everything that could go on with it, before a call is sent and
  before a file is written, in the line that says which versions finish it.
- A task's line reads as the task it was.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.fd3_support import KEY, KEY_VAR
from tests.fd5_support import World, world
from tests.fixtures.model_server import FixtureModel
from tests.fixtures.vu import make
from tests.vu_support import (
    BEFORE,
    RUN_NAME,
    change_record,
    command,
    copy_before,
    files,
    installed,
    outcome,
    plan_in,
)

__all__ = ["world"]

ATTEMPTS = 2
"""How many episodes each task of these runs has."""


@pytest.fixture
def there(world: World, monkeypatch: pytest.MonkeyPatch) -> Iterator[FixtureModel]:
    """A model at the address the folders' settings name."""
    monkeypatch.setenv(KEY_VAR, KEY)
    with FixtureModel(on_port=make.PORT) as model:
        assert model.base_url == f"http://127.0.0.1:{make.PORT}/v1"
        yield model


def half_finished(work: Path) -> Path:
    """The run that was stopped part way, with the start of the row a killed run was writing: a
    resume writes the file again without it."""
    folder = copy_before("partial-before", work)
    rows = folder / "depth-d3" / "traces.jsonl"
    whole = rows.read_bytes()
    rows.write_bytes(whole + whole[:200])
    return folder


def everything(root: Path) -> tuple[dict[str, bytes], set[str]]:
    """Every file under `root` with its bytes, and every folder."""
    return files(root), {str(path.relative_to(root)) for path in root.rglob("*") if path.is_dir()}


@pytest.mark.parametrize(("name", "episodes"), [("run-before", 8), ("own-run-before", 8)])
def test_a_finished_run_from_before_is_finished(
    name: str, episodes: int, world: World, there: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    copy_before(name, world.work)
    before = everything(world.work)
    ran = command(monkeypatch, "run", "--yes")
    assert ran.code == 0, ran
    assert outcome(ran)[0].startswith(f"done  {episodes} of {episodes} episodes, $0."), ran
    assert there.posts() == []
    assert everything(world.work) == before


# ---------------------------------------------------------------------------
# half finished
# ---------------------------------------------------------------------------


def refused(finish_with: str) -> str:
    return (f"runs/{RUN_NAME} was started on verifiers 0.3.1 and this install runs verifiers "
            f"{installed()}, so the rest of its episodes would not be sent the way its first ones "
            f"were; finish it with {finish_with}, or move the folder aside to run the plan from "
            "the start")


def through_the_library(folder: Path, work: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    from poisson_tasks import runs

    plan = plan_in(work)
    return runs.run_plan(plan, runs.find_run(plan, "runs"),
                         caps={"spend_usd": 100.0, "tokens": None}, concurrency=1)


def through_the_calibration(arm: str) -> Callable[[Path, Path, pytest.MonkeyPatch], Any]:
    """The calibration's own runner on one arm of the run, with no room for an episode."""
    def run_arm(folder: Path, work: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
        import verifiers.v1 as vf

        from poisson_tasks import arms, calibration

        plan = plan_in(work)
        monkeypatch.setattr(calibration, "_SEEDS", tuple(plan.seeds))
        monkeypatch.setattr(calibration, "N", ATTEMPTS)
        return calibration.run_arm(
            arms.arm_from_id(arm), output_dir=folder, model=plan.model.name,
            client=vf.EvalClientConfig(base_url=plan.model.base_url, api_key_var=KEY_VAR),
            budget={"tokens": 0, "wall_clock_seconds": 3600})
    return run_arm


PLACES = {
    "run_plan": through_the_library,
    "run_arm on the half-finished arm": through_the_calibration("depth:d3"),
    "run_arm on an arm not there yet": through_the_calibration("depth:d8"),
}


def test_run_refuses_a_half_finished_run_from_before_and_leaves_it_as_it_is(
    world: World, there: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    half_finished(world.work)
    before = everything(world.work)
    ran = command(monkeypatch, "run", "--yes")
    assert (ran.code, ran.out) == (1, ""), ran
    assert ran.err_lines == [f"error: {refused('poisson-tasks 0.7.1')}"], ran
    assert there.posts() == []
    assert everything(world.work) == before


@pytest.mark.parametrize("place", PLACES)
def test_so_does_everything_else_that_could_go_on_with_it(
    place: str, world: World, there: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = half_finished(world.work)
    before = everything(world.work)
    with pytest.raises(ValueError) as error:
        PLACES[place](folder, world.work, monkeypatch)
    assert str(error.value).endswith(refused("poisson-tasks 0.7.1").removeprefix("runs/"))
    assert there.posts() == []
    assert everything(world.work) == before


def test_its_finished_arm_is_not_refused(
    world: World, there: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = half_finished(world.work)
    ended = through_the_calibration("depth:d1")(folder, world.work, monkeypatch)
    assert (ended.stop, ended.episodes_kept, ended.episodes_owed) == (None, 4, 0), ended
    assert there.posts() == []


@pytest.mark.parametrize("record", ["gone", "naming this install's version"])
def test_the_rows_say_which_verifiers_it_was_whatever_the_record_says(
    record: str, world: World, there: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = half_finished(world.work)
    if record == "gone":
        (folder / "produced_by.jsonl").unlink()
    else:
        change_record(folder, verifiers_version=installed())
    before = everything(world.work)
    ran = command(monkeypatch, "run", "--yes")
    assert ran.code == 1, ran
    assert ran.err_lines == [f"error: {refused('the poisson-tasks that started it')}"], ran
    assert there.posts() == []
    assert everything(world.work) == before


# ---------------------------------------------------------------------------
# a task's line
# ---------------------------------------------------------------------------


def test_the_export_reads_a_task_line_from_before_as_the_task_it_was() -> None:
    from poisson_tasks import export, tasks

    plan = plan_in(BEFORE / "run-before")
    made = [tasks.generate(arm, seed) for arm in plan.arms for seed in plan.seeds]
    lines = (BEFORE / "task-lines-before.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(made) == 4
    for line, bundle in zip(lines, made, strict=True):
        data = export.ExportTaskData.model_validate_json(line)
        read = export.bundle_from_data(data)
        assert read == bundle
        assert read.task_id == data.task_id == json.loads(line)["task_id"]
