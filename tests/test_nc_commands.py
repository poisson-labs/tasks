"""Where `init`, `doctor`, `generate` and `verify` name the arguments a verdict does not compare,
frozen as tests.  `test` is in `tests/test_nc_test.py` and `run`'s plan in `tests/test_nc_run.py`.

- **NC2.1**: `init` and `generate` say it in one row, `doctor` in one note, in the same words, and
  the environment's readiness, the exit codes and the first lines do not change for it;
- **NC2.2**: with `--json` the list is `not_compared`, under `tools` for `init` and `doctor`;
- **NC2.3**: `verify` says it of the one task it judges, under `values`, apart from the row on the
  tools' answers (retrofitted when that row became `tool answers`, with words of its own for a file
  that holds none);
- **NC2.4**: with a declared flow, the id the flow carries is named on both ends;
- **NC2.5**: the words after the advice is taken: the ids are compared and no longer named;
- **NC2.6**: an argument with a pattern no made-up value fits has a row of its own; and where a
  pattern would leave no value beside `"minLength": 1`, the advice says to put it in the pattern's
  place;
- **NC2.7**: forty of them are one row that names six and counts the rest; `--json` holds them all;
- **NC2.8**: a file whose values are all compared prints what it printed: no row, no key;
- **NC2.10**: a settings file may name a million seeds, so `init` and `doctor` read a thousand tasks
  at most, as many of each level, and say so; `generate` makes every task and reads every one;
- **NC2.9**: without the tokenizer file `doctor` still answers, and says nothing it cannot know;
- **NC2.11**: `generate --show` says it of the one task it shows, in a row and under `--json`;
- **NC2.12**: on the `arguments` dial the advice also changes which levels the set reaches, and the
  row says so;
- **NC2.13**: `init` has read the plan's tasks before it writes, so a Ctrl-C while it reads them
  leaves the settings file, and its copy of an older one, as they were, as the line says;
- **NC2.14**: a set the generator makes no task of at some seed is taken by `init`, exit 0, as it
  was, and a row gives the generator's own words for it.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from tests import nc_support as nc
from tests import pb_support as pb
from tests.fd5_support import (
    Ran,
    World,
    invoke,
    patch_everywhere,
    strict_json,
    tree,
    world,
)
from tests.ty_support import PROG

__all__ = ["world"]

LISTED = " (poisson-tasks doctor --json lists them)"


def _call(argv: list[str], monkeypatch: pytest.MonkeyPatch, code: int | None = 0) -> Ran:
    ran = invoke(argv, prog=PROG, monkeypatch=monkeypatch)
    assert code is None or ran.code == code, ran
    return ran


def _document(argv: list[str], monkeypatch: pytest.MonkeyPatch, code: int | None = 0) -> Any:
    return strict_json(_call([*argv, "--json"], monkeypatch, code).out)


def _folder(world: World, monkeypatch: pytest.MonkeyPatch, data: bytes | None = None,
            *more: str, **how: Any) -> Ran:
    """The working folder with the tool file, and `init`'s answer about it."""
    (world.work / "tools.json").write_bytes(data or nc.PAYDESK.read_bytes())
    return _call(nc.init_argv("--force", *more, **how), monkeypatch)


def _says(world: World, monkeypatch: pytest.MonkeyPatch, label: str) -> dict[str, str | None]:
    """What each command prints under `label`, on the folder as it stands."""
    out = {"doctor": nc.row(_call(["doctor", "--offline"], monkeypatch, None).out, label)}
    out["generate"] = nc.row(_call(["generate", "--force"], monkeypatch).out, label)
    return out


def _flat(held: list[dict[str, str]]) -> list[tuple[str, str, str]]:
    return [(one["tool"], one["argument"], one["why"]) for one in held]


def _attempt(world: World, calls: list[Any]) -> None:
    """`attempt.json`: these calls, one a turn, then a reply."""
    turns = [{"content": "", "calls": [call], "finish_reason": "tool_calls"} for call in calls]
    turns.append({"content": "Done.", "calls": [], "finish_reason": "stop"})
    (world.work / "attempt.json").write_text(json.dumps(turns), encoding="utf-8")


