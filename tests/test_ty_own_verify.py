"""`verify` judges tasks made from a user's own tools, frozen as tests.

Until this change `verify` refused a tasks file made from a user's own tools, and `--arm` in a
folder set up for them.  Now it judges them as it judges the built-in tasks, with the verdict a run
gives: the attempt's calls replayed through the simulator (`own.verdict.verify`).

- **TY1.1**: `verify --tasks FILE --task N --self-check` exits 0 on every task of a file `generate`
  wrote from the tool set shipped with the package, on every arm the set reaches, strict and leaky,
  and each wrong answer earns the outcome it is named for;
- **TY1.2**: `verify --arm ID --task N --self-check` gives the same verdict and task id, also from
  another folder with `--config`; what the settings' plan does not hold is refused in one line; with
  nothing to judge, the next step is a self-check of the plan's first task;
- **TY1.3**: the reference calls and a reply are `passed`, exit 0, in each form `verify` reads; each
  wrong answer is its outcome, exit 4; the limit is said by `--hit-turn-limit` on the two list
  forms, and by the object form itself;
- **TY1.4**: on drawn attempts the verdict is `own.verdict.verify`'s on the same turns;
- **TY1.5**: the two refusals are nowhere in the package or the docs (`test_ty_guards.py` holds the
  built-in tasks' output);
- **TY1.6**: one row of a verifiers `traces.jsonl` needs the verifiers extra, and is refused
  without it with the extra's install line (guard); with it, the row is judged;
- **TY1.7**: `--reply TEXT` is the final reply of a transcript that holds none: exit 2 without
  `--transcript` or with blank text, exit 1 on a transcript that ends with a reply, on own-tools and
  built-in tasks, in every form; a transcript in the object form with no reply and no limit is judged
  as it stands, with a `note:` that names `--reply`;
- **TY1.8**: the self-check of a leaky built-in task exits 0, and so does one of a task that ships a
  wrong answer named for an outcome and a word more (`collateral_mutation_lookalike`,
  `wrong_state_trusted`);
- **TY1.9**: chat messages are judged in the order they are written on an own-tools task, whatever
  number a tool's answer starts with: on tools that answer with numbers, and where the answers are
  made up and so differ from the tools', in the call the difference names;
- **TY1.10**: the object form reads back, and an object with another `schema`, or whose `turns` are
  not turns, is refused in one line.

**The object form** is `{"schema": "poisson-tasks.transcript/1", "turns": [...],
"turn_limit_hit": false}`, its turns as in the list form and possibly none.
"""

from __future__ import annotations

import importlib
import json
import shlex
from pathlib import Path
from typing import Any

import pytest

from tests.cm_support import OWN_ENVIRONMENT_LINE, PIP_LINE, no_verifiers
from tests.fd5_support import World, next_commands, strict_json, world
from tests.ty_support import (
    KNOBS,
    PER_ARM,
    PROG,
    REPO,
    SCHEMA,
    STRICTNESSES,
    answers,
    arms_of,
    arm_ids,
    attempts,
    call,
    chat,
    document,
    envelope,
    generated,
    judged,
    named_for,
    own_folder,
    plain,
    refused,
    seed_list,
    task,
    three,
    traces_row,
    turn_rows,
    with_its_id,
)

__all__ = ["world"]


