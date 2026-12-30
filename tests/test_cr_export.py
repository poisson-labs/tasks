"""Provenance on the plain install, the Prove example without its files, export's printed commands,
the export's note on the published cards, and the MCP lister inside a running event loop.

- **`produced_by` on the plain install.**  On an install without `verifiers` the record's
  `verifiers_version` is `None` ("a key that does not apply is `None`"); every other key, and its
  value, is as it is with the extra.  Lane V hides verifiers (its import and its distribution's
  metadata) and compares the record with the one it gives unhidden; lane P checks the real thing.
- **The Prove example without the tokenizer file.**  `python -m poisson_tasks.prove_example`
  answers `--help` (exit 0) and a mistaken flag (one `error:` line, exit 2) without the file; a run
  is refused in one `error:` line with `poisson-tasks doctor --fix --yes`, the command that fetches
  it, as its next step, before anything is written.  Without Prove it is refused in one line, with
  the extra's install line, whether or not the tokenizer file is there.  Guard: the repository's
  `examples/prove_sweep/run.py` prints what it prints now (`tests/fixtures/cr/prove-sweep-run.txt`,
  the store's path and Prove's run ids aside).
- **Export's commands.**  Each command `export --to verifiers` prints, and each `commands` entry
  under `--json`, splits by POSIX shell rules into the program (verifiers' `vf-run` by its absolute
  path), `@` and the config's path, also when the `--out` folder or the program's folder holds a
  space.  Guard: paths with nothing to quote print as they do now, `<program> @ <path>`.
- **The export's note.**  The note on an arm no published card covers, and the refusal of a
  generator version that is not text, name the generator version the published cards were measured
  at, `"0"`, from one place in the package (`cards.PUBLISHED_GENERATOR_VERSION`), not the package's
  default; an arm at the default version gets the note, since no card was measured there.  The
  cards' files carry no label of their own, so the one constant beside the code that reads the
  cards is the source; changing it changes both texts.  `docs/python.md` states it, and the Prove
  example, which runs at the cards' label, uses it.
- **`mcp_list` in a running loop.**  `list_mcp_tools` called inside `asyncio.run` (a notebook's
  case) returns the bytes it returns outside one, on mcp 1 (lane V) and mcp 2 (lane P); a server
  that exits, or a program that is not an MCP server, gets inside the loop the refusal it gets
  outside.  Guard: without consent nothing starts there either.
"""

from __future__ import annotations

import ast
import asyncio
import importlib.metadata
import importlib.util
import re
import shlex
import subprocess
import sys
import sysconfig
import warnings
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import (
    REPO,
    World,
    bare_package,
    base_env,
    invoke,
    joined_lines,
    next_commands,
    strict_json,
    world,
)
from tests.lr_support import FIXTURES as LR_FIXTURES

__all__ = ["bare_package", "world"]

HAS_VERIFIERS = importlib.util.find_spec("verifiers") is not None
needs_verifiers = pytest.mark.skipif(not HAS_VERIFIERS, reason="needs the verifiers extra")

PROG = "poisson-tasks"
FIXTURES = Path(__file__).with_name("fixtures") / "cr"


# ---------------------------------------------------------------------------
# produced_by on the plain install
# ---------------------------------------------------------------------------


def hide_verifiers(patch: pytest.MonkeyPatch) -> None:
    """This process as an install without `verifiers`: it cannot be imported, found, or read
    from the installed distributions' metadata.  On the plain install nothing changes."""
    real_from_name = importlib.metadata.Distribution.from_name

    def from_name(name: str) -> importlib.metadata.Distribution:
        if re.sub(r"[-_.]+", "-", name).lower() == "verifiers":
            raise importlib.metadata.PackageNotFoundError(name)
        return real_from_name(name)

    patch.setattr(importlib.metadata.Distribution, "from_name", staticmethod(from_name))
    for module in [name for name in sys.modules if name == "verifiers"
                   or name.startswith("verifiers.")]:
        patch.delitem(sys.modules, module)
    patch.setitem(sys.modules, "verifiers", None)


def default_plan() -> Any:
    from poisson_tasks import config

    return config.resolve_plan(config.config_from_init_args(["--tasks-per-level", "1"]))


def test_produced_by_on_this_install_gives_verifiers_version_or_none(world: World) -> None:
    """With the extra the record names the installed verifiers; without it, `None`."""
    from poisson_tasks import provenance

    record = provenance.produced_by(default_plan())
    expected = importlib.metadata.version("verifiers") if HAS_VERIFIERS else None
    assert record["verifiers_version"] == expected, record
    assert tuple(record) == tuple(provenance.KEYS), record


