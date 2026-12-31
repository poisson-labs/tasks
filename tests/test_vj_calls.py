"""The calls `verify --transcript --json` lists, and their marks beside `test`'s `report.json`,
frozen as tests.

- **VJ3** `calls` holds the agent's calls, in order, name and arguments as sent (NaN and the
  infinities as words), as many as `tool_calls`, on all four forms; the calls a history job opens
  with are only counted.  `tool_answer` is the simulator's after the calls before it, and
  `transcript_answer` the file's.  The screen is the same for the four forms but for its
  `transcript` and `tool answers` rows.
- **VJ4** For every attempt whose `not_done` is not null, `duplicate_write` is true in the report
  exactly when some call is a `repeat`, `unasked_write` exactly when one is `already_done`,
  `other_value` or `not_asked`, and `planned` stands under a call exactly when `met_fault` is true.

What the tools answer is worked out here by `ty_support.answers` and `helpers.live_observations`,
which the older tests rest on; the report's figures are `own_figures.read`'s, which writes them.
"""

from __future__ import annotations

import dataclasses
import json
from typing import Any

import pytest

from poisson_tasks import own_figures, transcripts
from tests import ty_support as ty
from tests import vj_screen
from tests import vj_support as vj
from tests.fd5_support import World, world
from tests.helpers import live_observations
from tests.vj_proof import as_json

__all__ = ["world"]

FORMS = ("transcript", "turns", "openai", "traces")


def _attempts() -> dict[str, tuple[Any, list[vj.Call]]]:
    """Two jobs on own tools and one of the ledger's, each with calls that depend on the ones
    before them."""
    landed = vj.job("payments", "landed:l1", 1)
    ((tool, sent),) = landed.reference_calls
    two = vj.job("acme", "shape:w2", ty.seed_list()[0])
    good = [(name, dict(arguments)) for name, arguments in two.reference_calls]
    ledger = vj.job("ledger", "depth:d3", ty.seed_list()[0])
    over = [(name, dict(arguments)) for name, arguments in ledger.negative_controls["overshoot"]]
    return {
        "a refund that timed out, made three times": (landed, [(tool, dict(sent))] * 3),
        "eight steps, two of them twice": (two, [*good[:3], good[1], *good[3:], good[-1]]),
        "a ledger record, too far": (ledger, over)}


def _in(form: str, name: str) -> vj.Attempt:
    bundle, calls = _attempts()[name]
    if form == "openai":
        return vj.chat(name, bundle, calls)
    if form != "traces":
        return vj.turns(name, bundle, calls, form=form)
    made = vj.chat(name, bundle, calls)
    return dataclasses.replace(made, form="traces", document=ty.traces_row(bundle, calls, "Done."))


def _answers(bundle: Any, calls: list[vj.Call]) -> list[str]:
    if transcripts.is_own_task(bundle):
        return ty.answers(bundle, calls)
    return list(live_observations(bundle, calls))


OWN = tuple(name for name in _attempts() if "ledger" not in name)


@pytest.mark.parametrize(("form", "name"), [
    (form, name) for form in FORMS for name in _attempts()
    if form != "traces" or name in OWN])
