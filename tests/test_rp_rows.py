"""`export --to prove`: the rows each run is stored as.

- One row a job in its setting, whatever the number of attempts: `passed` when every attempt used
  passed, `failed` when any failed, ran out of time or ended without a reply.
- A job with an attempt nobody judged has no outcome in the run that lost it, and is counted in
  neither run.
- One row a request in the condition `whole set`, `passed` when every job asking for it passed.
- What the agent did is a note on the row, and moves no outcome.
"""

from __future__ import annotations

import json
import re
from typing import Any

import pytest

from tests.rp_support import (
    FAILED,
    FIGURES,
    LATE,
    NO_REPLY,
    NOT_JUDGED,
    SEEDS,
    SETTINGS,
    SIX,
    WHOLE,
    Bench,
    bench,
    error,
    failing,
    job_id,
    needs_prove,
    outcome,
    request_of,
    seconds_of,
    words,
    world,
)

__all__ = ["bench", "world"]
pytestmark = needs_prove


# ---------------------------------------------------------------------------
# one row a job
# ---------------------------------------------------------------------------


def test_rp_01_the_same_jobs_give_two_runs_that_prove_compares_job_by_job(bench: Bench) -> None:
    bench.folder("a", failing(("landed:l1", 3)))
    bench.folder("b", failing(("landed:l1", 4)))
    pair = bench.answer("a", "b")
    before, after = pair.before, pair.after
    salt = before.manifest.run_salt
    assert re.fullmatch("[0-9a-f]{32}", salt), salt
    assert after.manifest.run_salt == salt
    assert before.rows.keys() == after.rows.keys()
    for key, row in before.rows.items():
        assert row["seed"] == after.rows[key]["seed"], key
        assert row["config"] == {"setting": key[0]} == after.rows[key]["config"], key
    jobs = {key: row for key, row in before.rows.items() if key[0] != WHOLE}
    assert set(jobs) == {(setting, seed) for setting in SETTINGS for seed in SEEDS}
    assert all(row["seed"] == index for (_, index), row in jobs.items()), "an index is the seed"
    assert "paired test on shared seeds" in bench.diff(pair).out

    bench.folder("c", seeds=range(11, 21))
    bench.folder("d", failing(("landed:l1", 14)), seeds=range(11, 21))
    others = bench.answer("c", "d")
    assert others.before.manifest.run_salt == others.after.manifest.run_salt != salt
    assert {index for setting, index in others.before.rows if setting == "landed:l1"} == set(
        range(11, 21)), "an index is the job's seed and not its place"


@pytest.mark.parametrize("attempts", [1, 3, 10])
def test_rp_02_a_job_is_one_row_however_many_attempts_it_had(bench: Bench, attempts: int) -> None:
    failed = {(setting, seed) for place, setting in enumerate(SETTINGS) for seed in SEEDS
              if (place * 3 + seed * seed) % 5 < 2}
    assert 30 < len(failed) < 60
    bench.folder("a", failing(*((*job, attempts) for job in failed)), attempts=attempts)
    bench.folder("b", attempts=attempts)
    pair = bench.answer("a", "b", "--no-whole-set")
    for run, wrong in ((pair.before, failed), (pair.after, set())):
        assert run.count == 110
        assert run.outcomes() == {(setting, seed): "failed" if (setting, seed) in wrong else "passed"
                                  for setting in SETTINGS for seed in SEEDS}


def test_rp_03_nine_passes_of_ten_is_a_failed_job_whichever_attempt_failed(bench: Bench) -> None:
    bench.folder("a", failing(*(("landed:l1", seed, seed) for seed in SEEDS)), attempts=10)
    bench.folder("b", attempts=10)
    pair = bench.answer("a", "b")
    assert {pair.before.outcome("landed:l1", seed) for seed in SEEDS} == {"failed"}
    assert {pair.before.outcome("landed:l0", seed) for seed in SEEDS} == {"passed"}
    assert {pair.after.outcome("landed:l1", seed) for seed in SEEDS} == {"passed"}


