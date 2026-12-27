"""Two runs whose sampling settings differ: what needs no run folder.

- **CS.11** a page of cards says they were measured the same way only when nothing is named as
  different, whether they are two runs or a run and a published card.
- **CS.12** the two settings files `docs/config.md` writes, one for OpenAI and one for Anthropic,
  give plans that differ in the model and the sampling settings alone, so their runs compare.
- **CS.13** `docs/commands.md` gives the answer after every one that refuses, with the key
  `--json` has, and `docs/config.md` and `docs/reading-a-card.md` say what a shift then is.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path
from typing import Any

from tests.cs_support import SENT, UNSENT
from tests.fd5_support import World, calibration, config, world, write_config
from tests.test_fd4_compare import synthetic

__all__ = ["world"]

REPO = Path(__file__).resolve().parents[1]


def page_of(name: str) -> str:
    return (REPO / "docs" / name).read_text(encoding="utf-8")


def decoding_section() -> str:
    page = page_of("config.md")
    return page[page.index("### `[decoding]`"):page.index("### `[limits]`")]


def test_cs_11_cards_with_a_named_difference_are_not_said_to_be_measured_the_same_way() -> None:
    cards = {"one": synthetic("model-a", (2, 2, 2, 2), ("depth:d3",)),
             "two": synthetic("model-b", (3, 3, 3, 3), ("depth:d3",))}
    side_by_side = calibration().render_side_by_side
    same, named = side_by_side(cards), side_by_side(cards, differences=["the caps differ"])
    assert "\n2 cards measured the same way: generator " in same
    assert "\n2 cards of the same tasks: generator " in named
    assert "2 cards measured the same way" not in named and "- the caps differ\n" in named


def init_commands() -> list[list[str]]:
    """The `init` commands of the section, as words."""
    return [shlex.split(line) for line in decoding_section().splitlines()
            if line.startswith("poisson-tasks init ")]


def test_cs_12_the_pages_two_files_differ_in_the_model_and_its_settings_alone(
    world: World,
) -> None:
    commands = init_commands()
    assert len(commands) == 2, commands
    plans: list[Any] = []
    for words in commands:
        flags = [word for word in words[2:] if word not in ("--yes", "--no-check-key")]
        at = flags.index("--config")
        made = write_config(world.work / flags[at + 1], flags[:at] + flags[at + 2:])
        plans.append(config().resolve_plan(made))
    openai, claude = plans
    assert (openai.model.provider, claude.model.provider) == ("openai", "anthropic")
    assert (dict(openai.decoding), dict(claude.decoding)) == (SENT, UNSENT)
    for name in ("preset", "arms", "seeds", "attempts", "max_model_calls"):
        assert getattr(openai, name) == getattr(claude, name), name


def test_cs_13_the_commands_page_gives_the_answer_after_every_refusal() -> None:
    page = page_of("commands.md")
    start = page.index("`--compare OTHER_RUN` puts this run's card")
    part = page[start:page.index("<!-- docs-check", start)]
    answers = re.findall(r"^(\d+)\. (.*)$", part, re.M)
    assert [int(number) for number, _ in answers] == list(range(1, len(answers) + 1))
    found = [index for index, (_, text) in enumerate(answers) if "the sampling settings differ" in
             text]
    assert len(found) == 1, answers
    (at,) = found
    assert "`ok`" in answers[at][1] and "together" in answers[at][1]
    assert all("`different`" in text for _, text in answers[:at])
    assert at == len(answers) - 2 and "the same way" in answers[-1][1]
    assert "`differences`" in part


def test_cs_13_the_other_two_pages_say_what_a_shift_is() -> None:
    section = " ".join(decoding_section().split())
    assert "poisson-tasks card " in section and " --compare runs/" in section
    assert "the model and its settings together" in section
    line = next(line for line in page_of("reading-a-card.md").splitlines()
                if line.startswith("`card --compare OTHER_RUN`"))
    assert "sampling settings" in line and "together" in line
