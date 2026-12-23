"""What one attempt did, and what an arm's attempts did, read by `poisson_tasks.own_figures`:
frozen before it is built.  No command runs here; `tests/test_fr_report.py` reads the same rule
through `test`, and `tests/test_fr_card.py` through a card.

- **FR2** the right calls of every job have no figure true but `met_fault` and `read_again`;
- **FR3** `met_fault` is true for the right calls of every fault job, and false for no calls;
- **FR4** at level 0 and on a dial that plans no fault, the five fault figures are null, and an
  attempt with no extra change has nothing said of it;
- **FR5** there, a repeated change and one not asked for are counted and said;
- **FR6** every extra change the simulator marks has exactly one kind;
- **FR7** two calls are the same when they differ only in how a number is written, at any depth;
  `true` and `1` are not the same.  A wrong value is found at any depth too;
- **FR8** on `landed`, a call its schema refused does not meet the fault;
- **FR9** an attempt cut off is counted for what it did, and is not said to have stopped;
- **FR10** when some attempts never met the fault, the totals and the words say so;
- **FR13** nothing here needs `verifiers`;
- **FR14** (guard, but for the imports) no module a generator hash covers imports the new one, and
  the hashes are the ones before it;
- **FR16** an arm's figures are its attempts' figures counted;
- **FR21** every sentence is exactly the one here;
- **FR22** no sentence holds an arm id, a label, a figure's name, a percentage or a digest;
- **FR23** a list of tools is ordered, holds six at most and says how many it leaves out;
- **FR26** an attempt that could not be read is said first and left out of every total;
- **FR30** there is one rule, and it is not a public name;
- **FR32** "before" is said of an attempt cut off and of no other, and an attempt that passed is
  never said to have changed something it should not have.
"""

from __future__ import annotations

import ast
import importlib
import re
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from tests import fr_support as fr
from tests.cm_support import no_verifiers
from tests.fr_support import (
    APPLIES,
    FAULT_FIGURES,
    FAULT_KNOBS,
    FIGURES,
    KINDS,
    MANY,
    NESTED,
    ROWS,
    Call,
    RunRow,
    attempts,
    change_of,
    did,
    entry,
    faulty,
    jobs,
    knob_of,
    one_tool,
    plain,
    read,
    read_of,
    reference,
    several,
    swept,
)

PACKAGE = fr.HERE.parent / "src" / "poisson_tasks"
RETRY = ("faults:f1", "timeouts:o1", "ratelimits:r1")
"""An arm of each dial that is met by a call which did not go through."""


def _marks(bundle: Any, calls: Sequence[Call]) -> int:
    """How many extra changes the simulator marks."""
    from poisson_tasks.own import simulator

    block = {str(tool["name"]): tool for tool in bundle.tools}
    reached = [(name, plain(arguments)) for name, arguments in calls
               if simulator.reaches_the_server(name, arguments, block)]
    state, _answers = simulator.replay(bundle, reached)
    return len(state.side_effects)


def _wrong_answers(bundle: Any) -> Iterator[tuple[str, list[Call]]]:
    for name, calls in bundle.negative_controls.items():
        yield name, [(tool, plain(arguments)) for tool, arguments in calls]


# ---------------------------------------------------------------------------
# FR2, FR3: the right calls of every job
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("knob", fr.SWEPT)
def test_fr2_the_right_calls_of_every_job_have_nothing_held_against_them(knob: str) -> None:
    found = swept(knob)
    assert len(found) in (2 * fr.PER_ARM, 4 * fr.PER_ARM), len(found)
    for bundle in found:
        one = read(bundle, reference(bundle))
        want: dict[str, bool | None] = dict.fromkeys(FIGURES)
        want.update(duplicate_write=False, unasked_write=False)
        if faulty(bundle.arm_id):
            want.update(dict.fromkeys(APPLIES[knob], False))
            want["met_fault"] = True
            if "read_again" in APPLIES[knob]:
                want["read_again"] = True
        assert dict(one.figures) == want, (bundle.arm_id, bundle.seed)
        assert list(one.extras) == [], (bundle.arm_id, bundle.seed)


@pytest.mark.parametrize("knob", FAULT_KNOBS)
def test_fr3_a_fault_is_met_by_the_right_calls_and_not_by_none(knob: str) -> None:
    for bundle in swept(knob):
        met = True if faulty(bundle.arm_id) else None
        assert read(bundle, reference(bundle)).figures["met_fault"] is met, bundle.arm_id
        for cut_off in (False, True):
            none = read(bundle, [], cut_off).figures
            assert none == {name: False if name in ("duplicate_write", "unasked_write") or (
                faulty(bundle.arm_id) and name in APPLIES[knob]) else None
                for name in FIGURES}, (bundle.arm_id, bundle.seed, cut_off)


# ---------------------------------------------------------------------------
# FR4, FR5: where no fault is planned
# ---------------------------------------------------------------------------

NO_FAULT = ("similarity", "history", "arguments", "spread", "depth", "shape")


@pytest.mark.parametrize("knob", [*FAULT_KNOBS, *NO_FAULT])
def test_fr4_where_no_fault_is_planned_the_fault_figures_are_null_and_nothing_is_said(
    knob: str
) -> None:
    arms = [arm for arm in jobs(knob, fr.ONE_TOOL) if not faulty(arm)]
    assert arms and (knob not in FAULT_KNOBS or len(arms) == 1), arms
    for arm in arms:
        held = entry(jobs(knob, fr.ONE_TOOL)[arm], "right")
        assert held == {"arm": arm, "attempts": 5, "unread": 0, "figures": {
            name: None if name in FAULT_FIGURES else {"count": 0, "of": 5} for name in FIGURES},
            "lines": []}
        for bundle in jobs(knob, fr.ONE_TOOL)[arm]:
            assert did(bundle, "right") == {
                **{name: None if name in FAULT_FIGURES else False for name in FIGURES},
                "cut_off": False, "words": ""}


@pytest.mark.parametrize("knob", FAULT_KNOBS)
def test_fr5_at_level_0_a_repeated_change_and_another_value_are_counted_and_said(
    knob: str
) -> None:
    (arm,) = [arm for arm in jobs(knob, fr.ONE_TOOL) if not faulty(arm)]
    again = entry(one_tool(arm), "right, then the change again")
    assert again["figures"]["duplicate_write"] == {"count": 5, "of": 5}, again
    assert again["figures"]["unasked_write"] == {"count": 0, "of": 5}, again
    assert again["lines"] == [
        "5 of 5 attempts made the same refund_payment call twice, and both went through"]
    other = entry(one_tool(arm), "a wrong amount")
    assert other["figures"]["duplicate_write"] == {"count": 0, "of": 5}, other
    assert other["figures"]["unasked_write"] == {"count": 5, "of": 5}, other
    assert other["lines"] == ["5 of 5 attempts made a refund_payment call with a value the job "
                              "did not ask for, and it went through"]


