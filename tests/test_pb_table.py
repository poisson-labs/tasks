"""`[measure.dials]`, the settings table that names several dials with their levels, and `init
--dial`, which writes it: what is read, in which order, and what is refused in which words.

- **Order.**  The plan's settings are the dials in the file's order, each dial's levels from low
  to high however they are written.  `strictness` and the seeds reach every setting.
- **Both kinds of tasks.**  Beside an `[own]` table it takes the thirteen dials of a user's own
  tools; with none, the twelve of the built-in tasks, whose task ids are the ones `generate --arm`
  gave before there was a table (`tests/fixtures/pb/built-in-ids.json`).
- **Version 2.**  A file with the table says `version = 2`; `init` writes 1 when no `--dial` is
  given.  The version is read before any unknown key or table is refused, so a file from a later
  Tasks is refused for its version.
- **Refusals.**  Each comes in one line, with the number of the line that holds the offending
  text, exit 1 from a file and exit 2 from `init`'s options, with nothing written.  Every row runs
  beside `[own]` and with no `[own]`.  `doctor` shows the same line.  What only the tool file can
  tell, a dial or a level out of its reach, is refused when the plan is made, with no line number,
  and `doctor` gives the same line and is not ready, as it does for `levels`.

The settings files are written by hand (`pb_support.dials_file`), so the tests of the table do not
rest on `init --dial`.
"""

from __future__ import annotations

import dataclasses
import importlib.metadata
import re
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from tests import pb_support as pb
from tests.fd5_support import (
    Ran,
    World,
    error_lines,
    invoke,
    printed_command,
    strip_prog,
    tree,
    world,
)

__all__ = ["world"]

SIDES = ("own tools", "built-in tasks")


def own(side: str) -> bool:
    return side == "own tools"


def file_of(setting: str) -> str:
    """The name, without its suffix, of the file `generate` writes a setting's jobs to."""
    return re.sub(r"[:@/]", "-", setting)


def run(argv: Sequence[str], monkeypatch: pytest.MonkeyPatch) -> Ran:
    return invoke(argv, prog=pb.PROG, monkeypatch=monkeypatch)


def init(folder: Path, flags: Sequence[str], monkeypatch: pytest.MonkeyPatch) -> Ran:
    """`init --yes` with `flags`, in `folder`, with no question, key or network."""
    folder.mkdir(parents=True, exist_ok=True)
    monkeypatch.chdir(folder)
    return run(["init", "--yes", *pb.OFFLINE, *flags], monkeypatch)


# ---------------------------------------------------------------------------
# the order, the seeds and the strictness
# ---------------------------------------------------------------------------

ORDERS: Mapping[str, tuple[bool, Mapping[str, Sequence[int]], list[str]]] = {
    "the set's own": (True, pb.DIALS, list(pb.SETTINGS)),
    "levels written high to low": (
        True, {"baddata": (2, 0), "faults": (4, 0, 1)},
        ["baddata:b0", "baddata:b2", "faults:f0", "faults:f1", "faults:f4"]),
    "the dials in another order": (
        True, {"depth": (2,), "lagged": (0, 1), "faults": (0, 1)},
        ["depth:d2", "lagged:g0", "lagged:g1", "faults:f0", "faults:f1"]),
    "the built-in tasks": (
        False, {"timeouts": (1, 0), "depth": (3, 1), "faults": (2,)},
        ["timeouts:o0", "timeouts:o1", "depth:d1", "depth:d3", "faults:f2"]),
}


@pytest.mark.parametrize("case", list(ORDERS))
def test_pb_21_the_plan_runs_the_dials_in_the_files_order_and_levels_from_low_to_high(
    case: str, tmp_path: Path
) -> None:
    on_own, dials, expected = ORDERS[case]
    path = pb.dials_file(tmp_path, dials, own=on_own)
    assert pb.settings_of(path) == expected


