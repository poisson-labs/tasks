"""`doctor` on a settings file for your own tools when the tokenizer file is not there, or is not the
right one.

`doctor` ended in an unexpected failure, where its `tokenizer` line should have said what to run: its
lines about the dials load the task generator, which reads the tokenizer file when it is imported.

- **SG.3** `doctor` is `not ready`, exit 4, and names the command that fetches the file, as it does
  on the built-in tasks.  What it says of the tool file itself stays, and one line says that the rest
  comes once the tokenizer file is there.  The same under `--json`, and after a fetch that failed.
- **SG.3** what is wrong with the tool file is still said.
- **SG.3** the control: with the file there, `doctor` says all of it and is ready.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from tests import pb_support as pb
from tests.fd5_support import (
    Ran,
    World,
    bare_package,
    error_lines,
    fresh,
    next_commands,
    package_copy,
    strict_json,
    tokenizer_file,
    world,
    write_config,
)

__all__ = ["bare_package", "world"]

FETCH = f"{pb.PROG} doctor --fix --yes"
LATER = ("not looked at yet: which knobs this set reaches, and whether the settings ask for one it "
         "does not, come once the tokenizer file is there")
WITHOUT = ["python", "package", "tokenizer", "config", "key", "tools", "file", "knobs", "agent",
           "model"]
"""Retrofitted 2026-12-31: the last two say whether your agent can be tested and a model run."""


@pytest.fixture(scope="module", params=["missing", "wrong digest"])
def package(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory,
            bare_package: Path) -> tuple[str, Path]:
    if request.param == "missing":
        return "missing", bare_package
    root = package_copy(tmp_path_factory.mktemp("wrong-digest"))
    held = root / "poisson_tasks" / "data" / tokenizer_file().name
    held.write_bytes(b"not the tokenizer's file\n")
    return "wrong digest", root


def settings(world: World, tools: bytes | None = None) -> None:
    (world.work / "tools.json").write_bytes(pb.tool_file())
    write_config(world.work / "tasks.toml",
                 ["--provider", "ollama", "--own-file", "tools.json", "--recipe", "custom",
                  "--knob", "landed", "--levels", "0,1"])
    if tools is not None:
        (world.work / "tools.json").write_bytes(tools)


def rows(ran: Ran) -> dict[str, str]:
    """Each line of the answer by its label, in order."""
    found = [line.split(None, 1) for line in ran.lines if line.startswith("  ")]
    return {label: " ".join(words.split()) for label, words in found}


def doctor(world: World, package: Path, *more: str) -> Ran:
    return fresh(["doctor", "--offline", *more], prog=pb.PROG, world=world, package_root=package,
                 job={"package_must_be": str(package)})


def test_sg_3_doctor_says_what_to_fetch_and_what_comes_later(
    package: tuple[str, Path], world: World
) -> None:
    state, root = package
    settings(world)
    ran = doctor(world, root)
    assert ran.code == 4 and error_lines(ran) == [], ran
    said = rows(ran)
    assert [label for label in said if label not in ("harness", "platform")] == WITHOUT, ran
    assert said["tokenizer"].startswith("not ok "), ran
    assert FETCH in said["tokenizer"] and FETCH in next_commands(ran.out), ran
    assert "the tokenizer line says why" in ran.out.splitlines()[0], ran
    assert said["tools"].startswith("ok 7 tools: "), ran
    assert said["file"].startswith("ok file: "), ran
    assert said["knobs"] == f"note {LATER}", ran
    assert ("missing" in said["tokenizer"]) is (state == "missing"), ran


def test_sg_3_json_says_the_same(package: tuple[str, Path], world: World) -> None:
    settings(world)
    ran = doctor(world, package[1], "--json")
    assert ran.code == 4, ran
    document = strict_json(ran.out)
    assert document["verdict"] == "not ready" and document["ready"] is False
    checks = document["checks"]
    assert checks["tokenizer"]["status"] == "bad"
    assert checks["knobs"] == {"status": "note", "text": LATER}
    assert document["tools"]["readable"] is True
    assert document["tools"]["digest"] == hashlib.sha256(pb.tool_file()).hexdigest()
    assert "knobs" not in document["tools"], document["tools"]


def test_sg_3_a_tool_file_that_is_wrong_is_still_said(bare_package: Path, world: World) -> None:
    settings(world, tools=b"{}")
    ran = doctor(world, bare_package)
    assert ran.code == 4 and error_lines(ran) == [], ran
    said = rows(ran)
    assert said["tools"].startswith("not ok tools.json is refused: "), ran
    assert "knobs" not in said, ran


def test_sg_3_the_last_run_on_the_tool_file_is_still_said(
    bare_package: Path, world: World
) -> None:
    settings(world)
    folder = world.work / "runs" / "earlier"
    folder.mkdir(parents=True)
    (folder / "plan.json").write_text(json.dumps({"plan": {"own": {
        "name": "tools", "file": "tools.json", "file_digest": "0" * 64}}}), encoding="utf-8")
    ran = doctor(world, bare_package)
    assert "ran on another version of this tool file" in rows(ran)["run"], ran


def test_sg_3_with_the_file_there_doctor_says_all_of_it(
    tmp_path_factory: pytest.TempPathFactory, world: World
) -> None:
    root = package_copy(tmp_path_factory.mktemp("whole"), cards=True, tokenizer=True)
    settings(world)
    ran = doctor(world, root)
    said = rows(ran)
    assert said["tokenizer"].startswith("ok present"), ran
    assert "reach a level on this set" in said["knobs"], ran
    assert {"faults", "landed"} <= set(said), ran
    assert LATER not in " ".join(ran.out.split()), ran
