"""What `init` says and writes on your own tools: when it says what a set is not offered, the name
it asks for, and the comments of the file it writes.

- **SM5.1**: at the questions, what the set is not offered is said once every tool is known to read
  or to write, and is what the answers make it; with nothing to ask it is said as it was;
- **SM5.2**: the name is asked for after the file.  Enter takes the tool file's, and the folder's
  where the file's says nothing of the tools; a name typed is written, and `--own-name` is the
  answer Enter gives;
- **SM5.3**: with `--yes` nothing is asked and the name is what it was, so no task id moves;
- **SM5.4**: each value a comment of the file offers is one the file takes;
- **SM5.5**: a file on the built-in tasks is as it was.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

from tests import nc_support as nc
from tests.fd5_support import Answers, Ran, World, invoke, world
from tests.ty_support import PROG

__all__ = ["world"]

NAMED = "What are these tools called?"
MODEL = ("--model", "gpt-6-luna", "--no-fetch", "--no-check-key", "--no-price")
QUESTION = re.compile(r"^(\d+)\. (.+)$")


def _asked(folder: Path, monkeypatch: pytest.MonkeyPatch, answers: list[str], *more: str,
           file: str = "tools.json") -> Ran:
    """`init`'s dialogue on the tool file, from the question after the file."""
    folder.mkdir(exist_ok=True)
    (folder / file).write_bytes(nc.PAYDESK.read_bytes())
    monkeypatch.chdir(folder)
    ran = invoke(["init", *MODEL, "--force", "--own-file", file, *more], prog=PROG,
                 monkeypatch=monkeypatch, stdin=Answers(answers))
    assert ran.code == 0, ran
    return ran


def _own(folder: Path) -> dict[str, Any]:
    held = tomllib.loads((folder / "tasks.toml").read_text(encoding="utf-8"))["own"]
    assert isinstance(held, dict)
    return held


def _from_name(ran: Ran) -> list[str]:
    lines = ran.err_lines
    return lines[next(i for i, line in enumerate(lines) if NAMED in line):]


def _before(monkeypatch: pytest.MonkeyPatch, folder: Path, file: str = "tools.json") -> int:
    """How many questions come before the name's, by the number it has."""
    ran = _asked(folder, monkeypatch, [], file=file)
    found = QUESTION.match(_from_name(ran)[0])
    assert found is not None and found.group(2).startswith(NAMED), ran
    return int(found.group(1)) - 1