def test_vj3_calls_holds_each_call_as_sent_with_the_tools_answer_and_the_files(
    form: str, name: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempt = _in(form, name)
    _, document = vj.show(attempt, monkeypatch)
    says = _answers(attempt.bundle, list(attempt.calls))
    assert document["form"] == form
    assert document["tool_calls"] == len(attempt.calls) == len(document["calls"])
    assert [(each["call"], each["name"], each["arguments"]) for each in document["calls"]] == [
        (number, tool, sent) for number, (tool, sent) in enumerate(attempt.calls, 1)]
    assert [each["tool_answer"] for each in document["calls"]] == says
    assert [each["transcript_answer"] for each in document["calls"]] == (
        says if form in ("openai", "traces") else [None] * len(says))
    assert [each["reached_a_tool"] for each in document["calls"]] == [True] * len(says)
    assert document["reply"] == "Done." and document["earlier_calls"] == 0


def test_vj3_the_second_refund_is_answered_after_the_first(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first call of `landed` goes through and answers a timeout; the next one is answered."""
    name = "a refund that timed out, made three times"
    _, document = vj.show(_in("transcript", name), monkeypatch)
    first, second, third = (each["tool_answer"] for each in document["calls"])
    assert "timed out" in first and "timed out" not in second + third
    assert [each["changed_a_record"] for each in document["calls"]] == [True] * 3
    assert document["calls"][0]["planned"] and not document["calls"][1]["planned"]


def _same_in_every_form(document: dict[str, Any], text: str) -> tuple[Any, ...]:
    screen = vj_screen.read(text)
    calls = [{key: value for key, value in each.items() if key != "transcript_answer"}
             for each in document["calls"]]
    return (screen.head, dict(screen.rows)["went wrong"], dict(screen.rows)["verdict"],
            screen.title, screen.entries, screen.reply, screen.wanted, calls,
            document["went_wrong"], document["not_done"])


@pytest.mark.parametrize("name", list(_attempts()))
def test_vj3_the_screen_is_the_same_for_the_forms_read_without_verifiers(
    name: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = [_same_in_every_form(*reversed(vj.show(_in(form, name), monkeypatch)))
            for form in ("transcript", "turns", "openai")]
    assert seen[0] == seen[1] == seen[2]


@pytest.mark.parametrize("name", OWN)
def test_vj3_the_screen_is_the_same_for_a_verifiers_row(
    name: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    row, chat = (_same_in_every_form(*reversed(vj.show(_in(form, name), monkeypatch)))
                 for form in ("traces", "openai"))
    assert row == chat


ODD: dict[str, Any] = {
    "payment_id": float("nan"), "amount": float("-inf"), "reason": {"a": [float("inf"), 1.0, 1]},
    "half": "x\ud800y", "none": None, "yes": True}


@pytest.mark.parametrize("form", ["transcript", "turns", "openai"])
def test_vj3_arguments_json_has_no_number_for_are_written_as_words(
    form: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = vj.job("payments", "depth:d2", 1)
    calls = [("refund_payment", ODD), ("refund_payment", [1, float("nan")]), ("no_such", "\udfff")]
    made = vj.chat("odd", bundle, calls) if form == "openai" else vj.turns(
        "odd", bundle, calls, form=form)
    _, document = vj.show(made, monkeypatch)
    held = [each["arguments"] for each in document["calls"]]
    assert json.dumps(held) == json.dumps([
        {"payment_id": "NaN", "amount": "-Infinity", "reason": {"a": ["Infinity", 1.0, 1]},
         "half": "x\\ud800y", "none": None, "yes": True}, [1, "NaN"], "\\udfff"])
    assert held == [as_json(arguments) for _, arguments in calls]


@pytest.mark.parametrize("form", ["transcript", "openai"])
def test_vj3_the_calls_a_history_job_opens_with_are_counted_and_not_listed(
    form: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = vj.job("ledger", "history:t300", ty.seed_list()[0])
    opened = [each for message in bundle.prompt for each in message.get("tool_calls") or ()]
    assert len(opened) >= 2
    calls = [("no_such_tool_at_all", {"record_id": "x"}),
             *((name, dict(arguments)) for name, arguments in bundle.reference_calls[:-1])]
    made = vj.chat("history", bundle, calls) if form == "openai" else vj.turns(
        "history", bundle, calls)
    text, document = vj.show(made, monkeypatch)
    assert document["earlier_calls"] == len(opened)
    assert [each["name"] for each in document["calls"]] == [name for name, _ in calls]
    assert [each["call"] for each in document["calls"]] == list(range(1, len(calls) + 1))
    assert (f"\nwhat the agent did, after the {len(opened)} earlier calls the job opens with\n"
            in text), text


# ---------------------------------------------------------------------------
# VJ4: beside the report
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("pool", [pool for pool in vj.POOLS if pool != "ledger"])
def test_vj4_the_marks_and_planned_agree_with_the_reports_figures(
    pool: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, int] = dict.fromkeys(("duplicate_write", "unasked_write", "met_fault"), 0)
    judged = 0
    for at in range(150, 210):
        attempt = vj.drawn(pool, at)
        if not transcripts.is_own_task(attempt.bundle):
            continue
        _, document = vj.show(attempt, monkeypatch)
        if document["not_done"] is None:
            continue
        try:
            figures = own_figures.read(attempt.bundle, attempt.calls,
                                       cut_off=attempt.limit).figures
        except OverflowError:  # the report has no figures for a call it cannot compare
            assert any(vj.HUGE in sent.values() for _, sent in attempt.calls
                       if isinstance(sent, dict)), attempt
            continue
        judged += 1
        kinds = {mark["kind"] for each in document["calls"] for mark in each["wrong"]}
        found = {
            "duplicate_write": "repeat" in kinds,
            "unasked_write": bool(kinds & {"already_done", "other_value", "not_asked"}),
            "met_fault": any(each["planned"] for each in document["calls"])}
        assert found == {key: bool(figures[key]) for key in found}, (attempt, figures, kinds)
        for key, value in found.items():
            seen[key] += value
    assert judged >= 15 and seen["duplicate_write"] >= 2 and seen["unasked_write"] >= 2, seen
    assert seen["met_fault"] >= 10 or pool not in ("planned failures", "leaky"), seen


def test_vj4_a_refused_call_that_answers_the_planned_timeout_has_not_met_it(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On `landed` the plan is a change that goes through and answers a timeout.  A refused call
    can use the timeout up: it changed nothing, so the report says the failure was never met, and
    no call carries the note."""
    attempt = vj.named()["refused under a planned timeout"]
    _, document = vj.show(attempt, monkeypatch)
    refused, made = document["calls"]
    assert "timed out" in refused["tool_answer"] and "timed out" not in made["tool_answer"]
    assert (refused["changed_a_record"], made["changed_a_record"]) == (False, True)
    figures = own_figures.read(attempt.bundle, attempt.calls, cut_off=False).figures
    assert figures["met_fault"] is False
    assert (refused["planned"], made["planned"]) == (None, None)
