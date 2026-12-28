"""Which arguments a task's verdict does not compare, frozen as tests.

- **NC1.1**: for one argument of each kind, the list says what the judge does: it names the argument
  exactly where a wrong value passes, and why;
- **NC1.2**: on every dial and level the fixture sets, the payments set and `paydesk.json` reach,
  with and without a flow, the list of each task is what the judge lets pass;
- **NC1.3**: the judge's own comparison decides: with it made to hold every value the list is empty,
  and with it made to hold none every argument is named;
- **NC1.4**: a value a declared flow carries is named on both ends of the flow;
- **NC1.5**: several tasks make one list: required arguments first, then the file's order, each
  named once under the tool's own name, also on tasks that show the tool under another;
- **NC1.6**: the payments set and the acme sample have nothing to name; a flow that starts from a
  search in the acme sample has the words searched for, which the judge does not hold;
- **NC1.7**: the hashes stand, and no file they cover imports the module.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

import pytest

from tests import nc_support as nc
from tests import o2_support as o2
from tests import pb_support as pb
from tests.ts_support import HASHES


def _sets() -> dict[str, tuple[Any, tuple[Any, ...]]]:
    from poisson_tasks import own

    flow = (o2.generator().Flow("get_invoice", "id", "send_payout", "invoice_id"),)
    return {
        **{label: (made, o2.flows_for(label)) for label, made in o2.fixture_sets().items()},
        "paydesk": (nc.paydesk(), ()),
        "paydesk, a flow": (nc.paydesk(), flow),
        "paydesk, ids never empty, a flow": (nc.paydesk(nc.with_min_length(*nc.IDS)), flow),
        "payments": (own.read_tools((pb.SET / "tools.json").read_bytes(), name="pay").toolset, ()),
        "forty": (own.read_tools(nc.forty(), name="desk").toolset, ()),
        "a pattern": (own.read_tools(nc.one_argument(
            {"type": "string", "pattern": "^INV-[0-9]{4}$"}), name="pay").toolset, ()),
    }


SETS = ("acme-mcp", "acme-openai", "acme-openapi-3.0", "acme-openapi-3.1", "petstore",
        "everything", "paydesk", "paydesk, a flow", "paydesk, ids never empty, a flow",
        "payments", "forty", "a pattern")


def _tasks(label: str, seeds: tuple[int, ...] = (1, 2, 3)) -> list[Any]:
    toolset, flows = _sets()[label]
    return [o2.generator().generate(toolset, arm, seed, flows=flows)
            for arm in o2.every_arm(toolset, flows) for seed in seeds]


@pytest.mark.parametrize("kind", list(nc.KINDS))
def test_nc1_1_each_kind_of_argument_is_named_where_a_wrong_value_passes(kind: str) -> None:
    from poisson_tasks import own

    schema, why = nc.KINDS[kind]
    toolset = own.read_tools(nc.one_argument(schema), name="pay").toolset
    for seed in range(1, 6):
        bundle = o2.make(toolset, "faults", 0, seed)
        assert nc.by_judge(bundle) == (set() if why is None else {("pay", "value")})
        assert nc.listed([bundle]) == ([] if why is None else [("pay", "value", why)])


@pytest.mark.parametrize("label", SETS)
def test_nc1_2_the_list_of_each_task_is_what_the_judge_lets_pass(label: str) -> None:
    tasks = _tasks(label)
    assert tasks
    for bundle in tasks:
        held = nc.listed([bundle])
        assert {(tool, name) for tool, name, _why in held} == nc.by_judge(bundle), bundle.arm_id


def test_nc1_3_the_judges_own_comparison_decides(monkeypatch: pytest.MonkeyPatch) -> None:
    bundle = o2.make(nc.paydesk(), "faults", 0, 1)
    arguments = set(dict(bundle.reference_calls[0][1]))
    assert 0 < len(nc.listed([bundle])) < len(arguments)
    monkeypatch.setattr(o2.simulator(), "_matches", lambda *_args: False)
    assert nc.listed([bundle]) == []
    monkeypatch.setattr(o2.simulator(), "_matches", lambda *_args: True)
    assert {name for _tool, name, _why in nc.listed([bundle])} == arguments


def test_nc1_4_a_value_a_flow_carries_is_named_on_both_ends() -> None:
    toolset, flows = _sets()["paydesk, a flow"]
    chained = o2.make(toolset, "depth", 2, 1, flows=flows)
    assert [name for name, _ in chained.reference_calls] == ["get_invoice", "send_payout"]
    assert nc.listed([chained], toolset) == [
        ("get_invoice", "invoice_id", nc.PLAIN), ("send_payout", "invoice_id", nc.PLAIN),
        ("send_payout", "memo", nc.PLAIN)]


def test_nc1_5_several_tasks_make_one_list_in_one_order() -> None:
    tasks = _tasks("paydesk")
    in_order = [
        ("send_payout", "invoice_id", nc.PLAIN), ("add_audit_note", "invoice_id", nc.PLAIN),
        ("add_audit_note", "note", nc.PLAIN), ("send_payout", "memo", nc.PLAIN)]
    held = [one for one in nc.listed(tasks, nc.paydesk()) if one[0] in nc.WRITES]
    assert held == in_order
    assert any(bundle.target != bundle.target_tool for bundle in tasks), (
        "no task shows its tool under another name")
    assert nc.listed([]) == []


@pytest.mark.parametrize("label", ["payments", "acme-mcp", "acme-openapi-3.1"])
def test_nc1_6_a_set_whose_values_are_all_compared_has_nothing_to_name(label: str) -> None:
    toolset, _flows = _sets()[label]
    tasks = [o2.make(toolset, arm.knob, arm.level, seed)
             for arm in o2.every_arm(toolset) for seed in (1, 2, 3)]
    assert tasks and nc.listed(tasks) == []


def test_nc1_6_the_words_a_flow_starts_from_are_named() -> None:
    assert nc.listed(_tasks("acme-mcp")) == [("search_orders", "query", nc.PLAIN)]


def test_nc1_7_the_hashes_stand_and_no_hashed_file_imports_the_module() -> None:
    from poisson_tasks import arms, tasks

    nc.own_compared()
    built_in = tasks.generate(arms.arm_from_id("depth:d1"), 404)
    assert built_in.generator_hash == HASHES["builtin_generator_hash"]
    assert built_in.engine_hash == HASHES["engine_hash"]
    assert o2.generator().generator_hash() == HASHES["own_generator_hash"]
    for name in o2.generator().HASHED_MODULES:
        source = Path(str(importlib.import_module(name).__file__)).read_text(encoding="utf-8")
        assert "own_compared" not in source, name
