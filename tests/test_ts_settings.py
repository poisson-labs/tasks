"""`[tasks] split` in a settings file, `init --split`, and seeds given as ranges.

- A settings file with `split = "train"` puts every arm of its plan on the train split, for every
  recipe but the published cards', with one dial or several, on the built-in tasks and on a team's
  own tools.  On the built-in tasks the twelve dials then give the task ids 0.5.0 gives the same
  arms made in Python.
- A value that is not a split, the key in a version 1 file, and the key beside the published
  cards' recipe are each refused in one line that names the key's line in the file.  An option that
  is wrong in the same way is a usage error, with no line.
- A file of a version this package does not read is refused for its version, whatever else is in it.
- `init --split train` writes the key and version 2; without the option, and with `--split eval`,
  it writes the file it always wrote.  `doctor --show-command` prints a command that writes the same
  file.  No question asks about the split.
- `--seeds` takes ranges in `init`, `generate` and `test` alike, and refuses the same lists in the
  same words.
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
from tests.fd5_support import (
    Answers,
    World,
    patch_everywhere,
    printed_command,
    strip_prog,
    world,
)
from tests.fd9_support import Keys, in_session

__all__ = ["world"]

KEY_LINE = ('split = "train"                     # tasks to train on; test tasks come from a file '
            "without this line")


def splits_of(path: Path) -> set[str]:
    return {spec.split for spec in ts.plan_of(path).arms}


def line_of(path: Path, starts: str) -> int:
    lines = path.read_text(encoding="utf-8").splitlines()
    (found,) = [number for number, line in enumerate(lines, 1) if line.startswith(starts)]
    return found


# ---------------------------------------------------------------------------
# the plan
# ---------------------------------------------------------------------------

RECIPES = ("first-look", "error-recovery", "long-sessions", "planning", "profile")
"""The recipes offered on both kinds of tasks; the published cards' own is refused below."""


@pytest.mark.parametrize("tools", ["payments", None], ids=["own tools", "built-in tasks"])
@pytest.mark.parametrize("recipe", RECIPES)
def test_ts_01_every_recipe_but_the_published_cards_makes_a_train_plan(
    recipe: str, tools: str | None, tmp_path: Path
) -> None:
    ts.put_tools(tmp_path)
    text = pb.plain_text(tmp_path, "--recipe", recipe, "--tasks-per-level", "2", *ts.FLAGS[tools])
    path = tmp_path / "tasks.toml"
    path.write_text(ts.with_split(text.replace("version = 1\n", "version = 2\n"), '"train"'),
                    encoding="utf-8")
    assert splits_of(path) == {"train"}
    path.write_text(text, encoding="utf-8")
    assert splits_of(path) == {"eval"}


@pytest.mark.parametrize(("tools", "dials", "controls"), [
    (None, {"depth": (1, 2)}, False), (None, {"depth": (1, 2, 8)}, True),
    (None, {"faults": (0, 1), "history": (0, 300)}, None),
    ("payments", {"landed": (0, 1)}, None),
    ("payments", {"faults": (0, 1), "timeouts": (0, 1), "depth": (2,)}, None),
], ids=["built-in, one dial", "built-in, with control arms", "built-in, several dials",
        "own tools, one dial", "own tools, several dials"])
def test_ts_01_every_arm_of_the_plan_is_on_the_train_split(
    tools: str | None, dials: ts.Dials, controls: bool | None, tmp_path: Path
) -> None:
    train = ts.settings(tmp_path, "train.toml", dials, seeds=(1, 2), tools=tools, split="train",
                        controls=controls)
    arms = ts.plan_of(train).arms
    assert [spec.split for spec in arms] == ["train"] * len(arms)
    assert any(spec.control is not None for spec in arms) == bool(controls)
    assert len([spec for spec in arms if spec.control is None]) == sum(map(len, dials.values()))


def test_ts_49_the_twelve_built_in_dials_on_the_train_split_give_the_ids_python_gives(
    tmp_path: Path
) -> None:
    """The ids were recorded from arms made in Python before the settings file had the key."""
    from poisson_tasks import knobs, tasks

    path = ts.settings(tmp_path, "tasks.toml", pb.BUILT_IN_DIALS, seeds=pb.BUILT_IN_SEEDS,
                       split="train")
    plan = ts.plan_of(path)
    made = {str(knobs.arm_id(spec)): [tasks.generate(spec, seed).task_id for seed in plan.seeds]
            for spec in plan.arms}
    before = ts.recorded("train-ids.json")
    assert len(before) == 24
    assert made == before


