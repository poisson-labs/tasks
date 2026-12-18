"""The export's note that no published card covers an arm, in a run: in `run.log`, not on screen.

Every built-in arm the export takes carries a note that no published card covers it as given
(`tests/test_cr_export.py`), and `run` loads its arms through the export.  On screen the note would
repeat, on every run and once per arm, what the card says beside the published cards; in the guided
session it would also land in the middle of the progress line.  What is held:

- **`run` keeps it off the screen.**  A built-in run against the fixture model prints no such
  note, with and without `--json`, and its `run.log` holds the note once per arm, in the export's
  words.
- **The guided session's run keeps it off the screen too.**
- **An arm off the cards for another reason keeps its note on the screen**, as before: a leaky
  arm, and an arm at generator version "0", each print the export's note as a `note:` line.  Only
  an arm a published card measured, at the package's default generator version, whose one reason
  is the version, has its note in `run.log` alone.
- **Guard: any other warning raised while an arm loads is shown as before**, as a `note:` line.
"""

from __future__ import annotations

import json
import logging
import warnings
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.fd3_support import harness_env, needs_uv
from tests.fd5_support import World, fixture_flags, invoke, world, write_config
from tests.fd9_support import Keys, in_session
from tests.fixtures.model_server import FixtureModel

__all__ = ["harness_env", "world"]

PROG = "poisson-tasks"
WORDS = "no published card covers"


@pytest.fixture(autouse=True)
def warnings_reach_the_command() -> Iterator[None]:
    """The command routes warnings to its `note:` lines with `logging.captureWarnings`, which does
    nothing once an earlier test in this process has called it and pytest has since put its own
    recorder back; undone here, so every test sees what the command shows."""
    logging.captureWarnings(False)
    yield
    logging.captureWarnings(False)


@pytest.fixture
def fixture() -> Any:
    model = FixtureModel(slow_seconds=1.0)
    model.start()
    try:
        yield model
    finally:
        model.close()


def run_folder(world: World) -> Path:
    (folder,) = sorted(p for p in (world.work / "runs").iterdir() if p.is_dir())
    return folder


def notes(folder: Path) -> list[str]:
    """The export's note for each arm of the run's plan, in the export's words."""
    from poisson_tasks import export
    from poisson_tasks.knobs import ArmSpec

    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))["plan"]
    return [export._off_the_cards(ArmSpec(**arm)) for arm in plan["arms"]]


def held_in_the_log(world: World, arms: int) -> None:
    folder = run_folder(world)
    log = (folder / "run.log").read_text(encoding="utf-8")
    found = notes(folder)
    assert len(found) == arms and len(set(found)) == arms, found
    for note in found:
        assert log.count(note) == 1, (note, log)
        (line,) = [line for line in log.splitlines() if note in line]
        assert line.endswith(f"note: {note}"), line


def start_yes(asked: Any) -> Any:
    if asked.kind == "confirm":
        return "y" if asked.module == "_run" else "n"
    return None


@needs_uv
@pytest.mark.parametrize("json_flag", [False, True], ids=["plain", "json"])
def test_a_runs_card_note_is_in_run_log_and_not_on_screen(
        harness_env: Path, fixture: FixtureModel, world: World, monkeypatch: pytest.MonkeyPatch,
        json_flag: bool) -> None:
    levels = "1,3"
    write_config(world.work / "tasks.toml",
                 fixture_flags(fixture.base_url, levels=levels, tasks_per_level=1))
    argv = ["run", "--yes", *(["--json"] if json_flag else [])]
    ran = invoke(argv, prog=PROG, monkeypatch=monkeypatch, check=False)
    assert ran.code == 0, ran
    assert WORDS not in ran.out and WORDS not in ran.err, ran
    held_in_the_log(world, arms=2)


@needs_uv
def test_the_sessions_run_keeps_the_card_note_off_the_screen(
        harness_env: Path, fixture: FixtureModel, world: World,
        monkeypatch: pytest.MonkeyPatch) -> None:
    levels = "1,3"
    write_config(world.work / "tasks.toml",
                 fixture_flags(fixture.base_url, levels=levels, tasks_per_level=1))
    session = in_session(Keys(["run", "quit"], answer=start_yes), monkeypatch)
    text = " ".join(session.text.split())
    assert "done 2 of 2 episodes" in text, session.text
    assert WORDS not in text, session.text
    held_in_the_log(world, arms=2)


@needs_uv
@pytest.mark.parametrize("extra", [["--strictness", "leaky"], ["--generator-version", "0"]],
                         ids=["leaky", "version-0"])
def test_an_arm_off_the_cards_for_another_reason_keeps_its_note_on_screen(
        harness_env: Path, fixture: FixtureModel, world: World, monkeypatch: pytest.MonkeyPatch,
        extra: list[str]) -> None:
    write_config(world.work / "tasks.toml",
                 fixture_flags(fixture.base_url, tasks_per_level=1, extra=extra))
    ran = invoke(["run", "--yes"], prog=PROG, monkeypatch=monkeypatch, check=False)
    assert ran.code == 0, ran
    (note,) = notes(run_folder(world))
    shown = [line for line in ran.err_lines if WORDS in line]
    assert shown == [f"note: {note}"], ran


@needs_uv
def test_another_warning_while_an_arm_loads_is_still_shown(
        harness_env: Path, fixture: FixtureModel, world: World,
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Guard: only the card note is kept off the screen."""
    from poisson_tasks import runs

    real = runs._arm_config

    def warned(*args: Any, **kwargs: Any) -> Any:
        warnings.warn("an unrelated library warning", UserWarning, stacklevel=1)
        return real(*args, **kwargs)

    monkeypatch.setattr(runs, "_arm_config", warned)
    write_config(world.work / "tasks.toml", fixture_flags(fixture.base_url, tasks_per_level=1))
    ran = invoke(["run", "--yes"], prog=PROG, monkeypatch=monkeypatch, check=False)
    assert ran.code == 0, ran
    assert "note: an unrelated library warning" in ran.err, ran
    assert WORDS not in ran.err, ran
