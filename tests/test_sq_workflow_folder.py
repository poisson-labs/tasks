"""With the settings and the agent in a folder, the page's workflow runs with what the page says to
add."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.sq_support import page, payments_set
from tests.test_dw_gate_workflow import annotations, script
from tests.test_sp_gate_summary import _step


def test_sq2_the_workflow_runs_with_what_the_page_says_to_add(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import tests.test_sp_gate_summary as summary

    told = re.search(r"If the two files are in a folder, add `(--config FOLDER/tasks\.toml)` to "
                     r"the `poisson-tasks test` line, and give the agent's path from the top of "
                     r"the repository, as `python FOLDER/my_agent\.py`\.", page("docs/commands.md"))
    assert told is not None
    desk = payments_set(tmp_path / "repository" / "refund-desk")
    (desk / "my_agent.py").write_text(
        "import sys\nfrom poisson_tasks.agent_example import main\nsys.exit(main())\n",
        encoding="utf-8")
    run = script("Test the agent")
    line = "poisson-tasks test --agent"
    assert run.count(line) == 1 and run.count(" --jobs 4 ") == 1
    added = run.replace(line, f"poisson-tasks test {told[1].replace('FOLDER', 'refund-desk')} "
                              "--agent").replace(" --jobs 4 ", " --jobs 4 --arm landed:l1 ")
    monkeypatch.setattr(summary, "script", lambda name: added)
    done, _ = _step(desk.parent, "python refund-desk/my_agent.py")
    assert done.returncode == 0 and annotations(done) == [], done.stdout + done.stderr
    assert (desk.parent / "results.xml").is_file()
