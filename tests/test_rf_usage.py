"""A wrong command line under `--json` prints nothing on stdout, frozen as tests.

Exit 2 is a command line that is wrong: one `error:` line on stderr and nothing on stdout, with
`--json` as without it.  It comes from the parser's own error (an unknown or abbreviated option),
from a `raise Usage(...)` in a verb, and from no verb at all.

The invariant, **I14.4** (a guard: it holds before the change to refusals under `--json` and must
keep holding): a corpus under `--json` has one case for each `raise Usage` in
`src/poisson_tasks/cli/` (scanned with `ast`, as the refusal walk scans its sites), one for the
parser's own error (an unknown option, and an abbreviated one), and one for no verb
(`poisson-tasks --json`).  Each exits 2 with stdout empty and exactly one `error:` line on stderr,
and the case reaches the site it is for.  A `Usage` site added without a case fails the scan.

The two cases that need the verifiers extra (`card RUN --compare RUN` and `run --offline`, both
behind the verb's check for the extra) are on `tests/needs_verifiers.txt`.

Retrofitted for 0.6.0: `generate` refuses an option that is read only with `--knob` or `--arm` and
is given alone, one more `raise Usage`, so 30 in place of 29.  Then `holdout` joined with six, so
36: a list with no name or no file, no test list, and options that do not go together.  Then
`generate` refuses what would change nothing beside `--arm` or `--knob`, two more, and `--task` or
`--seed` with no `--show` or both at once, two more, so 40.  Then it refuses `--show` with
`--print`, and `--out` or `--force` beside either, two more, so 42.  Then `export` writes for
Poisson Prove too, and refuses in one place an option that is for the other runner, so 43.
"""

from __future__ import annotations

import dataclasses
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.fd5_support import World, invoke, world
from tests.rf_support import (
    ACME,
    QUIET,
    RUN_042,
    RowWorld,
    own_file,
    raises_of,
    reached,
)

__all__ = ["world"]


@dataclasses.dataclass(frozen=True)
class Case:
    site: str
    argv: tuple[str, ...]
    why: str
    prepare: Callable[[RowWorld], None] = lambda rw: None
    extra: bool = False
    unreachable: str | None = None
    """Why no argv, file or patch of a callee's input reaches the site, when none does."""


def _run_folder(rw: RowWorld) -> None:
    shutil.copytree(RUN_042, rw.work / "run")


def _acme(rw: RowWorld) -> None:
    shutil.copy(ACME, rw.work / "tools.json")


def _own(rw: RowWorld) -> None:
    own_file(rw)


