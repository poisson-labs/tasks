"""Where a run's harness keeps its packages and its temporary files, and the rules it runs under.

A person who says where uv keeps its cache (`UV_CACHE_DIR`) and where temporary files go (`TMPDIR`)
is obeyed by the harness too, for a plan on the built-in tools and for one on a tool file: verifiers
gives its processes neither unless the task hands them on, and then fetches the harness's packages
into a second cache and writes in `/tmp`.

One run of each kind, from an empty home, with both folders empty, in a process that records every
path it writes.  In front of the real `uv` sits one that writes down three variables of the
environment it is started with.
"""

from __future__ import annotations

import dataclasses
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests import o2_support
from tests.fd3_support import child_env, needs_uv, new_mark, stub_bin
from tests.fixtures.model_server import FixtureModel
from tests.vu_support import copy_before, plan_in, settings, write

pytestmark = needs_uv
RULES = ("PIP_REQUIRE_VIRTUALENV", "UV_NO_MODIFY_PATH", "UV_EXCLUDE_NEWER")


@dataclasses.dataclass(frozen=True)
class Machine:
    """A made-up machine after one run on it."""

    code: int
    said: str
    home: Path
    cache: Path
    temporary: Path
    writes: list[Path]
    rules: list[str]
    """What the harness's `uv` was given for `RULES`, one line for each time it was started."""


def one_task(work: Path, base_url: str) -> None:
    """The settings of the older run on a tool file, one task and one attempt, at this model."""
    copy_before("own-run-before", work)
    shutil.rmtree(work / "runs")
    text = (work / "tasks.toml").read_text(encoding="utf-8")
    for old, new in (("http://127.0.0.1:21571/v1", base_url), ("levels = [1, 2]", "levels = [1]"),
                     ("per_level = 2", "per_level = 1"), ("attempts = 2", "attempts = 1")):
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    write(work, text)


def run_on(machine: Path) -> Machine:
    """`poisson-tasks run` in `machine/work`, on a machine that holds nothing else."""
    home, cache, temporary = (machine / name for name in ("home", "cache", "temporary"))
    for place in (home, cache, temporary):
        place.mkdir()
    real, seen, stubs = shutil.which("uv"), machine / "uv-saw.txt", stub_bin(machine / "bin")
    asked = " ".join(f'{name}="${name}"' for name in RULES)
    (stubs / "uv").write_text(
        f"#!/bin/sh\n[ \"$1\" = sync ] && [ \"$2\" != --help ] && echo '{RULES[0]}' "
        f"{asked} >> \"{seen}\"\nexec \"{real}\" \"$@\"\n", encoding="utf-8")
    (stubs / "uv").chmod(0o755)
    record = machine / "writes.txt"
    env = child_env(home=home, stubs=stubs, mark=new_mark(), extra={
        "UV_CACHE_DIR": str(cache), "TMPDIR": str(temporary), "PYTHONDONTWRITEBYTECODE": "1"})
    done = subprocess.run(
        [sys.executable, "-P", str(Path(__file__).with_name("vu_writes_child.py")), str(record),
         "run", "--yes"], cwd=machine / "work", env=env, capture_output=True, text=True,
        check=False, timeout=900)
    return Machine(
        done.returncode, done.stdout + done.stderr, home, cache, temporary,
        [Path(line) for line in record.read_text(encoding="utf-8").splitlines()],
        seen.read_text(encoding="utf-8").splitlines() if seen.exists() else [])


@pytest.fixture(scope="module", params=["built-in", "on-a-tool-file"])
def machine(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
            ) -> Iterator[Machine]:
    from poisson_tasks import runs

    where = tmp_path_factory.mktemp(request.param)
    work = where / "work"
    work.mkdir()
    with FixtureModel() as model, o2_support.reference_model() as own_model:
        if request.param == "built-in":
            write(work, settings(model.base_url))
        else:
            one_task(work, own_model.base_url)
            plan = plan_in(work)
            for bundle in runs.own_bundles(plan, plan.arms[0], plan.seeds):
                own_model.register(bundle)
        ran = run_on(where)
    assert ran.code == 0 and "1 of 1 episodes" in ran.said, ran.said[-3000:]
    yield ran


def test_the_harness_keeps_its_packages_in_the_persons_uv_cache(machine: Machine) -> None:
    environments = machine.cache / "environments-v2"
    assert environments.is_dir() and list(environments.iterdir())
    second = machine.home / ".cache" / "verifiers" / "runtimes" / "scripts" / ".uv-cache"
    assert not second.exists()


def test_a_run_writes_no_temporary_file_outside_the_persons_folder(machine: Machine) -> None:
    assert machine.writes, "the recorder saw nothing"
    allowed = [Path(os.path.realpath(place)) for place in (
        machine.temporary, machine.home, machine.cache, machine.home.parent)]
    shared = Path(os.path.realpath("/tmp"))
    strays = sorted({str(path) for path in machine.writes
                     if (real := Path(os.path.realpath(path))).is_relative_to(shared)
                     and not any(real.is_relative_to(place) for place in allowed)})
    assert strays == []


def test_the_harness_is_prepared_under_the_rules_a_run_sets(machine: Machine) -> None:
    from poisson_tasks import runs

    assert machine.rules, "uv was not asked to prepare the harness"
    for line in machine.rules:
        given = dict(word.split("=", 1) for word in line.split() if "=" in word)
        assert given["PIP_REQUIRE_VIRTUALENV"] and given["UV_NO_MODIFY_PATH"], line
        assert given["UV_EXCLUDE_NEWER"] == runs.HARNESS_EXCLUDE_NEWER, line
    assert not hasattr(runs, "guard_uv_bootstrap")
