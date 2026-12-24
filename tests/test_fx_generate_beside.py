"""`generate`'s options beside `--arm` and beside `--knob`: each one changes the tasks or is refused.

- **GB.1** beside `--arm`, `--levels`, `--controls` and `--no-controls` are refused: an arm id holds
  its own level and control, so they would change nothing.
- **GB.2** beside `--arm` or `--knob`, `--seeds` together with `--tasks-per-level` is refused: a
  plan takes its tasks from a list of seeds or from a count.
- **GB.5** `--task` and `--seed` name the one task `--show` prints: without `--show` each is refused,
  with `--arm`, with `--knob` and with neither, and with it the two together are.
- Each refusal is one `error:` line that says why, exit 2, with nothing on stdout and nothing
  written: with no settings file, beside a built-in one and beside one for your own tools, and also
  under `--show` and `--print`.
- **GB.3** every option of `generate` is in one of the two tables here, and each of those that shape
  a task changes the tasks beside `--arm` and beside `--knob`, or is refused.  A new option fails
  this until it is placed.
- **GB.4** `docs/commands.md` says which are refused.
- **GB.6** beside `--arm`, a generator version the built-in tasks are no longer made with is refused
  in the line it gets beside `--knob`.
"""

from __future__ import annotations

import re
import shutil
from collections.abc import Sequence
from pathlib import Path

import pytest

from tests import pb_support as pb
from tests.fd5_support import World, error_lines, invoke, tree, world

__all__ = ["world"]

NO_FILE, BUILT_IN, OWN = "no settings file", "a built-in settings file", "your own tools"
SIDES = (NO_FILE, BUILT_IN, OWN)
ARM = {NO_FILE: ["--arm", "depth:d2"], BUILT_IN: ["--arm", "depth:d2"], OWN: ["--arm", "landed:l1"]}
KNOB = {NO_FILE: ["--knob", "depth"], BUILT_IN: ["--knob", "depth"], OWN: ["--knob", "faults"]}
WHOLE = ("{} is read only with --knob; beside --arm, which names each arm whole, it would change "
         "nothing, so it is refused")
ONE_OF_THEM = "--seeds and --tasks-per-level are two ways to choose the tasks; give one of them"
UNSHOWN = "{} is read only with --show; without it, it would change nothing, so it is refused"
ONE_TASK = "--task counts in the plan and --seed names one of its seeds; give one"


