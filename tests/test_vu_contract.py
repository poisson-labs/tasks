"""What Tasks relies on in verifiers, one test for each thing, read from the installed verifiers.

Tasks pins one version of verifiers and reaches inside it in one module, `poisson_tasks._wheel`.
When the pin is to move, this file is run on the new version first: a test that fails names what
moved, and what in Tasks leans on it.  So each looks at verifiers itself, never at Tasks' copy of
what verifiers does, and none is skipped.
"""

from __future__ import annotations

import ast
import dataclasses
import importlib
import importlib.metadata
import inspect
import json
import re
import textwrap
import typing
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.fixtures.model_server import FixtureModel
from tests.vu_support import (
    FIXTURES,
    ready_to_run,
    rows_of,
    run_folder,
    settings,
    wheel,
    write,
)

V1 = "verifiers.v1"


def part(name: str) -> Any:
    """The module `name` of verifiers."""
    return importlib.import_module(f"{V1}.{name}")


def source(thing: Any) -> str:
    return textwrap.dedent(inspect.getsource(thing))


def chat() -> Any:
    (found,) = [one for one in part("dialects").DIALECTS if "/chat/completions" in one.routes]
    return found


@pytest.fixture(scope="module")
def row(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    """The row a run of one episode at depth 1 wrote."""
    from poisson_tasks import runs
    from tests.vu_support import plan_in

    work = tmp_path_factory.mktemp("contract")
    with FixtureModel() as model, ready_to_run(tmp_path_factory, work):
        write(work, settings(model.base_url))
        plan = plan_in(work)
        done = runs.run_plan(plan, runs.find_run(plan, "runs"),
                             caps={"spend_usd": 1.0, "tokens": None}, concurrency=1)
        assert done.verdict == "done", done
    (written,) = rows_of(run_folder(work) / "depth-d1")
    yield written


def bundles() -> dict[str, tuple[Any, Any, Any]]:
    """One built-in task and one on a tool file: the bundle, the export's task made straight from
    it, and the taskset that yields it."""
    from poisson_tasks import arms, export, tasks
    from poisson_tasks.own import export as own_export
    from poisson_tasks.own import generator
    from tests import o2_support

    arm = arms.arm_from_id("depth:d1")
    built_in = tasks.generate(arm, 404)
    mapping = {"arm": dataclasses.asdict(arm), "seeds": [404]}
    own_arm = o2_support.arm("faults", 1)
    own = generator.generate(o2_support.petstore(), own_arm, 7)

    class Mine(own_export.OwnTaskset):
        def load(self) -> Iterator[Any]:
            yield own_export.task_from_bundle(own)

    return {
        "built in": (built_in, export.task_from_bundle(built_in), export.ExportTaskset(
            export.ExportTasksetConfig(id="poisson-tasks", **mapping))),
        "on a tool file": (own, own_export.task_from_bundle(own), Mine.__new__(Mine)),
    }


# ---------------------------------------------------------------------------
# a model call
# ---------------------------------------------------------------------------


def test_c1_a_model_call_goes_through_one_of_two_methods_of_the_eval_client() -> None:
    client = part("clients.eval").EvalClient
    sends = {name for owner in client.__mro__[:-1] for name, value in vars(owner).items()
             if inspect.iscoroutinefunction(value) and not name.startswith("_")}
    # the last two send nothing of the run's: a side request no harness of ours makes, and nothing
    assert sends - {"order_request", "close"} == {"get_response", "relay", "relay_aux"}
    relay = inspect.signature(client.relay).parameters
    assert [(name, one.default) for name, one in relay.items()] == [
        ("self", inspect.Parameter.empty), ("dialect", inspect.Parameter.empty),
        ("body", inspect.Parameter.empty), ("session_id", None), ("headers", None)]
    whole = list(inspect.signature(client.get_response).parameters.items())[:5]
    assert [name for name, _ in whole] == ["self", "dialect", "body", "sampling", "session_id"]
    assert whole[4][1].default is None


def test_c2_a_relayed_reply_can_be_wrapped_again_and_is_always_closed() -> None:
    reply = typing.get_type_hints(part("clients.eval").EvalClient.relay)["return"]
    assert dataclasses.is_dataclass(reply)
    assert {"content_type", "chunks", "close"} <= {one.name for one in dataclasses.fields(reply)}
    made: Any = reply(content_type="a", chunks=None, close=None)
    assert dataclasses.replace(made, chunks=1).chunks == 1

    collects = source(part("interception.server")._collect_stream)
    assert "content_type" not in collects, "a reply is read by its events, not by its type"
    closed = [ast.unparse(line) for one in ast.walk(ast.parse(collects))
              if isinstance(one, ast.Try) for line in one.finalbody]
    assert "await reply.close()" in closed


DOCUMENT: dict[str, Any] = {
    "id": "c-1", "object": "chat.completion", "created": 1, "model": "m",
    "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
        "role": "assistant", "content": "Two at once.", "tool_calls": [
            {"index": at, "id": f"call-{at}", "type": "function",
             "function": {"name": name, "arguments": json.dumps({"at": at})}}
            for at, name in enumerate(("first", "second"))]}}],
    "usage": {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14,
              "prompt_tokens_details": {"cached_tokens": 6}},
}


