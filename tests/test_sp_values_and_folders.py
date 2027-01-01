"""An argument whose value no request states, and the folder a tool file is looked for in.

- **SP13**: `init`, `doctor` and the page say of such an argument what the card says, that the value
  an attempt gives there is not compared, and not that any value passes: on an `arguments` level
  that asks for no optional argument, an attempt that sends one fails;
- **SP14**: a settings file and the tool file it names are looked for in one folder, the one the
  system finds, also when the path goes above a linked folder; and any other path is what it was.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from tests import nc_support as nc
from tests import o2_support as o2
from tests.fd5_support import NoStdin, World, invoke, world

__all__ = ["world"]

PROG = "poisson-tasks"
REPO = Path(__file__).resolve().parents[1]
TEXT = {"type": "string", "minLength": 1}
CODE = {"type": "string", "pattern": "^[A-Z]{2}-[0-9]{4}$", "maxLength": 7}
"""Tasks can check a value against it and cannot make one up."""
SET = json.dumps({"tools": [
    o2.read_tool("get_order", {"order_id": TEXT}, ["order_id"]),
    o2.write_tool("send_refund", {"order_id": TEXT, "amount": {"type": "integer", "minimum": 1},
                                  "reason": {"type": "string", "enum": ["late", "broken"]},
                                  "code": CODE}, ["order_id"])]}).encode("utf-8")


def _outcomes(knob: str, level: int) -> set[str]:
    """How attempts are scored that do every task right and send `code` with a value that fits."""
    from poisson_tasks import own
    from poisson_tasks.agent_session import ToolSession

    made = own.read_tools(SET, name="desk").toolset
    toolset = own.apply_effects(made, read=["get_order"], write=["send_refund"])
    (arm,) = [arm for arm in o2.every_arm(toolset)
              if (arm.knob, arm.level, arm.control) == (knob, level, None)]
    out = set()
    for seed in range(1, 5):
        bundle = o2.generator().generate(toolset, arm, seed)
        session = ToolSession(bundle)
        for tool, arguments in bundle.reference_calls:
            more = {"code": "AB-1234"} if tool == "send_refund" else {}
            session.call(tool, {**arguments, **more})
        out.add(str(session.finish("Done.").strict_label))
    return out


def test_sp13_a_value_nobody_asked_for_fails_on_an_arguments_level() -> None:
    assert _outcomes("faults", 0) == {"passed"}
    assert _outcomes("arguments", 2) == {"wrong_state"}


def test_sp13_the_row_and_the_page_say_what_the_card_says(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "tools.json").write_bytes(SET)
    made = invoke(["init", *nc.QUIET, "--own-file", "tools.json", "--own-read", "get_order",
                   "--own-write", "send_refund", "--recipe", "custom", "--knob", "faults",
                   "--levels", "1", "--tasks-per-level", "1"], prog=PROG, monkeypatch=monkeypatch,
                  stdin=NoStdin())
    looked = invoke(["doctor", "--offline"], prog=PROG, monkeypatch=monkeypatch, stdin=NoStdin())
    page = (REPO / "docs" / "own-tools-reference.md").read_text(encoding="utf-8")
    (row,) = [line for line in page.splitlines() if line.startswith("| `not stated` |")]
    for text in (nc.row(made.out, "not stated"), nc.row(looked.out, "not stated"), row):
        assert text is not None and "the value an attempt gives there is not compared" in text, text
        assert "passes" not in text, text


# ---------------------------------------------------------------------------
# one folder for both files
# ---------------------------------------------------------------------------


@pytest.fixture
def beside(world: World, monkeypatch: pytest.MonkeyPatch) -> Path:
    """`pay desk`, a set's folder with a folder in it, and `desk`, a link to that one."""
    folder = world.work / "pay desk"
    (folder / "inside").mkdir(parents=True)
    (world.work / "desk").symlink_to(folder / "inside", target_is_directory=True)
    (folder / "tools.json").write_bytes(nc.PAYDESK.read_bytes())
    monkeypatch.chdir(folder)
    made = invoke(nc.init_argv("--recipe", "custom", "--knob", "faults", "--levels", "1", tasks=1),
                  prog=PROG, monkeypatch=monkeypatch, stdin=NoStdin())
    assert made.code == 0, made
    monkeypatch.chdir(world.work)
    return folder


@pytest.mark.parametrize("whole", [False, True], ids=["relative", "full"])
def test_sp14_both_files_are_looked_for_above_what_the_link_names(
    whole: bool, beside: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "tools.json").write_text("{", encoding="utf-8")  # beside the link: not the one
    given = "desk/../tasks.toml"
    ran = invoke(["generate", "--config", f"{world.work}/{given}" if whole else given],
                 prog=PROG, monkeypatch=monkeypatch, stdin=NoStdin())
    assert ran.code == 0, ran


def test_sp14_a_tool_file_named_above_a_link_is_the_systems_too(
    beside: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = (beside / "tasks.toml").read_text(encoding="utf-8")
    assert 'file = "tools.json"' in text
    (world.work / "tasks.toml").write_text(
        text.replace('file = "tools.json"', 'file = "desk/../tools.json"'), encoding="utf-8")
    ran = invoke(["generate"], prog=PROG, monkeypatch=monkeypatch, stdin=NoStdin())
    assert ran.code == 0, ran


@pytest.mark.parametrize("path", ["tools.json", "./a/../tools.json", "a/b/./c.json", "../x/t.json",
                                  "a/b/../../t.json", "/a/../b//c.json", "/../t.json", "no/../t"])
def test_sp14_with_no_link_on_the_way_the_path_is_what_it_was(
    path: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import config

    here = tmp_path.resolve() / "here"
    (here / "a" / "b").mkdir(parents=True)
    monkeypatch.chdir(here)
    own = config.OwnConfig(file=path)
    for root in (None, here, "a", "../here", os.curdir):
        base = os.path.abspath(os.fspath(root)) if root is not None else os.getcwd()
        assert config.own_file_path(own, root) == os.path.abspath(os.path.join(base, path))


def test_sp14_a_link_to_the_folder_itself_stays_in_the_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import config

    (tmp_path / "kept").mkdir()
    shutil.copy2(nc.PAYDESK, tmp_path / "kept" / "tools.json")
    (tmp_path / "link").symlink_to(tmp_path / "kept", target_is_directory=True)
    monkeypatch.chdir(tmp_path)
    assert config.own_file_path(config.OwnConfig(file="tools.json"), "link") == os.path.join(
        os.getcwd(), "link", "tools.json")