def test_rp_04_out_of_time_and_no_reply_are_failures_and_the_line_counts_them(
    bench: Bench,
) -> None:
    bench.folder("a", attempts=2)
    bench.folder("b", words({("landed:l1", 1, 1): LATE, ("faults:f1", 1, 2): LATE,
                             ("landed:l1", 2): NO_REPLY, ("faults:f1", 4, 1): NO_REPLY}),
                 attempts=2)
    pair = bench.answer("a", "b", "--arm", "landed:l1", "--arm", "landed:l0")
    assert pair.after.outcome("landed:l1", 1) == pair.after.outcome("landed:l1", 2) == "failed"
    assert pair.line("before") == f"{pair.before.id}  20 of 20 jobs passed"
    assert pair.line("after") == (
        f"{pair.after.id}  18 of 20 jobs passed · 1 attempt ran out of time, counted as failed · "
        "2 attempts ended with an error or no reply, counted as failed")
    turned = bench.answer("b", "a")
    assert turned.line("before") == (
        f"{turned.before.id}  106 of 110 jobs passed · 2 attempts ran out of time, counted as "
        "failed · 3 attempts ended with an error or no reply, counted as failed")
    assert turned.line("after") == f"{turned.after.id}  110 of 110 jobs passed"


def test_rp_04_the_line_leaves_out_attempts_of_jobs_that_are_not_compared(bench: Bench) -> None:
    """A job with an attempt nobody judged is compared in no run, so its other attempts are not
    counted.  An attempt that was judged is failed by its label, with a reply or without, and is
    not one that `ended with an error or no reply`."""
    bench.folder("a", attempts=2)
    bench.folder("b", words({("landed:l1", 1, 1): LATE, ("landed:l1", 1, 2): NOT_JUDGED,
                             ("landed:l1", 2, 1): NO_REPLY, ("landed:l1", 2, 2): NOT_JUDGED,
                             ("landed:l0", 3, 1): ("turn_limit", False)}), attempts=2)
    pair = bench.answer("a", "b")
    assert pair.after.outcome("landed:l0", 3) == "failed"
    assert pair.line("after") == f"{pair.after.id}  107 of 108 jobs passed"


# ---------------------------------------------------------------------------
# an attempt nobody judged
# ---------------------------------------------------------------------------


LEFT_OUT = "from both runs: an attempt at each could not be judged"


def test_rp_05_a_job_with_an_attempt_nobody_judged_is_compared_in_neither_run(
    bench: Bench,
) -> None:
    lost = [("landed:l1", 4), ("landed:l1", 5), ("depth:d2", 2)]
    bench.folder("a", failing(("landed:l1", 6), ("landed:l1", 5)), attempts=3)
    bench.folder("b", words({("landed:l1", 4, 2): NOT_JUDGED, ("landed:l1", 4, 1): FAILED,
                             ("landed:l1", 5, 1): NOT_JUDGED, ("depth:d2", 2, 1): NOT_JUDGED,
                             ("landed:l1", 6, 3): FAILED}), attempts=3)
    pair = bench.answer("a", "b")
    before, after = pair.before, pair.after
    for job in lost:
        assert after.outcome(*job) is None, f"{job}: also beside an attempt that failed"
        assert error(after.rows[job]) == "an attempt at this job could not be judged"
        assert before.outcome(*job) == ("failed" if job == ("landed:l1", 5) else "passed")
        assert error(before.rows[job]) is None, "the other run keeps its own"
    assert after.outcome("landed:l1", 6) == "failed"
    assert pair.line("left out") == f"3 jobs, {LEFT_OUT} (0 in the first run, 3 in the second)"
    assert pair.line("before") == f"{before.id}  106 of 107 jobs passed"
    assert pair.line("after") == f"{after.id}  106 of 107 jobs passed"

    # a request is made, in both runs, of the jobs that are left
    for seed in (4, 5):
        for run in (before, after):
            row = run.asking(seed, "landed:l1")
            assert (row["meta"]["settings"], outcome(row)) == (sorted(SIX), "passed"), (seed, run.id)
    alone = after.asking(2, "depth:d2")
    assert (outcome(alone), error(alone)) == (None, "no job that asks for this could be judged")
    assert outcome(before.asking(2, "depth:d2")) == "passed"


