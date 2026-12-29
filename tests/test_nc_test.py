"""What `poisson-tasks test` says of the values it did not compare, frozen as tests.

- **NC5.1**: an agent that pays somebody else's invoice still passes, exit 0, and the line that says
  so counts the arguments not compared; the row under it names them and what makes them compared;
- **NC5.2**: `report.json` and `--json` hold the list as `not_compared`; the JUnit file has it as a
  property, and each suite says in one line which of its own tasks' values were not compared;
- **NC5.3**: the same on the tasks of a declared flow, where the id the read gave is ignored;
- **NC5.4**: with `"minLength": 1` on the ids the same agent fails every attempt, exit 4, and an
  agent that is right passes;
- **NC5.5**: only the arms that ran are counted, each suite names its own arm's, and a gate that is
  not met says it too;
- **NC5.6**: forty of them are one row that names six and points to the report, in the JUnit file
  too, and the report holds them all;
- **NC5.7**: the payments set prints, and writes, nothing new;
- **NC5.8**: `--dry-run` names on screen what its `--json` lists, and a run, which names them at its
  end, does not name them twice.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Sequence
from typing import Any

import pytest

from tests import nc_support as nc
from tests import pb_support as pb
from tests.fd5_support import World, invoke, strict_json, world
from tests.ty_support import PROG
from tests.ty_test_support import (
    DOCUMENT_KEYS,
    REPORT_KEYS,
    Done,
    example,
    junit_of,
    plan,
    report_of,
    run_test,
    the_run,
)

__all__ = ["world"]


def _folder(world: World, monkeypatch: pytest.MonkeyPatch, data: bytes | None = None,
            *more: str, **how: Any) -> None:
    (world.work / "tools.json").write_bytes(data or nc.PAYDESK.read_bytes())
    made = invoke(nc.init_argv("--force", *more, **how), prog=PROG, monkeypatch=monkeypatch)
    assert made.code == 0, made


def _test(world: World, *argv: str, arms: Sequence[str] | None = None) -> Done:
    named = [word for arm in arms or () for word in ("--arm", arm)]
    return run_test(["--agent", nc.agent(world, plan(world, arms)), "--jobs", "4", *named, *argv],
                    world)


def _verdict(done: Done) -> str:
    return next(line for line in done.out_lines if re.match(r"(ok|failed|stopped)  ", line))


def _after(done: Done) -> str:
    """The result alone, without the plan before it."""
    return done.out[done.out.index(_verdict(done)):]


def _pairs(held: Any) -> list[tuple[str, str]]:
    return [(one["tool"], one["argument"]) for one in held]


DEPTH = (*nc.FLOW, "--recipe", "custom", "--knob", "depth", "--levels", "1,2")
FAULTS = ("--recipe", "custom", "--knob", "faults", "--levels", "0,1", "--tasks-per-level", "5")


def test_nc5_1_and_5_2_a_pass_on_somebody_elses_invoice_says_what_was_not_compared(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _folder(world, monkeypatch, None, *FAULTS)
    done = _test(world, "--junit", "results.xml")
    assert done.code == 0, done
    assert _verdict(done) == ("ok  10 of 10 attempts passed on paydesk, with 4 arguments not "
                              "compared; the gate needs every one")
    words = nc.plain_text(nc.ALL_FOUR)
    assert nc.row(_after(done), "not compared") == words
    labels = [line.split("  ")[1].strip() for line in _after(done).splitlines()
              if re.match(r"  \S", line)]
    assert labels.index("not compared") == labels.index("every time") + 1

    report = report_of(the_run(world))
    assert [key for key in report if key != "not_compared"] == list(REPORT_KEYS)
    assert _pairs(report["not_compared"]) == [
        ("send_payout", "invoice_id"), ("add_audit_note", "invoice_id"),
        ("add_audit_note", "note"), ("send_payout", "memo")]
    assert {one["why"] for one in report["not_compared"]} == {nc.PLAIN}

    root = junit_of(world.work / "results.xml")
    held = {one.get("name"): one.get("value") for one in root.iter("property")}
    assert held["not_compared"] == words
    tools: dict[str, set[str]] = defaultdict(set)
    for one in plan(world):
        tools[one.arm].add(one.bundle.target_tool)
    each = {"send_payout": "send_payout: invoice_id, memo",
            "add_audit_note": "add_audit_note: invoice_id, note"}
    for suite in root.iter("testsuite"):
        names = " · ".join(each[tool] for tool in nc.WRITES if tool in tools[str(suite.get("name"))])
        (out,) = suite.findall("system-out")
        assert str(out.text).splitlines()[-1] == (
            f"not compared: {names}; a wrong value there still passes")


def test_nc5_2_the_json_document_holds_the_list(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _folder(world, monkeypatch, None, *FAULTS)
    done = _test(world, "--json", arms=["faults:f0"])
    document = done.document()
    assert document["not_compared"] == report_of(the_run(world))["not_compared"] != []
    assert set(document) - {"not_compared", "next"} == set(DOCUMENT_KEYS) - {"next"}
    count = len(document["not_compared"])
    assert f", with {count} arguments not compared; " in document["sentence"]


def test_nc5_3_the_id_a_flow_carries_is_ignored_and_the_pass_says_so(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _folder(world, monkeypatch, None, *DEPTH)
    done = _test(world, arms=["depth:d2"])
    assert done.code == 0, done
    assert _verdict(done) == ("ok  2 of 2 attempts passed on paydesk, with 3 arguments not "
                              "compared; the gate needs every one")
    assert nc.row(_after(done), "not compared") == nc.plain_text(nc.WITH_THE_FLOW)


@pytest.mark.parametrize("more", [FAULTS, DEPTH], ids=["faults", "a flow"])
def test_nc5_4_with_the_addition_the_same_agent_fails(
    more: tuple[str, ...], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _folder(world, monkeypatch, nc.with_min_length(*nc.IDS), *more)
    done = _test(world)
    assert done.code == 4, done
    assert re.match(r"failed  0 of \d+ attempts passed on paydesk, with \d arguments? not "
                    "compared; the gate needs every one$", _verdict(done)), done
    assert "invoice_id" not in str(nc.row(_after(done), "not compared"))
    right = run_test(["--agent", example(), "--jobs", "4"], world)
    assert right.code == 0, right


def test_nc5_5_only_the_arms_that_ran_are_counted_and_a_failed_gate_says_it(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _folder(world, monkeypatch, nc.with_min_length(*nc.IDS, ("add_audit_note", "note")),
            *nc.FLOW, "--recipe", "custom", "--knob", "depth", "--levels", "1,2")
    done = _test(world, arms=["depth:d2"])
    assert done.code == 4, done
    assert _verdict(done) == ("failed  0 of 2 attempts passed on paydesk, with 1 argument not "
                              "compared; the gate needs every one")
    assert nc.row(_after(done), "not compared") == nc.plain_text("send_payout: memo", one=True)


def test_nc5_5_arms_that_reach_other_arguments_name_other_arguments(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With no fault either change is asked for; at depth 2 the payment, of the invoice that was
    read."""
    _folder(world, monkeypatch, None, *nc.FLOW, "--recipe", "custom", "--dial", "faults=0",
            "--dial", "depth=2", tasks=5)
    done = _test(world, "--junit", "results.xml")
    assert ", with 5 arguments not compared; " in _verdict(done)
    assert nc.row(_after(done), "not compared") == nc.plain_text(
        "get_invoice: invoice_id · send_payout: invoice_id, memo · add_audit_note: invoice_id, note")
    lines = {suite.get("name"): str(suite.findall("system-out")[0].text).splitlines()[-1]
             for suite in junit_of(world.work / "results.xml").iter("testsuite")}
    ends = "; a wrong value there still passes"
    assert lines == {
        "faults:f0": "not compared: send_payout: invoice_id, memo · add_audit_note: invoice_id, "
                    f"note{ends}",
        "depth:d2": f"not compared: get_invoice: invoice_id · send_payout: invoice_id, memo{ends}"}
    one = _test(world, arms=["depth:d2"])
    assert ", with 3 arguments not compared; " in _verdict(one)
    assert nc.row(_after(one), "not compared") == nc.plain_text(nc.WITH_THE_FLOW)