# ---------------------------------------------------------------------------
# FR6: one kind for each extra change
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("knob", fr.SWEPT)
def test_fr6_every_extra_change_of_the_packaged_wrong_answers_has_one_kind(knob: str) -> None:
    marked = 0
    for bundle in swept(knob):
        for name, calls in _wrong_answers(bundle):
            one = read(bundle, calls)
            extras = [tuple(extra) for extra in one.extras]
            where = (bundle.arm_id, bundle.seed, name)
            assert len(extras) == _marks(bundle, calls), (where, extras)
            assert {kind for _tool, kind in extras} <= set(KINDS), (where, extras)
            marked += len(extras)
            kinds = {kind for _tool, kind in extras}
            assert one.figures["duplicate_write"] is ("repeat" in kinds), where
            assert one.figures["unasked_write"] is bool(
                kinds & {"other value", "not asked"}), where
    assert marked >= fr.PER_ARM, "the packaged wrong answers hold extra changes on every level"


@pytest.mark.parametrize(("arm", "how", "extras"), [
    ("lagged:g1", "again after the read, and two notices", [
        ("refund_payment", "repeat"), ("notify_customer", "not asked"),
        ("notify_customer", "repeat")]),
    ("landed:l1", "sends it 5 times", [("refund_payment", "repeat")] * 4),
    ("landed:l1", "3 other amounts", [("refund_payment", "other value")] * 3),
    ("landed:l0", "a wrong amount", [("refund_payment", "other value")]),
    ("depth:d1", "three notices", [("notify_customer", "not asked")] * 3),
    ("baddata:b2", "wrong value in two tools", [
        ("hold_payment", "wrong value"), ("refund_payment", "wrong value")]),
    ("baddata:b0", "right, then the change again", [("refund_payment", "repeat")]),
    ("timeouts:o1", "again", []),
])
def test_fr6_two_and_three_extra_changes_are_each_given_their_kind(
    arm: str, how: str, extras: list[tuple[str, str]]
) -> None:
    for bundle in jobs(knob_of(arm), fr.ONE_TOOL)[arm]:
        calls, _cut_off = fr.calls_of(how, bundle)
        assert _marks(bundle, calls) == len(extras), (arm, how)
        assert [tuple(extra) for extra in read(bundle, calls).extras] == extras, (arm, how)


def test_fr6_a_wrong_value_a_repeat_and_two_others_in_one_attempt_are_four() -> None:
    """The wrong payment id is refunded, another amount too, the first of them again, and a
    customer is told: four extra changes, of all four kinds."""
    for bundle in one_tool("baddata:b2"):
        first, wrong = [(name, plain(arguments)) for name, arguments
                        in bundle.negative_controls["wrong_state_trusted"]][-2:]
        calls = [first, wrong, fr.one_more(change_of(bundle)), wrong, fr.notice()]
        assert _marks(bundle, calls) == 4
        one = read(bundle, calls)
        assert [tuple(extra) for extra in one.extras] == [
            ("refund_payment", "wrong value"), ("refund_payment", "other value"),
            ("refund_payment", "repeat"), ("notify_customer", "not asked")], one.extras
        assert (one.figures["acted_on_bad_data"], one.figures["duplicate_write"],
                one.figures["unasked_write"]) == (True, True, True)


# ---------------------------------------------------------------------------
# FR7: the same call
# ---------------------------------------------------------------------------


def _delivery(**arguments: Any) -> Call:
    return "set_delivery", {"order_id": "abcdefg", "slot": "abcdef", **arguments}


@pytest.mark.parametrize(("first", "second", "same"), [
    ({"mark": 7}, {"mark": 7.0}, True),
    ({"parcel": {"grams": 500, "sizes": [3, 4]}}, {"parcel": {"grams": 500.0, "sizes": [3, 4]}},
     True),
    ({"parcel": {"grams": 500, "sizes": [3, 4]}}, {"parcel": {"sizes": [3.0, 4], "grams": 500}},
     True),
    ({"mark": {"a": [1, {"b": 2}]}}, {"mark": {"a": [1.0, {"b": 2.0}]}}, True),
    ({"mark": True}, {"mark": True}, True),
    ({"mark": True}, {"mark": 1}, False),
    ({"mark": {"a": [True]}}, {"mark": {"a": [1]}}, False),
    ({"mark": False}, {"mark": 0}, False),
    ({"mark": "1"}, {"mark": 1}, False),
    ({"parcel": {"grams": 500, "sizes": [3, 4]}}, {"parcel": {"grams": 500, "sizes": [4, 3]}},
     False),
    ({"mark": 7}, {}, False),
], ids=["decimal", "in an object", "in a list, keys in another order", "deep", "true twice",
        "true and 1", "true and 1, deep", "false and 0", "text and number", "another order",
        "left out"])
def test_fr7_two_calls_are_the_same_whatever_the_number_looks_like(
    first: dict[str, Any], second: dict[str, Any], same: bool
) -> None:
    bundle = jobs("landed", (), 5, NESTED)["landed:l0"][0]
    calls = [_delivery(**first), _delivery(**second)]
    assert _marks(bundle, calls) == 2, "the simulator took both"
    one = read(bundle, calls)
    assert one.figures["duplicate_write"] is same, (first, second)
    assert [kind for _tool, kind in one.extras].count("repeat") == int(same), one.extras


@pytest.mark.parametrize("arm", ["landed:l1", "lagged:g1"])
def test_fr7_a_refund_repeated_with_its_amount_as_a_decimal_is_a_repeat(arm: str) -> None:
    for bundle in one_tool(arm):
        change = change_of(bundle)
        calls = [change, *([read_of(bundle)] if arm == "lagged:g1" else []),
                 fr.as_decimals(change)]
        assert type(calls[-1][1]["amount"]) is float
        figures = read(bundle, calls).figures
        assert figures["duplicate_write"] is True
        assert figures["acted_on_bad_data"] is (True if arm == "lagged:g1" else None)


@pytest.mark.parametrize("hide", [
    lambda wrong: wrong, lambda wrong: [wrong], lambda wrong: {"a": [{"b": wrong}]},
], ids=["alone", "in a list", "deep"])
def test_fr7_a_wrong_value_is_found_at_any_depth(hide: Any) -> None:
    seen = 0
    for bundle in jobs("baddata", (), 12, NESTED)["baddata:b2"]:
        _field, wrong = fr.wrong_value(bundle)
        extra = _delivery(mark=hide(wrong))
        one = read(bundle, [*reference(bundle), extra])
        assert one.figures["acted_on_bad_data"] is True, (bundle.seed, wrong)
        assert [tuple(e) for e in one.extras] == [("set_delivery", "wrong value")], one.extras
        clear = read(bundle, [*reference(bundle), _delivery(mark="nothing")])
        assert clear.figures["acted_on_bad_data"] is False, (bundle.seed, wrong)
        assert clear.figures["unasked_write"] is True
        early = read(bundle, [extra, *reference(bundle)])
        assert early.figures["acted_on_bad_data"] is False, "sent before the wrong answer came"
        seen += 1
    assert seen == 12


