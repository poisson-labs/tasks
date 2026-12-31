"""`verify --transcript` says what went wrong in a failed job, call by call, and each sentence is
true, frozen as tests.

- **VJ1** Every sentence is true, in the text and in `--json`, of every attempt in the set: each
  `went wrong`, `refused` and `planned`, the row at the top, `tool answers`, each count, each gap
  and what was not done.  The tests play each attempt again themselves (`tests/vj_proof.py`, which
  imports nothing of the module that writes the sentences), know each sentence by its words and
  prove the fact behind it; a sentence they do not know is a failure.
- **VJ2** Nothing is left out: before the first answer that is not the tool's, each change nobody
  asked for has one mark, and no change the job asked for has any; the row at the top names one of
  the things that kept the attempt from passing; an attempt that fails the strict rule has the row
  and the list, a leaky pass among them, and a strict pass has neither.
- **VJ11** A refused call is marked exactly when it was for something the job still lacks at the end
  and no later call put it right, and the row at the top never names a call that was nearer to a
  step already done.

`tests/vj_support.py` says where the attempts come from.  `MET` is how often, at the least, the
set meets each kind of mark and each kind of row; that test is a guard, which passed before the
sentences were written.
"""

from __future__ import annotations

import collections
import functools
import re
from typing import Any

import pytest

from poisson_tasks import transcripts
from tests import vj_support as vj
from tests.fd5_support import World, world
from tests.vj_proof import MARKS, ROW_ONLY, WRITES

__all__ = ["world"]

BATCHES, SIZE = 6, 25
"""The drawn attempts of each pool: so many tests, of so many attempts each."""
MET = {
    "repeat": 150, "wrong_value": 15, "already_done": 5, "other_value": 90, "not_asked": 15,
    "other_record": 5, "past_goal": 5, "no_such_tool": 10, "not_an_object": 8,
    "bad_arguments": 20, "too_early": 40, "not_through": 10, "other_answer": 25, "no_answer": 60,
    "not_comparable": 40}
"""How many calls of the set carry each mark, at the least."""
ROWS_MET = {
    "repeat": 30, "wrong_value": 8, "already_done": 4, "other_value": 35, "not_asked": 5,
    "other_record": 3, "past_goal": 5, "no_such_tool": 4, "not_an_object": 4,
    "bad_arguments": 12, "too_early": 15, "not_through": 8, "other_answer": 20, "no_answer": 35,
    "not_comparable": 35, "stopped_by_limit": 60, "no_reply": 20, "not_judged": 1,
    "never_made": 40}
"""How many attempts of the set have each kind of row at the top, at the least."""


def _drawn(pool: str, batch: int) -> list[vj.Attempt]:
    return [vj.drawn(pool, at) for at in range(batch * SIZE, (batch + 1) * SIZE)]


def _held(attempts: list[vj.Attempt], monkeypatch: pytest.MonkeyPatch) -> None:
    wrong = {attempt.name: found for attempt in attempts
             if (found := vj.faults(attempt, monkeypatch))}
    assert not wrong, f"{len(wrong)} of {len(attempts)} attempts: " + "\n".join(
        f"\n[{name}]\n  " + "\n  ".join(found[:6]) for name, found in list(wrong.items())[:5])


