"""Corners beside the frozen `tests/test_pb_*.py` files: what `generate` does with two options that
both choose the tasks, with a price that has no cap and with a plan whose task count is fixed. and
which run folders a settings file with one `knob` and no `levels` takes for its own.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests import pb_support as pb
from tests.fd5_support import Ran, invoke

SIDES = ("own tools", "built-in tasks")


@pytest.fixture()
def at(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def one_knob(folder: Path, side: str) -> Path:
    path = folder / "tasks.toml"
    path.write_text(pb.base_text(folder, own=side == "own tools"), encoding="utf-8")
    return path


def generate(argv: list[str], monkeypatch: pytest.MonkeyPatch) -> Ran:
    return invoke(["generate", *argv], prog=pb.PROG, monkeypatch=monkeypatch)


def refusal(ran: Ran) -> str:
    (line,) = [line for line in ran.err.splitlines() if line.startswith("error: ")]
    return line


@pytest.mark.parametrize("side", SIDES)
def test_a_count_and_a_list_of_seeds_together_are_refused(
    side: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Neither is dropped for the other."""
    one_knob(at, side)
    ran = generate(["--seeds", "404,55", "--tasks-per-level", "3"], monkeypatch)
    assert (ran.code, ran.out) == (2, ""), ran
    assert "--seeds" in refusal(ran) and "--tasks-per-level" in refusal(ran), ran
    assert not (at / "tasks").exists()


@pytest.mark.parametrize("side", SIDES)
def test_a_count_is_used_beside_a_price_with_no_spend_cap(
    side: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No `init` command writes such a file; the cap shapes no task, so the count is used."""
    path = one_knob(at, side)
    text = path.read_text(encoding="utf-8")
    capped = [line for line in text.splitlines() if line.startswith("spend_usd = ")]
    assert len(capped) == 1, text
    path.write_text(text.replace(f"{capped[0]}\n", "tokens = 2000000\n"), encoding="utf-8")
    ran = generate(["--tasks-per-level", "3", "--out", "jobs"], monkeypatch)
    assert ran.code == 0, ran
    assert {name: len(found) for name, found in pb.ids_in(at / "jobs").items()} == {"depth-d1": 3}


def test_a_count_is_refused_where_the_plan_fixes_it(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The published cards' design has sixty tasks per level: another count is not dropped."""
    (at / "tasks.toml").write_text(pb.plain_text(at, "--recipe", "card"), encoding="utf-8")
    ran = generate(["--tasks-per-level", "3"], monkeypatch)
    assert (ran.code, ran.out) == (2, ""), ran
    assert "--tasks-per-level" in refusal(ran), ran
