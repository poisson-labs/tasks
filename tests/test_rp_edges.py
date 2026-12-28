"""`export --to prove` at its edges: a stop while it writes beside what the store already held, a
report no person could have made by hand, what may lie beside a run when `test` looks for the one
before it, and what the docs' check does with the line `test` then prints.
"""

from __future__ import annotations

import json
import shlex
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from poisson_tasks import prove_export
from poisson_tasks.cli._common import arm_folder
from tests.fd5_support import World, tree, world
from tests.rp_support import SETTINGS, Bench, bench, failing, needs_prove, next_lines

__all__ = ["World", "bench", "world"]

NOTHING = (130, "stopped  interrupted: nothing was written\n", "")
BEGUN = (130, "stopped  interrupted: the same command finishes it\n", "")


# ---------------------------------------------------------------------------
# Ctrl-C beside what the store already held
# ---------------------------------------------------------------------------


def stop_at(monkeypatch: pytest.MonkeyPatch, name: str, run: int, *, after: bool) -> None:
    """Ctrl-C at the `run`-th call of the store's `name`, instead of it or once it is done."""
    from poisson_prove.store import Store

    real: Callable[..., Any] = getattr(Store, name)
    calls: list[str] = []

    def write(self: Any, *args: Any, **kwargs: Any) -> Any:
        calls.append(name)
        if len(calls) == run and not after:
            raise KeyboardInterrupt
        done = real(self, *args, **kwargs)
        if len(calls) == run:
            raise KeyboardInterrupt
        return done

    monkeypatch.setattr(Store, name, write)


def interrupted(bench: Bench, name: str, run: int, *, after: bool) -> tuple[int, str, str]:
    with pytest.MonkeyPatch.context() as patch:
        stop_at(patch, name, run, after=after)
        ran = bench.export("a", "b")
    return ran.code, ran.out, ran.err


@needs_prove
def test_ctrl_c_that_wrote_nothing_says_so_beside_a_run_cut_off_before(bench: Bench) -> None:
    """The first run was begun by an earlier export, and this one stops before it adds to it."""
    bench.folder("a")
    bench.folder("b", failing(("landed:l1", 1)))
    assert interrupted(bench, "append", 1, after=False) == BEGUN
    before = tree(bench.work)
    assert interrupted(bench, "append", 1, after=False) == NOTHING
    assert tree(bench.work) == before
    bench.answer("a", "b")


@needs_prove
def test_ctrl_c_that_wrote_nothing_says_so_when_the_first_run_was_there_whole(
    bench: Bench,
) -> None:
    bench.folder("a")
    bench.folder("b", failing(("landed:l1", 1)))
    assert interrupted(bench, "create_run", 2, after=False) == BEGUN
    before = tree(bench.work)
    assert interrupted(bench, "create_run", 1, after=False) == NOTHING
    assert tree(bench.work) == before
    bench.answer("a", "b")


@needs_prove
@pytest.mark.parametrize("name", ["append", "mark_complete"])
def test_ctrl_c_that_carried_a_cut_off_run_further_says_how_to_finish(
    bench: Bench, name: str
) -> None:
    bench.folder("a")
    bench.folder("b", failing(("landed:l1", 1)))
    assert interrupted(bench, "create_run", 1, after=True) == BEGUN
    assert interrupted(bench, name, 1, after=True) == BEGUN
    bench.answer("a", "b")


# ---------------------------------------------------------------------------
# what is read
# ---------------------------------------------------------------------------


@needs_prove
@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity"])
def test_a_report_with_a_number_json_does_not_have_is_no_whole_report(
    bench: Bench, number: str
) -> None:
    """Python's own reader takes these, and the run could not be stored with one."""
    bench.folder("a")
    bench.folder("b")
    path = bench.work / "b" / "report.json"
    text = path.read_text("utf-8")
    assert '"timeout_seconds": 300' in text
    path.write_text(text.replace('"timeout_seconds": 300', f'"timeout_seconds": {number}'), "utf-8")
    bench.refused("b/report.json is not a whole report; run that version of your agent again",
                  "a", "b")


