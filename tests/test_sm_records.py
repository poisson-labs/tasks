"""How many records `verify` says an attempt changed.

- **SM2.1**: on a built-in task `verify` counts the records that changed, not their fields: one
  call that changes three fields of one record is one;
- **SM2.2**: three right calls on one record are one, a call on another makes two, and a call that
  is refused makes none;
- **SM2.3**: on your own tools each write that was taken makes one record, the same one twice too.
"""

from __future__ import annotations

import json
import re
from typing import Any

import pytest

from tests import ty_support as ty
from tests.fd5_support import World, world

__all__ = ["world"]


def _built_in(calls: list[tuple[str, dict[str, Any]]], world: World,
              monkeypatch: pytest.MonkeyPatch) -> tuple[int, str]:
    """`records_changed` for the calls on a built-in task, and the printed row."""
    (world.work / "turns.json").write_text(
        json.dumps(ty.turn_rows(calls, "Done.")), encoding="utf-8")
    argv = ["verify", "--arm", "depth:d3", "--task", "2", "--transcript", "turns.json"]
    _, held = ty.document(argv, monkeypatch)
    printed = ty.call(argv, monkeypatch).out
    found = re.search(r"tool calls \d+ · (records changed \d+)$", printed, re.M)
    assert found is not None, printed
    assert found.group(1) == f"records changed {held['records_changed']}"
    return int(held["records_changed"]), printed


def _bundle() -> Any:
    from poisson_tasks import arms, tasks

    return tasks.generate(arms.arm_from_id("depth:d3"), ty.seed_list()[1])


def _attempts() -> dict[str, list[tuple[str, dict[str, Any]]]]:
    """The right answer to the task, its first call alone, and the wrong answers it ships with."""
    bundle = _bundle()
    named = {"right": bundle.reference_calls, "first": bundle.reference_calls[:1], "none": (),
             **bundle.negative_controls}
    return {name: [(tool, dict(arguments)) for tool, arguments in calls]
            for name, calls in named.items() if not name.endswith("clause_2")}


@pytest.fixture
def built_in(world: World, monkeypatch: pytest.MonkeyPatch) -> World:
    made = ty.call(["init", "--yes", "--no-fetch", "--no-check-key", "--no-price"], monkeypatch)
    assert made.code == 0, made
    return world


def test_sm2_1_three_fields_of_one_record_are_one_record(
    built_in: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import transcripts

    assert _built_in(_attempts()["first"], built_in, monkeypatch)[0] == 1
    read = transcripts.read_transcript((built_in.work / "turns.json").read_text(encoding="utf-8"))
    fields = transcripts.verdict_of(_bundle(), read, turn_limit_hit=False).mutations
    assert len(fields) == 3, fields
    assert len({(ledger, record) for ledger, record, _field in fields}) == 1


@pytest.mark.parametrize(("name", "calls", "records"), [
    ("none", 0, 0), ("malformed_call_clause_4", 1, 0), ("right", 3, 1), ("overshoot", 4, 1),
    ("collateral_mutation", 4, 2),
])
def test_sm2_2_only_another_record_is_another_one(
    name: str, calls: int, records: int, built_in: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = _attempts()[name]
    assert len(made) == calls
    assert _built_in(made, built_in, monkeypatch)[0] == records


def test_sm2_3_on_your_own_tools_each_write_taken_makes_a_record(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ty.generated(world, monkeypatch)
    bundle = ty.task("depth:d1")
    for name, count in (("reference", 1), ("no calls, a reply", 0), ("an extra write", 2),
                        ("one made twice", 2), ("a broken call, then the goal", 1)):
        calls, reply, limit = ty.attempts(bundle)[name]
        (world.work / "one.json").write_text(
            json.dumps(ty.envelope(calls, "Done." if reply else None, limit)), encoding="utf-8")
        _, held = ty.document(["verify", "--tasks", "tasks/depth-d1.jsonl", "--task", "1",
                               "--transcript", "one.json"], monkeypatch)
        assert held["records_changed"] == count, name
