"""One task's simulated tools served over MCP, from one `agent_session.ToolSession`.

`poisson-tasks serve` builds on this module: `serve_stdio` speaks MCP on standard input and
output, `serve_http` speaks Streamable HTTP on a socket `bind` opened on 127.0.0.1.  Every
request, over any connection, reaches the one session, so the task has one state however the
agent connects.

**The tools** are the task's names, descriptions and input schemas, exactly as
`ToolSession.tools_mcp()` gives them, with no `outputSchema`: the official MCP client raises on a
successful answer without structured content when a tool advertises one, and most answers carry
none.  An answer carries `structuredContent` where the simulator gives it.  A call the session
would refuse (a tool the task does not have, arguments that break a tool's schema) still reaches
it: on `mcp` 1 the library's own check of the arguments is turned off for that.

**Both `mcp` majors.**  The installed major is read once; the library's types are reached through
`Any` at that seam, so the module type-checks on either.  The answers and tools are built from
their wire forms (`inputSchema`, `structuredContent`, `isError`), which both majors read.

**How it ends.**  Each serving function takes `finish(how)`, called once with `"closed"` (the
client closed standard input), `"SIGTERM"` or `"SIGINT"`; what it returns is the exit code.

- Over stdio a signal ends the process from its handler, through `os._exit`: raised inside the
  event loop, it would wait for ever on the thread that reads standard input.  A signal that
  arrives while a call is being answered on the same thread waits for that call to end, so the
  handler never asks for the session's lock while the call holds it.
- Over HTTP, uvicorn holds the signals while it serves and raises them again once it has shut
  down; this module's own handlers, installed before anything is served, take them then, and a
  signal that comes before uvicorn holds them tells it to stop as soon as it starts.
- Once the ending has begun, a second signal is ignored, so the record is written whole.

**Served by another program.**  `mcp_server(session)` is the MCP server alone, for a caller that
runs it itself.  `serving(session)` serves it over Streamable HTTP on a free port of 127.0.0.1
from a thread of its own and gives the address, for as long as its block runs: no signal is
taken and nothing is printed, so the caller decides how the attempt ends.  `poisson-tasks test`
serves each attempt this way.

Nothing here calls a model, reads a key or opens a socket off this machine.
"""

from __future__ import annotations

import contextlib
import errno
import importlib
import importlib.metadata
import os
import signal
import socket
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

__all__ = ["HOST", "bind", "mcp_server", "port_in_use", "serve_http", "serve_stdio", "serving",
           "url_of"]

HOST = "127.0.0.1"
"""The one address `serve` listens on."""

GRACE_SECONDS = 5
"""How long an HTTP connection still open when a signal comes may take to close."""

START_SECONDS = 30
"""How long `serving` waits for its server to answer before it gives up."""

PORT_SECONDS = 20.0
"""How long `serving` asks for a port again when this machine has none free."""

PORT_WAIT = 0.1
"""How long it waits between two of those."""

Finish = Callable[[str], int]
_SIGNALS = (signal.SIGTERM, signal.SIGINT)


def _mcp_major() -> int:
    return int(importlib.metadata.version("mcp").split(".", 1)[0])


def _how(signum: int) -> str:
    return "SIGINT" if signum == signal.SIGINT else "SIGTERM"


class _Guard:
    """What a stdio signal handler needs to know about the call being answered."""

    def __init__(self, finish: Finish) -> None:
        self.finish = finish
        self.busy = False
        self.pending: str | None = None
        self.ending = False

    def end(self, how: str) -> None:
        """Finish once and leave the process at once."""
        self.ending = True
        os._exit(self.finish(how))

    def on_signal(self, signum: int, frame: Any) -> None:
        if self.ending:
            return
        if self.busy:
            self.pending = _how(signum)
            return
        self.end(_how(signum))

    def after_call(self) -> None:
        if self.pending is not None and not self.ending:
            self.end(self.pending)


def mcp_server(session: Any) -> Any:
    """The MCP low-level server that answers for `session`, on the installed `mcp` major: the
    task's tools as `session.tools_mcp()` gives them, every call answered by `session.call`.  It
    takes no signal and ends nothing; whoever runs it does."""
    return _server(session, None)