def write(path: str, value: Any) -> str:
    Path(path).write_text(value if isinstance(value, str) else json.dumps(value),
                          encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# TY1.1 and TY1.2: the self-check
# ---------------------------------------------------------------------------


def held(found: dict[str, Any], bundle: Any) -> None:
    """The self-check's document says the task's own answers hold, each by its outcome."""
    assert found["verdict"] == "ok" and found["holds"] is True, found
    assert found["task_id"] == bundle.task_id, found
    assert found["reference"] == "passed", found
    assert found["wrong_answers"] == {
        name: named_for(name) for name in bundle.negative_controls}, found


@pytest.mark.parametrize("strictness", STRICTNESSES)
@pytest.mark.parametrize("knob", KNOBS)
def test_ty1_1_every_task_generate_wrote_on_your_tools_passes_its_self_check(
    knob: str, strictness: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = generated(world, monkeypatch, knob, strictness)
    for arm, path in files.items():
        assert len(Path(path).read_text(encoding="utf-8").splitlines()) == PER_ARM
        for place in range(1, PER_ARM + 1):
            code, found = document(
                ["verify", "--tasks", path, "--task", str(place), "--self-check"], monkeypatch)
            assert code == 0, found
            held(found, task(arm, strictness, place))


def test_ty1_1_the_arms_hold_every_kind_of_wrong_answer() -> None:
    """The control: the tasks above ship the wrong answers whose names are an outcome and more."""
    names = {name for arm in arm_ids() for name in task(arm).negative_controls}
    assert names >= {"wrong_state", "turn_limit", "collateral_mutation", "malformed_call_clause_2",
                     "malformed_call_clause_3", "malformed_call_clause_4",
                     "collateral_mutation_lookalike", "wrong_state_trusted"}


@pytest.mark.parametrize("strictness", STRICTNESSES)
@pytest.mark.parametrize("knob", KNOBS)
def test_ty1_2_verify_by_arm_judges_the_task_the_plan_holds_from_any_folder(
    knob: str, strictness: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = own_folder(world.work / "project", knob, strictness)
    elsewhere = world.work / "elsewhere"
    elsewhere.mkdir()
    for arm in arms_of(knob):
        for place in (1, PER_ARM):
            bundle = task(arm, strictness, place)
            for folder, more in ((project, []), (elsewhere, ["--config", "../project/tasks.toml"])):
                monkeypatch.chdir(folder)
                code, found = document(
                    ["verify", "--arm", arm, "--task", str(place), "--self-check", *more],
                    monkeypatch)
                assert code == 0, found
                held(found, bundle)


def test_ty1_2_a_seed_of_the_plan_names_the_task_and_another_seed_is_refused(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    own_folder(world.work)
    seed = seed_list()[1]
    code, found = document(["verify", "--arm", "depth:d2", "--seed", str(seed), "--self-check"],
                           monkeypatch)
    assert code == 0, found
    held(found, task("depth:d2", place=2))
    refused(call(["verify", "--arm", "depth:d2", "--seed", "7", "--self-check"], monkeypatch),
            "--seed 7")
    refused(call(["verify", "--arm", "depth:d2", "--task", str(PER_ARM + 1), "--self-check"],
                 monkeypatch), f"--task {PER_ARM + 1}")


def test_ty1_2_an_arm_the_tools_do_not_reach_is_refused_in_one_line(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    own_folder(world.work)
    assert "depth:d4" not in arm_ids()
    refused(call(["verify", "--arm", "depth:d4", "--task", "1", "--self-check"], monkeypatch))


@pytest.mark.parametrize("where", ["beside", "from another folder"])
def test_ty1_2_with_nothing_to_judge_the_next_step_is_a_self_check_that_passes(
    where: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    own_folder(world.work / "project")
    more = []
    if where == "beside":
        monkeypatch.chdir(world.work / "project")
    else:
        more = ["--config", "project/tasks.toml"]
    for argv in (["verify", *more], ["verify", "--self-check", *more]):
        ran = call(argv, monkeypatch)
        refused(ran)
        (following,) = next_commands(ran.err)
        words = shlex.split(following)
        assert words == [PROG, "verify", "--self-check", "--arm", "depth:d1", "--task", "1", *more]
        again = call(words[1:], monkeypatch)
        assert again.code == 0, again


def test_ty1_2_the_guided_sessions_verify_word_checks_a_task_on_your_tools(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.fd9_support import Keys, in_session

    own_folder(world.work)
    session = in_session(Keys(["verify", "quit"]), monkeypatch)
    assert session.code == 0, session
    said = " ".join(session.text.split())
    assert f"depth:d1 task 1 (seed {seed_list()[0]}): the reference solution passes" in said, said
    assert "built-in tasks only" not in said, said


def test_ty1_2_the_guided_sessions_help_does_not_limit_verify_to_built_in_tasks() -> None:
    help_of = importlib.import_module("poisson_tasks.cli._session").HELP
    assert "built-in" not in help_of["verify"]


# ---------------------------------------------------------------------------
# TY1.3 and TY1.4: an attempt
# ---------------------------------------------------------------------------

FORMS = ("chat", "turns", "object")


def written(form: str, bundle: Any, calls: Any, reply: str | None, limit: bool) -> Any:
    if form == "chat":
        return chat(bundle, calls, reply)
    if form == "turns":
        return turn_rows(calls, reply)
    return envelope(calls, reply, limit)


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("arm", ["depth:d1", "depth:d2", "similarity:s2", "baddata:b1",
                                 "lagged:g1", "landed:l1", "history:t600", "spread:p2"])
def test_ty1_3_the_reference_passes_and_each_wrong_answer_earns_its_outcome_in_each_form(
    arm: str, form: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = generated(world, monkeypatch, arm.split(":")[0], per_arm=1)[arm]
    bundle = task(arm)
    at = ["verify", "--tasks", path, "--task", "1", "--transcript", "attempt.json"]
    write("attempt.json", written(form, bundle, bundle.reference_calls, "Done.", False))
    ran = call(at, monkeypatch)
    assert (ran.code, ran.word) == (0, "passed"), ran
    for name, calls in bundle.negative_controls.items():
        limit = name == "turn_limit"
        write("attempt.json", written(form, bundle, calls, None if limit else "Done.", limit))
        flag = ["--hit-turn-limit"] if limit and form != "object" else []
        ran = call([*at, *flag], monkeypatch)
        assert (ran.code, ran.word) == (4, named_for(name)), (name, str(ran))


@pytest.mark.parametrize("form", FORMS)
def test_ty1_3_the_limit_flag_only_adds_the_limit(
    form: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = generated(world, monkeypatch, per_arm=1)["depth:d2"]
    bundle = task("depth:d2")
    at = ["verify", "--tasks", path, "--transcript", write("attempt.json", written(
        form, bundle, bundle.reference_calls, None, False))]
    without = call(at, monkeypatch)
    assert (without.code, without.word) == (4, "verifier_error"), without
    given = call([*at, "--hit-turn-limit"], monkeypatch)
    assert (given.code, given.word) == (4, "turn_limit"), given


@pytest.mark.parametrize("strictness", STRICTNESSES)
@pytest.mark.parametrize("knob", KNOBS)
def test_ty1_4_the_verdict_on_a_drawn_attempt_is_the_one_a_run_gives(
    knob: str, strictness: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = generated(world, monkeypatch, knob, strictness, per_arm=1)
    for arm, path in files.items():
        bundle = task(arm, strictness)
        for name, (calls, reply, limit) in attempts(bundle).items():
            want = judged(bundle, calls, reply=reply, limit=limit)
            write("attempt.json", envelope(calls, "Done." if reply else None, limit))
            code, found = document(["verify", "--tasks", path, "--transcript", "attempt.json"],
                                   monkeypatch)
            assert code in (0, 4), found
            assert (found["label"], found["strict"], found["leaky"]) == three(want), (arm, name)
            assert found["verdict"] == want.label and found["task_id"] == bundle.task_id, found
            assert code == (0 if want.label == "passed" else 4), (arm, name)
            assert found["tool_calls"] == len(calls), (arm, name)
            assert found["records_changed"] == len(want.mutations), (arm, name)


@pytest.mark.parametrize("shape", ["mcp", "openapi-3.0", "openapi-3.1"])
def test_ty1_4_tools_read_from_an_mcp_server_or_an_openapi_document_are_judged_alike(
    shape: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import task_lines
    from tests.o2_support import acme, acme_flows, make

    for knob, level in (("depth", 2), ("spread", 2), ("baddata", 1)):
        bundle = make(acme(shape), knob, level, flows=acme_flows(shape))
        write("own.jsonl", task_lines._own_data_from_bundle(bundle).model_dump_json() + "\n")
        code, found = document(["verify", "--tasks", "own.jsonl", "--self-check"], monkeypatch)
        assert code == 0, found
        held(found, bundle)
        for name, (calls, reply, limit) in attempts(bundle).items():
            write("attempt.json", envelope(calls, "Done." if reply else None, limit))
            _code, found = document(
                ["verify", "--tasks", "own.jsonl", "--transcript", "attempt.json"], monkeypatch)
            assert (found["label"], found["strict"], found["leaky"]) == three(
                judged(bundle, calls, reply=reply, limit=limit)), (knob, name)


def test_ty1_4_the_drawn_attempts_earn_every_outcome_the_own_verdict_gives() -> None:
    """The control: the attempts above are not all of one kind."""
    earned = {judged(task(arm), calls, reply=reply, limit=limit).label
              for arm in arm_ids() for calls, reply, limit in attempts(task(arm)).values()}
    assert earned == {"passed", "wrong_state", "collateral_mutation", "malformed_call",
                      "turn_limit", "verifier_error"}
    leaky = {(found.label, found.strict_label)
             for arm in arm_ids() for calls, reply, limit in attempts(task(arm, "leaky")).values()
             for found in [judged(task(arm, "leaky"), calls, reply=reply, limit=limit)]}
    assert ("passed", "collateral_mutation") in leaky


def test_ty1_4_a_file_of_built_in_and_own_tools_tasks_side_by_side_is_judged_by_each_tasks_rules(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two files in one folder: a settings file with `[own]` does not change how a built-in tasks
    file is judged."""
    from poisson_tasks import arms, task_lines, tasks

    generated(world, monkeypatch, per_arm=1)
    built_in = tasks.generate(arms.arm_from_id("depth:d3"), seed_list()[0])
    write("built-in.jsonl", task_lines._data_from_bundle(built_in).model_dump_json() + "\n")
    code, found = document(["verify", "--tasks", "built-in.jsonl", "--self-check"], monkeypatch)
    assert code == 0 and found["task_id"] == built_in.task_id, found
    assert found["wrong_answers"]["overshoot"] == "overshoot", found


# ---------------------------------------------------------------------------
# TY1.5: the refusals are gone
# ---------------------------------------------------------------------------

REFUSALS = ("which verify does not judge on its own yet", "which verify does not judge",
            "verify judges the built-in tasks only", "In this release `poisson-tasks verify` refuses",
            "In this release `verify` refuses")


def test_ty1_5_the_refusals_are_nowhere_in_the_package_or_the_docs() -> None:
    import re

    left = []
    pages = [REPO / "README.md", *sorted((REPO / "docs").rglob("*.md")),
             *sorted((REPO / "src" / "poisson_tasks").rglob("*.py"))]
    for path in pages:
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".py":
            text = re.sub(r'"\s*\n\s*f?"', "", text)  # adjacent string literals are one string
        flat = " ".join(text.split())
        left += [(str(path.relative_to(REPO)), words) for words in REFUSALS if words in flat]
    assert left == []


# ---------------------------------------------------------------------------
# TY1.6: a row of a verifiers traces.jsonl
# ---------------------------------------------------------------------------


def test_ty1_6_without_verifiers_a_traces_row_is_refused_with_the_extras_install_line(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = generated(world, monkeypatch, per_arm=1)["depth:d1"]
    write("row.json", {"traces": [{"nodes": []}]})
    with no_verifiers():
        # `check` off: the next step is an install command, not one of the program's own
        ran = call(["verify", "--tasks", path, "--transcript", "row.json"], monkeypatch,
                   check=False)
    refused(ran, "verify --transcript needs verifiers")
    assert next_commands(ran.err) in ([PIP_LINE], [OWN_ENVIRONMENT_LINE]), ran


@pytest.mark.parametrize("arm", ["depth:d2", "similarity:s2", "faults:f2"])
def test_ty1_6_with_verifiers_a_traces_row_on_your_tools_is_judged(
    arm: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = generated(world, monkeypatch, arm.split(":")[0], per_arm=1)[arm]
    bundle = task(arm)
    for name, (calls, reply, limit) in attempts(bundle).items():
        want = judged(bundle, calls, reply=reply, limit=limit)
        write("row.json", traces_row(bundle, calls, "Done." if reply else None, limit=limit))
        code, found = document(["verify", "--tasks", path, "--transcript", "row.json"],
                               monkeypatch)
        assert code in (0, 4), found
        assert (found["label"], found["strict"], found["leaky"]) == three(want), (name, found)
        assert code == (0 if want.label == "passed" else 4), name


# ---------------------------------------------------------------------------
# TY1.7: --reply
# ---------------------------------------------------------------------------


def a_task(kind: str, world: World, monkeypatch: pytest.MonkeyPatch) -> tuple[list[str], Any]:
    """The words that name a two-call task on your tools or a three-call built-in one, and it."""
    if kind == "own":
        return (["--tasks", generated(world, monkeypatch, per_arm=1)["depth:d2"]],
                task("depth:d2"))
    from poisson_tasks import arms, tasks

    return ["--arm", "depth:d3", "--task", "1"], tasks.generate(
        arms.arm_from_id("depth:d3"), seed_list()[0])


def in_chat(bundle: Any, calls: Any, reply: str | None) -> list[dict[str, Any]]:
    """The attempt in chat messages, each call with the answer the task's tools give it."""
    from tests.helpers import live_observations

    said = answers(bundle, calls) if hasattr(bundle, "set_name") else live_observations(bundle, calls)
    rows: list[dict[str, Any]] = [{"role": "user", "content": "the request"}]
    for index, ((name, arguments), text) in enumerate(zip(calls, said, strict=True)):
        rows += [{"role": "assistant", "content": None, "tool_calls": [
                    {"id": f"made-{index}", "type": "function",
                     "function": {"name": name, "arguments": json.dumps(plain(arguments))}}]},
                 {"role": "tool", "tool_call_id": f"made-{index}", "content": text}]
    return rows + ([{"role": "assistant", "content": reply}] if reply is not None else [])


def in_form(form: str, bundle: Any, calls: Any, reply: str | None, limit: bool = False) -> Any:
    return (in_chat(bundle, calls, reply) if form == "chat" else turn_rows(calls, reply)
            if form == "turns" else envelope(calls, reply, limit))


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("kind", ["own", "built-in"])
def test_ty1_7_reply_ends_a_transcript_that_holds_no_reply(
    kind: str, form: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    named, bundle = a_task(kind, world, monkeypatch)
    at = ["verify", *named, "--transcript", "attempt.json"]
    write("attempt.json", in_form(form, bundle, bundle.reference_calls, None))
    without = call(at, monkeypatch)
    assert (without.code, without.word) == (4, "verifier_error"), without
    ran = call([*at, "--reply", "Done."], monkeypatch)
    assert (ran.code, ran.word) == (0, "passed"), ran
    assert "note:" not in ran.err, ran
    write("attempt.json", in_form(form, bundle, bundle.negative_controls["wrong_state"], None))
    ran = call([*at, "--reply", "Done."], monkeypatch)
    assert (ran.code, ran.word) == (4, "wrong_state"), ran


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("kind", ["own", "built-in"])
def test_ty1_7_reply_on_a_transcript_that_ends_with_one_is_refused(
    kind: str, form: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    named, bundle = a_task(kind, world, monkeypatch)
    write("attempt.json", in_form(form, bundle, bundle.reference_calls, "Done."))
    refused(call(["verify", *named, "--transcript", "attempt.json", "--reply", "Done."],
                 monkeypatch), "attempt.json", "reply")


@pytest.mark.parametrize("kind", ["own", "built-in"])
def test_ty1_7_reply_without_a_transcript_or_with_blank_text_is_a_wrong_command_line(
    kind: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    named, bundle = a_task(kind, world, monkeypatch)
    write("attempt.json", in_form("object", bundle, bundle.reference_calls, None))
    wrong = [["--reply", "Done."], ["--self-check", "--reply", "Done."],
             *(["--transcript", "attempt.json", "--reply", blank] for blank in ("", "  ", "\n\t"))]
    for words in wrong:
        ran = call(["verify", *named, *words], monkeypatch)
        errors = [line for line in ran.err_lines if line.startswith("error: ")]
        assert (ran.code, ran.out, len(errors)) == (2, "", 1), ran
        assert "--reply" in errors[0] and "unrecognized" not in errors[0], ran


def test_ty1_7_a_reply_after_the_limit_is_judged_on_the_state(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    named, bundle = a_task("own", world, monkeypatch)
    at = ["verify", *named, "--transcript", "attempt.json"]
    write("attempt.json", envelope(bundle.reference_calls, None, True))
    assert call(at, monkeypatch).word == "turn_limit"
    ran = call([*at, "--reply", "Done."], monkeypatch)
    assert (ran.code, ran.word) == (0, "passed"), ran


@pytest.mark.parametrize("kind", ["own", "built-in"])
def test_ty1_7_an_object_with_no_reply_is_judged_with_a_note_that_names_the_option(
    kind: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    named, bundle = a_task(kind, world, monkeypatch)
    at = ["verify", *named, "--transcript", "attempt.json"]
    write("attempt.json", envelope(bundle.reference_calls, None))
    ran = call(at, monkeypatch)
    assert (ran.code, ran.word) == (4, "verifier_error"), ran
    assert ran.err.startswith("note: ") and ran.err.count("note:") == 1, ran
    said = " ".join(ran.err.split())
    assert "--reply" in said and "reply" in said.replace("--reply", ""), ran
    as_json = call([*at, "--json"], monkeypatch)
    held_ = strict_json(as_json.out)
    assert as_json.code == 4 and isinstance(held_, dict), as_json
    assert held_["verdict"] == "verifier_error", as_json
    write("attempt.json", envelope(bundle.reference_calls, None, True))
    limited = call(at, monkeypatch)
    assert limited.word == "turn_limit" and limited.err == "", limited


def test_ty1_7_reply_ends_a_traces_row(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    named, bundle = a_task("own", world, monkeypatch)
    at = ["verify", *named, "--transcript", "row.json", "--reply", "Done."]
    write("row.json", traces_row(bundle, bundle.reference_calls, None))
    ran = call(at, monkeypatch)
    assert (ran.code, ran.word) == (0, "passed"), ran
    write("row.json", traces_row(bundle, bundle.reference_calls, "Done."))
    refused(call(at, monkeypatch), "row.json", "reply")


# ---------------------------------------------------------------------------
# TY1.8: the self-check reads a wrong answer's name and the strict outcome
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("arm", ["depth:d1", "depth:d2", "depth:d8", "similarity:s2", "faults:f2",
                                 "baddata:b1", "spread:p2"])
def test_ty1_8_a_leaky_built_in_tasks_self_check_holds(
    arm: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = call(["generate", "--arm", arm, "--strictness", "leaky", "--tasks-per-level", "2"],
               monkeypatch)
    assert ran.code == 0, ran
    for place in ("1", "2"):
        code, found = document(["verify", "--tasks", f"tasks/{arm.replace(':', '-')}.jsonl",
                                "--task", place, "--self-check"], monkeypatch)
        assert code == 0 and found["holds"] is True, found
        assert found["wrong_answers"] == {name: named_for(name)
                                          for name in found["wrong_answers"]}, found


@pytest.mark.parametrize("arm, control", [
    ("similarity:s1", "collateral_mutation_lookalike"),
    ("similarity:s3", "collateral_mutation_lookalike"),
    ("baddata:b1", "wrong_state_trusted"), ("baddata:b3", "wrong_state_trusted")])
def test_ty1_8_a_wrong_answer_named_for_an_outcome_and_a_word_more_holds(
    arm: str, control: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = call(["verify", "--arm", arm, "--task", "1", "--self-check"], monkeypatch)
    assert (ran.code, ran.word) == (0, "ok"), ran
    (row,) = [line for line in ran.lines if line.strip().startswith(control)]
    assert row.split()[1] == named_for(control), row


def test_ty1_8_a_self_check_that_does_not_hold_still_fails_on_your_tools(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The control: a wrong answer that is in truth the right one is reported, exit 4."""
    path = generated(world, monkeypatch, per_arm=1)["depth:d2"]
    row = json.loads(Path(path).read_text(encoding="utf-8"))
    row["negative_controls"]["wrong_state"] = row["reference_calls"]
    write("changed.jsonl", json.dumps(with_its_id(row)) + "\n")
    code, found = document(["verify", "--tasks", "changed.jsonl", "--self-check"], monkeypatch)
    assert code == 4 and found["verdict"] == "failed" and found["holds"] is False, found
    assert "wrong_state was judged passed" in found["sentence"], found


# ---------------------------------------------------------------------------
# TY1.9: chat messages in the order they are written
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("said", [["42", "7"], ["9 ok", "8 ok"], ["2", "not a number"]])
def test_ty1_9_answers_that_are_numbers_do_not_reorder_the_calls(
    said: list[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = generated(world, monkeypatch, per_arm=1)["depth:d2"]
    bundle = task("depth:d2")
    calls = list(bundle.reference_calls)
    assert len(calls) == 2 and judged(bundle, calls[::-1]).label != "passed"  # the order matters
    at = ["verify", "--tasks", path, "--transcript", "attempt.json"]
    for made in (calls, calls[::-1]):
        write("attempt.json", chat(bundle, made, "Done.", said=said))
        code, found = document(at, monkeypatch)
        assert (code, found["label"]) == (4, "replay_mismatch"), found
        assert found["answers"]["difference"] == {
            "call": 1, "name": made[0][0], "transcript": said[0],
            "tool": answers(bundle, made)[0]}, found


@pytest.mark.parametrize("arm", ["shape:1", "shape:2", "shape:4"])
def test_ty1_9_on_tools_that_answer_with_numbers_the_calls_are_judged_as_written(
    arm: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks.task_lines import _own_data_from_bundle
    from tests.test_cr_own_order import bundles

    at = ["verify", "--tasks", "numbers.jsonl", "--transcript", "attempt.json"]
    falling = 0
    for name, bundle in bundles(True):
        calls = list(bundle.reference_calls)
        if name != arm or len(calls) < 2:
            continue
        write("numbers.jsonl", _own_data_from_bundle(bundle).model_dump_json() + "\n")
        for made in (calls, calls[::-1]):
            said = answers(bundle, made)
            numbers = [int(text) for text in said if text.isdigit()]
            falling += numbers != sorted(numbers)
            want = judged(bundle, made)
            write("attempt.json", chat(bundle, made, "Done."))
            code, found = document(at, monkeypatch)
            assert (code, found["label"]) == (0 if want.label == "passed" else 4, want.label), found
            assert found["answers"]["difference"] is None, found
    assert falling, "no attempt whose answers' numbers fall, so nothing could be put out of order"


# ---------------------------------------------------------------------------
# TY1.10: the object form
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["own", "built-in"])
def test_ty1_10_the_object_form_reads_back(
    kind: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    named, bundle = a_task(kind, world, monkeypatch)
    at = ["verify", *named, "--transcript", "attempt.json"]
    write("attempt.json", envelope(bundle.reference_calls, "Done."))
    ran = call(at, monkeypatch)
    assert (ran.code, ran.word) == (0, "passed"), ran
    # two calls in one turn, and text beside them, are turns too
    both = envelope((), "Done.")
    both["turns"].insert(0, {"content": "Looking.", "finish_reason": "tool_calls", "calls": [
        [name, plain(arguments)] for name, arguments in bundle.reference_calls]})
    write("attempt.json", both)
    ran = call(at, monkeypatch)
    assert (ran.code, ran.word) == (0, "passed"), ran
    write("attempt.json", envelope((), None))
    ran = call(at, monkeypatch)
    assert (ran.code, ran.word) == (4, "verifier_error"), ran
    write("attempt.json", envelope((), None, True))
    ran = call(at, monkeypatch)
    assert (ran.code, ran.word) == (4, "turn_limit"), ran


TURN = {"content": "Done.", "calls": [], "finish_reason": "stop"}
NOT_THE_FORM: dict[str, Any] = {
    "another version": {"schema": "poisson-tasks.transcript/2", "turns": [TURN],
                        "turn_limit_hit": False},
    "another schema": {"schema": "poisson-tasks.verify/1", "turns": [TURN]},
    "no schema": {"turns": [TURN], "turn_limit_hit": False},
    "a schema that is no text": {"schema": 1, "turns": [TURN]},
    "no turns": {"schema": SCHEMA, "turn_limit_hit": False},
    "turns that are an object": {"schema": SCHEMA, "turns": {"0": TURN}},
    "turns that are text": {"schema": SCHEMA, "turns": "Done."},
    "a turn that is text": {"schema": SCHEMA, "turns": ["Done."]},
    "chat messages as turns": {"schema": SCHEMA, "turns": [{"role": "user", "content": "hi"}]},
    "a turn without its calls": {"schema": SCHEMA, "turns": [
        {"content": "Done.", "finish_reason": "stop"}]},
    "calls that are not pairs": {"schema": SCHEMA, "turns": [
        {"content": "", "calls": ["get_order"], "finish_reason": "tool_calls"}]},
    "an empty list": [],
}


@pytest.mark.parametrize("kind", ["own", "built-in"])
@pytest.mark.parametrize("what", list(NOT_THE_FORM))
def test_ty1_10_an_object_that_is_not_the_form_is_refused_in_one_line(
    what: str, kind: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    named, _bundle = a_task(kind, world, monkeypatch)
    write("attempt.json", NOT_THE_FORM[what])
    refused(call(["verify", *named, "--transcript", "attempt.json"], monkeypatch), "transcript")
