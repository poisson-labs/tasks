"""The guided session and the runs of your own agent.

- **SM3.1**: on your own tools the home screen says how the newest run of `test` went, and how many
  more there are; with none it says nothing of them;
- **SM3.2**: `test` is a step: after the run until your agent has been tested here, and first from
  then on until a model has run; five steps at most, and never on the built-in tasks;
- **SM3.3**: `test` runs the command typed after it, or asks for one, with the last as the answer
  Enter gives, and prints the command it was the same as;
- **SM3.4**: on the built-in tasks `test` says that it needs your own tools, and runs nothing;
- **SM3.5**: `runs` lists them, newest first;
- **SM3.6**: a report that cannot be read is left out, and nothing else of the folder is;
- **SM3.7**: off a terminal the first step is named as a command, the agent's in it.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
from pathlib import Path
from typing import Any

import pytest

from tests import nc_support as nc
from tests.fd5_support import World, invoke, world
from tests.fd9_support import (
    EOF,
    INTERRUPT,
    Keys,
    Session,
    home_blocks,
    in_session,
    steps_of,
)
from tests.ty_support import PROG

__all__ = ["world"]

AGENT = shlex.join([sys.executable, "-m", "poisson_tasks.agent_example"])


@pytest.fixture
def own(world: World, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The working folder, set up on the accounts-payable tools with a task a level."""
    (world.work / "tools.json").write_bytes(nc.PAYDESK.read_bytes())
    made = invoke(nc.init_argv("--recipe", "custom", "--knob", "faults", "--levels", "1", tasks=1), prog=PROG, monkeypatch=monkeypatch)
    assert made.code == 0, made
    return world.work


def _tested(folder: Path, number: int, passed: int, total: int, met: bool | None,
            agent: str = "python my_agent.py") -> Path:
    """A run of `test` as its folder holds it: what the session reads of its report."""
    where = folder / "test-runs" / f"paydesk-{number}"
    where.mkdir(parents=True)
    report = where / "report.json"
    report.write_text(json.dumps({"agent": agent, "gate": {
        "met": met, "passed": passed, "total": total}}), encoding="utf-8")
    os.utime(report, (1_800_000_000 + number, 1_800_000_000 + number))
    return report


def _session(monkeypatch: pytest.MonkeyPatch, *words: str, **answers: Any) -> Session:
    return in_session(Keys([*words, EOF], **answers), monkeypatch)


def _home(session: Session) -> tuple[list[str], list[str]]:
    """The first home screen's lines and its steps' words."""
    block = home_blocks(session.text)[0]
    return block, [step.split()[-1] for step in steps_of(block)]


def test_sm3_1_the_home_screen_says_how_the_newest_went(
    own: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lines, _ = _home(_session(monkeypatch))
    assert not [line for line in lines if line.startswith("your agent")]
    _tested(own, 1, 3, 4, False)
    lines, _ = _home(_session(monkeypatch))
    assert [line.split(None, 2)[2] for line in lines if line.startswith("your agent")] == [
        "paydesk-1   3 of 4 passed · gate not met"]
    _tested(own, 2, 4, 4, True)
    _tested(own, 10, 1, 4, None)
    lines, _ = _home(_session(monkeypatch))
    (said,) = [line for line in lines if line.startswith("your agent")]
    assert said.split(None, 2)[2] == (
        "paydesk-10   1 of 4 passed · stopped · and 2 more (runs lists them all)")
    _tested(own, 11, 0, 0, None)
    lines, _ = _home(_session(monkeypatch))
    (said,) = [line for line in lines if line.startswith("your agent")]
    assert said.split(None, 2)[2] == (
        "paydesk-11   stopped before an attempt finished · and 3 more (runs lists them all)")
    assert any("Test your agent again: stopped last time" in line for line in lines), lines


def test_sm3_2_testing_your_agent_is_a_step(own: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, words = _home(_session(monkeypatch))
    assert words == ["run", "test", "task", "setup", "export"]
    _tested(own, 1, 3, 4, False)
    lines, words = _home(_session(monkeypatch))
    assert words == ["test", "run", "task", "setup", "export"]
    assert any("Test your agent again: 3 of 4 passed last time" in line for line in lines)


def test_sm3_2_the_built_in_tasks_have_no_such_step(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert invoke(["init", *nc.QUIET], prog=PROG, monkeypatch=monkeypatch).code == 0
    _tested(world.work, 1, 3, 4, False)
    lines, words = _home(_session(monkeypatch))
    assert "test" not in words and words[0] == "run"
    assert not [line for line in lines if line.startswith("your agent")]


def test_sm3_3_the_word_runs_the_agent(own: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    session = _session(monkeypatch, f"test {AGENT}")
    assert "1 of 1 attempt passed on paydesk" in session.text, session
    assert session.same_as() == [[PROG, "test", "--agent", AGENT]]
    report = json.loads((own / "test-runs" / "paydesk-1" / "report.json").read_text("utf-8"))
    assert report["agent"] == AGENT and report["gate"]["met"] is True

    again = _session(monkeypatch, "1", free=[INTERRUPT])  # typed only where there is no default
    (asked,) = again.keys.asked
    assert asked.default == AGENT, again
    assert again.same_as() == [[PROG, "test", "--agent", AGENT]]
    assert (own / "test-runs" / "paydesk-2" / "report.json").is_file()


def test_sm3_3_with_no_command_yet_one_is_needed(
    own: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(monkeypatch, "test", free=["", AGENT])
    assert [asked.default for asked in session.keys.asked] == [None] * len(session.keys.asked)
    assert "A command is needed." in session.text, session
    assert session.same_as() == [[PROG, "test", "--agent", AGENT]]


def test_sm3_4_on_the_built_in_tasks_it_says_what_it_needs(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert invoke(["init", *nc.QUIET], prog=PROG, monkeypatch=monkeypatch).code == 0
    session = _session(monkeypatch, f"test {AGENT}")
    assert "test runs your agent on tasks made from your own tools; setup chooses them" in (
        " ".join(session.text.split())), session
    assert session.same_as() == [] and not (world.work / "test-runs").exists()


def test_sm3_5_and_6_runs_lists_them_and_leaves_out_one_it_cannot_read(
    own: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _tested(own, 1, 3, 4, False)
    _tested(own, 2, 4, 4, True)
    for number, text in ((3, "{"), (4, "[]"), (5, '{"agent": "x", "gate": {}}')):
        _tested(own, number, 0, 1, False).write_text(text, encoding="utf-8")
    (own / "test-runs" / "paydesk-6").mkdir()
    text = _session(monkeypatch, "runs").text
    listed = text[text.index("runs of your own agent, in test-runs"):].splitlines()
    assert listed[1:4] == ["  paydesk-2   4 of 4 passed · gate met",
                           "  paydesk-1   3 of 4 passed · gate not met",
                           "  no runs of a model yet; run makes one"], text


def test_sm3_7_off_a_terminal_the_step_is_a_command(
    own: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _tested(own, 1, 3, 4, False, agent="python 'my agent.py'")
    ran = invoke([], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 2, ran
    said = ran.err_lines[-1].strip()
    assert said.startswith("next: ")
    assert shlex.split(said.removeprefix("next: ")) == [
        PROG, "test", "--agent", "python 'my agent.py'"], ran
