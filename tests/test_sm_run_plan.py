"""`run` with no key set: the plan and its cost are shown, and then the key is asked for.

- **SM2A.1**: `run`, `run --dry-run` and `run --json` with the key's variable not set show what they
  show with it, the key's state apart, and then refuse in the words and with the exit code they had;
- **SM2A.2**: nothing is asked, nothing connects and no run folder is made;
- **SM2A.3**: the guided session's third step, on a folder with no key, shows them too;
- **SM2A.4**: a run that has every episode says that it is done without a key.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.fd3_support import KEY_VAR
from tests.fd5_support import NoStdin, Ran, World, invoke, strict_json, world
from tests.fd9_support import INTERRUPT, Keys, States, in_session, states

__all__ = ["states", "world"]

PROG = "poisson-tasks"
MODEL = "gpt-6-luna"
INIT = ["init", "--yes", "--force", "--no-fetch", "--no-check-key", "--model", MODEL]
UNSET = ("OPENAI_API_KEY is not set; set it in this shell (export OPENAI_API_KEY=…) and run again; "
         "nothing was spent")


def _call(argv: list[str], monkeypatch: pytest.MonkeyPatch) -> Ran:
    return invoke(argv, prog=PROG, monkeypatch=monkeypatch, stdin=NoStdin())


@pytest.fixture
def folder(world: World, monkeypatch: pytest.MonkeyPatch) -> World:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    made = _call(INIT, monkeypatch)
    assert made.code == 0, made
    return world


@pytest.mark.parametrize("more", [[], ["--dry-run"], ["--yes"], ["--spend-cap", "0.50"]])
def test_sm2a_1_the_plan_and_its_cost_come_before_the_refusal(
    more: list[str], folder: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = _call(["run", *more], monkeypatch)
    assert ran.code == 1, ran
    assert ran.err_lines[-1] == f"error: {UNSET}", ran
    without = _call(["run", "--dry-run", "--offline", *[word for word in more
                                                         if word not in ("--dry-run", "--yes")]],
                    monkeypatch)
    assert without.code == 0 and without.word == "plan", without
    assert "not set" in ran.out and "about $0.03 expected" in ran.out, ran
    assert ran.out == without.out.replace("not checked (--offline)", "not set")


def test_sm2a_1_the_document_has_the_plans_figures(
    folder: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = _call(["run", "--yes", "--json"], monkeypatch)
    held = strict_json(ran.out)
    assert (ran.code, held["verdict"], held["sentence"]) == (1, "refused", UNSET), ran
    plan = strict_json(_call(["run", "--dry-run", "--offline", "--json"], monkeypatch).out)
    for key in ("episodes", "left", "model", "estimate", "cap"):
        assert held[key] == plan[key], key


def test_sm2a_2_nothing_is_asked_reached_or_made(
    folder: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = sorted(path.name for path in Path(folder.work).iterdir())
    ran = _call(["run"], monkeypatch)
    assert ran.connections == [] and "Start?" not in ran.err, ran
    assert sorted(path.name for path in Path(folder.work).iterdir()) == before


def test_sm2a_3_the_guided_session_shows_them(
    folder: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = in_session(Keys(["run", INTERRUPT, INTERRUPT]), monkeypatch)
    text = " ".join(session.text.split())
    assert "plan 30 episodes against gpt-6-luna: about $0.03" in text, session
    assert text.index("about $0.03 expected") < text.index(f"error: {UNSET}"), session
    assert session.connections == []


def test_sm2a_4_a_finished_run_says_it_is_done(
    states: States, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    states.copy("D", world.work)
    monkeypatch.delenv(KEY_VAR, raising=False)
    ran = _call(["run"], monkeypatch)
    assert ran.code == 0 and ran.err == "" and ran.connections == [], ran
    assert ran.out.startswith("done  2 of 2 episodes"), ran
