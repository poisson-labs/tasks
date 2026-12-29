"""`export --to prove`: the two runs in Prove's store.

- What is stored is written out field by field, and a run's name ends in the first six characters
  of a hash of all of it, so the same export is the same run and any other export is another.
- An export that was cut off is finished by the next one, with each row once, also where it was cut
  off before Prove had written the first file of a run.
- Whatever the store holds that is not this run is refused before anything is written.
- The two folders are only read.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import strict_json, tree
from tests.rp_support import (
    BUILT_IN,
    FAILED,
    NOT_JUDGED,
    OWN_TOOLS,
    SCHEMA,
    SEEDS,
    SETTINGS,
    STORE,
    WHOLE,
    Answer,
    Bench,
    Stored,
    bench,
    error,
    failing,
    job_id,
    needs_prove,
    outcome,
    stored,
    tasks_file,
    words,
    world,
)

__all__ = ["bench", "world"]
pytestmark = needs_prove


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def salt_of(jobs: list[str]) -> str:
    return sha256("\n".join(sorted(jobs)).encode())[:32]


# ---------------------------------------------------------------------------
# what a run holds
# ---------------------------------------------------------------------------


def assert_holds(bench: Bench, run: Stored, folder: str, *, agent: str, seconds: float,
                 settings: list[str], whole: bool) -> None:
    """Every field of the run's manifest, and no other."""
    document = dict(run.document)
    assert re.fullmatch(rf"{re.escape(Path(folder).name)}-[0-9a-f]{{6}}", run.id)
    written = {key: document.pop(key) for key in ("created_at", "poisson_prove_version",
                                                  "schema_version")}
    assert all(written.values()), written
    export = document["environment"].pop("export")
    assert re.fullmatch("[0-9a-f]{64}", export) and run.id.endswith(f"-{export[:6]}")
    jobs = [job_id(setting, seed) for setting in settings for seed in SEEDS]
    read = ["report.json", *(tasks_file(setting) for setting in settings)]
    assert document == {
        "run_id": run.id, "name": run.id, "target_id": "payments", "t_unit": "jobs",
        "run_salt": salt_of(jobs), "axis_types": {"setting": "categorical"},
        "backend": "poisson-tasks", "status": "complete", "retain_traces_for": None,
        "declared": {"outcomes": ["failed", "passed"], "failures": ["failed"], "gates": [],
                     "steps": []},
        "environment": {"agent": agent, "seconds_allowed": seconds, "attempts_used": 1,
                        "settings": sorted(settings), "whole_set": whole,
                        "shared_jobs_only": False},
        "produced_by": {"tool": "poisson-tasks", "form": "runs-in-prove/1", "from": [{
            "folder": Path(folder).name, "version": "0.6.1",
            "hashes": {"own_tools": OWN_TOOLS, "built_in": BUILT_IN},
            "files": {name: sha256((bench.work / folder / name).read_bytes()) for name in read}}]},
    }
    assert type(document["environment"]["seconds_allowed"]) is type(seconds)


def test_rp_35_a_stored_run_holds_these_fields_and_no_other(bench: Bench) -> None:
    bench.folder("runs/payments-1")
    bench.folder("runs/payments-2", failing(("landed:l1", 3)), agent="python v2.py", timeout=60)
    folders = ("runs/payments-1", "runs/payments-2")
    pair = bench.answer(*folders)
    assert_holds(bench, pair.before, folders[0], agent="python v1.py", seconds=300,
                 settings=list(SETTINGS), whole=True)
    assert_holds(bench, pair.after, folders[1], agent="python v2.py", seconds=60,
                 settings=list(SETTINGS), whole=True)

    one = bench.answer(*folders, "--arm", "landed:l1")
    for run, folder, agent, seconds in ((one.before, folders[0], "python v1.py", 300),
                                        (one.after, folders[1], "python v2.py", 60)):
        assert_holds(bench, run, folder, agent=agent, seconds=seconds, settings=["landed:l1"],
                     whole=False)
    for name, held in tree(bench.work / STORE).items():
        assert held is None or str(bench.work).encode() not in held, f"{name} holds this path"
        assert held is None or str(bench.world.home).encode() not in held, name


