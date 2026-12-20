"""Shared ground for the `tests/test_ty_serve*.py` tests: `poisson-tasks serve`, one task's
simulated tools served over MCP.  Frozen with them.

**How the command is driven.**  `serve` takes over its process's standard input and output and
runs until it is told to stop, so every test runs it in a process of its own, through
`tests/ty_serve_child.py` (`Serving`), which records each socket event as it happens.  The test is
the agent: over stdio it writes JSON-RPC lines to the command's standard input and reads them from
its standard output (`Serving.rpc`), and over `--http` it connects to the address the command
prints.  Where a test wants the official MCP client, it uses the one installed (`client_http`,
`client_stdio`), on either major: lane V holds `mcp` 1, lane P `mcp` 2.  Every wait has a time
limit, so a build that never answers fails the test instead of hanging the suite.

**The tasks** are acme's, from the tool file shipped with the package, in a folder that
`tests/ty_support.own_folder` sets up: a plan of every `depth` level, three tasks each, strict.
`plan_task` makes the one a command names, by the library, never by the command under test.

**What every expectation is computed from**: `poisson_tasks.agent_session.ToolSession`, which
pair 1 froze; the task's own reference calls, answers and wrong answers; and `verify`, which
judges the record the command writes.
"""

from __future__ import annotations

import dataclasses
import importlib.metadata
import json
import queue
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import World, base_env
from tests.ty_support import PER_ARM, call, document, own_folder

CHILD = Path(__file__).with_name("ty_serve_child.py")
PROG = "poisson-tasks"
SCHEMA = "poisson-tasks.serve/1"
TRANSCRIPT = "poisson-tasks.transcript/1"
URL = re.compile(r"^http://127\.0\.0\.1:(\d+)/mcp$")
SERVING = re.compile(r"^serving  (\S+)$")
PROTOCOL = "2025-06-18"
"""The MCP protocol version the raw driver asks for: one both majors answer."""
WAIT = 90.0
"""Seconds any one wait may take before the test fails."""
DEFAULT_CALLS = 32
"""`[limits] max_model_calls` when the settings file does not change it, and the allowance with
`--tasks`."""


def mcp_major() -> int:
    return int(importlib.metadata.version("mcp").split(".", 1)[0])


# ---------------------------------------------------------------------------
# the folder and its tasks
# ---------------------------------------------------------------------------


def folder(world: World, *, calls: int | None = None) -> Path:
    """The world's working folder, set up for acme's tools with a plan of every `depth` level;
    with `calls`, `[limits] max_model_calls` set to it."""
    own_folder(world.work)
    if calls is not None:
        path = world.work / "tasks.toml"
        text = path.read_text(encoding="utf-8")
        held = re.subn(r"(?m)^max_model_calls = \d+", f"max_model_calls = {calls}", text)
        assert held[1] == 1, "the settings file holds no max_model_calls line"
        path.write_text(held[0], encoding="utf-8")
    return world.work


def plan_task(world: World, arm: str, place: int) -> Any:
    """The task `--arm arm --task place` names in the world's plan."""
    from poisson_tasks.agent_session import load_tasks

    found = [bundle for bundle in load_tasks(world.work / "tasks.toml") if bundle.arm_id == arm]
    assert len(found) == PER_ARM, (arm, len(found))
    return found[place - 1]


def depth_arms(world: World) -> list[str]:
    from poisson_tasks.agent_session import load_tasks

    return list(dict.fromkeys(bundle.arm_id for bundle in load_tasks(world.work / "tasks.toml")))


def task_name(bundle: Any, place: int) -> str:
    return f"{bundle.arm_id} task {place} (seed {bundle.seed})"


def session_of(bundle: Any, **kwargs: Any) -> Any:
    from poisson_tasks.agent_session import ToolSession

    return ToolSession(bundle, **kwargs)


def plain(value: Any) -> Any:
    """A value as JSON holds it: tuples become lists, mappings dicts."""
    return json.loads(json.dumps(value))


def reference(bundle: Any) -> list[tuple[str, Any]]:
    return [(name, plain(arguments)) for name, arguments in bundle.reference_calls]