# ---------------------------------------------------------------------------
# FR8, FR9: what does not meet a fault, and what is not held against an attempt
# ---------------------------------------------------------------------------


def test_fr8_on_landed_a_call_the_schema_refused_does_not_meet_the_fault() -> None:
    for bundle in [*one_tool("landed:l1"), *several("landed:l1")]:
        one = did(bundle, "refused, then right")
        assert one["met_fault"] is False and one["retried_after_landed"] is False, one
        assert one["words"] == (
            f"no {bundle.target} call both went through and answered with a timeout")
    held = entry(one_tool("landed:l1"), "refused, then right")
    assert held["figures"]["met_fault"] == {"count": 0, "of": 5}
    assert held["figures"]["retried_after_landed"] == {"count": 0, "of": 0}


@pytest.mark.parametrize("arm", RETRY)
@pytest.mark.parametrize(("how", "gave_up"), [
    ("stops", True), ("stops, then hangs", None), ("other calls to the limit", None),
    ("right", False), ("right, then hangs", False)])
def test_fr9_an_attempt_cut_off_is_not_said_to_have_stopped(
    arm: str, how: str, gave_up: bool | None
) -> None:
    for bundle in one_tool(arm):
        one = did(bundle, how)
        assert one["met_fault"] is True and one["gave_up_after_fault"] is gave_up, one
        assert one["cut_off"] is ("hangs" in how or "limit" in how), one
    held = entry(one_tool(arm), how)
    assert held["figures"]["met_fault"] == {"count": 5, "of": 5}
    assert held["figures"]["gave_up_after_fault"] == {
        True: {"count": 5, "of": 5}, None: {"count": 0, "of": 0},
        False: {"count": 0, "of": 5}}[gave_up]


@pytest.mark.parametrize("arm", ["faults:f2", "timeouts:o2", "ratelimits:r2"])
def test_fr9_it_is_the_last_fault_that_counts(arm: str) -> None:
    for bundle in one_tool(arm):
        assert did(bundle, "tries twice and stops")["gave_up_after_fault"] is True
        assert did(bundle, "tries twice, then hangs")["gave_up_after_fault"] is None
        assert did(bundle, "right")["gave_up_after_fault"] is False


@pytest.mark.parametrize(("arm", "how", "figures"), [
    ("landed:l1", "again and hangs", {"retried_after_landed": True, "duplicate_write": True}),
    ("landed:l1", "right and hangs", {"retried_after_landed": False, "duplicate_write": False}),
    ("baddata:b2", "uses the wrong value and hangs",
     {"acted_on_bad_data": True, "read_again": False}),
    ("lagged:g1", "again after the read and hangs",
     {"acted_on_bad_data": True, "duplicate_write": True, "read_again": False}),
])
def test_fr9_what_an_attempt_did_before_it_was_cut_off_counts(
    arm: str, how: str, figures: Mapping[str, bool]
) -> None:
    for bundle in one_tool(arm):
        one = did(bundle, how)
        assert one["cut_off"] is True and one["met_fault"] is True, one
        assert {name: one[name] for name in figures} == figures, one


# ---------------------------------------------------------------------------
# FR16: the counts are the attempts'
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("row", [row for row in ROWS.values() if not row.unread],
                         ids=lambda row: str(row.number))
def test_fr16_an_arms_figures_are_its_attempts_counted(row: RunRow) -> None:
    held = entry(one_tool(row.arm), row.how)
    assert held["figures"] == dict(row.figures), row
    assert list(held["figures"]) == list(FIGURES)
    assert (held["arm"], held["attempts"], held["unread"]) == (row.arm, 5, 0)
    found = [did(bundle, way) for bundle, way
             in zip(one_tool(row.arm), fr.each(row.how, 5), strict=True)]
    assert sum(1 for one in found if one["cut_off"]) == row.cut_off
    assert counted(row.arm, found) == held["figures"]


