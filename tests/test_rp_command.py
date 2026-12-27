"""`poisson-tasks export --to prove BEFORE AFTER`: its options, its lines and its `--json` document.

- An option of the other target, a count of folders other than two and a change that is not
  between 0 and 1 are wrong command lines, exit 2, with their own words and no document.  These
  tests need no Prove: the command line is read before Prove is looked for.
- An answer is one result on stdout, its lines and notes in one order; a refusal is on stderr.
- Every `next:` line runs as it is printed, whatever is in a folder's name.
- The command says no rate, no p-value and no verdict of its own: Prove works those out.
"""

from __future__ import annotations

import re
import shlex
import subprocess
import sys
from typing import Any

import pytest

from tests.fd5_support import base_env, json_keys, strict_json, tree
from tests.rp_support import (
    FAILED,
    LATE,
    NO_REPLY,
    NOT_JUDGED,
    SCHEMA,
    SETTINGS,
    SMALL,
    STORE,
    WHOLE,
    Bench,
    bench,
    failing,
    labelled,
    needs_prove,
    next_lines,
    words,
    world,
)

__all__ = ["bench", "world"]


# ---------------------------------------------------------------------------
# a wrong command line
# ---------------------------------------------------------------------------


def wrong_line(bench: Bench, sentence: str, *argv: str) -> None:
    """`export` with these words is a wrong command line: this one line, exit 2, no document and
    nothing written."""
    before = tree(bench.work)
    for json in ((), ("--json",)):
        ran = bench.run(*argv, *json)
        assert (ran.code, ran.out, ran.err) == (2, "", f"error: {sentence}\n"), ran
    assert tree(bench.work) == before


TWO = "--to prove takes two folders, the earlier run first"


@pytest.mark.parametrize("folders", [(), ("a",), ("a", "b", "c")])
def test_rp_36_any_number_of_folders_but_two_is_refused(
    bench: Bench, folders: tuple[str, ...]
) -> None:
    for name in "abc":
        bench.folder(name, agent=f"python {name}.py")
    wrong_line(bench, TWO, "--to", "prove", *folders)


OUT = "--out is for --to verifiers; --to prove writes to --store"
FORCE = "--force is for --to verifiers; --to prove never writes over a run"
CONFIG = ("--config is for --to verifiers; --to prove reads the two folders and no settings file")


@pytest.mark.parametrize(("typed", "said"), [
    (("--out", "x"), OUT), (("--force",), FORCE), (("--config", "x"), CONFIG),
    (("--config", "x", "--force", "--out", "x"), OUT), (("--config", "x", "--force"), FORCE)])
def test_rp_40_to_prove_refuses_the_other_targets_options(
    bench: Bench, typed: tuple[str, ...], said: str
) -> None:
    """The first of them that holds is said, before the count of folders is looked at."""
    bench.folder("a")
    bench.folder("b", agent="python v2.py")
    wrong_line(bench, said, "--to", "prove", "a", "b", *typed)
    wrong_line(bench, said, "--to", "prove", "a", *typed)


FOR_PROVE = (
    (("a", "b"), "folders are for --to prove; --to verifiers reads the settings file"),
    (("--store", "s"), "--store is for --to prove; --to verifiers writes to --out"),
    (("--arm", "landed:l1"), "--arm is for --to prove; --to verifiers writes every setting of the "
                             "settings file"),
    (("--no-whole-set",), "--no-whole-set is for --to prove"),
    (("--shared-jobs",), "--shared-jobs is for --to prove"),
    (("--accept", "0.1"), "--accept is for --to prove"),
)


@pytest.mark.parametrize("to", [(), ("--to", "verifiers")], ids=["no --to", "--to verifiers"])
@pytest.mark.parametrize("place", range(len(FOR_PROVE)))
def test_rp_40_to_verifiers_refuses_what_is_for_prove(
    bench: Bench, to: tuple[str, ...], place: int
) -> None:
    """Also without `--to`, since verifiers is the default.  Of several, the first in this order is
    said, whatever the order they were typed in."""
    typed, said = FOR_PROVE[place]
    wrong_line(bench, said, *to, *typed)
    wrong_line(bench, said, *to, *(word for held, _ in reversed(FOR_PROVE[place + 1:])
                                   for word in held if held != ("a", "b")), *typed)