def test_rp_05_a_job_both_runs_lost_is_counted_once_and_in_each_runs_number(bench: Bench) -> None:
    bench.folder("a", words({("landed:l1", 1): NOT_JUDGED, ("landed:l1", 2): NOT_JUDGED}))
    bench.folder("b", words({("landed:l1", 1): NOT_JUDGED, ("landed:l1", 3): NOT_JUDGED}))
    pair = bench.answer("a", "b")
    assert pair.line("left out") == f"3 jobs, {LEFT_OUT} (2 in the first run, 2 in the second)"
    assert pair.line("before") == f"{pair.before.id}  107 of 107 jobs passed"
    assert pair.line("after") == f"{pair.after.id}  107 of 107 jobs passed"
    assert [run.outcome("landed:l1", seed) for seed in (1, 2, 3) for run in (pair.before, pair.after)
            ] == [None, None, None, "passed", "passed", None]

    bench.folder("c")
    bench.folder("d", words({("landed:l1", 2): NOT_JUDGED}))
    assert bench.answer("c", "d").line("left out") == (
        "1 job, from both runs: an attempt at it could not be judged (0 in the first run, 1 in the "
        "second)")


def test_rp_05_losing_one_attempt_in_five_makes_an_equal_version_look_no_different(
    bench: Bench,
) -> None:
    """Two runs that fail as often as each other, of which only the second lost attempts to a
    check that broke.  Were a lost attempt a failure, or a job kept when another attempt of it
    failed, the second would read as worse."""
    four = ("depth:d1", "depth:d2", "faults:f1", "landed:l1")

    def one_in_five(run: str, setting: str, seed: int, attempt: int) -> bool:
        return int(job_id(f"{run} {setting} {attempt}", seed), 16) % 5 == 0

    def second(setting: str, seed: int, attempt: int) -> Any:
        if one_in_five("lost", setting, seed, attempt):
            return NOT_JUDGED
        return FAILED if one_in_five("second", setting, seed, attempt) else "passed"

    bench.folder("a", lambda setting, seed, attempt: FAILED if one_in_five(
        "first", setting, seed, attempt) else "passed", seeds=range(1, 61), attempts=5, settings=four)
    bench.folder("b", second, seeds=range(1, 61), attempts=5, settings=four)
    pair = bench.answer("a", "b")
    left = re.match(r"(\d+) jobs, from both runs", pair.line("left out"))
    assert left and 120 < int(left[1]) < 200, "about two jobs in three hold a lost attempt"
    said = bench.diff(pair).first
    assert re.match(r"(unchanged|too small to tell)  ", said), said


# ---------------------------------------------------------------------------
# one row a request
# ---------------------------------------------------------------------------


def test_rp_06_the_whole_set_has_one_row_a_request_in_an_order_no_file_changes(
    bench: Bench,
) -> None:
    bench.folder("a", failing(("landed:l1", 3), ("lagged:g1", 5)))
    bench.folder("b")
    bench.folder("c", agent="python v3.py", backwards=True)
    pair, turned = bench.answer("a", "b"), bench.answer("a", "c")
    rows = pair.before.whole()
    assert len(rows) == 40 and [row["replicate_index"] for row in rows] == list(range(40))
    assert [(row["seed"], row["meta"]["settings"]) for row in rows if outcome(row) == "failed"] == [
        (3, sorted(SIX)), (5, ["lagged:g0", "lagged:g1"])]
    assert {outcome(row) for row in pair.after.whole()} == {"passed"}
    assert pair.line("whole set") == (
        "one row more: the 110 jobs ask for 40 different things, and one of those passes when every "
        "job asking for it passed")

    # by seed, then by the request's text
    of_a_seed = sorted((request_of(setting, 1).split(" ")[0], sorted(
        other for other in SETTINGS if request_of(other, 1) == request_of(setting, 1)))
        for setting in ("landed:l1", "baddata:b0", "lagged:g0", "depth:d2"))
    assert [text for text, _ in of_a_seed] == ["chain", "read", "refund", "stale"]
    wanted = [(seed, settings) for seed in SEEDS for _, settings in of_a_seed]
    for run in (pair.before, pair.after, turned.before, turned.after):
        assert [(row["seed"], row["meta"]["settings"]) for row in run.whole()] == wanted, run.id