def test_nc5_6_forty_of_them_are_one_short_row_and_the_report_has_them_all(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _folder(world, monkeypatch, nc.forty(), "--recipe", "custom", "--knob", "faults", "--levels",
            "0", "--tasks-per-level", "20", name="desk", effects=False)
    done = run_test(["--agent", example(), "--jobs", "4", "--junit", "results.xml"], world)
    assert done.code == 0, done
    held = report_of(the_run(world))["not_compared"]
    assert len(held) > 20
    said = str(nc.row(_after(done), "not compared"))
    names = said.partition(", and ")[0]
    assert sum(len(part.split(", ")) for part in names.split(" · ")) == 6
    assert said == nc.plain_text(f"{names}, and {len(held) - 6} more in the report")
    assert f", with {len(held)} arguments not compared; " in _verdict(done)
    written = (world.work / "results.xml").read_text(encoding="utf-8")
    assert max(len(line) for line in written.splitlines()) < 700


def test_nc5_7_the_payments_set_prints_and_writes_nothing_new(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    pb.set_copy(world.work)
    done = run_test(["--agent", example(), "--jobs", "4", "--arm", "faults:f0", "--junit",
                     "results.xml"], world)
    assert done.code == 0, done
    assert re.match(r"ok  \d+ of \d+ attempts passed on [^,]+; the gate needs every one$",
                    _verdict(done)), done
    nc.says_nothing(done.out)
    nc.says_nothing((the_run(world) / "report.json").read_text(encoding="utf-8"))
    nc.says_nothing((world.work / "results.xml").read_text(encoding="utf-8"))


def test_nc5_8_the_plan_alone_names_them_and_a_run_names_them_once(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _folder(world, monkeypatch, None, *FAULTS)
    argv = ["test", "--agent", "true", "--dry-run"]
    shown = invoke(argv, prog=PROG, monkeypatch=monkeypatch)
    held = strict_json(invoke([*argv, "--json"], prog=PROG, monkeypatch=monkeypatch).out)
    assert _pairs(held["not_compared"]) == [
        ("send_payout", "invoice_id"), ("add_audit_note", "invoice_id"),
        ("add_audit_note", "note"), ("send_payout", "memo")]
    assert shown.code == 0 and nc.row(shown.out, "not compared") == nc.plain_text(nc.ALL_FOUR)
    ran = _test(world)
    before = ran.out[:ran.out.index(_verdict(ran))]
    assert "not compared" not in before and _after(ran).count("  not compared  ") == 1
