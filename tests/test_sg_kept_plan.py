"""The plan `tests/ts_support.py` keeps for the whole run, and its tool file.

- **SG.1** the tool file does not go with the first test that asked for the plan: its folder is in
  the run's temporary folder and not in that test's, and it is removed when the run ends.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from tests import ts_support as ts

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