def test_c3_a_stream_is_assembled_by_the_dialects_own_parser_event_by_event() -> None:
    dialect = chat()
    ends = part("dialects.base").is_sse_done_event
    choice = DOCUMENT["choices"][0]
    head = {**DOCUMENT, "object": "chat.completion.chunk"}
    del head["usage"]
    on_the_wire = [
        {**head, "choices": [{"index": 0, "delta": choice["message"], "finish_reason": None}]},
        {**head, "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]},
        {**head, "choices": [], "usage": DOCUMENT["usage"]},
    ]
    events = [b"data: " + json.dumps(one).encode() + b"\n\n" for one in on_the_wire]
    events.append(b"data: [DONE]\n\n")
    assert [bool(dialect.is_terminal_event(event)) for event in events] == [
        False, False, False, True]

    def fed(some: list[bytes]) -> Any:
        parser = dialect.stream_parser()
        assert hasattr(parser, "on_done")
        for event in some:
            if parser.on_done is not None and ends(event):
                parser.on_done()
            parser.feed(event)
        return parser.finish()

    whole = dialect.parse_response(dialect.validate_response(DOCUMENT))
    assert len(whole.message.tool_calls) == 2
    assert whole.usage.prompt_tokens + whole.usage.cached_input_tokens == 10
    # the provider's own events, and the events verifiers makes of a whole answer
    for stream in (events, list(dialect.stream_events(DOCUMENT))):
        made = fed(stream)
        assert (made.message, made.finish_reason, made.usage) == (
            whole.message, whole.finish_reason, whole.usage)
    # a stream cut right after its usage has been told of the usage: that call was billed
    assert fed(events[:3]).usage == whole.usage
    assert fed(events[:2]).usage is None


def test_c9_the_token_limit_is_folded_into_max_tokens() -> None:
    """The day this fails, the half of `_wheel.request_as_before` that puts it back may go."""
    held = part("configs.sampling").SamplingConfig(extra_body={"max_completion_tokens": 7})
    assert held.max_tokens == 7


# ---------------------------------------------------------------------------
# a task and its saved row
# ---------------------------------------------------------------------------


def test_c4_a_tasks_key_is_the_generators_id_and_a_saved_row_carries_it(
    row: dict[str, Any],
) -> None:
    made = bundles()
    for name, (bundle, task, _) in made.items():
        assert task.key == bundle.task_id, name
    assert row["task"]["key"] == made["built in"][0].task_id


def test_c5_a_tasks_hash_is_not_that_and_moves_when_a_taskset_yields_the_task() -> None:
    """The day the two hashes agree again, read why Tasks matches rows by key before changing it."""
    _, straight, taskset = bundles()["built in"]
    (yielded,) = part("taskset").Taskset.__iter__(taskset)
    assert yielded.key == straight.key
    assert yielded.hash != straight.hash


def old_rows() -> list[dict[str, Any]]:
    return [one for path in sorted((FIXTURES / "lr" / "run-0.4.2").glob("*/traces.jsonl"))
            for one in rows_of(path.parent)]


def refused_for(one: dict[str, Any]) -> set[tuple[Any, ...]]:
    """What verifiers names when it refuses the row: the last two steps to each field."""
    from pydantic import ValidationError

    with pytest.raises(ValidationError) as error:
        part("episode").WireEpisode.model_validate(one)
    return {tuple(found["loc"][-2:]) for found in error.value.errors()}


def test_c8_a_row_of_verifiers_0_3_1_is_refused_for_its_two_retry_filters_alone() -> None:
    rows = old_rows()
    assert rows
    for one in rows:
        assert refused_for(one) == {("retries", "include"), ("retries", "exclude")}
        read = wheel().as_written_today(json.loads(json.dumps(one)))
        assert part("episode").WireEpisode.model_validate(read).ok == one["ok"]
    named = json.loads(json.dumps(rows[0]))
    named["traces"][0]["agent"]["config"]["retries"]["include"] = ["x"]
    assert ("retries", "include") in refused_for(wheel().as_written_today(named))


def test_c20_a_saved_row_names_the_verifiers_that_made_it(row: dict[str, Any]) -> None:
    assert row["traces"][0]["verifiers"]["version"] == importlib.metadata.version("verifiers")


# ---------------------------------------------------------------------------
# a run's settings
# ---------------------------------------------------------------------------


def test_c6_a_runs_settings_are_runner_config_which_refuses_push(tmp_path: Path) -> None:
    from pydantic import ValidationError

    from poisson_tasks import runs
    from tests.vu_support import plan_in

    write(tmp_path, settings("http://127.0.0.1:9/v1"))
    plan = plan_in(tmp_path)
    mapping = runs.verifiers_config(plan, plan.arms[0])
    kind = part("configs.cli.run").RunnerConfig
    assert kind.model_validate(mapping).model == "fixture-reference"
    for value in (False, True):
        with pytest.raises(ValidationError) as error:
            kind.model_validate({**mapping, "push": value})
        assert [found["loc"] for found in error.value.errors()] == [("push",)]


def test_c7_the_settings_a_run_saves_are_at_configs_resolved_eval_json(tmp_path: Path) -> None:
    from pydantic import BaseModel

    class Held(BaseModel):
        kept: int = 3

    part("cli.output").save_config(Held(), tmp_path)
    saved = tmp_path / "configs" / "resolved" / "eval.json"
    assert json.loads(saved.read_text(encoding="utf-8")) == {"kept": 3}


def test_c12_an_agent_can_be_told_to_take_no_checkpoints() -> None:
    kind = importlib.import_module(V1).AgentConfig
    assert "checkpoint" in kind.model_fields
    assert kind(checkpoint=None).checkpoint is None


# ---------------------------------------------------------------------------
# the harness
# ---------------------------------------------------------------------------


def test_c10_the_harness_program_asks_for_six_packages() -> None:
    program = part("harnesses.utils.launch").CHAT_PROGRAM
    (asked,) = re.findall(r"^# dependencies = (\[.*\])$", program, re.MULTILINE)
    assert len(json.loads(asked)) == 6, asked


def test_c11_verifiers_looks_for_a_good_uv_before_it_installs_one() -> None:
    text = part("runtimes.base")._ENSURE_UV
    before, defined, after = text.partition("uv_supports_scripts() { ")
    assert defined and "pip" not in before and "curl" not in before
    _, closed, then = after.partition("}; ")
    assert closed and re.match(r"uv_supports_scripts\s*\|\|", then), then


def test_c17_a_task_hands_the_harness_an_environment_that_is_not_traced() -> None:
    task = importlib.import_module(V1).Task
    assert "runtime_env" in vars(task)
    straight = bundles()["built in"][1]
    assert task.runtime_env(straight) == {}
    runtime = part("runtimes.runtime").Runtime
    assert "UV_CACHE_DIR" in source(runtime.prepare_uv_script)
    assert "TMPDIR" in source(runtime.temp_path)


def test_c18_the_prepared_harness_programs_are_remembered_in_one_module() -> None:
    """The tests' own support moves and empties these between tests, and does nothing where the
    module is not loaded, so a move of the names shows here and not as a later test's lost
    harness."""
    from tests.fd5_support import HARNESS_MEMORY

    module = part("runtimes.backends.subprocess")
    assert module.__name__ == HARNESS_MEMORY
    assert isinstance(module.CACHE_DIR, Path)
    for name in ("_UV_INTERPRETERS", "_UV_LOCKS", "_UV_BOOTSTRAP_LOCKS"):
        assert isinstance(getattr(module, name), dict), name
    assert isinstance(module._UV_READY, set)
    scripts = module.SubprocessBackend.scripts_dir
    assert isinstance(scripts, str) and Path(scripts).is_relative_to(module.CACHE_DIR)


def test_c19_the_words_of_a_context_refusal_are_the_words_tasks_counts_by() -> None:
    theirs = part("harnesses.utils.compaction").CONTEXT_OVERFLOW_MARKERS
    assert isinstance(theirs, tuple) and all(isinstance(word, str) for word in theirs)
    assert theirs == wheel().CONTEXT_OVERFLOW_MARKERS
    trace = importlib.import_module(V1).Trace
    # the day a stop has that name again, read how Tasks counts these episodes
    assert "context_length" not in source(trace.is_truncated.fget)


# ---------------------------------------------------------------------------
# what is installed, and what it is called
# ---------------------------------------------------------------------------


def test_c13_verifiers_needs_the_mcp_and_the_openai_the_install_line_goes_by() -> None:
    from packaging.requirements import Requirement

    from poisson_tasks import _extra_line

    asked = {one.name: one.specifier for one in map(
        Requirement, importlib.metadata.requires("verifiers") or ()) if one.marker is None}
    assert str(asked["mcp"]) == f"=={_extra_line.VERIFIERS_MCP}"
    below = _extra_line.VERIFIERS_OPENAI_BELOW
    assert asked["openai"].contains(f"{below - 1}.99999")
    assert not asked["openai"].contains(f"{below}.0.0")


def test_c14_the_program_is_vf_run() -> None:
    scripts = {one.name: one.value for one in importlib.metadata.distribution(
        "verifiers").entry_points if one.group == "console_scripts"}
    assert scripts["vf-run"] == f"{V1}.cli.run:main"
    assert "eval" not in scripts


PUBLIC = (
    "AgentConfig", "AssistantMessage", "Env", "EvalClientConfig", "Messages", "ModelContext",
    "SamplingConfig", "SingleAgentEnvConfig", "State", "Task", "TaskConfig", "TaskData", "Taskset",
    "TasksetConfig", "ToolCall", "ToolMessage", "Toolset", "ToolsetConfig", "Trace", "Usage",
    "metric", "reward", "tool", "resolve_env_config", "load_taskset",
)
METHODS = {"Env": ("run_slot", "slots", "serving", "complete"), "Toolset": ("register",)}


def test_c15_the_public_names_tasks_uses_are_there() -> None:
    public = importlib.import_module(V1)
    assert [name for name in PUBLIC if not hasattr(public, name)] == []
    for owner, names in METHODS.items():
        for name in names:
            assert callable(getattr(getattr(public, owner), name)), (owner, name)
    assert callable(part("episode").Episode.record_run)


def test_c16_the_server_class_of_mcp_2_and_a_result_built_by_its_wire_names() -> None:
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.tools import Tool
    from mcp.types import CallToolResult, TextContent

    # what verifiers hands a tool server of ours to register its tools on
    assert "from mcp.server.mcpserver import MCPServer" in inspect.getsource(part("mcp.toolset"))
    handed = inspect.signature(importlib.import_module(V1).Toolset.register).parameters["mcp"]
    assert "MCPServer" in str(handed.annotation)
    assert isinstance(MCPServer, type) and isinstance(Tool, type)
    made: Any = CallToolResult(content=[TextContent(type="text", text="no")], isError=True,
                               structuredContent={"code": 7})
    assert made.is_error is True and made.structured_content == {"code": 7}
    written = made.model_dump(by_alias=True)
    assert (written["isError"], written["structuredContent"]) == (True, {"code": 7})
