"""`poisson_tasks.agent_session`: a user's own agent on one task of their own tools, from Python,
frozen as tests.

`load_tasks(config)` gives a settings file's tasks, and `ToolSession(task)` runs one attempt: it
hands the agent the opening messages and the tools, answers each call from the simulator, and
`finish(reply)` judges the attempt as a run does.

- **TY2.1**: in a fresh interpreter, importing the module loads neither `verifiers` nor `mcp`;
- **TY2.2**: on every task of the tool set shipped with the package at the plan's seeds, playing the
  reference calls returns the reference observations in order, byte for byte, and `finish("done")` is
  `passed`, strict and leaky;
- **TY2.3**: each wrong answer played through a session earns the outcome it is named for as
  `strict_label`; `turn_limit` with `max_calls` the number of reference calls, those calls, one more,
  and no reply;
- **TY2.4**: `transcript()` is the object form `verify --transcript` reads, and `verify` gives the
  verdict `finish` gave;
- **TY2.5**: what `call` answers and records (`test_ty2_5_*`), and how an attempt with a malformed
  call, past its limit, or without a reply is judged;
- **TY2.6**: `tools_mcp()` and `tools_openai()` are the task's tools, in order, in those two shapes
  and nothing more;
- **TY2.7**: `None`, empty and blank text are no reply; after `finish`, `call` and `finish` raise
  `RuntimeError`;
- **TY2.8**: `load_tasks` gives the tasks `generate` writes, in plan order; settings with no `[own]`
  raise `ValueError` in one line;
- **TY2.9**: `messages` is the task's prompt: one user message, or the whole list on a task that
  opens with earlier calls;
- **TY2.10**: `docs/python.md` lists exactly the names and attributes other programs may use, and
  each resolves.

**How the docs are read** (TY2.10).  One `## ` section of `docs/python.md` has the heading
`HEADING`.  In it, each name of the module is written in backticks as
`poisson_tasks.agent_session.<name>` (a trailing call allowed).  Two subsections, whose headings
name `OwnBundle` and `Verdict` in backticks, each hold one table; the backticked bare names in its
first column are that class's promised attributes.
"""

from __future__ import annotations

import copy
import importlib
import inspect
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from tests.cm_support import DOCS, section
from tests.fd5_support import World, base_env, world, write_config
from tests.ty_support import (
    KNOBS,
    PER_ARM,
    SCHEMA,
    STRICTNESSES,
    arm_ids,
    arms_of,
    attempts,
    document,
    envelope,
    generated,
    judged,
    named_for,
    own_folder,
    plain,
    seed_list,
    task,
    three,
)

__all__ = ["world"]

HEADING = "Your own agent on your own tools"
NAMES = ("load_tasks", "ToolSession", "OwnBundle", "Verdict")
ATTRIBUTES = {
    "OwnBundle": ("task_id", "arm_id", "seed", "strictness", "set_name", "source_format",
                  "system_prompt", "request", "tools", "reference_calls",
                  "reference_observations", "negative_controls"),
    "Verdict": ("label", "strict_label", "leaky_pass"),
}


def module() -> Any:
    return importlib.import_module("poisson_tasks.agent_session")


def session(bundle: Any, **kwargs: Any) -> Any:
    return module().ToolSession(bundle, **kwargs)


def play(bundle: Any, calls: Any, reply: str | None, **kwargs: Any) -> tuple[Any, Any]:
    """A session that made `calls` and finished with `reply`, and its verdict."""
    made = session(bundle, **kwargs)
    for name, arguments in calls:
        made.call(name, arguments)
    return made, made.finish(reply)


# ---------------------------------------------------------------------------
# TY2.1: what an import costs
# ---------------------------------------------------------------------------


