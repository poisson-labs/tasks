"""The document `verify --transcript --json` prints of an attempt, frozen as tests.

**VJ6** The document is whole and holds the types and nulls below, and a strict JSON reader takes
it, pydantic's as well as Python's with the bare constants refused, with NaN, half a character and
5,000 characters in it.  Nothing in it is cut.  `unchecked` and `leave_out` are right on a tool
with a required plain-text argument and on an `arguments` job.  Every key the document had before
these has the value it had, but for the word "agent" in `sentence`; and the documents of a refusal
and of the self-check gain no key.

`tests/test_vj_sentences.py` proves the values over the whole set of attempts; here are the shapes.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests import ty_support as ty
from tests import vj_support as vj
from tests.fd5_support import World, strict_json, world
from tests.vj_proof import MARKS, REFUSALS, ROW_ONLY

__all__ = ["world"]

BEFORE = ("schema", "verdict", "sentence", "task", "task_id", "label", "strict", "leaky",
          "tool_calls", "records_changed", "form", "answers")
"""The keys the document had, in their order; on own tools, `not_compared` can follow."""
CALL_KEYS = ("call", "name", "arguments", "reached_a_tool", "tool_answer", "transcript_answer",
             "changed_a_record", "planned", "refused", "wrong")
OWN_STEP = ("tool", "arguments", "unchecked", "leave_out")
LEDGER_STEP = ("ledger", "record", "stage", "wanted")
SHAPES = (*vj.named(), *vj.KEPT)


def _mark(value: Any, kinds: tuple[str, ...] | set[str]) -> None:
    assert set(value) == {"kind", "words"} and value["kind"] in kinds, value
    assert isinstance(value["words"], str) and value["words"], value


def _shape(document: dict[str, Any], own: bool) -> None:
    """Each key the document gained: its type, and null only where it may be."""
    assert set(vj.NEW_KEYS) <= set(document)
    row = document["went_wrong"]
    assert (row is None) == (document["strict"] == "passed")
    if row is not None:
        assert set(row) == {"kind", "call", "words"}
        assert isinstance(row["words"], str) and row["words"]
        assert row["kind"] in {*MARKS, *ROW_ONLY}
        assert (row["call"] is None) == (row["kind"] in ROW_ONLY)
        assert row["call"] is None or type(row["call"]) is int
    assert isinstance(document["calls"], list)
    stopped = False
    for number, call in enumerate(document["calls"], 1):
        assert set(call) == set(CALL_KEYS), call
        assert type(call["call"]) is int and call["call"] == number
        assert isinstance(call["name"], str)
        here = any(each["kind"] == "not_comparable" for each in call["wrong"])
        assert (call["reached_a_tool"] is None) == stopped, call
        assert stopped or isinstance(call["reached_a_tool"], bool)
        assert (call["changed_a_record"] is None) == (stopped or here), call
        assert stopped or here or isinstance(call["changed_a_record"], bool)
        assert (call["tool_answer"] is None) == (not call["reached_a_tool"] or here), call
        for key in ("tool_answer", "transcript_answer", "planned"):
            assert call[key] is None or isinstance(call[key], str), call
        if call["refused"] is not None:
            _mark(call["refused"], REFUSALS)
        assert not (stopped or here) or call["refused"] is None
        assert isinstance(call["wrong"], list)
        for each in call["wrong"]:
            _mark(each, MARKS)
            assert each["kind"] not in REFUSALS or each == call["refused"]
        stopped = stopped or here
    assert document["reply"] is None or isinstance(document["reply"], str)
    assert type(document["earlier_calls"]) is int
    if document["not_done"] is None:
        assert not any(each["kind"] in REFUSALS for call in document["calls"]
                       for each in call["wrong"])
        return
    assert isinstance(document["not_done"], list)
    for step in document["not_done"]:
        assert set(step) == set(OWN_STEP if own else LEDGER_STEP), step
        if own:
            assert isinstance(step["tool"], str) and isinstance(step["arguments"], dict)
            for key in ("unchecked", "leave_out"):
                assert isinstance(step[key], list)
                assert all(isinstance(each, str) for each in step[key])
        else:
            assert all(isinstance(step[key], str) for key in ("ledger", "record", "wanted"))
            assert step["stage"] is None or isinstance(step["stage"], str)


@pytest.mark.parametrize("name", SHAPES)
def test_vj6_each_key_has_its_type_and_is_null_only_where_it_may_be(
    name: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempt = vj.named()[name] if name in vj.named() else vj.kept(name)
    _, document = vj.show(attempt, monkeypatch)
    _shape(document, own=hasattr(attempt.bundle, "set_name"))
    assert "next" not in document  # none of these files lies in a run's folder


# ---------------------------------------------------------------------------
# whole, and read by strict readers
# ---------------------------------------------------------------------------


def _hard() -> vj.Attempt:
    """An attempt with NaN, both infinities, half a character, 5,000 characters and a line break in
    its arguments, its tools' names, its answers and its reply."""
    bundle = vj.job("payments", "depth:d2", 1)
    (tool, sent), (last, more) = [(name, dict(each)) for name, each in bundle.reference_calls]
    calls: list[vj.Call] = [
        (tool, {**sent, "payment_id": "p" * 5000, "amount": float("nan")}),
        (tool, {**sent, "payment_id": "x\ud800", "high\udfff": [float("inf"), float("-inf")]}),
        ("no\ud83d", {"a": 1}), (tool, sent), (last, {**more, "account": "a\nb"})]
    return vj.chat("hard", bundle, calls, "R" * 5000 + "\ud800\n", held=[
        "h" * 5000, "half \ud800", None, vj.true_answers(bundle, calls)[3], "{\"n\": NaN}"])