# ---------------------------------------------------------------------------
# what is refused
# ---------------------------------------------------------------------------

NOT_A_SPLIT = {
    '"Train"': '[tasks] split: "Train" is not a split; did you mean "train"?',
    '"training"': '[tasks] split: "training" is not a split; it is one of eval or train',
    '""': '[tasks] split: "" is not a split; it is one of eval or train',
    "true": "[tasks] split is true; it must be one of eval or train",
    "1": "[tasks] split is 1; it must be one of eval or train",
    '["train"]': '[tasks] split is ["train"]; it must be one of eval or train',
}


@pytest.mark.parametrize("value", list(NOT_A_SPLIT))
def test_ts_04_a_value_that_is_not_a_split_is_refused_with_the_keys_line(
    value: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = ts.settings(world.work, "bad.toml", {"depth": (1,)}, seeds=(1,))
    path.write_text(ts.with_split(path.read_text(encoding="utf-8"), value), encoding="utf-8")
    ran = ts.run(["--config", "bad.toml", "generate"], monkeypatch)
    assert (ran.code, ran.out) == (1, ""), ran
    assert ts.error_of(ran) == f"bad.toml line {line_of(path, 'split = ')}: {NOT_A_SPLIT[value]}"
    assert not (world.work / "tasks").exists()


def test_ts_04_the_key_in_a_version_1_file_is_refused_with_what_to_write(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = ts.settings(world.work, "v1.toml", {"depth": (1,)}, seeds=(1,), split="train")
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("version = 2\n", "version = 1\n"), encoding="utf-8")
    ran = ts.run(["--config", "v1.toml", "generate"], monkeypatch)
    assert (ran.code, ran.out) == (1, ""), ran
    assert ts.error_of(ran) == (
        f"v1.toml line {line_of(path, 'split = ')}: [tasks] split is read from version 2 of this "
        "file on; write version = 2 at its top")
    path.write_text(text, encoding="utf-8")
    assert splits_of(path) == {"train"}


CARD = ("the published cards' design is on the eval split, and a plan that says anything else is "
        "not that design")


def test_ts_04_the_published_cards_recipe_is_refused_with_the_key(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = pb.plain_text(world.work, "--recipe", "card").replace("version = 1\n", "version = 2\n")
    path = world.work / "card.toml"
    path.write_text(ts.with_split(text, '"train"'), encoding="utf-8")
    ran = ts.run(["--config", "card.toml", "generate"], monkeypatch)
    assert (ran.code, ran.out) == (1, ""), ran
    assert ts.error_of(ran) == (
        f"card.toml line {line_of(path, 'split = ')}: [tasks] split is \"train\"; {CARD}")


@pytest.mark.parametrize(("argv", "words"), [
    (["init", "--yes", *pb.OFFLINE, "--split", "training"],
     '--split: "training" is not a split; it is one of eval or train'),
    (["init", "--yes", *pb.OFFLINE, "--recipe", "card", "--split", "train"],
     f'--split is "train"; {CARD}'),
    (["generate", "--split", "training", "--arm", "depth:d1"],
     '"training" is not a value --split takes; it is one of eval or train'),
], ids=["init", "init, the cards' recipe", "generate"])
def test_ts_04_an_option_that_is_wrong_the_same_way_is_a_usage_error_with_no_line(
    argv: Sequence[str], words: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = ts.run(argv, monkeypatch)
    assert (ran.code, ran.out) == (2, ""), ran
    assert ts.error_of(ran) == words
    assert list(world.work.iterdir()) == []


NEWER = r"version is 3, which a newer Poisson Tasks wrote; this one \(version \S+\) reads versions 1 to 2"
AN_UNKNOWN = {
    "a key at the top": lambda text: "made_up = 1\n" + text,
    "a table": lambda text: text + "\n[made]\nup = 1\n",
    "a key in [tasks]": lambda text: text.replace("\n[tasks]\n", "\n[tasks]\nmade_up = 1\n"),
}


@pytest.mark.parametrize("unknown", list(AN_UNKNOWN))
def test_ts_05_a_newer_files_version_is_what_it_is_refused_for_whatever_else_is_in_it(
    unknown: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = ts.settings(world.work, "tasks.toml", {"depth": (1,)}, seeds=(1,), split="train")
    text = AN_UNKNOWN[unknown](path.read_text(encoding="utf-8"))
    path.write_text(text.replace("version = 2\n", "version = 3\n"), encoding="utf-8")
    ran = ts.run(["generate"], monkeypatch)
    assert (ran.code, ran.out) == (1, ""), ran
    assert re.fullmatch(rf"tasks\.toml line {line_of(path, 'version = ')}: {NEWER}",
                        ts.error_of(ran)), ran
    path.write_text(text, encoding="utf-8")
    ran = ts.run(["generate"], monkeypatch)
    assert (ran.code, ran.out) == (1, ""), ran
    name = {"a table": "[made] is not a table"}.get(unknown, '"made_up" is not a setting')
    assert name in ts.error_of(ran), ran


@pytest.mark.parametrize(("value", "words"), [
    ("0", "version is 0; it must be 1 or more"),
    ('"2"', 'version is "2"; it must be a whole number, 1 or more'),
    ("true", "version is true; it must be a whole number, 1 or more")])
def test_ts_05_a_version_that_is_none_is_refused_as_a_version(
    value: str, words: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """And not for the new key it also has, which no version before 2 holds."""
    path = ts.settings(world.work, "tasks.toml", {"depth": (1,)}, seeds=(1,), split="train")
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("version = 2\n", f"version = {value}\n"), encoding="utf-8")
    ran = ts.run(["generate"], monkeypatch)
    assert (ran.code, ran.out) == (1, ""), ran
    assert ts.error_of(ran) == f"tasks.toml line {line_of(path, 'version = ')}: {words}"


# ---------------------------------------------------------------------------
# init and doctor --show-command
# ---------------------------------------------------------------------------

QUIET = ("init", "--yes", *pb.OFFLINE, "--recipe", "custom")
ONE_DIAL = ("--knob", "faults", "--levels", "0,1")
SEVERAL = ("--dial", "faults=0,1", "--dial", "timeouts=0,1")


def written(world: World, name: str, flags: Sequence[str], monkeypatch: pytest.MonkeyPatch,
            tools: str | None) -> str:
    """The settings file `init` writes as `name` with `flags`, on `tools`."""
    ts.put_tools(world.work)
    ran = ts.run(["--config", name, *QUIET, "--seeds", "1,2", *flags, *ts.FLAGS[tools]],
                 monkeypatch)
    assert ran.code == 0, ran
    return (world.work / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("tools", ["payments", None], ids=["own tools", "built-in tasks"])
@pytest.mark.parametrize("dials", [ONE_DIAL, SEVERAL], ids=["one dial", "several dials"])
def test_ts_06_init_split_train_writes_the_key_and_version_2(
    dials: Sequence[str], tools: str | None, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    dials = ("--knob", "depth", "--levels", "1,2") if (tools, dials) == (None, ONE_DIAL) else dials
    train = written(world, "train.toml", [*dials, "--split", "train"], monkeypatch, tools)
    assert re.search(r"(?m)^version = 2$", train), train
    tasks = train.partition("\n[tasks]\n")[2].splitlines()
    assert tasks[0] == KEY_LINE
    assert splits_of(world.work / "train.toml") == {"train"}
    plain = written(world, "plain.toml", dials, monkeypatch, tools)
    assert train.replace(KEY_LINE + "\n", "").replace("version = 2\n", "version = ?\n") == (
        re.sub(r"(?m)^version = \d$", "version = ?", plain))


@pytest.mark.parametrize("tools", ["payments", None], ids=["own tools", "built-in tasks"])
@pytest.mark.parametrize(("dials", "version"), [(ONE_DIAL, 1), (SEVERAL, 2)],
                         ids=["one dial", "several dials"])
def test_ts_06_init_writes_no_split_when_the_tasks_are_test_tasks(
    dials: Sequence[str], version: int, tools: str | None, world: World,
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--split eval` writes the file `init` writes without the option: the lowest version that
    holds it, and no line on the split."""
    dials = ("--knob", "depth", "--levels", "1,2") if (tools, dials) == (None, ONE_DIAL) else dials
    plain = written(world, "plain.toml", dials, monkeypatch, tools)
    assert written(world, "eval.toml", [*dials, "--split", "eval"], monkeypatch, tools) == plain
    assert re.search(rf"(?m)^version = {version}$", plain), plain
    assert "split" not in plain
    assert splits_of(world.work / "eval.toml") == {"eval"}


def shown_command(name: str, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    shown = ts.run(["--config", name, "doctor", "--offline", "--show-command"], monkeypatch)
    command = printed_command(shown.out, ts.PROG, "init")
    assert command is not None, shown
    return strip_prog(command, ts.PROG)


@pytest.mark.parametrize(("tools", "dials", "seeds", "typed"), [
    ("payments", {"faults": (0, 1), "timeouts": (0, 1), "landed": (0, 1)}, range(1, 301), "1-300"),
    ("payments", {"faults": (0, 1)}, (1, 2, 3, 404), "1-3,404"),
    (None, {"faults": (0, 1), "history": (0, 300)}, (9, 1, 2, 7, 8), "9,1,2,7,8"),
    (None, {"depth": (1, 2)}, (5, 6, 7, 9), "5-7,9"),
], ids=["own tools, 300 seeds", "own tools", "built-in, several dials", "built-in"])
def test_ts_07_the_command_doctor_shows_writes_the_same_train_file(
    tools: str | None, dials: ts.Dials, seeds: Sequence[int], typed: str, world: World,
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """Seeds are typed as ranges: a run of three or more."""
    ts.settings(world.work, "by-hand.toml", dials, seeds=seeds, tools=tools, split="train")
    command = shown_command("by-hand.toml", monkeypatch)
    assert command[command.index("--split") + 1] == "train", command
    assert command[command.index("--seeds") + 1] == typed, command
    quiet = [flag for flag in ("--yes", *pb.OFFLINE) if flag not in command]
    first = ts.run(["--config", "first.toml", *command, *quiet], monkeypatch)
    assert first.code == 0, first
    again = shown_command("first.toml", monkeypatch)
    assert again == command
    second = ts.run(["--config", "second.toml", *again, *quiet], monkeypatch)
    assert second.code == 0, second
    assert (world.work / "first.toml").read_bytes() == (world.work / "second.toml").read_bytes()
    plans = [pb.plan_facts(world.work / name) for name in ("by-hand.toml", "first.toml")]
    assert plans[0] == plans[1]


def test_ts_07_a_version_1_files_command_still_lists_its_seeds_with_commas(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(guard)"""
    written(world, "tasks.toml", ["--knob", "depth", "--levels", "1,2", "--seeds", "1,2,3,4,5"],
            monkeypatch, None)
    command = shown_command("tasks.toml", monkeypatch)
    assert command[command.index("--seeds") + 1] == "1,2,3,4,5"
    assert "--split" not in command


# ---------------------------------------------------------------------------
# the questions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("tools", ["payments", None], ids=["own tools", "built-in tasks"])
@pytest.mark.parametrize("split", [None, "train"], ids=["no option", "--split train"])
def test_ts_50_init_with_its_questions_on_asks_nothing_about_the_split(
    split: str | None, tools: str | None, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With no option, a guard."""
    ts.put_tools(world.work)
    stdin = Answers([])
    ran = ts.run(["init", *pb.OFFLINE, "--recipe", "custom", "--tasks-per-level", "2",
                  *(["--split", split] if split else []), *ts.FLAGS[tools]],
                 monkeypatch, stdin=stdin)
    assert ran.code == 0, ran
    assert stdin.reads > 0
    text = (world.work / "tasks.toml").read_text(encoding="utf-8")
    assert (KEY_LINE in text.splitlines()) == (split == "train"), text
    questions = ran.err + ran.out.partition("ok  wrote ")[0]
    assert "strictness" in questions
    assert "split" not in questions.lower(), ran


@pytest.mark.parametrize("tools", ["payments", None], ids=["own tools", "built-in tasks"])
def test_ts_50_the_guided_session_asks_nothing_about_the_split(
    tools: str | None, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(guard) The session's setup, Enter at every question, then its home screen."""
    dial = ("landed", "0,1") if tools else ("depth", "1,2")
    written(world, "tasks.toml", ["--knob", dial[0], "--levels", dial[1]], monkeypatch, tools)
    keys = Keys(["setup", "quit"])
    session = in_session(keys, monkeypatch)
    assert keys.asked, session
    assert "split" not in session.text.lower(), session


# ---------------------------------------------------------------------------
# seeds as ranges
# ---------------------------------------------------------------------------

TAKEN = {"1-3,404": [1, 2, 3, 404], "3-3": [3], "0-2": [0, 1, 2], "7,1-2": [7, 1, 2]}
REFUSED = {
    "5-3": '--seeds is "5-3"; 5-3 runs backward; write 3-5',
    "1-3,2": "--seeds holds 2 more than once; each seed is given once",
    "4294967296-4294967297": ("--seeds holds 4294967296; a seed is a whole number from 0 to "
                              "4294967295"),
    "-1-3": '--seeds is "-1-3"; it takes whole numbers and ranges, as 1-300,404',
    "1-3-5": '--seeds is "1-3-5"; it takes whole numbers and ranges, as 1-300,404',
    "a-b": '--seeds is "a-b"; it takes whole numbers and ranges, as 1-300,404',
    "": '--seeds is ""; it takes whole numbers and ranges, as 1-300,404',
}
TOO_MANY = {"1-1000001": "1,000,001", "1-600000,600001-1200000": "1,200,000"}
VERBS = ("init", "generate", "test")


def with_seeds(verb: str, typed: str, folder: Path) -> list[str]:
    """The command line of `verb` with `--seeds typed`, one level of one dial on payments."""
    seeds = f"--seeds={typed}"
    if verb == "init":
        return ["--config", "new.toml", *QUIET, "--knob", "faults", "--levels", "1", seeds,
                *ts.PAYMENTS_FLAGS]
    ts.settings(folder, "tasks.toml", {"faults": (1,)}, seeds=(55,), tools="payments",
                split="train")
    return ["generate", seeds] if verb == "generate" else ["test", "--agent", "true", seeds]


@pytest.mark.parametrize("typed", list(TAKEN))
@pytest.mark.parametrize("verb", VERBS)
def test_ts_17_a_range_is_every_seed_in_it(
    verb: str, typed: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The settings file and the tasks have the seeds in the order they were typed."""
    ts.put_tools(world.work)
    argv = with_seeds(verb, typed, world.work)
    ran = ts.run(argv, monkeypatch)
    assert ran.code == (4 if verb == "test" else 0), ran
    if verb == "init":
        made = list(ts.plan_of(world.work / "new.toml").seeds)
        text = (world.work / "new.toml").read_text(encoding="utf-8")
        assert re.search(rf"(?m)^seeds = {re.escape(str(TAKEN[typed]))}(?: |$)", text), text
    elif verb == "generate":
        (path,) = (world.work / "tasks").glob("*.jsonl")
        made = [json.loads(line)["seed"] for line in path.read_text("utf-8").splitlines()]
    else:
        (path,) = (world.work / "test-runs").glob("*/report.json")
        made = [one["seed"] for one in json.loads(path.read_text("utf-8"))["episodes"]]
    assert made == TAKEN[typed]


@pytest.mark.parametrize("typed", [*REFUSED, *TOO_MANY])
@pytest.mark.parametrize("verb", VERBS)
def test_ts_17_a_list_of_seeds_that_cannot_be_read_is_a_usage_error_everywhere(
    verb: str, typed: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cap of 1,000,000 is on the whole list, not on each range.  It is refused before a task
    is made, so a build that lets a list through fails here and does not make a million."""
    ts.put_tools(world.work)

    def never(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("a task was made from a list that is to be refused")

    patch_everywhere(monkeypatch, "poisson_tasks.runs", "own_bundles", never)
    argv = with_seeds(verb, typed, world.work)
    before = sorted(path.name for path in world.work.iterdir())
    ran = ts.run(argv, monkeypatch)
    assert (ran.code, ran.out) == (2, ""), ran
    if typed in REFUSED:
        assert ts.error_of(ran) == REFUSED[typed]
    else:
        assert ts.error_of(ran).startswith("--seeds is "), ran
        assert ts.error_of(ran).endswith(
            f"; that is {TOO_MANY[typed]} seeds, and one list holds at most 1,000,000"), ran
    assert sorted(path.name for path in world.work.iterdir()) == before