def test_ty2_1_importing_the_module_loads_neither_verifiers_nor_mcp(world: World) -> None:
    code = ("import sys, json, poisson_tasks.agent_session as m\n"
            "print(json.dumps([sorted(n for n in sys.modules if n.split('.')[0] in "
            "('verifiers', 'mcp')), sorted(m.__all__)]))")
    done = subprocess.run([sys.executable, "-c", code], cwd=world.work, env=base_env(world),
                          capture_output=True, text=True, encoding="utf-8", check=False)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == [[], sorted(NAMES)]


def test_ty2_1_the_module_offers_four_names_and_the_two_classes_are_the_packages_own() -> None:
    assert sorted(module().__all__) == sorted(NAMES)
    assert module().OwnBundle is importlib.import_module("poisson_tasks.own.generator").OwnBundle
    assert module().Verdict is importlib.import_module("poisson_tasks.tasks").Verdict
    with pytest.raises(AttributeError):
        module().no_such_name  # noqa: B018


# ---------------------------------------------------------------------------
# TY2.2 and TY2.3: the task's own answers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("strictness", STRICTNESSES)
@pytest.mark.parametrize("knob", KNOBS)
def test_ty2_2_the_reference_calls_get_the_reference_observations_and_pass(
    knob: str, strictness: str
) -> None:
    for arm in arms_of(knob):
        for place in range(1, PER_ARM + 1):
            bundle = task(arm, strictness, place)
            made = session(bundle)
            said = [made.call(name, arguments)["text"] for name, arguments in bundle.reference_calls]
            assert said == list(bundle.reference_observations), arm
            assert three(made.finish("done")) == ("passed", "passed", True), arm


@pytest.mark.parametrize("strictness", STRICTNESSES)
@pytest.mark.parametrize("knob", KNOBS)
def test_ty2_3_each_wrong_answer_earns_the_outcome_it_is_named_for(
    knob: str, strictness: str
) -> None:
    for arm in arms_of(knob):
        bundle = task(arm, strictness)
        for name, calls in bundle.negative_controls.items():
            if name == "turn_limit":
                good = list(bundle.reference_calls)
                _made, found = play(bundle, [*good, good[-1]], None, max_calls=len(good))
            else:
                _made, found = play(bundle, calls, "Done.")
            assert found.strict_label == named_for(name), (arm, name)