@pytest.fixture
def at(world: World, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(world.work)
    return Path(world.work)


def set_up(folder: Path, side: str) -> None:
    """`folder` with the settings file of `side`: the built-in one is a plan of one depth."""
    if side == OWN:
        for name in ("tools.json", "tasks.toml"):
            shutil.copy(pb.SET / name, folder / name)
    elif side == BUILT_IN:
        (folder / "tasks.toml").write_text(pb.plain_text(
            folder, "--recipe", "custom", "--knob", "depth", "--levels", "1"), encoding="utf-8")


def refused(argv: Sequence[str], line: str, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    before = tree(folder)
    ran = invoke(["generate", *argv], prog=pb.PROG, monkeypatch=monkeypatch, check=False)
    assert (ran.code, ran.out, error_lines(ran)) == (2, "", [f"error: {line}"]), ran
    assert tree(folder) == before


# ---------------------------------------------------------------------------
# GB.1 and GB.2: the refusals
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("option", [["--levels", "1"], ["--controls"], ["--no-controls"]],
                         ids=lambda option: option[0])
def test_gb_1_an_arm_takes_no_levels_and_no_controls(
    option: list[str], side: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_up(at, side)
    refused([*ARM[side], *option], WHOLE.format(option[0]), at, monkeypatch)


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("beside", [ARM, KNOB], ids=["--arm", "--knob"])
def test_gb_2_a_list_of_seeds_and_a_count_are_refused_together(
    beside: dict[str, list[str]], side: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_up(at, side)
    refused([*beside[side], "--seeds", "404,55", "--tasks-per-level", "3"], ONE_OF_THEM, at,
            monkeypatch)


@pytest.mark.parametrize("how", ["--show", "--print"])
def test_gb_1_and_2_hold_under_show_and_print(
    how: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused([*ARM[NO_FILE], how, "--levels", "1"], WHOLE.format("--levels"), at, monkeypatch)
    refused([*KNOB[NO_FILE], how, "--seeds", "404", "--tasks-per-level", "1"], ONE_OF_THEM, at,
            monkeypatch)


# ---------------------------------------------------------------------------
# GB.5 and GB.6: the one task shown, and the version
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("names", [ARM, KNOB, None], ids=["--arm", "--knob", "neither"])
def test_gb_5_a_task_is_named_only_for_show_and_in_one_way(
    names: dict[str, list[str]] | None, side: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_up(at, side)
    named = names[side] if names is not None else []
    for option in ("--task", "--seed"):
        refused([*named, option, "1"], UNSHOWN.format(option), at, monkeypatch)
        refused([*named, "--print", option, "1"], UNSHOWN.format(option), at, monkeypatch)
    refused([*named, "--show", "--task", "1", "--seed", "1"], ONE_TASK, at, monkeypatch)


def test_gb_5_with_show_each_names_the_task(at: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from poisson_tasks.calibration import seed_list

    third = seed_list()[2]
    shown = [invoke(["generate", *ARM[NO_FILE], "--show", *more], prog=pb.PROG,
                    monkeypatch=monkeypatch).out for more in ([], ["--task", "3"],
                                                              ["--seed", str(third)])]
    first, by_place, by_seed = shown
    assert f"depth:d2 task 3 (seed {third})" in by_place.splitlines()[0], by_place
    assert f"depth:d2 seed {third}:" in by_seed.splitlines()[0], by_seed
    assert by_seed.splitlines()[1:] == by_place.splitlines()[1:] != first.splitlines()[1:]


@pytest.mark.parametrize("side", [NO_FILE, BUILT_IN])
def test_gb_6_a_version_no_longer_made_is_refused_beside_an_arm_as_beside_a_knob(
    side: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_up(at, side)
    asked = ["--generator-version", "3"]
    beside_knob = invoke(["generate", *KNOB[side], *asked], prog=pb.PROG, monkeypatch=monkeypatch)
    (line,) = error_lines(beside_knob)
    assert 'generator_version is "3"' in line, line
    refused([*ARM[side], *asked], line.removeprefix("error: "), at, monkeypatch)


# ---------------------------------------------------------------------------
# GB.3: every option, one at a time
# ---------------------------------------------------------------------------

SHAPES = {
    "--levels": {NO_FILE: "1,2", BUILT_IN: "1,2", OWN: "0,2"},
    "--controls": None,
    "--no-controls": None,
    "--tasks-per-level": "2",
    "--seeds": "404,55",
    "--split": "train",
    "--strictness": "leaky",
    "--generator-version": "0",
}
"""The options that shape a task, each with a value that is not the one it has by default."""
OTHERS = frozenset({
    "--help", "--config", "--json", "--plain", "--debug", "--arm", "--knob", "--out", "--print",
    "--show", "--task", "--seed", "--force"})
"""The two that name the arms, and those that say what is read, shown and written, and how."""
AS_BY_DEFAULT = {("--knob", "--no-controls")}
"""What says the default out loud: `--knob` adds no control arms unless it is told to."""


def test_gb_3_every_option_of_generate_is_in_one_of_the_two_tables() -> None:
    import argparse

    from poisson_tasks.cli._parser import build_parser

    parser = build_parser(pb.PROG)
    (verbs,) = [action for action in parser._actions
                if isinstance(action, argparse._SubParsersAction)]
    options = {name for action in verbs.choices["generate"]._actions
               for name in action.option_strings if name.startswith("--")}
    assert options == set(SHAPES) | OTHERS
    assert not set(SHAPES) & OTHERS


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("beside", ["--arm", "--knob"])
def test_gb_3_each_option_that_shapes_a_task_changes_the_tasks_or_is_refused(
    beside: str, side: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_up(at, side)
    names = (ARM if beside == "--arm" else KNOB)[side]
    plain = invoke(["generate", *names, "--print"], prog=pb.PROG, monkeypatch=monkeypatch)
    assert plain.code == 0 and plain.out, plain
    for option, value in SHAPES.items():
        given = value[side] if isinstance(value, dict) else value
        argv = [*names, "--print", option, *([] if given is None else [given])]
        ran = invoke(["generate", *argv], prog=pb.PROG, monkeypatch=monkeypatch, check=False)
        if ran.code != 0:
            assert ran.code in (1, 2) and ran.out == "", (option, str(ran))
            assert len(error_lines(ran)) == 1, (option, str(ran))
        else:
            same = ran.out == plain.out
            assert same is ((beside, option) in AS_BY_DEFAULT), (option, "changes nothing")


# ---------------------------------------------------------------------------
# GB.4: the docs
# ---------------------------------------------------------------------------


def test_gb_4_commands_md_says_what_is_refused_beside_an_arm() -> None:
    page = (pb.REPO / "docs" / "commands.md").read_text(encoding="utf-8")
    section = page[page.index("\n## generate\n"):]
    section = section[:section.index("\n## ", 5)]
    told = [" ".join(part.split()) for part in re.split(r"\n\s*\n", section)
            if "`--strictness`" in part and "refused" in part]
    assert len(told) == 1, told
    sentences = re.split(r"(?<=\.) ", told[0])
    assert any(all(word in sentence for word in
                   ("`--levels`", "`--controls`", "`--no-controls`", "beside `--arm`"))
               for sentence in sentences), sentences
    assert any(all(word in sentence for word in
                   ("`--seeds`", "`--tasks-per-level`", "together", "refused"))
               for sentence in sentences), sentences
    assert any(all(word in sentence for word in
                   ("Without `--show`", "`--task`", "`--seed`", "refused", "together"))
               for sentence in re.split(r"(?<=\.) ", section)), section
