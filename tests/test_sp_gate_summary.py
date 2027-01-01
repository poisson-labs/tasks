"""The job's summary of the page's workflow, "Gate a pull request on GitHub".

- **SP16.1**: when `test` cannot start, the summary holds the error it printed, and the step still
  ends with `test`'s own exit code and its error annotation;
- **SP16.2**: a gate that is met and one that is not have the summary they had, the result alone,
  and what `test` says while it runs still reaches the step's log.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_dw_gate_workflow import EXAMPLE, annotations, gate, script


def _step(folder: Path, agent: str) -> tuple[subprocess.CompletedProcess[str], str]:
    """The step `Test the agent` in a folder as it is, and the job's summary."""
    summary = folder / "summary.md"
    env = {**os.environ, "AGENT": agent, "GITHUB_STEP_SUMMARY": str(summary), "CI": "true",
           "PATH": f"{Path(sys.executable).parent}:{os.environ['PATH']}"}
    done = subprocess.run(["bash", "-e", "-c", script("Test the agent")], cwd=folder, env=env,
                          capture_output=True, text=True, timeout=300, check=False)
    return done, summary.read_text(encoding="utf-8")


@pytest.mark.parametrize(("agent", "code", "said"), [
    (EXAMPLE, 1, "error: "), ("'unclosed", 2, "error: --agent has a quote that is never closed")],
    ids=["no settings file", "a command that cannot be read"])
def test_sp16_1_a_test_that_never_starts_says_why(
    agent: str, code: int, said: str, tmp_path: Path
) -> None:
    done, summary = _step(tmp_path, agent)
    assert done.returncode == code, done.stdout + done.stderr
    lines = summary.splitlines()
    assert lines[0] == lines[-1] == "```" and lines[1].startswith(said), summary
    assert lines[1] in done.stderr.splitlines(), done.stderr
    (one,) = annotations(done)
    assert f"ended with exit {code}" in one


def test_sp16_2_a_gate_that_ran_has_the_summary_it_had(tmp_path: Path) -> None:
    run = script("Test the agent")
    assert run.count(" --jobs 4 ") == 1
    done, summary = gate(tmp_path / "work", EXAMPLE,
                         run.replace(" --jobs 4 ", " --jobs 4 --arm faults:f0 "))
    result = (tmp_path / "work" / "result.txt").read_text(encoding="utf-8")
    assert done.returncode == 0 and summary == f"```\n{result}```\n", summary
    errors = (tmp_path / "work" / "errors.txt").read_text(encoding="utf-8")
    assert done.stderr == errors
