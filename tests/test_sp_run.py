"""What `run` says before it sends anything, and what its progress line does while it waits.

- **SP1**: `--spend-cap` where the settings hold no price is refused before a key is read or a
  request sent, and the line names the two ways on; with a price, or with `--token-cap`, it is not;
- **SP2**: a key the provider refuses, a model it does not have and an endpoint out of reach show
  the plan and its cost first, as a key that is not set does, with the words and the exit code they
  had, and `--json` has the plan's figures.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from tests.fd2_fakes import FakeServer
from tests.fd5_support import NoStdin, Ran, World, invoke, strict_json, world

__all__ = ["world"]

PROG = "poisson-tasks"
VARIABLE = "STANDIN_API_KEY"
MADE_UP = "not-a-key"
PRICE = ("--price", "1,0.1,6", "--price-read-on", "2026-12-01")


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


# ---------------------------------------------------------------------------
# a key, a model or an endpoint that will not do
# ---------------------------------------------------------------------------

LIST = "/v1/models"


def _refuses(server: FakeServer) -> tuple[str, str]:
    server.route(LIST, 401, {"error": {"code": "invalid_api_key", "message": "no"}})
    return "refused", "invalid_api_key"


def _has_no_such_model(server: FakeServer) -> tuple[str, str]:
    server.route(LIST, 200, {"data": [{"id": "another"}]})
    return "model missing", "has no model named desk-1"


def _is_gone(server: FakeServer) -> tuple[str, str]:
    server.close()
    return "unreachable", "cannot reach"


@pytest.mark.parametrize("more", [[], ["--yes"], ["--dry-run"], ["--spend-cap", "0.50"]],
                         ids=lambda more: " ".join(more) or "run")
@pytest.mark.parametrize("answers", [_refuses, _has_no_such_model, _is_gone],
                         ids=lambda one: one.__name__.strip("_"))
def test_sp2_the_plan_and_its_cost_come_first(
    answers: Any, more: list[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = FakeServer()
    _set_up(server, monkeypatch, *PRICE)
    status, why = answers(server)
    before = sorted(path.name for path in world.work.iterdir())
    ran = _call(["run", *more], monkeypatch)
    if answers is not _is_gone:
        server.close()
    assert ran.code == 1 and ran.word == "plan", ran
    (line,) = ran.err_lines
    assert line.startswith("error: ") and why in line and line.endswith("; nothing was spent"), ran
    asked = [word for word in more if word not in ("--dry-run", "--yes")]
    offline = _call(["run", "--dry-run", "--offline", *asked], monkeypatch)
    assert "expected" in ran.out and ran.out == offline.out.replace(
        "not checked (--offline)", status), ran
    assert [request.path for request in server.requests] == [LIST] * (answers is not _is_gone)
    assert sorted(path.name for path in world.work.iterdir()) == before


def test_sp2_the_document_has_the_plans_figures(
    server: FakeServer, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _set_up(server, monkeypatch, *PRICE)
    _refuses(server)
    ran = _call(["run", "--yes", "--json"], monkeypatch)
    held = strict_json(ran.out)
    assert (ran.code, held["verdict"]) == (1, "refused"), ran
    assert "invalid_api_key" in held["sentence"]
    plan = strict_json(_call(["run", "--dry-run", "--offline", "--json"], monkeypatch).out)
    for key in ("episodes", "left", "model", "estimate", "cap"):
        assert held[key] == plan[key], key
