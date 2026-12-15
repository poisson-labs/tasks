"""A price you give `init` is written into `tasks.toml` as you typed it.

The shared command-line rules (rule 10 of `docs/cli-look.md`) print a rate a person declared as
they wrote it.  `init` saved the three figures of `--price`, and of the price question, as
numbers in their shortest form, so `0.050` was saved as `0.05` and `0.00001` as `1e-05`.

- **TP.1** `init --price` writes the three figures as typed, and the file reads back as the same
  numbers.
- **TP.2** so does the price question.
- **TP.3** the guided session's `settings` view then prints them as typed.
- **TP.4** `doctor --show-command` prints the figures as the file writes them, and that command
  writes the same file again, byte for byte.
- **TP.5** a figure TOML has no such spelling for (`.5`, `5.`, `1_0`) is written as the number it
  is, so the file can always be read.
- **TP.6** the figures are numbers everywhere else: two configs whose prices are the same numbers
  are equal, have one plan hash, and print the same JSON.
"""

from __future__ import annotations

import dataclasses
import json
import re
import tomllib

import pytest

from tests.fd5_support import (
    Answers,
    World,
    config,
    invoke,
    printed_command,
    prog,
    strip_prog,
    world,
)
from tests.fd9_support import Keys, in_session

__all__ = ["prog", "world"]

NAMES = ("input", "cached_input", "output")
TYPED = {
    "trailing zeros and a small rate": ("0.050", "0.00001", "0.40"),
    "whole numbers": ("2", "1", "8"),
    "an exponent": ("1.25e-1", "1.25E-2", "1e0"),
}
BASE = ["--model", "gpt-made-up", "--tasks-per-level", "1"]
QUIET = ["--yes", "--no-fetch", "--no-check-key"]


def price_flags(figures: tuple[str, ...]) -> list[str]:
    return ["--price", ",".join(figures), "--price-read-on", "2026-12-01"]


def written(text: str) -> tuple[str, ...]:
    """The three figures as `text`, a settings file, writes them."""
    found = []
    for name in NAMES:
        lines = re.findall(rf"(?m)^{name} = (.*)$", text)
        assert len(lines) == 1, (name, text)
        found.append(lines[0])
    return tuple(found)


def numbers(text: str) -> tuple[float, ...]:
    price = tomllib.loads(text)["model"]["price"]
    return tuple(float(price[name]) for name in NAMES)


@pytest.mark.parametrize("way", list(TYPED))
def test_tp_1_init_writes_the_price_flag_as_typed(
    way: str, prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    figures = TYPED[way]
    ran = invoke(["init", *QUIET, *BASE, *price_flags(figures)], prog=prog,
                 monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    text = (world.work / "tasks.toml").read_text(encoding="utf-8")
    assert written(text) == figures
    assert numbers(text) == tuple(float(figure) for figure in figures)


def test_tp_2_init_writes_the_price_questions_answer_as_typed(
    prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = invoke(["init", "--no-check-key"], prog=prog, monkeypatch=monkeypatch,
                 stdin=Answers(["", "1", "gpt-made-up", "", "0.050, 0.00001, 0.40"]))
    assert ran.code == 0, ran
    text = (world.work / "tasks.toml").read_text(encoding="utf-8")
    assert written(text) == ("0.050", "0.00001", "0.40")


@pytest.mark.parametrize("way", list(TYPED))
def test_tp_3_the_settings_view_prints_the_price_as_typed(
    way: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    figures = TYPED[way]
    made = config().config_from_init_args([*BASE, *price_flags(figures)])
    (world.work / "tasks.toml").write_text(config().dump_config(made), encoding="utf-8")
    session = in_session(Keys(["settings", "quit"]), monkeypatch)
    shown = " ".join(session.out.split())
    assert (f"price ${figures[0]} input, ${figures[1]} cached input, ${figures[2]} output per "
            "million tokens, read 2026-12-01") in shown, session


@pytest.mark.parametrize("way", list(TYPED))
def test_tp_4_the_printed_command_writes_the_same_file_again(
    way: str, prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    figures = TYPED[way]
    made = config().config_from_init_args([*BASE, *price_flags(figures)])
    first = config().dump_config(made)
    (world.work / "tasks.toml").write_text(first, encoding="utf-8")
    shown = invoke(["doctor", "--show-command"], prog=prog, monkeypatch=monkeypatch)
    command = printed_command(shown.out, prog, "init")
    assert command is not None, shown
    assert command[command.index("--price") + 1] == ",".join(figures), command
    (world.work / "again").mkdir()
    monkeypatch.chdir(world.work / "again")
    again = invoke([*strip_prog(command, prog), "--no-fetch", "--no-check-key"], prog=prog,
                   monkeypatch=monkeypatch)
    assert again.code == 0, again
    assert (world.work / "again" / "tasks.toml").read_text(encoding="utf-8") == first


def test_tp_5_a_figure_toml_cannot_spell_is_written_as_the_number_it_is() -> None:
    made = config().config_from_init_args([*BASE, *price_flags((".5", "5.", "1_0"))])
    text = config().dump_config(made)
    assert numbers(text) == (0.5, 5.0, 10.0)
    assert config().loads_config(text) == made


def test_tp_6_the_figures_are_the_same_numbers_everywhere_else() -> None:
    typed = config().config_from_init_args([*BASE, *price_flags(("0.050", "0.00001", "2"))])
    short = config().config_from_init_args([*BASE, *price_flags(("0.05", "1e-05", "2.0"))])
    assert typed == short and hash(typed.model.price) == hash(short.model.price)
    plans = [config().resolve_plan(made) for made in (typed, short)]
    assert config().plan_hash(plans[0]) == config().plan_hash(plans[1])
    shown = [json.dumps(dataclasses.asdict(made.model)) for made in (typed, short)]
    assert shown[0] == shown[1]
    assert repr(typed.model.price) == repr(short.model.price)