def test_rp_40_another_runner_is_refused_with_the_two_there_are(bench: Bench) -> None:
    wrong_line(bench, '"x" is not a runner export writes for; it is one of verifiers or prove',
               "--to", "x")


@pytest.mark.parametrize("change", ["0", "1", "-0.1", "1.5", "nan", "inf", "much"])
def test_rp_30_accept_takes_a_change_between_0_and_1(bench: Bench, change: str) -> None:
    """Whatever else is on the line, since it is read first."""
    said = f"argument --accept: takes a change between 0 and 1, as 0.10, not {change}"
    before = tree(bench.work)
    for argv in (("--to", "prove", "a", "b"), ("--to", "prove", "--out", "x"), ("--store", "s")):
        ran = bench.run(*argv, f"--accept={change}")
        assert (ran.code, ran.out, ran.err) == (2, "", f"error: {said}\n"), ran
    assert tree(bench.work) == before


HELP = {
    "BEFORE AFTER": "with --to prove: two finished test folders, the earlier run first",
    "--to": "where the result goes: verifiers, the settings another runner reads, or prove, two "
            "finished runs to compare (default: verifiers)",
    "--store DIR": "with --to prove: the Prove store to write to (default: prove-runs)",
    "--arm ID": "with --to prove: compare only this setting, as landed:l1; repeat it for more "
                "(default: every setting)",
    "--no-whole-set": "with --to prove: leave out the row that compares the whole set (default: it "
                      "is there when two or more settings are)",
    "--shared-jobs": "with --to prove: compare only the jobs both runs hold, when each does not hold "
                     "them all; this can hide jobs a broken version never finished (default: "
                     "refuse)",
    "--accept CHANGE": "with --to prove: the smallest change the comparison must be able to see, as "
                       "0.10 (default: Prove's own, 0.200)",
}


@pytest.mark.parametrize("option", list(HELP))
def test_rp_40_the_help_says_what_each_option_is_for(bench: Bench, option: str) -> None:
    ran = bench.run("--help")
    assert ran.code == 0, ran
    text = " ".join(ran.out.split())
    assert f"{option} " in text, ran
    assert HELP[option] in text, ran


# ---------------------------------------------------------------------------
# the settings that are compared
# ---------------------------------------------------------------------------


@needs_prove
def test_rp_07_the_whole_set_row_and_its_line_can_be_left_out(bench: Bench) -> None:
    bench.folder("a")
    bench.folder("b", failing(("landed:l1", 1)))
    full = bench.answer("a", "b")
    assert full.before.settings() == full.after.settings() == sorted([*SETTINGS, WHOLE])
    assert full.line("settings") == (
        "11, each compared on its own; a job passes when every attempt compared passed")
    less = bench.answer("a", "b", "--no-whole-set")
    assert less.before.settings() == less.after.settings() == sorted(SETTINGS)
    assert WHOLE not in less.out


@needs_prove
def test_rp_07_only_the_settings_asked_for_are_compared(bench: Bench) -> None:
    bench.folder("a")
    bench.folder("b", failing(("landed:l1", 1), ("faults:f1", 2)))
    two = bench.answer("a", "b", "--arm", "landed:l1", "--arm", "landed:l0", "--arm", "landed:l1")
    assert two.after.settings() == ["landed:l0", "landed:l1", WHOLE]
    assert {tuple(row["meta"]["settings"]) for row in two.after.whole()} == {
        ("landed:l0", "landed:l1")}
    assert two.ran.first == ("ok  both runs are in prove-runs: the same 20 jobs in each, 1 attempt at "
                             "a job")
    assert two.line("after") == f"{two.after.id}  19 of 20 jobs passed"
    assert two.line("whole set") == (
        "one row more: the 20 jobs ask for 10 different things, and one of those passes when every "
        "job asking for it passed")

    one = bench.answer("a", "b", "--arm", "landed:l1")
    assert one.after.settings() == ["landed:l1"], "one setting has no row of the whole set"
    assert WHOLE not in one.out
    assert one.line("settings") == (
        "1, compared on its own; a job passes when every attempt compared passed")


