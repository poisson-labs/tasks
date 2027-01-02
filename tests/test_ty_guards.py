"""What judging own-tools tasks and the agent session leave as they were, frozen as tests.

The tests named as guards passed before that work (commit 2635eb1) and must go on passing.

- **TY0.1** (guard): the two generator hashes and the engine hash are the literals here; every
  task id the tool set shipped with the package gives at the published sixty seeds is unchanged, on
  every arm it reaches, with and without a flow, strict and leaky; the modules the own generator
  hash covers are the fourteen here, and none of them imports a module this work adds;
- **TY0.2**: on an install without verifiers, `verify` on an own-tools task and a whole session
  run, and neither tries to import it;
- **TY0.3**: `--reply`'s help says what it is by default;
- **TY0.4**: without the tokenizer file, `verify` exits 1 and names `doctor --fix --yes`, on an
  own-tools tasks file too (guard); `poisson_tasks.agent_session` still imports, and `load_tasks`
  and `ToolSession` raise `FileNotFoundError`;
- **TY1.5** (guard): `verify` on strict built-in tasks prints, byte for byte, what it printed
  (retrofitted: `tests/ty_support.py` says when the kept output was written again, and why).
  `tests/ty_support.py` says which commands, and how the two recorded files were made.
"""

from __future__ import annotations

import ast
import importlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.cm_support import no_verifiers
from tests.fd5_support import (
    World,
    bare_package,
    base_env,
    error_lines,
    fresh,
    next_commands,
    world,
)
from tests.ty_support import (
    BUILT_IN,
    BUILT_IN_OUTPUT,
    KNOBS,
    PACKAGE,
    PROG,
    TASK_IDS,
    arm_ids,
    built_in_files,
    call,
    generated,
    knob_of,
    task,
    task_id_digests,
)

__all__ = ["bare_package", "world"]

BUILT_IN_HASH = "98cbd21dc912bed4dbde5398748b832aae4711c2096f0092c296eab77b52eac3"
OWN_TOOLS_HASH = "f01bcf327965f6c8c5351cc7c985b9e1bf6cf5caacbeb8fbba2cc06215886032"
ENGINE_HASH = "03ade70a2fb8c7dbd9369fef45f1e3dac9b409b8965cdf79ad372a80a5ab640c"
HASHED = ("poisson_tasks", "poisson_tasks.engine", "poisson_tasks.knobs", "poisson_tasks.own",
          "poisson_tasks.own._readers", "poisson_tasks.own._schema", "poisson_tasks.own._server",
          "poisson_tasks.own._types", "poisson_tasks.own.generator", "poisson_tasks.own.simulator",
          "poisson_tasks.own.verdict", "poisson_tasks.surface", "poisson_tasks.tasks",
          "poisson_tasks.tokenizer")
ADDED = ("agent_session", "agent_server", "agent_report", "agent_example", "own_figures")
"""The modules added for agents: none may be imported by a hashed one."""


# ---------------------------------------------------------------------------
# TY0.1: hashes, task ids and the hashed modules
# ---------------------------------------------------------------------------


def test_ty0_1_the_three_hashes_are_the_frozen_ones() -> None:
    from poisson_tasks import arms, tasks

    built_in = tasks.generate(arms.arm_from_id("depth:d1"), 404)
    assert built_in.generator_hash == BUILT_IN_HASH
    assert built_in.engine_hash == ENGINE_HASH
    assert task("depth:d1").generator_hash == OWN_TOOLS_HASH


def test_ty0_1_every_task_id_of_the_shipped_tool_set_is_unchanged() -> None:
    kept = json.loads(TASK_IDS.read_text(encoding="utf-8"))
    made = task_id_digests()
    assert len(kept) == 146
    assert {arm for arm in made if made[arm] != kept.get(arm)} == set()
    assert set(made) == set(kept)


def test_ty0_1_the_tests_knob_list_is_every_knob_the_set_reaches() -> None:
    assert set(KNOBS) == {knob_of(arm) for arm in arm_ids()} and len(arm_ids()) == 39


