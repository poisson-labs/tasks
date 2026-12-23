"""What each command does with a settings file that names several dials (`[measure.dials]`), and
`generate`'s options with no `--knob` and no `--arm`.

- **Every command takes every setting.**  `generate` writes one file for each; `--show` shows the
  first and names the rest; `test`, `verify` and `serve` pick one with `--arm`; `export` writes one
  config for each; `run` plans them all in one folder.  On the built-in tasks `test` and `serve`
  refuse the file as they refuse any built-in file.
- **One sentence.**  `init`, `doctor`, `run` and the guided session name every dial with its levels
  from low to high, with commas and a last "and", "(experimental)" beside each experimental dial,
  whichever way the file wrote them.
- **`generate`'s options.**  Each of the seven that shape a plan changes the file's plan or is
  refused, on a user's own tools and on the built-in tasks.  Until 0.6.0 all seven were dropped
  without a word when neither `--knob` nor `--arm` was given.
- **The run folder.**  A settings file finds the folder of its own plan, not that of a file with
  another level, a dial more or a dial fewer; a folder 0.5.0 made is still found by its file.
- **The questions.**  `init` at a terminal, given `--dial`, asks for no dial, levels or control
  arms.
- **The card** of a run of several dials has a table for each; a dial with one level has one row
  and is compared with nothing.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from tests import pb_support as pb
from tests.fd5_support import (
    Answers,
    Ran,
    World,
    error_lines,
    invoke,
    next_commands,
    tree,
    world,
)

__all__ = ["world"]

SIDES = ("own tools", "built-in tasks")
FOUR: Mapping[str, tuple[int, ...]] = {
    "timeouts": (1, 0), "depth": (3, 1), "distractor": (8, 0), "faults": (2, 0)}
"""A table for the built-in tasks, each dial's levels written high to low."""
FOUR_SETTINGS = ["timeouts:o0", "timeouts:o1", "depth:d1", "depth:d3", "distractor:r0@k16",
                 "distractor:r8@k16", "faults:f0", "faults:f2"]
FOUR_SAID = ("timeouts (experimental) at 0 and 1, depth at 1 and 3, distractor (experimental) at 0 "
             "and 8 and faults at 0 and 2")


def own(side: str) -> bool:
    return side == "own tools"


def file_of(setting: str) -> str:
    """The name, without its suffix, of the file `generate` writes a setting's jobs to."""
    return re.sub(r"[:@/]", "-", setting)