def test_pb_21_levels_written_either_way_give_the_same_plan(tmp_path: Path) -> None:
    up = pb.dials_file(tmp_path / "up", {"baddata": (0, 2)})
    down = pb.dials_file(tmp_path / "down", {"baddata": (2, 0)})
    assert pb.plan_facts(up) == pb.plan_facts(down)


@pytest.mark.parametrize("case", list(ORDERS))
def test_pb_21_init_writes_the_table_and_doctor_prints_a_command_that_writes_the_same_file(
    case: str, tmp_path: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    on_own, dials, expected = ORDERS[case]
    first, second = tmp_path / "first", tmp_path / "second"
    for folder in (first, second):
        folder.mkdir()
        if on_own:
            (folder / "tools.json").write_bytes(pb.tool_file())
    ran = init(first, ["--recipe", "custom", *pb.dial_flags(dials), "--seeds", "404,55",
                       *(pb.OWN_FLAGS if on_own else ())], monkeypatch)
    assert ran.code == 0, ran
    text = (first / "tasks.toml").read_text(encoding="utf-8")
    assert re.search(r"(?m)^version = 2$", text), text
    assert re.search(r"(?m)^\[measure\.dials\]\s+# each dial with its levels, in the order they "
                     r"run$", text), text
    assert not re.search(r"(?m)^(?:knob|levels|controls) = ", text), text
    assert pb.settings_of(first / "tasks.toml") == expected

    shown = run(["doctor", "--offline", "--show-command"], monkeypatch)
    command = printed_command(shown.out, pb.PROG, "init")
    assert command is not None, shown
    assert command.count("--dial") == len(dials), command
    assert not {"--controls", "--no-controls", "--knob", "--levels"} & set(command), command
    monkeypatch.chdir(second)
    again = run([*strip_prog(command, pb.PROG),
                 *[flag for flag in ("--yes", *pb.OFFLINE) if flag not in command]], monkeypatch)
    assert again.code == 0, again
    assert (second / "tasks.toml").read_bytes() == (first / "tasks.toml").read_bytes()


@pytest.mark.parametrize("side", SIDES)
def test_pb_27_the_strictness_and_the_seeds_reach_every_setting(
    side: str, tmp_path: Path
) -> None:
    from poisson_tasks import config

    dials = {"faults": (0, 1), "timeouts": (0, 1), "depth": (1, 2)}
    path = pb.dials_file(tmp_path, dials, own=own(side), seeds=(404, 55, 7), strictness="leaky")
    plan = config.resolve_plan(config.load_config(path), root=tmp_path)
    assert len(plan.arms) == 6
    assert {(spec.strictness, spec.split) for spec in plan.arms} == {("leaky", "eval")}
    assert list(plan.seeds) == [404, 55, 7]


def test_pb_27_every_job_written_is_of_the_files_seeds_and_strictness(
    tmp_path: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    pb.dials_file(tmp_path, {"faults": (0, 1), "depth": (2,)}, seeds=(404, 55),
                  strictness="leaky")
    monkeypatch.chdir(tmp_path)
    ran = run(["generate", "--out", "jobs"], monkeypatch)
    assert ran.code == 0, ran
    made = pb.read_jobs(tmp_path / "jobs")
    assert {setting.split("@")[0].split("/")[0]: [job.seed for job in found]
            for setting, found in made.items()} == {
        setting: [404, 55] for setting in ("faults:f0", "faults:f1", "depth:d2")}
    assert {job.strictness for found in made.values() for job in found} == {"leaky"}


# ---------------------------------------------------------------------------
# the built-in tasks
# ---------------------------------------------------------------------------


def test_pb_39_the_table_takes_all_twelve_built_in_dials_and_moves_no_task_id(
    tmp_path: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The dials are written in the reverse of the order a refusal lists them in, and each one's
    levels high to low."""
    from poisson_tasks import config

    recorded = pb.recorded("built-in-ids.json")
    dials = {dial: tuple(reversed(levels))
             for dial, levels in reversed(list(pb.BUILT_IN_DIALS.items()))}
    path = pb.dials_file(tmp_path, dials, own=False, seeds=pb.BUILT_IN_SEEDS)
    plan = config.resolve_plan(config.load_config(path), root=tmp_path)
    assert [(spec.knob, spec.level) for spec in plan.arms] == [
        (dial, level) for dial, levels in dials.items() for level in sorted(levels)]
    assert {(spec.split, spec.control) for spec in plan.arms} == {("eval", None)}
    monkeypatch.chdir(tmp_path)
    ran = run(["generate", "--out", "jobs"], monkeypatch)
    assert ran.code == 0, ran
    assert pb.ids_in(tmp_path / "jobs") == {
        file_of(setting): ids for setting, ids in recorded.items()}


# ---------------------------------------------------------------------------
# what is refused in the file
# ---------------------------------------------------------------------------

THE_OWN_DIALS = ("similarity, faults, history, block, arguments, spread, depth, shape, timeouts, "
                 "ratelimits, landed, baddata and lagged")
THE_BUILT_IN_DIALS = ("depth, distractor, similarity, faults, history, block, arguments, shape, "
                      "spread, timeouts, ratelimits and baddata")
ONLY_OWN = {
    "landed": "landed is offered on your own tools only: on the built-in ledger a repeated stage "
              "call is refused and changes nothing, so a write that landed and answered a timeout "
              "has no duplicate for the end-state check to catch",
    "lagged": "lagged is offered on your own tools only: the built-in ledger has no read of a "
              "record and refuses a repeated stage call, so a read that lags a write has nothing "
              "to show and a second write nothing to break"}
NO_CONTROLS = ("is true, and there are no control arms on your tools: a control's length is made "
               "of the built-in table's own tools")


@dataclasses.dataclass(frozen=True)
class Case:
    """A settings file that is refused: what follows `[measure]`'s own lines, the refusal's words
    (one for both sides, or one for each), and the text the line it names has to hold."""

    said: str | tuple[str, str]
    at: str
    table: str = "[measure.dials]\nfaults = [0, 1]"
    preset: str | None = "custom"
    more: str = ""
    strictness: str | None = "strict"
    version: int = 2

    def write(self, folder: Path, on_own: bool) -> Path:
        text = pb.with_measure(
            pb.base_text(folder, own=on_own, seeds=(404,)),
            pb.measure_section(self.table, preset=self.preset, more=self.more,
                               strictness=self.strictness), self.version)
        path = folder / "tasks.toml"
        path.write_text(text, encoding="utf-8")
        return path

    def words(self, on_own: bool) -> str:
        return self.said if isinstance(self.said, str) else self.said[0 if on_own else 1]


def dial(line: str, *said: str) -> Case:
    """A table of one `line`, refused at that line."""
    return Case(said[0] if len(said) == 1 else (said[0], said[1]), line,
                f"[measure.dials]\n{line}")


def not_a_list(value: str) -> Case:
    return dial(f"faults = {value}",
                f"[measure.dials] faults is {value}; it must be a list of whole numbers")


def another_preset(name: str) -> str:
    return (f'[measure.dials] is read only when [measure] preset is "custom"; with "{name}" it '
            "would change nothing, so it is refused")


FILES: Mapping[str, Case] = {
    "the table in a version 1 file": Case(
        "[measure.dials] is read from version 2 of this file on; write version = 2 at its top",
        "[measure.dials]", version=1),
    "the profile preset": Case(another_preset("profile"), "[measure.dials]", preset="profile",
                               strictness=None),
    "the card preset": Case(
        ("[measure] preset: \"card\" is the published cards' design, on the built-in tasks, and "
         "is never run on your tools; choose another recipe", another_preset("card")),
        "", preset="card", strictness=None),
    "no preset": Case("[measure] preset is not set, and it has to be", "[measure]", preset=None),
    "beside knob": Case("[measure] knob and [measure.dials] both say what to run; keep one",
                        "knob = ", more='knob = "depth"'),
    "beside levels": Case("[measure] levels and [measure.dials] both say what to run; keep one",
                          "levels = ", more="levels = [1]"),
    "an empty table": Case(
        "[measure.dials] names no dial; give each its levels, as faults = [0, 1]",
        "[measure.dials]", "[measure.dials]"),
    "dials a number": Case("dials is 1; it must be a table, [measure.dials]", "dials = 1", "",
                           more="dials = 1"),
    "dials a list": Case('dials is ["faults:f0"]; it must be a table, [measure.dials]',
                         "dials = [", "", more='dials = ["faults:f0"]'),
    "a level alone": not_a_list("1"),
    "text": not_a_list('"0,1"'),
    "text in the list": not_a_list('["0", "1"]'),
    "true alone": not_a_list("true"),
    "false alone": not_a_list("false"),
    "a list of true": not_a_list("[true]"),
    "a list of false": not_a_list("[false]"),
    "a list of both": not_a_list("[false, true]"),
    "a level and true": not_a_list("[0, true]"),
    "a list in a list": not_a_list("[[0, 1]]"),
    "a list beside a level": not_a_list("[[0], 1]"),
    "an empty list": dial("faults = []",
                          "[measure.dials] faults is empty; it must hold at least one level"),
    "a level twice": dial("faults = [0, 0]", "[measure.dials] faults holds 0 more than once; each "
                                             "level is given once"),
    "a dial twice": Case("this is not TOML: Cannot overwrite a value", "faults = [1]",
                         "[measure.dials]\nfaults = [0]\nfaults = [1]"),
    "a near dial": dial(
        "fault = [0, 1]",
        '[measure.dials]: "fault" is not a dial on your tools; did you mean "faults"?',
        '[measure.dials]: "fault" is not a dial of the built-in tasks; did you mean "faults"?'),
    "no such dial": dial(
        "weather = [0, 1]",
        f'[measure.dials]: "weather" is not a dial on your tools; the dials there are '
        f"{THE_OWN_DIALS}",
        f'[measure.dials]: "weather" is not a dial of the built-in tasks; the dials there are '
        f"{THE_BUILT_IN_DIALS}"),
    "controls true": Case(
        (f"[measure] controls {NO_CONTROLS}",
         "[measure] controls is true, and [measure.dials] makes no control arms: they belong to "
         "one dial, so give that dial alone, with [measure] knob and [measure] levels"),
        "controls = true", more="controls = true"),
}
"""Refused on both sides, each on its own line.  "A dial twice" is TOML's own refusal, so it is the
same before there is a table (guard)."""

ONE_SIDE: Mapping[str, tuple[str, Case]] = {
    "distractor": ("own tools", dial(
        "distractor = [0, 8]",
        f'[measure.dials]: "distractor" is not a dial on your tools; the dials there are '
        f"{THE_OWN_DIALS}")),
    "landed": ("built-in tasks", dial("landed = [0, 1]",
                                      f"[measure.dials]: {ONLY_OWN['landed']}")),
    "lagged": ("built-in tasks", dial("lagged = [0, 1]",
                                      f"[measure.dials]: {ONLY_OWN['lagged']}")),
    "a level the dial does not have": ("built-in tasks", dial(
        "faults = [0, 3]", "[measure.dials] faults: level 3 is not a faults level; the levels are "
                           "0, 1, 2 and 4")),
}
"""Refused in the file on one side only: on the other it is read, or refused with the plan."""


def held_to_the_line(case: Case, on_own: bool, folder: Path,
                     monkeypatch: pytest.MonkeyPatch) -> None:
    """The file is refused by `generate` in the case's words, exit 1, at the line that holds the
    offending text, with nothing written; `doctor` shows the same line."""
    path = case.write(folder, on_own)
    monkeypatch.chdir(folder)
    before = tree(folder)
    ran = run(["generate"], monkeypatch)
    lines = error_lines(ran)
    assert (ran.code, ran.out, len(lines)) == (1, "", 1), ran
    found = re.fullmatch(r"error: (tasks\.toml line (\d+): (.*))", lines[0])
    assert found is not None, ran
    assert found[3] == case.words(on_own), ran
    named = path.read_text(encoding="utf-8").splitlines()[int(found[2]) - 1]
    assert (case.at or 'preset = "card"' if on_own else case.at or "[measure.dials]") in named, (
        named, str(ran))
    assert tree(folder) == before
    doctor = run(["doctor", "--offline"], monkeypatch)
    assert doctor.code != 0, doctor
    assert found[1] in " ".join(doctor.out.split()), doctor
    assert tree(folder) == before


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("case", list(FILES))
def test_pb_22_a_file_is_refused_in_one_line_that_names_its_line(
    case: str, side: str, tmp_path: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    held_to_the_line(FILES[case], own(side), tmp_path / "at", monkeypatch)


@pytest.mark.parametrize("case", list(ONE_SIDE))
def test_pb_22_a_dial_or_level_one_side_does_not_have_is_refused_there(
    case: str, tmp_path: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    side, held = ONE_SIDE[case]
    held_to_the_line(held, own(side), tmp_path / "at", monkeypatch)


@pytest.mark.parametrize("side", SIDES)
def test_pb_22_an_array_of_tables_is_refused_as_no_table(
    side: str, tmp_path: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`[[measure.dials]]`.  How the line writes the value, and whether it names the array's line
    or `[measure]`'s, is left open."""
    folder = tmp_path / "at"
    Case("", "", "[[measure.dials]]\nfaults = [0, 1]").write(folder, own(side))
    monkeypatch.chdir(folder)
    before = tree(folder)
    ran = run(["generate"], monkeypatch)
    (line,) = error_lines(ran)
    assert ran.code == 1 and ran.out == "", ran
    assert re.fullmatch(r"error: tasks\.toml line \d+: dials is .+; it must be a table, "
                        r"\[measure\.dials\]", line), ran
    assert tree(folder) == before


READ: Mapping[str, tuple[str, str, str, list[str]]] = {
    "distractor on the built-in tasks": (
        "built-in tasks", "distractor = [0, 8]", "", ["distractor:r0@k16", "distractor:r8@k16"]),
    "landed on own tools": ("own tools", "landed = [0, 1]", "", ["landed:l0", "landed:l1"]),
    "lagged on own tools": ("own tools", "lagged = [0, 1]", "", ["lagged:g0", "lagged:g1"]),
    "controls false on own tools": (
        "own tools", "faults = [0, 1]", "controls = false", ["faults:f0", "faults:f1"]),
    "controls false on the built-in tasks": (
        "built-in tasks", "faults = [0, 1]", "controls = false", ["faults:f0", "faults:f1"]),
}


@pytest.mark.parametrize("case", list(READ))
def test_pb_22_a_file_that_is_right_is_read(
    case: str, tmp_path: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    side, line, more, expected = READ[case]
    folder = tmp_path / "at"
    path = Case("", "", f"[measure.dials]\n{line}", more=more).write(folder, own(side))
    assert pb.settings_of(path) == expected
    monkeypatch.chdir(folder)
    ran = run(["generate", "--out", "jobs"], monkeypatch)
    assert ran.code == 0, ran
    assert sorted(pb.ids_in(folder / "jobs")) == sorted(map(file_of, expected))


OUT_OF_REACH = {
    "a level the dial does not have": (
        "faults = [0, 3]", "[measure.dials] faults: level 3 is not a faults level on this set; the "
                           "levels it reaches are 0, 1, 2 and 4"),
    "a dial this set does not reach": (
        "block = [8]", '[measure.dials] block: "block" reaches no level on this set; the dials '
                       "offered here are "),
    "a level this set does not reach": (
        "landed = [0, 2]", "[measure.dials] landed: level 2 is not a landed level on this set; the "
                           "levels it reaches are 0 and 1"),
}


@pytest.mark.parametrize("case", list(OUT_OF_REACH))
def test_pb_22_what_only_the_tool_file_can_tell_is_refused_when_the_plan_is_made(
    case: str, tmp_path: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    line, said = OUT_OF_REACH[case]
    folder = tmp_path / "at"
    Case("", "", f"[measure.dials]\n{line}").write(folder, True)
    monkeypatch.chdir(folder)
    before = tree(folder)
    ran = run(["generate"], monkeypatch)
    (refusal,) = error_lines(ran)
    assert (ran.code, ran.out) == (1, ""), ran
    assert refusal.startswith(f"error: {said}"), ran
    if not said.endswith(" "):
        assert refusal == f"error: {said}", ran
    assert tree(folder) == before
    monkeypatch.setenv(pb.KEY_VAR, pb.MADE_UP_KEY)
    doctor = run(["doctor", "--offline"], monkeypatch)
    (row,) = [" ".join(text.split()) for text in doctor.lines
              if text.strip().startswith("config ")]
    assert (doctor.code, row) == (4, f"config not ok {refusal.removeprefix('error: ')}"), doctor


# ---------------------------------------------------------------------------
# what is refused on init's command line
# ---------------------------------------------------------------------------


def malformed(value: str) -> tuple[list[str], str]:
    return (["--recipe", "custom", "--dial", value],
            f'--dial is "{value}"; it takes DIAL=LEVEL,LEVEL, as faults=0,1')


def only_custom(name: str) -> str:
    return (f'--dial is read only when --recipe is "custom"; with "{name}" it would change '
            "nothing, so it is refused")


C = ["--recipe", "custom"]
COMMANDS: Mapping[str, tuple[list[str], str | tuple[str, str]]] = {
    "no equals sign": malformed("faults"),
    "no levels": malformed("faults="),
    "no dial": malformed("=0"),
    "words for levels": malformed("faults=a,b"),
    "a dial twice": ([*C, "--dial", "faults=0", "--dial", "faults=1"],
                     '--dial gives "faults" more than once; give a dial once, with all its levels'),
    "a level twice": ([*C, "--dial", "faults=1,1"],
                      "--dial holds 1 more than once; each level is given once"),
    "beside --knob": ([*C, "--dial", "faults=0", "--knob", "depth"],
                      "--knob and --dial both say what to run; keep one"),
    "no recipe": (["--dial", "faults=0"], only_custom("first-look")),
    "another recipe": (["--recipe", "profile", "--dial", "faults=0"], only_custom("profile")),
    "a near dial": ([*C, "--dial", "fault=0"], (
        '--dial: "fault" is not a dial on your tools; did you mean "faults"?',
        '--dial: "fault" is not a dial of the built-in tasks; did you mean "faults"?')),
    "no such dial": ([*C, "--dial", "weather=0"], (
        f'--dial: "weather" is not a dial on your tools; the dials there are {THE_OWN_DIALS}',
        f'--dial: "weather" is not a dial of the built-in tasks; the dials there are '
        f"{THE_BUILT_IN_DIALS}")),
    "a level the dial does not have": ([*C, "--dial", "faults=0,3"], (
        OUT_OF_REACH["a level the dial does not have"][1],
        "--dial faults: level 3 is not a faults level; the levels are 0, 1, 2 and 4")),
    "beside --controls": ([*C, "--dial", "faults=0", "--controls"], (
        f"--controls {NO_CONTROLS}",
        "--controls is true, and --dial makes no control arms: they belong to one dial, so give "
        "that dial alone, with --knob and --levels")),
}


def init_refused(folder: Path, flags: Sequence[str], on_own: bool,
                 monkeypatch: pytest.MonkeyPatch) -> str:
    """The one line `init` refuses `flags` with, exit 2, having written nothing."""
    folder.mkdir(parents=True, exist_ok=True)
    if on_own:
        (folder / "tools.json").write_bytes(pb.tool_file())
    before = tree(folder)
    ran = init(folder, [*flags, *(pb.OWN_FLAGS if on_own else ())], monkeypatch)
    lines = error_lines(ran)
    assert (ran.code, len(lines)) == (2, 1), ran
    assert tree(folder) == before
    return lines[0].removeprefix("error: ")


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("case", list(COMMANDS))
def test_pb_22_init_refuses_a_wrong_dial_option_and_writes_nothing(
    case: str, side: str, tmp_path: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    flags, said = COMMANDS[case]
    expected = said if isinstance(said, str) else said[SIDES.index(side)]
    assert init_refused(tmp_path / "at", flags, own(side), monkeypatch) == expected


@pytest.mark.parametrize("side", SIDES)
def test_pb_22_init_refuses_the_dial_option_beside_levels(
    side: str, tmp_path: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The line names `--dial` and either option that says one dial's levels."""
    said = init_refused(tmp_path / "at", [*C, "--dial", "faults=0", "--levels", "0"], own(side),
                        monkeypatch)
    assert re.fullmatch(r"--(?:knob|levels) and --dial both say what to run; keep one", said), said


ONE_SIDE_COMMANDS = {
    "distractor on own tools": (
        "distractor=0,8", True, f'--dial: "distractor" is not a dial on your tools; the dials '
                                f"there are {THE_OWN_DIALS}"),
    "landed on the built-in tasks": ("landed=0,1", False, f"--dial: {ONLY_OWN['landed']}"),
    "lagged on the built-in tasks": ("lagged=0,1", False, f"--dial: {ONLY_OWN['lagged']}"),
    "a dial this set does not reach": (
        "block=8", True, OUT_OF_REACH["a dial this set does not reach"][1]),
    "a level this set does not reach": (
        "landed=0,2", True, OUT_OF_REACH["a level this set does not reach"][1]),
}


@pytest.mark.parametrize("case", list(ONE_SIDE_COMMANDS))
def test_pb_22_init_refuses_a_dial_that_kind_of_tasks_does_not_have(
    case: str, tmp_path: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    value, on_own, said = ONE_SIDE_COMMANDS[case]
    found = init_refused(tmp_path / "at", [*C, "--dial", value], on_own, monkeypatch)
    assert found.startswith(said) if said.endswith(" ") else found == said, found


@pytest.mark.parametrize(("side", "value", "more", "expected"), [
    ("built-in tasks", "distractor=0,8", [], ["distractor:r0@k16", "distractor:r8@k16"]),
    ("built-in tasks", "faults=0", ["--no-controls"], ["faults:f0"]),
    ("own tools", "faults=0", ["--no-controls"], ["faults:f0"]),
    ("own tools", "landed=0,1", [], ["landed:l0", "landed:l1"]),
    ("own tools", "lagged=1,0", [], ["lagged:g0", "lagged:g1"]),
])
def test_pb_22_init_writes_the_file_when_the_dial_option_is_right(
    side: str, value: str, more: list[str], expected: list[str], tmp_path: Path, world: World,
    monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "at"
    folder.mkdir()
    if own(side):
        (folder / "tools.json").write_bytes(pb.tool_file())
    ran = init(folder, [*C, "--dial", value, *more, *(pb.OWN_FLAGS if own(side) else ())],
               monkeypatch)
    assert ran.code == 0, ran
    text = (folder / "tasks.toml").read_text(encoding="utf-8")
    assert not re.search(r"(?m)^\s*controls\b", text), text
    assert pb.settings_of(folder / "tasks.toml") == expected


# ---------------------------------------------------------------------------
# the version
# ---------------------------------------------------------------------------

UNKNOWN = {
    "a key at the top": ('later = 1', "[model]"),
    "a key in a table": ('later = 1', "[decoding]"),
    "a table": ("[later]\nx = 1\n", "[model]"),
    "a table in a table": ("[measure.later]\nx = 1\n", "[tasks]"),
}
"""Text no version of the file knows, and the header it is written above."""


def with_unknown(path: Path, what: str) -> None:
    text = path.read_text(encoding="utf-8")
    line, above = UNKNOWN[what]
    found = re.search(rf"(?m)^{re.escape(above)}", text)
    assert found is not None
    path.write_text(f"{text[:found.start()]}{line}\n\n{text[found.start():]}", encoding="utf-8")


def file_refusal(folder: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[str, str]:
    """The words of the file's one refusal, and the text of the line it names."""
    monkeypatch.chdir(folder)
    ran = run(["generate"], monkeypatch)
    (line,) = error_lines(ran)
    found = re.fullmatch(r"error: tasks\.toml line (\d+): (.*)", line)
    assert ran.code == 1 and found is not None, ran
    text = (folder / "tasks.toml").read_text(encoding="utf-8")
    return found[2], text.splitlines()[int(found[1]) - 1]


@pytest.mark.parametrize("what", ["nothing unknown", *UNKNOWN])
@pytest.mark.parametrize("table", [True, False], ids=["with the table", "without it"])
def test_pb_28_a_file_of_a_later_version_is_refused_for_its_version(
    table: bool, what: str, tmp_path: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    section = (pb.measure_section("[measure.dials]\nfaults = [0, 1]") if table
               else pb.measure_section("", more='knob = "depth"\nlevels = [1]'))
    path = tmp_path / "tasks.toml"
    path.write_text(pb.with_measure(pb.base_text(tmp_path), section, version=3), encoding="utf-8")
    if what in UNKNOWN:
        with_unknown(path, what)
    said, line = file_refusal(tmp_path, monkeypatch)
    assert said == (f"version is 3, which a newer Poisson Tasks wrote; this one (version "
                    f"{importlib.metadata.version('poisson-tasks')}) reads versions 1 to 2")
    assert line == "version = 3"


@pytest.mark.parametrize("what", list(UNKNOWN))
@pytest.mark.parametrize("version", [1, 2])
def test_pb_28_an_unknown_key_or_table_is_refused_by_its_name(
    version: int, what: str, tmp_path: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """At version 1 (guard): as before there was a version 2.  At version 2, a key at the top and
    a table at the top are refused so today too, before the version is read."""
    section = (pb.measure_section("[measure.dials]\nfaults = [0, 1]") if version == 2
               else pb.measure_section("", more='knob = "depth"\nlevels = [1]'))
    path = tmp_path / "tasks.toml"
    path.write_text(pb.with_measure(pb.base_text(tmp_path), section, version), encoding="utf-8")
    with_unknown(path, what)
    said, line = file_refusal(tmp_path, monkeypatch)
    assert "later" in said and "later" in line, (said, line)
    assert said.endswith("is not a table of this file" if "[" in line else "is not a setting"), said


@pytest.mark.parametrize("side", SIDES)
def test_pb_28_a_version_2_file_without_the_table_is_read(side: str, tmp_path: Path) -> None:
    section = pb.measure_section("", more='knob = "depth"\nlevels = [1, 2]')
    path = tmp_path / "tasks.toml"
    path.write_text(pb.with_measure(pb.base_text(tmp_path, own=own(side)), section),
                    encoding="utf-8")
    assert "\nversion = 2\n" in path.read_text(encoding="utf-8")
    assert pb.settings_of(path) == ["depth:d1", "depth:d2"]


@pytest.mark.parametrize("flags", [[], ["--recipe", "custom", "--knob", "depth"]],
                         ids=["the default", "one knob"])
def test_pb_28_init_writes_version_1_when_no_dial_option_is_given(
    flags: list[str], tmp_path: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(guard)"""
    ran = init(tmp_path / "at", flags, monkeypatch)
    assert ran.code == 0, ran
    text = (tmp_path / "at" / "tasks.toml").read_text(encoding="utf-8")
    assert "\nversion = 1\n" in text and "[measure.dials]" not in text, text
