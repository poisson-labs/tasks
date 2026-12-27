"""`generate` and `test` on a settings file with a price and only a token cap.

With your own tools, `--arm` and `--knob` were refused on such a file, though a cap says nothing about
which tasks are made and neither command calls a model.

- **SG.5** each option that shapes the tasks gives, on such a file, the tasks it gives on the same
  file with a dollar cap, from `generate`, `generate --show` and `test`.
- **SG.5** the settings file itself is left as it was, and `doctor --show-command`, which prints the
  `init` command that writes the file, still says that none does.
"""

from __future__ import annotations

import re
import shutil
from collections.abc import Sequence
from pathlib import Path

import pytest

from tests import pb_support as pb
from tests.fd5_support import Ran, World, error_lines, invoke, world

__all__ = ["world"]

TOKENS_ONLY, DOLLARS = "a token cap", "a dollar cap"
SHAPES: dict[str, list[str]] = {
    "--arm": ["--arm", "landed:l1"],
    "--arm --strictness": ["--arm", "landed:l1", "--strictness", "leaky"],
    "--knob": ["--knob", "faults"],
    "--knob --levels": ["--knob", "faults", "--levels", "0,2"],
    "--seeds": ["--seeds", "5,8"],
    "nothing": [],
}


@pytest.fixture
def folders(world: World) -> dict[str, Path]:
    """The shipped set twice: its settings file has a price, once with each kind of cap."""
    made = {}
    for name in (TOKENS_ONLY, DOLLARS):
        folder = world.work / name.replace(" ", "-")
        folder.mkdir()
        shutil.copy(pb.SET / "tools.json", folder / "tools.json")
        text = (pb.SET / "tasks.toml").read_text(encoding="utf-8")
        assert "[model.price]" in text
        text, count = re.subn(r"(?m)^#? ?spend_usd = .*\n(#? ?tokens = .*\n)?",
                              "tokens = 100000\n" if name == TOKENS_ONLY else "spend_usd = 5.0\n",
                              text)
        assert count == 1, text
        (folder / "tasks.toml").write_text(text, encoding="utf-8")
        made[name] = folder
    return made


def at(folder: Path, argv: Sequence[str], monkeypatch: pytest.MonkeyPatch) -> Ran:
    monkeypatch.chdir(folder)
    return invoke(argv, prog=pb.PROG, monkeypatch=monkeypatch)


def both(folders: dict[str, Path], argv: Sequence[str], monkeypatch: pytest.MonkeyPatch
         ) -> tuple[Ran, Ran]:
    return at(folders[TOKENS_ONLY], argv, monkeypatch), at(folders[DOLLARS], argv, monkeypatch)


@pytest.mark.parametrize("shape", list(SHAPES))
def test_sg_5_generate_makes_the_tasks_it_makes_with_a_dollar_cap(
    shape: str, folders: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    before = (folders[TOKENS_ONLY] / "tasks.toml").read_bytes()
    printed, expected = both(folders, ["generate", *SHAPES[shape], "--print"], monkeypatch)
    assert printed.code == 0 and error_lines(printed) == [], printed
    assert printed.out == expected.out != ""
    shown, expected = both(folders, ["generate", *SHAPES[shape], "--show"], monkeypatch)
    assert shown.code == 0 and shown.out == expected.out, shown
    assert (folders[TOKENS_ONLY] / "tasks.toml").read_bytes() == before


@pytest.mark.parametrize("shape", ["--arm", "--seeds", "nothing"])
def test_sg_5_test_plans_the_tasks_it_plans_with_a_dollar_cap(
    shape: str, folders: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    planned, expected = both(
        folders, ["test", "--agent", "true", *SHAPES[shape], "--dry-run"], monkeypatch)
    assert planned.code == 0 and error_lines(planned) == [], planned
    assert planned.out == expected.out, planned


def test_sg_5_no_init_command_writes_the_file_all_the_same(
    folders: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = at(folders[TOKENS_ONLY], ["doctor", "--show-command"], monkeypatch)
    assert ran.code == 1, ran
    assert "no init command writes this file" in error_lines(ran)[0], ran