def _imported(path: Path, package: str) -> set[str]:
    """Every module a file imports, at any depth of the file, as a dotted name."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = package.split(".")[:len(package.split(".")) - node.level + 1]
                base = ".".join([*parts, *([base] if base else [])])
            found.add(base)
            found |= {f"{base}.{alias.name}" for alias in node.names}
    return found


def test_ty0_1_the_hashed_modules_are_the_fourteen_and_import_nothing_this_work_adds() -> None:
    hashed = importlib.import_module("poisson_tasks.own.generator").HASHED_MODULES
    assert tuple(sorted(hashed)) == tuple(sorted(HASHED))
    added = {f"poisson_tasks.{name}" for name in ADDED}
    for name in HASHED:
        module = importlib.import_module(name)
        path = Path(str(module.__file__))
        package = name if path.name == "__init__.py" else name.rpartition(".")[0]
        assert _imported(path, package) & added == set(), name


# ---------------------------------------------------------------------------
# TY0.2: the plain install is enough
# ---------------------------------------------------------------------------


def test_ty0_2_verify_judges_an_own_tools_task_without_verifiers(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = generated(world, monkeypatch)
    with no_verifiers() as blocked:
        ran = call(["verify", "--tasks", files["depth:d1"], "--self-check"], monkeypatch)
    assert ran.code == 0, ran
    assert blocked.attempts == []


def test_ty0_2_a_session_runs_without_verifiers() -> None:
    bundle = task("depth:d2")
    with no_verifiers() as blocked:
        session = importlib.import_module("poisson_tasks.agent_session").ToolSession(bundle)
        for name, arguments in bundle.reference_calls:
            session.call(name, arguments)
        assert session.finish("Done.").label == "passed"
    assert blocked.attempts == []


# ---------------------------------------------------------------------------
# TY0.3: the new option's help
# ---------------------------------------------------------------------------


def test_ty0_3_the_reply_options_help_states_its_default(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = call(["verify", "--help"], monkeypatch)
    assert ran.code == 0, ran
    found = re.search(r"^  --reply TEXT\b(.*?)(?=^  -|^\S|\Z)", ran.out, re.MULTILINE | re.DOTALL)
    assert found is not None, ran.out
    assert "(default: " in " ".join(found.group(1).split()), found.group(0)


# ---------------------------------------------------------------------------
# TY0.4: without the tokenizer file
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("how", ["--tasks", "--arm"])
def test_ty0_4_verify_without_the_tokenizer_file_names_the_command_that_fetches_it(
    how: str, world: World, monkeypatch: pytest.MonkeyPatch, bare_package: Path
) -> None:
    files = generated(world, monkeypatch)
    named = ["--tasks", files["depth:d1"]] if how == "--tasks" else ["--arm", "depth:d1"]
    ran = fresh(["verify", *named, "--task", "1", "--self-check"], prog=PROG, world=world,
                package_root=bare_package, job={"package_must_be": str(bare_package)})
    assert ran.code == 1, ran
    assert len(error_lines(ran)) == 1 and "tokenizer file" in error_lines(ran)[0], ran
    assert next_commands(ran.err) == [f"{PROG} doctor --fix --yes"], ran


NO_TOKENIZER = """
import json, sys, types
import poisson_tasks.agent_session as agent_session
said = {"file": agent_session.__file__}
row = json.loads(open(sys.argv[1], encoding="utf-8").readline())
task = types.SimpleNamespace(**row)
for name, job in (("load_tasks", lambda: agent_session.load_tasks("tasks.toml")),
                  ("ToolSession", lambda: agent_session.ToolSession(task))):
    try:
        job()
        said[name] = "nothing raised"
    except Exception as raised:
        said[name] = type(raised).__name__
print(json.dumps(said))
"""


def test_ty0_4_the_session_module_imports_without_the_tokenizer_file(
    world: World, monkeypatch: pytest.MonkeyPatch, bare_package: Path
) -> None:
    files = generated(world, monkeypatch)
    done = subprocess.run(
        [sys.executable, "-P", "-c", NO_TOKENIZER, files["depth:d1"]], cwd=world.work,
        env=base_env(world, {"PYTHONPATH": str(bare_package)}), capture_output=True, text=True,
        encoding="utf-8", timeout=120, check=False)
    assert done.returncode == 0, done.stderr
    said: dict[str, Any] = json.loads(done.stdout)
    assert Path(said["file"]).is_relative_to(bare_package), said
    assert said["load_tasks"] == "FileNotFoundError", said
    assert said["ToolSession"] == "FileNotFoundError", said


# ---------------------------------------------------------------------------
# TY1.5: verify on the built-in tasks
# ---------------------------------------------------------------------------


def test_ty1_5_verify_on_strict_built_in_tasks_prints_what_it_printed(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, text in built_in_files().items():
        (world.work / name).write_text(text, encoding="utf-8")
    kept = json.loads(BUILT_IN_OUTPUT.read_text(encoding="utf-8"))
    assert [row["argv"] for row in kept] == BUILT_IN
    for row in kept:
        ran = call(row["argv"], monkeypatch)
        assert (ran.code, ran.out, ran.err) == (row["code"], row["out"], row["err"]), ran


def test_ty1_5_the_kept_commands_cover_each_verdict_and_refusal(world: World) -> None:
    """The control for the test above: what was recorded holds verdicts of every kind."""
    kept = json.loads(BUILT_IN_OUTPUT.read_text(encoding="utf-8"))
    words = {row["out"].split("  ")[0] for row in kept if row["out"] and "--json" not in row["argv"]}
    assert words == {"ok", "passed", "wrong_state", "overshoot", "verifier_error",
                     "malformed_call", "turn_limit"}
    assert {row["code"] for row in kept} == {0, 1, 2, 4}


def test_ty0_1_the_new_files_are_where_the_package_is() -> None:
    """The scan above reads this checkout's package, not an installed one."""
    assert Path(str(importlib.import_module("poisson_tasks").__file__)).parent == PACKAGE
