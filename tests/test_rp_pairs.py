"""`export --to prove`: which two folders are a pair, and what is said of one that is not.

Prove pairs what it is given and cannot see that half the jobs are missing, so the command
compares the two folders first.  Each refusal is held to the letter, with its exit code, and to
leaving every file under the working folder as it was: the store's folder is not made either.
When two things are wrong, the one that is checked first is said.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from typing import Any

import pytest

from tests.rp_support import (
    FAILED,
    LATE,
    NOT_JUDGED,
    SEEDS,
    SETTINGS,
    SMALL,
    WHOLE,
    Bench,
    bench,
    needs_prove,
    stored,
    tasks_file,
    words,
    world,
)

__all__ = ["bench", "world"]
pytestmark = needs_prove

SAME = "both folders hold the same run, so there is nothing to compare"
TOOLS = ("the two runs used different tool files, so they are not the same jobs; run the earlier "
         "version of your agent again on the tool file you use now")
NAMES = ("the two runs name their set of tools differently (payments and pay), so they are not the "
         "same jobs; run the earlier version of your agent again with the settings file you use now")
MADE_BY = ("the two runs were made by versions of Tasks that make different jobs{by}; run the "
           "earlier version of your agent again on the version of Tasks you use now")
SPLITS = "the first run is on the {0} split and the second on the {1} split, which share no job"
TIMES = ("the two runs gave an attempt different times ({0} s and {1} s) and at least one attempt "
         "ran out of time; run one version again with the other's --timeout")
NOTHING_LEFT = "no job is left to compare: at each of them an attempt could not be judged"
STOPPED = "the {0} run stopped early ({1})"
NOT_COMPARED = (": a job or an attempt that did not finish is not compared, and may be one that "
                "fails")


def lacks(*jobs: tuple[Any, ...]) -> Callable[[str, int, int], bool]:
    """A `skip` that leaves out these jobs, or these attempts."""
    return lambda setting, seed, attempt: (
        (setting, seed) in jobs or (setting, seed, attempt) in jobs or (setting,) in jobs)


# ---------------------------------------------------------------------------
# the two runs are not of the same jobs
# ---------------------------------------------------------------------------


def test_rp_10_another_tool_file_name_or_generator_is_refused_in_its_own_words(
    bench: Bench,
) -> None:
    bench.folder("a")
    bench.folder("tools", file="e" * 64)
    bench.refused(TOOLS, "a", "tools")
    bench.folder("name", set_name="pay")
    bench.refused(NAMES, "a", "name")
    bench.folder("made", own_tools="0" * 64, version="0.9.0")
    bench.refused(MADE_BY.format(by=" (0.6.1 and 0.9.0)"), "a", "made")
    bench.folder("same-version", own_tools="0" * 64)
    bench.refused(MADE_BY.format(by=""), "a", "same-version")


def test_rp_10_two_runs_with_no_job_in_common_are_refused_with_the_counts(bench: Bench) -> None:
    """Also with `--shared-jobs`, which would leave nothing."""
    each = ", ".join(f"{setting} 20" for setting in sorted(SETTINGS))
    none = ("the two runs have no job in common: 110 are only in the first and 110 only in the "
            f"second (by setting: {each})")
    bench.folder("a")
    bench.folder("seeds", seeds=range(11, 21))
    bench.refused(none, "a", "seeds")
    bench.refused(none, "a", "seeds", "--shared-jobs")
    bench.folder("short", stopped="interrupted", skip=lacks(("landed:l1",)))
    early = ("the two runs have no job in common: 10 are only in the first and 0 only in the second "
             "(by setting: landed:l1 10); the second run stopped early (interrupted)")
    bench.refused(early, "a", "short", "--arm", "landed:l1")
    bench.refused(early, "a", "short", "--arm", "landed:l1", "--shared-jobs")


def test_rp_10_another_generator_of_built_in_tasks_refuses_nothing(bench: Bench) -> None:
    """A `test` folder holds no built-in task."""
    bench.folder("a")
    bench.folder("b", built_in="1" * 64, agent="python v2.py")
    bench.answer("a", "b")


def test_rp_33_two_splits_are_refused_by_name_and_two_train_runs_compare(bench: Bench) -> None:
    bench.folder("a")
    bench.folder("t1", split="train")
    bench.folder("t2", split="train", agent="python v2.py")
    bench.refused(SPLITS.format("eval", "train"), "a", "t1")
    bench.refused(SPLITS.format("eval", "train"), "a", "t1", "--shared-jobs")
    bench.refused(SPLITS.format("train", "eval"), "t1", "a")
    assert bench.answer("t1", "t2").ran.first.endswith("the same 110 jobs in each, 1 attempt at a job")


def test_rp_14_the_same_run_twice_is_refused_however_it_is_typed(bench: Bench) -> None:
    bench.folder("a")
    (bench.work / "x").mkdir()
    shutil.copytree(bench.work / "a", bench.work / "x" / "other")
    for second in ("a", "./a", "a/", str(bench.work / "a"), "x/other"):
        bench.refused(SAME, "a", second)


# ---------------------------------------------------------------------------
# a job is missing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("missing", ["second", "first"])
@pytest.mark.parametrize("prog", ["poisson-tasks", "poisson tasks"])
def test_rp_11_a_missing_job_is_refused_and_shared_jobs_compares_the_rest(
    bench: Bench, missing: str, prog: str
) -> None:
    bench.folder("whole")
    bench.folder("short", skip=lacks(("landed:l1", 7)), agent="python v2.py")
    pair = ("whole", "short") if missing == "second" else ("short", "whole")
    count = {"second": "1 is only in the first and 0 only in the second",
             "first": "0 are only in the first and 1 only in the second"}[missing]
    typed = [*pair, "--store", "my store", "--accept", "0.1"]
    bench.refused(f"the two runs are not the same jobs: {count} (by setting: landed:l1 1)", *typed,
                  following=[f"{prog} export --to prove {pair[0]} {pair[1]} --store 'my store' "
                             "--accept 0.1 --shared-jobs"], prog=prog)

    answer = bench.answer(*typed, "--shared-jobs", prog=prog)
    jobs = {(setting, seed) for setting in SETTINGS for seed in SEEDS} - {("landed:l1", 7)}
    for run in (answer.before, answer.after):
        assert {key for key in run.rows if key[0] != WHOLE} == jobs
        assert len(run.whole()) == 40
    assert answer.notes()[0] == (
        f"compared on only the 109 jobs both runs hold: {count} (by setting: landed:l1 1), and a "
        "change in those does not show")
    assert answer.line("before") == f"{answer.before.id}  109 of 109 jobs passed"


def test_rp_11_a_setting_that_was_not_asked_for_refuses_nothing(bench: Bench) -> None:
    bench.folder("whole")
    bench.folder("short", skip=lacks(("landed:l1", 7)), agent="python v2.py")
    assert bench.answer("whole", "short", "--arm", "landed:l0").notes() == [SMALL]


def test_rp_11_the_settings_that_lack_a_job_are_counted_on_either_side_and_sorted(
    bench: Bench,
) -> None:
    bench.folder("a", skip=lacks(("landed:l1", 7), ("depth:d2", 1)))
    bench.folder("b", skip=lacks(("landed:l1", 8), ("baddata:b0", 2)))
    bench.refused("the two runs are not the same jobs: 2 are only in the first and 2 only in the "
                  "second (by setting: baddata:b0 1, depth:d2 1, landed:l1 2)", "a", "b",
                  following=["poisson-tasks export --to prove a b --shared-jobs"])


def test_rp_11_a_count_in_the_thousands_has_its_comma(bench: Bench) -> None:
    bench.folder("a", seeds=range(1, 1202), settings=("landed:l1",))
    bench.folder("b", seeds=range(1, 3), settings=("landed:l1",), agent="python v2.py")
    bench.refused("the two runs are not the same jobs: 1,199 are only in the first and 0 only in the "
                  "second (by setting: landed:l1 1,199)", "a", "b",
                  following=["poisson-tasks export --to prove a b --shared-jobs"])
    bench.folder("c", seeds=range(1, 1202), settings=("landed:l1",), agent="python v3.py")
    pair = bench.answer("a", "c")
    assert pair.ran.first == ("ok  both runs are in prove-runs: the same 1,201 jobs in each, 1 "
                              "attempt at a job")
    assert pair.line("before") == f"{pair.before.id}  1,201 of 1,201 jobs passed"


# ---------------------------------------------------------------------------
# a run that stopped early
# ---------------------------------------------------------------------------


def test_rp_34_a_run_that_stopped_early_is_named_where_a_job_is_missing(bench: Bench) -> None:
    six = [("landed:l1", seed) for seed in range(5, 11)]
    counts = {"b": "6 are only in the first and 0 only in the second (by setting: landed:l1 6)",
              "a": "0 are only in the first and 6 only in the second (by setting: landed:l1 6)"}
    bench.folder("a")
    bench.folder("b", stopped="interrupted", skip=lacks(*six))
    refusal = "the two runs are not the same jobs: {0}; the {1} run stopped early (interrupted)"
    bench.refused(refusal.format(counts["b"], "second"), "a", "b",
                  following=["poisson-tasks export --to prove a b --shared-jobs"])
    bench.refused(refusal.format(counts["a"], "first"), "b", "a",
                  following=["poisson-tasks export --to prove b a --shared-jobs"])
    assert bench.answer("a", "b", "--shared-jobs").notes() == [
        f"compared on only the 104 jobs both runs hold: {counts['b']}, and a change in those does "
        "not show",
        STOPPED.format("second", "interrupted") + NOT_COMPARED,
        SMALL.replace("10 jobs", "4 jobs")]


@pytest.mark.parametrize(("why", "said"), [
    ("interrupted", "interrupted"),
    ("broken_agent", "the agent's command did not run as given"),
    ("failure", "an unexpected failure")])
def test_rp_34_a_run_that_stopped_early_is_named_when_no_job_is_missing(
    bench: Bench, why: str, said: str
) -> None:
    """A run stopped after every first attempt still holds all its jobs."""
    bench.folder("a", attempts=2)
    bench.folder("early", attempts=2, stopped=why, agent="python v2.py",
                 skip=lambda setting, seed, attempt: attempt == 2 and seed > 5)
    first_one = "compared on the first attempt at each job, which both runs have"
    assert bench.answer("a", "early").notes() == [
        STOPPED.format("second", said) + NOT_COMPARED, first_one, SMALL]
    assert bench.answer("early", "a").notes() == [
        STOPPED.format("first", said) + NOT_COMPARED, first_one, SMALL]


def test_rp_34_both_are_named_when_both_stopped_and_none_when_none_did(bench: Bench) -> None:
    bench.folder("a", stopped="failure")
    bench.folder("b", stopped="broken_agent", agent="python v2.py")
    assert bench.answer("a", "b").notes() == [
        "the first run stopped early (an unexpected failure) and the second run stopped early (the "
        "agent's command did not run as given)" + NOT_COMPARED, SMALL]
    bench.folder("c")
    bench.folder("d", agent="python v2.py")
    pair = bench.answer("c", "d")
    assert pair.notes() == [SMALL]
    assert "stopped" not in pair.out


# ---------------------------------------------------------------------------
# other seconds allowed
# ---------------------------------------------------------------------------


def test_rp_13_other_seconds_refuse_a_pair_only_when_a_compared_attempt_ran_out(
    bench: Bench,
) -> None:
    late = {("landed:l1", 1, 2): LATE}
    bench.folder("a", attempts=2)
    bench.folder("late", words(late), attempts=2, timeout=20)
    bench.refused(TIMES.format("300", "20"), "a", "late")
    bench.refused(TIMES.format("20", "300"), "late", "a")
    bench.folder("first-late", words(late), attempts=2)
    bench.folder("quick", attempts=2, timeout=20.5)
    bench.refused(TIMES.format("300", "20.5"), "first-late", "quick")

    # none ran out of time, or none that is compared did
    bench.answer("a", "quick")
    bench.answer("a", "late", "--arm", "landed:l0")
    bench.folder("left-out", words({**late, ("landed:l1", 1, 1): NOT_JUDGED}), attempts=2, timeout=20)
    bench.answer("a", "left-out")
    bench.folder("once")
    bench.answer("once", "late")


def test_rp_13_the_same_seconds_never_refuse_a_pair(bench: Bench) -> None:
    bench.folder("a", words({("landed:l1", 1): LATE}))
    bench.folder("b", words({("landed:l0", 1): LATE}))
    bench.answer("a", "b")


# ---------------------------------------------------------------------------
# a folder that cannot be read
# ---------------------------------------------------------------------------


NO_REPORT = "{0} holds no report.json; give the folder a finished poisson-tasks test wrote"
NOT_WHOLE = "{0}/report.json is not a whole report; run that version of your agent again"
NO_FIRST = "{0} holds no job whose first attempt finished, so there is nothing to compare"


def _cut(bench: Bench) -> None:
    path = bench.work / "bad/report.json"
    path.write_bytes(path.read_bytes()[:-40])


UNREADABLE: dict[str, tuple[str, Callable[[Bench], Any]]] = {
    "gone": (NO_REPORT, lambda bench: shutil.rmtree(bench.work / "bad")),
    "empty": (NO_REPORT, lambda bench: (bench.work / "bad/report.json").unlink()),
    "cut off": (NOT_WHOLE, _cut),
    "a list": (NOT_WHOLE, lambda bench: (bench.work / "bad/report.json").write_text("[]", "utf-8")),
    "no set": (NOT_WHOLE, lambda bench: bench.edit("bad", lambda report: report.pop("set"))),
    "no episodes": (NOT_WHOLE, lambda bench: bench.edit(
        "bad", lambda report: report.pop("episodes"))),
    "an attempt with no label": (NOT_WHOLE, lambda bench: bench.edit(
        "bad", lambda report: report["episodes"][0].pop("label"))),
    "another schema": (
        "{0}/report.json is not a report this version of Tasks reads (poisson-tasks.test-report/9)",
        lambda bench: bench.edit("bad", lambda report: report.update(
            schema="poisson-tasks.test-report/9"))),
    "no schema": (
        "{0}/report.json is not a report this version of Tasks reads (it names no schema)",
        lambda bench: bench.edit("bad", lambda report: report.pop("schema"))),
    "no attempts": (NO_FIRST, lambda bench: bench.edit(
        "bad", lambda report: report.update(episodes=[]))),
    "no first attempts": (NO_FIRST, lambda bench: bench.edit(
        "bad", lambda report: [held.update(attempt=2) for held in report["episodes"]])),
}


@pytest.mark.parametrize("how", list(UNREADABLE))
def test_rp_32_a_folder_that_cannot_be_read_is_refused_in_its_own_words(
    bench: Bench, how: str
) -> None:
    said, spoil = UNREADABLE[how]
    bench.folder("good")
    bench.folder("bad", agent="python v2.py")
    spoil(bench)
    bench.refused(said.format("bad"), "good", "bad")
    bench.refused(said.format("bad"), "bad", "good")
    bench.refused(said.format("./bad"), "good", "./bad")


def test_rp_32_a_folder_without_the_tasks_of_a_job_to_compare_is_refused(bench: Bench) -> None:
    short = "{0} holds the tasks of only {1}; give the whole folder poisson-tasks test wrote"
    bench.folder("good")
    bench.folder("bad", agent="python v2.py")
    (bench.work / "bad" / tasks_file("landed:l1")).unlink()
    for pair in (("good", "bad"), ("bad", "good")):
        bench.refused(short.format("bad", "100 of the 110 jobs to compare"), *pair)
        bench.refused(short.format("bad", "0 of the 10 jobs to compare"), *pair, "--arm", "landed:l1")
        bench.answer(*pair, "--arm", "landed:l0")

    # a file that lacks one line of its own
    bench.folder("line", agent="python v3.py")
    path = bench.work / "line" / tasks_file("depth:d2")
    path.write_text("".join(path.read_text("utf-8").splitlines(keepends=True)[1:]), "utf-8")
    bench.refused(short.format("line", "109 of the 110 jobs to compare"), "good", "line")


def test_rp_32_the_first_folder_is_read_whole_before_the_second(bench: Bench) -> None:
    bench.folder("empty")
    bench.edit("empty", lambda report: report.update(episodes=[]))
    bench.refused(NO_FIRST.format("empty"), "empty", "gone")
    bench.refused(NO_REPORT.format("gone"), "gone", "empty")


# ---------------------------------------------------------------------------
# no job is left
# ---------------------------------------------------------------------------


def test_rp_50_a_pair_with_no_job_left_to_compare_is_refused(bench: Bench) -> None:
    """Also when each run lost the jobs the other kept."""
    bench.folder("a")
    bench.folder("lost", lambda *_: NOT_JUDGED)
    bench.refused(NOTHING_LEFT, "a", "lost")
    bench.refused(NOTHING_LEFT, "lost", "a")
    bench.folder("odd", lambda setting, seed, attempt: NOT_JUDGED if seed % 2 else "passed")
    bench.folder("even", lambda setting, seed, attempt: "passed" if seed % 2 else NOT_JUDGED)
    bench.refused(NOTHING_LEFT, "odd", "even")


# ---------------------------------------------------------------------------
# two things wrong at once
# ---------------------------------------------------------------------------


NO_SUCH = "no run holds the setting landed:l9; they hold " + ", ".join(
    sorted(SETTINGS)[:-1]) + f" and {sorted(SETTINGS)[-1]}"


def _late(**changed: Any) -> dict[str, Any]:
    return {"word": words({("landed:l1", 1): LATE}), "timeout": 20, **changed}


def _without_tasks(name: str) -> Callable[[Bench], Any]:
    return lambda bench: (bench.work / name / tasks_file("landed:l1")).unlink()


BOTH: dict[str, tuple[dict[str, Any], dict[str, Any], tuple[str, ...],
                      Callable[[Bench], Any] | None, str]] = {
    # what the first and the second folder are, the options, what else is done, what is said
    "a setting no run holds, and the same run": (
        {}, {}, ("--arm", "landed:l9"), None, NO_SUCH),
    "a setting no run holds, and another tool file": (
        {}, {"file": "e" * 64}, ("--arm", "landed:l9"), None, NO_SUCH),
    "another tool file and another name": (
        {}, {"file": "e" * 64, "set_name": "pay"}, (), None, TOOLS),
    "another name and another generator": (
        {}, {"set_name": "pay", "own_tools": "0" * 64}, (), None, NAMES),
    "another generator and another split": (
        {}, {"own_tools": "0" * 64, "split": "train"}, (), None, MADE_BY.format(by="")),
    "another split, and so no job in common": (
        {}, {"split": "train", "seeds": range(11, 21)}, (), None, SPLITS.format("eval", "train")),
    "no job in common, and other seconds with one run out": (
        {"settings": ("landed:l1",)}, _late(settings=("landed:l1",), seeds=range(11, 21)), (), None,
        "the two runs have no job in common: 10 are only in the first and 10 only in the second (by "
        "setting: landed:l1 20)"),
    "a job missing, and other seconds with one run out": (
        {}, _late(skip=lacks(("landed:l1", 7))), (), None,
        "the two runs are not the same jobs: 1 is only in the first and 0 only in the second (by "
        "setting: landed:l1 1)"),
    "other seconds with one run out, and a tasks file gone": (
        {}, _late(), (), _without_tasks("b"), TIMES.format("300", "20")),
    "the tasks of both folders gone": (
        {}, {"agent": "python v2.py"}, (),
        lambda bench: (_without_tasks("a")(bench), _without_tasks("b")(bench)),
        "a holds the tasks of only 100 of the 110 jobs to compare; give the whole folder "
        "poisson-tasks test wrote"),
    "a tasks file gone, and no job left": (
        {}, {"word": lambda *_: NOT_JUDGED}, (), _without_tasks("b"),
        "b holds the tasks of only 100 of the 110 jobs to compare; give the whole folder "
        "poisson-tasks test wrote"),
    "no job left, and a store that is a file": (
        {}, {"word": lambda *_: NOT_JUDGED}, ("--store", "taken"),
        lambda bench: (bench.work / "taken").write_text("here", "utf-8"), NOTHING_LEFT),
    "a job missing, and a store that is a file": (
        {}, {"skip": lacks(("landed:l1", 7))}, ("--store", "taken"),
        lambda bench: (bench.work / "taken").write_text("here", "utf-8"),
        "the two runs are not the same jobs: 1 is only in the first and 0 only in the second (by "
        "setting: landed:l1 1)"),
}


@pytest.mark.parametrize("what", list(BOTH))
def test_rp_57_of_two_things_wrong_the_one_checked_first_is_said(bench: Bench, what: str) -> None:
    first, second, options, then, said = BOTH[what]
    bench.folder("a", **first)
    bench.folder("b", **second)
    if then is not None:
        then(bench)
    following = []
    if said.startswith("the two runs are not the same jobs"):
        following = [" ".join(("poisson-tasks export --to prove a b", *options, "--shared-jobs"))]
    bench.refused(said, "a", "b", *options, following=following)


def test_rp_57_a_folder_that_cannot_be_read_comes_before_a_setting_no_run_holds(
    bench: Bench,
) -> None:
    """And of two that cannot be, the first is said."""
    bench.folder("a")
    bench.refused(NO_REPORT.format("gone"), "a", "gone", "--arm", "landed:l9")
    bench.refused(NO_REPORT.format("gone"), "gone", "a", "--arm", "landed:l9", "--store", "a/report.json")
    bench.refused(NO_REPORT.format("gone"), "gone", "away")


def test_rp_57_half_of_the_first_run_comes_before_another_second_run(bench: Bench) -> None:
    bench.folder("a")
    bench.folder("b", words({("landed:l1", 1): FAILED}))
    pair = bench.answer("a", "b")
    (bench.work / "prove-runs" / pair.before.id / "manifest.json").unlink()
    manifest = bench.work / "prove-runs" / pair.after.id / "manifest.json"
    text = manifest.read_text("utf-8")
    export = stored("prove-runs", pair.after.id).manifest.environment["export"]
    manifest.write_text(text.replace(export, "0" * 64), "utf-8")
    bench.refused(f"prove-runs/{pair.before.id} is not a whole run; delete it, or give --store "
                  "another folder", "a", "b")
    bench.refused(f"prove-runs already holds another run named {pair.after.id}; give --store another "
                  "folder", "b", "a")
