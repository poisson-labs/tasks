"""Readers of task lines without the verifiers extra, and the run limit read without it, frozen
as tests.

`poisson_tasks.export`, `poisson_tasks.own.export` and `poisson_tasks.taskset` need verifiers and
stay that way.  A program that only reads the task lines `generate` writes uses
`poisson_tasks.task_lines`, which needs no extra; the import error of the three modules says so.

- I3.1: without verifiers, importing each of the three raises `ModuleNotFoundError` with
  `name == "verifiers"`, and its message names `poisson_tasks.task_lines` and exactly the install
  line that works in that environment: `pip install "poisson-tasks[verifiers]"` in a plain
  environment; `uv tool install "poisson-tasks[verifiers]"` beside `mcp` 2 and a distribution
  that requires it; `uv tool install --python 3.13 "poisson-tasks[verifiers]"` on Python 3.14;
  never the `pip` line in the last two;
- I3.2: with verifiers the three import as they did (the existing export tests, rerun);
- I3.3: a missing module other than verifiers under those imports is raised as it was, not
  rewritten into that message;
- I3.4: without verifiers, `bundle_from_data(TaskLine.model_validate(json.loads(line)))` over a
  file `generate` wrote gives the bundle `generate` made, field for field, and
  `own_bundle_from_data(OwnTaskLine...)` likewise on your own tools;
- I3.6: `docs/python.md`'s "Handing tasks to another runner" says a reader of task lines imports
  `poisson_tasks.task_lines`, never `poisson_tasks.export`, and `docs/verifiers-export.md`'s
  sentence on the failed import names `poisson_tasks.task_lines`;
- I11.1: in a fresh interpreter, `from poisson_tasks.task_lines import MAX_MODEL_CALLS` gives 32
  and loads no `verifiers`;
- I11.2: with verifiers, `taskset.MAX_MODEL_CALLS`, `knob_probe.MAX_MODEL_CALLS` and
  `calibration_run.CARD_MAX_MODEL_CALLS` are `task_lines.MAX_MODEL_CALLS`, and `taskset.__all__`
  still lists it;
- I11.3: `MAX_MODEL_CALLS` is assigned a number in one module under `src/poisson_tasks/`,
  `task_lines.py`;
- I11.4: `task_lines.__all__` lists it, and `docs/python.md` names
  `poisson_tasks.task_lines.MAX_MODEL_CALLS`.

The environments are made in this process (`tests/cm_support.py`), so every test but I11.2's
runs on both installs.
"""

from __future__ import annotations

import ast
import dataclasses
import importlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.cm_support import (
    DOCS,
    OWN_ENVIRONMENT_LINE,
    PIP_LINE,
    PYTHON_313_LINE,
    REPO,
    fresh_modules,
    lab_environment,
    no_verifiers,
    plain_environment,
    python_314,
    refused,
    section,
    sentences,
)
from tests.fd5_support import World, invoke, world

__all__ = ["world"]

PROG = "poisson-tasks"
NEEDS_VERIFIERS = ("poisson_tasks.export", "poisson_tasks.own.export", "poisson_tasks.taskset")
FIXTURES = Path(__file__).with_name("fixtures")


# ---------------------------------------------------------------------------
# I3.1, I3.3: the import error
# ---------------------------------------------------------------------------


def _import_error(module: str) -> ModuleNotFoundError:
    with fresh_modules(*NEEDS_VERIFIERS):
        with pytest.raises(ModuleNotFoundError) as raised:
            importlib.import_module(module)
    return raised.value


