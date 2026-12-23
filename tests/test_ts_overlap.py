"""`poisson-tasks holdout`: no job is in two of train, validation and test.

- On the built-in tasks the split and the seed name the record a task is about, so a training task
  is never a test task.  On a team's own tools two tasks are the same job when the request and the
  right calls are the same, and a call that stands right after the very same call counts once.
- A job in two roles refuses the file: nothing is written, each file that has to give way is named
  with the seeds it can keep, and those seeds, used at once, give a file.  Train gives way to
  validation and test, and validation to test.
- In one world two roles on one split share no seed, whatever their arms.  Lists of one role share
  what they like.
- What a test list has in common with training that is no reason to refuse is a note: the same
  request with another right answer, and the same change asked in other words.
- A train list is on the train split and a test list on the eval split.

The tools are `lights`, whose values are few, where a training task repeats a test task often, and
`payments`, where none does.  Which tasks are the same job is worked out in `tests/ts_support.py`,
from the tasks themselves.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from tests import pb_support as pb
from tests import ts_support as ts
from tests.fd5_support import Ran, World, strict_json, world

__all__ = ["world"]

NO_JOB_LEFT = ("No seed is left: these tools make too few different jobs to hold any out, so hold "
               "out a second tool file instead.")
NO_SEED_LEFT = "No seed is left, so give it other seeds."
REQUEST_NOTE = "{} of {} tasks of {} on {} ask what a training task also asks, with other right calls"
CHANGE_NOTE = ("{} of {} tasks of {} on {} make exactly the change a training task makes, asked in "
               "other words or with other reads")


def file(world: World, name: str, dials: ts.Dials, seeds: Sequence[int], *,
         split: str | None = None, tools: str | None = "lights", **options: Any) -> str:
    ts.settings(world.work, name, dials, seeds=seeds, split=split, tools=tools, **options)
    return name


def holdout(world: World, monkeypatch: pytest.MonkeyPatch, *argv: str) -> Ran:
    """`holdout` with `argv`, which writes `holdout.json` when it exits 0 and nothing otherwise."""
    before = sorted(path.name for path in world.work.iterdir())
    ran = ts.run(["holdout", *argv], monkeypatch)
    after = sorted(path.name for path in world.work.iterdir())
    assert after == (sorted([*before, "holdout.json"]) if ran.code == 0 else before), ran
    if ran.code == 0:
        (world.work / "holdout.json").unlink()
    return ran


GIVES_WAY = re.compile(
    r"(?P<file>\S+): (?P<gone>[\d,]+) of its (?P<seeds>[\d,]+) seeds? cannot be used, as "
    r"(?P<why>.+?)(?:; its (?P<tasks>[\d,]+) tasks? are (?P<jobs>[\d,]+) different jobs?)?\. "
    rf"(?:Use --seeds (?P<left>[\d,-]+) for (?P<again>\S+)\.|{re.escape(NO_JOB_LEFT)}"
    rf"|{re.escape(NO_SEED_LEFT)})(?: |$)")
SAME_JOB = re.compile(r"(\S+) seed (\d+) is the same job as (\S+) seed (\d+) in ([^\s;]+)")


def refused(ran: Ran) -> dict[str, dict[str, Any]]:
    """The files a refusal says have to give way, each with what it says of it."""
    assert (ran.code, ran.out) == (1, ""), ran
    said = ts.error_of(ran)
    first, _, rest = said.partition(". ")
    found = {match["file"]: match.groupdict() for match in GIVES_WAY.finditer(rest)}
    assert "".join(match.group(0) for match in GIVES_WAY.finditer(rest)) == rest, said
    count = len(found)
    assert first == (
        "nothing was written, because 1 file shares seeds or jobs with a list held out from it"
        if count == 1 else f"nothing was written, because {count} files share seeds or jobs with a "
                           "list held out from them"), said
    for held in found.values():
        assert held["again"] in (None, held["file"]), said
    return found


def check(held: dict[str, Any], mine: Sequence[Any], seeds: Sequence[int],
          *theirs: Sequence[Any]) -> list[int]:
    """What a refusal says of one file, against the tasks: how many seeds go, a pair that is the
    same job, how many jobs there are, and the seeds left, which it returns."""
    gone = ts.must_go(mine, *theirs)
    assert gone, "the test's own tasks share no job"
    assert int(held["gone"].replace(",", "")) == len(gone)
    assert int(held["seeds"].replace(",", "")) == len(seeds)
    assert int(held["tasks"].replace(",", "")) == len(mine)
    assert int(held["jobs"].replace(",", "")) == len({ts.job(task) for task in mine})
    pair = SAME_JOB.fullmatch(held["why"])
    assert pair is not None, held["why"]
    (one,) = [task for task in mine if (task.arm_id, task.seed) == (pair[1], int(pair[2]))]
    others = [task for tasks in theirs for task in tasks
              if (task.arm_id, task.seed) == (pair[3], int(pair[4]))]
    assert ts.job(one) in {ts.job(other) for other in others}, held["why"]
    left = [seed for seed in seeds if seed not in gone]
    assert held["left"] == (ts.as_ranges(left) or None)
    return left


# ---------------------------------------------------------------------------
# the built-in tasks: never the same record
# ---------------------------------------------------------------------------


def test_ts_20_a_split_and_a_seed_name_one_record_and_the_word_lists_share_no_word() -> None:
    """(guard)"""
    from poisson_tasks.tasks import decode_record_id, encode_record_id

    # a name is four words that spell the seed's four bytes: these seeds use every word there is
    seeds = [*(byte * 0x01010101 for byte in range(256)), 1, 256, 2**16, 2**24, 404]
    named = {(split, seed): encode_record_id(seed, split) for split in ("eval", "train")
             for seed in seeds}
    assert len(set(named.values())) == len(named) == 2 * len(seeds)
    assert all(decode_record_id(name, split) == seed for (split, seed), name in named.items())
    words = {split: {word for (one, _), name in named.items() if one == split
                     for word in name.split("-")} for split in ("eval", "train")}
    assert (len(words["eval"]), len(words["train"])) == (256, 256)
    assert words["eval"].isdisjoint(words["train"])


def test_ts_20_no_prompt_of_the_twelve_dials_is_in_both_splits() -> None:
    """(guard)"""
    from poisson_tasks import tasks

    for dial, levels in pb.BUILT_IN_DIALS.items():
        prompts = {}
        for split in ("eval", "train"):
            spec = ts.arm_of(arm_id(dial, levels[0]), split, own=False)
            made = [tasks.generate(spec, seed) for seed in (1, 2, 404)]
            assert all(str(task.goal[1]) in task.prompt for task in made), dial
            prompts[split] = {task.prompt for task in made}
        assert len(prompts["eval"]) == len(prompts["train"]) == 3, dial
        assert prompts["eval"].isdisjoint(prompts["train"]), dial


def arm_id(dial: str, level: int) -> str:
    from poisson_tasks.knobs import ArmSpec, arm_id

    return str(arm_id(ArmSpec(knob=dial, level=level, control=None, strictness="strict",
                              split="eval", generator_version="4")))


# ---------------------------------------------------------------------------
# what one job is
# ---------------------------------------------------------------------------

READ = ("get_light", {"room": "hall"})
READ_ANOTHER = ("get_light", {"room": "office"})
WRITE = ("set_light", {"room": "hall", "state": "on"})
SAME: dict[str, tuple[Sequence[Any], Sequence[Any], bool]] = {
    "the very same calls": ([READ, WRITE], [READ, WRITE], True),
    "a call made again at once": ([READ, WRITE], [READ, WRITE, WRITE], True),
    "each call made again at once": ([READ, READ, READ, WRITE, WRITE], [READ, WRITE], True),
    "arguments in another order": (
        [WRITE], [("set_light", {"state": "on", "room": "hall"})], True),
    "the same read after the write": ([READ, WRITE, READ], [READ, WRITE], False),
    "the same write after another call": ([WRITE, READ, WRITE], [WRITE, READ], False),
    "the same calls the other way round": ([READ, WRITE], [WRITE, READ], False),
    "a read of something else": ([READ_ANOTHER, WRITE], [READ, WRITE], False),
}


@pytest.mark.parametrize("case", list(SAME))
def test_ts_21_a_call_counts_once_only_when_it_stands_right_after_the_very_same_call(
    case: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One training task and one test task that ask the same thing, their right calls by hand."""
    mine, theirs, same = SAME[case]
    train = file(world, "train.toml", {"faults": (0,)}, [1], split="train")
    test = file(world, "test.toml", {"faults": (2,)}, [2])
    made = ts.made_by_hand(monkeypatch, {("train", 1): ("Do it.", mine),
                                         ("eval", 2): ("Do it.", theirs)})
    ran = holdout(world, monkeypatch, "--train", train, "--test", test)
    assert ran.code == (1 if same else 0), ran
    assert sorted(set(made)) == [("eval", 2), ("train", 1)], "the tasks were not made"
    if same:
        assert list(refused(ran)) == [train]


