"""What the guided session draws and where it leads.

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


def _session(words: tuple[str, ...] = ("--plain",)) -> Any:
    from poisson_tasks.cli import _session as module

    return module.Session(PROG, argparse.Namespace(config=None, debug=False), list(words))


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
