"""A refusal under `--json` prints one document: every way a verb exits 1, walked, frozen as tests.

Under `--json` every exit 1 prints exactly one strict JSON document on stdout, and the `error:`
line and its `next:` lines stay on stderr, in text.  A refusal the verb raised prints the verb's
document with the verdict `refused`: its `schema` the verb module's `SCHEMA`, its `sentence` the
`error:` line's text and its `next` the `next:` lines' commands (left out when there are none).
`run`'s four refusals after its plan is shown carry the plan's figures beside the refusal.

The invariants:
- **I14.1 the walk**: one row per `raise Refusal` in `src/poisson_tasks/cli/` and per exit-1
  ending that is not a raise, each reached by its argv and fixture (`tests/rf_support.py`), none
  dropped.  Each raise row, under `--json`: exit 1; stdout, whole, one strict JSON object whose
  first keys are `schema`, `verdict`, `sentence`; `schema` the verb's `SCHEMA` and `verdict`
  `refused`; `sentence` the text after `error: ` on stderr; `next` the `next:` lines' commands,
  absent when there are none.  The one site whose refusal its caller catches
  (`card RUN --compare published` on own tools with no published card of the model) exits 0 with
  one document, verdict `different`, and no `error:` line.  The two endings that are not a raise
  (a card the gates refuse; `run` answered no) exit 1 with one document whose `verdict`,
  `sentence` and `next` are the text run's last verdict line and its `next:` lines;
- **I14.2 the table is the code**: an `ast` scan of `src/poisson_tasks/cli/*.py` lists every
  `raise Refusal(...)` by file and enclosing function, with its count per function, and it equals
  the walk's table; a site added without a row fails;
- **I14.3 text unchanged**: each row run without `--json`, from the same start, exits with the
  same code and writes stderr byte for byte as the `--json` run, but for the `--json` that a
  `next:` line repeats when it is the command as typed (`echoed_json_out`: a program running
  under `--json` is given its next command with `--json` too); its stdout is empty for a raise
  row, but for `run`'s four refusals after the plan (the plan's text alone, one verdict line,
  `plan`), the caught site (opens with the verdict line `different`) and the two endings (the
  verdict line the document carries; no `error:` line);
- **I14.7 nothing more is written**: after the `--json` run the working folder and home hold the
  same files, with the same bytes, as after the text run of the row from the same start, and what
  either wrote is exactly the row's list: a refused card's `card/episodes.jsonl`, the caught
  site's card and `compare.md`, and for the run folder taken mid-call the holder's folder and lock;
  nothing for every other row.

Rows that reach their site only with the verifiers extra installed are on
`tests/needs_verifiers.txt` (without it, the verb refuses for want of the extra first, at another
site, so the row fails there).
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

import pytest

from tests.fd4_support import fd4_runs
from tests.fd5_support import (
    World,
    bare_package,
    json_keys,
    next_commands,
    strict_json,
    verdict_lines,
    world,
)
from tests.rf_support import (
    WALK,
    Pair,
    Row,
    expected_writes,
    resolved,
    run_row,
    schema_of,
    site_held,
    sites,
    written,
)

__all__ = ["bare_package", "fd4_runs", "world"]

AFTER_THE_PLAN = ("_run.py:run#10", "_run.py:run#11", "_run.py:run#12", "_run.py:run#13",
                  "_run.py:_locked#1")
"""`run`'s refusals after its plan is shown: the key's variable not set, the key or the model refused
by the provider, over the cap, stdin not a terminal, and the run folder taken by another process between the check for a holder and the
lock."""
CAUGHT = "_card.py:_own_beside_published#1"
IDS = [row.id for row in WALK]


def run(row: Row, world: World, monkeypatch: pytest.MonkeyPatch, request: Any,
        forms: tuple[str, ...] = ("text", "json")) -> Pair:
    return run_row(resolved(row, world), world, monkeypatch, request, forms=forms)


NEXT_LINE = re.compile(r"^(\s*next:\s.*?)(?<=\s)--json(?=\s|$) ?(.*)$")


def echoed_json_out(err: str) -> str:
    """`err` with the one `--json` taken out of each `next:` line that repeats it: the command as
    typed, which a `--json` run carries into its next command.  Nothing else is changed."""
    return "\n".join(NEXT_LINE.sub(lambda m: (m.group(1) + m.group(2)).rstrip(), line)
                     for line in err.split("\n"))


def error_lines(call: Any) -> list[str]:
    return [line for line in call.err.splitlines() if line.startswith("error: ")]


def the_error(err: str, dialogue: bool = False) -> str:
    """The text of stderr's one `error:` line.  In a dialogue the questions are on stderr and a
    terminal's answer ends the line a question left open; these answers echo nothing, so the
    `error:` follows the last prompt on its line."""
    lines = [line[line.index("error: "):] for line in err.splitlines()
             if line.startswith("error: ") or (dialogue and " error: " in line)]
    assert len(lines) == 1, err
    return lines[0].removeprefix("error: ")


# ---------------------------------------------------------------------------
# I14.2: the walk's table is the code's
# ---------------------------------------------------------------------------


def test_rf_i14_3_only_the_echoed_json_is_taken_out_of_a_next_line() -> None:
    """The control for the comparison: the echoed `--json` goes, and nothing else does."""
    echoed = ("error: t/x.jsonl is already there; pass --force to write it again\n"
              "  next: poisson-tasks generate --out t --json --force\n")
    assert echoed_json_out(echoed) == echoed.replace(" --json", "")
    assert echoed_json_out("  next: poisson-tasks run --json\n") == "  next: poisson-tasks run\n"
    for kept in ("error: --json and --print cannot be used together\n",
                 "  next: poisson-tasks run --jsonl\n",
                 "  next: poisson-tasks run --x --json-extra\n"):
        assert echoed_json_out(kept) == kept
    assert echoed_json_out("  next: poisson-tasks run --json --yes\n") != "  next: poisson-tasks run\n"


def test_rf_i14_2_every_raise_refusal_in_the_commands_has_exactly_one_walk_row() -> None:
    scanned = [str(site) for site in sites()]
    rows = [row.site for row in WALK if row.ending is None]
    assert len(scanned) == len(set(scanned))
    assert len(rows) == len(set(rows)), [s for s, n in Counter(rows).items() if n > 1]
    assert sorted(rows) == sorted(scanned), {
        "sites with no walk row": sorted(set(scanned) - set(rows)),
        "walk rows with no site": sorted(set(rows) - set(scanned)),
    }
    per_function = Counter((site.file, site.function) for site in sites())
    per_row = Counter(tuple(row.site.split("#")[0].split(":")) for row in WALK
                      if row.ending is None)
    assert per_row == per_function


def test_rf_i14_2_the_scan_counts_103_sites_at_this_release() -> None:
    """The count the walk was written against: a change to it is a change to the table, row by
    row, never to this number alone.  (68 until 0.6.0: `verify`'s two refusals of tasks on your own
    tools went, and one joined, `--reply` for a transcript that ends with a reply.  Then 67 until
    `serve` joined with four: a built-in task, no folder for the record, the record already there
    without `--force`, and the port in use.  Then 71 until `test` joined with six: Windows, a plan
    with no `[own]` table, the agent's command not found, `--out` a file, no folder for the JUnit
    file, and the JUnit file already there without `--force`.  Then 77 until `verify` refused,
    as `generate` does, an arm the generator makes no built-in task for, where it failed.  Then 78
    until `holdout` joined with twenty-one: eleven on the settings files it is given and where the
    file goes, three on the file it checks, and seven on a training log.  Then 99 until `generate`
    and `test` stopped refusing `--arm` and `--knob` on a settings file with a price and only a
    token cap.  Then 98 until `export` took two finished runs to Poisson Prove, whose
    refusals are raised in one place.  Then 99 until `run` showed its plan before it refused a key
    that is not set, which a finished run, with no plan to show, refused in a place of its own.
    Then 100 until a finished run, which sends nothing, stopped asking for the key.  Then 99 until
    four joined: `run --spend-cap` where the settings hold no price, `init` on a tool that was
    refused, and on a training log a `task_id` that is no whole id, and task ids with no settings
    files.)"""
    assert len(sites()) == 103, [str(site) for site in sites()]


def test_rf_i14_2_the_walk_has_the_two_exit_1_endings_that_are_not_a_raise() -> None:
    endings = {row.site: row.ending for row in WALK if row.ending is not None}
    assert endings == {"ending:card-refused": "refused", "ending:run-answered-no": "stopped"}


# ---------------------------------------------------------------------------
# I14.1: under --json, one document
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("row", WALK, ids=IDS)
def test_rf_i14_1_under_json_the_refusal_is_one_document(
    row: Row, world: World, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest,
) -> None:
    forms = ("text", "json") if row.ending is not None else ("json",)
    pair = run(row, world, monkeypatch, request, forms)
    data = pair.json
    assert not site_held(row, data), (site_held(row, data), str(data))
    if row.caught:
        assert data.code == 0, data
        assert not [line for line in data.err.splitlines() if line.startswith("error: ")], data
        document = strict_json(data.out)
        assert isinstance(document, dict) and document["verdict"] == "different", data.out
        assert document["schema"] == schema_of(row.verb), document
        return
    assert data.code == 1, data
    assert data.out.strip(), f"nothing on stdout\n{data}"
    document = strict_json(data.out)
    assert isinstance(document, dict), data.out
    assert json_keys(data.out)[:3] == ["schema", "verdict", "sentence"], data.out[:300]
    assert document["schema"] == schema_of(row.verb), document
    if row.ending is not None:
        assert not error_lines(data), data
        found = verdict_lines(pair.text.out, row.verb) if row.verb != "run" else [
            tuple(line.split("  ", 1)) for line in pair.text.out.splitlines()
            if line.startswith(("plan  ", "stopped  "))]
        assert found, pair.text
        word, sentence = found[-1]
        assert (document["verdict"], document["sentence"]) == (row.ending, sentence), document
        assert word == row.ending
        assert document.get("next", []) == next_commands(pair.text.out), document
        return
    assert document["verdict"] == "refused", document
    assert document["sentence"] == the_error(data.err, row.stdin is not None), (document, data.err)
    following = next_commands(data.err)
    if following:
        assert document.get("next") == following, (document, data.err)
    else:
        assert "next" not in document, document


# ---------------------------------------------------------------------------
# I14.3: the text form is unchanged
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("row", WALK, ids=IDS)
def test_rf_i14_3_without_json_the_same_call_exits_the_same_and_writes_the_same_stderr(
    row: Row, world: World, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest,
) -> None:
    pair = run(row, world, monkeypatch, request)
    text, data = pair.text, pair.json
    assert not site_held(row, text), (site_held(row, text), str(text))
    assert text.code == data.code, (str(text), str(data))
    assert text.err == echoed_json_out(data.err), (text.err, data.err)
    if row.ending is not None:
        assert not error_lines(text), text
        words = [line.split("  ", 1)[0] for line in text.out.splitlines()
                 if line and not line.startswith(" ") and "  " in line]
        expected = ["refused"] if row.ending == "refused" else ["plan", "stopped"]
        assert [w for w in words if w in ("refused", "plan", "stopped")] == expected, text.out
    elif row.caught:
        assert text.out.splitlines()[0].startswith("different  "), text.out
    elif row.site in AFTER_THE_PLAN:
        verdicts = [line for line in text.out.splitlines()
                    if line and not line.startswith(" ") and "  " in line
                    and line.split("  ", 1)[0] in ("plan", "done", "stopped", "refused")]
        assert [line.split("  ", 1)[0] for line in verdicts] == ["plan"], text.out
    else:
        assert text.out == "", text


# ---------------------------------------------------------------------------
# I14.7: nothing more is written
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("row", WALK, ids=IDS)
def test_rf_i14_7_the_json_run_writes_what_the_text_run_writes_and_only_the_rows_list(
    row: Row, world: World, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest,
) -> None:
    pair = run(row, world, monkeypatch, request)
    assert not site_held(row, pair.json), (site_held(row, pair.json), str(pair.json))
    assert pair.json.work == pair.text.work, written(pair.text.work, pair.json.work)
    assert pair.json.home == pair.text.home, written(pair.text.home, pair.json.home)
    assert written(pair.start_work, pair.json.work) == expected_writes(row, world.work, pair)
    assert written(pair.start_home, pair.json.home) == []
