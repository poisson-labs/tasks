"""What the guided session takes from a report of `test`.

- **SN2.1**: a report whose `gate.met` is not true, false or null is left out, as one that cannot be
  read is, and the reports beside it are not;
- **SN2.2**: each of the three it can be is read as itself.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from poisson_tasks import folder


def _report(root: Path, name: str, met: Any) -> None:
    where = root / "test-runs" / name
    where.mkdir(parents=True)
    (where / "report.json").write_text(json.dumps({"agent": "python my_agent.py", "gate": {
        "met": met, "passed": 3, "total": 4}}), encoding="utf-8")


@pytest.mark.parametrize("met", ["no", "false", "", 0, 1, 1.0, [], {}, [True]], ids=repr)
def test_sn2_1_a_gate_that_is_neither_met_nor_not_is_left_out(met: Any, tmp_path: Path) -> None:
    _report(tmp_path, "desk-1", False)
    _report(tmp_path, "desk-2", met)
    assert [test.name for test in folder._tests(tmp_path)] == ["desk-1"]


@pytest.mark.parametrize("met", [True, False, None])
def test_sn2_2_each_of_the_three_is_read_as_itself(met: bool | None, tmp_path: Path) -> None:
    _report(tmp_path, "desk-1", met)
    (test,) = folder._tests(tmp_path)
    assert test.met is met and (test.passed, test.total) == (3, 4)