def test_vj6_strict_readers_take_the_document_and_nothing_in_it_is_cut(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pydantic_core import from_json

    attempt = _hard()
    ran = vj.call([*vj.argv_of(attempt), "--json"], monkeypatch)
    document = strict_json(ran.out)
    assert from_json(ran.out, allow_inf_nan=False) == document
    assert json.loads(ran.out.encode("utf-8")) == document
    first, second, third, _, fifth = document["calls"]
    assert first["arguments"]["payment_id"] == "p" * 5000 and first["arguments"]["amount"] == "NaN"
    assert first["transcript_answer"] == "h" * 5000
    assert "p" * 5000 in first["refused"]["words"] and "NaN" in first["refused"]["words"]
    assert second["arguments"]["payment_id"] == "x\\ud800"
    assert second["arguments"]["high\\udfff"] == ["Infinity", "-Infinity"]
    assert second["transcript_answer"] == "half \\ud800" and third["name"] == "no\\ud83d"
    assert fifth["transcript_answer"] == "{\"n\": NaN}"
    assert fifth["arguments"]["account"] == "a\nb"
    assert document["reply"] == "R" * 5000 + "\\ud800\n"
    assert "… (" not in ran.out.replace(document["answers"]["difference"]["transcript"], "")


@pytest.mark.parametrize("where", ["argument", "name", "answer", "reply"])
def test_vj6_half_a_character_anywhere_does_not_stop_the_command(
    where: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A lone surrogate, which a file can hold as its escape, is written as six characters."""
    bundle = vj.job("payments", "depth:d2", 1)
    tool, sent = bundle.reference_calls[0]
    half = "\ud800"
    call = {"argument": (tool, {**sent, "payment_id": half}), "name": (tool + half, dict(sent))
            }.get(where, (tool, dict(sent)))
    attempt = vj.chat("half", bundle, [call], half if where == "reply" else "Done.",
                      held=[half] if where == "answer" else None)
    text, document = vj.show(attempt, monkeypatch)
    assert "\\ud800" in json.dumps(document).replace("\\\\", "\\") and "\\ud800" in text


# ---------------------------------------------------------------------------
# what was not done
# ---------------------------------------------------------------------------


def _with_a_required_text() -> Any:
    """A job whose change requires a plain text the verdict does not compare."""
    from poisson_tasks import arms, own
    from tests.o2_support import generator

    text = {"type": "string", "description": "Why, in words."}
    tools = [{"type": "function", "function": {
        "name": name, "description": f"{name.replace('_', ' ').capitalize()}.", "parameters": {
            "type": "object", "additionalProperties": False, "properties": more,
            "required": list(more)}}} for name, more in (
        ("get_case", {"case_id": {"type": "string", "minLength": 6, "maxLength": 6}}),
        ("close_case", {"case_id": {"type": "string", "minLength": 6, "maxLength": 6},
                        "summary": text}))]
    made = own.read_tools(json.dumps(tools).encode(), name="cases").toolset
    toolset = own.apply_effects(made, read=("get_case",), write=("close_case",))
    return generator().generate(toolset, arms.arm_from_id(
        "faults:f0", strictness="strict", generator_version=generator().GENERATOR_VERSION), 5)


def test_vj6_unchecked_names_the_required_text_the_verdict_does_not_compare(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = _with_a_required_text()
    assert bundle.reference_calls[-1][0] == "close_case"
    text, document = vj.show(vj.turns("text", bundle, []), monkeypatch)
    (step,) = document["not_done"]
    assert (step["tool"], step["unchecked"], step["leave_out"]) == ("close_case", ["summary"], [])
    assert set(step["arguments"]) == {"case_id"}
    assert text.rstrip("\n").endswith(
        f"  close_case(case_id=\"{step['arguments']['case_id']}\"), and summary, not compared")


def test_vj6_leave_out_names_what_the_request_leaves_unstated(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On `arguments`, a value the request does not state stays out; a plain text may be there."""
    bundle = vj.named()["an argument the request leaves out"].bundle
    tool, sent = bundle.reference_calls[-1]
    text, document = vj.show(vj.turns("leave", bundle, []), monkeypatch)
    step = document["not_done"][-1]
    assert step["tool"] == tool == "refund_order" and step["arguments"] == dict(sent)
    assert step["unchecked"] == []
    every = {"order_id", "amount", "reason", "method", "currency", "notify"}
    assert set(step["leave_out"]) == every - set(sent) and step["leave_out"]
    assert text.rstrip("\n").endswith(", without " + ", ".join(step["leave_out"]))


def test_vj6_on_any_other_job_nothing_has_to_stay_out(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = vj.named()["seven reasons"].bundle
    _, document = vj.show(vj.turns("none", bundle, []), monkeypatch)
    assert [step["leave_out"] for step in document["not_done"]] == [[]]


# ---------------------------------------------------------------------------
# what was there before
# ---------------------------------------------------------------------------

DOCUMENTS = json.loads((vj.FIXTURES / "before.json").read_text(encoding="utf-8"))
"""What the command printed under `--json` before the calls were listed, by attempt: written once,
at commit d4b6b12, by `python -m tests.vj_support record`, and never again."""


def _as_the_agent(sentence: str) -> str:
    return (sentence.replace("every model call it was", "every call it was")
            .replace("The model", "The agent").replace("the model", "the agent"))


@pytest.mark.parametrize("name", list(DOCUMENTS["judged"]))
def test_vj6_each_key_there_was_has_its_value_but_for_the_word_in_the_sentence(
    name: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempt = vj.named()[name] if name in vj.named() else vj.kept(name)
    _, document = vj.show(attempt, monkeypatch)
    before = DOCUMENTS["judged"][name]
    assert tuple(before)[:len(BEFORE)] == BEFORE
    want = {**before, "sentence": _as_the_agent(before["sentence"])}
    assert {key: document.get(key) for key in before} == want
    assert set(document) == {*before, *vj.NEW_KEYS}
    assert [key for key in document if key in before] == list(before)


@pytest.mark.parametrize("name", list(DOCUMENTS["refused"]))
def test_vj6_a_refusals_document_is_what_it_was(
    name: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A guard: no transcript was judged, so there is nothing to add."""
    code, document = vj.refusals(monkeypatch)[name]
    assert (code, document) == (1, DOCUMENTS["refused"][name])


def test_vj6_the_self_checks_document_gains_no_key(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A guard on its keys: its sentences say "The agent" (`test_vj_words.py`)."""
    (world.work / "job.jsonl").write_text(
        vj.task_line(vj.job("payments", "depth:d2", 1)) + "\n", encoding="utf-8")
    ran = vj.call(["verify", "--tasks", "job.jsonl", "--self-check", "--json"], monkeypatch)
    assert ran.code == 0 and list(strict_json(ran.out)) == [
        "schema", "verdict", "sentence", "task", "task_id", "holds", "reference", "wrong_answers",
        "meaning"]


def test_vj6_the_ledger_and_own_tools_say_what_is_missing_in_their_own_keys(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger = vj.job("ledger", "shape:w4", ty.seed_list()[0])
    _, document = vj.show(vj.turns("none", ledger, []), monkeypatch)
    asked = list(dict.fromkeys(sent["record_id"] for _, sent in ledger.reference_calls))
    ledgers = [name.rpartition("_")[2] for name, _ in ledger.reference_calls]
    assert [(step["ledger"], step["record"], step["stage"]) for step in document["not_done"]] == [
        (name, asked[0], None) for name in ledgers], "in the order the request names them"