CORPUS = [
    Case("_card.py:card#1", ("card", "--published", "--check", "x"), "two jobs at once"),
    Case("_card.py:card#2", ("card", "--published", "nope"), "not a published card"),
    Case("_card.py:_run_card#1", ("card", "run", "--compare", "run"),
         "--compare names this run's own folder", _run_folder, extra=True),
    Case("_common.py:arm_from_typed#1", ("generate", "--arm", "dpeth:d1"), "not an arm id"),
    Case("_common.py:arm_from_typed#2", ("generate", "--arm", "depth:d99"),
         "deeper than the generator goes"),
    Case("_export.py:_refuse_options#1", ("export", "--to", "prove"),
         "two finished runs to compare, and none given"),
    Case("_export.py:export#1", ("export", "--to", "elsewhere"),
         "a runner export does not write for"),
    Case("_generate.py:_plan_from_flags#1",
         ("generate", "--arm", "depth:d1", "--tasks-per-level", "0"), "no tasks, with --arm"),
    Case("_generate.py:_plan_from_flags#2", ("generate", "--knob", "depth", "--levels", "99"),
         "a level the knob does not have, with --knob"),
    Case("_generate.py:_own_plan_from_flags#1",
         ("generate", "--knob", "faults", "--tasks-per-level", "0"),
         "own tools: a flag the library refuses", _own),
    Case("_generate.py:_own_plan_from_flags#2", ("generate", "--arm", "nope:x1"),
         "own tools: not an arm of the plan", _own),
    Case("_generate.py:_own_plan_from_flags#3", (), "own tools: an arm id read again refused",
         unreachable=(
             "every name that gets here is one of the plan's own arm ids, which `knobs.arm_id` "
             "wrote from specs the plan already built, so `arms.arm_from_id` reads it back to "
             "the same knob, level and control; it changes only the strictness and the generator "
             "version, which `ArmSpec` does not check, and `ArmSpec` refuses only on knob, level "
             "and control")),
    Case("_generate.py:_refuse_alone#1", ("generate", "--levels", "1"), "--levels with no --knob"),
    Case("_generate.py:_refuse_beside#1", ("generate", "--arm", "depth:d1", "--levels", "1"),
         "--levels beside an arm named whole"),
    Case("_generate.py:_refuse_beside#2",
         ("generate", "--arm", "depth:d1", "--seeds", "1", "--tasks-per-level", "1"),
         "a list of seeds and a count"),
    Case("_generate.py:_refuse_task#1", ("generate", "--arm", "depth:d1", "--seed", "1"),
         "--seed with no --show"),
    Case("_generate.py:_refuse_task#2",
         ("generate", "--arm", "depth:d1", "--show", "--task", "1", "--seed", "1"),
         "--task with --seed"),
    Case("_generate.py:_refuse_two_looks#1",
         ("generate", "--arm", "depth:d1", "--show", "--print"), "--show with --print"),
    Case("_generate.py:_refuse_unwritten#1",
         ("generate", "--arm", "depth:d1", "--show", "--force"), "--force with no file written"),
    Case("_generate.py:_plan#1", ("generate", "--arm", "depth:d1", "--knob", "depth"),
         "--arm and --knob together"),
    Case("_generate.py:generate#1", ("generate", "--print", "--arm", "depth:d1"),
         "--print with --json"),
    Case("_holdout.py:__init__#1", ("holdout", "--test", "=test.toml"), "a list with no name"),
    Case("_holdout.py:holdout#1", ("holdout", "--test", "test.toml", "--log", "log.jsonl"),
         "--log without --check"),
    Case("_holdout.py:holdout#2", ("holdout", "--train", "train.toml"), "no test list"),
    Case("_holdout.py:holdout#3", ("holdout", "--check", "holdout.json", "--hash", "0" * 64,
                                   "--force"), "--force with --check"),
    Case("_holdout.py:holdout#4", ("holdout", "--check", "holdout.json"), "--check without --hash"),
    Case("_holdout.py:holdout#5", ("holdout", "--check", "holdout.json", "--hash", "0a1b"),
         "a hash cut short"),
    Case("_init.py:init#1", ("init", *QUIET, "--tasks-per-level", "0"),
         "a flag the library refuses"),
    Case("_init.py:init#2", ("init", *QUIET, "--own-file", "tools.json", "--recipe", "custom",
                             "--knob", "depth", "--levels", "1"),
         "own tools: a knob the set does not reach without a flow", _acme),
    Case("_init.py:_dialogue#1", ("init", "--no-fetch", "--no-check-key", "--max-tokens", "0"),
         "the dialogue's answers, with a flag it does not ask about, make a file the library "
         "refuses"),
    Case("_init.py:_provisional_own#1", ("init", *QUIET, "--own-file", "tools.json",
                                         "--own-flow", "nonsense"),
         "own tools: a flow the library cannot read", _acme),
    Case("_init.py:_read_own#1", ("init", *QUIET, "--own-file", "tools.json", "--own-flow",
                                  "nope.id:other.id"),
         "own tools: a flow between tools the set lacks", _acme),
    Case("_run.py:run#1", ("run", "--offline"), "--offline without --dry-run", extra=True),
    Case("_verify.py:_bundle#1", ("verify", "--tasks", "x.jsonl", "--arm", "depth:d1",
                                  "--self-check"), "--tasks with --arm"),
    Case("_verify.py:_bundle#2", ("verify", "--arm", "depth:d1", "--task", "1", "--seed", "2",
                                  "--self-check"), "--task with --seed"),
    Case("_verify.py:verify#1", ("verify", "--arm", "depth:d1", "--self-check", "--reply",
                                 "Done."), "--reply without --transcript"),
    Case("_verify.py:verify#2", ("verify", "--arm", "depth:d1", "--transcript", "t.json",
                                 "--reply", " "), "--reply with blank text"),
    Case("_verify.py:verify#3", ("verify", "--arm", "depth:d1", "--self-check",
                                 "--transcript", "t.json"), "--self-check with --transcript"),
    Case("_serve.py:serve#1", ("serve", "--arm", "depth:d1", "--port", "8000"),
         "--port without --http"),
    Case("_serve.py:serve#2", ("serve", "--arm", "depth:d1"), "--json without --http"),
    Case("_test.py:test#1", ("test", "--agent", "python 'my agent.py"),
         "--agent with an open quote"),
    Case("_test.py:test#2", ("test", "--agent", " "), "--agent with no words"),
    Case("_test.py:test#3", ("test", "--agent", "true", "--tasks-per-level", "2", "--seeds",
                             "404,55"), "--tasks-per-level with --seeds"),
    Case("_parser.py:error#1", ("doctor", "--nope"), "an unknown option"),
    Case("parser:abbreviated", ("doctor", "--off"), "an abbreviated option"),
    Case("bare", (), "no verb"),
]
"""One case per `raise Usage`, by `file:function#place`, and the parser's and no verb's."""

