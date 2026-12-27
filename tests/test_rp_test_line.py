"""`poisson-tasks test` names the earlier run to compare with, as its last `next:` line:

    next: poisson-tasks export --to prove runs/payments-1 runs/payments-2

It is the highest-numbered earlier run beside this one that the export would take with no option
typed.  `test` runs here, with a scripted agent that calls no model.  The runs beside it are copies
of a first real one with their report edited, so what `test` writes is what the export reads.
"""

from __future__ import annotations

import json
import shlex
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.rp_support import (
    Bench,
    bench,
    edit_report,
    elsewhere,
    needs_prove,
    next_lines,
    without_prove,
    world,
    write_folder,
)
from tests.ty_support import SET_NAME
from tests.ty_test_support import Done, Script, broken, folder, passes, plan, run_test, wrong

__all__ = ["bench", "world"]


class Runs:
    """A folder of acme's tools with a plan of two settings, one job each, and its runs under
    `out`: `acme-openai-chat-1`, `-2` and so on, after the set's name."""

    def __init__(self, bench: Bench, out: str = "runs") -> None:
        self.bench, self.out = bench, out
        folder(bench.world, per_arm=1)
        self.jobs = plan(bench.world)
        assert len({job.arm for job in self.jobs}) == len(self.jobs) == 2

    def agent(self, *, fails: bool = False, runs: bool = True) -> str:
        """An agent that does every job, or fails the last one, or does not run at all."""
        script = Script(self.bench.world)
        for job in self.jobs:
            script.on(job, passes(job.bundle) if runs else broken())
        if fails:
            script.on(self.jobs[-1], wrong())
        return script.command()

    def test(self, *argv: str, agent: str | None = None, out: str | None = None) -> Done:
        return run_test(["--agent", agent or self.agent(), "--out", out or self.out, *argv],
                        self.bench.world)

    def first(self) -> Path:
        done = self.test()
        assert done.code == 0, done
        assert exports(done.out) == [], "there is no earlier run"
        return self.bench.work / self.out / "acme-openai-chat-1"

    def copy(self, number: int, change: Callable[[dict[str, Any]], Any], name: str = SET_NAME) -> Path:
        path = self.bench.work / self.out / f"{name}-{number}"
        shutil.copytree(self.bench.work / self.out / "acme-openai-chat-1", path)
        edit_report(path, change)
        return path


def exports(text: str) -> list[str]:
    return [line for line in next_lines(text) if " export " in line]


def line(before: str, after: str) -> str:
    return shlex.join(["poisson-tasks", "export", "--to", "prove", before, after])


@needs_prove
def test_rp_29_the_highest_earlier_run_the_export_would_take_is_named(bench: Bench) -> None:
    """Also when the gate fails: a version that got worse fails its gate, and is the one to
    compare."""
    runs = Runs(bench)
    runs.first()
    runs.copy(9, lambda report: report.update(agent="python v9.py"))
    runs.copy(10, lambda report: report.update(agent="python v10.py", timeout_seconds=60))
    # what the export would refuse, or would say something of
    runs.copy(11, lambda report: report.update(stopped="interrupted"))
    runs.copy(12, lambda report: report["episodes"].pop())
    runs.copy(13, lambda report: report["generator_hashes"].update(own_tools="0" * 64))
    runs.copy(14, lambda report: (report.update(timeout_seconds=60),
                                  report["episodes"][0].update(label="wall_timeout")))
    (runs.copy(15, lambda report: None) / "report.json").write_text("{", "utf-8")
    shutil.rmtree(runs.copy(16, lambda report: None) / "tasks")
    (bench.work / "runs/acme-openai-chat-17").mkdir()
    (bench.work / "runs/acme-openai-chat-18").write_text("not a folder", "utf-8")
    write_folder(bench.work / "runs/acme-openai-chat-19")
    # another name, and no number
    runs.copy(3, lambda report: report.update(agent="python v3.py"), name="other")
    runs.copy(30, lambda report: report.update(agent="python v4.py"), name="acme")
    shutil.copytree(bench.work / "runs/acme-openai-chat-9", bench.work / "runs/acme-openai-chat-kept")

    done = runs.test()
    assert done.code == 0, done
    assert exports(done.out) == [line("runs/acme-openai-chat-10", "runs/acme-openai-chat-20")], done
    assert done.out_lines[-1] == f"next: {line('runs/acme-openai-chat-10', 'runs/acme-openai-chat-20')}", done

    done = runs.test(agent=runs.agent(fails=True))
    assert done.code == 4, done
    assert [" verify " in held for held in next_lines(done.out)] == [True, False], done
    assert done.out_lines[-1] == f"next: {line('runs/acme-openai-chat-20', 'runs/acme-openai-chat-21')}", done

    # the command it names is one that runs, and the two real runs are what the export reads
    pair = bench.answer(*shlex.split(exports(done.out)[0])[4:])
    assert pair.line("before") == f"{pair.before.id}  2 of 2 jobs passed"
    assert pair.line("after") == f"{pair.after.id}  1 of 2 jobs passed"