FOUR = [("send_payout", "invoice_id", nc.PLAIN), ("add_audit_note", "invoice_id", nc.PLAIN),
        ("add_audit_note", "note", nc.PLAIN), ("send_payout", "memo", nc.PLAIN)]


def test_nc2_1_init_doctor_and_generate_say_it_in_the_same_words(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = _folder(world, monkeypatch, tasks=5)
    words = nc.plain_text(nc.ALL_FOUR)
    assert nc.row(made.out, "not compared") == words
    labels = [line.split("  ")[1].strip() for line in made.out.splitlines()
              if line.startswith("  ")]
    assert labels.index("not compared") == labels.index("your tools") + 1
    assert _says(world, monkeypatch, "not compared") == {"doctor": words, "generate": words}
    assert _says(world, monkeypatch, "not stated") == {"doctor": None, "generate": None}
    doctor = _document(["doctor", "--offline"], monkeypatch, None)
    assert doctor["checks"]["not compared"] == {"status": "note", "text": words}
    bad = {name for name, check in doctor["checks"].items() if check["status"] == "bad"}
    # Retrofitted 2026-12-31: a line of its own says whether a model can be run.
    assert bad <= {"key", "harness", "model"}
    generated = _call(["generate", "--force"], monkeypatch)
    assert generated.first.startswith("ok  generated ") and "compared" not in generated.first


def test_nc2_2_the_documents_hold_the_list(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    (world.work / "tools.json").write_bytes(nc.PAYDESK.read_bytes())
    made = _document(nc.init_argv(tasks=5), monkeypatch)
    doctor = _document(["doctor", "--offline"], monkeypatch, None)
    generated = _document(["generate"], monkeypatch)
    assert _flat(made["tools"]["not_compared"]) == FOUR
    assert _flat(doctor["tools"]["not_compared"]) == FOUR
    assert _flat(generated["not_compared"]) == FOUR


def test_nc2_2_a_plan_that_never_asks_for_a_change_does_not_name_it(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks.agent_session import load_tasks

    made = _folder(world, monkeypatch)
    _call(["generate"], monkeypatch)
    assert {bundle.target_tool for bundle in load_tasks(world.work / "tasks.toml")} == {
        "send_payout"}
    assert nc.row(made.out, "not compared") == nc.plain_text("send_payout: invoice_id, memo")


def test_nc2_3_verify_says_it_of_the_task_it_judges(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks.agent_session import load_tasks

    _folder(world, monkeypatch)
    _call(["generate"], monkeypatch)
    names = {"send_payout": "send_payout: invoice_id, memo",
             "add_audit_note": "add_audit_note: invoice_id, note"}
    first = next(bundle for bundle in load_tasks(world.work / "tasks.toml"))
    _attempt(world, nc.on_another_invoice(first)["calls"])
    tasks = next(iter(sorted((world.work / "tasks").glob("*.jsonl"))))
    named = ["verify", "--tasks", str(tasks), "--task", "1", "--transcript", "attempt.json"]
    ran = _call(named, monkeypatch)
    assert ran.word == "passed"
    words = nc.plain_text(names[first.target_tool], "your tool file")
    assert nc.row(ran.out, "values") == f"not compared: {words}"
    assert nc.row(ran.out, "tool answers") == (
        "the file holds none; the calls are judged by the answers the tools give them")
    held = _flat(_document(named, monkeypatch)["not_compared"])
    assert held == [one for one in FOUR if one[0] == first.target_tool]


def test_nc2_4_a_declared_flows_id_is_named_on_both_ends(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = _folder(world, monkeypatch, None, *nc.FLOW, "--recipe", "custom", "--knob", "depth",
                   "--levels", "2")
    words = nc.plain_text(nc.WITH_THE_FLOW)
    assert nc.row(made.out, "not compared") == words
    assert _says(world, monkeypatch, "not compared") == {"doctor": words, "generate": words}


def test_nc2_5_once_the_ids_are_never_empty_they_are_not_named(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = _folder(world, monkeypatch, nc.with_min_length(*nc.IDS), tasks=5)
    assert nc.row(made.out, "not compared") == nc.plain_text(
        "send_payout: memo · add_audit_note: note")
    made = _folder(world, monkeypatch, nc.with_min_length(*nc.IDS, ("send_payout", "memo")),
                   tasks=5)
    assert nc.row(made.out, "not compared") == nc.plain_text("add_audit_note: note", one=True)
    made = _folder(world, monkeypatch, nc.with_min_length(
        *nc.IDS, ("send_payout", "memo"), ("add_audit_note", "note")), tasks=5)
    nc.says_nothing(made.out)


def test_nc2_6_a_pattern_no_value_fits_has_its_own_row(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    pattern = {"type": "string", "pattern": "^INV-[0-9]{4}$"}
    made = _folder(world, monkeypatch, nc.one_argument(pattern), name="pay", effects=False)
    assert nc.row(made.out, "not compared") is None
    alone = nc.row(made.out, "not stated")
    assert alone == f"{nc.never_stated('pay: value')}. {nc.NEW_TASKS}"
    assert _says(world, monkeypatch, "not stated") == {"doctor": alone, "generate": alone}
    held = _document(["generate", "--force"], monkeypatch)["not_compared"]
    assert _flat(held) == [("pay", "value", nc.NO_VALUE)]

    both = json.loads(nc.one_argument(pattern))
    both["tools"][0]["inputSchema"]["properties"]["account"] = dict(nc.STRING)
    made = _folder(world, monkeypatch, json.dumps(both).encode(), name="pay", effects=False)
    assert nc.row(made.out, "not compared") == nc.plain_text("pay: account", one=True)
    assert nc.row(made.out, "not stated") == nc.never_stated("pay: value")


def test_nc2_6_the_advice_is_true_of_a_pattern_that_leaves_no_short_value(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Of the lengths a value is made up at, ten to twelve letters fit this pattern; with
    `"minLength": 1` beside it none is long enough, so it has to take the pattern's place."""
    from poisson_tasks import own

    schema = {"type": "string", "pattern": "^[a-z]{10,12}$"}
    checkable = nc.o2.generator()._checkable
    for changed, compared in (({**schema, "minLength": 1}, False),
                              ({"type": "string", "minLength": 1}, True)):
        tool, _read = own.read_tools(nc.one_argument(changed), name="pay").toolset.tools
        assert ("value" in checkable(tool)) is compared
    made = _folder(world, monkeypatch, nc.one_argument(schema), name="pay", effects=False)
    said = str(nc.row(made.out, "not compared"))
    assert said == nc.plain_text("pay: value", one=True).replace(
        "on it in tools.json,", "on it in tools.json, in place of its pattern,")


def test_nc2_7_forty_of_them_are_one_short_row(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    made = _folder(world, monkeypatch, nc.forty(), name="desk", effects=False, tasks=20)
    said = str(nc.row(made.out, "not compared"))
    names = ("open_ticket: ticket_id, title · move_ticket: ticket_id, title · "
             "close_ticket: ticket_id, title")
    assert said.startswith(f"{names}, and ") and len(said) < 520
    held = _document(["doctor", "--offline"], monkeypatch, None)["tools"]["not_compared"]
    assert said == nc.plain_text(f"{names}, and {len(held) - 6} more{LISTED}")
    assert len(held) == len({(one["tool"], one["argument"]) for one in held}) > 20
    assert [one["argument"] for one in held[:6]] == ["ticket_id", "title"] * 3
    required = [one["argument"] in ("ticket_id", "title") for one in held]
    assert required == sorted(required, reverse=True)
    generated = _call(["generate"], monkeypatch)
    assert nc.row(generated.out, "not compared") == said
    # a plan the flags change is not the one `doctor` reads
    for flags in (["--tasks-per-level", "21"], ["--seeds", "1-20"], ["--arm", "faults:f0"],
                  ["--knob", "faults", "--levels", "0", "--tasks-per-level", "20"]):
        changed = _call(["generate", "--force", *flags], monkeypatch)
        assert " more (--json lists them). The tool file" in str(
            nc.row(changed.out, "not compared")), flags


def test_nc2_8_the_payments_set_prints_nothing_new(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    pb.set_copy(world.work)
    said = [_call(["doctor", "--offline"], monkeypatch, None),
            _call(["doctor", "--offline", "--json"], monkeypatch, None),
            _call(["generate"], monkeypatch), _call(["generate", "--force", "--json"], monkeypatch)]
    _attempt(world, [])
    tasks = str(next(iter(sorted((world.work / "tasks").glob("*.jsonl")))))
    ran = _call(["verify", "--tasks", tasks, "--transcript", "attempt.json"], monkeypatch, 4)
    assert nc.row(ran.out, "values") is None
    for one in said:
        nc.says_nothing(one.out + one.err)


def test_nc2_8_the_built_in_tasks_say_nothing(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = _call(["generate", "--arm", "depth:d1", "--seeds", "404"], monkeypatch)
    nc.says_nothing(ran.out + ran.err)


def test_nc2_10_init_and_doctor_read_a_thousand_tasks_at_most_and_say_so(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import runs

    made: list[int] = []
    real = runs.own_bundles

    def own_bundles(plan: Any, spec: Any, seeds: Any) -> Any:
        made.append(len(seeds))
        return real(plan, spec, seeds)

    patch_everywhere(monkeypatch, "poisson_tasks.runs", "own_bundles", own_bundles)
    (world.work / "tools.json").write_bytes(nc.PAYDESK.read_bytes())
    argv = [word for word in nc.init_argv("--seeds", "1-1000000")
            if word not in ("--tasks-per-level", "2")]
    whole = nc.plain_text(nc.ALL_FOUR)
    said = f"{whole}. Read from the first 250 tasks of each level; generate reads every one"
    ran = _call(argv, monkeypatch)
    assert nc.row(ran.out, "not compared") == said
    assert sum(made) <= 1000, made
    made.clear()
    ran = _call(["doctor", "--offline"], monkeypatch, None)
    assert nc.row(ran.out, "not compared") == said
    assert sum(made) <= 1000, made


def test_nc2_10_generate_reads_every_task_and_does_not_send_you_to_doctor(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _folder(world, monkeypatch, nc.forty(), name="desk", effects=False, tasks=20)
    monkeypatch.setattr(nc.own_compared(), "MOST_READ", 40)
    said = str(nc.row(_call(["doctor", "--offline"], monkeypatch, None).out, "not compared"))
    assert said.endswith(". Read from the first 10 tasks of each level; generate reads every one")
    generated = str(nc.row(_call(["generate"], monkeypatch).out, "not compared"))
    assert "Read from" not in generated and " more (--json lists them). The tool" in generated


def test_nc2_9_doctor_without_the_tokenizer_file_says_only_what_it_knows(
    world: World, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from poisson_tasks import providers

    _folder(world, monkeypatch)
    report = dataclasses.replace(providers.environment_report(), tokenizer="missing",
                                 tokenizer_path=str(tmp_path / "missing.tiktoken"))
    patch_everywhere(monkeypatch, "poisson_tasks.providers", "environment_report", lambda: report)
    ran = _call(["doctor", "--offline"], monkeypatch, 4)
    assert nc.row(ran.out, "not compared") is None
    assert nc.row(ran.out, "file") is not None and nc.row(ran.out, "knobs") is not None


def test_nc2_11_generate_show_says_it_of_the_task_it_shows(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks.agent_session import load_tasks

    _folder(world, monkeypatch, tasks=5)
    bundles = list(load_tasks(world.work / "tasks.toml"))
    arm = bundles[0].arm_id
    for number, bundle in enumerate((one for one in bundles if one.arm_id == arm), 1):
        argv = ["generate", "--arm", arm, "--show", "--task", str(number)]
        want = nc.listed([bundle])
        assert want, "every task of this set has one"
        assert _flat(_document(argv, monkeypatch)["not_compared"]) == want
        names = ", ".join(name for _tool, name, _why in want)
        assert nc.row(_call(argv, monkeypatch).out, "not compared") == nc.plain_text(
            f"{want[0][0]}: {names}", one=len(want) == 1)
    nc.says_nothing(_call(["generate", "--arm", "depth:d1", "--show", "--config", "none.toml"],
                          monkeypatch, None).out)


def test_nc2_12_on_arguments_the_advice_says_that_it_moves_the_levels(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    def tools(**invoice: Any) -> bytes:
        def tool(name: str, properties: dict[str, Any]) -> dict[str, Any]:
            return {"type": "function", "function": {
                "name": name, "description": f"{name} for an invoice.", "parameters": {
                    "type": "object", "properties": properties, "required": list(properties)}}}

        invoice_id = {"type": "string", **invoice}
        return json.dumps([
            tool("send_payout", {"invoice_id": invoice_id, "amount": {"type": "integer"},
                                 "currency": {"type": "string", "enum": ["USD", "CAD"]}}),
            tool("get_payout", {"invoice_id": {"type": "string"}})]).encode()

    level_two = ("--own-read", "get_payout", "--recipe", "custom", "--knob", "arguments",
                 "--levels", "2")
    made = _folder(world, monkeypatch, tools(), *level_two, name="pay", effects=False)
    said = nc.plain_text("send_payout: invoice_id", one=True) + nc.OTHER_LEVELS
    assert nc.row(made.out, "not compared") == said
    assert _says(world, monkeypatch, "not compared") == {"doctor": said, "generate": said}
    # it is true: with the advice taken, the level the settings file names is not there
    (world.work / "tools.json").write_bytes(tools(minLength=1))
    ran = _call(["generate", "--force"], monkeypatch, 1)
    assert "level 2 is not a arguments level on this set; the levels it reaches are 3" in ran.err
    # on another dial the levels stay, and nothing is said of them
    made = _folder(world, monkeypatch, tools(), "--own-read", "get_payout", "--recipe", "custom",
                   "--knob", "faults", "--levels", "0", name="pay", effects=False)
    assert nc.row(made.out, "not compared") == nc.plain_text("send_payout: invoice_id", one=True)


@pytest.mark.parametrize("older", [False, True])
def test_nc2_13_ctrl_c_while_init_reads_the_tasks_leaves_the_folder_as_it_was(
    older: bool, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "tools.json").write_bytes(nc.PAYDESK.read_bytes())
    if older:
        _folder(world, monkeypatch, tasks=1)
    before = tree(world.work)

    def stopped(*_args: Any, **_kwargs: Any) -> Any:
        raise KeyboardInterrupt

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(nc.own_compared(), "find_in_plan", stopped)
        ran = _call(nc.init_argv("--force", tasks=5), monkeypatch, 130)
    assert ran.out.splitlines()[-1] == "stopped  interrupted: nothing was written", ran
    assert tree(world.work) == before


def test_nc2_14_a_set_that_fails_at_some_seed_is_taken_and_the_row_says_so(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    few = nc.one_argument({"type": "string", "pattern": "^[a-f]"}, required=True)
    (world.work / "tools.json").write_bytes(few)
    argv = [word for word in nc.init_argv("--recipe", "custom", "--knob", "faults", "--levels", "0",
                                          "--seeds", "1-60", name="pay", effects=False)
            if word not in ("--tasks-per-level", "2")]
    made = _call(argv, monkeypatch)
    assert made.first.startswith("ok  wrote tasks.toml: faults at 0 on your tools"), made
    generated = _call(["generate"], monkeypatch, 1)
    refusal = generated.err.splitlines()[0].removeprefix("error: ")
    assert refusal.startswith("generation refuses faults:f0 at seed "), refusal
    assert nc.row(made.out, "tasks") == (
        f"{refusal}. generate, run and test refuse the whole plan for it, so choose other seeds: "
        "run init again with --force and --seeds")
    assert nc.row(made.out, "not compared") is None
    tested = _call(["test", "--agent", "true", "--dry-run"], monkeypatch, 1)
    assert tested.err.splitlines()[0] == f"error: {refusal}"
    assert _call(["doctor", "--offline"], monkeypatch, None).code in (0, 4)