@pytest.mark.parametrize("module", NEEDS_VERIFIERS)
def test_cm_i3_1_in_a_plain_environment_the_import_error_names_task_lines_and_pip(
    module: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with plain_environment(tmp_path / "site", monkeypatch), no_verifiers():
        error = _import_error(module)
    message = str(error)
    assert error.name == "verifiers", (error.name, message)
    assert "poisson_tasks.task_lines" in message, message
    assert PIP_LINE in message, message


@pytest.mark.parametrize("module", NEEDS_VERIFIERS)
def test_cm_i3_1_beside_mcp_2_the_import_error_names_the_own_environment_line(
    module: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with lab_environment(tmp_path / "site", monkeypatch), no_verifiers():
        error = _import_error(module)
    message = str(error)
    assert error.name == "verifiers", (error.name, message)
    assert "poisson_tasks.task_lines" in message, message
    assert OWN_ENVIRONMENT_LINE in message, message
    assert PIP_LINE not in message, message


@pytest.mark.parametrize("module", NEEDS_VERIFIERS)
def test_cm_i3_1_on_python_3_14_the_import_error_names_a_python_3_13_environment(
    module: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with plain_environment(tmp_path / "site", monkeypatch), no_verifiers():
        with python_314(monkeypatch):
            error = _import_error(module)
    message = str(error)
    assert error.name == "verifiers", (error.name, message)
    assert "poisson_tasks.task_lines" in message, message
    assert PYTHON_313_LINE in message, message
    assert PIP_LINE not in message, message


@pytest.mark.parametrize("module", NEEDS_VERIFIERS)
def test_cm_i3_3_another_missing_module_is_raised_as_it_was(
    module: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With a stand-in `verifiers` importable and `mcp.server.mcpserver` missing, the error is that
    module's own: its name and its message, with nothing about verifiers or task lines."""
    import types

    stand_in = types.ModuleType("verifiers")
    stand_in.v1 = types.ModuleType("verifiers.v1")  # type: ignore[attr-defined]
    with no_verifiers():
        monkeypatch.setitem(sys.modules, "verifiers", stand_in)
        monkeypatch.setitem(sys.modules, "verifiers.v1", stand_in.v1)  # type: ignore[attr-defined]
        with refused("mcp.server.mcpserver"):
            error = _import_error(module)
        monkeypatch.delitem(sys.modules, "verifiers.v1")
        monkeypatch.delitem(sys.modules, "verifiers")
    message = str(error)
    assert error.name == "mcp.server.mcpserver", (error.name, message)
    assert message == "No module named 'mcp.server.mcpserver'", message


# ---------------------------------------------------------------------------
# I3.4: reading a line back without verifiers
# ---------------------------------------------------------------------------


def test_cm_i3_4_a_built_in_line_reads_back_to_the_bundle_generate_made(
    world: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Holds today and guards the route a reader of task lines takes."""
    from poisson_tasks.arms import arm_from_id
    from poisson_tasks.tasks import generate

    with no_verifiers() as blocked:
        ran = invoke(["generate", "--arm", "depth:d1", "--tasks-per-level", "2"],
                     prog=PROG, monkeypatch=monkeypatch)
        assert ran.code == 0, ran
        from poisson_tasks.task_lines import TaskLine, bundle_from_data

        lines = (world.work / "tasks" / "depth-d1.jsonl").read_text(encoding="utf-8").splitlines()
        read = [bundle_from_data(TaskLine.model_validate(json.loads(line))) for line in lines]
    assert blocked.attempts == [], blocked.attempts
    assert len(read) == 2
    for bundle in read:
        made = generate(arm_from_id("depth:d1"), bundle.seed)
        assert dataclasses.asdict(bundle) == dataclasses.asdict(made), bundle.seed
        assert bundle == made


def test_cm_i3_4_an_own_tools_line_reads_back_to_the_bundle_generate_made(
    world: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Holds today and guards it: the acme-support MCP tool list with its two flows, from the
    settings file `init` wrote for it."""
    from poisson_tasks import config, runs

    shutil.copy2(FIXTURES / "cm" / "own" / "tasks.toml", world.work / "tasks.toml")
    shutil.copy2(FIXTURES / "o1" / "acme-mcp-tools-list.json", world.work / "tools.json")
    with no_verifiers() as blocked:
        ran = invoke(["generate"], prog=PROG, monkeypatch=monkeypatch)
        assert ran.code == 0, ran
        from poisson_tasks.task_lines import OwnTaskLine, own_bundle_from_data

        files = sorted((world.work / "tasks").glob("*.jsonl"))
        read = [own_bundle_from_data(OwnTaskLine.model_validate(json.loads(line)))
                for path in files for line in path.read_text(encoding="utf-8").splitlines()]
    assert blocked.attempts == [], blocked.attempts
    assert len(read) == 6
    settings = config.load_config(world.work / "tasks.toml")
    plan = config.resolve_plan(settings, root=world.work)
    made = [bundle for spec in plan.arms for bundle in runs.own_bundles(plan, spec, plan.seeds)]
    assert sorted((b.arm_id, b.seed) for b in read) == sorted((b.arm_id, b.seed) for b in made)
    by_key = {(b.arm_id, b.seed): b for b in made}
    for bundle in read:
        assert bundle == by_key[(bundle.arm_id, bundle.seed)], (bundle.arm_id, bundle.seed)


# ---------------------------------------------------------------------------
# I3.6: the docs name the reader's route
# ---------------------------------------------------------------------------


def test_cm_i3_6_handing_tasks_on_says_a_reader_uses_task_lines_never_export() -> None:
    text = section(DOCS / "python.md", "Handing tasks to another runner")
    said = [s for s in sentences(text)
            if "poisson_tasks.task_lines" in s and "poisson_tasks.export" in s
            and "never" in s.lower()]
    assert said, ("no sentence of the section says a reader of task lines imports "
                  "poisson_tasks.task_lines, never poisson_tasks.export")


def test_cm_i3_6_the_export_page_names_task_lines_where_it_says_the_import_fails() -> None:
    text = (DOCS / "verifiers-export.md").read_text(encoding="utf-8").split("\n\n")
    failing = [s for paragraph in text for s in sentences(paragraph)
               if "importing poisson_tasks.export" in s.lower() and "fails" in s.lower()]
    assert failing, "the page no longer says importing poisson_tasks.export fails without the extra"
    assert all("poisson_tasks.task_lines" in s for s in failing), failing


# ---------------------------------------------------------------------------
# I11: the run limit, read without verifiers
# ---------------------------------------------------------------------------


def test_cm_i11_1_the_run_limit_imports_from_task_lines_without_verifiers() -> None:
    code = ("import sys\n"
            "from poisson_tasks.task_lines import MAX_MODEL_CALLS\n"
            "print(MAX_MODEL_CALLS)\n"
            "print(sorted(m for m in sys.modules if m == 'verifiers' or m.startswith('verifiers.')))\n")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          cwd=REPO, timeout=300, check=False)
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.splitlines() == ["32", "[]"], done.stdout


def test_cm_i11_2_every_name_for_the_run_limit_is_task_lines_value() -> None:
    """Needs the extra: `taskset`, `knob_probe` and `calibration_run` import verifiers."""
    from poisson_tasks import calibration_run, knob_probe, task_lines, taskset

    assert task_lines.MAX_MODEL_CALLS == 32
    assert taskset.MAX_MODEL_CALLS == task_lines.MAX_MODEL_CALLS
    assert knob_probe.MAX_MODEL_CALLS == task_lines.MAX_MODEL_CALLS
    assert calibration_run.CARD_MAX_MODEL_CALLS == task_lines.MAX_MODEL_CALLS
    assert "MAX_MODEL_CALLS" in taskset.__all__


def test_cm_i11_3_the_run_limit_is_written_once_in_the_package() -> None:
    written = []
    for path in sorted((REPO / "src" / "poisson_tasks").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            targets = (node.targets if isinstance(node, ast.Assign)
                       else [node.target] if isinstance(node, ast.AnnAssign) else [])
            value = getattr(node, "value", None)
            if (any(isinstance(t, ast.Name) and t.id == "MAX_MODEL_CALLS" for t in targets)
                    and isinstance(value, ast.Constant) and isinstance(value.value, int)):
                written.append(str(path.relative_to(REPO)))
    assert written == ["src/poisson_tasks/task_lines.py"], written


def test_cm_i11_4_task_lines_lists_the_run_limit_and_the_docs_name_it() -> None:
    from poisson_tasks import task_lines

    assert "MAX_MODEL_CALLS" in task_lines.__all__
    text = section(DOCS / "python.md", "Handing tasks to another runner")
    assert "poisson_tasks.task_lines.MAX_MODEL_CALLS" in text, (
        "the section does not name poisson_tasks.task_lines.MAX_MODEL_CALLS")