DIALOGUE = {"_init.py:_dialogue#1": 40}
"""The dialogue's case answers Enter to every question (each takes its default, or the flag's)."""


def test_rf_i14_4_every_raise_usage_in_the_commands_has_a_case() -> None:
    scanned = sorted(str(site) for site in raises_of("Usage"))
    cased = sorted(case.site for case in CORPUS if case.site.endswith(tuple("0123456789"))
                   and ":" in case.site and not case.site.startswith("parser"))
    assert cased == scanned, {"no case": sorted(set(scanned) - set(cased)),
                              "no site": sorted(set(cased) - set(scanned))}
    assert len([s for s in scanned if not s.startswith("_parser.py")]) == 43, scanned


RUN = [case for case in CORPUS if case.unreachable is None]


def test_rf_i14_4_a_site_marked_unreachable_says_why_and_is_still_counted() -> None:
    marked = [case for case in CORPUS if case.unreachable is not None]
    assert [case.site for case in marked] == ["_generate.py:_own_plan_from_flags#3"]
    assert all(case.unreachable and not case.argv for case in marked)


@pytest.mark.parametrize("case", RUN, ids=[case.site for case in RUN])
def test_rf_i14_4_under_json_a_wrong_command_line_prints_nothing_on_stdout(
    case: Case, world: World, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest,
) -> None:
    from tests.fd5_support import Answers

    rw = RowWorld(world, monkeypatch, request)
    case.prepare(rw)
    stdin = Answers([""] * DIALOGUE[case.site]) if case.site in DIALOGUE else None
    with reached("Usage") as seen:
        ran = invoke([*case.argv, "--json"], prog="poisson-tasks", monkeypatch=monkeypatch,
                     stdin=stdin, check=False)
    assert ran.code == 2, ran
    assert ran.out == "", ran
    # The dialogue's questions are on stderr, and a terminal's answer ends the line a question
    # left open; these answers echo nothing, so the dialogue's `error:` follows its last prompt.
    errors = [line for line in ran.err.splitlines()
              if line.startswith("error: ") or (stdin is not None and " error: " in line)]
    assert len(errors) == 1, ran
    if case.site not in ("bare", "parser:abbreviated"):
        assert case.site in [str(site) for site in seen], ([str(s) for s in seen], str(ran))
    if case.site == "parser:abbreviated":
        assert "_parser.py:error#1" in [str(site) for site in seen], str(ran)


def test_rf_i14_4_the_corpus_reads_no_file_it_was_not_given(world: World) -> None:
    """Each case's folder is made by its own `prepare`; the corpus leaves none behind it."""
    assert not any(Path(world.work).iterdir())

