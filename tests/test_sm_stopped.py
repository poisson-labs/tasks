"""`card --compare OTHER_RUN` with a run that was stopped before it had made every task of its plan.

- **SM9.1**: a run that holds fewer tasks than its plan names is said to: which, how many of how
  many, and that running it again finishes it, whichever run is given first;
- **SM9.2**: with both stopped, both are said to be;
- **SM9.3**: on your own tools the same, and `[own]` settings are named only where they differ;
- **SM9.4**: two runs stopped at the same tasks measured the same tasks, as before.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.cs_support import SENT, UNSENT, with_plan
from tests.fd3_support import needs_uv
from tests.fd4_support import RunFolders, fd4_runs
from tests.fd5_support import World, world
from tests.test_cs_compare import (
    SAME_WAY,
    compare,
    refused,
    with_other_task_ids,
)
from tests.test_o2_run import OwnRun, own_run

__all__ = ["fd4_runs", "own_run", "world"]

NOT_THE_SAME = "did not measure the same tasks"

Make = Callable[..., Path]


@pytest.fixture()
def make(fd4_runs: RunFolders, own_run: OwnRun, world: World) -> Make:
    """A copy of a scenario's run folder, or of the run on your own tools, under a name."""

    def copy(scenario: str, name: str, **changes: Any) -> Path:
        source = own_run.folder if scenario == "own" else fd4_runs[scenario].folder
        return with_plan(source, world.tmp / "runs" / name, **changes)

    return copy


def _cut(folder: Path, arm: str, kept: int) -> None:
    """The folder of a run stopped when `kept` of one level's tasks had been tried.  A file holds the
    attempts in the order they finished, so its first two can be both of one task."""
    path = folder / arm / "traces.jsonl"
    lines = path.read_bytes().splitlines(keepends=True)
    tasks = [json.loads(line)["traces"][0]["task"]["key"] for line in lines]
    held = list(dict.fromkeys(tasks))
    assert len(held) > kept
    path.write_bytes(b"".join(line for line, task in zip(lines, tasks, strict=True)
                              if task in held[:kept]))


@needs_uv
@pytest.mark.parametrize("decoding", [SENT, UNSENT], ids=["the same settings", "others"])
def test_sm9_1_a_stopped_run_is_said_to_hold_fewer_tasks(
    decoding: dict[str, Any], make: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole = make("first_look", "whole", decoding=SENT)
    stopped = make("first_look", "stopped", decoding=decoding)
    _cut(stopped, "depth-d3", 2)
    said = "stopped holds 8 of its plan's 9 tasks; running it again finishes it"
    assert refused(compare(whole, stopped, monkeypatch)) == (
        f"whole and stopped {NOT_THE_SAME}: {said}")
    again = make("first_look", "again/whole", decoding=SENT)
    assert refused(compare(stopped, again, monkeypatch)) == (
        f"stopped and whole {NOT_THE_SAME}: {said}")


@needs_uv
def test_sm9_2_two_stopped_runs_are_both_said_to_be(
    make: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    one, two = make("first_look", "one"), make("first_look", "two")
    _cut(one, "depth-d1", 1)
    _cut(two, "depth-d3", 2)
    assert refused(compare(one, two, monkeypatch)) == (
        f"one and two {NOT_THE_SAME}: one holds 7 of its plan's 9 tasks and two 8 of 9; running "
        "each again finishes it")


@needs_uv
def test_sm9_3_the_own_settings_are_named_only_where_they_differ(
    make: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole, stopped = make("own", "whole"), make("own", "stopped")
    _cut(stopped, sorted(path.parent.name for path in stopped.glob("*/traces.jsonl"))[0], 1)
    assert refused(compare(whole, stopped, monkeypatch)) == (
        f"whole and stopped {NOT_THE_SAME}: stopped holds 5 of its plan's 6 tasks; running it "
        "again finishes it")
    held = json.loads((whole / "plan.json").read_text(encoding="utf-8"))["plan"]["own"]
    first = make("own", "other/first")
    other = make("own", "other/second", own={**held, "name": "another"})
    with_other_task_ids(other)
    assert refused(compare(first, other, monkeypatch)) == (
        f"first and second {NOT_THE_SAME}: their [own] settings differ")
    built_in, turned = make("first_look", "built-in/a"), make("first_look", "built-in/b")
    with_other_task_ids(turned)
    assert refused(compare(built_in, turned, monkeypatch)) == (
        f"a and b {NOT_THE_SAME}: their task ids differ")


@needs_uv
def test_sm9_4_two_runs_stopped_at_the_same_tasks_measured_the_same(
    make: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    one, two = make("first_look", "one"), make("first_look", "two")
    for folder in (one, two):
        _cut(folder, "depth-d3", 2)
    answer = compare(one, two, monkeypatch)
    assert answer.document["verdict"] == "ok", answer
    assert answer.document["sentence"].startswith(f"one and two {SAME_WAY}")