# ---------------------------------------------------------------------------
# VJ1, with VJ2 and VJ11: every sentence, over the whole set
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", vj.KEPT)
def test_vj1_every_sentence_is_true_of_an_attempt_kept(
    name: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _held([vj.kept(name)], monkeypatch)


@pytest.mark.parametrize("name", vj.TRACES)
def test_vj1_every_sentence_is_true_of_a_recorded_run_of_a_model(
    name: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _held([vj.kept(name)], monkeypatch)


@pytest.mark.parametrize("name", list(vj.named()))
def test_vj1_every_sentence_is_true_of_an_attempt_written_out(
    name: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _held([vj.named()[name]], monkeypatch)


@pytest.mark.parametrize("batch", range(BATCHES))
@pytest.mark.parametrize("pool", list(vj.POOLS))
def test_vj1_every_sentence_is_true_of_the_attempts_drawn(
    pool: str, batch: int, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _held(_drawn(pool, batch), monkeypatch)


@functools.cache
def _strict(attempt: vj.Attempt) -> str:
    """The attempt's strict label, from the library."""
    found = transcripts.read_transcript(attempt.document,
                                        as_written=transcripts.is_own_task(attempt.bundle))
    return str(transcripts.verdict_of(attempt.bundle, found, turn_limit_hit=True if attempt.flag
                                      else None).strict_label)


def test_vj1_the_attempts_meet_each_mark_and_each_row_often_enough() -> None:
    """A guard: it reads the attempts, and nothing the command prints."""
    marks: collections.Counter[str] = collections.Counter()
    rows: collections.Counter[str] = collections.Counter()
    for attempt in [*vj.named().values(), *map(vj.kept, vj.KEPT),
                    *(each for pool in vj.POOLS for batch in range(BATCHES)
                      for each in _drawn(pool, batch))]:
        played, strict = attempt.played, _strict(attempt)
        for kinds in played.marks().values():
            marks.update(kinds)
        rows["passed" if strict == "passed" else played.top(strict)[0]] += 1
    assert set(MET) == set(MARKS) and set(ROWS_MET) == {*MARKS, *ROW_ONLY}
    assert {kind: marks[kind] for kind in MET if marks[kind] < MET[kind]} == {}, marks
    assert {kind: rows[kind] for kind in ROWS_MET if rows[kind] < ROWS_MET[kind]} == {}, rows
    assert rows["passed"] >= 150, rows


# ---------------------------------------------------------------------------
# VJ2: nothing is left out
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("pool", list(vj.POOLS))
def test_vj2_each_change_nobody_asked_for_has_one_mark_and_no_wanted_one_has_any(
    pool: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Said of the changes alone, with no rule about which mark: what went through is the
    simulator's word."""
    seen = 0
    for attempt in [*_drawn(pool, 0), *_drawn(pool, 1)]:
        played = attempt.played
        _, document = vj.show(attempt, monkeypatch)
        first = min(played.differ, default=len(played.calls))
        for call, entry in zip(played.calls, document["calls"], strict=True):
            blamed = [each["kind"] for each in entry["wrong"] if each["kind"] in WRITES]
            assert len(blamed) == int(call.extra and call.number <= first), (attempt, call, entry)
            if call.does is not None and call.number not in played.differ:
                assert entry["wrong"] == [], (attempt, entry)
            seen += len(blamed)
    assert seen >= 3, "the pool's attempts change next to nothing nobody asked for"


@pytest.mark.parametrize("name", [
    "order 1 refunded again, order 2 never, leaky", "one stage too far, leaky",
    "refunded twice, leaky"])
def test_vj2_an_attempt_that_fails_only_the_strict_rule_has_the_row_and_the_list(
    name: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempt = vj.named()[name]
    text, document = vj.show(attempt, monkeypatch)
    assert document["strict"] != "passed"
    if "never" not in name:
        assert document["label"] == "passed" and "\nnext: " not in text, text
    assert document["went_wrong"] is not None
    assert "\n  went wrong  " in text and "\nwhat the agent did\n" in text, text


@pytest.mark.parametrize("pool", list(vj.POOLS))
def test_vj2_a_strict_pass_has_neither(
    pool: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    passed = [attempt for batch in range(BATCHES) for attempt in _drawn(pool, batch)
              if _strict(attempt) == "passed"][:6]
    assert len(passed) >= 4
    for attempt in passed:
        text, document = vj.show(attempt, monkeypatch)
        assert document["went_wrong"] is None and len(document["calls"]) == len(attempt.calls)
        assert [each["wrong"] for each in document["calls"]] == [[]] * len(attempt.calls)
        assert document["not_done"] == []
        assert "went wrong" not in text and "what the agent did" not in text, text


# ---------------------------------------------------------------------------
# VJ11: refused calls, and whom the top row names
# ---------------------------------------------------------------------------

REFUSED: dict[str, tuple[dict[int, str], dict[int, str], tuple[str, int | None]]] = {
    # the marks, each refusal that has none, and the kind and the call of the row at the top
    "a read the job has no use for": (
        {}, {1: "bad_arguments"}, ("never_made", None)),
    "the read made again, then once more refused": (
        {}, {3: "bad_arguments"}, ("never_made", None)),
    "the first read refused, only the second made": (
        {1: "bad_arguments", 2: "too_early", 4: "too_early"}, {}, ("bad_arguments", 1)),
    "a mistyped name beside a step it has nothing to do with": (
        {}, {1: "no_such_tool"}, ("never_made", None)),
    "a mistyped name of the missing step": (
        {1: "no_such_tool"}, {}, ("no_such_tool", 1)),
    "a mistyped name, then the right one": (
        {}, {1: "no_such_tool"}, ("never_made", None)),
    "order 2 refused, then order 1 again": (
        {7: "bad_arguments", 8: "other_value"}, {}, ("bad_arguments", 7)),
    "order 1 refunded again, order 2 never, strict": (
        {7: "other_value"}, {}, ("never_made", None)),
    "order 2 refused, then order 1 again, then made": (
        {5: "other_value"}, {4: "bad_arguments"}, ("other_value", 5)),
    "a refused refund put right": (
        {10: "repeat"}, {7: "bad_arguments"}, ("repeat", 10)),
    "refused, then right, and both met a planned failure": (
        {2: "not_through"}, {1: "bad_arguments"}, ("not_through", 2)),
    "the limit, after a refused refund": (
        {7: "bad_arguments"}, {}, ("stopped_by_limit", None)),
    "refused, and the file says it went through": (
        {2: "other_answer"}, {1: "no_such_tool", 2: "bad_arguments"}, ("other_answer", 2)),
}
"""Written out by hand, from the attempts, and not by the rules of `vj_proof`."""


@pytest.mark.parametrize("name", list(REFUSED))
def test_vj11_a_refused_call_is_marked_when_the_job_still_lacks_what_it_was_for(
    name: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    marks, unmarked, row = REFUSED[name]
    text, document = vj.show(vj.named()[name], monkeypatch)
    calls: list[dict[str, Any]] = document["calls"]
    found = {each["call"]: [mark["kind"] for mark in each["wrong"]] for each in calls
             if each["wrong"]}
    assert found == {at: [kind] for at, kind in marks.items()}
    assert {each["call"]: each["refused"]["kind"] for each in calls
            if each["refused"] and each["refused"] not in each["wrong"]} == unmarked
    assert (document["went_wrong"]["kind"], document["went_wrong"]["call"]) == row
    assert len(re.findall(r"(?m)^ {7,}refused: ", text)) == len(unmarked), text
    assert len(re.findall(r"(?m)^ {7,}went wrong: ", text)) == len(marks), text
