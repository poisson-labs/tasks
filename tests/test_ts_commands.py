"""What each command does with a settings file whose tasks are training tasks.

- Every command that names a task of the file makes the one `generate` made: `verify`, `serve`,
  `test`, `generate` itself with each option, and Python.  An arm named beside the file is on the
  file's split, and `generate --split` wins over the file, both ways.
- Files and folders of training tasks have `train-` in front of the name test tasks have, so the
  two never write over each other.
- One line of each command says "on the train split", once: the first line of `init` and
  `generate`, `doctor`'s `config` row, `test`'s plan and its verdict, the guided session's
  `settings` row.  The list of dials in it is the one a file of test tasks gets.
- `split` is a key of `report.json` and of the `--json` documents, and a property of the JUnit
  file, only when the tasks are training tasks.
- The guided session never takes a training run for a run of the test file, or the reverse.
- On a team's own tools `generate` says that a training task can repeat a test task, and names
  the command that compares them.  That command is one of the ten the bare command lists.

What needs the `verifiers` extra, `run`, `export` and a finished run's card, is in
`tests/test_ts_runs.py`.
"""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from tests import pb_support as pb
from tests import ts_support as ts
from tests.fd5_support import VERBS, World, json_keys, strict_json, world
from tests.fd9_support import Keys, in_session, pretty_env, stripped
from tests.test_fd5_look import in_terminals
from tests.ty_serve_support import Serving
from tests.ty_test_support import REPORT_KEYS, junit_of

__all__ = ["world"]

DIALS = {"faults": (0, 1)}
ARMS = ("faults:f0", "faults:f1")
SEEDS = (1, 2, 3, 404)
BUILT_IN = {"depth": (1, 2)}


def ids_of(split: str, arm: str, seeds: Sequence[int] = SEEDS) -> list[str]:
    """The ids of an arm's tasks on the payments tools, made in Python."""
    return [task.task_id for task in ts.tasks_of("payments", arm, split, tuple(seeds))]


def built_in_ids(split: str, arm: str, seeds: Sequence[int],
                 strictness: str = "strict") -> list[str]:
    from poisson_tasks import tasks

    spec = dataclasses.replace(ts.arm_of(arm, split, own=False), strictness=strictness)
    return [tasks.generate(spec, seed).task_id for seed in seeds]


def train_file(world: World, name: str = "tasks.toml", **options: Any) -> Path:
    return ts.settings(world.work, name, DIALS, **{"seeds": SEEDS, "tools": "payments",
                                                   "split": "train", **options})


def generated(world: World, argv: Sequence[str], monkeypatch: pytest.MonkeyPatch,
              out: str) -> dict[str, list[str]]:
    """The ids of the files `generate` with `argv` wrote into `out`, by file name."""
    ran = ts.run([*argv, "--out", out], monkeypatch)
    assert ran.code == 0, ran
    return pb.ids_in(world.work / out)


