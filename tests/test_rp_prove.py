"""`export --to prove`, and then Prove's own commands on the two runs.

One broken setting reads `worse` and fails `check`; the other way round it reads `safer`; two runs
that never failed pass.  A setting with no job left to compare is named by the export, and `check`
fails on it.  The smallest change `--accept` names is the threshold Prove prints.

`check` on two runs that never failed, and on a setting with nothing to compare, needs Prove
0.7.5: before it the first is refused and the second is passed over.
"""

from __future__ import annotations

import shlex

import pytest

from tests.fd5_support import strict_json
from tests.rp_support import (
    NOT_JUDGED,
    SEEDS,
    SETTINGS,
    SMALL,
    STORE,
    WHOLE,
    Answer,
    Bench,
    Prove,
    bench,
    failing,
    needs_prove,
    next_lines,
    words,
    world,
)

__all__ = ["bench", "world"]
pytestmark = needs_prove


def as_printed(bench: Bench, pair: Answer) -> Prove:
    """The comparison, by the command the export printed."""
    (line,) = next_lines(pair.out)
    program, *argv = shlex.split(line)
    assert program == "poisson-prove", line
    return bench.prove(*argv, "--plain")


def test_rp_38_a_broken_setting_reads_worse_and_the_other_way_round_safer(bench: Bench) -> None:
    bench.folder("a")
    bench.folder("b", failing(("landed:l1",)), agent="python v2.py")
    pair = bench.answer("a", "b")
    assert as_printed(bench, pair).first == (
        "worse  failed: 0 safer, 2 worse (paired test on shared seeds)")
    checked = bench.prove("check", pair.before.id, pair.after.id, "--event", "failed")
    assert checked.code == 4, checked
    turned = bench.answer("b", "a")
    assert (turned.before.id, turned.after.id) == (pair.after.id, pair.before.id)
    assert as_printed(bench, turned).first == (
        "safer  failed: 2 safer, 0 worse (paired test on shared seeds)")


def test_rp_38_two_runs_that_never_failed_pass_the_check(bench: Bench) -> None:
    bench.folder("a")
    bench.folder("c", agent="python v3.py")
    pair = bench.answer("a", "c")
    checked = bench.prove("check", pair.before.id, pair.after.id, "--event", "failed")
    assert checked.code == 0, checked


def test_rp_30_the_change_accepted_is_the_threshold_prove_prints(bench: Bench) -> None:
    """One job failed on each side: the word that prints the threshold."""
    bench.folder("a", failing(("landed:l1", 1)))
    bench.folder("b", failing(("landed:l1", 2)))
    for typed, threshold in (((), "0.200"), (("--accept", "0.10"), "0.100")):
        pair = bench.answer("a", "b", *typed)
        said = " ".join(bench.diff(pair).out.split())
        assert f"threshold {threshold}" in said, said
        held = pair.before.manifest.environment
        assert held.get("max_mde_accepted") == (0.1 if typed else None)


def few(count: str) -> str:
    return SMALL.replace("10 jobs", count)


def test_rp_39_the_note_on_few_jobs_counts_the_smallest_setting_that_is_compared(
    bench: Bench,
) -> None:
    """Below 30 jobs it is there, and at 30 it is not."""
    thirty = range(1, 31)
    bench.folder("a", seeds=thirty)
    bench.folder("b", seeds=thirty, agent="python v2.py")
    assert bench.answer("a", "b").notes() == []
    bench.folder("short", seeds=thirty, agent="python v3.py",
                 skip=lambda setting, seed, attempt: (setting, seed) == ("landed:l1", 30))
    assert bench.answer("a", "short", "--shared-jobs").notes()[1:] == [few("29 jobs")]
    assert bench.answer("a", "short", "--arm", "landed:l0").notes() == []
    bench.folder("lost", words({("landed:l1", 30): NOT_JUDGED}), seeds=thirty)
    assert bench.answer("a", "lost").notes() == [few("29 jobs")], "a job left out is not counted"
    bench.folder("c", seeds=(1,))
    bench.folder("d", seeds=(1,), agent="python v2.py")
    assert bench.answer("c", "d").notes() == [few("1 job")]


EMPTIED = "no job of {0} is left to compare: at each of them an attempt could not be judged"


def test_rp_39_a_setting_with_no_job_left_is_named_and_counted_nowhere(bench: Bench) -> None:
    thirty = range(1, 31)
    bench.folder("a", seeds=thirty)
    bench.folder("b", words({("landed:l1",): NOT_JUDGED}), seeds=thirty)
    pair = bench.answer("a", "b")
    others = sorted(set(SETTINGS) - {"landed:l1"})
    assert pair.notes() == [EMPTIED.format("landed:l1")]
    assert pair.line("settings").startswith("10, each compared on its own; ")
    assert strict_json(bench.export("a", "b", "--json").out)["settings"] == others
    for run, outcome in ((pair.before, "passed"), (pair.after, None)):
        assert run.manifest.environment["settings"] == others
        assert {run.outcome("landed:l1", seed) for seed in thirty} == {outcome}, "its rows are stored"

    # two emptied settings have a line each, sorted; the small-setting note does not count them
    bench.folder("c")
    bench.folder("d", words({("landed:l1",): NOT_JUDGED, ("depth:d2",): NOT_JUDGED}))
    assert bench.answer("c", "d").notes() == [
        EMPTIED.format("depth:d2"), EMPTIED.format("landed:l1"), SMALL]


def test_rp_39_one_setting_left_of_two_has_no_whole_set_row(bench: Bench) -> None:
    bench.folder("a")
    bench.folder("b", words({("landed:l1",): NOT_JUDGED}))
    pair = bench.answer("a", "b", "--arm", "landed:l0", "--arm", "landed:l1")
    for run in (pair.before, pair.after):
        assert run.settings() == ["landed:l0", "landed:l1"]
        assert run.count == 2 * len(SEEDS)
        assert run.manifest.environment["whole_set"] is False
    assert WHOLE not in pair.out
    assert pair.line("settings").startswith("1, compared on its own; ")


@pytest.mark.parametrize("elsewhere", [(), (("depth:d2", 1),)], ids=["no failure", "a failure"])
def test_rp_39_check_fails_on_a_setting_with_no_job_left_and_names_it(
    bench: Bench, elsewhere: tuple[tuple[str, int], ...]
) -> None:
    """Whether or not a job of another setting failed, in both runs alike."""
    bench.folder("a", failing(*elsewhere))
    bench.folder("b", words({("landed:l1",): NOT_JUDGED}, failing(*elsewhere)))
    pair = bench.answer("a", "b")
    checked = bench.prove("check", pair.before.id, pair.after.id, "--event", "failed",
                          "--store", STORE)
    assert checked.code == 4, checked
    assert "setting landed:l1" in checked.out + checked.err, checked