def _server(session: Any, guard: _Guard | None) -> Any:
    """The MCP low-level server for `session`, on the installed major."""
    types: Any = importlib.import_module("mcp.types")
    lowlevel: Any = importlib.import_module("mcp.server.lowlevel")

    def tools() -> list[Any]:
        return [types.Tool.model_validate(tool) for tool in session.tools_mcp()]

    def answer(name: str, arguments: Any) -> Any:
        if guard is not None:
            guard.busy = True
        try:
            given = session.call(name, {} if arguments is None else arguments)
        finally:
            if guard is not None:
                guard.busy = False
        if guard is not None:
            guard.after_call()
        wire: dict[str, Any] = {"content": [{"type": "text", "text": given["text"]}],
                                "isError": bool(given["is_error"])}
        if given["structured"] is not None:
            wire["structuredContent"] = given["structured"]
        return types.CallToolResult.model_validate(wire)

    if _mcp_major() >= 2:
        async def on_list_tools(ctx: Any, params: Any) -> Any:
            return types.ListToolsResult(tools=tools())

        async def on_call_tool(ctx: Any, params: Any) -> Any:
            return answer(params.name, params.arguments)

        return lowlevel.Server("poisson-tasks", on_list_tools=on_list_tools,
                               on_call_tool=on_call_tool)

    server = lowlevel.Server("poisson-tasks")

    async def list_tools() -> list[Any]:
        return tools()

    async def call_tool(name: str, arguments: Any) -> Any:
        return answer(name, arguments)

    # Without `validate_input=False` the library answers a call whose arguments break the
    # tool's schema itself, and the session never sees it.
    server.list_tools()(list_tools)
    server.call_tool(validate_input=False)(call_tool)
    return server


@contextlib.contextmanager
def _handlers(handler: Any) -> Iterator[None]:
    """SIGTERM and SIGINT go to `handler` inside the block, and back to what they were after."""
    previous = {signum: signal.getsignal(signum) for signum in _SIGNALS}
    for signum in _SIGNALS:
        signal.signal(signum, handler)
    try:
        yield
    finally:
        for signum, held in previous.items():
            signal.signal(signum, held)


def _ignored(signum: int, frame: Any) -> None:
    """A signal that comes once the ending has begun: the ending is already under way."""


async def _wake_on_signals() -> None:
    """Wake the event loop whenever a signal comes, until cancelled.  Python runs a signal's
    handler only on the main thread, and over stdio that thread can sit in the loop's selector
    with nothing scheduled.  The kernel may deliver the signal to the thread reading standard
    input instead, and then nothing wakes the main thread to run the handler: the process would
    serve on with the signal never acted on.  The wakeup descriptor is written from whichever
    thread takes the signal, and the loop watches it."""
    import anyio

    reader, writer = socket.socketpair()
    reader.setblocking(False)
    writer.setblocking(False)
    previous = signal.set_wakeup_fd(writer.fileno(), warn_on_full_buffer=False)
    try:
        while True:
            await anyio.wait_readable(reader)
            with contextlib.suppress(BlockingIOError):
                reader.recv(64)
    finally:
        signal.set_wakeup_fd(previous)
        reader.close()
        writer.close()


def serve_stdio(session: Any, finish: Finish) -> int:
    """Serve `session` on standard input and output until the client closes standard input
    (`finish("closed")`, whose code is returned) or a signal comes (`finish` with its name, and
    the process leaves with that code)."""
    import anyio

    stdio: Any = importlib.import_module("mcp.server.stdio")
    guard = _Guard(finish)
    server = _server(session, guard)

    async def go() -> None:
        async with stdio.stdio_server() as (read, write), anyio.create_task_group() as group:
            group.start_soon(_wake_on_signals)
            await server.run(read, write, server.create_initialization_options())
            group.cancel_scope.cancel()

    with _handlers(guard.on_signal):
        anyio.run(go)
        guard.ending = True
        return finish("closed")