@needs_prove
def test_rp_07_a_setting_neither_run_holds_is_refused_with_the_ones_there_are(
    bench: Bench,
) -> None:
    bench.folder("a", settings=("landed:l1", "baddata:b0"))
    bench.folder("b", settings=("depth:d2", "baddata:b0"))
    held = "they hold baddata:b0, depth:d2 and landed:l1"
    bench.refused(f"no run holds the setting landed:l9; {held}", "a", "b", "--arm", "landed:l9")
    bench.refused(f"no run holds the settings landed:l9 and faults:f7; {held}", "a", "b", "--arm",
                  "landed:l9", "--arm", "landed:l1", "--arm", "faults:f7", "--arm", "landed:l9")


# ---------------------------------------------------------------------------
# the lines of an answer
# ---------------------------------------------------------------------------


@needs_prove
def test_rp_54_an_answers_lines_and_notes_come_in_one_order(bench: Bench) -> None:
    """A pair with every line and every note there is."""
    bench.folder("a", attempts=2)
    bench.folder("b", words({("landed:l1",): NOT_JUDGED, ("landed:l0", 1): NOT_JUDGED,
                             ("faults:f1", 2, 1): LATE, ("faults:f1", 3, 1): NO_REPLY}),
                 attempts=3, stopped="interrupted",
                 skip=lambda setting, seed, attempt: (setting, seed) == ("depth:d2", 4))
    pair = bench.answer("a", "b", "--shared-jobs")
    before, after = pair.before.id, pair.after.id
    assert pair.ran.err == ""
    assert pair.ran.lines == [
        "ok  both runs are in prove-runs: the same 109 jobs in each, 2 attempts at a job",
        f"  before     {before}  98 of 98 jobs passed",
        f"  after      {after}  96 of 98 jobs passed · 1 attempt ran out of time, counted as failed · "
        "1 attempt ended with an error or no reply, counted as failed",
        "  left out   11 jobs, from both runs: an attempt at each could not be judged (0 in the first "
        "run, 11 in the second)",
        "  settings   10, each compared on its own; a job passes when every attempt compared passed",
        "  whole set  one row more: the 98 jobs ask for 39 different things, and one of those passes "
        "when every job asking for it passed",
        "  note       compared on only the 109 jobs both runs hold: 1 is only in the first and 0 only "
        "in the second (by setting: depth:d2 1), and a change in those does not show",
        "  note       the second run stopped early (interrupted): a job or an attempt that did not "
        "finish is not compared, and may be one that fails",
        "  note       compared on the first 2 attempts at each job, which both runs have",
        "  note       no job of landed:l1 is left to compare: at each of them an attempt could not be "
        "judged",
        "  note       " + SMALL.replace("10 jobs", "9 jobs"),
        f"next: poisson-prove diff {before} {after}"]


@needs_prove
def test_rp_54_the_labels_are_as_wide_as_the_longest_that_is_printed(bench: Bench) -> None:
    bench.folder("a")
    bench.folder("b", words({("landed:l1", 1): NOT_JUDGED}))
    bench.folder("c", failing(("landed:l1", 1)))
    clean = bench.answer("a", "c")
    assert clean.ran.err == ""
    assert [name for name, _ in labelled(clean.ran)] == [
        "before", "after", "settings", "whole set", "note"], "nothing was left out"
    for argv, longest in ((("a", "c"), "whole set"), (("a", "c", "--no-whole-set"), "settings"),
                          (("a", "b", "--no-whole-set"), "left out")):
        ran = bench.answer(*argv).ran
        assert max((name for name, _ in labelled(ran)), key=len) in (longest, "settings")
        for line, (name, text) in zip(ran.lines[1:-1], labelled(ran), strict=True):
            assert line == f"  {name:<{len(longest)}}  {text}", ran


@needs_prove
@pytest.mark.parametrize("argv", [("a", "a"), ("a", "gone"), ("a", "b", "--arm", "landed:l9")])
def test_rp_54_a_refusal_writes_nothing_on_stdout(bench: Bench, argv: tuple[str, ...]) -> None:
    bench.folder("a")
    bench.folder("b", agent="python v2.py")
    ran = bench.export(*argv)
    assert (ran.code, ran.out) == (1, ""), ran
    assert ran.err.startswith("error: ") and next_lines(ran.err) == [], ran


