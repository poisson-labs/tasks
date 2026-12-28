"""The tools of a set that no task asks for, and why.

- **SM7.1**: for one argument of each kind, the list names the tool exactly where no task on any
  level the set reaches asks for it, and gives the reason;
- **SM7.2**: what a line advises is true: with `"minLength": 1` where it says, tasks ask for the
  tool, and where nothing would make them, it advises nothing;
- **SM7.3**: `init` and `doctor` print a line for each reason, in the same words, after the lines on
  the values not compared, and `--json` has them as `never_asked` under `tools`;
- **SM7.4**: a tool that only reads, and one on the way along a declared flow, are not named;
- **SM7.5**: many are one line that names six and counts the rest, and `--json` holds them all;
- **SM7.6**: a file whose every change is asked for prints what it printed: no line, no key;
- **SM7.7**: where no task can be made because none of the set's changes can be asked for, `init`
  says that, for a set with a flow to declare and at its questions too.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests import nc_support as nc
from tests import o2_support as o2
from tests.fd5_support import Answers, Ran, World, invoke, strict_json, world
from tests.ty_support import PROG

__all__ = ["world"]

NO_ARGUMENT = "no argument"
SAID = "so no task asks for {0} and a pass says nothing of {0}"
ADVICE = ("An id is never empty: say so with \"minLength\": 1 on it in {where}{place}, and tasks "
          "ask for {it}")
INVOICE = {"type": "string", "pattern": "^INV-[0-9]{4}$"}


def _file(**tools: Any) -> bytes:
    """A tool file: each tool by its name, with its properties and which of them are required."""
    return json.dumps({"tools": [
        (o2.read_tool if name.startswith("get_") else o2.write_tool)(name, properties, required)
        for name, (properties, required) in tools.items()]}).encode("utf-8")


FIVE = _file(
    get_user=({"user_id": {"type": "integer"}}, ["user_id"]),
    pay=({"invoice": INVOICE, "amount": {"type": "number"}}, ["invoice", "amount"]),
    note=({"kind": {"type": "string", "enum": ["a", "b"]}, "text": {"type": "string"}},
          ["kind", "text"]),
    cancel=({"id": {"type": "string"}}, ["id"]),
    ping=({}, []),
)
WRITES = ("pay", "note", "cancel", "ping")


def _set(data: bytes) -> Any:
    from poisson_tasks import own

    made = own.read_tools(data, name="desk").toolset
    names = [tool.name for tool in made.tools]
    return own.apply_effects(made, read=[name for name in names if name.startswith("get_")],
                             write=[name for name in names if not name.startswith("get_")])


def _asked_for(toolset: Any, flows: tuple[Any, ...] = ()) -> set[str]:
    """Every tool a task on the set calls to change something, over every level it reaches."""
    out = set()
    for arm in o2.every_arm(toolset, flows):
        for seed in range(1, 25):
            bundle = o2.generator().generate(toolset, arm, seed, flows=flows)
            out |= {bundle.target_tool, *(tool for tool, _ in bundle.reference_calls)}
    return out


def _argv(*more: str, writes: tuple[str, ...] = WRITES, reads: tuple[str, ...] = ("get_user",)
          ) -> list[str]:
    declared = [word for flag, tools in (("--own-read", reads), ("--own-write", writes))
                for tool in tools for word in (flag, tool)]
    return ["init", *nc.QUIET, "--force", "--own-file", "tools.json", "--own-name", "desk",
            *declared, "--tasks-per-level", "2", *more]


def _call(argv: list[str], monkeypatch: pytest.MonkeyPatch, code: int | None = 0) -> Ran:
    ran = invoke(argv, prog=PROG, monkeypatch=monkeypatch)
    assert code is None or ran.code == code, ran
    return ran


def _rows(out: str) -> list[str]:
    """The printed lines under `never asked`, without the word `doctor` puts before each."""
    return [line.strip()[len("never asked"):].strip().removeprefix("note").strip()
            if line.strip().split()[2] == "note" else line.strip()[len("never asked"):].strip()
            for line in out.splitlines() if line.startswith("  never asked ")]


@pytest.mark.parametrize("required", [True, False])
@pytest.mark.parametrize("kind", list(nc.KINDS))
def test_sm7_1_a_tool_is_named_exactly_where_no_task_asks_for_it(
    kind: str, required: bool
) -> None:
    schema, why = nc.KINDS[kind]
    toolset = _set(_file(get_rate=({"day": {"type": "integer"}}, ["day"]),
                         keep=({"count": {"type": "integer"}}, ["count"]),
                         pay=({"value": schema}, ["value"] if required else [])))
    found = nc.own_compared().never_asked(toolset).key().get("never_asked", [])
    assert ("pay" in _asked_for(toolset)) == (not found), found
    assert found == ([] if why is None else [{"tool": "pay", "why": why, "arguments": ["value"]}])


def test_sm7_1_one_that_takes_nothing_is_named_too() -> None:
    toolset = _set(FIVE)
    assert _asked_for(toolset) & set(WRITES) == {"note"}
    assert nc.own_compared().never_asked(toolset).key() == {"never_asked": [
        {"tool": "pay", "why": nc.NO_VALUE, "arguments": ["invoice"]},
        {"tool": "cancel", "why": nc.PLAIN, "arguments": ["id"]},
        {"tool": "ping", "why": NO_ARGUMENT, "arguments": []}]}


@pytest.mark.parametrize(("schema", "place", "advised"), [
    ({"type": "string"}, "", True),
    ({"type": "string", "pattern": "^[a-z]+$"}, "", True),
    ({"type": "string", "pattern": "^[a-z]{10,12}$"}, ", in place of its pattern", True),
    (INVOICE, ", in place of its pattern", True),
    ({**INVOICE, "minLength": 8}, ", in place of its pattern", True),
    ({"type": "string", "format": "email", "maxLength": 3}, "", False),
])
def test_sm7_2_what_the_line_advises_makes_tasks_ask_for_it(
    schema: dict[str, Any], place: str, advised: bool
) -> None:
    def pays(value: dict[str, Any]) -> Any:
        return _set(_file(get_rate=({"day": {"type": "integer"}}, ["day"]),
                          keep=({"count": {"type": "integer"}}, ["count"]),
                          pay=({"value": value}, ["value"])))

    ((label, words),) = nc.own_compared().never_asked(pays(schema)).rows("tools.json")
    assert label == "never asked"
    advice = ADVICE.format(where="tools.json", place=place, it="it")
    if not advised:
        assert "minLength" not in words and "say so" not in words, words
        return
    assert words.endswith(f". {advice}. {nc.NEW_TASKS}"), words
    changed = {name: said for name, said in schema.items() if name != "pattern" or not place}
    assert "pay" in _asked_for(pays({**changed, "minLength": 1}))


PRINTED = [
    ("cancel: id. The tool file gives this as plain text, with nothing to compare, "
     f"{SAID.format('it')}. {ADVICE.format(where='tools.json', place='', it='it')}. "
     f"{nc.NEW_TASKS}"),
    (f"pay: invoice. Tasks can make up no value that fits, {SAID.format('it')}. "
     f"{ADVICE.format(where='tools.json', place=', in place of its pattern', it='it')}"),
    f"ping. It takes no argument, {SAID.format('it')}",
]


def test_sm7_3_init_and_doctor_say_it_in_the_same_words(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "tools.json").write_bytes(FIVE)
    made = _call(_argv(), monkeypatch)
    assert made.word == "ok" and made.code == 0, made
    assert _rows(made.out) == PRINTED, made
    labels = [line[2:15].strip() for line in made.lines if line.startswith("  ")]
    assert labels.index("not compared") + 1 == labels.index("never asked"), labels
    looked = _call(["doctor", "--offline"], monkeypatch, None)
    assert _rows(looked.out) == PRINTED, looked
    listed = [("pay", nc.NO_VALUE, ["invoice"]), ("cancel", nc.PLAIN, ["id"]),
              ("ping", NO_ARGUMENT, [])]
    for argv, code in ((_argv("--json"), 0), (["doctor", "--offline", "--json"], None)):
        held = strict_json(_call(argv, monkeypatch, code).out)["tools"]["never_asked"]
        assert [(one["tool"], one["why"], one["arguments"]) for one in held] == listed


def test_sm7_4_a_change_on_the_way_along_a_flow_is_not_named() -> None:
    from poisson_tasks.own.generator import Flow

    gives_an_id = {"type": "object", "properties": {"id": {"type": "string"}}}
    data = json.loads(_file(
        get_user=({"user_id": {"type": "integer"}}, ["user_id"]),
        open_case=({"note": {"type": "string"}}, ["note"]),
        close_case=({"case_id": {"type": "string"}, "refund": {"type": "integer"}},
                    ["case_id", "refund"])))
    data["tools"][1]["outputSchema"] = gives_an_id
    toolset = _set(json.dumps(data).encode("utf-8"))
    flow = (Flow("open_case", "id", "close_case", "case_id"),)
    never = nc.own_compared().never_asked
    assert "open_case" in _asked_for(toolset, flow)
    for flows, names in (((), {"open_case"}), (flow, set())):
        assert {one["tool"] for one in never(toolset, flows).key().get("never_asked", [])} == names
        assert {"open_case", "close_case"} - _asked_for(toolset, flows) == names, flows


def test_sm7_5_many_are_one_line_that_counts_the_rest(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = [f"cancel_{index}" for index in range(9)]
    (world.work / "tools.json").write_bytes(_file(
        get_user=({"user_id": {"type": "integer"}}, ["user_id"]),
        keep=({"count": {"type": "integer"}}, ["count"]),
        **{name: ({"id": {"type": "string"}}, ["id"]) for name in names}))
    argv = _argv(writes=("keep", *names))
    (said,) = _rows(_call(argv, monkeypatch).out)
    assert said.startswith(" · ".join(f"{name}: id" for name in names[:6])
                           + ", and 3 more (poisson-tasks doctor --json lists them). The tool "
                           "file gives these as plain text"), said
    assert SAID.format("them") in said
    held = strict_json(_call(["doctor", "--offline", "--json"], monkeypatch, None).out)
    assert [one["tool"] for one in held["tools"]["never_asked"]] == names


def test_sm7_6_a_file_whose_every_change_is_asked_for_says_nothing(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "tools.json").write_bytes(nc.PAYDESK.read_bytes())
    for argv in (nc.init_argv(), ["doctor", "--offline"]):
        ran = _call(argv, monkeypatch, None)
        assert "never asked" not in ran.out, ran
        document = strict_json(_call([*argv, *(["--force"] if argv[0] == "init" else []),
                                      "--json"], monkeypatch, None).out)
        assert "never_asked" not in document["tools"], document


@pytest.mark.parametrize(("tool", "properties", "words"), [
    ("pay", {"invoice": INVOICE, "amount": {"type": "number"}}, PRINTED[1]),
    ("cancel", {"id": {"type": "string"}}, PRINTED[0].removesuffix(f". {nc.NEW_TASKS}")),
])
def test_sm7_7_a_set_no_task_can_be_made_on_is_told_why(
    tool: str, properties: dict[str, Any], words: str, world: World,
    monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "tools.json").write_bytes(_file(
        get_user=({"user_id": {"type": "integer"}}, ["user_id"]),
        **{tool: (properties, list(properties))}))
    said = f"no task can be made on desk (tools.json): {words}. {nc.NEW_TASKS}"
    told = _call(_argv(writes=(tool,)), monkeypatch, 1)
    assert told.err_lines[-1] == f"error: {said}", told
    argv = [word for word in _argv(writes=(tool,)) if word != "--yes"]
    asked = invoke(argv, prog=PROG, monkeypatch=monkeypatch, stdin=Answers(["2"]),
                   check=False)
    assert asked.code == 1, asked
    assert asked.err_lines[-1] == f"error: {said}", asked
    assert not Path(world.work / "tasks.toml").exists()
