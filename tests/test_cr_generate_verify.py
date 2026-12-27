"""`generate` and `verify` on the built-in tasks and on your own tools: the self-check, a transcript
without the tokenizer file, a repeated `--arm` and a misspelled strictness, frozen as tests.

- **The self-check reads the strict label and the outcome a wrong answer is named for.**
  `verify --self-check` prints `ok`, exit 0, on the first task of every built-in arm
  (`arms._known_arm_ids()`), under strict and under leaky.  A leaky task's own label is `passed`
  for an attempt that reached the goal and changed more, so the label compared is the strict one;
  and a wrong answer is named for the longest outcome its name is or opens with before a `_`
  (`malformed_call_clause_2` is `malformed_call`, `collateral_mutation_lookalike` is
  `collateral_mutation`, `wrong_state_trusted` is `wrong_state`).  `--json`'s `wrong_answers`
  gives each the outcome it is named for, and `generate --show` prints that strict label in its
  wrong-answers section.  A task whose wrong answer was replaced by the reference solution still
  prints `failed`, exit 4, strict and leaky (a guard).
- **`verify --transcript` without the tokenizer file** is refused before anything that loads the
  tokenizer is imported: for each form `transcripts.read_transcript` reads (OpenAI chat messages,
  a verifiers `traces.jsonl` row, this tool's own turns), with and without `--json`, it prints what
  `verify --self-check` prints without the file, which is exit 1, one `error:` line naming the
  tokenizer file, and `next: poisson-tasks doctor --fix --yes`.  The reference is read at run
  time, in a fresh interpreter on a copy of the package without the file.
- **A repeated `--arm`** is taken once, in the place it was first given: `generate` with three
  arms and two of them named again after them prints, writes and counts exactly what the three
  named once do, in two orders of the same three arms (the task count in the sentence and in
  `--json`'s `tasks`, the `files` list, the `wrote` row, the plan's words, `--print`'s lines and
  `--show`'s row of the plan's other arms), on the built-in tasks and on your own tools.
- **A misspelled strictness** is a command-line mistake: `generate --strictness leakey`, with
  `--arm` and with `--knob`, on the built-in tasks and on your own tools, exits 2 with nothing on
  stdout and one `error:` line, the whole of stderr, that names `strict` and `leaky`, with and
  without `--json`, and writes nothing.  `arms.arm_from_id` refuses it with a `ValueError`.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import (
    REPO,
    World,
    bare_package,
    error_lines,
    fresh,
    invoke,
    next_commands,
    strict_json,
    tree,
    world,
    write_config,
)
from tests.ty_support import with_its_id

__all__ = ["bare_package", "world"]

PROG = "poisson-tasks"
ACME = REPO / "tests" / "fixtures" / "o1" / "acme-mcp-tools-list.json"
ACME_FLOWS = ("search_orders.orders[].order_id:get_order.order_id",
              "get_order.order_id:refund_order.order_id")


def _arm_ids() -> list[str]:
    from poisson_tasks import arms

    return list(arms._known_arm_ids())


def named_for(control: str) -> str:
    """The outcome a wrong answer is named for: the longest outcome label its name is, or opens
    with before a `_`."""
    from poisson_tasks import tasks

    held = [label for label in tasks.OUTCOMES if control == label or control.startswith(f"{label}_")]
    assert held, control
    return max(held, key=len)


def call(argv: list[str], monkeypatch: pytest.MonkeyPatch, *, check: bool = True) -> Any:
    return invoke(argv, prog=PROG, monkeypatch=monkeypatch, check=check)


def document(argv: list[str], monkeypatch: pytest.MonkeyPatch) -> tuple[int, dict[str, Any]]:
    """The exit code and the one JSON document of `argv` under `--json`."""
    ran = call([*argv, "--json"], monkeypatch)
    assert ran.out, f"no document on stdout\n{ran}"
    held = strict_json(ran.out)
    assert isinstance(held, dict), ran
    return ran.code, held


def leaky_settings(work: Path) -> None:
    """A settings file whose plan is leaky, so `verify --arm` judges the task leaky."""
    write_config(work / "tasks.toml", ["--recipe", "custom", "--knob", "depth", "--levels", "1",
                                       "--strictness", "leaky", "--tasks-per-level", "1"])


def own_settings(work: Path) -> None:
    """A settings file with `[own]`: the acme tool set with its two flows, depth at 1, 2 and 3,
    two tasks per level."""
    shutil.copy(ACME, work / "tools.json")
    write_config(work / "tasks.toml", [
        "--own-file", "tools.json", *[w for flow in ACME_FLOWS for w in ("--own-flow", flow)],
        "--recipe", "custom", "--knob", "depth", "--levels", "1,2,3", "--tasks-per-level", "2",
        "--no-price", "--token-cap", "1000000",
    ])


# ---------------------------------------------------------------------------
# the self-check
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("strictness", ["strict", "leaky"])
def test_the_self_check_holds_on_every_built_in_arm(
    strictness: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first task of every built-in arm: `ok`, exit 0, and `--json` holds, its reference
    `passed` and each wrong answer the outcome it is named for."""
    if strictness == "leaky":
        leaky_settings(world.work)
    failed: list[str] = []
    ids = _arm_ids()
    assert len(ids) > 50, ids
    for arm in ids:
        argv = ["verify", "--arm", arm, "--task", "1", "--self-check"]
        ran = call(argv, monkeypatch)
        if (ran.code, ran.word) != (0, "ok"):
            failed.append(f"{arm}: exit {ran.code}, {ran.first}")
            continue
        code, found = document(argv, monkeypatch)
        expected = {name: named_for(name) for name in found["wrong_answers"]}
        if code != 0 or found["holds"] is not True or found["reference"] != "passed" or (
                found["wrong_answers"] != expected):
            failed.append(f"{arm}: --json {found}")
    assert failed == [], "\n".join(failed)