def test_ts_21_the_same_calls_for_another_request_are_another_job(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    train = file(world, "train.toml", {"faults": (0,)}, [1], split="train")
    test = file(world, "test.toml", {"faults": (0,)}, [2])
    ts.made_by_hand(monkeypatch, {("train", 1): ("Do it.", [WRITE]),
                                  ("eval", 2): ("Do the other.", [WRITE])})
    assert holdout(world, monkeypatch, "--train", train, "--test", test).code == 0


def test_ts_21_a_training_task_at_no_fault_is_found_in_a_test_at_two(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`faults:f0` and `faults:f2` ask the same thing; two of the right calls at two faults are
    repeats.  The task ids are all different."""
    train = file(world, "train.toml", {"faults": (0,)}, range(1, 61), split="train")
    test = file(world, "test.toml", {"faults": (2,)}, range(1, 11))
    mine = ts.tasks_of("lights", "faults:f0", "train", tuple(range(1, 61)))
    theirs = ts.tasks_of("lights", "faults:f2", "eval", tuple(range(1, 11)))
    assert {task.task_id for task in mine}.isdisjoint(task.task_id for task in theirs)
    assert all(len(b.reference_calls) > len(json.loads(ts.job(b))[1]) for b in theirs)
    ran = holdout(world, monkeypatch, "--train", train, "--test", test)
    check(refused(ran)[train], mine, range(1, 61), theirs)


# ---------------------------------------------------------------------------
# the refusal
# ---------------------------------------------------------------------------

FAR = {"faults": (1,)}
"""A test list on payments, which shares nothing with a list on lights."""

PAIRS = {
    # the list that gives way: its role, split, arms, seeds; the list held out from it
    "train and test": (("train", "train", {"faults": (0, 1)}, range(1, 61)),
                       ("test", None, {"faults": (2,)}, range(101, 111))),
    "train and validation": (("train", "train", {"faults": (0,)}, range(1, 41)),
                             ("validation", "train", {"faults": (1,)}, range(61, 71))),
    "train and validation on the eval split": (
        ("train", "train", {"faults": (0,)}, range(1, 41)),
        ("validation", None, {"timeouts": (0,)}, range(61, 71))),
    "validation and test": (("validation", None, {"faults": (0,)}, range(1, 41)),
                            ("test", None, {"faults": (1,)}, range(61, 71))),
    "validation on the train split and test": (
        ("validation", "train", {"faults": (0,)}, range(1, 41)),
        ("test", None, {"ratelimits": (0,)}, range(61, 71))),
}


def arms_in(dials: ts.Dials) -> list[str]:
    return [f"{dial}:{ts.LETTERS[dial]}{level}" for dial, levels in dials.items()
            for level in levels]


@pytest.mark.parametrize("case", list(PAIRS))
def test_ts_22_a_job_in_two_roles_refuses_the_file_and_the_earlier_role_gives_way(
    case: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The two lists have no seed number in common, so only the jobs are."""
    (role, split, dials, seeds), (other, held_split, held_dials, held_seeds) = PAIRS[case]
    argv = [f"--{role}", file(world, "mine.toml", dials, seeds, split=split),
            f"--{other}", file(world, "held.toml", held_dials, held_seeds, split=held_split)]
    if other != "test":
        argv += ["--test", file(world, "far.toml", FAR, [1, 2], tools="payments")]
    mine = ts.all_tasks("lights", arms_in(dials), split or "eval", seeds)
    held = ts.all_tasks("lights", arms_in(held_dials), held_split or "eval", held_seeds)
    found = refused(holdout(world, monkeypatch, *argv))
    assert list(found) == ["mine.toml"]
    left = check(found["mine.toml"], mine, seeds, held)
    assert left, "the test's own lists leave no seed"
    file(world, "mine.toml", dials, ts.from_ranges(found["mine.toml"]["left"]), split=split)
    assert holdout(world, monkeypatch, *argv).code == 0


def test_ts_22_the_refusal_is_the_line_the_docs_show(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    train = file(world, "train.toml", {"faults": (0, 1)}, range(1, 61), split="train")
    test = file(world, "test.toml", {"faults": (2,)}, range(1, 11))
    ran = holdout(world, monkeypatch, "--train", train, "--test", test)
    said = ts.error_of(ran)
    pair = SAME_JOB.search(said)
    assert pair is not None, ran
    assert said == (
        "nothing was written, because 1 file shares seeds or jobs with a list held out from it. "
        f"train.toml: 28 of its 60 seeds cannot be used, as {pair.group(0)}; its 120 tasks are 20 "
        "different jobs. Use --seeds 1-4,6,8-10,13-15,17,18,21-23,26,28,29,32,34,37-41,45,50,51,56,"
        "57,60 for train.toml.")
    data = ts.run(["holdout", "--train", train, "--test", test, "--json"], monkeypatch)
    assert (data.code, strict_json(data.out)["sentence"]) == (1, said), data


def test_ts_23_one_refusal_names_every_file_that_gives_way_and_its_seeds_then_pass(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Training repeats jobs of the validation list and of the test list, and validation repeats
    jobs of the test list."""
    lists = {"train": ("train", {"faults": (0,)}, range(1, 61)),
             "validation": ("train", {"faults": (1,)}, range(61, 101)),
             "test": (None, {"faults": (2,), "ratelimits": (0,)}, range(1, 7))}
    argv = [word for role, (split, dials, seeds) in lists.items()
            for word in (f"--{role}", file(world, f"l-{role}.toml", dials, seeds, split=split))]
    tasks = {role: ts.all_tasks("lights", arms_in(dials), split or "eval", seeds)
             for role, (split, dials, seeds) in lists.items()}
    found = refused(holdout(world, monkeypatch, *argv))
    assert list(found) == ["l-train.toml", "l-validation.toml"]
    first, second = found.values()
    check(first, tasks["train"], range(1, 61), tasks["validation"], tasks["test"])
    check(second, tasks["validation"], range(61, 101), tasks["test"])
    assert (first["gone"], first["jobs"], first["left"]) == (
        "48", "20", "10,25,26,31,32,38,41,43,45,46,54,56")
    assert (second["gone"], second["jobs"], second["left"]) == (
        "7", "15", "61-67,70-75,77,80-87,89,90,92-100")
    for role, held in (("train", first), ("validation", second)):
        file(world, f"l-{role}.toml", lists[role][1], ts.from_ranges(held["left"]), split="train")
    assert holdout(world, monkeypatch, *argv).code == 0


def test_ts_23_two_files_of_one_role_are_each_named(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    test = file(world, "test.toml", {"faults": (2,)}, range(1, 11))
    argv = ["--test", test]
    for name, level in (("a.toml", 0), ("b.toml", 1)):
        argv += ["--train", file(world, name, {"faults": (level,)}, range(1, 31), split="train")]
    held = ts.all_tasks("lights", ["faults:f2"], "eval", range(1, 11))
    found = refused(holdout(world, monkeypatch, *argv))
    assert list(found) == ["a.toml", "b.toml"]
    for name, arm in (("a.toml", "faults:f0"), ("b.toml", "faults:f1")):
        check(found[name], ts.all_tasks("lights", [arm], "train", range(1, 31)), range(1, 31), held)


def test_ts_24_with_no_seed_left_it_says_what_to_do_instead(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A hundred test tasks on lights hold every job there is."""
    train = file(world, "train.toml", {"faults": (0, 1)}, range(1, 61), split="train")
    test = file(world, "all.toml", {"faults": (2,)}, range(1, 101))
    ran = holdout(world, monkeypatch, "--train", train, "--test", test)
    (held,) = refused(ran).values()
    assert (held["gone"], held["left"]) == ("60", None)
    assert ts.error_of(ran).endswith(f"different jobs. {NO_JOB_LEFT}"), ran
    assert "--seeds" not in ran.err


def test_ts_24_on_the_built_in_tasks_other_seeds_are_what_to_give(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    train = file(world, "train.toml", {"depth": (1,)}, [4, 5, 6], split="train", tools=None)
    val = file(world, "val.toml", {"depth": (2,)}, [6, 5, 4], split="train", tools=None)
    test = file(world, "test.toml", {"depth": (1,)}, [1], tools=None)
    ran = holdout(world, monkeypatch, "--train", train, "--validation", val, "--test", test)
    assert re.fullmatch(
        r"nothing was written, because 1 file shares seeds or jobs with a list held out from it\. "
        r"train\.toml: 3 of its 3 seeds cannot be used, as seed [456] is also in val, on the same "
        rf"split\. {re.escape(NO_SEED_LEFT)}", ts.error_of(ran)), ran
    assert ran.code == 1


SEEDS_SHARED = {
    # tools, the list that gives way (role, split, dials), the list held out (role, split, dials)
    "own tools": ("payments", ("train", "train", {"faults": (0,)}),
                  ("validation", "train", {"faults": (1,)})),
    "own tools, two dials that make other jobs": (
        "payments", ("train", "train", {"faults": (1,)}),
        ("validation", "train", {"lagged": (1,)})),
    "own tools, validation on the test's split": (
        "payments", ("validation", None, {"faults": (1,)}), ("test", None, {"lagged": (1,)})),
    "the built-in tasks": (None, ("train", "train", {"depth": (1,)}),
                           ("validation", "train", {"depth": (3,)})),
    "the built-in tasks, two dials": (None, ("train", "train", {"depth": (1,)}),
                                      ("validation", "train", {"timeouts": (1,)})),
}


@pytest.mark.parametrize("case", list(SEEDS_SHARED))
def test_ts_25_two_roles_on_one_split_of_a_world_share_no_seed_whatever_their_arms(
    case: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools, (role, split, dials), (other, held_split, held_dials) = SEEDS_SHARED[case]
    argv = [f"--{role}", file(world, "mine.toml", dials, range(1, 21), split=split, tools=tools),
            f"--{other}", file(world, "held.toml", held_dials, range(18, 31), split=held_split,
                               tools=tools)]
    if other != "test":
        argv += ["--test", file(world, "far.toml", {"faults": (0,)}, [90, 91], tools="acme")]
    if "other jobs" in case or "test's split" in case:
        jobs = [{ts.job(task) for task in ts.all_tasks("payments", arms_in(one), part, range(1, 31))}
                for one, part in ((dials, split or "eval"), (held_dials, held_split or "eval"))]
        assert jobs[0].isdisjoint(jobs[1]), "the two dials make the same jobs"
    ran = holdout(world, monkeypatch, *argv)
    (name, held), = refused(ran).items()
    assert (name, held["gone"], held["seeds"], held["left"]) == ("mine.toml", "3", "20", "1-17")
    assert (held["tasks"] is None) == (tools is None), ran
    if tools is None or "other jobs" in case or "test's split" in case:
        assert re.fullmatch(r"seed (18|19|20) is also in held, on the same split", held["why"]), ran
    file(world, "mine.toml", dials, range(1, 18), split=split, tools=tools)
    assert holdout(world, monkeypatch, *argv).code == 0


@pytest.mark.parametrize("tools", ["payments", None], ids=["own tools", "built-in tasks"])
def test_ts_25_the_same_seed_number_on_two_splits_is_no_clash(
    tools: str | None, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    dials = {"timeouts": (0, 1)}
    train = file(world, "train.toml", dials, range(1, 6), split="train", tools=tools)
    val = file(world, "val.toml", dials, range(6, 9), split="train", tools=tools)
    test = file(world, "test.toml", dials, range(1, 9), tools=tools)
    ran = holdout(world, monkeypatch, "--train", train, "--validation", val, "--test", test)
    assert ran.code == 0, ran


def test_ts_26_lists_of_one_role_share_seeds_and_jobs(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two lists in each role, at the same seeds, on levels that ask for the same jobs."""
    argv = []
    for role, split, seeds in (("train", "train", range(1, 5)), ("validation", "train", range(9, 12)),
                               ("test", None, range(1, 5))):
        for level in (0, 1):
            argv += [f"--{role}", file(world, f"{role}-{level}.toml", {"faults": (level,)}, seeds,
                                       split=split, tools="payments")]
        jobs = [{ts.job(task) for task in ts.all_tasks("payments", [f"faults:f{level}"],
                                                       split or "eval", seeds)} for level in (0, 1)]
        assert jobs[0] == jobs[1]
    assert holdout(world, monkeypatch, *argv).code == 0


# ---------------------------------------------------------------------------
# the two notes
# ---------------------------------------------------------------------------


def bad_data(world: World) -> tuple[list[int], list[Any], list[Any]]:
    """Training on the plain level of `baddata`, less the seeds that repeat a job of its second
    level at seeds 1 to 30: the seeds left, the training tasks and the held-out ones."""
    mine = ts.all_tasks("lights", ["baddata:b0"], "train", range(1, 61))
    held = ts.all_tasks("lights", ["baddata:b2"], "eval", range(1, 31))
    gone = ts.must_go(mine, held)
    left = [seed for seed in range(1, 61) if seed not in gone]
    return left, [task for task in mine if task.seed not in gone], held


def asked_too(train: Sequence[Any], held: Sequence[Any]) -> int:
    asked = {task.request for task in train}
    return sum(task.request in asked for task in held)


def changed_too(train: Sequence[Any], held: Sequence[Any]) -> int:
    changes = {ts.change(task) for task in train} - {None}
    return sum(ts.change(task) in changes for task in held)


@pytest.mark.parametrize("role", ["test", "validation"])
def test_ts_27_and_63_the_notes_count_the_tasks_of_a_held_out_list(
    role: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """15 of the 30 tasks have a training task's request, and they ask 13 different things."""
    left, train, held = bad_data(world)
    assert (asked_too(train, held), changed_too(train, held)) == (15, 27)
    assert len({task.request for task in held} & {task.request for task in train}) == 13
    argv = ["--train", file(world, "left.toml", {"baddata": (0,)}, left, split="train"),
            f"--{role}", file(world, "bad.toml", {"baddata": (2,)}, range(1, 31))]
    if role != "test":
        argv += ["--test", file(world, "far.toml", FAR, [1, 2], tools="payments")]
    ran = holdout(world, monkeypatch, *argv)
    assert ran.code == 0, ran
    assert ts.rows_named(ran.out, "note") == [REQUEST_NOTE.format(15, 30, "bad", "lights"),
                                              CHANGE_NOTE.format(27, 30, "bad", "lights")]
    data = strict_json(ts.run(["holdout", *argv, "--out", "again.json", "--json"], monkeypatch).out)
    assert data["notes"] == [
        {"kind": kind, "list": "bad", "role": role, "world": "lights", "tasks": tasks, "of": 30}
        for kind, tasks in (("request", 15), ("change", 27))]


def test_ts_27_each_held_out_list_is_read_against_all_the_train_lists(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The training seeds in two files, the held-out ones in a validation and a test list."""
    left, train, held = bad_data(world)
    val = [task for task in held if task.seed <= 12]
    test = [task for task in held if task.seed > 12]
    # the validation list is also held apart from the test list, on the same split
    keep = [seed for seed in range(1, 13) if seed not in ts.must_go(val, test)]
    val = [task for task in val if task.seed in keep]
    argv = []
    for name, seeds in (("one", left[::2]), ("two", left[1::2])):
        argv += ["--train", file(world, f"{name}.toml", {"baddata": (0,)}, seeds, split="train")]
    argv += ["--validation", file(world, "val.toml", {"baddata": (2,)}, keep),
             "--test", file(world, "bad.toml", {"baddata": (2,)}, range(13, 31))]
    ran = holdout(world, monkeypatch, *argv)
    assert ran.code == 0, ran
    wanted = []
    for name, tasks in (("val", val), ("bad", test)):
        assert 1 < asked_too(train, tasks) < changed_too(train, tasks)
        wanted += [REQUEST_NOTE.format(asked_too(train, tasks), len(tasks), name, "lights"),
                   CHANGE_NOTE.format(changed_too(train, tasks), len(tasks), name, "lights")]
    assert ts.rows_named(ran.out, "note") == wanted


def test_ts_27_and_63_with_nothing_in_common_there_is_no_note(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    train = file(world, "train.toml", {"faults": (0, 1)}, range(1, 31), split="train",
                 tools="payments")
    test = file(world, "test.toml", {"lagged": (1,), "faults": (2,)}, range(1, 31),
                tools="payments")
    ran = holdout(world, monkeypatch, "--train", train, "--test", test)
    assert ran.code == 0, ran
    assert ts.rows_named(ran.out, "note") == []
    data = ts.run(["holdout", "--train", train, "--test", test, "--out", "again.json", "--json"],
                  monkeypatch)
    assert strict_json(data.out)["notes"] == []


def test_ts_63_another_dial_that_makes_the_same_change_is_noted(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`lagged` reads before and after the change `faults` asks for: other requests, the same
    writing calls, in ten of ten."""
    mine = ts.all_tasks("lights", ["faults:f0"], "train", range(1, 61))
    held = ts.all_tasks("lights", ["lagged:g1"], "eval", range(1, 11))
    assert (ts.must_go(mine, held), asked_too(mine, held), changed_too(mine, held)) == (
        set(), 0, 10)
    ran = holdout(world, monkeypatch, "--train",
                  file(world, "train.toml", {"faults": (0,)}, range(1, 61), split="train"),
                  "--test", file(world, "lagged.toml", {"lagged": (1,)}, range(1, 11)))
    assert ran.code == 0, ran
    assert ts.rows_named(ran.out, "note") == [CHANGE_NOTE.format(10, 10, "lagged", "lights")]


BOTH_WRITES = [WRITE, ("set_heat", {"room": "hall", "level": 2})]
CHANGES: dict[str, tuple[Sequence[Any], Sequence[Any], bool]] = {
    "other reads around the same write": ([READ, WRITE], [READ_ANOTHER, WRITE], True),
    "the same two writes the other way round": (BOTH_WRITES, BOTH_WRITES[::-1], True),
    "one of the two writes": ([WRITE], BOTH_WRITES, False),
    "one write more in training": (BOTH_WRITES, [WRITE], False),
    "tasks that only read": ([READ], [READ_ANOTHER], False),
    "tasks that read the same": ([READ], [READ], False),
}


@pytest.mark.parametrize("case", list(CHANGES))
def test_ts_63_the_same_change_is_all_of_the_writing_calls_and_a_task_that_only_reads_makes_none(
    case: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two training tasks and two test tasks that ask other things, their right calls by hand."""
    mine, theirs, noted = CHANGES[case]
    train = file(world, "train.toml", {"faults": (0,)}, [1, 2], split="train")
    test = file(world, "test.toml", {"faults": (0,)}, [3, 4])
    ts.made_by_hand(monkeypatch, {
        ("train", 1): ("Train one.", mine), ("train", 2): ("Train two.", mine),
        ("eval", 3): ("Test one.", theirs), ("eval", 4): ("Test two.", theirs)})
    ran = holdout(world, monkeypatch, "--train", train, "--test", test)
    assert ran.code == 0, ran
    assert ts.rows_named(ran.out, "note") == (
        [CHANGE_NOTE.format(2, 2, "test", "lights")] if noted else []), ran


# ---------------------------------------------------------------------------
# which split each role takes
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("tools", ["payments", None], ids=["own tools", "built-in tasks"])
def test_ts_28_a_train_list_is_on_the_train_split_and_a_test_list_is_not(
    tools: str | None, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    dials = {"timeouts": (0, 1)}
    train = file(world, "train.toml", dials, [1, 2], split="train", tools=tools)
    test = file(world, "test.toml", dials, [3, 4], tools=tools)
    other = file(world, "other.toml", dials, [5, 6], tools=tools)
    ran = holdout(world, monkeypatch, "--train", other, "--test", test)
    assert (ran.code, ts.error_of(ran)) == (1, (
        '--train names other.toml, whose tasks are on the eval split; add split = "train" under '
        "[tasks], or make the file with init --split train")), ran
    ran = holdout(world, monkeypatch, "--test", train)
    assert (ran.code, ts.error_of(ran)) == (1, (
        "--test names train.toml, whose tasks are on the train split; a test list is on the eval "
        "split, so take split out of its [tasks]")), ran


@pytest.mark.parametrize("split", ["train", None], ids=["train", "eval"])
def test_ts_28_a_validation_list_is_on_either_split(
    split: str | None, world: World, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    val = file(world, "val.toml", {"faults": (1,)}, [5, 6], split=split, tools="payments")
    test = file(world, "test.toml", {"faults": (1,)}, [3, 4], tools="payments")
    train = file(world, "train.toml", {"faults": (1,)}, [1, 2], split="train", tools="payments")
    assert holdout(world, monkeypatch, "--train", train, "--validation", val, "--test",
                   test).code == 0