# ---------------------------------------------------------------------------
# TY2.4: the transcript and verify
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("strictness", STRICTNESSES)
@pytest.mark.parametrize("knob", KNOBS)
def test_ty2_4_verify_gives_a_sessions_transcript_the_verdict_finish_gave(
    knob: str, strictness: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = generated(world, monkeypatch, knob, strictness, per_arm=1)
    for arm, path in files.items():
        bundle = task(arm, strictness)
        for name, (calls, reply, limit) in attempts(bundle).items():
            played = [*calls, ("get_order", {})] if limit else calls
            made, found = play(bundle, played, "Done." if reply else None,
                               max_calls=len(calls) if limit else 32)
            assert three(found) == three(judged(bundle, calls, reply=reply, limit=limit)), (arm, name)
            assert plain(made.transcript()) == envelope(calls, "Done." if reply else None, limit), name
            Path("attempt.json").write_text(json.dumps(made.transcript()), encoding="utf-8")
            code, read = document(["verify", "--tasks", path, "--transcript", "attempt.json"],
                                  monkeypatch)
            assert (read["label"], read["strict"], read["leaky"]) == three(found), (arm, name)
            assert code == (0 if found.label == "passed" else 4), (arm, name)


def test_ty2_4_the_transcript_of_an_attempt_under_way_holds_the_calls_so_far() -> None:
    bundle = task("depth:d2")
    made = session(bundle)
    assert made.transcript() == {"schema": SCHEMA, "turns": [], "turn_limit_hit": False}
    first, second = bundle.reference_calls
    made.call(*first)
    so_far = made.transcript()
    assert so_far == envelope([first], None)
    so_far["turns"].clear()
    made.call(*second)
    assert made.transcript() == envelope([first, second], None)
    made.finish("All done.")
    assert made.transcript() == envelope([first, second], "All done.")


def test_ty2_4_the_transcript_keeps_a_call_as_it_was_made() -> None:
    """An agent that reuses its arguments object does not change what was recorded or judged."""
    bundle = task("depth:d1")
    ((name, arguments),) = bundle.reference_calls
    mine = copy.deepcopy(dict(arguments))
    made = session(bundle)
    made.call(name, mine)
    mine.clear()
    assert made.transcript() == envelope([(name, arguments)], None)
    assert made.finish("Done.").label == "passed"


# ---------------------------------------------------------------------------
# TY2.5: one call, and the verdicts that turn on how the attempt ended
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("arm", ["depth:d2", "faults:f2", "timeouts:o2", "ratelimits:r2",
                                 "landed:l1", "baddata:b3", "lagged:g1", "similarity:s3"])
def test_ty2_5_a_listed_tool_gets_the_simulators_answer(arm: str) -> None:
    from tests.o2_support import simulator

    sim = simulator()
    bundle = task(arm)
    for name, (calls, _reply, _limit) in attempts(bundle).items():
        made, state = session(bundle), sim.start(bundle)
        block = {str(tool["name"]): tool for tool in bundle.tools}
        for tool, arguments in calls:
            got = made.call(tool, arguments)
            assert set(got) == {"text", "structured", "is_error"}, got
            if not sim.reaches_the_server(tool, arguments, block):
                continue
            state, want = sim.step(bundle, state, (tool, arguments))
            assert got == {"text": want.text, "structured": want.structured,
                           "is_error": want.code is not None}, (name, tool)


@pytest.mark.parametrize("shape", ["mcp", "openapi-3.0"])
def test_ty2_5_an_answers_structure_is_the_simulators_and_every_failed_call_is_marked(shape: str) -> None:
    """Tools read from an MCP server have a structure, and on the other shapes an answer has none;
    a failed call is marked on each, and on the others its text is the format's own error too."""
    from tests.o2_support import acme, acme_flows, make, simulator

    sim, tools = simulator(), acme(shape)
    structured, errors = 0, 0
    for knob, level in (("depth", 2), ("faults", 2), ("timeouts", 1)):
        bundle = make(tools, knob, level, flows=acme_flows(shape))
        made, state = session(bundle), sim.start(bundle)
        broken = ("notify_customer", {"channel": "pigeon"})
        for tool, arguments in [broken, *bundle.reference_calls]:
            state, want = sim.step(bundle, state, (tool, arguments))
            assert made.call(tool, arguments) == {
                "text": want.text, "structured": want.structured,
                "is_error": want.code is not None}
            structured += want.structured is not None
            errors += want.code is not None
        assert made.finish("Done.").label == "passed"
    assert errors >= 3 and (structured > 0) == (shape == "mcp")


def test_ty2_5_an_unknown_tool_is_answered_with_the_tools_there_are_and_recorded() -> None:
    bundle = task("depth:d1")
    names = [tool["name"] for tool in bundle.tools]
    made = session(bundle)
    got = made.call("cancel_order", {"order_id": "abcdef"})
    assert got == {"text": f'unknown tool "cancel_order"; the tools are {", ".join(names)}',
                   "structured": None, "is_error": True}
    assert made.transcript() == envelope([("cancel_order", {"order_id": "abcdef"})], None)


@pytest.mark.parametrize("arguments", ["{}", ["order_id"], 7, None, True])
def test_ty2_5_arguments_that_are_not_an_object_are_refused_and_recorded(arguments: Any) -> None:
    made = session(task("depth:d1"))
    got = made.call("get_order", arguments)
    assert got == {"text": "the arguments must be a JSON object", "structured": None,
                   "is_error": True}
    assert made.transcript()["turns"] == [
        {"content": "", "calls": [["get_order", arguments]], "finish_reason": "tool_calls"}]
    assert made.finish("Done.").strict_label == "malformed_call"


def test_ty2_5_a_call_past_the_limit_is_refused_not_recorded_and_changes_nothing() -> None:
    bundle = task("depth:d1")
    good = list(bundle.reference_calls)
    extra = ("notify_customer", {"order_id": "abcdef", "channel": "email"})
    made = session(bundle, max_calls=len(good))
    for name, arguments in good:
        assert made.call(name, arguments)["is_error"] is False
    assert made.transcript()["turn_limit_hit"] is False
    for tool, arguments in (extra, ("no_such_tool", {}), ("get_order", "not an object")):
        assert made.call(tool, arguments) == {
            "text": f"call limit reached: this task allows {len(good)} tool calls",
            "structured": None, "is_error": True}
    assert made.transcript() == envelope(good, None, True)
    # recorded, the extra write would be a change nobody asked for
    assert judged(bundle, [*good, extra]).strict_label == "collateral_mutation"
    assert made.finish("Done.").label == "passed"


def test_ty2_5_every_call_counts_toward_the_limit_an_unknown_tool_included() -> None:
    made = session(task("depth:d1"), max_calls=2)
    made.call("no_such_tool", {})
    made.call("get_order", "not an object")
    assert made.call("list_channels", {})["text"].startswith("call limit reached")


def test_ty2_5_a_session_allows_32_calls_unless_told() -> None:
    made = session(task("depth:d1"))
    assert made.max_calls == 32
    for _ in range(32):
        assert not made.call("list_channels", {})["text"].startswith("call limit reached")
    assert made.call("list_channels", {})["text"] == (
        "call limit reached: this task allows 32 tool calls")


def test_ty2_5_how_an_attempt_ended_decides_its_outcome() -> None:
    bundle = task("depth:d2")
    good = list(bundle.reference_calls)
    broken = ("no_such_tool", {})
    assert play(bundle, [broken], "Done.")[1].label == "malformed_call"
    assert play(bundle, [broken, *good], "Done.")[1].label == "passed"
    assert play(bundle, [*good, good[0]], None, max_calls=2)[1].label == "turn_limit"
    assert play(bundle, [*good, good[0]], "Done.", max_calls=2)[1].label == "passed"
    assert play(bundle, [*good[:1], good[0], good[1]], "Done.", max_calls=1)[1].label == "wrong_state"
    assert play(bundle, good, None)[1].label == "verifier_error"
    assert play(bundle, [], None)[1].label == "verifier_error"
    assert play(bundle, [], "Done.")[1].label == "wrong_state"


@pytest.mark.parametrize("attempt", range(10))
def test_ty2_5_calls_made_from_many_threads_are_taken_one_at_a_time(attempt: int) -> None:
    """Forty calls from eight threads at a limit of thirty: thirty are recorded, ten refused.  Each
    thread gives way to the others at every function call, so that two calls taken at once are two
    calls past the same count.  Ten attempts, since one can miss the overlap."""
    made = session(task("depth:d1"), max_calls=30)
    gate = threading.Barrier(8)
    said: list[str] = []

    def agent() -> None:
        gate.wait()
        for _ in range(5):
            said.append(made.call("list_channels", {})["text"])

    threading.setprofile(lambda *_: time.sleep(0.00001))
    try:
        threads = [threading.Thread(target=agent) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(60)
    finally:
        threading.setprofile(None)
    assert len(said) == 40
    assert sum(text.startswith("call limit reached") for text in said) == 10
    assert len(made.transcript()["turns"]) == 30


# ---------------------------------------------------------------------------
# TY2.6: the tools, in two shapes
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("arm", ["depth:d1", "similarity:s3", "arguments:a3", "shape:w4"])
def test_ty2_6_the_tools_are_the_tasks_own_in_order_in_each_shape(arm: str) -> None:
    bundle = task(arm)
    made = session(bundle)
    assert made.tools_mcp() == [
        {"name": tool["name"], "description": tool["description"],
         "inputSchema": tool["parameters"]} for tool in bundle.tools]
    assert made.tools_openai() == [
        {"type": "function", "function": {"name": tool["name"], "description": tool["description"],
                                          "parameters": tool["parameters"]}}
        for tool in bundle.tools]
    assert json.loads(json.dumps(made.tools_mcp())) == plain(made.tools_mcp())


def test_ty2_6_changing_a_list_of_tools_changes_neither_the_task_nor_the_session() -> None:
    bundle = task("depth:d1")
    before = plain(list(bundle.tools))
    made = session(bundle)
    made.tools_openai()[0]["function"]["parameters"].clear()
    made.tools_mcp()[0]["inputSchema"].clear()
    assert plain(list(bundle.tools)) == before
    assert made.tools_mcp()[0]["inputSchema"] == bundle.tools[0]["parameters"] != {}


# ---------------------------------------------------------------------------
# TY2.7: finishing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("reply", [None, "", "  ", "\n\t"])
def test_ty2_7_no_text_is_no_reply(reply: str | None) -> None:
    bundle = task("depth:d1")
    made, found = play(bundle, bundle.reference_calls, reply)
    assert found.label == "verifier_error"
    assert made.transcript() == envelope(bundle.reference_calls, None)


def test_ty2_7_a_finished_session_takes_no_call_and_no_second_finish() -> None:
    bundle = task("depth:d1")
    made, _found = play(bundle, bundle.reference_calls, "Done.")
    kept = made.transcript()
    with pytest.raises(RuntimeError):
        made.call("list_channels", {})
    with pytest.raises(RuntimeError):
        made.finish("Done again.")
    assert made.transcript() == kept


def test_ty2_7_two_sessions_on_one_task_share_nothing() -> None:
    bundle = task("depth:d2")
    one, other = session(bundle), session(bundle)
    for name, arguments in bundle.reference_calls:
        one.call(name, arguments)
    assert other.transcript()["turns"] == []
    assert (one.finish("Done.").label, other.finish("Done.").label) == ("passed", "wrong_state")


# ---------------------------------------------------------------------------
# TY2.8: the plan's tasks
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("strictness", STRICTNESSES)
def test_ty2_8_load_tasks_gives_the_tasks_generate_writes_in_plan_order(
    strictness: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = generated(world, monkeypatch, "faults", strictness)
    written = [json.loads(line) for arm in arms_of("faults")
               for line in Path(files[arm]).read_text(encoding="utf-8").splitlines()]
    loaded = module().load_tasks()
    assert isinstance(loaded, list) and len(loaded) == PER_ARM * len(files)
    assert [bundle.task_id for bundle in loaded] == [row["task_id"] for row in written]
    assert [(b.arm_id, b.seed) for b in loaded] == [
        (arm, seed) for arm in arms_of("faults") for seed in seed_list()[:PER_ARM]]
    assert all(isinstance(bundle, module().OwnBundle) for bundle in loaded)


@pytest.mark.parametrize("kind", [str, Path])
def test_ty2_8_the_tool_file_is_found_beside_the_settings_file(
    kind: Any, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    own_folder(world.work / "project")
    loaded = module().load_tasks(kind("project/tasks.toml"))
    assert [b.task_id for b in loaded] == [
        task(arm, place=place).task_id for arm in arms_of("depth")
        for place in range(1, PER_ARM + 1)]


def test_ty2_8_settings_with_no_tools_of_your_own_are_refused_in_one_line(world: World) -> None:
    write_config(world.work / "tasks.toml", ["--tasks-per-level", "1"])
    with pytest.raises(ValueError) as raised:
        module().load_tasks("tasks.toml")
    said = str(raised.value)
    assert "[own]" in said and "\n" not in said, said


# ---------------------------------------------------------------------------
# TY2.9: what the agent is told
# ---------------------------------------------------------------------------


def test_ty2_9_the_opening_messages_are_the_tasks_prompt() -> None:
    lists = 0
    for arm in arm_ids():
        bundle = task(arm)
        made = session(bundle)
        if isinstance(bundle.prompt, str):
            assert made.messages == [{"role": "user", "content": bundle.prompt}], arm
        else:
            lists += 1
            assert made.messages == [dict(message) for message in bundle.prompt], arm
            assert len(made.messages) > 1 and made.messages[0]["role"] == "user"
        assert all(message["role"] != "system" for message in made.messages), arm
        assert (made.system_prompt, made.request) == (bundle.system_prompt, bundle.request), arm
    assert lists == 4  # history above level 0


def test_ty2_9_changing_the_messages_changes_neither_the_task_nor_the_session() -> None:
    """An agent appends to the list it is given."""
    bundle = task("history:t300")
    before = plain(list(bundle.prompt))
    made = session(bundle)
    mine = made.messages
    mine.append({"role": "assistant", "content": "mine"})
    mine[0]["content"] = "changed"
    mine[1].clear()
    assert plain(list(bundle.prompt)) == before and plain(made.messages) == before


def test_ty2_9_a_task_is_named_by_its_arm_and_seed_unless_the_caller_names_it() -> None:
    bundle = task("depth:d2")
    assert session(bundle).task_name == f"depth:d2 seed {bundle.seed}"
    assert session(bundle, task_name="depth:d2 task 1").task_name == "depth:d2 task 1"
    assert session(bundle, max_calls=5).max_calls == 5


# ---------------------------------------------------------------------------
# TY2.10: what the docs promise
# ---------------------------------------------------------------------------


def subsection(text: str, name: str) -> str:
    """The part of `text` under the one subheading that names `name` in backticks."""
    parts = re.split(r"(?m)^(#{3,}\s.*)$", text)
    found = [parts[i + 1] for i in range(1, len(parts), 2) if f"`{name}`" in parts[i]]
    assert len(found) == 1, f"{len(found)} subheadings name `{name}`"
    return found[0]


def first_column(text: str) -> list[str]:
    cells = [line.strip().strip("|").split("|")[0] for line in text.splitlines()
             if line.strip().startswith("|")]
    return [name for cell in cells[2:] for name in re.findall(r"`([A-Za-z_]\w*)`", cell)]


def test_ty2_10_the_docs_list_the_modules_names_and_no_others() -> None:
    text = section(DOCS / "python.md", HEADING)
    named = re.findall(r"`poisson_tasks\.agent_session\.([A-Za-z_]\w*)", text)
    assert set(named) == set(NAMES)
    for name in named:
        assert getattr(module(), name) is not None


@pytest.mark.parametrize("name", list(ATTRIBUTES))
def test_ty2_10_the_docs_list_each_promised_attribute_and_it_resolves(name: str) -> None:
    listed = first_column(subsection(section(DOCS / "python.md", HEADING), name))
    assert len(listed) == len(set(listed)) and set(listed) == set(ATTRIBUTES[name])
    bundle = task("depth:d1")
    held = bundle if name == "OwnBundle" else play(bundle, bundle.reference_calls, "Done.")[1]
    assert isinstance(held, getattr(module(), name))
    for attribute in listed:
        assert hasattr(held, attribute), attribute


def test_ty2_10_the_signatures_are_the_documented_ones() -> None:
    made = inspect.signature(module().ToolSession)
    assert [(p.name, p.kind.name, p.default) for p in made.parameters.values()] == [
        ("task", "POSITIONAL_OR_KEYWORD", inspect.Parameter.empty),
        ("max_calls", "KEYWORD_ONLY", 32), ("task_name", "KEYWORD_ONLY", None)]
    load = inspect.signature(module().load_tasks)
    assert [(p.name, p.default) for p in load.parameters.values()] == [("config", "tasks.toml")]