@pytest.mark.parametrize("arm, control", [
    ("similarity:s1", "collateral_mutation_lookalike"),
    ("baddata:b1", "wrong_state_trusted"),
    ("depth:d2", "malformed_call_clause_2"),
])
def test_a_wrong_answer_with_words_after_its_outcome_is_judged_by_that_outcome(
    arm: str, control: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = call(["verify", "--arm", arm, "--task", "1", "--self-check"], monkeypatch)
    assert (ran.code, ran.word) == (0, "ok"), ran
    (row,) = [line for line in ran.lines if line.strip().startswith(control + " ")]
    assert row.split()[1] == named_for(control), row
    assert ", not " not in ran.out, ran


@pytest.mark.parametrize("strictness", ["strict", "leaky"])
def test_a_wrong_answer_replaced_by_the_reference_still_fails_the_self_check(
    strictness: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guard: the control.  A wrong answer that is in truth the reference solution earns
    `passed`, not the outcome it is named for, and the self-check says so, exit 4."""
    ran = call(["generate", "--arm", "depth:d2", "--strictness", strictness,
                "--tasks-per-level", "1"], monkeypatch)
    assert ran.code == 0, ran
    row = json.loads((world.work / "tasks" / "depth-d2.jsonl").read_text(encoding="utf-8"))
    row["negative_controls"]["wrong_state"] = row["reference_calls"]
    (world.work / "changed.jsonl").write_text(json.dumps(with_its_id(row)) + "\n",
                                              encoding="utf-8")
    argv = ["verify", "--tasks", "changed.jsonl", "--self-check"]
    ran = call(argv, monkeypatch)
    assert (ran.code, ran.word) == (4, "failed"), ran
    code, found = document(argv, monkeypatch)
    assert code == 4 and found["verdict"] == "failed" and found["holds"] is False, found
    assert "wrong_state was judged passed" in found["sentence"], found
    assert found["wrong_answers"]["wrong_state"] == "passed", found


def shown_labels(arm: str, strictness: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Hold `generate --show`'s wrong-answers section to the outcome each is named for."""
    from poisson_tasks import arms, calibration, tasks

    ran = call(["generate", "--show", "--arm", arm, "--strictness", strictness], monkeypatch)
    assert ran.code == 0, ran
    bundle = tasks.generate(arms.arm_from_id(arm, strictness=strictness),
                            calibration.seed_list()[0])
    names = list(bundle.negative_controls)
    heading = ran.lines.index("the wrong answers it ships with, and their verdicts")
    shown = {}
    for line in ran.lines[heading + 1:]:
        words = line.split()
        if words and words[0] in names:
            shown[words[0]] = words[1]
    assert shown == {name: named_for(name) for name in names}, ran


@pytest.mark.parametrize("arm", ["depth:d1", "faults:f2", "baddata:b1"])
def test_generate_show_prints_the_strict_label_of_each_wrong_answer_on_a_leaky_task(
    arm: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown_labels(arm, "leaky", monkeypatch)


@pytest.mark.parametrize("arm", ["similarity:s1", "baddata:b1"])
def test_generate_show_prints_the_label_of_each_wrong_answer_on_a_strict_task(
    arm: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guard: on a strict task the label shown is already the strict one, a wrong answer with
    words after its outcome included."""
    shown_labels(arm, "strict", monkeypatch)


# ---------------------------------------------------------------------------
# verify --transcript without the tokenizer file
# ---------------------------------------------------------------------------

FORMS = {
    "openai chat messages": [{"role": "assistant", "content": "Done."}],
    "a verifiers traces row": {"traces": [{"stop_condition": "max_turns"}]},
    "this tool's own turns": [{"content": "Done.", "calls": [], "finish_reason": "stop"}],
}


def test_the_transcript_forms_are_the_ones_the_reader_names() -> None:
    """Guard: the forms below are every form `verify --transcript` reads on this line."""
    from poisson_tasks import transcripts

    assert {transcripts.OPENAI_FORM, transcripts.TRACES_FORM, transcripts.TURNS_FORM} == {
        "openai", "traces", "turns"}
    assert transcripts.read_transcript(json.dumps(FORMS["openai chat messages"])).form == "openai"
    assert transcripts.read_transcript(
        json.dumps(FORMS["this tool's own turns"])).form == "turns"
    assert transcripts.is_traces_row(FORMS["a verifiers traces row"])


@pytest.mark.parametrize("named", ["tasks file", "arm"])
@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
@pytest.mark.parametrize("form", list(FORMS))
def test_a_transcript_without_the_tokenizer_file_is_refused_as_the_self_check_is(
    form: str, as_json: bool, named: str, world: World, monkeypatch: pytest.MonkeyPatch,
    bare_package: Path,
) -> None:
    ran = call(["generate", "--arm", "depth:d1", "--tasks-per-level", "1"], monkeypatch)
    assert ran.code == 0, ran
    task = (["--tasks", "tasks/depth-d1.jsonl", "--task", "1"] if named == "tasks file"
            else ["--arm", "depth:d1", "--task", "1"])
    attempt = world.work / "attempt.json"
    attempt.write_text(json.dumps(FORMS[form]), encoding="utf-8")
    tail = ["--json"] if as_json else []
    job = {"package_must_be": str(bare_package)}
    reference = fresh(["verify", *task, "--self-check", *tail], prog=PROG, world=world,
                      package_root=bare_package, job=job)
    assert reference.code == 1, reference
    (line,) = error_lines(reference)
    assert "tokenizer file" in line, reference
    assert next_commands(reference.out + reference.err) == [f"{PROG} doctor --fix --yes"], reference
    judged = fresh(["verify", *task, "--transcript", str(attempt), *tail], prog=PROG, world=world,
                   package_root=bare_package, job=job)
    assert (judged.code, judged.out, judged.err) == (
        reference.code, reference.out, reference.err), (str(reference), str(judged))


# ---------------------------------------------------------------------------
# a repeated --arm
# ---------------------------------------------------------------------------

ORDERS = {"2-3-1": ("depth:d2", "depth:d3", "depth:d1"), "3-1-2": ("depth:d3", "depth:d1", "depth:d2")}
"""Two orders of the same three arms: a repeat taken once must keep each order as given, which no
order-free de-duplication can do for both."""


def given(arms: tuple[str, ...], repeat: bool) -> list[str]:
    """`--arm` flags for `arms`, and with `repeat` the second and first given again after them."""
    named = [*arms, arms[1], arms[0]] if repeat else list(arms)
    return [word for arm in named for word in ("--arm", arm)]


def files_of(arms: tuple[str, ...]) -> list[str]:
    return [f"tasks/{arm.replace(':', '-')}.jsonl" for arm in arms]


def levels_of(arms: tuple[str, ...]) -> str:
    levels = [arm.split(":d")[1] for arm in arms]
    return ", ".join(levels[:-1]) + " and " + levels[-1]


def _setup(tools: str, work: Path) -> list[str]:
    if tools == "own":
        own_settings(work)
        return []
    return ["--tasks-per-level", "2"]


@pytest.mark.parametrize("order", list(ORDERS))
@pytest.mark.parametrize("tools", ["built-in", "own"])
def test_a_repeated_arm_is_written_counted_and_listed_once(
    tools: str, order: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    arms = ORDERS[order]
    flags = _setup(tools, world.work)
    folder = world.work / "tasks"
    ran = call(["generate", *given(arms, True), *flags], monkeypatch)
    assert ran.code == 0, ran
    written = tree(folder)
    shutil.rmtree(folder)
    once = call(["generate", *given(arms, False), *flags], monkeypatch)
    assert once.code == 0, once
    assert ran.out == once.out and ran.err == once.err, (str(once), str(ran))
    assert written == tree(folder)
    assert sorted(written) == sorted(path.split("/")[1] for path in files_of(arms)), sorted(written)
    places = [ran.out.index(path) for path in files_of(arms)]
    assert [ran.out.count(path) for path in files_of(arms)] == [1, 1, 1], ran
    assert places == sorted(places), ran
    assert ran.first.startswith(f"ok  generated 6 tasks: depth at {levels_of(arms)},"), ran


@pytest.mark.parametrize("order", list(ORDERS))
@pytest.mark.parametrize("tools", ["built-in", "own"])
def test_a_repeated_arm_is_counted_and_listed_once_under_json(
    tools: str, order: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    arms = ORDERS[order]
    flags = _setup(tools, world.work)
    code, found = document(["generate", *given(arms, True), *flags], monkeypatch)
    assert code == 0, found
    shutil.rmtree(world.work / "tasks")
    code, once = document(["generate", *given(arms, False), *flags], monkeypatch)
    assert found == once, (found, once)
    assert found["tasks"] == 6, found
    assert found["files"] == files_of(arms), found
    assert f"depth at {levels_of(arms)}," in found["sentence"], found


@pytest.mark.parametrize("order", list(ORDERS))
@pytest.mark.parametrize("tools", ["built-in", "own"])
def test_a_repeated_arm_prints_each_task_once(
    tools: str, order: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    arms = ORDERS[order]
    flags = _setup(tools, world.work)
    ran = call(["generate", *given(arms, True), *flags, "--print"], monkeypatch)
    once = call(["generate", *given(arms, False), *flags, "--print"], monkeypatch)
    assert ran.code == 0 and once.code == 0, (str(ran), str(once))
    assert ran.out == once.out, (str(once), str(ran))
    rows = [json.loads(line) for line in ran.lines]
    assert len(rows) == 6 and len(set(ran.lines)) == 6, ran.lines
    assert not (world.work / "tasks").exists()


@pytest.mark.parametrize("order", list(ORDERS))
@pytest.mark.parametrize("tools", ["built-in", "own"])
def test_a_repeated_arm_is_named_once_among_the_plans_other_arms(
    tools: str, order: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    arms = ORDERS[order]
    flags = _setup(tools, world.work)
    ran = call(["generate", *given(arms, True), *flags, "--show"], monkeypatch)
    once = call(["generate", *given(arms, False), *flags, "--show"], monkeypatch)
    assert ran.code == 0 and once.code == 0, (str(ran), str(once))
    assert ran.out == once.out, (str(once), str(ran))
    (row,) = [line for line in ran.lines if line.strip().startswith("the plan's other arms")]
    assert row.split("the plan's other arms", 1)[1].split() == [
        arms[1], "and", arms[2], "(--arm", "names", "one)"], row
    assert ran.first.startswith(f"ok  {arms[0]} task 1 "), ran


# ---------------------------------------------------------------------------
# a misspelled strictness
# ---------------------------------------------------------------------------


def test_arm_from_id_refuses_a_misspelled_strictness() -> None:
    from poisson_tasks import arms

    with pytest.raises(ValueError, match="strictness"):
        arms.arm_from_id("depth:d1", strictness="leakey")
    for strictness in ("strict", "leaky"):
        assert arms.arm_from_id("depth:d1", strictness=strictness).strictness == strictness


@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
@pytest.mark.parametrize("naming", [["--arm", "depth:d1"], ["--knob", "depth", "--levels", "1"]],
                         ids=["arm", "knob"])
@pytest.mark.parametrize("tools", ["built-in", "own"])
def test_generate_refuses_a_misspelled_strictness_in_one_line(
    tools: str, naming: list[str], as_json: bool, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    flags = _setup(tools, world.work)
    before = tree(world.work)
    tail = ["--json"] if as_json else []
    ran = call(["generate", *naming, "--strictness", "leakey", *flags, *tail], monkeypatch,
               check=False)
    assert ran.code == 2 and ran.out == "", ran
    (line,) = error_lines(ran)
    assert ran.err_lines == [line], ran
    assert "leakey" in line, ran
    assert re.search(r"\bstrict\b", line) and re.search(r"\bleaky\b", line), ran
    assert tree(world.work) == before


def test_a_misspelled_strictness_prints_no_task_line(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = call(["generate", "--arm", "depth:d1", "--strictness", "leakey", "--tasks-per-level",
                "1", "--print"], monkeypatch, check=False)
    assert ran.code == 2 and ran.out == "", ran
    assert len(error_lines(ran)) == 1, ran