def test_rp_35_an_option_that_changes_the_comparison_is_in_the_run(bench: Bench) -> None:
    bench.folder("a")
    bench.folder("b", agent="python v2.py", skip=lambda setting, seed, attempt: (
        setting, seed) == ("landed:l1", 7))
    run = bench.answer("a", "b", "--shared-jobs", "--accept", "0.10", "--no-whole-set").before
    held = run.manifest.environment
    assert (held["shared_jobs_only"], held["max_mde_accepted"], held["whole_set"]) == (
        True, 0.1, False)
    assert run.manifest.run_salt == salt_of([job_id(setting, seed) for setting in SETTINGS
                                             for seed in SEEDS if (setting, seed) != ("landed:l1", 7)])


# ---------------------------------------------------------------------------
# the identity
# ---------------------------------------------------------------------------


def identity(run: Stored) -> str:
    """A run's identity, worked out from the stored run alone: the sha256 of one JSON document of
    what is stored, its keys sorted, no space after a comma or a colon, no character escaped that
    JSON does not ask for."""
    environment = {key: held for key, held in run.document["environment"].items()
                   if key != "export"}
    order = sorted((key for key in run.rows if key[0] != WHOLE),
                   key=lambda key: (key[0], run.rows[key]["seed"]))
    order += sorted(key for key in run.rows if key[0] == WHOLE)
    rows = [{"setting": key[0], "seed": int(run.rows[key]["seed"]), "replicate_index": key[1],
             "outcome": outcome(run.rows[key]), "error": error(run.rows[key]),
             "wall_time": run.rows[key]["wall_time"], "meta": run.rows[key]["meta"]}
            for key in order]
    document = {"form": 1, "target": run.document["target_id"], "run_salt": run.document["run_salt"],
                "environment": environment, "produced_by": run.document["produced_by"],
                "rows": rows}
    return sha256(json.dumps(document, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False).encode("utf-8"))


def test_rp_55_the_identity_and_the_salt_follow_from_the_stored_run(bench: Bench) -> None:
    bench.folder("a", did=lambda *_: {"met_fault": True, "cut_off": False, "words": "met it"})
    bench.folder("b", words({("landed:l1", 2): NOT_JUDGED, ("landed:l1", 3): FAILED}), timeout=60.5,
                 agent="python agents/révision.py")
    pair = bench.answer("a", "b", "--accept", "0.1")
    for run in (pair.before, pair.after):
        export = run.manifest.environment["export"]
        assert identity(run) == export
        assert run.id.rpartition("-")[2] == export[:6]
        jobs = [row["meta"]["task_id"] for key, row in run.rows.items() if key[0] != WHOLE]
        assert len(jobs) == 110 and run.manifest.run_salt == salt_of(jobs)
    assert pair.after.manifest.environment["agent"] == "python agents/révision.py"


def test_rp_15_every_other_export_of_a_folder_is_a_run_of_its_own(bench: Bench) -> None:
    bench.folder("a", attempts=2)
    bench.folder("b", attempts=2, agent="python v2.py")
    bench.folder("once", agent="python v3.py")
    bench.folder("nine", attempts=2, agent="python v4.py", seeds=range(1, 10))
    bench.folder("lost", words({("landed:l1", 1): NOT_JUDGED}), attempts=2, agent="python v5.py")
    ways: dict[str, tuple[str, ...]] = {
        "plain": ("b",), "fewer attempts": ("once",), "fewer jobs": ("nine", "--shared-jobs"),
        "two settings": ("b", "--arm", "landed:l1", "--arm", "landed:l0"),
        "no whole set": ("b", "--no-whole-set"), "accept 0.1": ("b", "--accept", "0.1"),
        "accept 0.15": ("b", "--accept", "0.15"), "beside a lost job": ("lost",)}
    ids: dict[str, str] = {}
    for what, argv in ways.items():
        held = tree(bench.work / STORE)
        ids[what] = bench.answer("a", *argv).before.id
        now = tree(bench.work / STORE)
        assert {name: now[name] for name in held} == held, f"{what} changed an earlier run"
    assert len(set(ids.values())) == len(ways), ids

    # the plain run again: nothing was left out by an option that was typed
    held = tree(bench.work / STORE)
    assert bench.answer("a", "b", "--shared-jobs").before.id == ids["plain"]
    assert tree(bench.work / STORE) == held


def test_rp_15_a_tasks_file_of_another_setting_is_no_part_of_the_run(bench: Bench) -> None:
    bench.folder("a")
    bench.folder("b", agent="python v2.py")
    one = bench.answer("a", "b", "--arm", "landed:l1")
    with open(bench.work / "a" / tasks_file("depth:d2"), "a", encoding="utf-8") as file:
        file.write("\n")
    assert bench.answer("a", "b", "--arm", "landed:l1").before.id == one.before.id
    (bench.work / "a" / tasks_file("depth:d2")).unlink()
    assert bench.answer("a", "b", "--arm", "landed:l1").before.id == one.before.id


