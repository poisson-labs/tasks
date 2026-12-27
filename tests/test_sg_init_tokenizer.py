"""`init` on your own tools when the tokenizer file is not there.

`init` ended in an unexpected failure: what it says of a tool set, and the recipe it takes for it,
load the task generator, which reads the tokenizer file when it is imported.

- **SG.4** `init` on your own tools without the file is refused in one line, exit 1, with the command
  that fetches it, as every other command is; nothing is written and no server is started.  The same
  with `--json`, and in the guided setup once your own tools are chosen.
- **SG.4** when the fetch was tried and failed, a note says why.
- **SG.4** the control: on the built-in tasks `init` still writes its file without the tokenizer.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from tests import pb_support as pb
from tests.fd5_support import (
    INTERRUPT,
    Answers,
    World,
    bare_package,
    error_lines,
    fresh,
    invoke,
    next_commands,
    package_copy,
    patch_everywhere,
    strict_json,
    tree,
    world,
)

__all__ = ["bare_package", "world"]

FETCH = f"{pb.PROG} doctor --fix --yes"
OWN = ["--provider", "ollama", "--own-file", "tools.json"]
SERVER = ["--provider", "ollama", "--mcp-command", "touch started"]


@pytest.mark.parametrize("flags", [OWN, [*OWN, "--recipe", "custom", "--knob", "landed"], SERVER],
                         ids=["the file", "a recipe", "a server"])
@pytest.mark.parametrize("look", ["--plain", "--json"])
def test_sg_4_init_on_your_own_tools_says_what_to_fetch(
    look: str, flags: list[str], world: World, bare_package: Path
) -> None:
    (world.work / "tools.json").write_bytes(pb.tool_file())
    before = tree(world.work)
    ran = fresh(["init", look, "--yes", "--no-fetch", *flags], prog=pb.PROG, world=world,
                package_root=bare_package, job={"package_must_be": str(bare_package)})
    assert ran.code == 1, ran
    (line,) = error_lines(ran)
    assert line.startswith("error: the tokenizer file is not in this environment"), ran
    assert next_commands(ran.err) == [FETCH], ran
    assert tree(world.work) == before
    if look == "--json":
        document = strict_json(ran.out)
        assert document["schema"] == "poisson-tasks.init/1"
        assert document["verdict"] == "refused" and FETCH in document["next"], document
    else:
        assert ran.out == "", ran


def test_sg_4_a_fetch_that_failed_is_said(
    world: World, tmp_path_factory: pytest.TempPathFactory
) -> None:
    root = package_copy(tmp_path_factory.mktemp("no-network"))
    (world.work / "tools.json").write_bytes(pb.tool_file())
    before = tree(world.work)
    # the child refuses every connection off this machine
    ran = fresh(["init", "--yes", *OWN], prog=pb.PROG, world=world, package_root=root,
                job={"package_must_be": str(root)})
    assert ran.code == 1 and len(error_lines(ran)) == 1, ran
    notes = [" ".join(line.split()) for line in ran.err.splitlines() if "note: " in line]
    assert any(line.startswith("note: the tokenizer file could not be fetched (") for line in notes
               ), ran
    assert tree(world.work) == before


def test_sg_4_the_guided_setup_says_so_once_your_own_tools_are_chosen(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import providers

    held = dataclasses.replace(providers.environment_report(), tokenizer="missing")
    patch_everywhere(monkeypatch, "poisson_tasks.providers", "environment_report", lambda: held)
    before = tree(world.work)
    answers = Answers(["n", "2", INTERRUPT])  # do not fetch it; your own tools
    # not held to the shared look: no terminal echoes Enter here, so `error:` follows the question
    ran = invoke(["init"], prog=pb.PROG, monkeypatch=monkeypatch, stdin=answers, check=False)
    assert ran.code == 1 and ran.err.count("error: the tokenizer file is not in ") == 1, ran
    assert next_commands(ran.err) == [FETCH], ran
    assert answers.reads == 2, "it went on asking"
    assert tree(world.work) == before


def test_sg_4_on_the_built_in_tasks_init_still_writes_its_file(
    world: World, bare_package: Path
) -> None:
    ran = fresh(["init", "--yes", "--no-fetch", "--provider", "ollama"], prog=pb.PROG, world=world,
                package_root=bare_package)
    assert ran.code == 0 and (world.work / "tasks.toml").is_file(), ran
    assert "not fetched, so the plan's estimate cannot be shown" in " ".join(ran.out.split()), ran