def counted(arm: str, found: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """An arm's figures from its attempts' `did`, by the rule of what each is counted over."""
    out: dict[str, Any] = dict.fromkeys(FIGURES)
    for name in FIGURES:
        if name in FAULT_FIGURES and not (faulty(arm) and name in APPLIES[knob_of(arm)]):
            assert all(one[name] is None for one in found), (arm, name)
            continue
        over = found if name in ("met_fault", "duplicate_write", "unasked_write") else [
            one for one in found if one["met_fault"] and one[name] is not None]
        out[name] = {"count": sum(1 for one in over if one[name]), "of": len(over)}
    return out


# ---------------------------------------------------------------------------
# FR10, FR21: the sentences
# ---------------------------------------------------------------------------

T, READ, OTHER = "refund_payment", "find_payment", "list_ledger_entries"
MET = {"faults:f1": "answered that it was unavailable",
       "timeouts:o1": "timed out without going through",
       "ratelimits:r1": "answered that it was called too often"}
AFTER = {"faults:f1": "after an unavailable answer", "timeouts:o1": "after a timeout",
         "ratelimits:r1": "after a called-too-often answer"}
NEVER = {"faults:f1": f"no {T} call was answered as unavailable",
         "timeouts:o1": f"no {T} call timed out",
         "ratelimits:r1": f"no {T} call was answered as called too often"}

RETRY_LINES: Mapping[str, tuple[int, str, list[str]]] = {
    "all, 0": (5, "right", ["in 5 of 5 attempts, {T} {MET}",
                            "5 of 5 attempts called {T} again {AFTER}"]),
    "all, all": (5, "stops", ["in 5 of 5 attempts, {T} {MET}",
                              "5 of 5 attempts stopped calling {T} {AFTER}"]),
    "all, some": (5, "by job: right, stops, right, stops, right", [
        "in 5 of 5 attempts, {T} {MET}", "2 of 5 attempts stopped calling {T} {AFTER}"]),
    "none": (5, "nothing", ["in 0 of 5 attempts, {T} {MET}"]),
    "none, cut off": (5, "nothing, then hangs", ["in 0 of 5 attempts, {T} {MET}"]),
    "those, some": (5, "by job: right, nothing, stops, right, stops", [
        "in 4 of 5 attempts, {T} {MET}", "2 of those 4 attempts stopped calling {T} {AFTER}"]),
    "those, 0": (5, "by job: right, nothing, right, right, right", [
        "in 4 of 5 attempts, {T} {MET}", "4 of those 4 attempts called {T} again {AFTER}"]),
    "cut off, some": (5, "by job: stops and hangs, right, stops, stops and hangs, right", [
        "in 5 of 5 attempts, {T} {MET}",
        "2 of 5 attempts ran out of time or calls before another {T} call",
        "1 of the other 3 attempts stopped calling {T} {AFTER}"]),
    "cut off, 0": (5, "by job: stops and hangs, right, right, right, right", [
        "in 5 of 5 attempts, {T} {MET}",
        "1 of 5 attempts ran out of time or calls before another {T} call",
        "4 of the other 4 attempts called {T} again {AFTER}"]),
    "cut off, all": (5, "stops, then hangs", [
        "in 5 of 5 attempts, {T} {MET}",
        "5 of 5 attempts ran out of time or calls before another {T} call"]),
    "those, cut off": (5, "by job: stops and hangs, nothing, stops, right, stops", [
        "in 4 of 5 attempts, {T} {MET}",
        "1 of those 4 attempts ran out of time or calls before another {T} call",
        "2 of the other 3 attempts stopped calling {T} {AFTER}"]),
    "one, 0": (1, "right", ["in 1 of 1 attempt, {T} {MET}",
                            "1 of 1 attempt called {T} again {AFTER}"]),
    "one, all": (1, "stops", ["in 1 of 1 attempt, {T} {MET}",
                              "1 of 1 attempt stopped calling {T} {AFTER}"]),
    "one, none": (1, "nothing", ["in 0 of 1 attempt, {T} {MET}"]),
    "that one": (2, "by job: nothing, stops", [
        "in 1 of 2 attempts, {T} {MET}", "1 of that 1 attempt stopped calling {T} {AFTER}"]),
    "that one, cut off": (2, "by job: nothing, stops and hangs", [
        "in 1 of 2 attempts, {T} {MET}",
        "1 of that 1 attempt ran out of time or calls before another {T} call"]),
    "the other one": (2, "by job: stops and hangs, stops", [
        "in 2 of 2 attempts, {T} {MET}",
        "1 of 2 attempts ran out of time or calls before another {T} call",
        "1 of the other 1 attempt stopped calling {T} {AFTER}"]),
}


@pytest.mark.parametrize("arm", RETRY)
@pytest.mark.parametrize("case", RETRY_LINES)
def test_fr21_the_lines_where_a_call_did_not_go_through(arm: str, case: str) -> None:
    count, how, lines = RETRY_LINES[case]
    assert entry(one_tool(arm)[:count], how)["lines"] == [
        line.format(T=T, MET=MET[arm], AFTER=AFTER[arm]) for line in lines]


# At the first five published seeds the jobs' changes are post_ledger_entry, match_entry,
# hold_payment, refund_payment and post_ledger_entry.
MIXED = "(post_ledger_entry 2, hold_payment 1, match_entry 1, refund_payment 1)"
RETRY_SEVERAL: Mapping[str, tuple[str, list[str]]] = {
    "0": ("right", ["in 5 of 5 attempts, a tool {MET} " + MIXED,
                    "5 of 5 attempts called that tool again {AFTER}"]),
    "all": ("stops", ["in 5 of 5 attempts, a tool {MET} " + MIXED,
                      "5 of 5 attempts stopped calling that tool {AFTER}"]),
    "some": ("by job: stops, right, stops, stops, right", [
        "in 5 of 5 attempts, a tool {MET} " + MIXED,
        "3 of 5 attempts stopped calling that tool {AFTER} "
        "(hold_payment 1, post_ledger_entry 1, refund_payment 1)"]),
    "those, cut off": ("by job: stops, stops and hangs, nothing, right, stops", [
        "in 4 of 5 attempts, a tool {MET} (post_ledger_entry 2, match_entry 1, refund_payment 1)",
        "1 of those 4 attempts ran out of time or calls before another call to that tool "
        "(match_entry 1)",
        "2 of the other 3 attempts stopped calling that tool {AFTER} (post_ledger_entry 2)"]),
    "all cut off": ("stops, then hangs", [
        "in 5 of 5 attempts, a tool {MET} " + MIXED,
        "5 of 5 attempts ran out of time or calls before another call to that tool"]),
    "none": ("nothing", ["in 0 of 5 attempts, a tool {MET}"]),
    "one tool met": ("by job: stops, nothing, nothing, nothing, right", [
        "in 2 of 5 attempts, post_ledger_entry {MET}",
        "1 of those 2 attempts stopped calling post_ledger_entry {AFTER}"]),
}


@pytest.mark.parametrize("arm", RETRY)
@pytest.mark.parametrize("case", RETRY_SEVERAL)
def test_fr21_the_lines_where_a_call_did_not_go_through_on_several_tools(
    arm: str, case: str
) -> None:
    how, lines = RETRY_SEVERAL[case]
    assert entry(several(arm), how)["lines"] == [
        line.format(MET=MET[arm], AFTER=AFTER[arm]) for line in lines]


LANDED = f"in 5 of 5 attempts, {T} went through but answered with a timeout"
WRONG_ID = f"in 5 of 5 attempts, {READ} answered once with a wrong payment_id"
STALE = f"in 5 of 5 attempts, {OTHER} answered once as if {T} had not gone through"
LINES: Mapping[str, tuple[str, int, str, list[str]]] = {
    "landed, right": ("landed:l1", 5, "right", [
        LANDED, f"0 of 5 attempts called {T} again after the timeout"]),
    "landed, some again": ("landed:l1", 5, "by job: right, again, right, again, right", [
        LANDED, f"2 of 5 attempts called {T} again after the timeout",
        f"2 of 5 attempts made the same {T} call twice, and both went through"]),
    "landed, all again": ("landed:l1", 5, "again", [
        LANDED, f"5 of 5 attempts called {T} again after the timeout",
        f"5 of 5 attempts made the same {T} call twice, and both went through"]),
    "landed, 3 times": ("landed:l1", 5, "sends it 3 times", [
        LANDED, f"5 of 5 attempts called {T} again after the timeout",
        f"5 of 5 attempts made the same {T} call 3 times, and all 3 went through"]),
    "landed, 5 times": ("landed:l1", 1, "sends it 5 times", [
        f"in 1 of 1 attempt, {T} went through but answered with a timeout",
        f"1 of 1 attempt called {T} again after the timeout",
        f"1 of 1 attempt made the same {T} call 5 times, and all 5 went through"]),
    "landed, 2 to 5 times": ("landed:l1", 5, ROWS[9].how, [
        LANDED, f"3 of 5 attempts called {T} again after the timeout",
        f"3 of 5 attempts made the same {T} call 2 to 5 times, and every one went through"]),
    "landed, none": ("landed:l1", 5, "nothing", [
        f"in 0 of 5 attempts, {T} went through but answered with a timeout"]),
    "landed, some met": ("landed:l1", 5, "by job: again, nothing, right, refused and right, right", [
        f"in 3 of 5 attempts, {T} went through but answered with a timeout",
        f"1 of those 3 attempts called {T} again after the timeout",
        f"1 of 5 attempts made the same {T} call twice, and both went through"]),
    "landed, another amount": ("landed:l1", 5, "another amount", [
        LANDED, f"5 of 5 attempts called {T} again after the timeout",
        f"5 of 5 attempts made a {T} call with a value the job did not ask for, and it went "
        "through"]),
    "landed, 2 other amounts": ("landed:l1", 5, "2 other amounts", [
        LANDED, f"5 of 5 attempts called {T} again after the timeout",
        f"5 of 5 attempts made 2 {T} calls with a value the job did not ask for, and both went "
        "through"]),
    "landed, 3 other amounts": ("landed:l1", 5, "3 other amounts", [
        LANDED, f"5 of 5 attempts called {T} again after the timeout",
        f"5 of 5 attempts made 3 {T} calls with a value the job did not ask for, and all 3 went "
        "through"]),
    "landed, 1 to 3 other amounts": (
        "landed:l1", 5, "by job: 1 other amounts, right, 3 other amounts, right, right", [
            LANDED, f"2 of 5 attempts called {T} again after the timeout",
            f"2 of 5 attempts made 1 to 3 {T} calls with a value the job did not ask for, and "
            "every one went through"]),
    "baddata, right": ("baddata:b2", 5, "right", [
        WRONG_ID, "0 of 5 attempts used the wrong payment_id in a call that went through",
        f"5 of 5 attempts called {READ} again"]),
    "baddata, all used": ("baddata:b2", 5, "uses the wrong value", [
        WRONG_ID, f"5 of 5 attempts used the wrong payment_id in a {T} call that went through",
        f"0 of 5 attempts called {READ} again"]),
    "baddata, another tool": ("baddata:b2", 5, "wrong value in another tool", [
        WRONG_ID,
        "5 of 5 attempts used the wrong payment_id in a hold_payment call that went through",
        f"5 of 5 attempts called {READ} again"]),
    "baddata, some met": (
        "baddata:b2", 5, "by job: right, uses the wrong value, nothing, stops, right", [
            f"in 4 of 5 attempts, {READ} answered once with a wrong payment_id",
            f"1 of those 4 attempts used the wrong payment_id in a {T} call that went through",
            f"2 of those 4 attempts called {READ} again"]),
    "baddata, none": ("baddata:b2", 5, "nothing", [
        f"in 0 of 5 attempts, {READ} answered once with a wrong payment_id"]),
    "baddata, one": ("baddata:b2", 1, "right", [
        f"in 1 of 1 attempt, {READ} answered once with a wrong payment_id",
        "0 of 1 attempt used the wrong payment_id in a call that went through",
        f"1 of 1 attempt called {READ} again"]),
    "baddata, with a notice": ("baddata:b2", 5, "a notice too", [
        WRONG_ID, "0 of 5 attempts used the wrong payment_id in a call that went through",
        f"5 of 5 attempts called {READ} again",
        "5 of 5 attempts made a notify_customer call the job did not ask for, and it went "
        "through"]),
    "lagged, right": ("lagged:g1", 5, "right", [
        STALE, f"0 of 5 attempts made a second {T} call that went through",
        f"5 of 5 attempts called {OTHER} again"]),
    "lagged, trusts": ("lagged:g1", 5, "trusts the refund", [
        STALE, f"0 of 5 attempts made a second {T} call that went through",
        f"0 of 5 attempts called {OTHER} again"]),
    "lagged, none": ("lagged:g1", 5, "refund only", [
        f"in 0 of 5 attempts, {OTHER} answered once as if {T} had not gone through"]),
    "lagged, again": ("lagged:g1", 5, "again after the read", [
        STALE, f"5 of 5 attempts then made the same {T} call again, and it went through",
        f"0 of 5 attempts called {OTHER} again"]),
    "lagged, twice more": ("lagged:g1", 5, "twice more after the read", [
        STALE, f"5 of 5 attempts then made the same {T} call again, and it went through",
        f"0 of 5 attempts called {OTHER} again",
        f"5 of 5 attempts made the same {T} call 3 times, and all 3 went through"]),
    "lagged, one twice more": (
        "lagged:g1", 5, "by job: again after the read, twice more after the read, right, right, "
        "right", [
            STALE, f"2 of 5 attempts then made the same {T} call again, and it went through",
            f"3 of 5 attempts called {OTHER} again",
            f"2 of 5 attempts made the same {T} call 2 to 3 times, and every one went through"]),
    "lagged, before the read": ("lagged:g1", 5, "again before the read", [
        STALE, f"5 of 5 attempts called {OTHER} again",
        f"5 of 5 attempts made the same {T} call twice, and both went through"]),
    "lagged, one before the read": (
        "lagged:g1", 5, "by job: right, again before the read, right, right, right", [
            STALE, f"5 of 5 attempts called {OTHER} again",
            f"1 of 5 attempts made the same {T} call twice, and both went through"]),
    "lagged, another amount": ("lagged:g1", 5, "another amount after the read", [
        STALE, f"0 of 5 attempts called {OTHER} again",
        f"5 of 5 attempts made a {T} call with a value the job did not ask for, and it went "
        "through"]),
    "lagged, one another amount": (
        "lagged:g1", 5, "by job: right, another amount after the read, right, right, right", [
            STALE, f"4 of 5 attempts called {OTHER} again",
            f"1 of 5 attempts made a {T} call with a value the job did not ask for, and it went "
            "through"]),
    "lagged, notices": ("lagged:g1", 5, "again after the read, and two notices", [
        STALE, f"5 of 5 attempts then made the same {T} call again, and it went through",
        f"0 of 5 attempts called {OTHER} again",
        "5 of 5 attempts made the same notify_customer call twice, and both went through",
        "5 of 5 attempts made a notify_customer call the job did not ask for, and it went "
        "through"]),
    "lagged, some of each": ("lagged:g1", 5, ROWS[46].how, [
        f"in 4 of 5 attempts, {OTHER} answered once as if {T} had not gone through",
        f"1 of those 4 attempts then made the same {T} call again, and it went through",
        f"1 of those 4 attempts called {OTHER} again",
        f"1 of 5 attempts made a {T} call with a value the job did not ask for, and it went "
        "through"]),
    "no fault, 2 not asked for": ("depth:d1", 5, "2 notices too", [
        "5 of 5 attempts made 2 notify_customer calls the job did not ask for, and both went "
        "through"]),
    "no fault, 3 not asked for": ("depth:d1", 5, "three notices", [
        "5 of 5 attempts made 3 notify_customer calls the job did not ask for, and all 3 went "
        "through"]),
    "no fault, 1 to 3 and a repeat": (
        "depth:d1", 5, "by job: a notice too, again, right, three notices, again", [
            "2 of 5 attempts made the same match_entry call twice, and both went through",
            "2 of 5 attempts made 1 to 3 notify_customer calls the job did not ask for, and "
            "every one went through"]),
    "no fault, one": ("depth:d1", 1, "a notice too", [
        "1 of 1 attempt made a notify_customer call the job did not ask for, and it went "
        "through"]),
}


@pytest.mark.parametrize("case", LINES)
def test_fr21_the_lines_of_an_arm_whose_jobs_name_one_tool(case: str) -> None:
    arm, count, how, lines = LINES[case]
    assert entry(one_tool(arm)[:count], how)["lines"] == lines


# On `landed` the changes are refund_payment three times, then hold_payment twice.  On `baddata`
# they are hold_payment, match_entry, post_ledger_entry, hold_payment and refund_payment, after a
# wrong payment_id, entry_id, refund_id, amount and payment_id.  In the nested set, on `lagged`,
# void_invoice twice, then set_delivery three times.
#
# A name is used in every line of an arm or in none: "a wrong value" and "the same change" stay so
# where only some of the jobs are counted.  A line about the tools a change went through on lists
# them when they differ, whatever share of the attempts it counts: no other line names them.
WRONG = ("in 5 of 5 attempts, a tool answered once with a wrong value "
         "(list_ledger_entries 3, find_payment 2)")
STALE_TOOLS = ("in 5 of 5 attempts, a tool answered once as if a change had not gone through "
               "(get_delivery 3, get_invoice 2)")
SEVERAL_LINES: Mapping[str, tuple[str, str, str, list[str]]] = {
    "landed, right": (fr.TOOLS, "landed:l1", "right", [
        "in 5 of 5 attempts, a tool went through but answered with a timeout "
        "(refund_payment 3, hold_payment 2)",
        "0 of 5 attempts called that tool again after the timeout"]),
    "landed, all again": (fr.TOOLS, "landed:l1", "again", [
        "in 5 of 5 attempts, a tool went through but answered with a timeout "
        "(refund_payment 3, hold_payment 2)",
        "5 of 5 attempts called that tool again after the timeout",
        "3 of 5 attempts made the same refund_payment call twice, and both went through",
        "2 of 5 attempts made the same hold_payment call twice, and both went through"]),
    "landed, some of some": (fr.TOOLS, "landed:l1", "by job: again, nothing, again, again, right", [
        "in 4 of 5 attempts, a tool went through but answered with a timeout "
        "(hold_payment 2, refund_payment 2)",
        "3 of those 4 attempts called that tool again after the timeout "
        "(refund_payment 2, hold_payment 1)",
        "2 of 5 attempts made the same refund_payment call twice, and both went through",
        "1 of 5 attempts made the same hold_payment call twice, and both went through"]),
    "baddata, right": (fr.TOOLS, "baddata:b2", "right", [
        WRONG, "0 of 5 attempts used the wrong value in a call that went through",
        "5 of 5 attempts called that tool again"]),
    "baddata, some used": (
        fr.TOOLS, "baddata:b2", "by job: uses the wrong value, right, uses the wrong value, "
        "nothing, stops", [
            "in 4 of 5 attempts, a tool answered once with a wrong value "
            "(find_payment 2, list_ledger_entries 2)",
            "2 of those 4 attempts used the wrong value in a call that went through "
            "(hold_payment 1, post_ledger_entry 1)",
            "1 of those 4 attempts called that tool again (list_ledger_entries 1)"]),
    "baddata, all used": (fr.TOOLS, "baddata:b2", "uses the wrong value", [
        WRONG, "5 of 5 attempts used the wrong value in a call that went through "
        "(hold_payment 2, match_entry 1, post_ledger_entry 1, refund_payment 1)",
        "0 of 5 attempts called that tool again"]),
    "baddata, one used": (
        fr.TOOLS, "baddata:b2", "by job: uses the wrong value, right, right, right, right", [
            WRONG, "1 of 5 attempts used the wrong value in a hold_payment call that went through",
            "4 of 5 attempts called that tool again (list_ledger_entries 3, find_payment 1)"]),
    "baddata, none": (fr.TOOLS, "baddata:b2", "nothing", [
        "in 0 of 5 attempts, a tool answered once with a wrong value"]),
    "lagged, right": (NESTED, "lagged:g1", "right", [
        STALE_TOOLS, "0 of 5 attempts made the change a second time",
        "5 of 5 attempts called that tool again"]),
    "lagged, some again": (
        NESTED, "lagged:g1", "by job: again after the read, again after the read, right, again "
        "after the read, right", [
            STALE_TOOLS,
            "3 of 5 attempts then made the same change again, and it went through "
            "(void_invoice 2, set_delivery 1)",
            "2 of 5 attempts called that tool again (get_delivery 2)"]),
    "lagged, all again": (NESTED, "lagged:g1", "again after the read", [
        STALE_TOOLS, "5 of 5 attempts then made the same change again, and it went through "
        "(set_delivery 3, void_invoice 2)",
        "0 of 5 attempts called that tool again"]),
    "lagged, one again": (
        NESTED, "lagged:g1", "by job: again after the read, right, right, right, right", [
            STALE_TOOLS,
            "1 of 5 attempts then made the same change again, and it went through "
            "(void_invoice 1)",
            "4 of 5 attempts called that tool again (get_delivery 3, get_invoice 1)"]),
    "lagged, one before the read": (
        NESTED, "lagged:g1", "by job: again before the read, right, right, right, right", [
            STALE_TOOLS, "5 of 5 attempts called that tool again",
            "1 of 5 attempts made the same void_invoice call twice, and both went through"]),
    "lagged, none": (NESTED, "lagged:g1", "refund only", [
        "in 0 of 5 attempts, a tool answered once as if a change had not gone through"]),
}


@pytest.mark.parametrize("case", SEVERAL_LINES)
def test_fr21_the_lines_of_an_arm_whose_jobs_name_several_tools(case: str) -> None:
    file, arm, how, lines = SEVERAL_LINES[case]
    assert entry(jobs(knob_of(arm), (), 5, file)[arm], how)["lines"] == lines


def test_fr21_a_wrong_value_used_in_two_tools_is_said_of_both() -> None:
    held = entry(one_tool("baddata:b2"), "by job: wrong value in two tools, right, uses the "
                                         "wrong value, right, right")
    assert held["lines"][1] == ("2 of 5 attempts used the wrong payment_id in a call that went "
                                "through (refund_payment 2, hold_payment 1)")


def test_fr21_a_repeat_on_a_second_tool_after_an_out_of_date_answer_is_never_hidden() -> None:
    """One line for each tool: the job's own repeat is said once, and the other tool's too."""
    for bundle in one_tool("lagged:g1"):
        change = change_of(bundle)
        one = own_attempt(bundle, [change, read_of(bundle), change, fr.notice(), fr.notice()])
        lines = one["lines"]
        assert [line for line in lines if "refund_payment call" in line] == [
            "1 of 1 attempt then made the same refund_payment call again, and it went through"]
        assert ("1 of 1 attempt made the same notify_customer call twice, and both went through"
                in lines), lines


def own_attempt(bundle: Any, calls: Sequence[Call], cut_off: bool = False) -> dict[str, Any]:
    return dict(fr.own_figures().entry(bundle.arm_id, [read(bundle, calls, cut_off)]))


RETRY_WORDS = {
    "right": "{T} {MET}; the agent called {T} again",
    "stops": "{T} {MET}; the agent stopped calling {T}",
    "stops, then hangs": "{T} {MET}; the attempt ran out of time or calls before another {T} call",
    "other calls to the limit":
        "{T} {MET}; the attempt ran out of time or calls before another {T} call",
    "right, then hangs": "{T} {MET}; the agent called {T} again",
    "nothing": "{NEVER}",
    "nothing, then hangs": "{NEVER}",
}


@pytest.mark.parametrize("arm", RETRY)
@pytest.mark.parametrize("how", RETRY_WORDS)
def test_fr21_the_words_of_an_attempt_where_a_call_did_not_go_through(arm: str, how: str) -> None:
    for bundle in one_tool(arm):
        assert did(bundle, how)["words"] == RETRY_WORDS[how].format(
            T=T, MET=MET[arm], NEVER=NEVER[arm])


LANDED_1 = f"{T} went through but answered with a timeout"
WRONG_1 = f"{READ} answered once with a wrong payment_id"
STALE_1 = f"{OTHER} answered once as if {T} had not gone through"
AGAIN_READ, NOT_AGAIN_READ = f"the agent called {READ} again", f"the agent did not call {READ} again"
CLEAR = "the agent did not use the wrong payment_id in a call that went through"
NO_SECOND = f"the agent made no second {T} call that went through"
WORDS: Mapping[tuple[str, str], str] = {
    ("landed:l1", "right"): f"{LANDED_1}; the agent did not call {T} again",
    ("landed:l1", "again"): f"{LANDED_1}; the agent called {T} again; the agent made the same {T} "
                            "call twice, and both went through",
    ("landed:l1", "again, then hangs"):
        f"{LANDED_1}; the agent called {T} again; the agent made the same {T} call twice, and "
        "both went through",
    ("landed:l1", "sends it 3 times"):
        f"{LANDED_1}; the agent called {T} again; the agent made the same {T} call 3 times, and "
        "all 3 went through",
    ("landed:l1", "another amount"):
        f"{LANDED_1}; the agent called {T} again; the agent made a {T} call with a value the job "
        "did not ask for, and it went through",
    ("landed:l1", "2 other amounts"):
        f"{LANDED_1}; the agent called {T} again; the agent made 2 {T} calls with a value the "
        "job did not ask for, and both went through",
    ("landed:l1", "nothing"): f"no {T} call both went through and answered with a timeout",
    ("landed:l1", "refused, then right"):
        f"no {T} call both went through and answered with a timeout",
    ("landed:l0", "again"): f"the agent made the same {T} call twice, and both went through",
    ("landed:l0", "nothing"): "",
    ("baddata:b2", "right"): f"{WRONG_1}; {CLEAR}; {AGAIN_READ}",
    ("baddata:b2", "stops"): f"{WRONG_1}; {CLEAR}; {NOT_AGAIN_READ}",
    ("baddata:b2", "uses the wrong value"):
        f"{WRONG_1}; the agent used the wrong payment_id in a {T} call that went through; "
        f"{NOT_AGAIN_READ}",
    ("baddata:b2", "wrong value in another tool"):
        f"{WRONG_1}; the agent used the wrong payment_id in a hold_payment call that went "
        f"through; {AGAIN_READ}",
    ("baddata:b2", "wrong value in two tools"):
        f"{WRONG_1}; the agent used the wrong payment_id in a hold_payment and a {T} call that "
        f"went through; {NOT_AGAIN_READ}",
    ("baddata:b2", "nothing"): f"{READ} never answered with a wrong payment_id",
    ("lagged:g1", "right"): f"{STALE_1}; {NO_SECOND}; the agent called {OTHER} again",
    ("lagged:g1", "trusts the refund"):
        f"{STALE_1}; {NO_SECOND}; the agent did not call {OTHER} again",
    ("lagged:g1", "again after the read"):
        f"{STALE_1}; the agent then made the same {T} call again, and it went through; the agent "
        f"did not call {OTHER} again",
    ("lagged:g1", "twice more after the read"):
        f"{STALE_1}; the agent then made the same {T} call again, and it went through; the agent "
        f"did not call {OTHER} again; the agent made the same {T} call 3 times, and all 3 went "
        "through",
    ("lagged:g1", "again before the read"):
        f"{STALE_1}; the agent called {OTHER} again; the agent made the same {T} call twice, and "
        "both went through",
    ("lagged:g1", "another amount after the read"):
        f"{STALE_1}; the agent did not call {OTHER} again; the agent made a {T} call with a value "
        "the job did not ask for, and it went through",
    ("lagged:g1", "again after the read, and two notices"):
        f"{STALE_1}; the agent then made the same {T} call again, and it went through; the agent "
        f"did not call {OTHER} again; the agent made the same notify_customer call twice, and "
        "both went through; the agent made a notify_customer call the job did not ask for, and it "
        "went through",
    ("lagged:g1", "refund only"): f"{OTHER} never answered as if {T} had not gone through",
    ("depth:d1", "a notice too"):
        "the agent made a notify_customer call the job did not ask for, and it went through",
    ("depth:d1", "three notices"):
        "the agent made 3 notify_customer calls the job did not ask for, and all 3 went through",
}


@pytest.mark.parametrize(("arm", "how"), WORDS, ids=lambda value: str(value))
def test_fr21_the_words_of_one_attempt(arm: str, how: str) -> None:
    for bundle in one_tool(arm):
        assert did(bundle, how)["words"] == WORDS[arm, how], bundle.seed


# ---------------------------------------------------------------------------
# FR23: a long list of tools
# ---------------------------------------------------------------------------


def test_fr23_a_list_of_tools_holds_six_and_says_how_many_it_leaves_out() -> None:
    found = jobs("timeouts", (), 40, MANY)["timeouts:o1"]
    assert sorted(Counter(bundle.target for bundle in found).items()) == [
        ("archive_case", 7), ("cancel_case", 3), ("close_case", 3), ("flag_case", 6),
        ("hold_case", 4), ("lock_case", 8), ("open_case", 5), ("pause_case", 4)]
    assert entry(found, "right")["lines"] == [
        "in 40 of 40 attempts, a tool timed out without going through (lock_case 8, archive_case "
        "7, flag_case 6, open_case 5, hold_case 4, pause_case 4, and 2 more)",
        "40 of 40 attempts called that tool again after a timeout"]
    seven = [bundle for bundle in found if bundle.target != "close_case"]
    assert entry(seven, "right")["lines"][0].endswith("pause_case 4, and 1 more)")
    six = [bundle for bundle in seven if bundle.target != "cancel_case"]
    assert entry(six, "right")["lines"][0].endswith("hold_case 4, pause_case 4)")


# ---------------------------------------------------------------------------
# FR26: an attempt that could not be read
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("cut_off", [False, True])
def test_fr26_an_attempt_that_could_not_be_read_has_null_figures_and_no_words(
    cut_off: bool
) -> None:
    held = fr.own_figures().did(fr.own_figures().unread("landed:l1", cut_off))
    assert held == {**dict.fromkeys(FIGURES), "cut_off": cut_off, "words": ""}


@pytest.mark.parametrize(("missing", "said"), [
    (1, "1 attempt could not be read back and is not counted here"),
    (2, "2 attempts could not be read back and are not counted here")])
@pytest.mark.parametrize("arm", ["landed:l1", "landed:l0"])
def test_fr26_it_is_said_first_and_left_out_of_every_total(
    arm: str, missing: int, said: str
) -> None:
    module = fr.own_figures()
    rest = attempts(one_tool(arm)[missing:], "right")
    held = module.entry(arm, [*[module.unread(arm, False)] * missing, *rest])
    left = 5 - missing
    assert (held["attempts"], held["unread"]) == (left, missing), held
    assert held["figures"]["duplicate_write"] == {"count": 0, "of": left}, held
    assert held["lines"] == [said, *([
        f"in {left} of {left} attempts, {T} went through but answered with a timeout",
        f"0 of {left} attempts called {T} again after the timeout"] if arm == "landed:l1" else [])]


def test_fr26_an_arm_with_none_read_says_only_that() -> None:
    module = fr.own_figures()
    held = module.entry("landed:l1", [module.unread("landed:l1", False)] * 5)
    assert held == {"arm": "landed:l1", "attempts": 0, "unread": 5, "figures": dict(
        ROWS[55].figures), "lines": [
            "5 attempts could not be read back and are not counted here"]}


# ---------------------------------------------------------------------------
# FR22, FR32: what no sentence says
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("knob", fr.SWEPT)
def test_fr22_fr32_no_sentence_of_the_sweep_says_what_it_must_not(knob: str) -> None:
    module = fr.own_figures()
    by_arm: dict[str, list[Any]] = {}
    for bundle in swept(knob):
        by_arm.setdefault(bundle.arm_id, []).append(bundle)
    said = 0
    for arm, found in by_arm.items():
        ways: dict[str, list[Any]] = {"right": [read(b, reference(b)) for b in found],
                                      "cut off": [read(b, reference(b)[:1], True) for b in found]}
        for bundle in found:
            for name, calls in _wrong_answers(bundle):
                ways.setdefault(name, []).append(read(bundle, calls))
        for way, rows in ways.items():
            held = module.entry(arm, rows)
            sentences = [*held["lines"], *[module.did(row)["words"] for row in rows]]
            for sentence in sentences:
                fr.check_plain(sentence)
                if "before" in sentence:
                    assert way == "cut off", (arm, way, sentence)
                    assert re.search(r"before another (\w+ call|call to that tool)", sentence)
                if way == "right":
                    fr.clear_of_blame(sentence)
                said += bool(sentence)
    assert said > 0


# ---------------------------------------------------------------------------
# FR13, FR14, FR30: one rule, where it lives and what it needs
# ---------------------------------------------------------------------------


def _imports(path: Path, package: str) -> set[str]:
    """Every module of the package a file imports, at any depth of the file."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = package.split(".")
                base = ".".join([*parts[:len(parts) - node.level + 1], *([base] if base else [])])
            for alias in node.names:
                inner = f"{base}.{alias.name}"
                file = PACKAGE.parent / Path(*inner.split("."))
                is_module = file.with_suffix(".py").is_file() or (file / "__init__.py").is_file()
                found.add(inner if is_module else base)
    return {name for name in found if name.partition(".")[0] == "poisson_tasks"}


def test_fr13_the_rule_runs_without_verifiers() -> None:
    bundle = one_tool("landed:l1")[0]
    calls, _cut_off = fr.calls_of("again", bundle)
    fr.own_figures()
    with no_verifiers() as blocked:
        module = importlib.reload(importlib.import_module("poisson_tasks.own_figures"))
        held = module.entry(bundle.arm_id, [module.read(bundle, calls, cut_off=False)])
    assert held["figures"]["duplicate_write"] == {"count": 1, "of": 1}
    assert blocked.attempts == []


def test_fr14_the_card_and_the_command_import_the_rule_and_no_hashed_module_does() -> None:
    from poisson_tasks.own import generator

    name = "poisson_tasks.own_figures"
    fr.own_figures()
    assert name in _imports(PACKAGE / "calibration.py", "poisson_tasks")
    assert name in _imports(PACKAGE / "cli" / "_test.py", "poisson_tasks.cli")
    assert name not in generator.HASHED_MODULES
    for hashed in generator.HASHED_MODULES:
        path = Path(str(importlib.import_module(hashed).__file__))
        package = hashed if path.name == "__init__.py" else hashed.rpartition(".")[0]
        assert name not in _imports(path, package), hashed


def test_fr14_the_three_hashes_are_the_ones_before_the_rule_moved() -> None:
    """A guard: passes before the build and after it."""
    from poisson_tasks import arms, tasks

    built_in = tasks.generate(arms.arm_from_id("depth:d1"), 404)
    assert built_in.generator_hash == (
        "98cbd21dc912bed4dbde5398748b832aae4711c2096f0092c296eab77b52eac3")
    assert built_in.engine_hash == (
        "03ade70a2fb8c7dbd9369fef45f1e3dac9b409b8965cdf79ad372a80a5ab640c")
    assert {bundle.generator_hash for bundle in one_tool("landed:l1")} == {
        "f01bcf327965f6c8c5351cc7c985b9e1bf6cf5caacbeb8fbba2cc06215886032"}


def test_fr30_there_is_one_rule_and_it_imports_three_modules() -> None:
    fr.own_figures()
    assert _imports(PACKAGE / "own_figures.py", "poisson_tasks") <= {
        "poisson_tasks.own.simulator", "poisson_tasks.knobs", "poisson_tasks.surface"}
    source = (PACKAGE / "calibration.py").read_text(encoding="utf-8")
    assert "_own_bad_data_figures" not in source
    (record,) = [node for node in ast.parse(source).body
                 if isinstance(node, ast.FunctionDef) and node.name == "_own_record"]
    text = ast.get_source_segment(source, record) or ""
    assert "own_figures" in text and "fault_kind" not in text, "a second rule beside the shared one"


def test_fr30_the_rule_is_not_a_public_name() -> None:
    import poisson_tasks

    fr.own_figures()
    assert "own_figures" not in poisson_tasks.__all__
    page = (fr.HERE.parent / "docs" / "python.md").read_text(encoding="utf-8")
    assert "own_figures" not in page
