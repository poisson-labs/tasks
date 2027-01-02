"""What is said of an attempt that could not be judged.

- **SM1.1**: an agent that prints nothing: its attempt's line and the JUnit message say that it
  gave no reply;
- **SM1.2**: an agent whose command ends with an error, whether or not it printed: they say the
  exit code, or the signal;
- **SM1.3**: the label in the report, the gate, the counts and the exit code are as they were, and
  every other attempt's line and message are too;
- **SM1.4**: `verify`, on the transcript of an attempt with no reply, says what leaves one so;
- **SM1.5**: an attempt with a number too large to compare is `verifier_error` and the others run;
  its line and message say that Tasks could not judge it, and never that it gave no reply.
"""

from __future__ import annotations

import json
import re
import shlex
import sys

import pytest

from tests import ty_support as ty
from tests.fd5_support import World, world
from tests.ty_test_support import (
    Script,
    folder,
    junit_of,
    plan,
    report_of,
    run_test,
    the_run,
)

__all__ = ["world"]

NO_REPLY = "gave no reply (its command printed no text)"
NOT_JUDGED = "The verifier could not judge the attempt, so it was not scored."
TASKS_COULD_NOT = ("Tasks could not judge it: the agent replied, and its command ended without an "
                   "error")


def _lines(text: str) -> dict[str, str]:
    """Each attempt's line on standard error, by its task's name."""
    found = re.findall(r"^  (.+? task \d+ \(seed \d+\)), attempt 1 of 1: (.+)$", text, re.M)
    return dict(found)


def _messages(world: World) -> dict[str, tuple[str, str]]:
    """Each task that did not pass, with its element's type and message."""
    return {case.attrib["name"]: (held.attrib["type"], held.attrib["message"])
            for case in junit_of(world.work / "r.xml").iter("testcase")
            for held in case if held.tag in ("error", "failure")}


def _python(code: str) -> str:
    return shlex.join([sys.executable, "-c", code])


def test_sm1_1_an_agent_that_prints_nothing_gave_no_reply(world: World) -> None:
    folder(world, per_arm=1)
    done = run_test(["--agent", _python("pass"), "--arm", "depth:d1", "--junit", "r.xml"], world)
    assert done.code == 4, done
    (name,) = _lines(done.err)
    assert _lines(done.err) == {name: f"verifier_error, the agent {NO_REPLY}"}, done
    assert _messages(world) == {name: (
        "verifier_error", f"attempt 1: verifier_error: {NOT_JUDGED} The agent {NO_REPLY}.")}


@pytest.mark.parametrize(("code", "how"), [
    ("import sys; sys.exit(3)", "with exit code 3"),
    ("import sys; print('Paid.'); sys.exit(3)", "with exit code 3"),
    ("import os, signal; os.kill(os.getpid(), signal.SIGKILL)", "on signal 9"),
], ids=["silent", "after a reply", "a signal"])
def test_sm1_2_a_command_that_ends_with_an_error_is_said_to(
    code: str, how: str, world: World
) -> None:
    folder(world, per_arm=1)
    done = run_test(["--agent", _python(code), "--arm", "depth:d1", "--junit", "r.xml"], world)
    (name,) = _lines(done.err)
    said = f"agent's command ended {how}"
    assert _lines(done.err) == {name: f"verifier_error, the {said}"}, done
    assert _messages(world)[name][1] == f"attempt 1: verifier_error: {NOT_JUDGED} The {said}."


def test_sm1_3_nothing_else_of_the_attempts_moves(world: World) -> None:
    """Retrofitted: the outcome's sentence says "The agent" and no longer "The model"."""
    folder(world, per_arm=4)
    tasks = plan(world, ["depth:d1"])
    script = Script(world)
    for one, letter in zip(tasks, "PFTE", strict=True):
        script.letters(one, letter)
    done = run_test(["--agent", script.command(), "--arm", "depth:d1", "--timeout", "8",
                     "--jobs", "4", "--junit", "r.xml"], world)
    assert done.code == 4, done
    assert [_lines(done.err)[one.name] for one in tasks] == [
        "passed", "wrong_state", "wall_timeout", f"verifier_error, the agent {NO_REPLY}"]
    report = report_of(the_run(world))
    assert [one["label"] for one in sorted(report["episodes"], key=lambda one: one["task"])] == [
        "passed", "wrong_state", "wall_timeout", "verifier_error"]
    assert report["counts"] == {"tests": 4, "failures": 1, "flaky": 0, "errors": 2}
    messages = _messages(world)
    assert messages[tasks[1].name][1].startswith(
        "attempt 1: wrong_state: The agent stopped with the record in a state that is not the goal")
    assert messages[tasks[2].name][1].startswith("attempt 1: wall_timeout: ")
    assert "reply" not in messages[tasks[2].name][1]


def test_sm1_4_verify_says_what_leaves_a_transcript_without_a_reply(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ty.generated(world, monkeypatch)
    bundle = ty.task("depth:d1")
    calls = [(name, dict(arguments)) for name, arguments in bundle.reference_calls]
    (world.work / "one.json").write_text(json.dumps(ty.envelope(calls, None)), encoding="utf-8")
    argv = ["verify", "--tasks", "tasks/depth-d1.jsonl", "--task", "1", "--transcript", "one.json"]
    ran = ty.call(argv, monkeypatch)
    assert ran.code == 4 and ran.word == "verifier_error", ran
    assert ran.err_lines == [
        "note: one.json records no final reply and no turn limit, so the attempt is not scored: an "
        "agent that printed nothing, or whose command ended with an error, leaves it so; --reply "
        "TEXT gives a reply the file does not hold"], ran
    given = ty.call([*argv, "--reply", "Done."], monkeypatch)
    assert given.code == 0 and given.err == "", given


def test_sm1_5_an_attempt_the_judge_fails_on_is_said_to_be_and_the_others_run(
    world: World
) -> None:
    from tests.test_ja_answers import with_too_large

    folder(world, per_arm=3)
    tasks = plan(world, ["depth:d2"])
    script = Script(world)
    for one in tasks:
        script.letters(one, "P")
    calls = with_too_large(tasks[0].bundle.reference_calls, 1)
    script.on(tasks[0], {"calls": [[name, arguments] for name, arguments in calls],
                         "past_errors": True, "reply": "Done."})
    done = run_test(["--agent", script.command(), "--arm", "depth:d2", "--junit", "r.xml"], world)
    assert done.code == 4, done
    assert _lines(done.err) == {tasks[0].name: f"verifier_error, {TASKS_COULD_NOT}",
                                tasks[1].name: "passed", tasks[2].name: "passed"}, done
    report = report_of(the_run(world))
    first = min(report["episodes"], key=lambda one: one["task"])
    assert (first["label"], first["replied"], first["exit_code"]) == ("verifier_error", True, 0)
    assert report["counts"] == {"tests": 3, "failures": 0, "flaky": 0, "errors": 1}
    (message,) = [held for kind, held in _messages(world).values() if kind == "verifier_error"]
    assert message.startswith(f"attempt 1: verifier_error: {NOT_JUDGED} {TASKS_COULD_NOT}.")
    assert "no reply" not in done.out + done.err + message
