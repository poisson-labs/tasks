"""`init --mcp-command`: a server that exits or closes the connection is refused in one fixed line.

When the server's process is already gone, the MCP client reports it by whichever of its tasks
notices first: the reader's `Connection closed` (an MCP error with the connection-closed code) or
the writer's `BrokenResourceError` from anyio, whose text is only its class name.  The refusal used
to end in that exception's text, so the same command gave a different line from one call to the
next.  It now ends in one sentence for a server that is gone, whichever exception arrived first,
and a real cause found beside those reports keeps its own text, whatever their order.

The one place in `mcp_list.py` this can happen is the listing's `except Exception`: the consent,
split and empty-command refusals come before anything starts, and the repeated cursor and page
limit come from the server's answers, not from timing.  Every way the server can go before the
listing ends reaches that one place: it exits at once, it exits after answering `initialize`, or
it stops between pages.

- **MG.1** each shape the client can raise for a gone server (each exception alone, nested in
  exception groups as anyio raises them, and both together in either order) gives the same line,
  `could not list the tools of `<command>`: ` and one sentence that names no exception class.
- **MG.2** a real cause beside a gone server's reports keeps its own text, in either order; one
  alone is unchanged.
- **MG.3** a server that exits at once, and one that exits right after answering `initialize`,
  each started for real ten times, give that same line every time.
- **MG.4** `init --mcp-command` prints that line for every shape, the same with and without
  `--json`, and under `--json` the document's `sentence` is the line.
"""

from __future__ import annotations

import shlex
import sys
from pathlib import Path
from typing import Any

import anyio
import pytest

from tests.fd5_support import World, error_lines, invoke, prog, strict_json, world

__all__ = ["prog", "world"]

QUIET = ("--yes", "--no-fetch", "--no-check-key")
LEAD = "could not list the tools of `{}`: "

EXITS_AT_ONCE = shlex.join([sys.executable, "-c", "raise SystemExit(3)"])
ANSWERS_THEN_EXITS = r"""
import json, sys
request = json.loads(sys.stdin.readline())
answer = {"jsonrpc": "2.0", "id": request["id"], "result": {
    "protocolVersion": request["params"]["protocolVersion"],
    "capabilities": {"tools": {}},
    "serverInfo": {"name": "gone", "version": "1"}}}
sys.stdout.write(json.dumps(answer) + "\n")
sys.stdout.flush()
"""


def connection_closed() -> Exception:
    """The MCP client's own report of a closed connection, on the installed major."""
    import mcp.types
    from mcp.shared import exceptions

    if hasattr(exceptions, "MCPError"):
        error: Exception = exceptions.MCPError(mcp.types.CONNECTION_CLOSED, "Connection closed")
    else:
        error = exceptions.McpError(
            mcp.types.ErrorData(code=mcp.types.CONNECTION_CLOSED, message="Connection closed"))
    return error


def nested(*errors: Exception) -> BaseExceptionGroup[Any]:
    """`errors` two exception groups deep, as anyio's task groups in the client raise them."""
    return ExceptionGroup("unhandled errors in a TaskGroup",
                          [ExceptionGroup("unhandled errors in a TaskGroup", list(errors))])


def gone_shapes() -> dict[str, Exception]:
    return {
        "Connection closed": connection_closed(),
        "BrokenResourceError": anyio.BrokenResourceError(),
        "ClosedResourceError": anyio.ClosedResourceError(),
        "EndOfStream": anyio.EndOfStream(),
        "BrokenPipeError": BrokenPipeError(32, "Broken pipe"),
        "ConnectionResetError": ConnectionResetError(54, "Connection reset by peer"),
        "grouped Connection closed": nested(connection_closed()),
        "grouped BrokenResourceError": nested(anyio.BrokenResourceError()),
        "closed then broken": nested(connection_closed(), anyio.BrokenResourceError()),
        "broken then closed": nested(anyio.BrokenResourceError(), connection_closed()),
    }


GONE = list(gone_shapes())
CLASS_NAMES = ("Error", "Exception", "EndOfStream", "Group")


def refusal_for(error: BaseException, monkeypatch: pytest.MonkeyPatch,
                command: str = EXITS_AT_ONCE) -> str:
    """The refusal `list_mcp_tools(command)` raises when the client raises `error`."""
    from poisson_tasks import mcp_list
    from poisson_tasks.own import OwnToolsError

    def raises(words: list[str]) -> Any:
        raise error

    monkeypatch.setattr(mcp_list, "_list", raises)
    with pytest.raises(OwnToolsError) as refused:
        mcp_list.list_mcp_tools(command, consent=True)
    return str(refused.value)


