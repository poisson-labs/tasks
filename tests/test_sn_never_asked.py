"""Which tools along a declared chain a task can hold.

- **SN1.1**: a chain longer than the deepest level: the tools `depth` never reaches are named as
  never asked for, by `init` and `doctor`, on screen and in `--json`;
- **SN1.2**: at every length of chain, the tools named are exactly those no task calls;
- **SN1.3**: `shape` takes a chain whole, so where the set reaches it, none of the chain is named;
- **SN1.4**: where the set has a chain and does not reach `shape`, that chain counts for nothing;
- **SN1.5**: a set on which no task can be made asks for none of its changes, chain or no chain, and
  `init` says that.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests import nc_support as nc
from tests import o2_support as o2
from tests.fd5_support import World, invoke, strict_json, world
from tests.ty_support import PROG

__all__ = ["world"]

GIVES_AN_ID = {"type": "object", "properties": {"id": {"type": "string"}}}
PLAIN: dict[str, Any] = {"type": "string"}
FIRST = ("w1: note. The tool file gives this as plain text, with nothing to compare, so no task "
         "asks for it and a pass says nothing of it. An id is never empty: say so with "
         "\"minLength\": 1 on it in tools.json, and tasks ask for it")


def _chain(length: int, first: dict[str, Any] | None = None, amount: bool = True) -> bytes:
    """`w1` to `wN`, each a change that takes the id the one before it answers.  All they take is
    plain text, but for `amount` on the last, which is compared, and what `first` gives `w1`."""
    tools = []
    for at in range(1, length + 1):
        takes = {"id": PLAIN} if at > 1 else first or {"note": PLAIN}
        if at == length and amount:
            takes = {**takes, "amount": {"type": "integer"}}
        tools.append({**o2.write_tool(f"w{at}", takes, list(takes)), "outputSchema": GIVES_AN_ID})
    return json.dumps({"tools": tools}).encode("utf-8")


def _made(data: bytes) -> tuple[Any, tuple[Any, ...]]:
    from poisson_tasks import own
    from poisson_tasks.own.generator import Flow

    toolset = own.read_tools(data, name="desk").toolset
    names = [tool.name for tool in toolset.tools]
    return (own.apply_effects(toolset, read=[], write=names),
            tuple(Flow(one, "id", after, "id") for one, after in zip(names, names[1:], strict=False)))


def _called(toolset: Any, flows: tuple[Any, ...]) -> set[str]:
    """Every tool of the set a task on it calls, over every level it reaches.  On `similarity` the
    target has another name, which is none of the set's."""
    return {tool.name for tool in toolset.tools} & {
        tool for arm in o2.every_arm(toolset, flows) for seed in range(1, 9)
        for tool, _ in o2.generator().generate(toolset, arm, seed, flows=flows).reference_calls}


def _named(toolset: Any, flows: tuple[Any, ...]) -> list[str]:
    held = nc.own_compared().never_asked(toolset, flows).key()
    return [one["tool"] for one in held.get("never_asked", [])]


def _argv(length: int, *more: str) -> list[str]:
    words = [word for at in range(1, length + 1) for word in ("--own-write", f"w{at}")]
    words += [word for at in range(1, length) for word in ("--own-flow", f"w{at}.id:w{at + 1}.id")]
    return ["init", *nc.QUIET, "--force", "--own-file", "tools.json", "--own-name", "desk",
            "--recipe", "custom", "--knob", "depth", "--levels", "8", "--tasks-per-level", "1",
            *words, *more]


def test_sn1_1_init_and_doctor_name_the_first_of_nine(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "tools.json").write_bytes(_chain(9))
    for argv in (_argv(9), ["doctor", "--offline"]):
        ran = invoke(argv, prog=PROG, monkeypatch=monkeypatch)
        assert [line for line in ran.lines if "never asked" in line], ran
        assert FIRST in ran.out, ran
        held = strict_json(invoke([*argv, "--json"], prog=PROG, monkeypatch=monkeypatch).out)
        assert held["tools"]["never_asked"] == [
            {"tool": "w1", "why": nc.PLAIN, "arguments": ["note"]}]


@pytest.mark.parametrize("length", [2, 7, 8, 9, 11])
def test_sn1_2_the_ones_named_are_those_no_task_calls(length: int) -> None:
    toolset, flows = _made(_chain(length))
    called = _called(toolset, flows)
    assert len(called) == min(length, 8), "the deepest task calls the last eight"
    assert _named(toolset, flows) == [f"w{at}" for at in range(1, length + 1)
                                      if f"w{at}" not in called]


@pytest.mark.parametrize(("first", "reached", "named"), [
    ({"count": {"type": "integer"}}, True, []),
    ({"sure": {"type": "boolean"}}, False, ["w2"]),
])
def test_sn1_3_and_4_a_chain_counts_whole_only_where_shape_is_reached(
    first: dict[str, Any], reached: bool, named: list[str]
) -> None:
    """Ten in a chain.  The first is compared, so it is asked for by itself; `depth` takes the last
    eight; the second is in a task only where `shape` takes the chain whole, and a chain that
    starts from true or false has no four different runs."""
    toolset, flows = _made(_chain(10, first))
    assert bool(o2.generator().knob_levels(toolset, "shape", flows=flows)) == reached
    assert ("w2" in _called(toolset, flows)) == reached
    assert _named(toolset, flows) == named


def test_sn1_5_with_no_task_to_make_every_change_is_named(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = json.loads(_chain(2, amount=False))
    held["tools"].append(o2.read_tool("get_rate", {"day": {"type": "integer"}}, ["day"]))
    (world.work / "tools.json").write_text(json.dumps(held), encoding="utf-8")
    argv = ["init", *nc.QUIET, "--own-file", "tools.json", "--own-name", "desk", "--own-write",
            "w1", "--own-write", "w2", "--own-read", "get_rate", "--own-flow", "w1.id:w2.id"]
    ran = invoke(argv, prog=PROG, monkeypatch=monkeypatch, check=False)
    assert ran.code == 1, ran
    assert ran.err_lines[-1].startswith(
        "error: no task can be made on desk (tools.json): w1: note · w2: id. The tool file gives "
        "these as plain text"), ran
