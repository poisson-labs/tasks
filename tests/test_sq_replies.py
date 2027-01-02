"""`replies` opens the level named after it, and after a run's number.

A level is named by its arm's id or by the id's end, as `task d3` names one. Without one the view
opens the level it chose before: the card's lowest.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

import pytest

from tests.fd5_support import World, world
from tests.fd9_support import INTERRUPT, Keys, States, in_session, states

__all__ = ["states", "world"]


def _opened(word: str, states: States, world: World, monkeypatch: pytest.MonkeyPatch) -> str:
    """The arm whose episodes the word lists."""
    monkeypatch.delenv("CI", raising=False)
    states.copy("D", world.work)
    session = in_session(Keys([word, "quit"], answer=lambda asked: INTERRUPT), monkeypatch)
    (arm,) = re.findall(r"^(\S+:\S+), \d+ episodes? of ", session.text, re.MULTILINE)
    return str(arm)


@pytest.fixture
def unnamed(states: States, world: World) -> Iterator[str]:
    with pytest.MonkeyPatch.context() as patch:
        yield _opened("replies", states, world, patch)


@pytest.mark.parametrize("before", ["", "1 ", "1   "], ids=["newest", "numbered", "spaces"])
def test_sq10_1_it_opens_the_level_named(
    before: str, unnamed: str, states: States, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    levels = ["depth:d1", "depth:d3"]
    assert unnamed in levels
    for arm in levels:
        for named in (arm, arm.split(":")[1]):
            assert _opened(f"replies {before}{named}", states, world, monkeypatch) == arm, named


def test_sq10_2_a_number_alone_is_a_run_and_opens_what_it_did(
    unnamed: str, states: States, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _opened("replies 1", states, world, monkeypatch) == unnamed


def test_sq10_3_a_level_the_run_does_not_have_is_refused(
    states: States, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CI", raising=False)
    states.copy("D", world.work)
    keys = Keys(["replies d2", "replies 1 d2", "quit"], answer=lambda asked: INTERRUPT)
    session = in_session(keys, monkeypatch)
    (run,) = (world.work / "runs").iterdir()
    said = f'  no arm of {run.name} ends "d2"; its arms are depth:d1 and depth:d3'
    assert session.text.count(said) == 2 and keys.asked == [], session
    assert session.code == 0
