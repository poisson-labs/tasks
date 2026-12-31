"""`verify --transcript` compares the tool answers an attempt holds with the ones its calls get.

A verdict replays the attempt's calls, so it is the verdict on the answers the replay gives.  An
attempt whose transcript holds other answers was made against other tools, and its calls say
nothing about how the model does on this task.  Frozen as tests:

- **JA1**: a transcript that holds the tools' own answers is judged as its calls are, on every knob
  of the built-in tasks and of a user's own tools, strict and leaky, and says how many answers it
  compared;
- **JA2**: one answer changed by one character, wherever it is, is `replay_mismatch`, exit 4, and
  the call, what the transcript holds and what the tool answers are said; so is an attempt whose
  every answer is an error;
- **JA3**: a transcript that holds no tool answer (this tool's own turns, chat messages without
  their tool messages) is judged on its calls, and one line says the file holds none;
- **JA4**: a call left without an answer where the attempt went on is a difference; calls left
  without one at the attempt's end, cut off before the tool answered, are not;
- **JA5**: a call that never reaches the tools (a name the task does not show, arguments that are
  no object) is answered by the agent's own harness, in whatever words, and is not compared;
- **JA6**: chat messages that open with the earlier calls a `history` task's prompt holds are
  judged on the model's own calls;
- **JA7**: an answer given as a list of one text part is its text, and one given as the object
  `ToolSession.call` returns is that answer; the same text in other white space is not;
- **JA8**: `ToolSession.finish` and `verify` on the session's own transcript agree, as they did;
- **JA9**: calls made at once on a built-in task are compared in the order the tools numbered their
  answers, which is the order they are judged in, whatever order the message lists them in;
- **JA10**: chat messages with a tool answer that answers no call are refused in one line that names
  the message and the id, exit 1: an answer nobody compared is not left out of a pass in silence;
- **JA11**: on your own tools a call with a number too large to compare costs that attempt its
  verdict and nothing more: it is `verifier_error`, exit 4, in each form and from a session.  The
  answers before that call are still compared, and the row names the call.

The three tests that read the printed row were retrofitted when it became `tool answers`; its words
on a difference and on a count are the ones it had.

What each answer should be comes from the engine and the own simulator, not from the code that
compares.
"""

from __future__ import annotations

import contextlib
import json
from typing import Any

import pytest

from tests.fd5_support import World, invoke, world
from tests.helpers import live_observations
from tests.ty_support import (
    PROG,
    answers,
    attempts,
    chat,
    document,
    envelope,
    generated,
    judged,
    call,
    plain,
    seed_list,
    task,
    turn_rows,
)

__all__ = ["world"]

MISMATCH = "replay_mismatch"

BUILT_IN_ARMS = ("depth:d1", "depth:d3", "depth:d2+h5", "distractor:r4@k16", "similarity:s2",
                 "block:k20", "history:t300", "faults:f2", "timeouts:o2", "ratelimits:r2",
                 "arguments:a2", "shape:w2", "spread:p2", "baddata:b1")
OWN_ARMS = ("depth:d1", "depth:d2", "similarity:s2", "faults:f2", "timeouts:o1", "ratelimits:r1",
            "arguments:a2", "shape:w2", "spread:p2", "landed:l1", "baddata:b1", "lagged:g1",
            "history:t600")


def write(value: Any) -> str:
    with open("attempt.json", "w", encoding="utf-8") as out:
        json.dump(value, out)
    return "attempt.json"


def built_in(arm: str, strictness: str = "strict") -> Any:
    from poisson_tasks import arms, tasks

    return tasks.generate(arms.arm_from_id(arm, strictness=strictness), seed_list()[0])


def messages(calls: Any, said: Any, reply: str | None, before: Any = ()) -> list[dict[str, Any]]:
    """Chat messages: `before`, then each call with its answer; an answer `None` is left out."""
    rows = [dict(message) for message in before] or [{"role": "user", "content": "the request"}]
    for index, ((name, arguments), text) in enumerate(zip(calls, said, strict=True)):
        rows.append({"role": "assistant", "content": None, "tool_calls": [
            {"id": f"made-{index}", "type": "function",
             "function": {"name": name, "arguments": json.dumps(plain(arguments))}}]})
        if text is not None:
            rows.append({"role": "tool", "tool_call_id": f"made-{index}", "content": text})
    return rows + ([{"role": "assistant", "content": reply}] if reply is not None else [])