@needs_prove
def test_rp_29_the_folders_are_written_as_they_were_given_and_quoted(bench: Bench) -> None:
    """With no slash at the end."""
    runs = Runs(bench, "my runs")
    runs.first()
    for number, out in enumerate(("my runs/", "./my runs", str(bench.work / "my runs")), 2):
        done = runs.test(out=out)
        assert done.code == 0, done
        shown = shlex.split(exports(done.out)[0])
        given = out.rstrip("/")
        for held, name in zip(shown[4:], (f"acme-openai-chat-{number - 1}", f"acme-openai-chat-{number}"), strict=True):
            assert not held.endswith("/")
            assert held in (f"{given}/{name}", f"my runs/{name}"), done
        assert done.out_lines[-1] == f"next: {shlex.join(shown)}", done


@needs_prove
def test_rp_29_the_document_has_it_as_its_last_next_step(bench: Bench) -> None:
    runs = Runs(bench)
    runs.first()
    done = runs.test("--json", agent=runs.agent(fails=True))
    steps = done.document()["next"]
    assert done.code == 4 and len(steps) == 2, done
    assert " verify " in steps[0]
    assert steps[1] == line("runs/acme-openai-chat-1", "runs/acme-openai-chat-2")


@needs_prove
def test_rp_29_there_is_no_line_when_nothing_fits_or_nothing_ran_to_its_end(bench: Bench) -> None:
    """(guard)"""
    runs = Runs(bench)
    runs.first()
    done = runs.test("--dry-run")
    assert done.code == 0 and exports(done.out) == [], done
    done = runs.test("--dry-run", "--json")
    assert done.code == 0 and "export" not in done.out, done
    done = runs.test(agent=runs.agent(runs=False))
    assert done.code == 3 and exports(done.out) == [], f"a run that stopped early\n{done}"

    # beside runs that stopped early, that hold other jobs or that are of other tools
    where = bench.work / "none"
    where.mkdir()
    for number in (1, 2):
        shutil.copytree(bench.work / "runs/acme-openai-chat-1", where / f"acme-openai-chat-{number}")
    edit_report(where / "acme-openai-chat-1", lambda report: report.update(stopped="failure"))
    edit_report(where / "acme-openai-chat-2", lambda report: report["set"].update(file_digest="0" * 64))
    done = runs.test(out="none", agent=runs.agent(fails=True))
    assert done.code == 4 and exports(done.out) == [], done
    assert (where / "acme-openai-chat-3").is_dir()


@pytest.mark.parametrize("version", [None, "0.7.4"])
def test_rp_29_without_prove_or_with_an_old_one_test_says_nothing_of_it(
    bench: Bench, version: str | None
) -> None:
    """(guard)"""
    runs = Runs(bench)
    path = without_prove(bench.world.home / "install", version)
    for number in (1, 2):
        ran = elsewhere(bench, path, "test", "--agent", runs.agent(), "--out", "runs")
        assert ran.code == 0, ran
        assert (bench.work / f"runs/acme-openai-chat-{number}/report.json").is_file()
        assert "export" not in ran.out + ran.err and "Prove" not in ran.out + ran.err, ran


def test_rp_29_the_folders_made_for_these_tests_have_the_shape_test_writes(bench: Bench) -> None:
    """(guard)  Key by key and type by type, so that the export is tried on what it will meet."""
    runs = Runs(bench)
    assert runs.test().code == 0
    real = bench.work / "runs/acme-openai-chat-1"
    bench.folder("made", did=lambda *_: {"met_fault": None, "gave_up_after_fault": None,
                                        "retried_after_landed": None, "duplicate_write": None,
                                        "acted_on_bad_data": None, "read_again": None,
                                        "unasked_write": None, "cut_off": False, "words": ""},
                 reply="Done.")
    held, made = (json.loads((path / "report.json").read_text("utf-8"))
                  for path in (real, bench.work / "made"))
    assert list(held) == list(made)
    for key in ("set", "generator_hashes", "gate", "counts"):
        assert list(held[key]) == list(made[key]), key
    of_real, of_made = held["episodes"][0], made["episodes"][0]
    assert list(of_real) == list(of_made)
    assert list(of_real["did"]) == list(of_made["did"])
    for key in of_real:
        assert type(of_real[key]) is type(of_made[key]), key
    assert type(held["timeout_seconds"]) is type(made["timeout_seconds"])
    assert of_real["transcript"] == "episodes/depth-d1-1/1.json"
    assert of_made["transcript"] == "episodes/faults-f0-1/1.json"
    lines = [json.loads(text) for text in (real / "tasks/depth-d1.jsonl").read_text(
        "utf-8").splitlines()]
    assert [task["task_id"] for task in lines] == [of_real["task_id"]]
    for key, value in json.loads((bench.work / "made/tasks/depth-d2.jsonl").read_text(
            "utf-8").splitlines()[0]).items():
        assert type(lines[0][key]) is type(value), key