@pytest.fixture
def at(world: World, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The working folder, with a made-up key in the environment."""
    monkeypatch.setenv(pb.KEY_VAR, pb.MADE_UP_KEY)
    return world.work


def run(argv: Sequence[str], monkeypatch: pytest.MonkeyPatch) -> Ran:
    return invoke(argv, prog=pb.PROG, monkeypatch=monkeypatch)


def ok(argv: Sequence[str], monkeypatch: pytest.MonkeyPatch) -> Ran:
    ran = run(argv, monkeypatch)
    assert ran.code == 0, ran
    return ran


def one_line(text: str) -> str:
    return " ".join(text.split())


def one_knob(folder: Path, side: str, seeds: Sequence[int] = pb.SEEDS) -> Path:
    """A version 1 settings file whose plan is `depth` at 1, at ten seeds."""
    path = folder / "tasks.toml"
    path.write_text(pb.base_text(folder, own=own(side), seeds=seeds), encoding="utf-8")
    return path


def ids(folder: Path, argv: Sequence[str], monkeypatch: pytest.MonkeyPatch,
        out: str) -> dict[str, list[str]]:
    """The task ids `generate` writes with `argv`, by file."""
    ok(["generate", *argv, "--out", out], monkeypatch)
    return pb.ids_in(folder / out)


# ---------------------------------------------------------------------------
# every setting, in every command
# ---------------------------------------------------------------------------


def test_pb_23_generate_writes_one_file_for_each_setting(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pb.dials_file(at, pb.DIALS)
    made = ids(at, [], monkeypatch, "jobs")
    assert {name: len(found) for name, found in made.items()} == {
        file_of(setting): 10 for setting in pb.SETTINGS}


def test_pb_23_generate_show_shows_the_first_setting_and_names_the_rest(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pb.dials_file(at, pb.DIALS)
    ran = ok(["generate", "--show"], monkeypatch)
    assert ran.first.startswith("ok  faults:f0 task 1 (seed 1): "), ran
    (row,) = [line for line in ran.lines if "other arms" in line]
    named = re.findall(r"\b[a-z]+:[a-z]+\d+\b", row)
    assert named == list(pb.SETTINGS[1:]), ran


def test_pb_23_test_plans_every_setting_and_picks_one_with_arm(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pb.dials_file(at, pb.DIALS)
    every = ok(["test", "--agent", "true", "--dry-run"], monkeypatch)
    assert every.first == ("plan  110 attempts: 110 tasks on payments-back-office (7 tools from "
                           "tools.json), 1 attempt each"), every
    one = ok(["test", "--agent", "true", "--dry-run", "--arm", "landed:l1"], monkeypatch)
    assert one.first.startswith("plan  10 attempts: 10 tasks on payments-back-office "), one
    outside = run(["test", "--agent", "true", "--dry-run", "--arm", "depth:d1"], monkeypatch)
    (line,) = error_lines(outside)
    assert outside.code == 2 and outside.out == "", outside
    assert "depth:d1" in line
    assert [name for name in pb.SETTINGS if name not in line] == [], outside


def test_pb_23_verify_suggests_the_plans_first_setting_and_judges_the_one_named(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pb.dials_file(at, pb.DIALS)
    bare = run(["verify"], monkeypatch)
    assert bare.code != 0 and bare.out == "", bare
    assert next_commands(bare.err) == [
        "poisson-tasks verify --self-check --arm faults:f0 --task 1"], bare
    ok(["verify", "--self-check", "--arm", "lagged:g1", "--task", "2"], monkeypatch)


def test_pb_23_serve_serves_the_setting_named(at: Path) -> None:
    pb.dials_file(at, pb.DIALS)
    done = pb.command(["serve", "--arm", "lagged:g1", "--task", "2"], at)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "lagged:g1 task 2 (seed 5)" in done.stdout + done.stderr


def test_pb_23_export_writes_one_config_for_each_setting(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pb.dials_file(at, pb.DIALS)
    ran = ok(["export", "--out", "configs"], monkeypatch)
    assert ran.first == (f"ok  wrote 11 verifiers configs, one per arm: {pb.DIALS_SAID}, 10 tasks "
                         "each"), ran
    assert sorted(path.stem for path in (at / "configs").glob("eval-*.json")) == sorted(
        f"eval-{file_of(setting)}" for setting in pb.SETTINGS)


# ---------------------------------------------------------------------------
# the built-in tasks
# ---------------------------------------------------------------------------


def test_pb_40_init_writes_a_built_in_file_of_four_dials_and_generate_makes_every_arm(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ok(["init", "--yes", *pb.OFFLINE, "--recipe", "custom", *pb.dial_flags(FOUR), "--seeds",
        "404,55"], monkeypatch)
    text = (at / "tasks.toml").read_text(encoding="utf-8")
    assert not re.search(r"(?m)^\s*controls\b", text), text
    assert "[own]" not in text and pb.settings_of(at / "tasks.toml") == FOUR_SETTINGS
    made = ids(at, [], monkeypatch, "jobs")
    assert {name: len(found) for name, found in made.items()} == {
        file_of(setting): 2 for setting in FOUR_SETTINGS}


def test_pb_40_generate_show_shows_every_arm_of_a_built_in_file(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pb.dials_file(at, FOUR, own=False, seeds=(404, 55))
    first = ok(["generate", "--show"], monkeypatch)
    assert first.first.startswith("ok  timeouts:o0 task 1 (seed 404): "), first
    (row,) = [line for line in first.lines if "other arms" in line]
    assert [name for name in FOUR_SETTINGS[1:] if name not in row] == [], first
    for setting in FOUR_SETTINGS:
        ran = ok(["generate", "--show", "--arm", setting], monkeypatch)
        assert ran.first.startswith(f"ok  {setting} task 1 (seed "), ran


def test_pb_40_test_and_serve_refuse_it_as_they_refuse_any_built_in_file(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands = (["test", "--agent", "true"], ["serve", "--arm", "depth:d1"])
    one_knob(at, "built-in tasks", seeds=(404, 55))
    today = [run(argv, monkeypatch) for argv in commands]
    assert [ran.code for ran in today] == [1, 1] or 0 not in [ran.code for ran in today], today
    pb.dials_file(at, FOUR, own=False, seeds=(404, 55))
    for argv, before in zip(commands, today, strict=True):
        ran = run(argv, monkeypatch)
        assert (ran.code, error_lines(ran)) == (before.code, error_lines(before)), ran
        assert ran.out == ""
    assert not (at / "test-runs").exists()


def test_pb_40_export_writes_every_arm_of_a_built_in_file(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pb.dials_file(at, FOUR, own=False, seeds=(404, 55))
    ran = ok(["export", "--out", "configs"], monkeypatch)
    assert ran.first == (f"ok  wrote 8 verifiers configs, one per arm: {FOUR_SAID}, 2 tasks "
                         "each"), ran
    assert sorted(path.stem for path in (at / "configs").glob("eval-*.json")) == sorted(
        f"eval-{file_of(setting)}" for setting in FOUR_SETTINGS)


# ---------------------------------------------------------------------------
# the words
# ---------------------------------------------------------------------------

BUILT_IN_SAID = f"{FOUR_SAID}, 2 chosen tasks each, against gpt-6-luna"


def test_pb_29_init_and_doctor_name_every_dial_of_the_set(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`doctor`'s row is read whatever its exit code is: without the verifiers extra it says that
    `run` is not available, exit 4."""
    (at / "tools.json").write_bytes(pb.tool_file())
    ran = ok(pb.INIT, monkeypatch)
    assert [line for line in ran.lines if line.startswith("ok  ")] == [
        f"ok  wrote tasks.toml: {pb.SAID}"], ran
    (row,) = [one_line(line) for line in run(["doctor", "--offline"], monkeypatch).lines
              if line.strip().startswith("config ")]
    assert row == f"config ok tasks.toml: {pb.SAID}"


def test_pb_29_init_and_doctor_name_every_dial_of_a_built_in_file(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = ok(["init", "--yes", *pb.OFFLINE, "--recipe", "custom", *pb.dial_flags(FOUR), "--seeds",
              "404,55"], monkeypatch)
    assert ran.first == f"ok  wrote tasks.toml: {BUILT_IN_SAID}", ran
    # and the same words when the file itself writes the levels high to low
    pb.dials_file(at, FOUR, own=False, seeds=(404, 55))
    (row,) = [one_line(line) for line in run(["doctor", "--offline"], monkeypatch).lines
              if line.strip().startswith("config ")]
    assert row == f"config ok tasks.toml: {BUILT_IN_SAID}"


@pytest.mark.parametrize("side", SIDES)
def test_pb_29_runs_tasks_line_names_every_dial(
    side: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if own(side):
        pb.dials_file(at, pb.DIALS)
    else:
        pb.dials_file(at, FOUR, own=False, seeds=(404, 55))
    ran = ok(["run", "--dry-run", "--offline"], monkeypatch)
    (row,) = [one_line(line) for line in ran.lines if line.startswith("  tasks ")]
    assert row == (f"tasks {pb.DIALS_SAID}, 10 tasks each · strict" if own(side)
                   else f"tasks {FOUR_SAID}, 2 tasks each · strict"), ran


@pytest.mark.parametrize("side", SIDES)
def test_pb_29_the_guided_session_shows_the_words_and_asks_nothing(
    side: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.fd9_support import Keys, home_blocks, in_session

    if own(side):
        pb.dials_file(at, pb.DIALS)
    else:
        pb.dials_file(at, FOUR, own=False, seeds=(404, 55))
    session = in_session(Keys(["quit"]), monkeypatch)
    blocks = home_blocks(session.out)
    assert blocks, session
    # what follows "against" is the model's name; the look may shorten or wrap the row
    said = pb.SAID if own(side) else BUILT_IN_SAID
    assert said.partition(", against ")[0] in one_line(" ".join(blocks[0])), session
    assert session.keys.asked == [], session


def test_pb_29_inits_help_has_the_dial_option_and_its_default(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    said = ok(["init", "--help"], monkeypatch).out
    found = re.search(r"(?m)^  (--dial DIAL=L,L.*\n(?: {4,}.*\n)*)", said)
    assert found is not None, said
    assert "(default: none)" in one_line(found[1]), found[1]


# ---------------------------------------------------------------------------
# generate's options with no --knob and no --arm
# ---------------------------------------------------------------------------

ALONE = {
    "--levels": (["--levels", "1"], "--knob"),
    "--controls": (["--controls"], "--knob"),
    "--no-controls": (["--no-controls"], "--knob"),
    "--strictness": (["--strictness", "leaky"], "--knob or --arm"),
}
"""The options that shape no file's plan, with what each is read with."""


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("option", list(ALONE))
def test_pb_30_an_option_that_would_change_nothing_is_refused(
    option: str, side: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    one_knob(at, side)
    before = tree(at)
    argv, needs = ALONE[option]
    ran = run(["generate", *argv], monkeypatch)
    assert (ran.code, ran.out, error_lines(ran)) == (2, "", [
        f"error: {option} is read only with {needs}; alone it would change nothing, so it is "
        "refused"]), ran
    assert tree(at) == before


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("option", [["--tasks-per-level", "3"], ["--seeds", "404,55"]],
                         ids=lambda argv: argv[0])
def test_pb_30_a_count_or_a_list_of_seeds_changes_the_files_plan(
    option: list[str], side: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The jobs are the ones `--arm` with the same option already gave."""
    path = one_knob(at, side)
    before = path.read_bytes()
    named = ids(at, ["--arm", "depth:d1", *option], monkeypatch, "named")
    assert len(named["depth-d1"]) == (3 if option[0] == "--tasks-per-level" else 2)
    assert ids(at, option, monkeypatch, "alone") == named
    assert path.read_bytes() == before


def test_pb_30_a_generator_version_changes_a_built_in_files_plan(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    one_knob(at, "built-in tasks", seeds=(404, 55))
    option = ["--generator-version", "0"]
    named = ids(at, ["--arm", "depth:d1", "--seeds", "404,55", *option], monkeypatch, "named")
    assert ids(at, option, monkeypatch, "alone") == named
    assert ids(at, [], monkeypatch, "plain") != named


@pytest.mark.parametrize("table", [False, True], ids=["one knob", "the table"])
def test_pb_30_a_generator_version_is_refused_on_own_tools_as_the_files_key_is(
    table: bool, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = (pb.dials_file(at, {"faults": (0, 1)}, seeds=(404,)) if table
            else one_knob(at, "own tools", seeds=(404,)))
    before = tree(at)
    ran = run(["generate", "--generator-version", "3"], monkeypatch)
    assert (ran.code, ran.out, len(error_lines(ran))) == (1, "", 1), ran
    assert "generator_version" in ran.err, ran
    assert tree(at) == before
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("attempts = 1\n", 'attempts = 1\ngenerator_version = "3"\n', 1),
                    encoding="utf-8")
    from_the_file = run(["generate"], monkeypatch)
    assert error_lines(ran) == error_lines(from_the_file), (str(ran), str(from_the_file))


@pytest.mark.parametrize(("side", "option", "each"), [
    ("own tools", ["--tasks-per-level", "3"], 3), ("own tools", ["--seeds", "404,55"], 2),
    ("built-in tasks", ["--tasks-per-level", "1"], 1),
    ("built-in tasks", ["--seeds", "404,55,7"], 3)])
def test_pb_30_the_option_reaches_every_setting_of_the_table(
    side: str, option: list[str], each: int, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = list(pb.SETTINGS) if own(side) else FOUR_SETTINGS
    pb.dials_file(at, pb.DIALS if own(side) else FOUR, own=own(side))
    made = ids(at, option, monkeypatch, "jobs")
    assert {name: len(found) for name, found in made.items()} == {
        file_of(setting): each for setting in settings}


def test_pb_31_generate_knob_makes_that_one_dials_jobs_and_leaves_the_file(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = pb.dials_file(at, pb.DIALS)
    before = path.read_bytes()
    made = ids(at, ["--knob", "faults", "--tasks-per-level", "3"], monkeypatch, "jobs")
    assert {name: len(found) for name, found in made.items()} == {
        "faults-f0": 3, "faults-f1": 3, "faults-f2": 3, "faults-f4": 3}
    assert path.read_bytes() == before


def test_pb_31_generate_knob_is_as_it_was_beside_a_built_in_table(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--knob` on the built-in tasks takes the settings file's place whole, and refuses a
    dial it does not take in the words it always had."""
    one_knob(at, "built-in tasks")
    option = ["--knob", "depth", "--levels", "1,3", "--tasks-per-level", "2"]
    named = ids(at, option, monkeypatch, "one")
    refused = run(["generate", "--knob", "faults"], monkeypatch)
    assert refused.code != 0, refused
    pb.dials_file(at, FOUR, own=False)
    assert ids(at, option, monkeypatch, "table") == named
    again = run(["generate", "--knob", "faults"], monkeypatch)
    assert (again.code, again.err) == (refused.code, refused.err), again


# ---------------------------------------------------------------------------
# the run folder
# ---------------------------------------------------------------------------


def with_run_folder(folder: Path, held: object) -> None:
    """A run folder with nothing in it yet but its plan."""
    made = folder / "runs" / "custom-gpt-6-luna"
    made.mkdir(parents=True)
    (made / "plan.json").write_text(json.dumps(held), encoding="utf-8")


def finds(path: Path) -> list[bool]:
    """Whether the settings file takes each run folder beside it for its own plan's."""
    from poisson_tasks.folder import read_folder

    found = read_folder(path)
    assert found.problem is None, found.problem
    return [facts.this_plan for facts in found.runs]


RUN_OF: Mapping[str, tuple[int, ...]] = {"faults": (0, 1), "timeouts": (0, 1), "depth": (1, 2)}
OTHERS: Mapping[str, tuple[Mapping[str, tuple[int, ...]], bool]] = {
    "the same file": (RUN_OF, True),
    "levels written high to low": ({**RUN_OF, "faults": (1, 0)}, True),
    "the dials in another order": (dict(reversed(list(RUN_OF.items()))), True),
    "another level": ({**RUN_OF, "faults": (0, 2)}, False),
    "a level fewer": ({**RUN_OF, "faults": (0,)}, False),
    "a dial more": ({**RUN_OF, "history": (0,)}, False),
    "a dial fewer": ({"faults": (0, 1), "timeouts": (0, 1)}, False),
}


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("case", list(OTHERS))
def test_pb_24_a_settings_file_finds_its_own_run_folder_and_no_other_plans(
    case: str, side: str, at: Path
) -> None:
    dials, same = OTHERS[case]
    with_run_folder(at, pb.plan_facts(pb.dials_file(at, RUN_OF, own=own(side))))
    path = pb.dials_file(at, dials, own=own(side))
    assert finds(path) == [same]


@pytest.mark.parametrize("name", ["run-own", "run-built-in"])
def test_pb_24_a_run_folder_0_5_0_made_is_found_by_its_settings_file(name: str, at: Path) -> None:
    """(guard) The folder is one `run` made at 0.5.0 from a file with one `knob`."""
    kept = pb.FIXTURES / name
    shutil.copy(kept / "tasks.toml", at / "tasks.toml")
    if name == "run-own":
        shutil.copy(pb.FIXTURES / "payments.json", at / "tools.json")
    made = at / "runs" / (kept / "folder-name.txt").read_text(encoding="utf-8").strip()
    made.mkdir(parents=True)
    shutil.copy(kept / "plan.json", made / "plan.json")
    assert finds(at / "tasks.toml") == [True]


# ---------------------------------------------------------------------------
# init's questions
# ---------------------------------------------------------------------------

ASKS_THE_DIAL = {"the dial": r"\bThe knob\b", "its levels": r"\bThe levels, from\b",
                 "the control arms": r"\bAdd the control arms\b"}
ASKS_THE_STRICTNESS = r"\bWhich strictness counts as passing\b"


@pytest.mark.parametrize("side", SIDES)
def test_pb_41_init_given_dials_asks_for_no_dial_levels_or_controls(
    side: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Enter at every question.  Without `--dial` the same command asks for the dial and its
    levels, and on the built-in tasks for the control arms."""
    flags = ["init", *pb.OFFLINE, "--recipe", "custom", "--tasks-per-level", "2"]
    if own(side):
        (at / "tools.json").write_bytes(pb.tool_file())
        flags += pb.OWN_FLAGS

    def asked(argv: Sequence[str]) -> tuple[Ran, set[str]]:
        stdin = Answers([])
        ran = invoke(argv, prog=pb.PROG, monkeypatch=monkeypatch, stdin=stdin)
        assert stdin.reads > 0, ran
        text = one_line(ran.out + ran.err)
        assert re.search(ASKS_THE_STRICTNESS, text), ran
        return ran, {what for what, words in ASKS_THE_DIAL.items() if re.search(words, text)}

    ran, found = asked(flags)
    assert ran.code == 0, ran
    assert found == set(ASKS_THE_DIAL) - ({"the control arms"} if own(side) else set()), ran
    (at / "tasks.toml").unlink()
    ran, found = asked([*flags, "--dial", "timeouts=0,1", "--dial", "faults=0,2"])
    assert ran.code == 0, ran
    assert found == set(), ran
    text = (at / "tasks.toml").read_text(encoding="utf-8")
    assert "\nversion = 2\n" in text and 'strictness = "strict"' in text, text
    assert pb.settings_of(at / "tasks.toml") == [
        "timeouts:o0", "timeouts:o1", "faults:f0", "faults:f2"]


# ---------------------------------------------------------------------------
# the card
# ---------------------------------------------------------------------------


def test_pb_33_each_dial_has_its_own_table_and_one_level_is_compared_with_nothing() -> None:
    """(guard) Made from made-up records: no run and no model."""
    from poisson_tasks import calibration
    from tests.test_o2_card import artifact

    text = calibration.render_document(artifact({
        "landed:l0": 0.9, "landed:l1": 0.3, "faults:f0": 0.9, "faults:f1": 0.8,
        "depth:d2": 0.9}), claims=True)
    levels = text.partition("\n## Levels\n")[2].partition("\n## ")[0]
    tables = {part.partition("\n")[0].strip(): re.findall(r"(?m)^\| `([^`]+)` \|", part)
              for part in levels.split("\n### ")[1:]}
    assert tables == {"landed": ["landed:l0", "landed:l1"], "faults": ["faults:f0", "faults:f1"],
                      "depth": ["depth:d2"]}
    against = text.partition("\n## Each level against the first\n")[2].partition("\n## ")[0]
    compared = {row.split("|")[2].strip() for row in re.findall(r"(?m)^\|.*\bvs\b.*$", against)}
    assert compared - {"knob"} == {"landed", "faults"}, against
    in_words = against.partition("in words\n")[2].partition("\n### ")[0]
    assert "- landed " in in_words and "- depth" not in in_words, against
