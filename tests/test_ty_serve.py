"""`poisson-tasks serve`: one own-tools task's simulated tools, served over MCP to any agent.

What the command must do, each test naming the rule it holds (TY3.1 to TY3.9):

- **TY3.1** Over stdio and over `--http`, `tools/list` is the session's `tools_mcp()`, the task's
  reference calls get its reference answers, and the record `--record` writes is judged `passed`
  by `verify --reply Done.` and `verifier_error` without a reply.  The tests run on the `mcp`
  their lane installs: lane V holds `mcp` 1, lane P `mcp` 2.
- **TY3.2** Each answer's `isError` and `structuredContent` are the simulator's, for tools read
  from an OpenAI tools file, an MCP listing and an OpenAPI document; no tool is listed with an
  `outputSchema`.
- **TY3.3** Every internet socket the command binds is on 127.0.0.1, and nothing it does looks up
  or connects to another machine; a request whose `Host` names another machine is refused and
  reaches no tool; the address answers with no redirect; there is no `--host`.
- **TY3.4** The client closing stdio ends it with 0, SIGTERM with 0, Ctrl-C with 130, and the
  record is written each time, holding the calls as they were made and nothing else.  An MCP
  `DELETE` ends one connection, not the server.
- **TY3.5** A folder without `[own]`, or a tasks file of built-in tasks, is refused, exit 1, in one
  line that names tasks made from your own tools.
- **TY3.6** Two MCP connections to one `serve --http` act on one task's state.
- **TY3.7** Over stdio, standard output carries MCP and nothing else, in every ending; over
  `--http` its one line is `serving  <url>`, or with `--json` one document; `--json` without
  `--http` is a wrong command line; a refusal and a failure before serving print the verb's
  document under `--http --json`.
- **TY3.8** `--record`, `--force` and `--port` follow the options' table; with no `--record`
  nothing is written.
- **TY3.9** A call to a tool the task does not have, and arguments that break a tool's schema,
  reach the session, are answered as the session answers them and are in the record; a call
  past the task's allowance is refused and marks the limit.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import World, world, write_config
from tests.ty_serve_support import (
    DEFAULT_CALLS,
    SCHEMA,
    TRANSCRIPT,
    URL,
    Serving,
    call_of,
    client_http,
    client_stdio,
    depth_arms,
    folder,
    free_port,
    hold_a_port,
    initialize_body,
    judged,
    plan_task,
    post,
    recorded_calls,
    reference,
    serve_once,
    session_of,
    task_name,
    tasks_file,
    tools_of,
)
from tests.ty_support import call, seed_list

__all__ = ["world"]

TRANSPORTS = ("stdio", "http")
ENDINGS = (("stdio", "close", 0), ("stdio", "SIGTERM", 0), ("stdio", "SIGINT", 130),
           ("http", "SIGTERM", 0), ("http", "SIGINT", 130))
"""What ends `serve`, over which transport, and the exit code."""


def _named(arm: str, place: int) -> list[str]:
    return ["--arm", arm, "--task", str(place)]


def _played(session: Any, calls: list[tuple[str, Any]]) -> list[dict[str, Any]]:
    return [session.call(name, arguments) for name, arguments in calls]


def _the_reference_over_http(url: str, bundle: Any) -> tuple[list[Any], list[dict[str, Any]]]:
    async def body(session: Any) -> tuple[list[Any], list[dict[str, Any]]]:
        tools = await tools_of(session)
        answers = [await call_of(session, name, arguments) for name, arguments in reference(bundle)]
        return tools, answers

    found: tuple[list[Any], list[dict[str, Any]]] = client_http(url, body)
    return found


def _the_reference_over_stdio(serving: Serving, bundle: Any) -> tuple[list[Any], list[Any]]:
    serving.handshake()
    tools = serving.tools()
    return tools, [serving.call_tool(name, arguments) for name, arguments in reference(bundle)]


# ---------------------------------------------------------------------------
# TY3.1: the tools, the reference and the record, over both transports
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("transport", TRANSPORTS)
@pytest.mark.parametrize("which", ["depth:d2 task 1", "deepest task 3"])
def test_ty3_1_the_official_client_gets_the_sessions_tools_and_the_reference_answers(
    transport: str, which: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder(world)
    arm = "depth:d2" if which.startswith("depth:d2") else depth_arms(world)[-1]
    place = int(which.rsplit(" ", 1)[1])
    bundle = plan_task(world, arm, place)
    record = world.work / "attempt.json"
    argv = [*_named(arm, place), "--record", str(record)]

    async def body(session: Any) -> tuple[list[Any], list[dict[str, Any]]]:
        tools = await tools_of(session)
        answers = [await call_of(session, name, arguments) for name, arguments in reference(bundle)]
        return tools, answers

    if transport == "http":
        serving = Serving([*argv, "--http"], world, record=record)
        tools, answers = client_http(serving.url(), body)
        ended = serving.end("SIGTERM")
        assert ended.code == 0, ended
    else:
        (tools, answers), ended = client_stdio(argv, world, body, record=record)
    assert tools == session_of(bundle).tools_mcp()
    assert [answer["text"] for answer in answers] == list(bundle.reference_observations)
    assert ended.record is not None, ended
    assert recorded_calls(ended.record) == reference(bundle)
    assert judged(world, monkeypatch, record, _named(arm, place), "Done.") == (0, "passed")
    assert judged(world, monkeypatch, record, _named(arm, place), None) == (4, "verifier_error")


@pytest.mark.parametrize("arm_index", [0, 1, -1])
def test_ty3_1_over_stdio_by_hand_every_arm_answers_as_the_session_does(
    arm_index: int, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same over stdio with JSON-RPC written by hand, so what is on the wire is seen as it
    was sent: each level's first task, played to the end and closed by the client."""
    folder(world)
    arm = depth_arms(world)[arm_index]
    bundle = plan_task(world, arm, 1)
    record = world.work / "attempt.json"
    serving = Serving([*_named(arm, 1), "--record", str(record)], world, record=record)
    tools, answers = _the_reference_over_stdio(serving, bundle)
    ended = serving.end("close")
    assert ended.code == 0, ended
    assert tools == session_of(bundle).tools_mcp()
    assert answers == _played(session_of(bundle), reference(bundle))
    assert [answer["text"] for answer in answers] == list(bundle.reference_observations)
    assert recorded_calls(ended.record) == reference(bundle)
    assert judged(world, monkeypatch, record, _named(arm, 1), "Done.") == (0, "passed")


