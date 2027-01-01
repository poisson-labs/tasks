"""The way out for an agent that also writes a ticket, and each thing the page says it gives up."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from tests.sq_support import flat, page, section, tasks


TICKET = "record_ticket"
OTHERS = ("get_order", "search_orders", "list_channels")


def _desk(folder: Path, *reads: str, dial: str = "faults=0,1",
          others: bool = True) -> Any:
    """The own-tools page's tools and a tool that records a ticket, set up as its page does."""
    from poisson_tasks.agent_session import load_tasks

    found = re.search(r"cat > tools\.json <<'EOF'\n(.*?)\nEOF", page("docs/own-tools.md"),
                      re.DOTALL)
    assert found is not None
    tools = json.loads(found[1])
    an_id = {"type": "string", "minLength": 6, "maxLength": 6}
    tools.append({"type": "function", "function": {
        "name": TICKET, "description": "Record a ticket about an order.",
        "parameters": {"type": "object",
                       "required": ["order_id", "note"] if others else ["order_id"],
                       "properties": {"order_id": an_id, "note": {"type": "string"}}}}})
    folder.mkdir()
    (folder / "tools.json").write_text(json.dumps(tools), encoding="utf-8")
    made = tasks(folder, "init", "--yes", "--no-check-key", "--own-file", "tools.json",
                  "--recipe", "custom", "--dial", dial,
                  *(word for name in (*(OTHERS if others else ()), *reads)
                    for word in ("--own-read", name)))
    assert made.returncode == 0, made.stderr
    return load_tasks(folder / "tasks.toml")


def _outcomes(tasks: Any, *tickets: str) -> set[str]:
    """How a right attempt at each job ends when it also records a ticket for each of `tickets`."""
    from poisson_tasks.agent_session import ToolSession

    ended = set()
    for task in tasks:
        session = ToolSession(task)
        for name, arguments in task.reference_calls:
            session.call(name, arguments)
        for order in tickets:
            session.call(TICKET, {"order_id": order, "note": "done"})
        ended.add(session.finish("Done.").label)
    return ended


def test_sq5_declared_as_a_read_the_ticket_counts_for_nothing(tmp_path: Path) -> None:
    told = flat(section(page("docs/own-tools-reference.md"),
                          "### An agent that also writes a ticket or a log"))
    assert f"give `--own-read {TICKET}` to `init`" in told
    for words in ("One with a wrong value, two of them or none at all passes too",
                  "No job asks for a ticket", "The jobs are new ones"):
        assert words in told, words
    assert "(own-tools-reference.md#an-agent-that-also-writes-a-ticket-or-a-log)" in page(
        "docs/own-tools.md")

    before = _desk(tmp_path / "before")
    after = _desk(tmp_path / "after", TICKET)
    assert _outcomes(before, "A-3317") == {"collateral_mutation"}
    for tickets in (("A-3317",), ("wrong!",), ("A-3317", "A-3317"), ()):
        assert _outcomes(after, *tickets) == {"passed"}, tickets
    assert any(TICKET in dict(task.reference_calls) for task in before)
    assert not any(TICKET in dict(task.reference_calls) for task in after)
    assert not {task.task_id for task in before} & {task.task_id for task in after}


def test_sq5_the_dials_to_leave_out_are_the_ones_that_use_it_as_a_lookup(tmp_path: Path) -> None:
    told = flat(page("docs/own-tools-reference.md"))
    assert "**On `baddata`, `lagged` and `spread` a job can use the tool as a lookup**" in told
    example = "The order_id is in this read's answer: Record a ticket about an order"
    assert f'as in "{example}". Leave those dials out.' in told
    for dial in ("baddata=0,2", "spread=1,2"):
        tasks = _desk(tmp_path / dial[:6], TICKET, dial=dial)
        assert any("Record a ticket about an order" in task.request for task in tasks), dial
        if dial.startswith("baddata"):
            assert any(example in task.request for task in tasks)
    # the read a lagged job checks with can be this one: here it is the set's only read, and its
    # note may be left out
    tasks = _desk(tmp_path / "lagged", TICKET, dial="lagged=0,1", others=False)
    assert all("Then check it took: Record a ticket about an order" in task.request
               for task in tasks)
