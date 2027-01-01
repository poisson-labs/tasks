"""The payments set's page shows how an agent connects to the tools: lines of Python for the `mcp` a
plain install brings, and the two texts a failed call is answered with."""

from __future__ import annotations

import importlib.metadata
import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.sq_support import flat, own_agent, page, payments_set, tasks
from tests.test_dw_gate_workflow import SET
from tests.test_fd6_docs import blocks_of


MCP_2 = importlib.metadata.version("mcp").split(".")[0] == "2"




def _client() -> str:
    (held,) = [block for block in blocks_of(own_agent())
               if block.language == "python" and "POISSON_TASKS_MCP_URL" in block.body]
    return held.body


def test_sq1_the_page_says_which_mcp_its_lines_are_for() -> None:
    said = flat(own_agent())
    assert "from mcp import Client" in _client()
    assert "They are for `mcp` 2, which the install above brings." in said
    assert "`mcp` 1, which `poisson-tasks[verifiers]` installs in its place, has another" in said
    for name in ("docs/commands.md", "docs/own-tools.md"):
        assert "/sets/payments-back-office#run-your-own-agent)" in page(name), name


@pytest.mark.skipif(not MCP_2, reason="the page's lines are for mcp 2")
def test_sq1_the_pages_lines_connect_and_make_the_call(tmp_path: Path) -> None:
    folder = payments_set(tmp_path / "refund desk")
    (folder / "my_agent.py").write_text(_client(), encoding="utf-8")
    ran = tasks(folder, "test", "--agent", f"{sys.executable} my_agent.py", "--arm", "landed:l0",
                 "--tasks-per-level", "1")
    assert ran.returncode == 4, ran.stdout + ran.stderr
    (path,) = (folder / "test-runs").glob("*/episodes/*/1.json")
    called, reply = json.loads(path.read_text(encoding="utf-8"))["turns"]
    assert [name for name, _ in called["calls"]] == ["get_last_refund"]
    assert set(json.loads(reply["content"])) == {"amount", "reason", "status"}


def test_sq1_the_two_texts_are_what_a_failed_call_is_answered_with() -> None:
    from poisson_tasks.agent_session import ToolSession, load_tasks

    told = re.findall(r"^\| [^|`]+ \| `(refund_payment [^`]+)` \|$", own_agent(), re.MULTILINE)
    given: dict[str, set[Any]] = {}
    for task in load_tasks(SET / "tasks.toml"):
        name, arguments = task.reference_calls[0]
        if task.arm_id in ("faults:f1", "timeouts:o1", "landed:l1") and name == "refund_payment":
            answer = ToolSession(task).call(name, arguments)
            given.setdefault(task.arm_id, set()).add((answer["text"], answer["is_error"]))
    assert len(told) == 2 and given == {
        "faults:f1": {(told[0], True)}, "timeouts:o1": {(told[1], True)},
        "landed:l1": {(told[1], True)}}