def a_test(world: World, argv: Sequence[str], monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The report of `test` with an agent that does nothing."""
    before = set((world.work / "test-runs").glob("*"))
    ran = ts.run([*argv, "--agent", "true"], monkeypatch)
    assert ran.code == 4, ran
    (made,) = set((world.work / "test-runs").glob("*")) - before
    held = json.loads((made / "report.json").read_text(encoding="utf-8"))
    return {**held, "folder": made.name}


def by_arm(report: Mapping[str, Any]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for episode in report["episodes"]:
        out.setdefault(episode["arm"], []).append(episode["task_id"])
    return out


# ---------------------------------------------------------------------------
# every command makes the task generate made
# ---------------------------------------------------------------------------


def test_ts_08_generate_makes_the_train_tasks_python_makes(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import runs

    path = train_file(world)
    made = generated(world, ["generate"], monkeypatch, "jobs")
    assert made == {f"train-{arm.replace(':', '-')}": ids_of("train", arm) for arm in ARMS}
    plan = ts.plan_of(path)
    assert [[task.task_id for task in runs.own_bundles(plan, spec, plan.seeds)]
            for spec in plan.arms] == [ids_of("train", arm) for arm in ARMS]


@pytest.mark.parametrize(("option", "arms", "seeds"), [
    (["--arm", "faults:f1"], ["faults:f1"], SEEDS),
    (["--arm", "faults:f1", "--strictness", "strict"], ["faults:f1"], SEEDS),
    (["--knob", "faults", "--levels", "1"], ["faults:f1"], SEEDS),
    (["--seeds", "7-9"], ARMS, (7, 8, 9)),
    (["--arm", "faults:f0", "--seeds", "7-9"], ["faults:f0"], (7, 8, 9)),
], ids=["--arm", "--arm --strictness", "--knob --levels", "--seeds", "--arm --seeds"])
def test_ts_08_generate_with_an_option_stays_on_the_files_split(
    option: Sequence[str], arms: Sequence[str], seeds: Sequence[int], world: World,
    monkeypatch: pytest.MonkeyPatch
) -> None:
    train_file(world)
    assert generated(world, ["generate", *option], monkeypatch, "jobs") == {
        f"train-{arm.replace(':', '-')}": ids_of("train", arm, seeds) for arm in arms}


def test_ts_08_generate_with_a_count_stays_on_the_files_split(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks.calibration import seed_list

    train_file(world)
    seeds = seed_list()[:2]
    assert generated(world, ["generate", "--tasks-per-level", "2"], monkeypatch, "jobs") == {
        f"train-{arm.replace(':', '-')}": ids_of("train", arm, seeds) for arm in ARMS}


def test_ts_08_another_strictness_keeps_the_split_and_the_requests(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    train_file(world)
    ran = ts.run(["generate", "--arm", "faults:f1", "--strictness", "leaky", "--out", "jobs"],
                 monkeypatch)
    assert ran.code == 0, ran
    lines = (world.work / "jobs" / "train-faults-f1.jsonl").read_text("utf-8").splitlines()
    made = [json.loads(line) for line in lines]
    assert [(one["split"], one["seed"], one["request"]) for one in made] == [
        ("train", task.seed, task.request)
        for task in ts.tasks_of("payments", "faults:f1", "train", SEEDS)]


@pytest.mark.parametrize("named", [["--task", "4"], ["--seed", "404"]], ids=lambda one: one[0])
def test_ts_08_verify_judges_the_train_task(
    named: Sequence[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    train_file(world)
    ran = ts.run(["verify", "--arm", "faults:f1", *named, "--self-check", "--json"], monkeypatch)
    assert ran.code == 0, ran
    assert strict_json(ran.out)["task_id"] == ids_of("train", "faults:f1", [404])[0]


def test_ts_08_serve_serves_the_train_task(world: World) -> None:
    train_file(world)
    serving = Serving(["--arm", "faults:f1", "--seed", "404", "--http", "--json"], world)
    try:
        held = serving.document()
    finally:
        ended = serving.end("SIGTERM")
    assert held["task_id"] == ids_of("train", "faults:f1", [404])[0], ended


@pytest.mark.parametrize(("option", "arms", "seeds"), [
    ([], ARMS, SEEDS), (["--arm", "faults:f1"], ["faults:f1"], SEEDS),
    (["--seeds", "7-9"], ARMS, (7, 8, 9))], ids=["the plan", "--arm", "--seeds"])
def test_ts_08_test_runs_the_agent_on_the_train_tasks(
    option: Sequence[str], arms: Sequence[str], seeds: Sequence[int], world: World,
    monkeypatch: pytest.MonkeyPatch
) -> None:
    train_file(world)
    report = a_test(world, ["test", *option], monkeypatch)
    assert by_arm(report) == {arm: ids_of("train", arm, seeds) for arm in arms}


def test_ts_08_on_the_built_in_tasks_too(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    ts.settings(world.work, "tasks.toml", BUILT_IN, seeds=(5, 6), split="train")
    assert generated(world, ["generate"], monkeypatch, "plan") == {
        f"train-depth-d{level}": built_in_ids("train", f"depth:d{level}", (5, 6))
        for level in (1, 2)}
    assert generated(world, ["generate", "--seeds", "8,9"], monkeypatch, "seeds") == {
        f"train-depth-d{level}": built_in_ids("train", f"depth:d{level}", (8, 9))
        for level in (1, 2)}
    ran = ts.run(["verify", "--arm", "depth:d2", "--seed", "6", "--self-check", "--json"],
                 monkeypatch)
    assert ran.code == 0, ran
    assert strict_json(ran.out)["task_id"] == built_in_ids("train", "depth:d2", (6,))[0]


# ---------------------------------------------------------------------------
# generate --split
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("tools", ["payments", None], ids=["own tools", "built-in tasks"])
@pytest.mark.parametrize(("file", "asked"), [("train", "eval"), ("eval", "train")])
def test_ts_09_the_option_wins_over_the_file_both_ways(
    file: str, asked: str, tools: str | None, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    dials = DIALS if tools else BUILT_IN
    for split in ("train", "eval"):
        ts.settings(world.work, f"{split}.toml", dials, seeds=SEEDS, tools=tools,
                    split="train" if split == "train" else None)
    wanted = generated(world, ["--config", f"{asked}.toml", "generate"], monkeypatch, "wanted")
    assert all(name.startswith("train-") == (asked == "train") for name in wanted), wanted
    assert generated(world, ["--config", f"{file}.toml", "generate", "--split", asked],
                     monkeypatch, "asked") == wanted
    ran = ts.run(["--config", f"{file}.toml", "generate", "--split", asked, "--force"],
                 monkeypatch)
    assert ran.first.count(ts.ON_TRAIN) == (asked == "train"), ran


@pytest.mark.parametrize("arms", [["--arm", "depth:d1"], ["--knob", "depth", "--levels", "1"]],
                         ids=lambda one: one[0])
def test_ts_09_the_option_works_with_no_settings_file(
    arms: Sequence[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = ts.run(["generate", "--split", "train", *arms, "--seeds", "5,6"], monkeypatch)
    assert ran.code == 0, ran
    assert ran.first == ("ok  generated 2 tasks: depth at 1, 2 tasks each on the train split, no "
                         "model and no network"), ran
    assert pb.ids_in(world.work / "tasks") == {
        "train-depth-d1": built_in_ids("train", "depth:d1", (5, 6))}


def test_ts_09_the_option_alone_with_no_settings_file_is_refused_as_generate_alone_is(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    alone = ts.run(["generate"], monkeypatch)
    ran = ts.run(["generate", "--split", "train"], monkeypatch)
    assert (ran.code, ran.out, ran.err) == (1, "", alone.err), ran
    assert list(world.work.iterdir()) == []


@pytest.mark.parametrize("arms", [["--arm", "depth:d1"], ["--knob", "depth", "--levels", "1"]],
                         ids=lambda one: one[0])
def test_ts_09_an_arm_beside_a_built_in_train_file_is_on_its_split_and_its_strictness(
    arms: Sequence[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Beside a built-in file the split comes from the file, and after 0.6.1 so does the
    strictness; the seeds are the option's."""
    ts.settings(world.work, "tasks.toml", BUILT_IN, seeds=(5, 6), split="train",
                strictness="leaky")
    made = generated(world, ["generate", *arms, "--seeds", "8,9"], monkeypatch, "jobs")
    assert made == {"train-depth-d1": built_in_ids("train", "depth:d1", (8, 9), "leaky")}


# ---------------------------------------------------------------------------
# names
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("first", ["train", "eval"])
def test_ts_10_train_and_test_tasks_share_no_file_in_either_order(
    first: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`generate` and `test` in one folder, neither with `--force`."""
    train_file(world, "train.toml", seeds=(1,))
    train_file(world, "eval.toml", seeds=(1,), split=None)
    held: dict[str, dict[Path, bytes]] = {}
    for split in (first, "eval" if first == "train" else "train"):
        before = {path: path.read_bytes() for made in held.values() for path in made}
        ran = ts.run(["--config", f"{split}.toml", "generate"], monkeypatch)
        assert ran.code == 0, ran
        a_test(world, ["--config", f"{split}.toml", "test"], monkeypatch)
        held[split] = {path: path.read_bytes() for path in world.work.glob("t*/**/*")
                       if path.is_file() and path not in before}
        assert {path: path.read_bytes() for path in before} == before
    folder = world.work
    assert {path.name for path in (folder / "tasks").iterdir()} == {
        "train-faults-f0.jsonl", "train-faults-f1.jsonl", "faults-f0.jsonl", "faults-f1.jsonl"}
    assert {path.name for path in (folder / "test-runs").iterdir()} == {
        "train-payments-1", "payments-1"}
    assert all("train-" in path.relative_to(folder).as_posix() for path in held["train"])
    assert not any("train-" in path.relative_to(folder).as_posix() for path in held["eval"])


def test_ts_11_a_second_train_test_run_counts_among_the_train_ones(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    train_file(world, "train.toml", seeds=(1,))
    train_file(world, "eval.toml", seeds=(1,), split=None)
    names = [a_test(world, ["--config", f"{split}.toml", "test"], monkeypatch)["folder"]
             for split in ("eval", "eval", "train", "train")]
    assert names == ["payments-1", "payments-2", "train-payments-1", "train-payments-2"]


# ---------------------------------------------------------------------------
# words
# ---------------------------------------------------------------------------

SETS: Mapping[str, tuple[str | None, ts.Dials, str]] = {
    "own tools": ("payments", {"faults": (0, 1), "timeouts": (0, 1), "landed": (1,)},
                  " on your tools (payments)"),
    "built-in tasks": (None, {"depth": (1, 2), "timeouts": (0, 1)}, ""),
}


def both(which: str, folder: Path) -> None:
    """`train.toml` and `eval.toml`, the same but for the split."""
    tools, dials, _ = SETS[which]
    for name, split in (("train.toml", "train"), ("eval.toml", None)):
        ts.settings(folder, name, dials, seeds=SEEDS, tools=tools, split=split)


def settings_row(name: str, monkeypatch: pytest.MonkeyPatch) -> str:
    """The guided session's `settings` row, its lines joined."""
    session = in_session(Keys(["quit"]), monkeypatch, argv=["--config", name])
    text = stripped(session.text)
    row = re.search(r"(?m)^settings\s+(.*(?:\n\s{4,}\S.*)*)", text)
    assert row is not None, session
    return " ".join(row.group(1).split())


@pytest.mark.parametrize("which", list(SETS))
def test_ts_12_and_67_one_line_of_each_command_says_it_once_and_nothing_else_changes(
    which: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The line of a train file is the line of the same file of test tasks, with " on the train
    split" after the number of tasks."""
    tools, dials, _ = SETS[which]
    both(which, world.work)
    flags = [*pb.dial_flags(dials), "--seeds", "1-3,404", *ts.FLAGS[tools]]
    lines: dict[str, dict[str, str]] = {"train": {}, "eval": {}}
    for split, found in lines.items():
        made = ts.run(["--config", f"new-{split}.toml", "init", "--yes", *pb.OFFLINE, "--recipe",
                       "custom", *flags, "--split", split], monkeypatch)
        assert made.code == 0, made
        found["init"] = made.first.replace(f"new-{split}.toml", "tasks.toml")
        found["generate"] = ts.run(["--config", f"{split}.toml", "generate"], monkeypatch).first
        shown = ts.run(["--config", f"{split}.toml", "doctor", "--offline"], monkeypatch)
        (row,) = ts.rows_named(shown.out, "config")
        assert shown.out.count(ts.ON_TRAIN) == (split == "train"), shown
        found["doctor"] = row.replace(f"{split}.toml", "tasks.toml")
        found["the session"] = settings_row(f"{split}.toml", monkeypatch)
    for command, line in lines["train"].items():
        assert re.search(r" tasks each on the train split\b", line), (command, line)
        assert line.count(ts.ON_TRAIN) == 1, (command, line)
        assert line.replace(ts.ON_TRAIN, "") == lines["eval"][command], command


@pytest.mark.parametrize("which", list(SETS))
def test_ts_12_the_words_are_the_plans_sentence(
    which: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    both(which, world.work)
    listed = {"own tools": "faults at 0 and 1, timeouts (experimental) at 0 and 1 and landed "
                           "(experimental) at 1",
              "built-in tasks": "depth at 1 and 2 and timeouts (experimental) at 0 and 1"}[which]
    where = SETS[which][2]
    ran = ts.run(["--config", "train.toml", "generate"], monkeypatch)
    count = 20 if which == "own tools" else 16
    assert ran.first == (f"ok  generated {count} tasks: {listed}, 4 tasks each on the train split, "
                         "no model and no network"), ran
    shown = ts.run(["--config", "train.toml", "doctor", "--offline"], monkeypatch)
    (row,) = ts.rows_named(shown.out, "config")
    assert row.endswith(f"train.toml: {listed}{where}, 4 chosen tasks each on the train split, "
                        "against gpt-6-luna"), row


def test_ts_12_test_says_it_in_its_plan_and_in_its_verdict(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    train_file(world)
    ran = ts.run(["test", "--agent", "true"], monkeypatch)
    assert ran.code == 4, ran
    plan, verdict = (line for line in ran.lines if re.match(r"(plan|failed)  ", line))
    assert plan == ("plan  8 attempts: 8 tasks on payments (7 tools from tools.json) on the train "
                    "split, 1 attempt each")
    assert re.fullmatch(r"failed  0 of 8 attempts passed on payments on the train split; the gate "
                        r".*", verdict), verdict
    assert ran.out.count(ts.ON_TRAIN) == 2, ran


@pytest.mark.parametrize("look", ["plain", "pretty"])
@pytest.mark.parametrize("verb", ["generate", "doctor"])
def test_ts_12_the_words_stand_on_a_terminal_of_70_columns(
    verb: str, look: str, world: World
) -> None:
    both("own tools", world.work)
    argv = ["--config", "train.toml", verb, *(["--offline"] if verb == "doctor" else []),
            *(["--plain"] if look == "plain" else [])]
    _, out, err = in_terminals(argv, pretty_env(world), world, columns=70)
    said = " ".join(stripped(out).split())
    count = "4 tasks each" if verb == "generate" else "4 chosen tasks each"
    assert f", {count} on the train split, " in said, (out, err)
    assert said.count(ts.ON_TRAIN) == 1, (out, err)


# ---------------------------------------------------------------------------
# documents
# ---------------------------------------------------------------------------


def test_ts_13_the_split_is_a_key_of_every_document_of_training_tasks_and_of_no_other(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    train_file(world, "train.toml")
    train_file(world, "eval.toml", split=None)
    keys: dict[str, dict[str, list[str]]] = {}
    for split in ("train", "eval"):
        config = ["--config", f"{split}.toml"]
        made = ts.run([*config, "generate", "--json"], monkeypatch)
        plan = ts.run([*config, "test", "--agent", "true", "--dry-run", "--json"], monkeypatch)
        ran = ts.run([*config, "test", "--agent", "true", "--junit", f"{split}.xml", "--json"],
                     monkeypatch)
        (report,) = (world.work / "test-runs").glob(
            f"{'train-' if split == 'train' else ''}payments-1/report.json")
        texts = {"generate": made.out, "plan": plan.out, "test": ran.out,
                 "report": report.read_text(encoding="utf-8")}
        keys[split] = {name: json_keys(text) for name, text in texts.items()}
        for name, text in texts.items():
            assert strict_json(text).get("split") == ("train" if split == "train" else None), name
        properties = {one.get("name"): one.get("value")
                      for one in junit_of(world.work / f"{split}.xml").iter("property")}
        assert properties.get("split") == ("train" if split == "train" else None), properties
    assert tuple(keys["eval"]["report"]) == REPORT_KEYS
    assert keys["train"]["report"] == [REPORT_KEYS[0], "split", *REPORT_KEYS[1:]]
    for name in ("generate", "plan", "test"):
        assert keys["train"][name][:4] == ["schema", "verdict", "sentence", "split"], name
        assert [key for key in keys["train"][name] if key != "split"] == keys["eval"][name], name


def test_ts_13_an_options_split_is_the_documents_split(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    train_file(world, "tasks.toml", split=None)
    ran = ts.run(["generate", "--split", "train", "--json"], monkeypatch)
    assert strict_json(ran.out)["split"] == "train", ran
    ran = ts.run(["generate", "--json"], monkeypatch)
    assert "split" not in strict_json(ran.out), ran


@pytest.mark.parametrize("which", list(SETS))
def test_ts_14_a_run_folder_is_found_by_the_settings_file_of_its_own_split(
    which: str, world: World
) -> None:
    """Two run folders with nothing in them yet but their plan."""
    from poisson_tasks.folder import read_folder

    both(which, world.work)
    for split, name in (("train", "train-custom-gpt-6-luna"), ("eval", "custom-gpt-6-luna")):
        made = world.work / "runs" / name
        made.mkdir(parents=True)
        (made / "plan.json").write_text(
            json.dumps(pb.plan_facts(world.work / f"{split}.toml")), encoding="utf-8")
    found = {split: {run.name: run.this_plan for run in
                     read_folder(world.work / f"{split}.toml").runs} for split in ("train", "eval")}
    assert found == {
        "train": {"train-custom-gpt-6-luna": True, "custom-gpt-6-luna": False},
        "eval": {"train-custom-gpt-6-luna": False, "custom-gpt-6-luna": True}}


# ---------------------------------------------------------------------------
# the note, and the command it names
# ---------------------------------------------------------------------------

NOTE = ("on your own tools a train task can still repeat a test task; poisson-tasks holdout "
        "compares them")


def test_ts_19_generate_names_holdout_for_training_tasks_on_own_tools_and_nowhere_else(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    train_file(world, "train.toml")
    train_file(world, "eval.toml", split=None)
    for name, split in (("built-in-train.toml", "train"), ("built-in-eval.toml", None)):
        ts.settings(world.work, name, BUILT_IN, seeds=(5, 6), split=split)
    said = {name: ts.run(["--config", f"{name}.toml", "generate"], monkeypatch)
            for name in ("train", "eval", "built-in-train", "built-in-eval")}
    assert ts.rows_named(said["train"].out, "note") == [NOTE], said["train"]
    for name in ("eval", "built-in-train", "built-in-eval"):
        assert said[name].code == 0, said[name]
        assert "holdout" not in said[name].out + said[name].err, said[name]


def test_ts_68_the_bare_command_names_holdout_among_its_ten_verbs(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert len(VERBS) == 10
    bare = ts.run([], monkeypatch)
    assert bare.code == 2, bare
    assert ts.error_of(bare).startswith(f"a command is needed: one of {', '.join(VERBS)};"), bare
    helped = ts.run(["--help"], monkeypatch)
    assert re.findall(r"(?m)^    ([a-z]+)\s{2,}\S", helped.out) == list(VERBS), helped


def test_ts_68_no_line_of_a_narrow_terminal_breaks_inside_the_commands_name(world: World) -> None:
    """`generate` on a file of training tasks, whose note names the command, at every width from 50
    columns to 90: where the line would break inside the name depends on the width."""
    train_file(world)
    env = pretty_env(world)

    def shown(columns: int) -> list[str]:
        argv = ["generate", "--out", f"at-{columns}"]
        code, out, err = in_terminals(argv, env, world, columns=columns)
        assert code == 0, (columns, out, err)
        return [line.rstrip() for line in stripped(out).splitlines()]

    widths = range(50, 91)
    with ThreadPoolExecutor(4) as pool:
        for columns, lines in zip(widths, pool.map(shown, widths), strict=True):
            assert any("poisson-tasks holdout" in line for line in lines), (columns, lines)
            assert not any(line.endswith("poisson-tasks") for line in lines), (columns, lines)
