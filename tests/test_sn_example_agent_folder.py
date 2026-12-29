"""The settings file `test` was given, handed to the agent, and the example agent reading it.

- **SN5.1**: with the example agent, `test --config` on a set in another folder, whose name has a
  space, passes every attempt, as it does from the set's own folder;
- **SN5.2**: every agent is handed `POISSON_TASKS_CONFIG`, the file's full path;
- **SN5.3**: the example agent's own `--config` comes before the variable, and with neither it
  looks for `tasks.toml` in the current folder;
- **SN5.4**: the pages name the variable, and none counts five.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from pathlib import Path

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


def test_sn5_2_every_agent_is_handed_the_files_full_path(
    beside: World, world: World, tmp_path: Path
) -> None:
    seen = tmp_path / "seen.json"
    agent = tmp_path / "agent.py"
    agent.write_text(
        "import json, os, pathlib\n"
        f"pathlib.Path({str(seen)!r}).write_text(json.dumps(os.environ.get({NAME!r})))\n"
        "print('Done.')\n", encoding="utf-8")
    run_test(["--agent", shlex.join([sys.executable, str(agent)]), "--config",
              "pay desk/tasks.toml"], world)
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


def test_sn5_4_the_pages_name_it() -> None:
    commands = (REPO / "docs" / "commands.md").read_text(encoding="utf-8")
    payments = (REPO / "sets" / "payments-back-office" / "README.md").read_text(encoding="utf-8")
    for page in (commands, payments):
        assert re.search(rf"(?m)^\| `{NAME}` \| the full path of the settings file", page)
        assert "six variables" in page and "five variables" not in page
