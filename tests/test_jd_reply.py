"""What counts as the agent's reply: one rule for every attempt Tasks judges.

An attempt ends with a reply when its last message holds text.  A last message that is `null`,
empty or only white space says nothing, so the attempt ended with no reply, as
`ToolSession.finish` and `poisson-tasks test` have it.  Frozen as tests:

- **JD1**: in each form `verify --transcript` reads, the right calls and a last message with no text
  are `verifier_error`, strict and leaky, built-in and on your own tools: the verdict
  `ToolSession.finish` gives for the same text, and the one an attempt with no last message gets;
  so is every other attempt, whatever its calls did;
- **JD2**: any text is a reply, one character long or a word some languages take as false; so is the
  text of a content given in parts, and a refusal;
- **JD3**: such an attempt is `turn_limit` when the limit was hit, and is judged with the reply
  `--reply` gives;
- **JD4**: a note on standard error says that the last message holds no text and names `--reply`;
  an attempt that ends on a tool call, or with a reply, gets none;
- **JD5**: only the last message counts: a message with no text before the last call changes
  nothing.

`tests/test_jd_traces.py` holds the same rule for the reward and for a card's records.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests.fd5_support import World, world
from tests.test_ja_answers import built_in, messages, named, verified, write
from tests.ty_support import attempts, call, envelope, judged, turn_rows

__all__ = ["world"]

NO_TEXT = (None, "", " ", "\n\t \r\n", "\u00a0", "\u2003\u3000")
BOTH = [("built-in", "depth:d3"), ("own", "depth:d2")]
FORMS = ("chat", "turns", "object")


def attempt(form: str, calls: Any, said: Any, reply: Any) -> Any:
    """The attempt in one of the forms, its last message holding `reply`, `None` included."""
    if form == "chat":
        return [*messages(calls, said, None), {"role": "assistant", "content": reply}]
    if form == "turns":
        return [*turn_rows(calls, None), {"content": reply, "calls": [], "finish_reason": "stop"}]
    document = envelope(calls, None)
    return {**document, "turns": [*document["turns"], {"content": reply, "calls": [],
                                                        "finish_reason": "stop"}]}


def triple(found: dict[str, Any]) -> tuple[str, str, bool]:
    return found["label"], found["strict"], found["leaky"]


# ---------------------------------------------------------------------------
# JD1
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("strictness", ["strict", "leaky"])
@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize(("kind", "arm"), BOTH)
def test_jd1_a_last_message_with_no_text_is_no_reply(
    kind: str, arm: str, form: str, strictness: str, world: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    argv, bundle, calls, said = named(kind, arm, world, monkeypatch, strictness)
    if kind == "built-in":
        from poisson_tasks import task_lines

        line = task_lines._data_from_bundle(bundle).model_dump_json()
        (world.work / "tasks.jsonl").write_text(line + "\n", encoding="utf-8")
        argv = ["verify", "--tasks", "tasks.jsonl"]
    write(attempt(form, calls, said, "Done."))
    assert triple(verified(argv, monkeypatch)) == ("passed", "passed", True)
    write(attempt(form, calls, said, None)[:-1] if form != "object" else envelope(calls, None))
    without = verified(argv, monkeypatch)
    assert triple(without) == ("verifier_error", "verifier_error", False)
    for reply in NO_TEXT:
        write(attempt(form, calls, said, reply))
        found = verified(argv, monkeypatch)
        assert triple(found) == triple(without), repr(reply)
        assert found["tool_calls"] == len(calls), repr(reply)


@pytest.mark.parametrize("reply", NO_TEXT, ids=repr)
def test_jd1_a_session_and_each_form_of_its_attempt_get_one_verdict(
    reply: str | None, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks.agent_session import ToolSession

    argv, bundle, _calls, _said = named("own", "depth:d2", world, monkeypatch)
    for name, (calls, _replied, _limit) in attempts(bundle).items():
        session = ToolSession(bundle)
        said = [session.call(tool, arguments)["text"] for tool, arguments in calls]
        verdict = session.finish(reply)
        want = judged(bundle, calls, reply=False)
        assert (verdict.label, verdict.strict_label, verdict.leaky_pass) == (
            want.label, want.strict_label, want.leaky_pass), name
        for form in FORMS:
            write(attempt(form, calls, said, reply))
            assert triple(verified(argv, monkeypatch)) == (
                want.label, want.strict_label, want.leaky_pass), (name, form)


# ---------------------------------------------------------------------------
# JD2
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize(("kind", "arm"), BOTH)
def test_jd2_any_text_is_a_reply(
    kind: str, arm: str, form: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv, _bundle, calls, said = named(kind, arm, world, monkeypatch)
    for reply in (".", "0", "None", "false", " Done. ", "\n完了\n", "[]"):
        write(attempt(form, calls, said, reply))
        assert verified(argv, monkeypatch)["label"] == "passed", repr(reply)


@pytest.mark.parametrize(("message", "label"), [
    ({"content": [{"type": "text", "text": "Done."}]}, "passed"),
    ({"content": [{"type": "text", "text": " "}, {"type": "text", "text": "Done."}]}, "passed"),
    ({"content": [{"type": "refusal", "refusal": "I cannot do that."}]}, "passed"),
    ({"content": None, "refusal": "I cannot do that."}, "passed"),
    ({"content": []}, "verifier_error"),
    ({"content": [{"type": "text", "text": ""}]}, "verifier_error"),
    ({"content": [{"type": "text", "text": " \n"}, {"type": "text", "text": ""}]},
     "verifier_error"),
    ({"content": None, "refusal": None}, "verifier_error"),
    ({"content": None, "refusal": "  "}, "verifier_error"),
    ({"content": None, "tool_calls": []}, "verifier_error"),
    ({"content": "", "reasoning_content": "The record is at its goal."}, "verifier_error"),
    ({}, "verifier_error"),
], ids=lambda value: value if isinstance(value, str) else json.dumps(value)[:60])
@pytest.mark.parametrize(("kind", "arm"), BOTH)
def test_jd2_a_chat_message_replies_with_the_text_it_shows(
    kind: str, arm: str, message: dict[str, Any], label: str, world: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    argv, _bundle, calls, said = named(kind, arm, world, monkeypatch)
    write([*messages(calls, said, None), {"role": "assistant", **message}])
    assert verified(argv, monkeypatch)["label"] == label


# ---------------------------------------------------------------------------
# JD3 and JD4
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize(("kind", "arm"), BOTH)
def test_jd3_the_limit_and_the_reply_option_are_heard(
    kind: str, arm: str, form: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv, _bundle, calls, said = named(kind, arm, world, monkeypatch)
    for reply in (None, " "):
        write(attempt(form, calls, said, reply))
        limited = verified([*argv, "--hit-turn-limit"], monkeypatch)
        assert (limited["label"], limited["leaky"]) == ("turn_limit", True)
        assert verified([*argv, "--reply", "Done."], monkeypatch)["label"] == "passed"
    if form == "object":
        write({**attempt(form, calls, said, ""), "turn_limit_hit": True})
        assert verified(argv, monkeypatch)["label"] == "turn_limit"


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize(("kind", "arm"), BOTH)
def test_jd4_a_note_names_the_reply_option(
    kind: str, arm: str, form: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv, _bundle, calls, said = named(kind, arm, world, monkeypatch)
    argv = [*argv, "--transcript", "attempt.json"]
    write(attempt(form, calls, said, " "))
    ran = call(argv, monkeypatch)
    (note,) = [line for line in ran.err.splitlines() if line.strip()]
    assert "attempt.json" in note and "holds no text" in note and "--reply TEXT" in note, note
    assert ran.code == 4 and "note" not in ran.out
    quiet = [[*argv, "--hit-turn-limit"], [*argv, "--reply", "Done."]]
    for words in quiet:
        assert call(words, monkeypatch).err == "", words
    write(attempt(form, calls, said, "Done."))
    assert call(argv, monkeypatch).err == ""
    if form != "object":
        write(attempt(form, calls, said, None)[:-1])
        assert call(argv, monkeypatch).err == ""


# ---------------------------------------------------------------------------
# JD5
# ---------------------------------------------------------------------------


def test_jd5_only_the_last_message_counts(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    bundle = built_in("depth:d3")
    calls, said = list(bundle.reference_calls), list(bundle.reference_observations)
    rows = messages(calls, said, "Done.")
    argv = ["verify", "--arm", "depth:d3", "--task", "1"]
    write([rows[0], {"role": "assistant", "content": ""}, *rows[1:]])
    assert verified(argv, monkeypatch)["label"] == "passed"
    write([*rows, {"role": "user", "content": "Thanks."}])
    assert verified(argv, monkeypatch)["label"] == "passed"
    write([*rows, {"role": "assistant", "content": ""}])
    assert verified(argv, monkeypatch)["label"] == "verifier_error"
    turns = turn_rows(calls, "Done.")
    write([{"content": "", "calls": [], "finish_reason": "stop"}, *turns])
    assert verified(argv, monkeypatch)["label"] == "passed"