# ---------------------------------------------------------------------------
# the document
# ---------------------------------------------------------------------------


KEYS = ["schema", "verdict", "sentence", "to", "store", "before", "after", "jobs", "jobs_compared",
        "attempts", "settings", "whole_set", "requests", "notes", "next"]
SIDE = ["run", "folders", "passed", "ran_out_of_time", "ended_without_reply", "could_not_be_judged"]


@needs_prove
def test_rp_37_the_document_of_an_answer(bench: Bench) -> None:
    bench.folder("a", attempts=2)
    bench.folder("b", words({("landed:l1", 1): NOT_JUDGED, ("landed:l0", 2, 1): LATE,
                             ("depth:d2", 3, 2): NO_REPLY, ("faults:f0", 2): FAILED}), attempts=2)
    plain = bench.answer("./a", "b", "--store", "s")
    ran = bench.export("./a", "b", "--store", "s", "--json")
    assert (ran.code, ran.err) == (0, ""), ran
    document = strict_json(ran.out)
    assert json_keys(ran.out) == KEYS
    assert list(document["before"]) == list(document["after"]) == SIDE
    assert document == {
        "schema": SCHEMA, "verdict": "ok", "sentence": plain.ran.first.removeprefix("ok  "),
        "to": "prove", "store": "s",
        "before": {"run": plain.before.id, "folders": ["./a"], "passed": 109, "ran_out_of_time": 0,
                   "ended_without_reply": 0, "could_not_be_judged": 0},
        "after": {"run": plain.after.id, "folders": ["b"], "passed": 106, "ran_out_of_time": 1,
                  "ended_without_reply": 1, "could_not_be_judged": 1},
        "jobs": 110, "jobs_compared": 109, "attempts": 2, "settings": sorted(SETTINGS),
        "whole_set": True, "requests": 40,
        "notes": [SMALL.replace("10 jobs", "9 jobs")],
        "next": [f"poisson-prove diff {plain.before.id} {plain.after.id} --store s"]}
    assert document["whole_set"] is True


@needs_prove
def test_rp_37_the_document_with_no_whole_set_and_with_no_note(bench: Bench) -> None:
    bench.folder("a", seeds=range(1, 31), settings=("landed:l1", "landed:l0"))
    bench.folder("b", seeds=range(1, 31), settings=("landed:l1", "landed:l0"), agent="python v2.py")
    ran = bench.export("a", "b", "--no-whole-set", "--json")
    document = strict_json(ran.out)
    assert json_keys(ran.out) == KEYS
    assert (document["whole_set"], document["requests"], document["notes"]) == (False, None, [])
    assert document["store"] == STORE


@needs_prove
def test_rp_37_the_document_of_a_refusal(bench: Bench) -> None:
    bench.folder("a")
    bench.folder("short", skip=lambda setting, seed, attempt: seed == 1, agent="python v2.py")
    same = "both folders hold the same run, so there is nothing to compare"
    ran = bench.refused(same, "a", "a", "--json")
    assert json_keys(ran.out) == ["schema", "verdict", "sentence"]
    assert strict_json(ran.out) == {"schema": SCHEMA, "verdict": "refused", "sentence": same}

    ran = bench.export("a", "short", "--json")
    document = strict_json(ran.out)
    assert ran.code == 1 and json_keys(ran.out) == ["schema", "verdict", "sentence", "next"]
    assert document["verdict"] == "refused"
    assert ran.err_lines == [f"error: {document['sentence']}", f"  next: {document['next'][0]}"]
    assert document["next"] == ["poisson-tasks export --to prove a short --json --shared-jobs"]


# ---------------------------------------------------------------------------
# the next steps run as printed
# ---------------------------------------------------------------------------