def assert_gone_line(line: str, command: str = EXITS_AT_ONCE) -> None:
    lead = LEAD.format(command)
    assert line.startswith(lead), line
    sentence = line[len(lead):]
    assert sentence and "\n" not in sentence, line
    assert not sentence.rstrip(".").endswith(CLASS_NAMES), line
    assert "Connection closed" not in sentence, line


@pytest.mark.parametrize("shape", GONE)
def test_mg_1_every_way_the_client_reports_a_gone_server_gives_one_line(
    shape: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    line = refusal_for(gone_shapes()[shape], monkeypatch)
    assert_gone_line(line)
    first = refusal_for(gone_shapes()[GONE[0]], monkeypatch)
    assert line == first, (shape, line, first)


@pytest.mark.parametrize("real_first", [True, False], ids=["cause-first", "cause-last"])
def test_mg_2_a_real_cause_keeps_its_own_text_beside_a_gone_servers_reports(
    real_first: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    cause = ValueError("the server's answer to tools/list is not a list")
    reports: list[Exception] = [anyio.BrokenResourceError(), connection_closed()]
    errors = [cause, *reports] if real_first else [*reports, cause]
    line = refusal_for(nested(*errors), monkeypatch)
    assert line == LEAD.format(EXITS_AT_ONCE) + str(cause), line
    alone = refusal_for(nested(ValueError(str(cause))), monkeypatch)
    assert alone == line, alone


@pytest.mark.parametrize("server", ["exits at once", "answers initialize, then exits"])
def test_mg_3_a_real_server_that_goes_gives_the_same_line_every_time(
    server: str, tmp_path: Path
) -> None:
    from poisson_tasks import mcp_list
    from poisson_tasks.own import OwnToolsError

    if server == "exits at once":
        command = EXITS_AT_ONCE
    else:
        script = tmp_path / "answers_then_exits.py"
        script.write_text(ANSWERS_THEN_EXITS, encoding="utf-8")
        command = shlex.join([sys.executable, str(script)])
    lines = set()
    for _ in range(10):
        with pytest.raises(OwnToolsError) as refused:
            mcp_list.list_mcp_tools(command, consent=True)
        lines.add(str(refused.value))
    assert len(lines) == 1, lines
    (line,) = lines
    assert_gone_line(line, command)
    sentence = line[len(LEAD.format(command)):]
    assert sentence == refusal_sentence(), line


def refusal_sentence() -> str:
    """The sentence the forced shapes give, read once outside any patch."""
    import importlib

    mcp_list = importlib.import_module("poisson_tasks.mcp_list")
    saved = mcp_list._list

    def raises(words: list[str]) -> Any:
        raise connection_closed()

    mcp_list._list = raises
    try:
        from poisson_tasks.own import OwnToolsError

        try:
            mcp_list.list_mcp_tools(EXITS_AT_ONCE, consent=True)
        except OwnToolsError as refused:
            return str(refused)[len(LEAD.format(EXITS_AT_ONCE)):]
    finally:
        mcp_list._list = saved
    raise AssertionError("the listing was not refused")


@pytest.mark.parametrize("shape", ["Connection closed", "broken then closed",
                                   "grouped BrokenResourceError"])
def test_mg_4_init_prints_the_one_line_with_and_without_json(
    shape: str, prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import mcp_list

    def raises(words: list[str]) -> Any:
        raise gone_shapes()[shape]

    monkeypatch.setattr(mcp_list, "_list", raises)
    argv = ["init", *QUIET, "--mcp-command", EXITS_AT_ONCE]
    plain = invoke(argv, prog=prog, monkeypatch=monkeypatch)
    assert plain.code == 1, plain
    (line,) = error_lines(plain)
    assert_gone_line(line[len("error: "):])
    under_json = invoke([*argv, "--json"], prog=prog, monkeypatch=monkeypatch)
    assert under_json.code == 1, under_json
    assert error_lines(under_json) == [line], under_json
    assert strict_json(under_json.out)["sentence"] == line[len("error: "):], under_json
    other = gone_shapes()["Connection closed"]

    def raises_other(words: list[str]) -> Any:
        raise other

    monkeypatch.setattr(mcp_list, "_list", raises_other)
    again = invoke(argv, prog=prog, monkeypatch=monkeypatch)
    assert error_lines(again) == [line], again
