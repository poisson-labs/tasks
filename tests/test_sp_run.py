"""What `run` says before it sends anything, and what its progress line does while it waits.

- **SP1**: `--spend-cap` where the settings hold no price is refused before a key is read or a
  request sent, and the line names the two ways on; with a price, or with `--token-cap`, it is not.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from tests.fd2_fakes import FakeServer
from tests.fd5_support import NoStdin, Ran, World, invoke, world

__all__ = ["world"]

PROG = "poisson-tasks"
VARIABLE = "STANDIN_API_KEY"
MADE_UP = "not-a-key"


@pytest.fixture
def server() -> Iterator[FakeServer]:
    made = FakeServer()
    yield made
    made.close()


def _call(argv: list[str], monkeypatch: pytest.MonkeyPatch) -> Ran:
    return invoke(argv, prog=PROG, monkeypatch=monkeypatch, stdin=NoStdin())


def _set_up(server: FakeServer, monkeypatch: pytest.MonkeyPatch, *more: str) -> None:
    made = _call(["init", "--yes", "--no-check-key", "--provider", "openai-compatible",
                  "--base-url", f"{server.url}/v1", "--api-key-env", VARIABLE, "--model", "desk-1",
                  "--recipe", "custom", "--knob", "depth", "--levels", "1", "--tasks-per-level",
                  "2", *more], monkeypatch)
    assert made.code == 0, made
    monkeypatch.setenv(VARIABLE, MADE_UP)


# ---------------------------------------------------------------------------
# a cap in dollars with no price
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("more", [[], ["--dry-run"], ["--yes"], ["--offline", "--dry-run"],
                                  ["--token-cap", "9000"]], ids=" ".join)
def test_sp1_a_cap_in_dollars_needs_a_price(
    more: list[str], server: FakeServer, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_up(server, monkeypatch, "--no-price")
    before = sorted(path.name for path in world.work.iterdir())
    ran = _call(["run", "--spend-cap", "0.50", *more], monkeypatch)
    assert (ran.code, ran.out) == (1, ""), ran
    (line,) = ran.err_lines
    assert line == ("error: --spend-cap is given, and tasks.toml has no price for desk-1, so "
                    "dollars cannot be counted; add its price under [model.price], or cap the run "
                    "with --token-cap")
    assert server.requests == [] and ran.connections == []
    assert sorted(path.name for path in world.work.iterdir()) == before


def test_sp1_either_way_on_is_taken(
    server: FakeServer, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_up(server, monkeypatch, "--no-price")
    ran = _call(["run", "--dry-run", "--offline", "--token-cap", "9000"], monkeypatch)
    assert ran.code == 0 and "9,000 tokens" in ran.out, ran
    path = world.work / "tasks.toml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text + "\n[model.price]\ninput = 1.0\ncached_input = 0.1\noutput = 6.0\n"
                    'read_on = 2026-12-01\n', encoding="utf-8")
    ran = _call(["run", "--dry-run", "--offline", "--spend-cap", "0.50"], monkeypatch)
    assert ran.code == 0 and "$0.50" in ran.out, ran
