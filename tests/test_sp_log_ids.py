"""`holdout --check --log`: the task that ran, beside the task a line names.

- **SP12.1**: a line that names a task of a train list and gives the `task_id` of another fails the
  check, exit 4, with its line and, when the settings files can make it, which task ran; the
  episode does not have to be one that was trained on;
- **SP12.2**: ids that are the named tasks' pass, some lines with an id and some without pass too,
  and the row says how many gave one;
- **SP12.3**: a log with no ids passes as it did, and a row says that only names were read;
- **SP12.4**: an id that is not a whole one is refused with its line, exit 1, whatever its type;
- **SP12.5**: a log with ids and no settings files is refused, exit 1: only they can say which task
  a line names;
- **SP12.6**: the built-in tasks are read the same way.
"""

from __future__ import annotations

import functools
import json
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from tests import pb_support as pb
from tests import ts_support as ts
from tests.fd5_support import Ran, World, strict_json, world

__all__ = ["world"]

LISTS = ["--train", "train.toml", "--validation", "validation.toml", "--test", "test.toml"]


def _held(folder: Path, tools: str | None) -> Path:
    """A train list, a validation list and a test list of one arm, and the file of them."""
    dials = {"faults": (1,)} if tools else {"depth": (1,)}
    for name, seeds, split in (("train", range(1, 5), "train"), ("validation", (301,), "train"),
                               ("test", (7, 8), "eval")):
        ts.settings(folder, f"{name}.toml", dials, seeds=seeds, tools=tools,
                    **({"split": split} if split == "train" else {}))
    done = pb.command(["holdout", *LISTS], folder)
    assert done.returncode == 0, done.stdout + done.stderr
    return folder