def changed(text: str) -> str:
    return text[:-1] + ("0" if text[-1] != "0" else "1")


def verified(argv: list[str], monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    code, found = document([*argv, "--transcript", "attempt.json"], monkeypatch)
    assert code == (0 if found["verdict"] == "passed" else 4), found
    assert found["verdict"] == found["label"], found
    return found


def named(kind: str, arm: str, world: World, monkeypatch: pytest.MonkeyPatch,
          strictness: str = "strict") -> tuple[list[str], Any, list[tuple[str, Any]], list[str]]:
    """The words that name the arm's first task, the task, its reference calls and their answers."""
    if kind == "own":
        bundle = task(arm, strictness)
        path = generated(world, monkeypatch, arm.split(":")[0], strictness, per_arm=1)[arm]
        calls = list(bundle.reference_calls)
        return ["verify", "--tasks", path], bundle, calls, answers(bundle, calls)
    bundle = built_in(arm, strictness)
    return (["verify", "--arm", arm, "--task", "1"], bundle, list(bundle.reference_calls),
            list(bundle.reference_observations))


BOTH = [*(("built-in", arm) for arm in BUILT_IN_ARMS), *(("own", arm) for arm in OWN_ARMS)]


# ---------------------------------------------------------------------------
# JA1 and JA2
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("kind", "arm"), BOTH)
def test_ja1_and_ja2_the_tools_own_answers_pass_and_one_changed_answer_does_not(
    kind: str, arm: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv, bundle, calls, said = named(kind, arm, world, monkeypatch)
    write(messages(calls, said, "Done."))
    found = verified(argv, monkeypatch)
    assert (found["label"], found["strict"], found["leaky"]) == ("passed", "passed", True)
    assert found["answers"] == {"calls": len(calls), "compared": len(calls), "difference": None}
    for index in range(len(calls)):
        other = [changed(text) if n == index else text for n, text in enumerate(said)]
        write(messages(calls, other, "Done."))
        found = verified(argv, monkeypatch)
        assert (found["label"], found["strict"], found["leaky"]) == (MISMATCH, MISMATCH, False)
        assert found["task_id"] == bundle.task_id and found["tool_calls"] == len(calls)
        assert found["answers"] == {"calls": len(calls), "compared": len(calls), "difference": {
            "call": index + 1, "name": calls[index][0], "transcript": other[index],
            "tool": said[index]}}, index


@pytest.mark.parametrize("strictness", ["strict", "leaky"])
@pytest.mark.parametrize("arm", ["depth:d2", "faults:f2", "lagged:g1"])
def test_ja1_every_attempt_on_your_tools_is_judged_as_its_calls_are(
    arm: str, strictness: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv, bundle, _calls, _said = named("own", arm, world, monkeypatch, strictness)
    for name, (calls, reply, limit) in attempts(bundle).items():
        want = judged(bundle, calls, reply=reply, limit=limit)
        write(chat(bundle, calls, "Done." if reply else None))
        found = verified([*argv, *(["--hit-turn-limit"] if limit else [])], monkeypatch)
        assert (found["label"], found["strict"], found["leaky"]) == (
            want.label, want.strict_label, want.leaky_pass), name


@pytest.mark.parametrize("arm", ["depth:d3", "distractor:r4@k16"])
def test_ja1_each_wrong_answer_of_a_built_in_task_keeps_its_outcome(
    arm: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.ty_support import named_for

    argv, bundle, _calls, _said = named("built-in", arm, world, monkeypatch)
    for name, calls in bundle.negative_controls.items():
        limit = name == "turn_limit"
        write(messages(calls, live_observations(bundle, calls), None if limit else "Done."))
        found = verified([*argv, *(["--hit-turn-limit"] if limit else [])], monkeypatch)
        assert found["label"] == named_for(name), (name, found)
        assert found["answers"]["difference"] is None, (name, found)


@pytest.mark.parametrize("text", ["error: the service is down", "000001 unavailable", ""])
@pytest.mark.parametrize(("kind", "arm"), [("built-in", "depth:d3"), ("built-in", "faults:f2"),
                                           ("own", "depth:d2"), ("own", "faults:f2")])
def test_ja2_an_attempt_whose_every_answer_was_an_error_does_not_pass(
    kind: str, arm: str, text: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv, _bundle, calls, _said = named(kind, arm, world, monkeypatch)
    write(messages(calls, [text] * len(calls), "Done."))
    found = verified(argv, monkeypatch)
    assert (found["label"], found["leaky"]) == (MISMATCH, False), found
    assert found["answers"]["difference"]["call"] == 1, found


@pytest.mark.parametrize(("kind", "arm"), [("built-in", "depth:d3"), ("own", "depth:d2")])
def test_ja2_the_page_says_which_call_and_both_answers(
    kind: str, arm: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import outcomes

    argv, _bundle, calls, said = named(kind, arm, world, monkeypatch)
    write(messages(calls, [said[0], "error: down", *said[2:]], "Done."))
    ran = call([*argv, "--transcript", "attempt.json"], monkeypatch)
    assert (ran.code, ran.word) == (4, MISMATCH), ran
    assert outcomes.describe(MISMATCH) in " ".join(ran.first.split()), ran
    (row,) = [line for line in ran.lines if line.startswith("  tool answers  ")]
    assert f"call 2, {calls[1][0]}" in row and "error: down" in row, row
    assert said[1][:20] in row, row
    # two long answers alike to the end are shown where they part
    long = {"own": 'x' * 200, "built-in": "y" * 200}[kind]
    from poisson_tasks.transcripts import Difference

    line = Difference(3, "get_order", long + "one\n", long + "two").said("the transcript")
    assert "one" in line and "two" in line and "\n" not in line and len(line) < 200, line


# ---------------------------------------------------------------------------
# JA3: nothing to compare
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("form", ["turns", "object", "chat without tool messages"])
@pytest.mark.parametrize(("kind", "arm"), [("built-in", "depth:d3"), ("own", "depth:d2")])
def test_ja3_a_transcript_with_no_tool_answers_is_judged_on_its_calls_and_says_so(
    kind: str, arm: str, form: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.ty_support import named_for

    argv, bundle, _calls, _said = named(kind, arm, world, monkeypatch)
    tried = {"passed": list(bundle.reference_calls), **{
        name: list(calls) for name, calls in bundle.negative_controls.items()
        if name != "turn_limit"}}
    for name, calls in tried.items():
        write(turn_rows(calls, "Done.") if form == "turns" else envelope(calls, "Done.")
              if form == "object" else messages(calls, [None] * len(calls), "Done."))
        found = verified(argv, monkeypatch)
        assert found["label"] == ("passed" if name == "passed" else named_for(name)), name
        assert found["answers"]["compared"] == 0, found
        assert found["answers"]["difference"] is None, found
    write(turn_rows(bundle.reference_calls, "Done.") if form == "turns"
          else envelope(bundle.reference_calls, "Done.") if form == "object"
          else messages(bundle.reference_calls, [None] * len(bundle.reference_calls), "Done."))
    ran = call([*argv, "--transcript", "attempt.json"], monkeypatch)
    assert (ran.code, ran.word, ran.err) == (0, "passed", ""), ran
    assert ran.out.count("the file holds none; the calls are judged by the answers the tools give "
                         "them") == 1, ran


# ---------------------------------------------------------------------------
# JA4 and JA5
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("kind", "arm"), [("built-in", "depth:d3"), ("own", "depth:d2")])
def test_ja4_a_missing_answer_is_a_difference_unless_the_attempt_ended_there(
    kind: str, arm: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv, _bundle, calls, said = named(kind, arm, world, monkeypatch)
    # cut off before the last call was answered
    write(messages(calls, [*said[:-1], None], None))
    found = verified([*argv, "--hit-turn-limit"], monkeypatch)
    assert found["label"] == "turn_limit", found
    assert found["answers"] == {"calls": len(calls), "compared": len(calls) - 1,
                                "difference": None}, found
    # the model went on: with a reply, or with another call that was answered
    write(messages(calls, [*said[:-1], None], "Done."))
    found = verified(argv, monkeypatch)
    assert found["label"] == MISMATCH, found
    assert found["answers"]["difference"] == {
        "call": len(calls), "name": calls[-1][0], "transcript": None, "tool": said[-1]}, found
    write(messages(calls, [None, *said[1:]], None))
    found = verified([*argv, "--hit-turn-limit"], monkeypatch)
    assert found["label"] == MISMATCH, found
    assert found["answers"]["difference"]["call"] == 1, found


@pytest.mark.parametrize("words", ["error: unknown tool", "no such tool here", ""])
@pytest.mark.parametrize(("kind", "arm"), [("built-in", "depth:d3"), ("built-in", "faults:f2"),
                                           ("own", "depth:d2")])
def test_ja5_a_call_that_never_reaches_the_tools_is_not_compared(
    kind: str, arm: str, words: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv, _bundle, calls, said = named(kind, arm, world, monkeypatch)
    for refused in (("no_such_tool", {"x": "1"}), (calls[0][0], [1, 2])):
        made, seen = [calls[0], refused, *calls[1:]], [said[0], words, *said[1:]]
        write(messages(made, seen, "Done."))
        found = verified(argv, monkeypatch)
        assert found["label"] != MISMATCH and found["answers"] == {
            "calls": len(calls), "compared": len(calls), "difference": None}, found


# ---------------------------------------------------------------------------
# JA6: the earlier calls a prompt holds
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("kind", "arm"), [
    ("built-in", "depth:d2+h5"), ("built-in", "history:t300"), ("built-in", "history:t600"),
    ("own", "history:t600")])
def test_ja6_a_whole_conversation_is_judged_on_the_models_own_calls(
    kind: str, arm: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv, bundle, calls, said = named(kind, arm, world, monkeypatch)
    assert not isinstance(bundle.prompt, str)
    earlier = sum(len(message.get("tool_calls") or ()) for message in bundle.prompt)
    assert earlier > 0
    write(messages(calls, said, "Done.", before=bundle.prompt))
    found = verified(argv, monkeypatch)
    assert found["label"] == "passed", found
    assert found["tool_calls"] == len(calls), found
    assert found["answers"] == {"calls": len(calls), "compared": len(calls), "difference": None}
    write(messages(calls, [changed(said[0]), *said[1:]], "Done.", before=bundle.prompt))
    found = verified(argv, monkeypatch)
    assert found["label"] == MISMATCH and found["answers"]["difference"]["call"] == 1, found


# ---------------------------------------------------------------------------
# JA7: the shapes an answer comes in
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("kind", "arm"), [("built-in", "depth:d3"), ("own", "depth:d2")])
def test_ja7_one_text_part_is_its_text(
    kind: str, arm: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv, _bundle, calls, said = named(kind, arm, world, monkeypatch)
    parts = [[{"type": "text", "text": text}] for text in said]
    write(messages(calls, parts, "Done."))
    assert verified(argv, monkeypatch)["label"] == "passed"
    write(messages(calls, [*parts[:-1], [{"type": "text", "text": changed(said[-1])}]], "Done."))
    assert verified(argv, monkeypatch)["label"] == MISMATCH
    write(messages(calls, [*parts[:-1], [*parts[-1], {"type": "text", "text": "more"}]], "Done."))
    assert verified(argv, monkeypatch)["label"] == MISMATCH


@pytest.mark.parametrize("arm", ["depth:d2", "faults:f2", "landed:l1"])
def test_ja7_the_object_a_session_answers_with_is_that_answer(
    arm: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks.agent_session import ToolSession

    argv, bundle, calls, _said = named("own", arm, world, monkeypatch)
    session = ToolSession(bundle)
    said = [session.call(name, arguments) for name, arguments in calls]
    write(messages(calls, [json.dumps(answer) for answer in said], "Done."))
    found = verified(argv, monkeypatch)
    assert found["label"] == "passed" and found["answers"]["compared"] == len(calls), found
    for other in ({**said[-1], "text": "error"}, {**said[-1], "is_error": True},
                  {**said[-1], "note": "more"}):
        write(messages(calls, [*(json.dumps(answer) for answer in said[:-1]), json.dumps(other)],
                       "Done."))
        assert verified(argv, monkeypatch)["label"] == MISMATCH, other


@pytest.mark.parametrize("edit", [lambda text: text + " ", lambda text: text + "\n",
                                  lambda text: text.replace(":", ": ", 1), str.upper])
def test_ja7_the_same_answer_in_other_bytes_is_another_answer(
    edit: Any, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv, _bundle, calls, said = named("own", "depth:d2", world, monkeypatch)
    assert edit(said[0]) != said[0]
    write(messages(calls, [edit(said[0]), *said[1:]], "Done."))
    assert verified(argv, monkeypatch)["label"] == MISMATCH


# ---------------------------------------------------------------------------
# JA8: the session
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("arm", ["depth:d2", "faults:f2", "history:t600"])
def test_ja8_a_session_and_its_transcript_get_one_verdict(
    arm: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks.agent_session import ToolSession

    argv, bundle, _calls, _said = named("own", arm, world, monkeypatch)
    for name, (calls, reply, _limit) in attempts(bundle).items():
        session = ToolSession(bundle)
        for tool, arguments in calls:
            session.call(tool, arguments)
        verdict = session.finish("Done." if reply else None)
        write(session.transcript())
        found = verified(argv, monkeypatch)
        assert (found["label"], found["strict"], found["leaky"]) == (
            verdict.label, verdict.strict_label, verdict.leaky_pass), name
        assert found["answers"]["compared"] == 0, name


# ---------------------------------------------------------------------------
# JA9
# ---------------------------------------------------------------------------


def test_ja9_calls_made_at_once_are_compared_in_the_order_their_answers_were_numbered(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv, bundle, calls, _said = named("built-in", "depth:d3", world, monkeypatch)
    served = live_observations(bundle, calls)
    listed = [2, 0, 1]  # the message lists the third call first; the tools took them as numbered
    at_once = {"role": "assistant", "content": None, "tool_calls": [
        {"id": f"made-{n}", "type": "function", "function": {
            "name": calls[n][0], "arguments": json.dumps(plain(calls[n][1]))}} for n in listed]}

    def attempt(said: list[str]) -> list[dict[str, Any]]:
        return [{"role": "user", "content": "the request"}, at_once,
                *({"role": "tool", "tool_call_id": f"made-{n}", "content": said[n]}
                  for n in listed), {"role": "assistant", "content": "Done."}]

    assert len(calls) == 3
    write(attempt(served))
    found = verified(argv, monkeypatch)
    assert found["label"] == "passed", found
    assert found["answers"] == {"calls": 3, "compared": 3, "difference": None}, found
    write(attempt([served[0], changed(served[1]), served[2]]))
    found = verified(argv, monkeypatch)
    assert found["label"] == MISMATCH, found
    assert found["answers"]["difference"] == {
        "call": 2, "name": calls[1][0], "transcript": changed(served[1]), "tool": served[1]}, found


# ---------------------------------------------------------------------------
# JA10
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("kind", "arm"), [("built-in", "depth:d2"), ("own", "faults:f0")])
def test_ja10_an_answer_to_no_call_is_refused(
    kind: str, arm: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv, _bundle, calls, said = named(kind, arm, world, monkeypatch)
    good = messages(calls, said, "Done.")
    first = next(n for n, row in enumerate(good) if row["role"] == "tool")
    answer = good[first]

    def refused(rows: list[dict[str, Any]], number: int, names: str) -> None:
        write(rows)
        ran = invoke([*argv, "--transcript", "attempt.json"], prog=PROG, monkeypatch=monkeypatch)
        assert (ran.code, ran.out) == (1, ""), ran
        assert ran.err.splitlines()[0] == (
            f"error: the transcript's message {number} is a tool answer {names}, so it cannot be "
            "compared with what the tool gives"), ran.err

    other = "to the call \"somebody-elses\", which no message before it made"
    # its id is no call's; it has no id; it comes before its call
    refused([*good[:first], {**answer, "tool_call_id": "somebody-elses"}, *good[first + 1:]],
            first + 1, other)
    refused([*good[:first], {"role": "tool", "content": answer["content"]}, *good[first + 1:]],
            first + 1, "with no tool_call_id")
    refused([good[0], answer, *good[1:]], 2, "to the call \"made-0\", which no message before it "
                                             "made")
    # a second answer to a call that has one, whatever it says
    for text in (said[0], "Another answer"):
        refused([*good[:first + 1], {**answer, "content": text}, *good[first + 1:]], first + 2,
                "to the call \"made-0\", which is answered already")
    write(good)
    assert verified(argv, monkeypatch)["label"] == "passed"


def test_ja10_calls_that_share_an_id_or_have_none_are_answered_in_their_order(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv, _bundle, calls, said = named("built-in", "depth:d2", world, monkeypatch)
    good = messages(calls, said, "Done.")
    for same in ("call_0", None):
        rows = json.loads(json.dumps(good))
        for row in rows:
            for call_made in row.get("tool_calls") or ():
                call_made["id"] = same
            if row["role"] == "tool":
                row["tool_call_id"] = same
        write(rows)
        found = verified(argv, monkeypatch)
        assert (found["label"], found["answers"]["compared"]) == ("passed", len(calls)), same


# ---------------------------------------------------------------------------
# JA11
# ---------------------------------------------------------------------------


def with_too_large(calls: Any, index: int) -> list[tuple[str, Any]]:
    """The calls with the amount of one of them a whole number that no float holds."""
    out = [(name, dict(arguments)) for name, arguments in calls]
    assert "amount" in out[index][1]
    out[index][1]["amount"] = 10 ** 400
    return out


def test_ja11_a_number_too_large_to_compare_is_not_judged_and_ends_nothing_else(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks.agent_session import ToolSession

    argv, bundle, right, said = named("own", "depth:d2", world, monkeypatch)
    calls = with_too_large(right, 1)
    held = [said[0], "error: the amount cannot be taken"]
    unjudged = ("verifier_error", "verifier_error", False)

    def judged_as(rows: Any, compared: int) -> None:
        write(rows)
        found = verified(argv, monkeypatch)
        assert (found["label"], found["strict"], found["leaky"]) == unjudged, found
        assert found["answers"] == {"calls": 2, "compared": compared, "difference": None}, found

    judged_as(messages(calls, held, "Done."), 1)
    judged_as(messages(calls, [None, None], "Done."), 0)
    judged_as(envelope(calls, "Done."), 0)
    judged_as([{"content": "", "calls": [[name, arguments]], "finish_reason": "tool_calls"}
               for name, arguments in calls]
              + [{"content": "Done.", "calls": [], "finish_reason": "stop"}], 0)
    write(messages(calls, held, "Done."))
    ran = invoke([*argv, "--transcript", "attempt.json"], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 4 and ran.err == "", ran
    assert (f"  tool answers  1 of 2 compared, each the one the tool gives; call 2, {calls[1][0]}, "
            "holds a value Tasks cannot compare, so the rest are not") in ran.out.splitlines(), ran

    # an answer before it that is not the tool's is still named
    write(messages(calls, [changed(said[0]), held[1]], "Done."))
    found = verified(argv, monkeypatch)
    assert found["label"] == MISMATCH and found["answers"]["difference"]["call"] == 1, found

    session = ToolSession(bundle)
    for name, arguments in calls:
        with contextlib.suppress(OverflowError):
            session.call(name, arguments)
    verdict = session.finish("Done.")
    assert (verdict.label, verdict.strict_label, verdict.leaky_pass) == unjudged
