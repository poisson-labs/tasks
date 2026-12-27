"""`generate --arm --show` in a folder with a settings file: the folder's own tasks, on the
built-in tasks.

- **SA.1** `--show` with `--task N` or `--seed S` shows any task of the folder's plan, the one the
  plan makes: the same id at the file's count, its list of seeds, its strictness and its split.  A
  place or a seed the plan does not hold is refused, counted in the folder's plan.
- **SA.2** an arm the plan does not name takes the plan's tasks too.
- **SA.3** an option still wins over the file: `--tasks-per-level`, `--seeds`, `--strictness`.
- **SA.4** the line above the task says how many model calls a run of the file allows.
- **SA.5** a file whose generator version is no longer made is refused as `generate` alone refuses it.
- **SA.6** nothing else changes with no settings file.  Beside one, `--knob` and the files `--arm`
  writes took only the split from the file; after 0.6.1 they are the file's own tasks too.
- **SA.7** `docs/commands.md` says so.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import Ran, World, calibration, error_lines, invoke, world, write_config

__all__ = ["world"]

PROG = "poisson-tasks"
REPO = Path(__file__).resolve().parents[1]
CUSTOM = ["--recipe", "custom", "--knob", "depth", "--levels", "1,8"]
FILES: dict[str, list[str]] = {
    "sixty tasks": ["--tasks-per-level", "60"],
    "a list of seeds": [*CUSTOM, "--seeds", "7,9,404"],
    "leaky": [*CUSTOM, "--strictness", "leaky", "--tasks-per-level", "12"],
    "train": ["--split", "train", "--tasks-per-level", "11"],
}


def run(argv: Sequence[str], monkeypatch: pytest.MonkeyPatch) -> Ran:
    return invoke(["generate", *argv], prog=PROG, monkeypatch=monkeypatch)


def plan_of(flags: Sequence[str], world: World) -> Any:
    from poisson_tasks import config

    return config.resolve_plan(write_config(world.work / "tasks.toml", flags))


def wanted(plan: Any, arm: str, seed: int) -> str:
    """The id of the plan's own task on `arm` at `seed`."""
    from poisson_tasks import tasks
    from poisson_tasks.knobs import arm_id

    (spec,) = [spec for spec in plan.arms if arm_id(spec) == arm]
    return str(tasks.generate(spec, seed).task_id)


@pytest.mark.parametrize("file", list(FILES))
def test_sa_1_show_finds_every_task_of_the_folders_plan(
    file: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = plan_of(FILES[file], world)
    count = len(plan.seeds)
    for place in sorted({1, min(13, count), count}):
        seed = plan.seeds[place - 1]
        for named in (["--task", str(place)], ["--seed", str(seed)]):
            ran = run(["--arm", "depth:d8", "--show", *named, "--json"], monkeypatch)
            assert ran.code == 0, ran
            document = json.loads(ran.out)
            assert document["seed"] == seed, (named, document)
            assert document["task_id"] == wanted(plan, "depth:d8", seed), (named, document)


@pytest.mark.parametrize("file", list(FILES))
def test_sa_1_what_the_plan_does_not_hold_is_refused_in_its_own_count(
    file: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    count = len(plan_of(FILES[file], world).seeds)
    past = run(["--arm", "depth:d8", "--show", "--task", str(count + 1)], monkeypatch)
    assert past.code == 1 and f"the plan has {count} tasks per level" in past.err, past
    other = run(["--arm", "depth:d8", "--show", "--seed", "42"], monkeypatch)
    assert other.code == 1 and f"which has {count} seeds" in other.err, other


def test_sa_2_an_arm_the_plan_does_not_name_takes_its_tasks(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = plan_of(FILES["a list of seeds"], world)
    for place, seed in enumerate(plan.seeds, 1):
        ran = run(["--arm", "depth:d3", "--show", "--task", str(place), "--json"], monkeypatch)
        assert ran.code == 0 and json.loads(ran.out)["seed"] == seed, ran


def test_sa_3_an_option_wins_over_the_file(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    from poisson_tasks import tasks
    from poisson_tasks.arms import arm_from_id

    plan_of(FILES["leaky"], world)
    fewer = run(["--arm", "depth:d8", "--tasks-per-level", "5", "--show", "--task", "6"],
                monkeypatch)
    assert fewer.code == 1 and "the plan has 5 tasks per level" in fewer.err, fewer
    listed = run(["--arm", "depth:d8", "--seeds", "5,6", "--show", "--task", "2", "--json"],
                 monkeypatch)
    assert json.loads(listed.out)["seed"] == 6, listed
    strict = run(["--arm", "depth:d8", "--strictness", "strict", "--show", "--json"], monkeypatch)
    first = calibration().seed_list()[0]
    assert json.loads(strict.out)["task_id"] == tasks.generate(
        arm_from_id("depth:d8", strictness="strict"), first).task_id, strict


def test_sa_4_the_calls_a_run_allows_are_the_files(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan_of(["--max-model-calls", "12"], world)
    ran = run(["--arm", "depth:d8", "--show"], monkeypatch)
    assert ran.first.endswith("a run allows 12 model calls"), ran


def test_sa_5_a_version_no_longer_made_is_refused_as_generate_alone_refuses_it(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_config(world.work / "tasks.toml", ["--generator-version", "3"])
    alone, armed = run([], monkeypatch), run(["--arm", "depth:d8", "--show"], monkeypatch)
    assert 'generator_version is "3"' in alone.err, alone
    assert (armed.code, armed.out, error_lines(armed)) == (alone.code, "", error_lines(alone))


def test_sa_6_no_settings_file_is_as_it_was_and_a_file_is_followed(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ten = list(calibration().seed_list()[:10])
    bare = run(["--arm", "depth:d8", "--print"], monkeypatch)
    assert [json.loads(line)["seed"] for line in bare.lines] == ten, bare
    knob = run(["--knob", "depth", "--levels", "8", "--print"], monkeypatch)
    assert knob.out == bare.out
    plan = plan_of(FILES["leaky"], world)
    held = [wanted(plan, "depth:d8", seed) for seed in plan.seeds]
    assert len(held) == 12
    for named in (["--knob", "depth", "--levels", "8"], ["--arm", "depth:d8"]):
        ran = run([*named, "--print"], monkeypatch)
        assert [json.loads(line)["task_id"] for line in ran.lines] == held, ran


def test_sa_7_the_page_says_what_arm_takes_from_the_file() -> None:
    page = (REPO / "docs" / "commands.md").read_text(encoding="utf-8")
    section = page[page.index("\n## generate\n"):page.index("\n## run\n")]
    sentences = [part for line in section.splitlines() for part in line.split(". ")]
    assert any(all(word in part for word in ("`--arm`", "settings file's", "seeds", "strictness", "`--show`"))
               for part in sentences), section
