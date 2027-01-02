"""`test` says it when an agent fails its jobs by one more change, the same each time.

- **SQ5.1**: no attempt passed and most ended `collateral_mutation` by a call of one tool that the
  jobs did not ask for: a note names the tool, the count and the option that leaves it out;
- **SQ5.2**: with that option, and where an attempt passed or the changes are not of one tool,
  there is no note.
"""

from __future__ import annotations

import sys
from pathlib import Path

from tests.sq_support import tasks
from tests.test_sq_ticket import TICKET, _desk

AGENT = """\
import os
from poisson_tasks import agent_example as example

job = example._task(os.environ["POISSON_TASKS_CONFIG"], os.environ["POISSON_TASKS_TASK"])
server = example._Client(os.environ["POISSON_TASKS_MCP_URL"])
server.open()
for name, arguments in job.reference_calls:
    server.call(name, arguments)
if NEVER not in os.environ["POISSON_TASKS_TASK"]:
    server.call("record_ticket", {"order_id": "A-3317", "note": "done"})
print("Done.")
"""
"""Makes every call the job asks for, and then records a ticket, on either `mcp`."""


def _rows(count: int, *tools: str, kind: str = "not asked") -> list[object]:
    from poisson_tasks.own_figures import Attempt

    return [Attempt("faults:f0", {}, False, extras=tuple((tool, kind) for tool in tools))
            for _ in range(count)]


def test_sq5_1_the_tool_most_of_them_change_is_the_one_said() -> None:
    from poisson_tasks.own_figures import one_more_change

    assert one_more_change([*_rows(3, TICKET), *_rows(2)]) == (TICKET, 3)
    assert one_more_change([*_rows(2, TICKET), *_rows(2)]) is None
    assert one_more_change([*_rows(2, TICKET), *_rows(2, "send_note")]) is None
    asked = _rows(2, TICKET, kind="other value")
    assert one_more_change([*_rows(1, TICKET, TICKET), *asked]) == (TICKET, 3)
    assert one_more_change(asked) is None, "used only where the job asks for it"
    assert one_more_change([]) is None


def _note(folder: Path, never: str = "no such task") -> tuple[str, str]:
    """The sentence `test` ends with and its note on the ticket, empty when there is none."""
    (folder / "agent.py").write_text(f"NEVER = {never!r}\n{AGENT}", encoding="utf-8")
    ran = tasks(folder, "test", "--agent", f"{sys.executable} agent.py", "--tasks-per-level", "2",
                "--jobs", "4")
    assert ran.returncode in (0, 4), ran.stderr
    notes = [line for line in ran.stdout.splitlines() if line.split()[:1] == ["note"]
             and TICKET in line]
    assert len(notes) < 2
    (said,) = [line for line in ran.stdout.splitlines() if line.startswith(("ok  ", "failed  "))]
    return said, " ".join("".join(notes).split())


def test_sq5_1_the_screen_names_the_tool_and_the_option(tmp_path: Path) -> None:
    _desk(tmp_path / "desk")
    first, note = _note(tmp_path / "desk")
    assert first.startswith("failed  0 of 4 attempts passed"), first
    assert note == (
        f"note 4 of 4 attempts ended collateral_mutation with a {TICKET} call the job did not ask "
        "for; if your agent always makes that call, init with --own-read "
        f"{TICKET} leaves it out of the judging")


def test_sq5_2_with_the_option_or_where_an_attempt_passed_there_is_none(tmp_path: Path) -> None:
    _desk(tmp_path / "read", TICKET)
    first, note = _note(tmp_path / "read")
    assert first.startswith("ok  4 of 4") and note == "", (first, note)
    _desk(tmp_path / "some")
    first, note = _note(tmp_path / "some", never="faults:f0 task 1 ")
    assert first.startswith("failed  1 of 4") and note == "", (first, note)