def bind(port: int) -> socket.socket:
    """A listening TCP socket on 127.0.0.1 at `port` (0: the system picks one).  An `OSError`
    when it cannot be had; `port_in_use` says whether that is because the port is taken."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((HOST, port))
        sock.listen(64)
    except OSError:
        sock.close()
        raise
    return sock


def _free_port(stopping: Callable[[], bool]) -> socket.socket:
    """`bind` on a port the system picks, tried again for `PORT_SECONDS` while it has none to give;
    the last `OSError` when it never has, or once `stopping()` is true."""
    until = time.monotonic() + PORT_SECONDS
    while True:
        try:
            return bind(0)
        except OSError as error:
            if (error.errno not in (errno.EADDRNOTAVAIL, errno.EADDRINUSE)
                    or time.monotonic() >= until or stopping()):
                raise
        time.sleep(PORT_WAIT)


def port_in_use(error: OSError) -> bool:
    return error.errno == errno.EADDRINUSE


def url_of(sock: socket.socket) -> str:
    """The address an MCP client connects to: `http://127.0.0.1:<port>/mcp`."""
    return f"http://{HOST}:{int(sock.getsockname()[1])}/mcp"


def _http_server(session: Any, sock: socket.socket, grace: int) -> Any:
    """The uvicorn server that serves `session` over Streamable HTTP at `/mcp` on `sock`, not yet
    running.  Requests whose `Host` is not 127.0.0.1 at the socket's port are refused.  A
    connection still open when the server is told to stop has `grace` seconds to close."""
    import uvicorn
    from starlette.applications import Starlette
    from starlette.routing import Route

    manager_module: Any = importlib.import_module("mcp.server.streamable_http_manager")
    security_module: Any = importlib.import_module("mcp.server.transport_security")
    port = int(sock.getsockname()[1])
    hosts = [HOST, f"{HOST}:{port}"]
    security = security_module.TransportSecuritySettings(
        enable_dns_rebinding_protection=True, allowed_hosts=hosts,
        allowed_origins=[f"http://{host}" for host in hosts])
    manager = manager_module.StreamableHTTPSessionManager(app=_server(session, None),
                                                          security_settings=security)

    class Endpoint:
        async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
            await manager.handle_request(scope, receive, send)

    @contextlib.asynccontextmanager
    async def lifespan(app: Any) -> Any:
        async with manager.run():
            yield

    app = Starlette(routes=[Route("/mcp", endpoint=Endpoint(),
                                  methods=["GET", "POST", "DELETE"])], lifespan=lifespan)
    config = uvicorn.Config(app, lifespan="on", log_config=None, log_level="warning",
                            access_log=False, timeout_graceful_shutdown=grace)
    return uvicorn.Server(config)


@contextlib.contextmanager
def serving(session: Any, *, grace: int = 1,
            stopping: Callable[[], bool] = lambda: False) -> Iterator[str]:
    """Serve `session` over Streamable HTTP on a free port of 127.0.0.1 from a thread of its own
    for as long as the block runs; the value is the address an MCP client connects to.  No signal
    is taken here.  Leaving the block stops the server: a connection still open then has `grace`
    seconds to close.  A machine with no free port is asked again for `PORT_SECONDS`, or until
    `stopping()` is true.  A `RuntimeError` when the server does not start."""
    sock = _free_port(stopping)
    try:
        server = _http_server(session, sock, grace)
        failed: list[BaseException] = []

        def run() -> None:
            try:
                server.run(sockets=[sock])
            except BaseException as error:  # noqa: BLE001 - handed to the thread that waits
                failed.append(error)

        thread = threading.Thread(target=run, name="poisson-tasks-serving", daemon=True)
        thread.start()
        deadline = time.monotonic() + START_SECONDS
        while not server.started:
            if failed or not thread.is_alive() or time.monotonic() > deadline:
                server.should_exit = True
                raise RuntimeError("the HTTP server did not start") from (
                    failed[0] if failed else None)
            time.sleep(0.005)
        try:
            yield url_of(sock)
        finally:
            server.should_exit = True
            thread.join(timeout=grace + 10)
    finally:
        sock.close()


def serve_http(session: Any, sock: socket.socket, *, announce: Callable[[], None],
               finish: Finish) -> int:
    """Serve `session` over Streamable HTTP on `sock` until a signal comes; `announce()` is
    called once the handlers that take the signal are in place and before anything is served.
    Returns `finish`'s code.  Requests whose `Host` is not 127.0.0.1 are refused."""
    server = _http_server(session, sock, GRACE_SECONDS)
    came: list[str] = []

    def on_signal(signum: int, frame: Any) -> None:
        # No exception from here: a signal can land inside code that swallows one (an import's
        # own callback), and the stop would be lost.  uvicorn checks `should_exit` as it starts
        # and while it serves.
        came.append(_how(signum))
        server.should_exit = True

    previous = {signum: signal.getsignal(signum) for signum in _SIGNALS}
    try:
        for signum in _SIGNALS:
            signal.signal(signum, on_signal)
        announce()
        if not came:
            server.run(sockets=[sock])
        for signum in _SIGNALS:
            signal.signal(signum, _ignored)
        if not came:
            # uvicorn gives a signal back once it has shut down, so ending without one means it
            # never served, or was stopped some other way
            if not server.started:
                raise RuntimeError("the HTTP server stopped before it served")
            came.append("SIGTERM")
        return finish(came[0])
    finally:
        for signum, held in previous.items():
            signal.signal(signum, held)
        sock.close()
