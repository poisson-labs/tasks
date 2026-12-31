"""What is kept for the whole run and must not lie in one test's own folder.

- **SG.1** the tool file does not go with the first test that asked for the plan: its folder is in
  the run's temporary folder and not in that test's, and it is removed when the run ends.
- **SG.1** nor does the Python that uv prepares for the harness, which verifiers remembers, nor the
  folder verifiers writes the harness's programs to.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from tests import ts_support as ts
from tests.fd5_support import world
from tests.helpers import needs_uv
from tests.test_o2_cli import work

__all__ = ["work", "world"]

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture
def no_plan_kept() -> None:
    """The helper's caches as they are at the start of a run."""
    ts._own_plan.cache_clear()
    ts.tasks_of.cache_clear()


@pytest.mark.parametrize("tools", ["lights", "payments", "acme"])
def test_sg_1_the_kept_plan_outlives_the_test_that_asked_first(
    tools: str, no_plan_kept: None, tmp_path: Path
) -> None:
    with pytest.MonkeyPatch.context() as first:
        first.setenv("TMPDIR", str(tmp_path))
        first.setattr(tempfile, "tempdir", None)
        made = ts.tasks_of(tools, "faults:f0", "eval", (1,))
        plan, _ = ts._own_plan(tools)
    # as pytest does to a passing test's folder under `tmp_path_retention_policy = "failed"`
    for left in tmp_path.iterdir():
        shutil.rmtree(left)
    assert Path(plan.own["file"]).is_file(), plan.own["file"]
    assert not Path(plan.own["file"]).is_relative_to(tmp_path.resolve())
    ts.tasks_of.cache_clear()
    again = ts.tasks_of(tools, "faults:f0", "eval", (1,))
    assert [task.task_id for task in again] == [task.task_id for task in made]


def test_sg_1_the_kept_plans_folder_goes_when_the_run_ends(tmp_path: Path) -> None:
    code = ("from tests import ts_support as ts\n"
            "plan, _ = ts._own_plan('acme')\n"
            "print(plan.own['file'])\n")
    done = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True,
                          timeout=120)
    assert done.returncode == 0 and done.stderr == "", done
    file = Path(done.stdout.strip())
    assert file.name == "acme.json" and not file.parent.exists(), file


@needs_uv
@pytest.mark.parametrize("name", ["work", "world"])
def test_sg_1_a_test_with_a_home_of_its_own_keeps_nothing_of_uvs_there(
    name: str, tmp_path: Path, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """verifiers remembers, for the whole process, the Python uv prepared for the harness.  In the
    first test's own home it went with that test, and every later run of the harness failed."""
    monkeypatch.delenv("UV_CACHE_DIR", raising=False)
    request.getfixturevalue(name)
    done = subprocess.run(["uv", "cache", "dir"], capture_output=True, text=True, check=True)
    assert not Path(done.stdout.strip()).is_relative_to(tmp_path), done.stdout


FIRST_IMPORT = """
import sys, types
from pathlib import Path
from tests.fd5_support import world
from tests.test_o2_cli import work

NAME = "verifiers.v1.runtimes.backends.subprocess"


def test_first({name}):
    assert NAME not in sys.modules
    try:
        import verifiers.v1.runtimes.backends.subprocess
    except ImportError:  # without the extra: what the module holds
        cache = Path.home() / ".cache" / "verifiers"
        sys.modules[NAME] = types.SimpleNamespace(
            CACHE_DIR=cache, _UV_INTERPRETERS={{}}, _UV_LOCKS={{}}, _UV_READY=set(),
            _UV_BOOTSTRAP_LOCKS={{}}, SubprocessBackend=type(
                "SubprocessBackend", (), dict(scripts_dir=str(cache / "runtimes" / "scripts"))))
    module = sys.modules[NAME]
    assert module.CACHE_DIR.is_relative_to(Path.home())
    module._UV_INTERPRETERS["a program"] = "its python"
    module._UV_READY.add("a user")


def test_second({name}):
    module = sys.modules[NAME]
    assert module.CACHE_DIR == Path({home!r}) / ".cache" / "verifiers"
    assert module.SubprocessBackend.scripts_dir == str(module.CACHE_DIR / "runtimes" / "scripts")
    assert module._UV_INTERPRETERS == {{}} and module._UV_READY == set()
    module._UV_INTERPRETERS["a program"] = "its python"


def test_third({name}):
    assert sys.modules[NAME]._UV_INTERPRETERS == {{"a program": "its python"}}
"""


@pytest.mark.parametrize("name", ["work", "world"])
def test_sg_1_what_verifiers_keeps_leaves_the_home_of_the_test_that_imported_it(
    name: str, tmp_path: Path
) -> None:
    """In a process of its own, where nothing has imported verifiers; the third test holds that a
    program prepared in the user's home is not prepared again for each test."""
    file = tmp_path / "test_kept.py"
    file.write_text(FIRST_IMPORT.format(name=name, home=str(Path.home())), encoding="utf-8")
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-c", os.devnull,
         "--rootdir", str(tmp_path), "--basetemp", str(tmp_path / "b"), str(file)],
        cwd=REPO, env={**os.environ, "PYTHONPATH": os.pathsep.join(
            [str(REPO), str(REPO / "src")])}, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0 and "3 passed" in done.stdout, done.stdout + done.stderr
