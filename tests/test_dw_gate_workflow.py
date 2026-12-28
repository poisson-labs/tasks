"""The workflow in `docs/commands.md` that gates a pull request runs, and shows what the page says.

The page gives a whole GitHub Actions workflow to copy. Its two scripts are read from the page and
run under bash as GitHub runs them (`bash -e`), on the payments set, with nothing of theirs
changed but the install line's `pip`, which stands aside for the package under test:

- the example agent is green: exit 0, no error annotation, and the result in the job's summary;
- the example agent that repeats a refund is red with the gate's own exit code, 4, and its one
  error annotation is the page's: how many passed, what the gate needs, and the level that failed;
- an agent that does not run at all is red with `test`'s own code, 3, and an annotation that says
  where to look;
- the JUnit file is there each time, and the step that keeps it runs after a red gate;
- its actions are the ones the repository's own workflows pin.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
SET = REPO / "sets" / "payments-back-office"
EXAMPLE = "python -m poisson_tasks.agent_example"
ANNOTATION = "::error title=Agent gate::"


def section() -> str:
    page = (REPO / "docs" / "commands.md").read_text(encoding="utf-8")
    start = page.index("### Gate a pull request on GitHub\n")
    return page[start:page.index("\n## ", start)]


def steps() -> list[dict[str, Any]]:
    (text,) = re.findall(r"^```yaml\n(.*?)^```$", section(), re.DOTALL | re.MULTILINE)
    workflow = yaml.safe_load(text)
    assert workflow["permissions"] == {"contents": "read"}
    (job,) = workflow["jobs"].values()
    return list(job["steps"])


def script(name: str) -> str:
    (step,) = [step for step in steps() if step.get("name") == name]
    return str(step["run"])


def shown(first: str) -> list[str]:
    """The lines of the page's one text block that starts with `first`."""
    (block,) = [block for block in re.findall(r"^```text\n(.*?)^```$", section(),
                                              re.DOTALL | re.MULTILINE) if block.startswith(first)]
    return str(block).splitlines()


def gate(folder: Path, agent: str, run: str | None = None
         ) -> tuple[subprocess.CompletedProcess[str], str]:
    """The step `Test the agent` on a copy of the payments set, and the job's summary."""
    folder.mkdir(exist_ok=True)
    for name in ("tools.json", "tasks.toml"):
        shutil.copy2(SET / name, folder / name)
    summary = folder / "summary.md"
    env = {**os.environ, "AGENT": agent, "GITHUB_STEP_SUMMARY": str(summary), "CI": "true",
           "PATH": f"{Path(sys.executable).parent}:{os.environ['PATH']}"}
    done = subprocess.run(["bash", "-e", "-c", run or script("Test the agent")], cwd=folder,
                          env=env, capture_output=True, text=True, timeout=900, check=False)
    assert (folder / "results.xml").is_file(), done.stdout + done.stderr
    return done, summary.read_text(encoding="utf-8")


def annotations(done: subprocess.CompletedProcess[str]) -> list[str]:
    return [line for line in done.stdout.splitlines() if line.startswith("::")]


def test_dw_the_gate_is_green_for_an_agent_that_passes(tmp_path: Path) -> None:
    done, summary = gate(tmp_path / "work", EXAMPLE)
    assert done.returncode == 0, done.stdout + done.stderr
    assert annotations(done) == []
    assert "\nok  110 of 110 attempts passed on payments-back-office" in summary
    assert summary.startswith("```\nplan  ") and summary.endswith("\n```\n")


def test_dw_the_gate_is_red_and_says_which_level_failed(tmp_path: Path) -> None:
    done, summary = gate(tmp_path / "work", f"{EXAMPLE} --blind-retry")
    assert done.returncode == 4, done.stdout + done.stderr
    assert annotations(done) == shown(ANNOTATION)
    lines = summary.splitlines()
    wanted = [line for line in shown("failed  ") if line != "..."]
    at = [lines.index(line) for line in wanted if line != "  what the agent did"]
    assert at == sorted(at) and len(wanted) > 5, wanted


def test_dw_below_the_share_that_passed_the_level_that_always_fails_is_green(
    tmp_path: Path,
) -> None:
    """What the page says of `--require 0.9` for the same agent."""
    assert "With `--require 0.9` or lower that agent is green" in section()
    run = script("Test the agent")
    assert run.count(" --jobs 4 ") == 1
    done, summary = gate(tmp_path / "work", f"{EXAMPLE} --blind-retry",
                         run.replace(" --jobs 4 ", " --jobs 4 --require 0.9 "))
    assert done.returncode == 0, done.stdout + done.stderr
    assert annotations(done) == []
    assert "\n  landed:l1    0 of 10 passed" in summary


def test_dw_an_agent_that_does_not_run_is_red_with_its_own_code(tmp_path: Path) -> None:
    done, _ = gate(tmp_path / "work", "false")
    assert done.returncode == 3, done.stdout + done.stderr
    assert annotations(done) == [
        f"{ANNOTATION}poisson-tasks test ended with exit 3, and this step's log says why"]


def test_dw_the_install_step_runs(tmp_path: Path) -> None:
    """`pip` stands aside: the package under test is the one installed here."""
    stand_in = tmp_path / "bin"
    stand_in.mkdir()
    (stand_in / "pip").write_text('#!/bin/sh\necho "$@" >> "$PIP_LOG"\n', encoding="utf-8")
    (stand_in / "pip").chmod(0o755)
    env = {**os.environ, "PIP_LOG": str(tmp_path / "pip.log"),
           "PATH": f"{stand_in}:{Path(sys.executable).parent}:{os.environ['PATH']}"}
    done = subprocess.run(["bash", "-e", "-c", script("Install")], cwd=tmp_path, env=env,
                          capture_output=True, text=True, timeout=300, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (tmp_path / "pip.log").read_text(encoding="utf-8") == "install poisson-tasks\n"
    assert "o200k_base" in done.stdout


def test_dw_the_junit_file_is_kept_after_a_red_gate() -> None:
    names = [step.get("name") for step in steps()]
    keep = steps()[names.index("Keep the JUnit file")]
    assert names.index("Keep the JUnit file") > names.index("Test the agent")
    assert keep["if"] == "always()"
    assert keep["with"]["path"] == "results.xml"
    assert "--junit results.xml" in script("Test the agent")


@pytest.mark.parametrize("action", ["checkout", "setup-python", "upload-artifact"])
def test_dw_its_actions_are_the_ones_this_repository_pins(action: str) -> None:
    pin = re.compile(rf"uses: (actions/{action}@[0-9a-f]{{40}}  # v[0-9.]+)")
    ours = {found for path in sorted((REPO / ".github" / "workflows").glob("*.yml"))
            for found in pin.findall(path.read_text(encoding="utf-8"))}
    assert set(pin.findall(section())) == ours and len(ours) == 1, ours
