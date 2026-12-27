"""`generate --print --json` refuses, every help option states its default, and help carries no
colour from argparse, frozen as tests.

`--json` promises one JSON document on stdout; `generate --print` writes one task line per task
there.  Given together they cannot both hold, so the command refuses before it reads anything.

- I4.1: `generate --print --json`, and `--json generate --print`, with other options or none,
  with no settings file and no tokenizer file, exit 2 with stdout empty and one `error:` line on
  stderr naming both options;
- I4.2: `generate --print` without `--json` prints 0.4.4's lines (`tests/test_cm_frozen.py`, G2.2);
- I4.3: `generate --json` without `--print` prints one document, `poisson-tasks.generate/1`;
- I4.4: `generate --show --json` prints one document, `poisson-tasks.generate/1`, as it does today;
- I4.5: an I4.1 call writes nothing: the working folder and the home folder are as they were;
- I5.1: every option of every command, but `--help` and `--version`, states its default in its
  help: `(default: …)` or `no default`;
- I5.4: every example command in `docs/commands.md` at 0.4.4 parses to the namespace it parsed
  to then (`tests/fixtures/cm/parsed-examples.json`, made at v0.4.4): no option's name, default
  or behaviour changes;
- I7.6 (unit): every parser `build_parser` makes, the top one and each command's, takes
  `color=False` where `argparse.ArgumentParser` takes the keyword (Python 3.14 and later), so
  help and usage carry no escape sequence on a terminal; on a Python whose `ArgumentParser` does
  not take it, the keyword is not passed and the parsers build.  A Python 3.14 `ArgumentParser`
  is stood in for here by one that takes `color` (default on, as 3.14's) while
  `sys.version_info` reads 3.14.  The real 3.14 check runs in `release.yml`'s `python-3-14` job.

I5.2 and I5.3 are held by `tests/test_fd5_help.py` and by
`tests/test_fd6_docs.py::test_commands_md_holds_each_commands_help_as_it_is_printed`, rerun.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
from pathlib import Path
from typing import Any

import pytest

from tests.cm_support import python_314
from tests.fd5_support import (
    World,
    bare_package,
    config,
    error_lines,
    fresh,
    invoke,
    prog,
    strict_json,
    tree,
    world,
)

__all__ = ["bare_package", "prog", "world"]

FIXTURES = Path(__file__).with_name("fixtures") / "cm"
GENERATE_SCHEMA = "poisson-tasks.generate/1"


# ---------------------------------------------------------------------------
# I4.1, I4.5: --print with --json refuses
# ---------------------------------------------------------------------------

BOTH = {
    "after-the-verb": ["generate", "--print", "--json"],
    "before-the-verb": ["--json", "generate", "--print"],
    "json-first": ["generate", "--json", "--print"],
    "with-an-arm": ["generate", "--arm", "depth:d1", "--tasks-per-level", "2", "--print",
                    "--json"],
    "with-a-knob": ["--json", "generate", "--knob", "depth", "--levels", "1,3", "--print"],
    "with-out": ["generate", "--print", "--out", "elsewhere", "--json"],
}


def _held_to_the_refusal(ran: Any) -> None:
    assert ran.code == 2, ran
    assert ran.out == "", ran
    errors = error_lines(ran)
    assert len(errors) == 1, ran
    assert "--print" in errors[0] and "--json" in errors[0], errors
    assert "Traceback" not in ran.err, ran


@pytest.mark.parametrize("name", list(BOTH))
def test_cm_i4_1_print_with_json_exits_2_with_no_settings_and_no_tokenizer(
    name: str, prog: str, world: World, bare_package: Path,
) -> None:
    before = tree(world.work), tree(world.home)
    ran = fresh(BOTH[name], prog=prog, world=world, package_root=bare_package,
                job={"package_must_be": str(bare_package)})
    _held_to_the_refusal(ran)
    assert (tree(world.work), tree(world.home)) == before


@pytest.mark.parametrize("name", list(BOTH))
def test_cm_i4_1_print_with_json_exits_2_with_a_settings_file_and_the_tokenizer(
    name: str, prog: str, world: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    made = config().config_from_init_args(["--tasks-per-level", "1"])
    (world.work / "tasks.toml").write_text(config().dump_config(made), encoding="utf-8")
    before = tree(world.work), tree(world.home)
    ran = invoke(BOTH[name], prog=prog, monkeypatch=monkeypatch, check=False)
    _held_to_the_refusal(ran)
    assert (tree(world.work), tree(world.home)) == before


# ---------------------------------------------------------------------------
# I4.3, I4.4: one document
# ---------------------------------------------------------------------------


def test_cm_i4_3_generate_json_without_print_prints_one_document(
    prog: str, world: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Holds today and guards it."""
    ran = invoke(["generate", "--arm", "depth:d1", "--tasks-per-level", "2", "--json"],
                 prog=prog, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    document = strict_json(ran.out)
    assert isinstance(document, dict) and document["schema"] == GENERATE_SCHEMA, ran.out
    assert document["verdict"] == "ok", document
    assert (world.work / "tasks" / "depth-d1.jsonl").is_file()


def test_cm_i4_4_generate_show_json_prints_one_document(
    prog: str, world: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Holds today and guards it: `--show` under `--json` is one document, not a refusal."""
    for argv in (["generate", "--arm", "depth:d3", "--show", "--task", "2", "--json"],
                 ["--json", "generate", "--arm", "depth:d3", "--show"]):
        ran = invoke(argv, prog=prog, monkeypatch=monkeypatch)
        assert ran.code == 0, ran
        document = strict_json(ran.out)
        assert isinstance(document, dict) and document["schema"] == GENERATE_SCHEMA, ran.out
        assert document["verdict"] == "ok", document
    assert sorted(p.name for p in world.work.iterdir()) == []


# ---------------------------------------------------------------------------
# I5.1: every option states its default
# ---------------------------------------------------------------------------

STATES_A_DEFAULT = re.compile(r"\(default: [^)]+\)|no default")


def _options(parser: argparse.ArgumentParser, verb: str) -> list[tuple[str, str, str]]:
    found = []
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, sub in action.choices.items():
                found += _options(sub, name)
            continue
        if isinstance(action, argparse._HelpAction) or "--version" in action.option_strings:
            continue
        label = "/".join(action.option_strings) or action.dest
        found.append((verb, label, action.help or ""))
    return found


def test_cm_i5_1_every_option_of_every_command_states_its_default() -> None:
    from poisson_tasks.cli._parser import build_parser

    options = _options(build_parser("poisson-tasks"), "poisson-tasks")
    assert len(options) > 100, len(options)
    silent = [f"{verb} {label}" for verb, label, text in options
              if not STATES_A_DEFAULT.search(text)]
    assert silent == [], f"{len(silent)} options state no default: {silent}"


# ---------------------------------------------------------------------------
# I5.4: the documented commands parse as they did
# ---------------------------------------------------------------------------


def _parsed(command: str) -> dict[str, Any]:
    from poisson_tasks.cli._parser import build_parser

    namespace = build_parser("poisson-tasks").parse_args(shlex.split(command)[1:])
    values = {key: (value if isinstance(value, (str, int, float, bool, type(None), list))
                    else repr(value)) for key, value in sorted(vars(namespace).items())}
    loaded: dict[str, Any] = json.loads(json.dumps(values))
    return loaded


def test_cm_i5_4_every_documented_command_parses_as_it_did() -> None:
    """Retrofitted for 0.6.0: the three `verify` commands also parse `reply`, which is None, and the
    seven `init` commands `dial`, which is None.  Then the two `export` commands parse what
    `--to prove` takes, none of it given."""
    released = json.loads((FIXTURES / "parsed-examples.json").read_text(encoding="utf-8"))
    assert len(released) == 31
    moved = {command: _parsed(command) for command in released
             if _parsed(command) != released[command]}
    assert moved == {}, sorted(moved)


# ---------------------------------------------------------------------------
# I7.6: no colour from argparse
# ---------------------------------------------------------------------------


def _parsers(parser: argparse.ArgumentParser) -> list[argparse.ArgumentParser]:
    found = [parser]
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for sub in action.choices.values():
                found += _parsers(sub)
    return found


def test_cm_i7_6_where_argparse_takes_no_colour_keyword_the_parsers_build_without_it() -> None:
    """On this Python's own `ArgumentParser`: every parser builds, and none has colour on."""
    from poisson_tasks.cli._parser import build_parser

    parsers = _parsers(build_parser("poisson-tasks"))
    assert len(parsers) == 11, len(parsers)
    assert [p.prog for p in parsers if getattr(p, "color", False) is not False] == []


def test_cm_i7_6_where_argparse_takes_colour_every_parser_has_it_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An `ArgumentParser` that takes `color`, on by default, as Python 3.14's does."""
    from poisson_tasks.cli._parser import build_parser

    original = argparse.ArgumentParser.__init__

    def init(self: argparse.ArgumentParser, *args: Any, color: bool = True, **kwargs: Any) -> None:
        original(self, *args, **kwargs)
        self.color = color  # type: ignore[attr-defined]

    monkeypatch.setattr(argparse.ArgumentParser, "__init__", init)
    with python_314(monkeypatch):
        parsers = _parsers(build_parser("poisson-tasks"))
    assert len(parsers) == 11, len(parsers)
    coloured = [p.prog for p in parsers if getattr(p, "color", None) is not False]
    assert coloured == [], f"colour is on for {coloured}"
