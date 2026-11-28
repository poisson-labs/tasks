"""A fixture MCP server over stdio, written with the standard library, for `init --mcp-command`
on `mcp` 1.x and 2.x.

    python mcp_server.py MODE LOG MARKER

It speaks newline-delimited JSON-RPC 2.0, as MCP's stdio transport does, and needs no MCP library,
so one server serves both client majors and what it accepts is exactly what is written here.  It
answers `initialize` with the protocol version the client offered (so a client that offers an
older revision is answered in it), takes `notifications/initialized`, answers `ping`, and lists its
tools with `tools/list`, following the cursor:

* `MODE` `pages`: four tools over three pages, the last tool's input schema carrying an
  `x-mcp-header` annotation that is not an RFC 9110 token (a header name with a space), which a
  client on the 2026-07-28 revision must drop and one on an earlier revision keeps;
* `MODE` `repeat`: the second page's cursor is the first page's again, so the pages never end.

It writes its pid as LOG's first line, then one line per message it receives (the method, and the
cursor for a `tools/list`).  A `tools/call` creates MARKER, which is how a test shows no tool was
called.  Any other request is answered "method not found".  It exits when its stdin closes.

`TOOLS` and `PAGES` are what it lists; a test reads them from here to know the listing.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_shelf",
        "title": "Get shelf",
        "description": "Read one shelf of the warehouse by its code.",
        "inputSchema": {
            "type": "object",
            "properties": {"code": {"type": "string", "minLength": 4, "maxLength": 4}},
            "required": ["code"],
        },
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "move.crate",
        "description": "Move a crate from one shelf to another.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "crate": {"type": "integer", "minimum": 1},
                "to": {"type": "string", "minLength": 4, "maxLength": 4},
            },
            "required": ["crate", "to"],
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False},
    },
    {
        "name": "count_crates",
        "description": "Count the crates on every shelf.",
        "inputSchema": {"type": "object", "properties": {}},
        "outputSchema": {
            "type": "object",
            "properties": {"count": {"type": "integer"}},
            "required": ["count"],
        },
    },
    {
        "name": "find_crate",
        "description": "Find the shelf a crate is on.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "crate": {"type": "integer", "minimum": 1},
                "region": {"type": "string", "x-mcp-header": "Warehouse Region"},
            },
            "required": ["crate"],
        },
        "annotations": {"readOnlyHint": True},
    },
]

PAGES: list[list[dict[str, Any]]] = [TOOLS[:2], TOOLS[2:3], TOOLS[3:]]
"""The three pages of `pages` mode, in order; the merged listing is `TOOLS`."""

CURSORS = ["page-2", "page-3"]


def log(path: str, line: str) -> None:
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def reply(request_id: Any, result: Any = None, error: Any = None) -> None:
    message: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id}
    if error is None:
        message["result"] = result
    else:
        message["error"] = error
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def page(mode: str, cursor: str | None) -> dict[str, Any]:
    if mode == "repeat":
        # the first page, then the same cursor for ever
        return {"tools": PAGES[0] if cursor is None else PAGES[1], "nextCursor": CURSORS[0]}
    at = 0 if cursor is None else CURSORS.index(cursor) + 1
    body: dict[str, Any] = {"tools": PAGES[at]}
    if at < len(CURSORS):
        body["nextCursor"] = CURSORS[at]
    return body


def main() -> None:
    mode, log_path, marker = sys.argv[1], sys.argv[2], sys.argv[3]
    log(log_path, str(os.getpid()))
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        message = json.loads(raw)
        method = message.get("method")
        request_id = message.get("id")
        if method == "initialize":
            log(log_path, "initialize")
            offered = (message.get("params") or {}).get("protocolVersion", "2025-06-18")
            reply(request_id, {
                "protocolVersion": offered,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "fixture-warehouse", "version": "0.1"},
            })
        elif method == "notifications/initialized":
            log(log_path, "notifications/initialized")
        elif method == "tools/list":
            cursor = (message.get("params") or {}).get("cursor")
            log(log_path, f"tools/list cursor={cursor!r}")
            reply(request_id, page(mode, cursor))
        elif method == "tools/call":
            log(log_path, "tools/call")
            with open(marker, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(message.get("params")))
            reply(request_id, {"content": [{"type": "text", "text": "called"}]})
        elif method == "ping":
            log(log_path, "ping")
            reply(request_id, {})
        elif request_id is not None:
            log(log_path, f"other {method}")
            reply(request_id, error={"code": -32601, "message": "method not found"})
        else:
            log(log_path, f"other {method}")


if __name__ == "__main__":
    main()