def test_rp_52_requests_come_in_the_order_of_the_seed_as_a_number(bench: Bench) -> None:
    seeds = (1, 2, 10, 11)
    bench.folder("a", seeds=seeds)
    bench.folder("b", words({("depth:d2", 2): NOT_JUDGED, ("landed:l1", 10): NOT_JUDGED}),
                 seeds=seeds)
    pair = bench.answer("a", "b")
    before, after = pair.before.whole(), pair.after.whole()
    for rows in (before, after):
        assert [row["replicate_index"] for row in rows] == list(range(16))
        assert [row["seed"] for row in rows] == [seed for seed in seeds for _ in range(4)]
        assert {row["wall_time"] for row in rows} == {0}
    assert [row["meta"] for row in before] == [row["meta"] for row in after]
    assert [(row["seed"], row["meta"]) for row in after if row["meta"]["jobs_left_out"]] == [
        (2, {"jobs": 1, "jobs_left_out": 1, "settings": ["depth:d2"]}),
        (10, {"jobs": 6, "jobs_left_out": 1, "settings": sorted(SIX)})]

    # with no job left there is no outcome, but only in the run that lost one
    empty = pair.after.asking(2, "depth:d2")
    assert (outcome(empty), error(empty)) == (None, "no job that asks for this could be judged")
    kept = pair.before.asking(2, "depth:d2")
    assert (outcome(kept), error(kept)) == ("passed", None)
    six = pair.after.asking(10, "landed:l1")
    assert (outcome(six), error(six)) == ("passed", None)


# ---------------------------------------------------------------------------
# a row's time, wall time and notes
# ---------------------------------------------------------------------------


def test_rp_08_a_row_has_a_time_of_one_job_whatever_the_calls(bench: Bench) -> None:
    """Were the calls Prove's time, a run of 1 call beside one of 31 would leave no row to
    compare."""
    bench.folder("a", calls=1)
    bench.folder("b", failing(("landed:l1",)), calls=31)
    pair = bench.answer("a", "b")
    for run in (pair.before, pair.after):
        assert run.manifest.t_unit == "jobs"
        assert {(row["t"], row["horizon"]) for row in run.rows.values()} == {(1, 1)}
    line = next(line for line in bench.diff(pair).out.splitlines()
                if line.startswith("setting landed:l1"))
    assert re.search(r"failed +0\.000 +1\.000 +\+1\.000", line), line


JOB_KEYS = {"task_id", "labels", "attempts", "attempts_passed", "calls", "transcript"}


def test_rp_09_the_notes_of_a_job_and_of_a_request(bench: Bench) -> None:
    bench.folder("a", attempts=3)
    bench.folder("b", failing(("landed:l1", 2, 2)), attempts=3,
                 calls=lambda setting, seed, attempt: attempt * 10)
    pair = bench.answer("a", "b")
    row = pair.after.rows["landed:l1", 2]
    assert row["meta"] == {
        "task_id": job_id("landed:l1", 2), "labels": ["passed", FAILED, "passed"], "attempts": 3,
        "attempts_passed": 2, "calls": 20, "transcript": "episodes/landed-l1-2/2.json"}
    assert row["wall_time"] == round(sum(seconds_of(2, attempt) for attempt in (1, 2, 3)), 3)
    for run in (pair.before, pair.after):
        for (setting, _), held in run.rows.items():
            wanted = {"jobs", "jobs_left_out", "settings"} if setting == WHOLE else JOB_KEYS
            assert set(held["meta"]) == wanted, (setting, held["meta"])
    bench.diff(pair)