def test_ty3_1_serve_names_a_task_as_verify_does(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--arm` with `--task` or `--seed`, and `--tasks FILE --task N`, name the same task."""
    folder(world)
    bundle = plan_task(world, "depth:d2", 2)
    ran = call(["generate"], monkeypatch)
    assert ran.code == 0, ran
    ways = [_named("depth:d2", 2), ["--arm", "depth:d2", "--seed", str(seed_list()[1])],
            ["--tasks", "tasks/depth-d2.jsonl", "--task", "2"]]
    for named in ways:
        serving = Serving([*named, "--http", "--json"], world)
        found = serving.document()
        serving.end("SIGTERM")
        assert found["task_id"] == bundle.task_id, (named, found)


# ---------------------------------------------------------------------------
# TY3.2: the answers' error flag and structure, for each tool format
# ---------------------------------------------------------------------------

SHAPES = ("openai", "mcp", "openapi-3.0", "openapi-3.1")
ARMS = (("depth", 2), ("faults", 1), ("timeouts", 1), ("baddata", 1))


def _shape_tasks(shape: str) -> list[Any]:
    from tests.o2_support import acme, acme_flows, make

    return [make(acme(shape), knob, level, flows=acme_flows(shape)) for knob, level in ARMS]


def _everything(bundle: Any) -> list[tuple[str, Any]]:
    """The reference calls, then every wrong answer's calls, as one long attempt: each call's
    answer then depends on the state the calls before it left."""
    calls = reference(bundle)
    for name in sorted(bundle.negative_controls):
        calls += [(tool, json.loads(json.dumps(dict(arguments))))
                  for tool, arguments in bundle.negative_controls[name]
                  if isinstance(arguments, Mapping)]
    return calls


@pytest.mark.parametrize("shape", SHAPES)
def test_ty3_2_each_answers_error_flag_and_structure_are_the_simulators(
    shape: str, world: World
) -> None:
    bundles = _shape_tasks(shape)
    tasks_file(world.work / "own.jsonl", bundles)
    seen: set[tuple[bool, bool]] = set()
    for place, bundle in enumerate(bundles, start=1):
        calls = _everything(bundle)
        serving = Serving(["--tasks", "own.jsonl", "--task", str(place), "--http"], world)

        async def body(session: Any, calls: list[tuple[str, Any]] = calls) -> Any:
            return await tools_of(session), [await call_of(session, n, a) for n, a in calls]

        tools, answers = client_http(serving.url(), body)
        serving.end("SIGTERM")
        assert all("outputSchema" not in tool for tool in tools), tools
        assert answers == _played(session_of(bundle), calls), (shape, bundle.arm_id)
        seen |= {(answer["structured"] is not None, answer["is_error"]) for answer in answers}
    if shape == "mcp":
        assert (True, False) in seen and (False, True) in seen, seen
    else:
        assert {structured for structured, _ in seen} == {False}, seen


def test_ty3_2_on_the_wire_no_tool_has_an_output_schema_and_an_mcp_answer_keeps_its_structure(
    world: World
) -> None:
    """Over stdio, read as sent: no `outputSchema` key in `tools/list`, and an MCP tool's answer
    carries `structuredContent` and its error flag."""
    bundles = _shape_tasks("mcp")
    tasks_file(world.work / "own.jsonl", bundles)
    faults = 2
    bundle = bundles[faults - 1]
    serving = Serving(["--tasks", "own.jsonl", "--task", str(faults)], world)
    serving.handshake()
    listed = serving.rpc("tools/list")["result"]["tools"]
    raw = [serving.rpc("tools/call", {"name": name, "arguments": arguments})["result"]
           for name, arguments in _everything(bundle)]
    serving.end("close")
    assert all("outputSchema" not in tool for tool in listed), listed
    wanted = _played(session_of(bundle), _everything(bundle))
    assert [bool(result.get("isError", False)) for result in raw] == [
        answer["is_error"] for answer in wanted]
    assert [result.get("structuredContent") for result in raw] == [
        answer["structured"] for answer in wanted]
    assert any(answer["structured"] is not None for answer in wanted)
    assert any(answer["is_error"] for answer in wanted)


# ---------------------------------------------------------------------------
# TY3.3: loopback only
# ---------------------------------------------------------------------------


def _internet_binds(ended: Any) -> list[list[Any]]:
    return [event for event in ended.events
            if event[0] == "bind" and event[1] in ("AF_INET", "AF_INET6")]


def _off_the_machine(ended: Any) -> list[list[Any]]:
    from tests.ty_serve_child import _loopback

    out = []
    for event in ended.events:
        if event[0] == "getaddrinfo" and event[1] != "None" and not _loopback(event[1]):
            out.append(event)
        if event[0] == "connect" and event[1] in ("AF_INET", "AF_INET6") and not _loopback(
                event[2][0]):
            out.append(event)
    return out


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_ty3_3_every_internet_socket_is_bound_on_127_0_0_1_and_nothing_leaves_the_machine(
    transport: str, world: World
) -> None:
    folder(world)
    bundle = plan_task(world, "depth:d2", 1)
    if transport == "http":
        serving = Serving([*_named("depth:d2", 1), "--http"], world)
        _the_reference_over_http(serving.url(), bundle)
        ended = serving.end("SIGTERM")
        binds = _internet_binds(ended)
        assert binds, f"no bind was recorded\n{ended.events}"
    else:
        serving = Serving(_named("depth:d2", 1), world)
        _the_reference_over_stdio(serving, bundle)
        ended = serving.end("close")
        binds = _internet_binds(ended)
    assert ended.code == 0, ended
    assert [event for event in binds if event[1] != "AF_INET" or event[2][0] != "127.0.0.1"] == []
    assert _off_the_machine(ended) == []


def test_ty3_3_a_request_naming_another_host_is_refused_and_reaches_no_tool(world: World) -> None:
    folder(world)
    bundle = plan_task(world, "depth:d2", 1)
    record = world.work / "attempt.json"
    serving = Serving([*_named("depth:d2", 1), "--http", "--record", str(record)], world,
                      record=record)
    url = serving.url()
    port = URL.match(url).group(1)  # type: ignore[union-attr]
    status, _, _ = post(url, initialize_body(), host="tasks.example.com")
    assert 400 <= status < 500, status
    status, headers, _ = post(url, initialize_body(), host=f"127.0.0.1:{port}")
    assert status == 200, status
    session_id = {k.lower(): v for k, v in headers.items()}.get("mcp-session-id")
    name, arguments = reference(bundle)[0]
    status, _, _ = post(url, {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                              "params": {"name": name, "arguments": arguments}},
                        host="tasks.example.com", session_id=session_id)
    assert 400 <= status < 500, status
    ended = serving.end("SIGTERM")
    assert ended.code == 0, ended
    assert recorded_calls(ended.record) == []


def test_ty3_3_the_address_is_answered_with_no_redirect(world: World) -> None:
    folder(world)
    serving = Serving([*_named("depth:d2", 1), "--http"], world)
    url = serving.url()
    status, _, _ = post(url, initialize_body())
    serving.end("SIGTERM")
    assert status == 200, status


def test_ty3_3_there_is_no_host_option(world: World) -> None:
    folder(world)
    ended = serve_once([*_named("depth:d2", 1), "--http", "--host", "0.0.0.0"], world)
    assert ended.code == 2, ended
    assert ended.out == "", ended
    assert any("--host" in line for line in ended.err_lines if line.startswith("error: ")), ended


# ---------------------------------------------------------------------------
# TY3.4: how it ends, and the record
# ---------------------------------------------------------------------------


def _start(transport: str, argv: list[str], world: World, record: Path | None) -> Serving:
    return Serving([*argv, *(["--http"] if transport == "http" else [])], world, record=record)


def _play(serving: Serving, transport: str, calls: list[tuple[str, Any]]) -> list[Any]:
    if transport == "http":
        async def body(session: Any) -> list[Any]:
            return [await call_of(session, name, arguments) for name, arguments in calls]

        found: list[Any] = client_http(serving.url(), body)
        return found
    serving.handshake()
    return [serving.call_tool(name, arguments) for name, arguments in calls]


@pytest.mark.parametrize(("transport", "how", "code"), ENDINGS,
                         ids=[f"{t}-{h}" for t, h, _ in ENDINGS])
def test_ty3_4_each_ending_has_its_exit_code_and_writes_the_record(
    transport: str, how: str, code: int, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder(world)
    bundle = plan_task(world, "depth:d2", 1)
    record = world.work / "attempt.json"
    serving = _start(transport, [*_named("depth:d2", 1), "--record", str(record)], world, record)
    _play(serving, transport, reference(bundle))
    ended = serving.end(how)
    assert ended.code == code, ended
    assert ended.record is not None, f"no record after {how}\n{ended}"
    assert set(ended.record) == {"schema", "turns", "turn_limit_hit"}, ended.record
    assert ended.record["turn_limit_hit"] is False
    assert recorded_calls(ended.record) == reference(bundle)
    assert judged(world, monkeypatch, record, _named("depth:d2", 1), "Done.") == (0, "passed")
    assert "nothing was written" not in ended.out + ended.err, ended


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_ty3_4_an_attempt_that_made_no_call_is_recorded_with_no_turns(
    transport: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder(world)
    record = world.work / "attempt.json"
    serving = _start(transport, [*_named("depth:d2", 1), "--record", str(record)], world, record)
    if transport == "http":
        serving.url()
    else:
        serving.handshake()
    ended = serving.end("SIGTERM")
    assert ended.code == 0, ended
    assert ended.record == {"schema": TRANSCRIPT, "turns": [], "turn_limit_hit": False}
    assert judged(world, monkeypatch, record, _named("depth:d2", 1), None) == (4, "verifier_error")


def test_ty3_4_an_mcp_delete_ends_one_connection_not_the_server(world: World) -> None:
    """Each client below leaves with a `DELETE`; the server serves the next one, and ends only
    on its signal."""
    folder(world)
    bundle = plan_task(world, "depth:d2", 1)
    record = world.work / "attempt.json"
    serving = Serving([*_named("depth:d2", 1), "--http", "--record", str(record)], world,
                      record=record)
    url = serving.url()
    for name, arguments in reference(bundle):
        async def body(session: Any, name: str = name, arguments: Any = arguments) -> Any:
            return await call_of(session, name, arguments)

        client_http(url, body)
        assert serving.proc.poll() is None, "the server ended when a connection did"
    ended = serving.end("SIGTERM")
    assert ended.code == 0, ended
    assert recorded_calls(ended.record) == reference(bundle)


# ---------------------------------------------------------------------------
# TY3.5: own-tools tasks only
# ---------------------------------------------------------------------------


def _built_in_folder(world: World) -> None:
    write_config(world.work / "tasks.toml", ["--recipe", "custom", "--knob", "depth",
                                             "--tasks-per-level", "1"])


def _refused_for_built_in(ended: Any) -> None:
    errors = [line for line in ended.err_lines if line.startswith("error: ")]
    assert ended.code == 1, ended
    assert len(errors) == 1, ended
    assert "own" in errors[0] and "tools" in errors[0], errors[0]


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_ty3_5_a_folder_without_own_tools_is_refused_in_one_line(
    transport: str, world: World
) -> None:
    _built_in_folder(world)
    ended = serve_once([*_named("depth:d1", 1), *(["--http"] if transport == "http" else [])],
                       world)
    _refused_for_built_in(ended)
    assert ended.out == "", ended


def test_ty3_5_a_tasks_file_of_built_in_tasks_is_refused_in_one_line(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _built_in_folder(world)
    ran = call(["generate"], monkeypatch)
    assert ran.code == 0, ran
    made = sorted((world.work / "tasks").glob("*.jsonl"))[0]
    ended = serve_once(["--tasks", str(made), "--task", "1", "--http"], world)
    _refused_for_built_in(ended)
    assert ended.out == "", ended


# ---------------------------------------------------------------------------
# TY3.6: one state across connections
# ---------------------------------------------------------------------------


def test_ty3_6_two_connections_open_at_once_act_on_one_tasks_state(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    import anyio

    folder(world)
    bundle = plan_task(world, "depth:d2", 1)
    calls = reference(bundle)
    assert len(calls) >= 2, calls
    record = world.work / "attempt.json"
    serving = Serving([*_named("depth:d2", 1), "--http", "--record", str(record)], world,
                      record=record)
    url = serving.url()

    async def go() -> list[dict[str, Any]]:
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        from tests.ty_serve_support import _timeout

        async with streamable_http_client(url) as first, streamable_http_client(url) as second:
            async with ClientSession(first[0], first[1], read_timeout_seconds=_timeout()) as one, \
                    ClientSession(second[0], second[1], read_timeout_seconds=_timeout()) as two:
                await one.initialize()
                await two.initialize()
                answers = []
                for index, (name, arguments) in enumerate(calls):
                    session = one if index % 2 == 0 else two
                    answers.append(await call_of(session, name, arguments))
                return answers

    answers = anyio.run(go)
    ended = serving.end("SIGTERM")
    assert [answer["text"] for answer in answers] == list(bundle.reference_observations)
    assert recorded_calls(ended.record) == calls
    assert judged(world, monkeypatch, record, _named("depth:d2", 1), "Done.") == (0, "passed")


# ---------------------------------------------------------------------------
# TY3.7: what it prints
# ---------------------------------------------------------------------------


def _mcp_lines_only(out: str) -> None:
    for line in out.splitlines():
        held = json.loads(line)
        assert isinstance(held, dict) and held.get("jsonrpc") == "2.0", line


@pytest.mark.parametrize("how", ["close", "SIGTERM", "SIGINT"])
def test_ty3_7_over_stdio_standard_output_carries_mcp_and_nothing_else(
    how: str, world: World
) -> None:
    folder(world)
    bundle = plan_task(world, "depth:d2", 1)
    record = world.work / "attempt.json"
    serving = Serving([*_named("depth:d2", 1), "--record", str(record), "--show-request"],
                      world, record=record)
    _the_reference_over_stdio(serving, bundle)
    ended = serving.end(how)
    assert ended.out, ended
    _mcp_lines_only(ended.out)
    assert ended.record is not None, ended
    assert bundle.request in ended.err, ended


@pytest.mark.parametrize("how", ["SIGTERM", "SIGINT"])
def test_ty3_7_over_http_standard_output_is_the_serving_line_alone(how: str, world: World) -> None:
    folder(world)
    bundle = plan_task(world, "depth:d2", 1)
    serving = Serving([*_named("depth:d2", 1), "--http"], world)
    url = serving.url()
    _the_reference_over_http(url, bundle)
    ended = serving.end(how)
    assert ended.out == f"serving  {url}\n", ended


@pytest.mark.parametrize("recorded", [True, False], ids=["record", "no-record"])
def test_ty3_7_http_json_prints_one_document_once_the_port_is_open(
    recorded: bool, world: World
) -> None:
    folder(world)
    bundle = plan_task(world, "depth:d2", 3)
    record = world.work / "attempt.json"
    argv = [*_named("depth:d2", 3), "--http", "--json",
            *(["--record", str(record)] if recorded else [])]
    serving = Serving(argv, world, record=record)
    found = serving.document()
    status, _, _ = post(found["url"], initialize_body())
    ended = serving.end("SIGTERM")
    assert ended.code == 0, ended
    assert status == 200
    assert json.loads(ended.out) == found, ended
    assert found["schema"] == SCHEMA and found["verdict"] == "serving", found
    assert isinstance(found["sentence"], str) and found["sentence"], found
    assert URL.match(found["url"]), found
    assert found["task"] == task_name(bundle, 3), found
    assert found["task_id"] == bundle.task_id, found
    assert found["max_calls"] == DEFAULT_CALLS, found
    assert found["record"] == (str(record) if recorded else None), found


def test_ty3_7_json_without_http_is_a_wrong_command_line(world: World) -> None:
    folder(world)
    ended = serve_once([*_named("depth:d2", 1), "--json"], world)
    errors = [line for line in ended.err_lines if line.startswith("error: ")]
    assert ended.code == 2, ended
    assert ended.out == "", ended
    assert len(errors) == 1 and "--http" in errors[0], ended


def test_ty3_7_a_refusal_under_http_json_prints_the_refused_document(world: World) -> None:
    _built_in_folder(world)
    ended = serve_once([*_named("depth:d1", 1), "--http", "--json"], world)
    assert ended.code == 1, ended
    found = json.loads(ended.out)
    assert found["schema"] == SCHEMA and found["verdict"] == "refused", found


@pytest.mark.parametrize("transport", ["stdio", "http", "http-json"])
def test_ty3_7_an_unexpected_failure_before_serving_is_stopped_exit_3(
    transport: str, world: World
) -> None:
    folder(world)
    extra = {"stdio": [], "http": ["--http"], "http-json": ["--http", "--json"]}[transport]
    ended = serve_once([*_named("depth:d2", 1), *extra], world, break_session=True)
    assert ended.code == 3, ended
    assert any(line.startswith("error: ") and "unexpected failure" in line
               for line in ended.err_lines), ended
    if transport == "http-json":
        found = json.loads(ended.out)
        assert found["schema"] == SCHEMA and found["verdict"] == "stopped", found
    else:
        assert ended.out == "", ended


def test_ty3_7_show_request_prints_the_system_text_and_the_request_on_standard_error(
    world: World
) -> None:
    folder(world)
    bundle = plan_task(world, "depth:d2", 1)
    serving = Serving([*_named("depth:d2", 1), "--http", "--show-request"], world)
    url = serving.url()
    ended = serving.end("SIGTERM")
    assert ended.out == f"serving  {url}\n", ended
    assert bundle.system_prompt in ended.err and bundle.request in ended.err, ended


# ---------------------------------------------------------------------------
# TY3.8: --record, --force and --port
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_ty3_8_an_existing_record_is_refused_without_force_before_serving(
    transport: str, world: World
) -> None:
    folder(world)
    record = world.work / "attempt.json"
    record.write_text("kept\n", encoding="utf-8")
    ended = serve_once([*_named("depth:d2", 1), "--record", str(record),
                        *(["--http"] if transport == "http" else [])], world)
    errors = [line for line in ended.err_lines if line.startswith("error: ")]
    assert ended.code == 1, ended
    assert ended.out == "" and len(errors) == 1, ended
    assert "--force" in ended.err, ended
    assert record.read_text(encoding="utf-8") == "kept\n"


def test_ty3_8_force_writes_over_the_record(world: World) -> None:
    folder(world)
    bundle = plan_task(world, "depth:d2", 1)
    record = world.work / "attempt.json"
    record.write_text("kept\n", encoding="utf-8")
    serving = Serving([*_named("depth:d2", 1), "--http", "--record", str(record), "--force"],
                      world, record=record)
    _the_reference_over_http(serving.url(), bundle)
    ended = serving.end("SIGTERM")
    assert ended.code == 0, ended
    assert recorded_calls(ended.record) == reference(bundle)


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_ty3_8_a_record_in_a_folder_that_does_not_exist_is_refused_before_serving(
    transport: str, world: World
) -> None:
    folder(world)
    record = world.work / "missing" / "attempt.json"
    ended = serve_once([*_named("depth:d2", 1), "--record", str(record),
                        *(["--http"] if transport == "http" else [])], world)
    errors = [line for line in ended.err_lines if line.startswith("error: ")]
    assert ended.code == 1, ended
    assert ended.out == "" and len(errors) == 1, ended
    assert not (world.work / "missing").exists()


def test_ty3_8_port_without_http_is_a_wrong_command_line(world: World) -> None:
    folder(world)
    ended = serve_once([*_named("depth:d2", 1), "--port", str(free_port())], world)
    errors = [line for line in ended.err_lines if line.startswith("error: ")]
    assert ended.code == 2, ended
    assert ended.out == "" and len(errors) == 1, ended
    assert "--port" in errors[0] and "--http" in errors[0], errors


@pytest.mark.parametrize("port", ["-1", "65536", "http"])
def test_ty3_8_a_port_outside_0_to_65535_is_a_wrong_command_line(
    port: str, world: World
) -> None:
    folder(world)
    ended = serve_once([*_named("depth:d2", 1), "--http", f"--port={port}"], world)
    assert ended.code == 2, ended
    assert ended.out == "", ended
    assert any("--port" in line for line in ended.err_lines if line.startswith("error: ")), ended


def test_ty3_8_a_port_in_use_is_refused(world: World) -> None:
    folder(world)
    held = hold_a_port()
    port = held.port
    try:
        ended = serve_once([*_named("depth:d2", 1), "--http", "--port", str(port)], world)
    finally:
        held.sock.close()
    errors = [line for line in ended.err_lines if line.startswith("error: ")]
    assert ended.code == 1, ended
    assert ended.out == "" and len(errors) == 1, ended
    assert str(port) in errors[0], errors


def test_ty3_8_the_port_asked_for_is_served_and_by_default_the_system_picks_one(
    world: World
) -> None:
    folder(world)
    asked = free_port()
    serving = Serving([*_named("depth:d2", 1), "--http", "--port", str(asked)], world)
    url = serving.url()
    serving.end("SIGTERM")
    assert url == f"http://127.0.0.1:{asked}/mcp"
    serving = Serving([*_named("depth:d2", 1), "--http"], world)
    picked = URL.match(serving.url())
    serving.end("SIGTERM")
    assert picked is not None and int(picked.group(1)) > 0


def test_ty3_8_with_no_record_nothing_is_written(world: World) -> None:
    from tests.fd5_support import tree

    folder(world)
    bundle = plan_task(world, "depth:d2", 1)
    before = tree(world.work)
    serving = Serving([*_named("depth:d2", 1), "--http"], world)
    _the_reference_over_http(serving.url(), bundle)
    ended = serving.end("SIGTERM")
    assert ended.code == 0, ended
    assert tree(world.work) == before


# ---------------------------------------------------------------------------
# TY3.9: calls that are wrong reach the session
# ---------------------------------------------------------------------------


def _wrong_calls(bundle: Any) -> list[tuple[str, Any]]:
    first = bundle.tools[0]["name"]
    return [("no_such_tool", {"order_id": "abc"}), (first, {"not_a_field": [1, 2]}),
            *reference(bundle)]


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_ty3_9_an_unknown_tool_and_arguments_that_break_the_schema_reach_the_session(
    transport: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder(world)
    bundle = plan_task(world, "depth:d2", 1)
    calls = _wrong_calls(bundle)
    record = world.work / "attempt.json"
    serving = _start(transport, [*_named("depth:d2", 1), "--record", str(record)], world, record)
    answers = _play(serving, transport, calls)
    ended = serving.end("SIGTERM")
    assert ended.code == 0, ended
    assert answers == _played(session_of(bundle), calls)
    assert answers[0]["is_error"] is True and "no_such_tool" in answers[0]["text"], answers[0]
    assert recorded_calls(ended.record) == calls
    played = session_of(bundle)
    _played(played, calls)
    label = played.finish("Done.").label
    assert judged(world, monkeypatch, record, _named("depth:d2", 1), "Done.") == (
        0 if label == "passed" else 4, label)


@pytest.mark.parametrize("transport", TRANSPORTS)
def test_ty3_9_a_call_past_the_allowance_is_refused_and_marks_the_limit(
    transport: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The allowance is `[limits] max_model_calls`."""
    folder(world, calls=1)
    bundle = plan_task(world, "depth:d2", 1)
    calls = reference(bundle)
    assert len(calls) == 2, calls
    record = world.work / "attempt.json"
    serving = _start(transport, [*_named("depth:d2", 1), "--record", str(record)], world, record)
    answers = _play(serving, transport, calls)
    ended = serving.end("SIGTERM")
    assert answers == _played(session_of(bundle, max_calls=1), calls)
    assert answers[1]["is_error"] is True and "1 tool call" in answers[1]["text"], answers
    assert ended.record["turn_limit_hit"] is True, ended.record
    assert recorded_calls(ended.record) == calls[:1]
    assert judged(world, monkeypatch, record, _named("depth:d2", 1), None) == (4, "turn_limit")


def test_ty3_9_the_allowance_is_the_settings_files_and_32_with_a_tasks_file(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`[limits] max_model_calls`, or 32 with `--tasks`, as the document's `max_calls`."""
    folder(world, calls=5)
    ran = call(["generate"], monkeypatch)
    assert ran.code == 0, ran
    for named, allowed in ((_named("depth:d2", 1), 5),
                           (["--tasks", "tasks/depth-d2.jsonl", "--task", "1"], DEFAULT_CALLS)):
        serving = Serving([*named, "--http", "--json"], world)
        found = serving.document()
        serving.end("SIGTERM")
        assert found["max_calls"] == allowed, (named, found)


def test_ty3_9_the_wrong_calls_above_are_wrong(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The control: the session answers both wrong calls with an error the agent can read; on
    their own they are judged `malformed_call`, and followed by the reference `passed`, so
    the record above is told apart only by the calls it holds."""
    folder(world)
    bundle = plan_task(world, "depth:d2", 1)
    wrong = _wrong_calls(bundle)
    answers = _played(session_of(bundle), wrong[:2])
    assert answers[0]["is_error"] is True
    assert re.search(r"schema|invalid", answers[1]["text"]), answers[1]
    for calls, label in ((wrong[:2], "malformed_call"), (wrong, "passed")):
        session = session_of(bundle)
        _played(session, calls)
        record = world.work / "attempt.json"
        record.write_text(json.dumps(session.transcript()), encoding="utf-8")
        assert judged(world, monkeypatch, record, _named("depth:d2", 1), "Done.") == (
            0 if label == "passed" else 4, label)
