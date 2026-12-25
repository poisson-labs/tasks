"""`doctor` on a settings file that asks your tool file for something it does not have.

`doctor` said `ok` to a level the tools do not reach, and `generate`, `test` and `run` then refused
the file.

- **SD.1** a dial or a level the set does not reach, with `knob` and with `[measure.dials]`, a
  recipe the set is not offered and an intent for a tool the file does not have: the `config` line is
  `not ok` and holds the line `generate` refuses the file with, whole, and `doctor` is `not ready`,
  exit 4.  The lines about the tool file stay, since they say which dials do reach a level.
- **SD.2** the control: the same file with levels the set reaches is ready.
- **SD.3** what is wrong with the tool file itself is said once, on the `tools` line, as before.
- **SD.4** `docs/commands.md` says so.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from tests import pb_support as pb
from tests.fd5_support import Ran, World, error_lines, invoke, world, write_config

__all__ = ["world"]

ASKED: dict[str, tuple[list[str], str]] = {
    "a level": (["--recipe", "custom", "--knob", "landed", "--levels", "0,2"], ""),
    "a dial": (["--recipe", "custom", "--knob", "block", "--levels", "8"], ""),
    "a dial that needs a flow": (["--recipe", "custom", "--knob", "depth", "--levels", "1"], ""),
    "a level of a table": (["--recipe", "custom", "--dial", "faults=0,1", "--dial", "landed=0,2"],
                           ""),
    "a dial of a table": (["--recipe", "custom", "--dial", "faults=0,1", "--dial", "block=8"], ""),
    "a recipe": (["--recipe", "first-look"], ""),
    "an intent": (["--recipe", "custom", "--knob", "landed", "--levels", "0,1",
                   "--own-intent", "no_such_tool=do it"], "no_such_tool"),
}


def run(argv: Sequence[str], monkeypatch: pytest.MonkeyPatch) -> Ran:
    return invoke(argv, prog=pb.PROG, monkeypatch=monkeypatch)


def row(ran: Ran, label: str) -> str:
    (line,) = [line for line in ran.lines if line.startswith(f"  {label} ")]
    return " ".join(line.split()).removeprefix(f"{label} ")


def settings(world: World, flags: Sequence[str]) -> None:
    """A settings file on the payments tools, for a model that needs no key."""
    (world.work / "tools.json").write_bytes(pb.tool_file())
    write_config(world.work / "tasks.toml",
                 ["--provider", "ollama", "--own-file", "tools.json", *flags])


@pytest.mark.parametrize("asked", list(ASKED))
def test_sd_1_doctor_gives_the_line_generate_refuses_the_file_with(
    asked: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    flags, named = ASKED[asked]
    settings(world, flags)
    (refusal,) = error_lines(run(["generate"], monkeypatch))
    assert named in refusal
    ran = run(["doctor", "--offline"], monkeypatch)
    assert (ran.code, ran.word) == (4, "not ready"), ran
    assert "the config line says why" in ran.first, ran
    assert row(ran, "config") == f"not ok {refusal.removeprefix('error: ')}", ran
    assert row(ran, "tools").startswith("ok 7 tools"), ran
    assert "landed" in row(ran, "knobs"), ran
    held = json.loads(run(["doctor", "--offline", "--json"], monkeypatch).out)
    assert held["ready"] is False
    assert held["checks"]["config"] == {"status": "bad", "text": refusal.removeprefix("error: ")}


@pytest.mark.parametrize("flags", [
    ["--knob", "landed", "--levels", "0,1"], ["--dial", "faults=0,1", "--dial", "landed=0,1"],
], ids=["a knob", "a table"])
def test_sd_2_levels_the_set_reaches_are_ok(
    flags: list[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings(world, ["--recipe", "custom", *flags])
    ran = run(["doctor", "--offline"], monkeypatch)
    assert row(ran, "config").startswith("ok tasks.toml: "), ran


def test_sd_3_a_tool_file_that_cannot_be_read_is_said_once(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings(world, ["--recipe", "custom", "--knob", "landed", "--levels", "0,2"])
    (world.work / "tools.json").unlink()
    ran = run(["doctor", "--offline"], monkeypatch)
    assert ran.code == 4, ran
    assert row(ran, "config").startswith("ok "), ran
    assert "cannot be read" in row(ran, "tools"), ran


def test_sd_4_the_page_says_it() -> None:
    page = (Path(pb.REPO) / "docs" / "commands.md").read_text(encoding="utf-8")
    section = page[page.index("\n## doctor\n"):]
    assert any("`config`" in line and "does not reach" in line and "`not ok`" in line
               for line in section.splitlines()), section[:3000]
