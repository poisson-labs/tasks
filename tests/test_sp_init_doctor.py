"""What `init` and `doctor` say to a person who sets up, and what each leads to.

- **SP5**: on your own tools `init` ends on both ways on, `test` first, and `doctor` has a line for
  `test` and one for `run`, each ready or not by itself; what only a run needs does not make it say
  "not ready", and what a test needs does;
- **SP6**: on the built-in tasks, which `test` does not run on, `doctor` keeps its verdict and its
  exit code, and names the commands that work with no key and no extra;
- **SP7**: where the `verifiers` extra is not there, `doctor` says that `run` and
  `export --to verifiers` need it, and not every export;
- **SP9**: a tool that Tasks refused, named as one that reads or writes, is said to be refused, and
  why, by `init`, `doctor`, `run` and `generate`.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import pytest

from tests import nc_support as nc
from tests import o2_support as o2
from tests.fd5_support import (
    NoStdin,
    Ran,
    World,
    invoke,
    next_commands,
    strict_json,
    world,
)

__all__ = ["world"]

PROG = "poisson-tasks"
MADE_UP = "not-a-key"
AGENT = "poisson-tasks test --agent 'python my_agent.py'"


def _call(argv: Sequence[str], monkeypatch: pytest.MonkeyPatch, stdin: Any = None) -> Ran:
    return invoke(list(argv), prog=PROG, monkeypatch=monkeypatch, stdin=stdin or NoStdin())


def _row(out: str, label: str) -> str:
    """The printed line under `label`, without the mark in front of it."""
    found = nc.row(out, label)
    assert found is not None, out
    return found


# ---------------------------------------------------------------------------
# your own agent, or a model
# ---------------------------------------------------------------------------


@pytest.fixture
def own(world: World, monkeypatch: pytest.MonkeyPatch) -> Ran:
    """The accounts-payable tools set up for a model whose key is not set."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    (world.work / "tools.json").write_bytes(nc.PAYDESK.read_bytes())
    made = _call(nc.init_argv("--recipe", "custom", "--knob", "faults", "--levels", "1", tasks=1),
                 monkeypatch)
    assert made.code == 0, made
    return made


def test_sp5_init_ends_on_both_ways_on(own: Ran) -> None:
    assert next_commands(own.out) == [AGENT, "poisson-tasks run"], own


def test_sp5_doctor_is_ready_for_a_test_and_not_for_a_run(
    own: Ran, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = _call(["doctor", "--offline"], monkeypatch)
    assert (ran.code, ran.word) == (0, "ok"), ran
    assert ran.first == ("ok  this environment is ready to test your own agent on tasks.toml, and "
                         "not yet to run a model on it: the key line says why"), ran
    assert _row(ran.out, "agent").startswith("poisson-tasks test runs your own agent"), ran
    assert "not yet: the key" in ran.out, ran
    held = strict_json(_call(["doctor", "--offline", "--json"], monkeypatch).out)
    assert held["ready_to"] == {"test": True, "run": False}
    assert held["ready"] is True and held["verdict"] == "ok"


def test_sp5_what_a_test_needs_still_makes_it_not_ready(
    own: Ran, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "tools.json").write_text("{", encoding="utf-8")
    ran = _call(["doctor", "--offline"], monkeypatch)
    assert (ran.code, ran.word) == (4, "not ready"), ran


def test_sp6_on_the_built_in_tasks_it_names_what_works(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    made = _call(["init", *nc.QUIET], monkeypatch)
    assert made.code == 0 and next_commands(made.out) == ["poisson-tasks run"], made
    ran = _call(["doctor", "--offline"], monkeypatch)
    assert (ran.code, ran.word) == (4, "not ready"), ran
    assert ran.first == ("not ready  this environment cannot run tasks.toml yet: the key line says "
                         "why; generate, verify, serve and holdout work now"), ran
    assert "runs your own agent" not in ran.out, ran
    monkeypatch.setenv("OPENAI_API_KEY", MADE_UP)
    ready = _call(["doctor", "--offline"], monkeypatch)
    assert ("work now" in ready.out) is (ready.code == 4), ready
    monkeypatch.delenv("OPENAI_API_KEY")
    held = strict_json(_call(["doctor", "--offline", "--json"], monkeypatch).out)
    assert held["ready"] is False and "ready_to" not in held


# ---------------------------------------------------------------------------
# what the extra is for
# ---------------------------------------------------------------------------


def test_sp7_only_one_export_needs_verifiers(monkeypatch: pytest.MonkeyPatch) -> None:
    from poisson_tasks.cli import _doctor

    said = _doctor._without_verifiers()
    assert "run and export --to verifiers" in said and "run and export " + "need" not in said, said
    assert said.count("export") == 1, said


# ---------------------------------------------------------------------------
# a tool that was refused
# ---------------------------------------------------------------------------

READ = o2.read_tool("get_order", {"order_id": {"type": "string", "minLength": 1}}, ["order_id"])
WRITE = o2.write_tool("send_refund", {"order_id": {"type": "string", "minLength": 1},
                                      "amount": {"type": "integer"}}, ["order_id", "amount"])
LEDGER = o2.read_tool("get_ledger", {"day": {"type": "string"}}, ["day"])
WHY = "a tool Tasks refused: its argument schema uses oneOf"


def _with_a_refused_tool(world: World) -> None:
    ledger = json.loads(json.dumps(LEDGER))
    schema = next(value for value in ledger.values() if isinstance(value, dict)
                  and "properties" in value)
    schema["oneOf"] = [{"required": ["day"]}]
    (world.work / "tools.json").write_text(json.dumps({"tools": [READ, WRITE, ledger]}),
                                           encoding="utf-8")


OWN = ["init", *nc.QUIET, "--own-file", "tools.json", "--own-read", "get_order", "--own-write",
       "send_refund", "--recipe", "custom", "--knob", "faults", "--levels", "1",
       "--tasks-per-level", "1"]


@pytest.mark.parametrize("flag", ["--own-read", "--own-write"])
def test_sp9_init_says_it_was_refused_and_why(
    flag: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _with_a_refused_tool(world)
    ran = _call([*OWN, flag, "get_ledger"], monkeypatch)
    assert ran.code == 1 and not (world.work / "tasks.toml").exists(), ran
    assert f"tools.json: {flag} names get_ledger, {WHY}" in " ".join(ran.err.split()), ran
    assert "is not a tool of" not in ran.err


def test_sp9_so_does_everything_that_reads_the_settings(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _with_a_refused_tool(world)
    assert _call(OWN, monkeypatch).code == 0
    path = world.work / "tasks.toml"
    text = path.read_text(encoding="utf-8")
    assert 'read = ["get_order"]' in text, text
    path.write_text(text.replace('read = ["get_order"]', 'read = ["get_order", "get_ledger"]'),
                    encoding="utf-8")
    for argv, code in ((["run", "--dry-run", "--offline"], 1), (["generate"], 1),
                       (["doctor", "--offline"], 4)):
        ran = _call(argv, monkeypatch)
        said = " ".join((ran.out + ran.err).split())
        assert ran.code == code and f"[own] read names get_ledger, {WHY}" in said, ran
        assert "is not a tool of" not in said, ran


def test_sp9_a_name_the_file_does_not_have_keeps_its_words(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _with_a_refused_tool(world)
    ran = _call([*OWN, "--own-read", "get_nothing"], monkeypatch)
    assert ran.code == 1 and "'get_nothing' is not a tool of the set" in ran.err, ran
