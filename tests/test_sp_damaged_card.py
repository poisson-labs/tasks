"""`card --check` on a card whose artifact was damaged by hand.

- **SP15.1**: a key of the provenance block that holds another kind of value, or is not there, is
  one line that says the artifact cannot be read and names the key, exit 1, never an unexpected
  failure: on a card of a run on your own tools and on one of the built-in tasks;
- **SP15.2**: so are a file that is no table, a `card_version` nobody knows, and a damaged tally;
- **SP15.3**: a figure that is another number is no damage: the check fails with exit 4 as it did;
- **SP15.4**: undamaged, both still pass.
"""

from __future__ import annotations

import copy
import functools
import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import NoStdin, Ran, World, invoke, world

__all__ = ["world"]

PROG = "poisson-tasks"
REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "tests" / "fixtures" / "vu"


def _card(name: str) -> Path:
    (found,) = (FIXTURES / name).glob("**/card/artifact.json")
    return found.parent


CARDS = {"own tools": "own-run-before", "built-in": "run-before"}


@functools.cache
def _artifact(card: str) -> dict[str, Any]:
    held: dict[str, Any] = json.loads((_card(CARDS[card]) / "artifact.json").read_text("utf-8"))
    return held


def _check(folder: Path, monkeypatch: pytest.MonkeyPatch, look: bool = True) -> Ran:
    return invoke(["card", "--check", str(folder)], prog=PROG, monkeypatch=monkeypatch,
                  stdin=NoStdin(), check=look)


@pytest.fixture
def at(world: World) -> Path:
    return world.work / "card"


def _keys(value: Any, path: tuple[Any, ...] = ()) -> Iterator[tuple[tuple[Any, ...], Any]]:
    """Every key of a block, and the first item of each of its lists."""
    pairs = value.items() if isinstance(value, dict) else enumerate(value[:1])
    for key, one in pairs:
        yield (*path, key), one
        if isinstance(one, (dict, list)):
            yield from _keys(one, (*path, key))


def _damaged(held: dict[str, Any], path: tuple[Any, ...], value: Any) -> dict[str, Any]:
    out = copy.deepcopy(held)
    inner: Any = out["provenance"]
    for key in path[:-1]:
        inner = inner[key]
    if value is Ellipsis:
        del inner[path[-1]]
    else:
        inner[path[-1]] = value
    return out


@pytest.mark.parametrize("card", list(CARDS))
def test_sp15_1_every_key_of_the_block_with_another_kind_of_value(
    card: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copytree(_card(CARDS[card]), at)
    held = _artifact(card)
    named = 0
    for path, value in _keys(held["provenance"]):
        for wrong in ("word", 5, None, [5], Ellipsis):
            if wrong is not Ellipsis and type(wrong) is type(value):
                continue
            (at / "artifact.json").write_text(json.dumps(_damaged(held, path, wrong)), "utf-8")
            ran = _check(at, monkeypatch, look=False)
            assert ran.code in (1, 4), f"{path} as {wrong!r}\n{ran}"
            if ran.code == 1:
                (line,) = [line for line in ran.err_lines if line.startswith("error: ")]
                assert "Error:" not in line and "unexpected" not in line, line
                named += "its artifact.json cannot be read: provenance." in line
    assert named > 50, named


@pytest.mark.parametrize(("key", "value", "words"), [
    ("seed_list", 5, "provenance.seed_list is 5, and a card has a list there"),
    ("models", ["x"], 'provenance.models[0] is "x", and a card has a table there'),
    ("S", "four", 'provenance.S is "four", and a card has a whole number there'),
    ("delta_star", None, "provenance.delta_star is null, and a card has a number there"),
    ("decoding", [], "provenance.decoding is [], and a card has a table there"),
])
def test_sp15_1_the_line_names_the_key(
    key: str, value: Any, words: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copytree(_card(CARDS["own tools"]), at)
    (at / "artifact.json").write_text(
        json.dumps(_damaged(_artifact("own tools"), (key,), value)), "utf-8")
    ran = _check(at, monkeypatch)
    assert ran.code == 1 and f"its artifact.json cannot be read: {words}" in ran.err, ran


@pytest.mark.parametrize("card", list(CARDS))
def test_sp15_1_a_key_no_card_has(
    card: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copytree(_card(CARDS[card]), at)
    (at / "artifact.json").write_text(
        json.dumps(_damaged(_artifact(card), ("attempts",), 1)), "utf-8")
    ran = _check(at, monkeypatch)
    assert ran.code == 1, ran
    assert "its artifact.json cannot be read: provenance has attempts, and no card does" in ran.err


def test_sp15_1_the_lists_under_your_own_tools(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copytree(_card(CARDS["own tools"]), at)
    for key in ("intents", "tools"):
        (at / "artifact.json").write_text(json.dumps(
            _damaged(_artifact("own tools"), ("tools", key), 5 if key == "intents" else "x")), "utf-8")
        ran = _check(at, monkeypatch)
        assert ran.code == 1 and f"provenance.tools.{key} is" in ran.err, ran


@pytest.mark.parametrize("text", ["[]", "5", '"word"', "null", '{"card_version": "2"}', "{}",
                                  '{"card_version": 3}', '{"provenance": 5}', "{", ""])
def test_sp15_2_a_file_that_is_no_card(
    text: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copytree(_card(CARDS["built-in"]), at)
    (at / "artifact.json").write_text(text, "utf-8")
    ran = _check(at, monkeypatch)
    assert ran.code == 1 and len(ran.err_lines) == 1, ran


def test_sp15_2_a_damaged_tally(at: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shutil.copytree(_card(CARDS["built-in"]), at)
    tallies = json.loads((at / "tallies.json").read_text("utf-8"))
    arm = next(key for key, value in tallies.items() if isinstance(value, dict))
    for damaged in ({**tallies, arm: 5}, [], {**tallies, arm: {"x": "word"}}):
        (at / "tallies.json").write_text(json.dumps(damaged), "utf-8")
        ran = _check(at, monkeypatch)
        assert ran.code in (1, 4) and "unexpected" not in ran.err, ran


def test_sp15_3_another_number_is_a_card_that_does_not_rebuild(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copytree(_card(CARDS["built-in"]), at)
    (at / "artifact.json").write_text(json.dumps(
        _damaged(_artifact("built-in"), ("bootstrap_seed",), 12345)), "utf-8")
    assert _check(at, monkeypatch).code == 4


@pytest.mark.parametrize("card", list(CARDS))
def test_sp15_4_undamaged_it_passes(
    card: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copytree(_card(CARDS[card]), at)
    assert _check(at, monkeypatch).code == 0