@needs_prove
def test_the_command_that_adds_shared_jobs_keeps_a_bare_dash_dash_before_the_folders(
    bench: Bench,
) -> None:
    """After `--` every word is a folder, so the option goes before it."""
    bench.folder("-a")
    bench.folder("b", skip=lambda setting, seed, attempt: (setting, seed) == ("landed:l1", 7))
    ran = bench.export("--", "-a", "b")
    assert ran.code == 1, ran
    (again,) = next_lines(ran.err)
    assert shlex.split(again) == ["poisson-tasks", "export", "--to", "prove", "--shared-jobs",
                                  "--", "-a", "b"]
    assert bench.run(*shlex.split(again)[2:]).code == 0


def test_a_settings_tasks_file_is_looked_for_where_test_writes_it() -> None:
    settings = [*SETTINGS, "depth:d1@8", "depth:d3/loose"]
    assert [prove_export.tasks_file(setting) for setting in settings] == [
        f"tasks/{arm_folder(setting)}.jsonl" for setting in settings]


# ---------------------------------------------------------------------------
# the run before
# ---------------------------------------------------------------------------


@needs_prove
@pytest.mark.parametrize("spoil", [
    pytest.param(lambda path: path.write_text("[" * 200_000), id="nested past what Python reads"),
    pytest.param(lambda path: path.write_bytes(b"\xff\xfe{}"), id="not UTF-8"),
    pytest.param(lambda path: path.write_text(json.dumps({
        "schema": "poisson-tasks.test-report/1", "episodes": {"a": 1}})), id="another shape"),
    pytest.param(lambda path: (path.unlink(), path.mkdir()), id="a folder"),
    pytest.param(lambda path: path.chmod(0), id="not readable"),
])
def test_a_neighbour_that_cannot_be_read_is_passed_over(
    bench: Bench, spoil: Callable[[Path], Any]
) -> None:
    """A run that finished says what it found, whatever lies beside it."""
    for number in (1, 2, 3):
        bench.folder(f"runs/tools-{number}", failing(("landed:l1", number)))
    spoil(bench.work / "runs" / "tools-2" / "report.json")
    try:
        assert prove_export.earlier_run(Path("runs/tools-3")) == Path("runs/tools-1")
    finally:
        spoiled = bench.work / "runs" / "tools-2" / "report.json"
        if spoiled.is_file():
            spoiled.chmod(0o644)


@needs_prove
def test_the_run_before_is_the_nearest_by_number_and_never_a_later_one(bench: Bench) -> None:
    for number in (2, 9, 10, 11):
        bench.folder(f"runs/tools-{number}", failing(("landed:l1", number % 10 + 1)))
    bench.folder("runs/other-9")
    assert prove_export.earlier_run(Path("runs/tools-10")) == Path("runs/tools-9")
    assert prove_export.earlier_run(Path("runs/tools-2")) is None
    shutil.rmtree(bench.work / "runs" / "tools-9")
    assert prove_export.earlier_run(Path("runs/tools-10")) == Path("runs/tools-2")


# ---------------------------------------------------------------------------
# the docs' check
# ---------------------------------------------------------------------------


def test_the_docs_check_compares_a_run_as_it_prints_without_prove() -> None:
    from scripts.docs_blocks import differences, without_compare_line

    line = "next: poisson-tasks export --to prove test-runs/tools-1 test-runs/tools-2"
    shown = "ok  2 of 2 attempts passed\n  report  test-runs/tools-2/report.json"
    printed = f"{shown}\n{line}\n"
    assert differences(shown, printed) != []
    assert differences(shown, without_compare_line(shown, printed)) == []
    # a page that shows the line is held to it, and no other line is let through
    assert without_compare_line(f"{shown}\n{line}", printed) == printed
    other = f"{shown}\nnext: poisson-tasks verify --task 1\n"
    assert without_compare_line(shown, other) == other
    middle = f"{line}\n{shown}\n"
    assert without_compare_line(shown, middle) == middle


def test_the_docs_check_knows_which_blocks_need_which_extra() -> None:
    from scripts.docs_blocks import NEEDS_PROVE, NEEDS_THE_EXTRA

    prove = "poisson-tasks export --to prove test-runs/tools-1 test-runs/tools-2"
    assert NEEDS_PROVE.search(prove) and not NEEDS_THE_EXTRA.search(prove)
    for body in ("poisson-tasks export --to verifiers | head -n 5", "poisson-tasks export"):
        assert NEEDS_THE_EXTRA.search(body) and not NEEDS_PROVE.search(body)
    assert not NEEDS_THE_EXTRA.search("poisson-tasks export --help")