def test_rp_18_what_the_agent_did_is_a_note_and_moves_no_outcome(bench: Bench) -> None:
    figures = dict(zip(FIGURES, (
        (True, True, True), (False, True, False), (None, None, None), (True, True, True),
        (False, False, False), (None, None, None), (None, True, None), (False, False, False)),
        strict=True))

    def did(setting: str, seed: int, attempt: int) -> dict[str, Any]:
        return {**{figure: held[attempt - 1] for figure, held in figures.items()},
                "words": "called refund again after the timeout"}

    bench.folder("a", attempts=3)
    bench.folder("b", failing(("landed:l1", 2, 2)), attempts=3, did=did)
    bench.folder("c", failing(("landed:l1", 2, 2)), attempts=3)
    withs, without = bench.answer("a", "b").after, bench.answer("a", "c").after
    counted = {"met_fault": 3, "gave_up_after_fault": 1, "duplicate_write": 3,
               "acted_on_bad_data": 0, "unasked_write": 1, "cut_off": 0}
    for (setting, _), row in withs.rows.items():
        if setting != WHOLE:
            assert {key: row["meta"][key] for key in row["meta"].keys() - JOB_KEYS} == counted
    assert withs.outcomes() == without.outcomes()
    for run in (withs, without):
        assert not any({"cost", "tokens"} & set(row["meta"]) for row in run.rows.values())


def test_rp_51_nothing_of_a_reply_or_a_transcript_is_stored(bench: Bench) -> None:
    from poisson_prove.store import Store

    bench.folder("a", reply="THE-REPLY")
    bench.folder("b", failing(("landed:l1", 2)), agent="python v2.py", reply="THE-REPLY")
    assert "THE-REPLY" in (bench.work / "b/episodes/landed-l1-2/1.json").read_text("utf-8")
    pair = bench.answer("a", "b")
    for run in (pair.before, pair.after):
        assert "THE-REPLY" not in json.dumps(run.document)
        assert "THE-REPLY" not in repr(run.rows)
        traces = Store("prove-runs").read(run.id, trace="envelope")["trace"]
        assert [trace for trace in traces if isinstance(trace, dict)] == [], "a row has a trace"
        for (setting, _), row in run.rows.items():
            if setting != WHOLE:
                assert set(row["meta"]) <= JOB_KEYS | set(FIGURES), row["meta"]


def test_rp_53_the_attempt_shown_is_the_first_that_failed_or_the_first(bench: Bench) -> None:
    ways = {"b": False, "c": True}
    bench.folder("a", attempts=3)
    for name, backwards in ways.items():
        bench.folder(name, failing(("landed:l1", 2, 2), ("landed:l1", 2, 3)), attempts=3,
                     calls=lambda setting, seed, attempt: attempt * 10, backwards=backwards)
        run = bench.answer("a", name).after
        shown = run.rows["landed:l1", 2]["meta"]
        assert (shown["calls"], shown["transcript"], shown["labels"]) == (
            20, "episodes/landed-l1-2/2.json", ["passed", FAILED, FAILED]), name
        shown = run.rows["landed:l1", 3]["meta"]
        assert (shown["calls"], shown["transcript"], shown["labels"]) == (
            10, "episodes/landed-l1-3/1.json", ["passed"] * 3), name


# ---------------------------------------------------------------------------
# which attempts are used
# ---------------------------------------------------------------------------


FIRST_TWO = "compared on the first 2 attempts at each job, which both runs have"
FIRST_ONE = "compared on the first attempt at each job, which both runs have"