def test_produced_by_without_verifiers_gives_none_and_every_other_key_as_with_it(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The record made with verifiers hidden is the record made without hiding it, but for
    `verifiers_version`, which is `None`."""
    from poisson_tasks import provenance

    plan = default_plan()
    shown = provenance.produced_by(plan)
    with monkeypatch.context() as hide:
        hide_verifiers(hide)
        assert importlib.util.find_spec("verifiers") is None
        without = provenance.produced_by(plan)
    assert without["verifiers_version"] is None, without
    assert tuple(without) == tuple(shown) == tuple(provenance.KEYS), (without, shown)
    others = {key: value for key, value in shown.items() if key != "verifiers_version"}
    assert {key: value for key, value in without.items() if key != "verifiers_version"} == others


# ---------------------------------------------------------------------------
# the Prove example without the tokenizer file, and without Prove
# ---------------------------------------------------------------------------

EXAMPLE = "poisson_tasks.prove_example"
EXTRA_LINE = 'pip install "poisson-tasks[prove]"'
FETCH = f"{PROG} doctor --fix --yes"
NO_PROVE = (
    "import runpy, sys\n"
    "sys.modules['poisson_prove'] = None\n"
    "sys.argv = ['prove_example', *sys.argv[1:]]\n"
    f"runpy.run_module({EXAMPLE!r}, run_name='__main__', alter_sys=True)\n"
)
"""The example run as `python -m`, with `poisson_prove` unimportable whether or not it is
installed (`sys.modules[name] = None` makes its import fail)."""


def example(world: World, flags: list[str], package: Path | None, *,
            prove: bool = True) -> subprocess.CompletedProcess[str]:
    """`python -m poisson_tasks.prove_example FLAGS` in a fresh interpreter, with `package` (a
    copy of the package) first on the path when given."""
    head = ["-m", EXAMPLE] if prove else ["-c", NO_PROVE]
    extra = {"PYTHONPATH": str(package)} if package is not None else None
    return subprocess.run(
        [sys.executable, "-P", *head, *flags], cwd=world.work, env=base_env(world, extra),
        capture_output=True, text=True, encoding="utf-8", timeout=300, check=False)


def nonblank(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.strip()]


def test_the_prove_example_answers_help_without_the_tokenizer_file(
    world: World, bare_package: Path
) -> None:
    done = example(world, ["--help"], bare_package)
    assert done.returncode == 0, (done.stdout, done.stderr)
    assert done.stdout.startswith("usage: "), done.stdout
    assert "--store" in done.stdout and "./example-store" in done.stdout, done.stdout
    assert done.stderr == "", done.stderr
    assert list(world.work.iterdir()) == []


def test_the_prove_example_gives_a_mistaken_flag_one_line_without_the_tokenizer_file(
    world: World, bare_package: Path
) -> None:
    done = example(world, ["--bogus"], bare_package)
    assert done.returncode == 2, (done.stdout, done.stderr)
    lines = nonblank(done.stderr)
    assert len(lines) == 1 and lines[0].startswith("error: ") and "--bogus" in lines[0], lines
    assert done.stdout == "", done.stdout
    assert list(world.work.iterdir()) == []


def test_a_prove_example_run_without_the_tokenizer_file_is_refused_naming_the_fetch(
    world: World, bare_package: Path
) -> None:
    # Prove is checked first: without it the example refuses for Prove, as the next test holds
    pytest.importorskip("poisson_prove", reason="the example runs Prove")
    store = world.work / "store"
    done = example(world, ["--store", str(store)], bare_package)
    assert done.returncode == 1, (done.stdout, done.stderr)
    lines = nonblank(done.stderr)
    errors = [line for line in lines if line.startswith("error: ")]
    assert len(errors) == 1 and "tokenizer file" in errors[0], lines
    assert next_commands(done.stderr) == [FETCH], lines
    assert len(lines) == 2, lines
    assert done.stdout == "", done.stdout
    assert not store.exists()


@pytest.mark.parametrize("tokenizer", [False, True], ids=["no-tokenizer-file", "tokenizer-file"])
def test_the_prove_example_without_prove_is_refused_in_one_line(
    tokenizer: bool, world: World, bare_package: Path
) -> None:
    """Without the tokenizer file this is new; with it, it holds today."""
    store = world.work / "store"
    package = bare_package if not tokenizer else None
    done = example(world, ["--store", str(store)], package, prove=False)
    assert done.returncode == 1, (done.stdout, done.stderr)
    lines = nonblank(done.stderr)
    assert lines == ["error: Prove is not installed, and this example runs it",
                     f"  next: {EXTRA_LINE}"], lines
    assert done.stdout == "", done.stdout
    assert not store.exists()


RUN_ID = re.compile(r"\b\d{8}T\d{6}Z-[0-9a-f]{4}\b")


def test_the_repository_prove_sweep_script_prints_what_it_prints_now(world: World) -> None:
    """Guard: `examples/prove_sweep/run.py --store DIR` prints the lines recorded in
    `tests/fixtures/cr/prove-sweep-run.txt`, with `<STORE>` for the store's folder and
    `<RUN_ID>` for each of Prove's run ids.  It runs offline, three short sweeps.  The seeds are
    main's: Prove derives a sweep's seeds from the target's code, which main's generator modules
    change, so they were recorded from main before the fixes merged."""
    pytest.importorskip("poisson_prove", reason="the example runs Prove")
    store = world.tmp / "example-store"
    done = subprocess.run(
        [sys.executable, str(REPO / "examples" / "prove_sweep" / "run.py"), "--store", str(store)],
        cwd=world.work, env=base_env(world), capture_output=True, text=True, encoding="utf-8",
        timeout=600, check=False)
    assert done.returncode == 0, (done.stdout, done.stderr)
    printed = RUN_ID.sub("<RUN_ID>", done.stdout.replace(str(store), "<STORE>"))
    expected = (FIXTURES / "prove-sweep-run.txt").read_text(encoding="utf-8")
    assert printed.splitlines() == expected.splitlines()


# ---------------------------------------------------------------------------
# export's printed commands, in a POSIX shell
# ---------------------------------------------------------------------------


def exported(world: World, monkeypatch: pytest.MonkeyPatch, out: str,
             *, json_out: bool = False) -> Any:
    made = invoke(["init", "--yes", "--no-fetch", "--no-check-key", "--tasks-per-level", "1"],
                  prog=PROG, monkeypatch=monkeypatch)
    assert made.code == 0, made
    argv = ["export", "--to", "verifiers", "--out", out, *(["--json"] if json_out else [])]
    ran = invoke(argv, prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    return ran


def printed_commands(text: str) -> list[str]:
    """The lines of `text` that are a command to run, ` @ ` between the program and the file."""
    return [line.strip() for line in joined_lines(text) if " @ " in line]


def written_configs(folder: Path) -> list[Path]:
    return sorted(folder.glob("eval-*.json"))


def spaced_scripts(world: World, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A scripts folder whose path holds a space, with a `vf-run` in it, as this Python's."""
    scripts = world.tmp / "my scripts"
    scripts.mkdir()
    program = scripts / "vf-run"
    program.write_text("#!/bin/sh\n", encoding="utf-8")
    program.chmod(0o755)
    real = sysconfig.get_path

    def get_path(name: str, *args: Any, **kwargs: Any) -> str:
        return str(scripts) if name == "scripts" else real(name, *args, **kwargs)

    monkeypatch.setattr(sysconfig, "get_path", get_path)
    return program


SPACES = {"out": ("ex port", False), "program": ("exported", True), "both": ("ex port", True)}


def assert_splits(commands: list[str], program: Path, folder: Path) -> None:
    files = written_configs(folder)
    assert files and len(commands) == len(files), (commands, files)
    targets = []
    for command in commands:
        words = shlex.split(command)
        assert len(words) == 3 and words[1] == "@", (command, words)
        assert words[0] == str(program), (command, words)
        targets.append((Path.cwd() / words[2]).resolve())
    assert sorted(targets) == [path.resolve() for path in files], (commands, files)


@needs_verifiers
@pytest.mark.parametrize("where", list(SPACES))
def test_each_printed_export_command_splits_into_program_at_and_path(
    where: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    out, spaced_program = SPACES[where]
    if spaced_program:
        program = spaced_scripts(world, monkeypatch)
    else:
        program = Path(sysconfig.get_path("scripts")) / "vf-run"
    ran = exported(world, monkeypatch, out)
    assert_splits(printed_commands(ran.out), program, world.work / out)


@needs_verifiers
@pytest.mark.parametrize("where", list(SPACES))
def test_each_json_export_command_splits_into_program_at_and_path(
    where: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    out, spaced_program = SPACES[where]
    if spaced_program:
        program = spaced_scripts(world, monkeypatch)
    else:
        program = Path(sysconfig.get_path("scripts")) / "vf-run"
    ran = exported(world, monkeypatch, out, json_out=True)
    document = strict_json(ran.out)
    assert_splits(list(document["commands"]), program, world.work / out)


@needs_verifiers
def test_export_commands_with_nothing_to_quote_print_as_they_do_now(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guard: with no space in either path, each command is `<vf-run's path> @ <relative path>`,
    printed and under `--json`, as at 0.4.7."""
    program = Path(sysconfig.get_path("scripts")) / "vf-run"
    ran = exported(world, monkeypatch, "elsewhere")
    expected = [f"{program} @ elsewhere/{path.name}"
                for path in written_configs(world.work / "elsewhere")]
    assert sorted(printed_commands(ran.out)) == expected, ran.out
    again = invoke(["export", "--to", "verifiers", "--out", "elsewhere", "--force", "--json"],
                   prog=PROG, monkeypatch=monkeypatch)
    assert again.code == 0, again
    assert sorted(strict_json(again.out)["commands"]) == expected, again.out


# ---------------------------------------------------------------------------
# the export's note on the published cards' generator version
# ---------------------------------------------------------------------------

CARDS_VERSION = "0"
VERSION_NAMED = re.compile(r'generator version "([^"]*)"')


def arm_at(version: Any, knob: str = "depth", level: int = 1) -> dict[str, Any]:
    return {"knob": knob, "level": level, "control": None, "strictness": "strict",
            "split": "eval", "generator_version": version}


def notes_for(arm: dict[str, Any]) -> list[str]:
    from poisson_tasks.export import ExportTasksetConfig

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        ExportTasksetConfig(arm=arm, seeds=[404])
    return [str(warning.message) for warning in caught
            if issubclass(warning.category, UserWarning)]


def not_text_refusal() -> str:
    from poisson_tasks.export import ExportTasksetConfig

    with pytest.raises(ValueError) as refused:
        ExportTasksetConfig(arm=arm_at(0), seeds=[404])
    return str(refused.value)


def test_the_published_cards_generator_version_is_held_in_one_place() -> None:
    """`cards.PUBLISHED_GENERATOR_VERSION` is the label `docs/python.md` says both published
    cards were measured at, `"0"`, and not the package's default; the Prove example, which runs
    at the cards' label, uses the same value."""
    from poisson_tasks import arms, cards, prove_example

    said = re.findall(r'Both published cards were measured at label `"([^"`]*)"`',
                      (REPO / "docs" / "python.md").read_text(encoding="utf-8"))
    assert said == [CARDS_VERSION], said
    held = getattr(cards, "PUBLISHED_GENERATOR_VERSION", None)
    assert held == CARDS_VERSION, held
    assert held != arms.DEFAULT_GENERATOR_VERSION
    assert prove_example.GENERATOR_VERSION == held
    source = ast.parse(Path(prove_example.__file__).read_text(encoding="utf-8"))
    (assigned,) = [node.value for node in source.body if isinstance(node, ast.Assign)
                   and any(isinstance(target, ast.Name) and target.id == "GENERATOR_VERSION"
                           for target in node.targets)]
    assert not isinstance(assigned, ast.Constant), (
        "prove_example.GENERATOR_VERSION is written as a literal, not read from the cards' "
        "constant")


@needs_verifiers
def test_an_arm_at_the_default_version_gets_the_note_naming_the_cards_version() -> None:
    from poisson_tasks import arms

    notes = notes_for(arm_at(arms.DEFAULT_GENERATOR_VERSION))
    assert len(notes) == 1, notes
    assert "depth:d1" in notes[0], notes
    assert VERSION_NAMED.findall(notes[0]) == [CARDS_VERSION], notes


@needs_verifiers
def test_an_arm_at_the_cards_version_still_gets_a_note_and_no_other_version_for_the_cards() -> None:
    """At `"0"` today's generator still makes other tasks than the cards hold, so the note stays;
    it names no generator version for the cards but `"0"`."""
    from poisson_tasks import arms

    notes = notes_for(arm_at(CARDS_VERSION))
    assert len(notes) == 1, notes
    default = arms.DEFAULT_GENERATOR_VERSION
    assert f'their tasks are at generator version "{default}"' not in notes[0], notes
    assert set(VERSION_NAMED.findall(notes[0])) <= {CARDS_VERSION}, notes


@needs_verifiers
@pytest.mark.parametrize("at", ["default", "cards"])
def test_a_card_arms_note_gives_the_generator_version_as_its_only_reason(at: str) -> None:
    """On an arm a published card measured (depth at 1, strict, eval), the note names no other
    reason: neither the knob's levels nor its control arms."""
    from poisson_tasks import arms

    version = arms.DEFAULT_GENERATOR_VERSION if at == "default" else CARDS_VERSION
    notes = notes_for(arm_at(version))
    assert len(notes) == 1, notes
    assert "they measure" not in notes[0] and "control arms are" not in notes[0], notes


@needs_verifiers
def test_a_generator_version_that_is_not_text_is_refused_naming_the_cards_version() -> None:
    from poisson_tasks import arms

    said = not_text_refusal()
    assert f'"{CARDS_VERSION}"' in said, said
    assert f'"{arms.DEFAULT_GENERATOR_VERSION}"' not in said, said


@needs_verifiers
def test_the_note_and_the_refusal_follow_the_one_place_the_cards_version_is_held(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """Neither text has the version written into it: set the cards' version elsewhere and both
    name that one."""
    from poisson_tasks import arms, cards

    monkeypatch.setattr(cards, "PUBLISHED_GENERATOR_VERSION", "7", raising=False)
    notes = notes_for(arm_at(arms.DEFAULT_GENERATOR_VERSION))
    assert len(notes) == 1 and VERSION_NAMED.findall(notes[0]) == ["7"], notes
    said = not_text_refusal()
    assert '"7"' in said and f'"{CARDS_VERSION}"' not in said, said


# ---------------------------------------------------------------------------
# mcp_list inside a running event loop
# ---------------------------------------------------------------------------

SERVER = LR_FIXTURES / "mcp_server.py"
GONE_COMMAND = shlex.join([sys.executable, "-c", "raise SystemExit(3)"])
NOT_A_SERVER = shlex.join([sys.executable, "-c", "print('this is not an MCP server')"])


def server_command(where: Path) -> tuple[str, Path]:
    log, marker = where / "server.log", where / "server.marker"
    return shlex.join([sys.executable, str(SERVER), "pages", str(log), str(marker)]), log


def inside_a_loop(command: str, *, consent: bool = True) -> Any:
    """`list_mcp_tools(command)` called from a coroutine under `asyncio.run`: its bytes, or the
    refusal it raised."""
    from poisson_tasks.mcp_list import list_mcp_tools
    from poisson_tasks.own import OwnToolsError

    async def call() -> Any:
        try:
            return list_mcp_tools(command, consent=consent)
        except OwnToolsError as refused:
            return refused

    return asyncio.run(call())


def outside_a_loop(command: str, *, consent: bool = True) -> Any:
    from poisson_tasks.mcp_list import list_mcp_tools
    from poisson_tasks.own import OwnToolsError

    try:
        return list_mcp_tools(command, consent=consent)
    except OwnToolsError as refused:
        return refused


def test_listing_inside_a_running_event_loop_returns_the_same_bytes(world: World) -> None:
    command, _ = server_command(world.tmp)
    outside = outside_a_loop(command)
    assert isinstance(outside, bytes), outside
    inside = inside_a_loop(command)
    assert isinstance(inside, bytes), f"{type(inside).__name__}: {inside}"
    assert inside == outside


@pytest.mark.parametrize("command", [GONE_COMMAND, NOT_A_SERVER], ids=["gone", "not-a-server"])
def test_inside_a_running_event_loop_a_bad_server_gets_its_own_refusal(command: str) -> None:
    from poisson_tasks.own import OwnToolsError

    outside = outside_a_loop(command)
    assert isinstance(outside, OwnToolsError), outside
    inside = inside_a_loop(command)
    assert isinstance(inside, OwnToolsError), inside
    assert (inside.kind, str(inside)) == (outside.kind, str(outside))


def test_inside_a_running_event_loop_nothing_starts_without_consent(world: World) -> None:
    """Guard: the consent refusal comes before anything starts, in a loop as outside one."""
    from poisson_tasks.own import OwnToolsError

    command, log = server_command(world.tmp)
    refused = inside_a_loop(command, consent=False)
    assert isinstance(refused, OwnToolsError) and refused.kind == "consent", refused
    assert "consent" in str(refused)
    assert not log.exists(), "the server was started without consent"
