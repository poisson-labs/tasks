"""What `init` and `doctor` say to a person who sets up, and what each leads to.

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
    world,
)

__all__ = ["world"]

PROG = "poisson-tasks"


def _call(argv: Sequence[str], monkeypatch: pytest.MonkeyPatch, stdin: Any = None) -> Ran:
    return invoke(list(argv), prog=PROG, monkeypatch=monkeypatch, stdin=stdin or NoStdin())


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