def tasks_file(path: Path, bundles: Sequence[Any]) -> Path:
    """A tasks file holding `bundles`, one line each, as `generate` writes an own-tools task."""
    from poisson_tasks import task_lines

    path.write_text("".join(task_lines._own_data_from_bundle(bundle).model_dump_json() + "\n"
                            for bundle in bundles), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# the command in a process of its own
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Ended:
    """How one `serve` process ended: its exit code, everything it printed, its socket events,
    and the record it wrote (`None` when there is no file at the path asked for)."""

    code: int
    out: str
    err: str
    events: list[list[Any]]
    record: Any

    @property
    def out_lines(self) -> list[str]:
        return self.out.splitlines()

    @property
    def err_lines(self) -> list[str]:
        return self.err.splitlines()

    def __str__(self) -> str:
        return f"exited {self.code}\n--- stdout\n{self.out}--- stderr\n{self.err}"


class Serving:
    """`serve` with `argv`, started in the world's working folder in a process of its own.

    Standard output is read on a thread, line by line, and kept; standard error is kept whole.
    `line()` waits for the next line of standard output; `rpc()` sends one JSON-RPC request over
    stdio and waits for its answer; `end()` stops the process the way a test names and returns
    `Ended`."""

    def __init__(self, argv: Sequence[str], world: World, *, record: Path | None = None,
                 block_verifiers: bool = False, break_session: bool = False,
                 env: dict[str, str] | None = None, package_root: Path | None = None) -> None:
        work = Path(tempfile.mkdtemp(prefix="serve-", dir=world.tmp))
        self.events_path = work / "events.jsonl"
        self.record_path = record
        job = {"argv": ["serve", *argv], "prog": PROG, "events": str(self.events_path),
               "block_verifiers": block_verifiers, "break_session": break_session}
        extra = dict(env or {})
        if package_root is not None:
            extra["PYTHONPATH"] = str(package_root)
            job["package_must_be"] = str(package_root)
        job_path = work / "job.json"
        job_path.write_text(json.dumps(job), encoding="utf-8")
        self.argv = list(argv)
        self.proc = subprocess.Popen(
            [sys.executable, "-P", str(CHILD), str(job_path)], cwd=world.work,
            env=base_env(world, extra), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE)
        self._out: list[bytes] = []
        self._lines: queue.Queue[bytes | None] = queue.Queue()
        self._err: list[bytes] = []
        self._readers = [threading.Thread(target=self._read_out, daemon=True),
                         threading.Thread(target=self._read_err, daemon=True)]
        for reader in self._readers:
            reader.start()
        self._ids = iter(range(100, 1_000_000))

    def _read_out(self) -> None:
        assert self.proc.stdout is not None
        for raw in iter(self.proc.stdout.readline, b""):
            self._out.append(raw)
            self._lines.put(raw)
        self._lines.put(None)

    def _read_err(self) -> None:
        assert self.proc.stderr is not None
        for raw in iter(self.proc.stderr.readline, b""):
            self._err.append(raw)

    @property
    def err(self) -> str:
        return b"".join(self._err).decode("utf-8", "replace")

    @property
    def out(self) -> str:
        return b"".join(self._out).decode("utf-8", "replace")

    def line(self, timeout: float = WAIT) -> str:
        """The next line of standard output, without its newline; fails the test when standard
        output closes or nothing comes in time."""
        try:
            raw = self._lines.get(timeout=timeout)
        except queue.Empty:
            self.kill()
            pytest.fail(f"no line on stdout within {timeout} seconds\n{self.err}")
        if raw is None:
            ended = self.end("wait")
            pytest.fail(f"stdout closed before the line the test waited for\n{ended}")
        return raw.decode("utf-8", "replace").rstrip("\n")

    def url(self) -> str:
        """The address `--http` serves at: its first line, `serving  <url>`."""
        first = self.line()
        match = SERVING.match(first)
        assert match is not None, f"the first line is not `serving  <url>`: {first!r}\n{self.err}"
        assert URL.match(match.group(1)), match.group(1)
        return match.group(1)

    def document(self) -> dict[str, Any]:
        """The one JSON document `--http --json` prints, read line by line until it parses."""
        text = ""
        while True:
            text += self.line() + "\n"
            try:
                held = json.loads(text)
            except ValueError:
                continue
            assert isinstance(held, dict), text
            return held

    # -- stdio: JSON-RPC by hand ------------------------------------------------

    def send(self, message: dict[str, Any]) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
        self.proc.stdin.flush()

    def answer(self, ident: int) -> dict[str, Any]:
        """The response to request `ident`; any other message is skipped (it stays in `out`)."""
        while True:
            text = self.line()
            held = json.loads(text)
            if held.get("id") == ident:
                assert isinstance(held, dict)
                return held

    def rpc(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        ident = next(self._ids)
        message: dict[str, Any] = {"jsonrpc": "2.0", "id": ident, "method": method}
        if params is not None:
            message["params"] = params
        self.send(message)
        return self.answer(ident)

    def handshake(self) -> dict[str, Any]:
        """`initialize`, then `notifications/initialized`: the opening every MCP client sends."""
        answered = self.rpc("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                           "clientInfo": {"name": "tests", "version": "0"}})
        assert "result" in answered, answered
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return answered

    def tools(self) -> list[dict[str, Any]]:
        answered = self.rpc("tools/list")
        assert "result" in answered, answered
        tools: list[dict[str, Any]] = answered["result"]["tools"]
        return tools

    def call_tool(self, name: str, arguments: Any) -> dict[str, Any]:
        """One `tools/call` over stdio; the answer as `answer_of` gives it."""
        answered = self.rpc("tools/call", {"name": name, "arguments": arguments})
        assert "result" in answered, answered
        return answer_of(answered["result"])

    # -- the end ----------------------------------------------------------------

    def kill(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=WAIT)

    def end(self, how: str, timeout: float = WAIT) -> Ended:
        """Stop the process: `close` closes its standard input (an MCP client leaving stdio),
        `SIGTERM` and `SIGINT` send the signal, `wait` only waits.  Fails the test if it has not
        ended in time."""
        assert self.proc.stdin is not None
        if how == "close":
            self.proc.stdin.close()
        elif how in ("SIGTERM", "SIGINT"):
            self.proc.send_signal(getattr(signal, how))
        try:
            code = self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.kill()
            pytest.fail(f"serve did not end within {timeout} seconds of {how}\n{self.err}")
        for reader in self._readers:
            reader.join(timeout=WAIT)
        if not self.proc.stdin.closed:
            try:
                self.proc.stdin.close()
            except OSError:
                pass
        record = None
        if self.record_path is not None and self.record_path.exists():
            record = json.loads(self.record_path.read_text(encoding="utf-8"))
        return Ended(code=code, out=self.out, err=self.err, events=events(self.events_path),
                     record=record)


def events(path: Path) -> list[list[Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def serve_once(argv: Sequence[str], world: World, **kwargs: Any) -> Ended:
    """`serve` with `argv`, which the test expects to end by itself (a refusal, a wrong command
    line, a failure before serving): standard input is closed at once, and it must end in time."""
    served = Serving(argv, world, **kwargs)
    return served.end("close")


@dataclasses.dataclass(frozen=True)
class Listening:
    """A port this test holds open on 127.0.0.1, so another bind there fails."""

    sock: socket.socket

    @property
    def port(self) -> int:
        return int(self.sock.getsockname()[1])


def hold_a_port() -> Listening:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen()
    return Listening(sock)


def free_port() -> int:
    """A port no one listens on now: the system picks it, and it is let go."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


# ---------------------------------------------------------------------------
# answers and records
# ---------------------------------------------------------------------------


def answer_of(result: dict[str, Any]) -> dict[str, Any]:
    """A `tools/call` result as the session's `call` gives one: the text of its content, its
    `structuredContent` (or `None`), and its `isError`."""
    texts = [part.get("text") for part in result.get("content", []) if part.get("type") == "text"]
    return {"text": "".join(str(text) for text in texts),
            "structured": result.get("structuredContent"),
            "is_error": bool(result.get("isError", False))}


def recorded_calls(record: dict[str, Any]) -> list[tuple[str, Any]]:
    """The calls a record holds, in order; each turn must be a tool turn."""
    assert record["schema"] == TRANSCRIPT, record
    calls: list[tuple[str, Any]] = []
    for turn in record["turns"]:
        assert turn["content"] == "" and turn["finish_reason"] == "tool_calls", turn
        assert len(turn["calls"]) == 1, turn
        calls.extend((str(name), arguments) for name, arguments in turn["calls"])
    return calls


def judged(world: World, monkeypatch: pytest.MonkeyPatch, path: Path, named: Sequence[str],
           reply: str | None) -> tuple[int, str]:
    """`verify --transcript path`, with `--reply` when given, in this process: its exit code and
    its verdict word."""
    argv = ["verify", *named, "--transcript", str(path)]
    if reply is not None:
        argv += ["--reply", reply]
    code, found = document(argv, monkeypatch)
    return code, str(found["verdict"])


# ---------------------------------------------------------------------------
# the official MCP client, on either major
# ---------------------------------------------------------------------------


def _timeout() -> Any:
    from datetime import timedelta

    return WAIT if mcp_major() >= 2 else timedelta(seconds=WAIT)


def dumped(model: Any) -> dict[str, Any]:
    """A model from the client as the server sent it: the keys it had, by their wire names."""
    held: dict[str, Any] = model.model_dump(mode="json", by_alias=True, exclude_unset=True)
    return held


Body = Callable[[Any], Awaitable[Any]]


def client_http(url: str, body: Body) -> Any:
    """`body(session)` on an initialized MCP client session over Streamable HTTP; its result.
    The connection is closed, as a client closes it (an MCP `DELETE`), when `body` returns."""
    import anyio

    async def go() -> Any:
        from mcp import ClientSession
        from mcp.client.streamable_http import streamable_http_client

        with anyio.fail_after(WAIT * 2):
            async with streamable_http_client(url) as streams:
                async with ClientSession(streams[0], streams[1],
                                         read_timeout_seconds=_timeout()) as session:
                    await session.initialize()
                    return await body(session)

    return anyio.run(go)


def client_stdio(argv: Sequence[str], world: World, body: Body,
                 *, record: Path | None = None) -> tuple[Any, Ended]:
    """`body(session)` on an MCP client session over stdio, the client starting `serve` with
    `argv` itself, as an agent's MCP configuration does; its result, and how the process ended
    once the client left (its exit code is not seen by the client, so it is `-1`)."""
    import anyio

    work = Path(tempfile.mkdtemp(prefix="serve-", dir=world.tmp))
    events_path = work / "events.jsonl"
    job_path = work / "job.json"
    job_path.write_text(json.dumps({"argv": ["serve", *argv], "prog": PROG,
                                    "events": str(events_path)}), encoding="utf-8")
    err_path = work / "stderr.txt"

    async def go() -> Any:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        params = StdioServerParameters(command=sys.executable,
                                       args=["-P", str(CHILD), str(job_path)],
                                       env=base_env(world), cwd=str(world.work))
        with open(err_path, "w", encoding="utf-8") as errlog, anyio.fail_after(WAIT * 2):
            async with stdio_client(params, errlog=errlog) as (read, write):
                async with ClientSession(read, write, read_timeout_seconds=_timeout()) as session:
                    await session.initialize()
                    return await body(session)

    result = anyio.run(go)
    deadline = time.monotonic() + WAIT
    while record is not None and not record.exists() and time.monotonic() < deadline:
        time.sleep(0.1)
    held = json.loads(record.read_text(encoding="utf-8")) if record and record.exists() else None
    ended = Ended(code=-1, out="", err=err_path.read_text(encoding="utf-8"),
                  events=events(events_path), record=held)
    return result, ended


async def tools_of(session: Any) -> list[dict[str, Any]]:
    listed = await session.list_tools()
    return [dumped(tool) for tool in listed.tools]


async def call_of(session: Any, name: str, arguments: Any) -> dict[str, Any]:
    return answer_of(dumped(await session.call_tool(name, arguments)))


# ---------------------------------------------------------------------------
# raw HTTP, for what a client library would hide
# ---------------------------------------------------------------------------


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def post(url: str, body: dict[str, Any], *, host: str | None = None,
         session_id: str | None = None) -> tuple[int, dict[str, str], str]:
    """One JSON-RPC POST, redirects not followed: the status, the headers and the body."""
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if host is not None:
        headers["Host"] = host
    if session_id is not None:
        headers["Mcp-Session-Id"] = session_id
    request = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers=headers)
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=WAIT) as response:
            return response.status, dict(response.headers), response.read().decode("utf-8")
    except urllib.error.HTTPError as refused:
        return refused.code, dict(refused.headers), refused.read().decode("utf-8", "replace")


def initialize_body(ident: int = 1) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": ident, "method": "initialize",
            "params": {"protocolVersion": PROTOCOL, "capabilities": {},
                       "clientInfo": {"name": "tests", "version": "0"}}}


__all__ = [
    "CHILD", "DEFAULT_CALLS", "Ended", "PROG", "SCHEMA", "Serving", "TRANSCRIPT", "URL",
    "answer_of", "call", "call_of", "client_http", "client_stdio", "depth_arms", "document",
    "dumped", "folder", "free_port", "hold_a_port", "initialize_body", "judged", "mcp_major",
    "plain", "plan_task", "post", "recorded_calls", "reference", "serve_once", "session_of",
    "task_name", "tasks_file", "tools_of",
]