@pytest.mark.parametrize("backwards", [False, True])
def test_rp_12_the_first_attempts_both_runs_have_are_used_by_their_number(
    bench: Bench, backwards: bool
) -> None:
    """The second run's third attempts all failed, and the first run has none."""
    bench.folder("a", attempts=2)
    bench.folder("b", words({("faults:f1", 6, 2): LATE}, lambda setting, seed, attempt: (
        "passed" if attempt < 3 else FAILED)), attempts=3, backwards=backwards)
    pair = bench.answer("a", "b")
    assert FIRST_TWO in pair.notes()
    assert pair.ran.first.endswith("the same 110 jobs in each, 2 attempts at a job")
    assert pair.line("after") == (
        f"{pair.after.id}  109 of 110 jobs passed · 1 attempt ran out of time, counted as failed")
    for setting in SETTINGS:
        for seed in SEEDS:
            row = pair.after.rows[setting, seed]
            late = (setting, seed) == ("faults:f1", 6)
            assert outcome(row) == ("failed" if late else "passed")
            assert row["meta"]["labels"] == ["passed", LATE if late else "passed"]
            assert row["meta"]["attempts"] == 2
            assert row["wall_time"] == round(seconds_of(seed, 1) + seconds_of(seed, 2), 3)
    bench.folder("same", attempts=2, agent="python v2.py")
    said = bench.answer("a", "same").notes()
    assert not [note for note in said if note.startswith("compared on the first")], (
        "nothing is said when both runs have as many")


def test_rp_12_the_number_of_attempts_is_taken_before_the_jobs_nobody_judged_are_left_out(
    bench: Bench,
) -> None:
    """The one job with two attempts is left out, since its first could not be judged.  The two
    runs are still compared on two attempts, so a failure in a third is not looked at."""
    two = {"settings": ("faults:f1", "landed:l1"), "seeds": range(1, 5), "attempts": 3}
    bench.folder("a", **two)
    bench.folder("b", words({("landed:l1", 1, 1): NOT_JUDGED, ("landed:l1", 2, 3): FAILED}),
                 stopped="interrupted", **two,
                 skip=lambda setting, seed, attempt: (setting, seed, attempt) == ("landed:l1", 1, 3))
    pair = bench.answer("a", "b")
    assert FIRST_TWO in pair.notes()
    assert pair.ran.first.endswith("the same 8 jobs in each, 2 attempts at a job")
    assert pair.line("left out").endswith("(0 in the first run, 1 in the second)")
    assert pair.line("before") == f"{pair.before.id}  7 of 7 jobs passed"
    assert pair.line("after") == f"{pair.after.id}  7 of 7 jobs passed"
    assert pair.after.outcome("landed:l1", 1) is None
    for row in (pair.after.rows["landed:l1", 2], pair.before.rows["landed:l1", 2]):
        assert (outcome(row), row["meta"]["labels"]) == ("passed", ["passed", "passed"])


def test_rp_12_a_gap_in_a_jobs_attempts_is_not_closed_up(bench: Bench) -> None:
    """A run that was stopped can hold a job's third attempt and not its second, or its second
    and not its first.  Only attempts with every earlier one beside them count."""
    bench.folder("a", attempts=3)
    bench.folder("b", failing(("landed:l1", 7, 3)), attempts=3, stopped="interrupted",
                 skip=lambda setting, seed, attempt: (
                     (setting, seed) == ("landed:l1", 7) and attempt == 2
                     or (setting, seed) == ("depth:d2", 9) and attempt != 2))
    pair = bench.answer("a", "b", "--shared-jobs")
    assert FIRST_ONE in pair.notes()
    assert pair.after.rows["landed:l1", 7]["meta"]["labels"] == ["passed"]
    assert pair.after.outcome("landed:l1", 7) == "passed"
    assert ("depth:d2", 9) not in pair.after.rows, "a job without its first attempt is not held"
    assert ("depth:d2", 9) not in pair.before.rows
    assert pair.ran.first.endswith("the same 109 jobs in each, 1 attempt at a job")