@needs_prove
def test_rp_20_every_next_line_runs_as_it_is_printed(bench: Bench) -> None:
    """A space, an `&` and a quote in the names.  A shell runs the commands, with this
    interpreter's `poisson-tasks` and `poisson-prove` on its path."""
    store = "a store's & co"
    bench.folder("my runs/pay & co-1")
    bench.folder("my runs/pay & co's-2", failing(("landed:l0", 2)),
                 skip=lambda setting, seed, attempt: (setting, seed) == ("landed:l1", 7))
    programs = bench.world.home / "bin"
    programs.mkdir()
    for name in ("poisson-tasks", "poisson-prove"):
        path = programs / name
        path.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -m {name.replace("-", "_")} '
                        '"$@"\n', "utf-8")
        path.chmod(0o755)

    def shell(command: str) -> str:
        done = subprocess.run(["/bin/sh", "-c", command], cwd=bench.work, capture_output=True,
                              env=base_env(bench.world, {"PATH": f"{programs}:/usr/bin:/bin"}),
                              text=True, timeout=300, check=False)
        assert done.returncode == 0, done
        return done.stdout

    ran = bench.export("my runs/pay & co-1", "my runs/pay & co's-2", "--store", store)
    assert ran.code == 1, ran
    (again,) = next_lines(ran.err)
    assert shlex.split(again) == ["poisson-tasks", "export", "--to", "prove", "my runs/pay & co-1",
                                  "my runs/pay & co's-2", "--store", store, "--shared-jobs"]
    (compare,) = next_lines(shell(again))
    typed = shlex.split(compare)
    assert typed[:2] == ["poisson-prove", "diff"] and typed[4:] == ["--store", store]
    assert re.fullmatch("pay-co-1-[0-9a-f]{6}", typed[2]) and re.fullmatch(
        "pay-co-s-2-[0-9a-f]{6}", typed[3])
    assert "paired test on shared seeds" in shell(compare)


# ---------------------------------------------------------------------------
# no figure and no verdict of its own
# ---------------------------------------------------------------------------


PROVES_OWN = re.compile(
    r"\b(significan\w*|p-?values?|power\w*|mcnemar\w*|holm|replicates?|conditions?|confiden\w*|worse|"
    r"safer|unchanged|trades?|rates?|percent\w*)\b|\d\s*%", re.IGNORECASE)
"""What only Prove may say."""


@needs_prove
def test_rp_19_no_rate_p_value_or_verdict_is_printed(bench: Bench) -> None:
    bench.folder("a", attempts=2)
    bench.folder("b", words({("landed:l1",): FAILED, ("landed:l0", 1): NOT_JUDGED,
                             ("faults:f1", 2, 1): LATE, ("faults:f1", 3): NO_REPLY}),
                 attempts=3, stopped="broken_agent")
    bench.folder("c", skip=lambda setting, seed, attempt: seed == 3, agent="python v3.py")
    bench.folder("d", words({("lagged:g1",): NOT_JUDGED}), stopped="interrupted", timeout=20)
    bench.folder("late", words({("depth:d2", 1): LATE}), timeout=20)
    calls: list[tuple[int, tuple[str, ...]]] = [
        (0, ("a", "b")), (0, ("b", "a", "--accept", "0.1")), (1, ("a", "c")),
        (0, ("a", "c", "--shared-jobs")), (0, ("a", "d", "--no-whole-set")),
        (0, ("a", "b", "--arm", "landed:l1")), (1, ("a", "a")), (1, ("a", "late")),
        (1, ("a", "gone")), (1, ("a", "b", "--arm", "landed:l9")), (2, ("a", "b", "--accept", "2"))]

    def said(value: Any) -> str:
        """Every text of a document, without the names of runs and folders."""
        if isinstance(value, dict):
            return "\n".join([*value, *(said(held) for key, held in value.items()
                                        if key not in ("run", "folders"))])
        return "\n".join(map(said, value)) if isinstance(value, list) else str(value)

    for code, argv in calls:
        for extra in ((), ("--json",)):
            ran = bench.export(*argv, *extra)
            assert ran.code == code, ran
            out = said(strict_json(ran.out)) if extra and ran.out else ran.out
            for text in (out, ran.err):
                for run in re.findall(r"\b(?:a|b|c|d|late)-[0-9a-f]{6}\b", text):
                    text = text.replace(run, "RUN")
                found = PROVES_OWN.search(text)
                assert found is None, f"{found}\n{ran}"