def test_sm5_1_what_is_not_offered_is_said_after_the_last_question_on_a_tool(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    skip = [""] * _before(monkeypatch, world.work)
    ran = _asked(world.work, monkeypatch, [*skip, "paydesk", "r", "r", "w", "w"])
    asked = [found.start() for found in re.finditer(r"does it read, or write\?", ran.err)]
    notes = [found.start() for found in re.finditer(r"(?<= )note: .* not offered ", ran.err)]
    counts, measured = ran.err.index("   4 tools: "), ran.err.index("What do you want to measure")
    assert len(asked) == 4 and len(notes) == 3, ran
    assert counts < asked[0] and asked[-1] < notes[0] and notes[-1] < measured, ran
    said = [ran.err[at:].splitlines()[0] for at in notes]
    declared = invoke(nc.init_argv("--force"), prog=PROG, monkeypatch=monkeypatch)
    assert [line.strip() for line in declared.err_lines
            if "not offered" in line] == said, "the same as when the tools are declared"


def test_sm5_1_with_no_tool_to_ask_about_the_notes_follow_the_file(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "tools.json").write_bytes(nc.PAYDESK.read_bytes())
    lines = invoke(nc.init_argv(), prog=PROG, monkeypatch=monkeypatch).err_lines
    assert [line.strip().split(" ")[0] for line in lines] == ["4", "file:", "note:", "note:",
                                                              "note:"], lines


@pytest.mark.parametrize(("folder", "file", "typed", "given", "asked", "written"), [
    ("paydesk-app", "tools.json", "", (), "paydesk-app", "paydesk-app"),
    ("paydesk-app", "tools.mcp.json", "", (), "paydesk-app", "paydesk-app"),
    ("work-2", "paydesk.json", "", (), "paydesk", None),
    ("paydesk-app", "tools.json", "the paydesk", (), "paydesk-app", "the paydesk"),
    ("paydesk-app", "tools.json", "tools", (), "paydesk-app", None),
    ("paydesk-app", "tools.json", "", ("--own-name", "accounts"), "accounts", "accounts"),
    ("paydesk-app", "tools.json", "   ", (), "paydesk-app", "paydesk-app"),
])
def test_sm5_2_the_name_is_asked_for(
    folder: str, file: str, typed: str, given: tuple[str, ...], asked: str, written: str | None,
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    where = world.work / folder
    skip = [""] * _before(monkeypatch, where, file)
    ran = _asked(where, monkeypatch, [*skip, typed], *given, file=file)
    head = "\n".join(_from_name(ran)[:4])
    assert f"[{asked}]" in head, head
    assert _own(where).get("name") == written
    name = written or Path(file).stem
    shown = invoke(["generate", "--show", "--task", "1"], prog=PROG, monkeypatch=monkeypatch)
    assert f"You work with the tools of {name}" in shown.out, shown


def test_sm5_3_with_yes_the_name_is_the_files(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "tools.json").write_bytes(nc.PAYDESK.read_bytes())
    ran = invoke(["init", *nc.QUIET, "--own-file", "tools.json"], prog=PROG,
                 monkeypatch=monkeypatch)
    assert ran.code == 0 and NAMED not in ran.err, ran
    assert "name" not in _own(world.work)


# ---------------------------------------------------------------------------
# the comments of the file
# ---------------------------------------------------------------------------


def _takes(path: Path, old: str, new: str, plan: bool = True) -> None:
    """The settings file with one line changed is read, and makes a plan."""
    from poisson_tasks import config

    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, (old, text)
    other = path.with_name("other.toml")
    other.write_text(text.replace(old, new), encoding="utf-8")
    made = config.load_config(other)
    if plan:
        config.resolve_plan(made, root=other.parent)


def _line(path: Path, start: str) -> str:
    (found,) = [line for line in path.read_text(encoding="utf-8").splitlines()
                if line.startswith(start)]
    return found


def test_sm5_4_every_value_a_comment_offers_is_taken(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import config

    (world.work / "tools.json").write_bytes(nc.with_min_length(*nc.IDS))
    made = invoke(nc.init_argv(*nc.FLOW), prog=PROG, monkeypatch=monkeypatch)
    assert made.code == 0, made
    path = world.work / "tasks.toml"
    preset = _line(path, "preset = ")
    offered = [word.strip() for word in preset.split("#", 1)[1].split("|")]
    assert "error-recovery" in offered and "custom" in offered and "card" not in offered
    for name in offered:
        if name != "custom":
            _takes(path, preset, f'preset = "{name}"', plan=False)
    with pytest.raises(config.ConfigError):
        _takes(path, preset, 'preset = "card"', plan=False)
    version = _line(path, "# generator_version = ")
    _takes(path, version, version.removeprefix("# "))


def test_sm5_5_the_file_on_the_built_in_tasks_is_as_it_was(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = invoke(["init", *nc.QUIET], prog=PROG, monkeypatch=monkeypatch)
    assert made.code == 0, made
    path = world.work / "tasks.toml"
    assert _line(path, "preset = ").split("#", 1)[1].split("|")[-2:] == [" card ", " custom"]
    version = _line(path, "# generator_version = ")
    assert version.startswith('# generator_version = "4"  ')
    _takes(path, version, version.removeprefix("# "))
    knob = _line(path, "# knob = ")
    for name in re.findall(r"[a-z]+", knob.split("#", 2)[2].split("(")[0]):
        _takes(path, _line(path, "preset = "), f'preset = "custom"\nknob = "{name}"\n'
               f'levels = {[1, 3] if name == "depth" else [4, 14] if name == "distractor" else [1]}')
