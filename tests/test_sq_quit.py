"""`quit` leaves the guided session at every question, as its first screen says.

- **SQ9.1**: at each question the setup asks, a line or a menu, `quit` leaves, exit 0, and writes
  no settings file;
- **SQ9.2**: at `run`'s yes or no it leaves and nothing has run;
- **SQ9.3**: in the pretty look it leaves at a yes or no, and at a menu as the four keys are typed;
- **SQ9.4**: Ctrl-C at a question still stops that step alone, and a command run from a shell has
  no session to leave: there `quit` is an answer like any other.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests import nc_support as nc
from tests.fd3_support import KEY, KEY_VAR
from tests.fd5_support import Answers, World, invoke, world
from tests.fd9_support import (
    INTERRUPT,
    Asked,
    Keys,
    States,
    in_session,
    pretty_env,
    pty_session,
    states,
)
from tests.ty_support import PROG

__all__ = ["states", "world"]

LEFT = "Left the session. Your files are as they were"


@pytest.fixture(autouse=True)
def at_a_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CI", raising=False)


def _quit_at(number: int) -> Any:
    """`quit` at the question of this number, and no or Enter at the ones before it.  Asked again
    after `quit`, it is Ctrl-C, so a question that does not take the word cannot be asked for ever."""
    seen: list[Asked] = []

    def answer(asked: Asked) -> Any:
        seen.append(asked)
        if len(seen) >= number:
            return "quit" if len(seen) == number else INTERRUPT
        return "n" if asked.kind == "confirm" else None

    return answer


@pytest.fixture
def own(world: World, monkeypatch: pytest.MonkeyPatch) -> Path:
    (world.work / "tools.json").write_bytes(nc.PAYDESK.read_bytes())
    made = invoke(nc.init_argv("--recipe", "custom", "--knob", "faults", "--levels", "1", tasks=1),
                  prog=PROG, monkeypatch=monkeypatch)
    assert made.code == 0, made
    return world.work


def test_sq9_1_quit_leaves_at_each_question_of_the_setup(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    kinds = set()
    for number in range(1, 40):
        keys = Keys(["", ""], answer=_quit_at(number))
        session = in_session(keys, monkeypatch)
        if (world.work / "tasks.toml").exists():
            break
        assert session.code == 0 and LEFT in session.text, session
        assert len(keys.asked) == number, "it asked again"
        assert "Answer y or n" not in session.text and "Type a number" not in session.text
        kinds.add(keys.asked[-1].kind)
    assert kinds >= {"choice", "ask"} and number > 4, (kinds, number)


def test_sq9_2_quit_at_the_runs_question_runs_nothing(
    states: States, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    states.copy("B", world.work)  # set up against the fixture model of this machine
    monkeypatch.setenv(KEY_VAR, KEY)
    keys = Keys(["run"], answer=_quit_at(1))
    session = in_session(keys, monkeypatch)
    assert [asked.kind for asked in keys.asked] == ["confirm"], session
    assert session.code == 0 and LEFT in session.text, session
    assert "interrupted" not in session.text and not (world.work / "runs").exists(), session


def test_sq9_2_quit_at_the_question_for_an_agent_leaves(
    own: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    keys = Keys(["test"], answer=_quit_at(1))
    session = in_session(keys, monkeypatch)
    assert [asked.kind for asked in keys.asked] == ["ask"], session
    assert session.code == 0 and LEFT in session.text, session
    assert session.same_as() == [] and keys.prompts == 1, session


def test_sq9_3_in_the_pretty_look_it_leaves_at_a_yes_or_no(states: States, world: World) -> None:
    states.copy("B", world.work)
    with pty_session([], env=pretty_env(world, **{KEY_VAR: KEY}), cwd=world.work) as session:
        session.quiet(1.5)
        session.type("run", settle=0)
        session.expect(r"Start\?", timeout=30)
        session.type("quit", settle=0)
        assert session.wait(timeout=30) == 0, session.plain
        assert LEFT in session.plain and "Answer y or n" not in session.plain, session.plain
    assert not (world.work / "runs").exists()


def test_sq9_3_in_the_pretty_look_it_leaves_at_a_menu(world: World) -> None:
    with pty_session([], env=pretty_env(world), cwd=world.work) as session:
        session.expect("Enter to start, or quit")
        session.quiet(1.5)
        session.type("", settle=0)
        session.expect("arrow keys")
        session.quiet(1.0)
        session.send("qu", settle=1.5)
        assert session.process.poll() is None, session.plain
        session.send("it", settle=0)
        assert session.wait(timeout=30) == 0, session.plain
        assert LEFT in session.plain, session.plain
    assert not (world.work / "tasks.toml").exists()


def test_sq9_4_ctrl_c_at_a_question_stops_that_step_alone(
    own: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = (own / "tasks.toml").read_bytes()
    keys = Keys(["test", "setup", "runs"], answer=lambda asked: INTERRUPT)
    session = in_session(keys, monkeypatch)
    assert len(keys.asked) == 2 and keys.prompts == 4 and keys.words == [], session
    assert session.code == 0 and (own / "tasks.toml").read_bytes() == before, session


def test_sq9_4_from_a_shell_quit_is_an_answer_like_any_other(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = invoke(["init", "--no-check-key", "--no-fetch"], prog=PROG, monkeypatch=monkeypatch,
                 stdin=Answers(["quit"]), check=False)
    assert "Type a number from 1 to" in ran.err, ran
    assert ran.code == 0 and (world.work / "tasks.toml").is_file(), ran