@pytest.fixture(scope="module")
def payments(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _held(tmp_path_factory.mktemp("ids") / "own", "payments")


@pytest.fixture(scope="module")
def built_in(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _held(tmp_path_factory.mktemp("ids") / "built-in", None)


@functools.cache
def _ids(path: Path) -> dict[int, str]:
    """The task id at each seed of a settings file's one arm, from the generator itself."""
    from poisson_tasks import tasks

    plan = ts.plan_of(path)
    if plan.own is not None:
        made: Sequence[Any] = ts.tasks_of("payments", "faults:f1", plan.arms[0].split,
                                          tuple(plan.seeds))
    else:
        made = [tasks.generate(plan.arms[0], seed) for seed in plan.seeds]
    return {seed: str(bundle.task_id) for seed, bundle in zip(plan.seeds, made, strict=True)}


def _line(seed: int, task_id: Any = None, *, world: str = "payments", arm: str = "faults:f1",
          trained: bool = True, split: str = "train") -> str:
    more = {} if task_id is None else {"task_id": task_id}
    return json.dumps({"world": world, "arm": arm, "split": split, "seed": seed,
                       "trained": trained, **more})


def _read(monkeypatch: pytest.MonkeyPatch, made: Path, world: World, log: Sequence[str],
          *more: str, lists: Sequence[str] = LISTS) -> Ran:
    shutil.copytree(made, world.work, dirs_exist_ok=True)
    (world.work / "log.jsonl").write_text("\n".join(log) + "\n", encoding="utf-8")
    return ts.run(["holdout", "--check", "holdout.json", "--hash",
                   ts.sha(world.work / "holdout.json"), "--log", "log.jsonl", *lists, *more],
                  monkeypatch)


def test_sp12_1_a_test_task_under_a_train_tasks_name_fails(
    payments: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    train, test = _ids(payments / "train.toml"), _ids(payments / "test.toml")
    log = [_line(1, train[1]), _line(2, test[7])]
    ran = _read(monkeypatch, payments, world, log)
    assert (ran.code, ran.word, ran.err) == (4, "failed", ""), ran
    assert "1 line of log.jsonl names one task and gives another's task_id" in ran.first, ran
    assert ts.rows_named(ran.out, "another") == [
        "line 2: it names faults:f1 seed 2 on split train of payments, and its task_id is another "
        "task's, which is faults:f1 seed 7 on split eval of payments"], ran
    held = strict_json(_read(monkeypatch, payments, world, log, "--json").out)
    assert held["verdict"] == "failed"
    counts = held["log"]["task_ids"]
    assert (counts["given"], counts["other_task"], counts["not_made"]) == (2, 1, 0)
    assert [one["line"] for one in counts["reasons"]] == [2]


@pytest.mark.parametrize("trained", [True, False], ids=["trained on", "not trained on"])
def test_sp12_1_an_id_nobody_knows_fails_too(
    trained: bool, payments: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = _read(monkeypatch, payments, world, [_line(1), _line(2, "0" * 64, trained=trained)])
    assert ran.code == 4, ran
    assert ts.rows_named(ran.out, "another") == [
        "line 2: it names faults:f1 seed 2 on split train of payments, and its task_id is another "
        "task's"], ran


def test_sp12_1_many_are_counted_and_five_are_shown(
    payments: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = _read(monkeypatch, payments, world, [_line(1, "0" * 64)] * 8)
    rows = ts.rows_named(ran.out, "another")
    assert ran.code == 4 and "8 lines of log.jsonl name one task" in ran.first, ran
    assert len(rows) == 6 and rows[-1] == "3 more lines in --json", ran


def test_sp12_2_the_right_ids_pass(
    payments: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    train, test = _ids(payments / "train.toml"), _ids(payments / "test.toml")
    whole = [_line(1, train[1]), _line(2, train[2]),
             _line(7, test[7], split="eval", trained=False)]
    ran = _read(monkeypatch, payments, world, whole)
    assert (ran.code, ran.err) == (0, ""), ran
    assert ts.rows_named(ran.out, "task ids") == ["3 of 3 lines give one"], ran
    ran = _read(monkeypatch, payments, world, [whole[0], _line(2), _line(3)])
    assert ran.code == 0, ran
    assert ts.rows_named(ran.out, "task ids") == [
        "1 of 3 lines gives one; of the others only the name was read"], ran


@pytest.mark.parametrize("lists", [LISTS, []], ids=["with the settings files", "without"])
def test_sp12_3_a_log_of_names_alone_passes_and_says_so(
    lists: list[str], payments: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = _read(monkeypatch, payments, world, [_line(1), _line(2)], lists=lists)
    assert (ran.code, ran.err) == (0, ""), ran
    assert ts.rows_named(ran.out, "task ids") == [
        "none in the log, so what each line names was read, and not which task ran"], ran


@pytest.mark.parametrize("task_id", ["", "abc", "0" * 63, "0" * 65, "G" * 64, "0" * 64 + "\n", 5,
                                     True, ["0" * 64], {"id": "0" * 64}, 1.5], ids=repr)
def test_sp12_4_what_is_not_a_whole_id_is_refused(
    task_id: Any, payments: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = _read(monkeypatch, payments, world, [_line(1), _line(2, task_id)])
    assert (ran.code, ran.out) == (1, ""), ran
    assert "line 2" in ran.err and "'task_id'" in ran.err, ran


def test_sp12_4_null_is_refused_too(
    payments: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    line = json.dumps({**json.loads(_line(2)), "task_id": None})
    ran = _read(monkeypatch, payments, world, [_line(1), line])
    assert ran.code == 1 and "line 2" in ran.err and "null" in ran.err, ran


def test_sp12_5_ids_need_the_settings_files(
    payments: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = [_line(1, _ids(payments / "train.toml")[1])]
    ran = _read(monkeypatch, payments, world, log, lists=[])
    assert (ran.code, ran.out) == (1, ""), ran
    assert "--train, --validation and --test" in " ".join(ran.err.split()), ran


def test_sp12_6_the_built_in_tasks_are_read_the_same_way(
    built_in: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    train, test = _ids(built_in / "train.toml"), _ids(built_in / "test.toml")
    named = functools.partial(_line, world="built-in", arm="depth:d1")
    ran = _read(monkeypatch, built_in, world, [named(1, train[1]), named(2, train[2])])
    assert ran.code == 0, ran
    ran = _read(monkeypatch, built_in, world, [named(1, train[1]), named(2, test[7])])
    assert ran.code == 4, ran
    assert ts.rows_named(ran.out, "another") == [
        "line 2: it names depth:d1 seed 2 on split train of built-in, and its task_id is another "
        "task's"], ran
    # which one ran is said where a line of the log names it: they are slow to make otherwise
    ran = _read(monkeypatch, built_in, world, [named(1, train[1]), named(2, train[1])])
    (said,) = ts.rows_named(ran.out, "another")
    assert ran.code == 4 and "which is depth:d1 seed 1 on split train of built-in" in said, ran


def test_sp12_7_the_pages_say_what_is_read() -> None:
    page = (ts.REPO / "docs" / "training.md").read_text(encoding="utf-8")
    assert "| `task_id` |" in page


@pytest.mark.parametrize("strict_first", [True, False], ids=["train strict", "train leaky"])
def test_sp12_7_each_seed_is_read_with_the_settings_of_its_own_list(
    strict_first: bool, world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A train list and a validation list of one arm on one split can differ in strictness, which
    an arm's name does not say.  A line is held to the list its seed is in."""
    from poisson_tasks import tasks

    train, other = ("strict", "leaky") if strict_first else ("leaky", "strict")
    made = tmp_path / "mixed"
    made.mkdir()
    ts.settings(made, "train.toml", {"depth": (1,)}, seeds=(1, 2), split="train", strictness=train)
    ts.settings(made, "validation.toml", {"depth": (1,)}, seeds=(301,), split="train",
                strictness=other)
    ts.settings(made, "test.toml", {"depth": (1,)}, seeds=(7,))
    done = pb.command(["holdout", *LISTS], made)
    assert done.returncode == 0, done.stdout + done.stderr
    right = _ids(made / "train.toml")[1]
    wrong = str(tasks.generate(ts.plan_of(made / "validation.toml").arms[0], 1).task_id)
    checked = _ids(made / "validation.toml")[301]
    world_name = json.loads((made / "holdout.json").read_text("utf-8"))["train"][0]["world"]
    named = {"world": world_name, "arm": "depth:d1"}
    assert right != wrong
    honest = _read(monkeypatch, made, world,
                   [_line(1, right, **named), _line(301, checked, trained=False, **named)])
    assert (honest.code, honest.err) == (0, ""), honest
    ran = _read(monkeypatch, made, world, [_line(1, wrong, **named)])
    assert ran.code == 4 and len(ts.rows_named(ran.out, "another")) == 1, ran
