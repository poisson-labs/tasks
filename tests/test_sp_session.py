"""What the guided session draws and where it leads.

- **SP10**: a card's section shows every figure of its tables whole at 80, 110 and 160 columns, in
  the plain look and the pretty one: where the columns do not fit, the table goes on below itself;
- **SP11**: the first step fetches the tokenizer file and then sets up by itself, so the check it
  prints does not say to run `init`; typed by a person, the check says it still;
- **SP11**: the question for a price names the page of a provider that Tasks knows, and of no other.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import re
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import Answers, World, invoke, next_commands, world

__all__ = ["world"]

PROG = "poisson-tasks"
REPO = Path(__file__).resolve().parents[1]
CARDS = sorted((REPO / "tests" / "fixtures").glob("**/card/card.md"))
"""A card of a run on the built-in tasks, one on a tool file, and one an earlier release wrote."""


def _sections(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    parts = re.split(r"(?m)^## (.+)$", text)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def _tables(body: str) -> list[list[list[str]]]:
    """Every table of a section as its cells, read here and not by the code under test."""
    found: list[list[list[str]]] = []
    for block in re.findall(r"(?m)(?:^\|.*\n?)+", body):
        rows = [[re.sub(r"[`*]", "", cell).strip() for cell in line.strip().strip("|").split("|")]
                for line in block.splitlines()]
        if len(rows) > 1 and all(set(cell) <= set("-:") for cell in rows[1]):
            found.append([rows[0], *rows[2:]])
    return found


def _session(words: tuple[str, ...] = ("--plain",)) -> Any:
    from poisson_tasks.cli import _session as module

    return module.Session(PROG, argparse.Namespace(config=None, debug=False), list(words))


def _drawn(body: str, width: int, pretty: bool) -> str:
    """What `more` puts on the screen for a section, `width` columns wide."""
    from rich.console import Console

    session = _session()
    session.width = lambda: width
    session.height = lambda: 10_000  # no pager
    session.pretty = pretty
    session._console = Console(file=io.StringIO(), width=min(width, 104))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        session.draw("Levels", body)
    return out.getvalue()


@pytest.mark.parametrize("pretty", [False, True], ids=["plain", "pretty"])
@pytest.mark.parametrize("width", [80, 110, 160])
@pytest.mark.parametrize("card", CARDS, ids=lambda path: str(path.relative_to(REPO)))
def test_sp10_every_figure_of_every_table_is_whole(
    card: Path, width: int, pretty: bool, world: World
) -> None:
    seen = 0
    for title, body in _sections(card).items():
        tables = [table for table in _tables(body) if len(table) > 1]
        if not tables:
            continue
        text = _drawn(body, width, pretty)
        assert "…" not in text or "…" in body, f"{title}\n{text}"
        for header, *rows in tables:
            for row in rows:
                lines = [line for line in text.splitlines() if line.strip().startswith(row[0])]
                for cell in row:
                    assert any(cell in line for line in lines), f"{title}: {cell!r}\n{text}"
                    seen += 1
            for word in " ".join(header).split():
                assert word in text, f"{title}: {word!r}\n{text}"
        assert max(map(len, text.splitlines())) <= width, f"{title}\n{text}"
    assert seen > 20, seen


def test_sp11_the_first_steps_check_does_not_lead_to_what_comes_next(
    world: World
) -> None:
    def shown(**more: Any) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            _session().act(["doctor", "--offline"], then=False, **more)
        return out.getvalue()

    assert next_commands(shown()) == ["poisson-tasks init"]
    without = shown(without="init")
    assert next_commands(without) == [] and "this environment is ready" in without, without
    source = (REPO / "src" / "poisson_tasks" / "cli" / "_session.py").read_text(encoding="utf-8")
    assert 'self.act(["doctor", "--fix"], then=False, without="init")' in source


PAGES = {"openai": "https://developers.openai.com/api/docs/pricing",
         "anthropic": "https://platform.claude.com/docs/en/about-claude/pricing",
         "openai-compatible": None}


@pytest.mark.parametrize("provider", list(PAGES))
def test_sp11_the_price_question_names_the_page(
    provider: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    where = (["--base-url", "http://127.0.0.1:9/v1", "--api-key-env", "DESK_API_KEY"]
             if provider == "openai-compatible" else [])
    ran = invoke(["init", "--no-check-key", "--no-fetch", "--provider", provider, "--model",
                  "desk-1", *where], prog=PROG, monkeypatch=monkeypatch, stdin=Answers())
    assert ran.code == 0 and "from your provider's price page" in ran.err, ran
    page = PAGES[provider]
    assert re.findall(r"https://\S+pricing\S*", ran.err) == ([page] if page else []), ran


def test_sp11_a_provider_at_another_address_has_no_page(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The preset at an address of its own is another service, with prices of its own."""
    ran = invoke(["init", "--no-check-key", "--no-fetch", "--provider", "openai", "--model",
                  "desk-1", "--base-url", "http://127.0.0.1:9/v1"], prog=PROG,
                 monkeypatch=monkeypatch, stdin=Answers())
    assert ran.code == 0 and "pricing" not in ran.err, ran
