"""`init --mcp-command`: start a user's MCP server once, list its tools, stop it, on mcp 1 or 2.

The MCP client is imported inside the function, so `import poisson_tasks.mcp_list` stays light.
Tasks asks the server `initialize`, sends `notifications/initialized`, and asks `tools/list` once
per page; it calls no tool, and the server has been stopped (its stdin closed, then the process
ended if it did not exit) before the function returns.  The listing is saved as the server sent
it, in this package's canonical JSON, so both majors save the same bytes.

mcp 2 changed three things the listing uses: `list_tools` takes the cursor only as
`params=PaginatedRequestParams(cursor=...)` (mcp 1 takes that form too), a page's cursor is
`next_cursor` where it was `nextCursor`, and the read timeout is a number of seconds where it was
a `timedelta`.  `poisson_tasks.own.list_mcp_tools` is mcp 1's form of this function; it is part of
the own-tools generator's hashed source, so it is left as it was and `init` calls this one.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
from typing import Any

from poisson_tasks.own._types import OwnToolsError

__all__ = ["ANSWER_SECONDS", "MAX_PAGES", "list_mcp_tools"]

ANSWER_SECONDS = 15.0
"""How long one answer from the server may take.  A server that is still installing itself (an
`npx -y ...` command on a cold cache) can need most of this."""
MAX_PAGES = 1000
"""No server lists more pages than this; a cursor that repeats, or more pages, is a server that
does not page as MCP says, and is refused rather than listed forever."""


def list_mcp_tools(command: str, *, consent: bool) -> bytes:
    """The merged `tools/list` result of the server `command` starts, pages in the server's
    order, as this package's canonical JSON (`{"tools": [...]}`): the bytes `init` saves as
    `tools.mcp.json` and the MCP reader reads.  Without `consent` nothing starts.  A command
    that cannot start, or a program that is not an MCP server, is refused in one line."""
    if not consent:
        raise OwnToolsError(
            "the server was not started: Tasks starts your MCP server only with your consent,"
            " to list its tools and nothing else",
            "consent",
        )
    try:
        words = shlex.split(command)
    except ValueError as error:
        raise OwnToolsError(
            f"the command could not be split into words: {error}", "server"
        ) from None
    if not words:
        raise OwnToolsError("the command is empty", "server")
    try:
        tools = _list(words)
    except OwnToolsError:
        raise
    except Exception as error:
        raise OwnToolsError(
            f"could not list the tools of `{command}`: {_cause(error)}", "server"
        ) from None
    return json.dumps({"tools": tools}, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _mcp_major() -> int:
    """The installed mcp's major version."""
    import importlib.metadata

    return int(importlib.metadata.version("mcp").split(".", 1)[0])


def _list(words: list[str]) -> list[Any]:
    from datetime import timedelta

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.types import PaginatedRequestParams

    major = _mcp_major()
    timeout: Any = ANSWER_SECONDS if major >= 2 else timedelta(seconds=ANSWER_SECONDS)

    def next_cursor(page: Any) -> str | None:
        cursor: str | None = page.next_cursor if major >= 2 else page.nextCursor
        return cursor

    async def go(errlog: Any) -> list[Any]:
        server = StdioServerParameters(command=words[0], args=words[1:], env=dict(os.environ))
        tools: list[Any] = []
        async with stdio_client(server, errlog=errlog) as (read_stream, write_stream):
            session = ClientSession(read_stream, write_stream, read_timeout_seconds=timeout)
            async with session:
                await session.initialize()
                cursor: str | None = None
                seen: set[str] = set()
                for _ in range(MAX_PAGES):
                    params = None if cursor is None else PaginatedRequestParams(cursor=cursor)
                    page = await session.list_tools(params=params)
                    # `exclude_unset`: the keys the server sent and no other, so the saved
                    # file is the server's listing and not the client's model of it.
                    dumped = page.model_dump(mode="json", by_alias=True, exclude_unset=True)
                    tools.extend(dumped.get("tools", []))
                    cursor = next_cursor(page)
                    if not cursor:
                        return tools
                    if cursor in seen:
                        raise OwnToolsError(
                            "the server repeats a tools/list cursor, so its pages never end",
                            "server",
                        )
                    seen.add(cursor)
        raise OwnToolsError(f"the server lists more than {MAX_PAGES} pages of tools", "server")

    # The server's standard error goes to ours.  mcp 2's client takes `sys.stderr` as it was when
    # mcp was imported unless told otherwise, and a stream with no file behind it (a notebook's,
    # a test's capture) cannot be handed to a process; the server's then goes nowhere.
    try:
        sys.stderr.fileno()
    except (AttributeError, OSError, ValueError):
        with open(os.devnull, "w", encoding="utf-8") as devnull:
            quiet: list[Any] = _run(go, devnull)
        return quiet
    result: list[Any] = _run(go, sys.stderr)
    return result


def _run(go: Any, errlog: Any) -> Any:
    """`go(errlog)` run to its end on an event loop of its own.  When a loop already runs in this
    thread (a notebook's, or a caller's `asyncio.run`), a second cannot start in it, so the
    listing runs on a worker thread, and its result or its exception comes back here."""
    import asyncio
    import concurrent.futures

    import anyio

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return anyio.run(go, errlog)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(anyio.run, go, errlog).result()


GONE = "the server exited or closed the connection before it listed its tools"
"""The refusal's words for a server that is gone, whichever of the client's tasks noticed first."""


def _cause(error: BaseException) -> str:
    """Why the listing failed, in one line.  When the server's process ends, the client reports
    it from whichever of its tasks notices first: the reader's `Connection closed` or the
    writer's `BrokenResourceError`, by timing.  Those reports give one fixed sentence; any other
    exception among them is the real cause and keeps its own text, whatever their order."""
    leaves = _leaves(error)
    causes = [leaf for leaf in leaves if not _is_gone(leaf)]
    if leaves and not causes:
        return GONE
    return _one_line(causes[0] if causes else error)


def _leaves(error: BaseException) -> list[BaseException]:
    """The exceptions inside `error`'s groups, in order; `error` itself when it is not a group."""
    if isinstance(error, BaseExceptionGroup) and error.exceptions:
        return [leaf for inner in error.exceptions for leaf in _leaves(inner)]
    return [error]


def _is_gone(error: BaseException) -> bool:
    """Whether `error` only says the server's end of the connection is gone."""
    import anyio

    if isinstance(error, (anyio.BrokenResourceError, anyio.ClosedResourceError,
                          anyio.EndOfStream, BrokenPipeError, ConnectionResetError)):
        return True
    try:
        from mcp.types import CONNECTION_CLOSED
    except ImportError:  # pragma: no cover - mcp is what raised it
        return False
    return getattr(getattr(error, "error", None), "code", None) == CONNECTION_CLOSED


def _one_line(error: BaseException) -> str:
    """The first leaf of an exception (groups opened) in one line."""
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    text = str(error).strip() or type(error).__name__
    return " ".join(text.splitlines()[0].split())