def test_rp_16_the_same_export_again_writes_nothing_and_says_the_same(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench.folder("runs/a")
    bench.folder("runs/b", failing(("landed:l1", 1)))
    first = bench.answer("runs/a", "runs/b")
    held = tree(bench.work / STORE)
    times = {path: path.stat().st_mtime_ns for path in (bench.work / STORE).rglob("*")}

    def nothing_new(ran: Any) -> None:
        assert (ran.code, ran.out) == (0, first.out), ran
        assert tree(bench.work / STORE) == held
        assert {path: path.stat().st_mtime_ns for path in times} == times

    nothing_new(bench.export("runs/a", "runs/b"))
    shutil.move(bench.work / "runs", bench.work / "moved")
    nothing_new(bench.export("moved/a", "moved/b"))
    nothing_new(bench.export("moved/a/", "./moved//b/"))
    # `.` is the folder it stands for; the store is named so that the lines are the same
    monkeypatch.chdir(bench.work / "moved" / "a")
    os.symlink(bench.work / STORE, STORE)
    nothing_new(bench.export(".", "../b"))


@pytest.mark.parametrize(("folder", "start"), [
    ("c d", "c-d"), ("pay & co-1", "pay-co-1"), (".-x_y.z-.", "x_y.z"), ("((", "run"),
    ("révision 2", "r-vision-2")])
def test_rp_16_a_runs_name_is_its_folders_in_plain_characters(
    bench: Bench, folder: str, start: str
) -> None:
    bench.folder(folder)
    bench.folder("b", agent="python v2.py")
    run = bench.answer(folder, "b").before
    assert re.fullmatch(re.escape(start) + "-[0-9a-f]{6}", run.id), run.id
    assert run.document["produced_by"]["from"][0]["folder"] == folder


# ---------------------------------------------------------------------------
# stopped while it writes
# ---------------------------------------------------------------------------


WRITES = ("create_run", "append", "mark_complete")


class Cut(Exception):
    """What ends an export after one of its writes."""


def stop(monkeypatch: pytest.MonkeyPatch, at: int, raised: type[BaseException],
         *, before: bool = False) -> list[str]:
    """Make the export end at its `at`-th write to the store, once that write is done or, with
    `before`, instead of it.  The writes made are listed as they come."""
    from poisson_prove.store import Store

    made: list[str] = []

    def patched(name: str) -> Callable[..., Any]:
        real = getattr(Store, name)

        def write(self: Any, *args: Any, **kwargs: Any) -> Any:
            made.append(name)
            if before and len(made) == at:
                raise raised
            done = real(self, *args, **kwargs)
            if len(made) == at:
                raise raised
            return done

        return write

    for name in WRITES:
        monkeypatch.setattr(Store, name, patched(name))
    return made


def runs_of(pair: Answer) -> dict[str, dict[Any, Any]]:
    return {run.id: {"outcomes": run.outcomes(), "count": run.count,
                     "status": run.manifest.status} for run in (pair.before, pair.after)}


def file_times(folder: Path) -> dict[str, tuple[bytes, int]]:
    return {str(path.relative_to(folder)): (path.read_bytes(), path.stat().st_mtime_ns)
            for path in folder.rglob("*") if path.is_file()}


@pytest.mark.parametrize("at", range(1, 7))
def test_rp_17_an_export_that_was_cut_off_is_finished_by_the_next(bench: Bench, at: int) -> None:
    bench.folder("a", failing(("landed:l1", 1)))
    bench.folder("b", failing(("landed:l0", 2)))
    bench.folder("c", failing(("depth:d2", 3)))
    wanted = runs_of(bench.answer("a", "b", "--store", "whole"))
    first = next(iter(wanted))
    with pytest.MonkeyPatch.context() as patch:
        made = stop(patch, at, Cut)
        ran = bench.export("a", "b")
        assert ran.code == 3, ran
        assert made == list((WRITES * 2)[:at])
    kept = file_times(bench.work / STORE / first) if at >= 3 else None
    if at % 2:
        # another export comes between, which holds the first run too
        bench.answer("a", "c")
    pair = bench.answer("a", "b")
    assert runs_of(pair) == wanted
    assert {held["count"] for held in wanted.values()} == {150}
    assert {held["status"] for held in wanted.values()} == {"complete"}
    if kept is not None:
        assert file_times(bench.work / STORE / first) == kept, "a run that was whole is not touched"


@pytest.mark.parametrize("at", range(1, 7))
def test_rp_17_ctrl_c_once_a_run_is_begun_says_that_the_same_command_finishes_it(
    bench: Bench, at: int
) -> None:
    bench.folder("a")
    bench.folder("b", failing(("landed:l1", 1)))
    with pytest.MonkeyPatch.context() as patch:
        stop(patch, at, KeyboardInterrupt)
        ran = bench.export("a", "b")
    assert (ran.code, ran.out, ran.err) == (
        130, "stopped  interrupted: the same command finishes it\n", ""), ran
    bench.answer("a", "b")


@pytest.mark.parametrize("raised", [KeyboardInterrupt, Cut])
@pytest.mark.parametrize("half", [False, True])
@pytest.mark.parametrize("run", [1, 2])
def test_rp_17_a_run_with_a_folder_and_no_manifest_yet_is_finished_too(
    bench: Bench, run: int, half: bool, raised: type[BaseException]
) -> None:
    """Prove makes a run's folders first and then its manifest, under a name of its own until it is
    whole."""
    from poisson_prove.store import Store

    bench.folder("a")
    bench.folder("b", failing(("landed:l1", 1)))
    wanted = runs_of(bench.answer("a", "b", "--store", "whole"))
    real, calls = Store._write_manifest, [0]

    def manifest(self: Any, made: Any, *args: Any, **kwargs: Any) -> None:
        if made.status == "partial":
            calls[0] += 1
            if calls[0] == run:
                if half:
                    path = self._manifest_path(made.run_id)
                    path.with_name(path.name + ".tmp").write_text("{", encoding="utf-8")
                raise raised
        real(self, made, *args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Store, "_write_manifest", manifest)
        ran = bench.export("a", "b")
    begun = bench.work / STORE / list(wanted)[run - 1]
    assert begun.is_dir() and not (begun / "manifest.json").exists()
    if raised is KeyboardInterrupt:
        assert (ran.code, ran.out, ran.err) == (
            130, "stopped  interrupted: the same command finishes it\n", ""), ran
    else:
        assert ran.code == 3, ran
    assert runs_of(bench.answer("a", "b")) == wanted
    assert not list(begun.glob("*.tmp"))


@pytest.mark.parametrize("held", ["notes.txt", "episodes/notes.txt", "other/"])
def test_rp_56_a_folder_with_no_manifest_that_holds_anything_else_is_kept(
    bench: Bench, held: str
) -> None:
    bench.folder("a")
    bench.folder("b", failing(("landed:l1", 1)))
    first = bench.answer("a", "b", "--store", "whole").before.id
    begun = bench.work / STORE / first
    (begun / "episodes").mkdir(parents=True)
    path = begun / held
    if held.endswith("/"):
        path.mkdir()
    else:
        path.write_text("mine", encoding="utf-8")
    before = tree(bench.work)
    bench.refused(HALF.format(store=STORE, run=first), "a", "b")
    assert tree(bench.work) == before


def test_rp_17_ctrl_c_before_the_first_write_says_that_nothing_was_written(bench: Bench) -> None:
    bench.folder("a")
    bench.folder("b", failing(("landed:l1", 1)))
    before = tree(bench.work)
    with pytest.MonkeyPatch.context() as patch:
        stop(patch, 1, KeyboardInterrupt, before=True)
        ran = bench.export("a", "b")
    assert (ran.code, ran.out, ran.err) == (
        130, "stopped  interrupted: nothing was written\n", ""), ran
    assert tree(bench.work) == before


# ---------------------------------------------------------------------------
# a store that already holds something else
# ---------------------------------------------------------------------------


HALF = "{store}/{run} is not a whole run; delete it, or give --store another folder"
ANOTHER = "{store} already holds another run named {run}; give --store another folder"


def change_manifest(bench: Bench, run: str, change: Callable[[dict[str, Any]], Any]) -> None:
    path = bench.work / STORE / run / "manifest.json"
    document = json.loads(path.read_text("utf-8"))
    change(document)
    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", "utf-8")


@pytest.mark.parametrize("which", [0, 1])
def test_rp_31_another_run_under_the_same_name_is_refused_and_kept(
    bench: Bench, which: int
) -> None:
    """Also one that carries no identity, because another tool wrote it."""
    bench.folder("a")
    bench.folder("b", failing(("landed:l1", 1)))
    pair = bench.answer("a", "b")
    run = (pair.before, pair.after)[which].id
    change_manifest(bench, run, lambda held: held["environment"].update(export="0" * 64))
    bench.refused(ANOTHER.format(store=STORE, run=run), "a", "b")
    change_manifest(bench, run, lambda held: held["environment"].pop("export"))
    bench.refused(ANOTHER.format(store=STORE, run=run), "a", "b")


def _lose_rows(folder: Path) -> None:
    for path in (folder / "episodes").iterdir():
        path.unlink()


SPOILT: dict[str, tuple[str, Callable[[Path], Any]]] = {
    "another run's manifest": (ANOTHER, lambda folder: (folder / "manifest.json").write_text(
        (folder / "manifest.json").read_text("utf-8").replace('"export": "', '"export": "0'), "utf-8")),
    "no manifest": (HALF, lambda folder: (folder / "manifest.json").unlink()),
    "a manifest cut off": (HALF, lambda folder: (folder / "manifest.json").write_text("{", "utf-8")),
    "no rows": (HALF, _lose_rows),
}


@pytest.mark.parametrize("what", list(SPOILT))
def test_rp_56_a_second_run_that_is_refused_leaves_the_first_unwritten(
    bench: Bench, what: str
) -> None:
    said, spoil = SPOILT[what]
    bench.folder("a")
    bench.folder("b", failing(("landed:l1", 1)))
    pair = bench.answer("a", "b")
    shutil.rmtree(bench.work / STORE / pair.before.id)
    spoil(bench.work / STORE / pair.after.id)
    bench.refused(said.format(store=STORE, run=pair.after.id), "a", "b")
    assert not (bench.work / STORE / pair.before.id).exists()


def test_rp_56_a_run_with_some_of_its_rows_is_not_a_whole_run(bench: Bench) -> None:
    """Whether it says that it is complete or not."""
    from poisson_prove.store import EpisodeRecord, Store

    bench.folder("a")
    bench.folder("b", failing(("landed:l1", 1)))
    pair = bench.answer("a", "b")
    run = pair.after.id
    held, manifest = Store(STORE), pair.after.manifest
    shutil.rmtree(bench.work / STORE / run)
    held.create_run(manifest, produced_by=pair.after.document["produced_by"])
    held.append(run, [EpisodeRecord.errored(run_id=run, config={"setting": "landed:l1"}, seed=1,
                                            replicate_index=1, error="cut off", wall_time=0.0)])
    said = HALF.format(store=STORE, run=run)
    bench.refused(said, "a", "b")
    held.mark_complete(run)
    bench.refused(said, "a", "b")


def test_rp_56_a_store_that_is_a_file_and_a_refused_pair_make_no_folder(bench: Bench) -> None:
    bench.folder("a")
    bench.folder("b", failing(("landed:l1", 1)))
    (bench.work / "a file").write_text("here", "utf-8")
    bench.refused("a file is a file; give --store a folder", "a", "b", "--store", "a file")
    bench.refused("both folders hold the same run, so there is nothing to compare", "a", "a",
                  "--store", "new")
    assert not (bench.work / "new").exists()


# ---------------------------------------------------------------------------
# the folders are only read
# ---------------------------------------------------------------------------


def test_rp_27_an_export_and_a_refusal_leave_both_folders_as_they_were(bench: Bench) -> None:
    bench.folder("a", reply="Done.")
    bench.folder("b", failing(("landed:l1", 1)), reply="Done.")
    before = {name: (tree(bench.work / name), file_times(bench.work / name)) for name in "ab"}
    bench.answer("a", "b")
    bench.refused("both folders hold the same run, so there is nothing to compare", "b", "b")
    assert {name: (tree(bench.work / name), file_times(bench.work / name)) for name in "ab"} == before


def test_rp_16_the_document_is_the_same_the_second_time(bench: Bench) -> None:
    bench.folder("a")
    bench.folder("b", failing(("landed:l1", 1)))
    first = bench.export("a", "b", "--json")
    assert strict_json(first.out)["schema"] == SCHEMA
    assert bench.export("a", "b", "--json").out == first.out
    assert stored(STORE, strict_json(first.out)["after"]["run"]).count == 150
