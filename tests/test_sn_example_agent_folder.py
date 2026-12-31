"""The settings file `test` was given, handed to the agent, and the example agent reading it.

- **SN5.1**: with the example agent, `test --config` on a set in another folder, whose name has a
  space, passes every attempt, as it does from the set's own folder;
- **SN5.2**: every agent is handed `POISSON_TASKS_CONFIG`, the file's full path;
- **SN5.3**: the example agent's own `--config` comes before the variable, and with neither it
  looks for `tasks.toml` in the current folder;
- **SN5.4**: the pages name the variable, and none counts five;
- **SN5.5**: the path follows no link and keeps its `..`, so the example agent finds the tool file
  where `test` does: beside a settings file that is a link, and through a folder that is one.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from pathlib import Path
from typing import Any

import pytest

from poisson_tasks import agent_example
from tests.fd5_support import World, world
from tests.ty_test_support import example, folder, plan, report_of, run_folders, run_test

__all__ = ["world"]

REPO = Path(__file__).resolve().parents[1]
NAME = "POISSON_TASKS_CONFIG"


@pytest.fixture
def beside(world: World) -> World:
    """The set in a folder of its own below the current one."""
    project = world.work / "pay desk"
    project.mkdir()
    own = World(home=world.home, work=project, tmp=world.tmp)
    folder(own, per_arm=1)
    return own


@pytest.mark.parametrize("whole", [False, True], ids=["relative", "full"])
def test_sn5_1_the_example_agent_passes_from_another_folder(
    whole: bool, beside: World, world: World
) -> None:
    given = str(beside.work / "tasks.toml") if whole else "pay desk/tasks.toml"
    done = run_test(["--agent", example(), "--config", given], world)
    assert done.code == 0, done
    (run,) = run_folders(beside.work / "test-runs")
    labels = [episode["label"] for episode in report_of(run)["episodes"]]
    assert labels == ["passed"] * len(plan(beside)), done


def _telling(tmp_path: Path, seen: Path) -> str:
    """The command of an agent that writes what it is handed as the settings file into `seen`."""
    agent = tmp_path / "agent.py"
    agent.write_text(
        "import json, os, pathlib\n"
        f"pathlib.Path({str(seen)!r}).write_text(json.dumps(os.environ.get({NAME!r})))\n"
        "print('Done.')\n", encoding="utf-8")
    return shlex.join([sys.executable, str(agent)])


def test_sn5_2_every_agent_is_handed_the_files_full_path(
    beside: World, world: World, tmp_path: Path
) -> None:
    seen = tmp_path / "seen.json"
    run_test(["--agent", _telling(tmp_path, seen), "--config", "pay desk/tasks.toml"], world)
    path = json.loads(seen.read_text(encoding="utf-8"))
    assert path == str((beside.work / "tasks.toml").resolve()), path


@pytest.mark.parametrize(("argv", "variable", "read"), [
    (["--config", "mine.toml"], "/given/tasks.toml", "mine.toml"),
    ([], "/given/tasks.toml", "/given/tasks.toml"),
    ([], None, "tasks.toml"),
    ([], "", "tasks.toml"),
], ids=["its-own-option", "the-variable", "neither", "an-empty-one"])
def test_sn5_3_which_file_the_example_agent_reads(
    argv: list[str], variable: str | None, read: str, monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("POISSON_TASKS_MCP_URL", "http://127.0.0.1:9/mcp")
    monkeypatch.setenv("POISSON_TASKS_TASK", "depth:d1 task 1 (seed 1)")
    monkeypatch.delenv(NAME, raising=False)
    if variable is not None:
        monkeypatch.setenv(NAME, variable)
    assert agent_example.main(argv) == 2
    assert f"the settings file {read} cannot be read" in capsys.readouterr().err


def _by_a_link(beside: World, world: World) -> tuple[World, list[str], Path]:
    kept = world.work / "kept" / "shared.toml"
    kept.parent.mkdir()
    (beside.work / "tasks.toml").rename(kept)
    (beside.work / "tasks.toml").symlink_to(kept)
    return beside, [], beside.work / "tasks.toml"


def _by_a_link_from_above(beside: World, world: World) -> tuple[World, list[str], Path]:
    _, _, at = _by_a_link(beside, world)
    return world, ["--config", "pay desk/tasks.toml"], at


def _by_a_linked_folder(beside: World, world: World) -> tuple[World, list[str], Path]:
    (world.work / "desk").symlink_to(beside.work, target_is_directory=True)
    return world, ["--config", "desk/tasks.toml"], world.work / "desk" / "tasks.toml"


def _by_the_folder_above(beside: World, world: World) -> tuple[World, list[str], Path]:
    (world.work / "other").mkdir()
    there = World(home=world.home, work=world.work / "other", tmp=world.tmp)
    return (there, ["--config", "../pay desk/tasks.toml"],
            there.work / ".." / "pay desk" / "tasks.toml")


def _above_a_linked_folder(beside: World, world: World) -> tuple[World, list[str], Path]:
    # the settings file is the one above what the link names, and so is its tool file, for `test`
    # and for the agent alike.  Retrofitted 2026-12-31: the tool file was looked for above the link
    # itself, where another was put for this test
    (beside.work / "inside").mkdir()
    (world.work / "desk").symlink_to(beside.work / "inside", target_is_directory=True)
    return (world, ["--config", "desk/../tasks.toml"],
            world.work / "desk" / ".." / "tasks.toml")


@pytest.mark.parametrize("laid_out", [
    _by_a_link, _by_a_link_from_above, _by_a_linked_folder, _by_the_folder_above,
    _above_a_linked_folder], ids=lambda one: one.__name__.strip("_"))
def test_sn5_5_the_agent_reads_the_file_where_test_does(
    laid_out: Any, beside: World, world: World, tmp_path: Path
) -> None:
    where, argv, at = laid_out(beside, world)
    done = run_test(["--agent", example(), *argv], where)
    assert done.code == 0, done
    (run,) = run_folders(beside.work / "test-runs")
    labels = [episode["label"] for episode in report_of(run)["episodes"]]
    assert labels == ["passed"] * len(labels) and labels, done

    seen = tmp_path / "seen.json"
    run_test(["--agent", _telling(tmp_path, seen), *argv], where)
    assert json.loads(seen.read_text(encoding="utf-8")) == str(at)


def test_sn5_4_the_pages_name_it() -> None:
    commands = (REPO / "docs" / "commands.md").read_text(encoding="utf-8")
    payments = (REPO / "sets" / "payments-back-office" / "README.md").read_text(encoding="utf-8")
    for page in (commands, payments):
        assert re.search(rf"(?m)^\| `{NAME}` \| the full path of the settings file", page)
        assert "six variables" in page and "five variables" not in page
