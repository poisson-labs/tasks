"""LR.13: `init --mcp-command` lists a server's tools on `mcp` 1.x and 2.x, and saves the same file.

The invariant.  `init --mcp-command CMD` saves the same `tools.mcp.json` bytes on mcp 1.30.0 (the
`verifiers` extra's, lane V) and on mcp 2.3.0 (the plain install beside the lab, lane P), from a
fixture server written with the standard library: three pages, and a tool whose `x-mcp-header`
annotation is invalid.  A repeated cursor and a program that is not a server are each refused in
one line; the server is stopped before `init` returns; nothing starts without consent; and
`own/_server.py`, a module the own-tools generator hashes, is 0.4.2's byte for byte, so no
own-tools task id moves.

The fixture server is `tests/fixtures/lr/mcp_server.py`.  It speaks JSON-RPC over stdio with no MCP
library behind it, logs every message it receives, and leaves a marker file if a tool is called.

Shapes decided here
-------------------

**1. The saved file is the server's whole listing**, pages merged in the server's order, each tool
as the server sent it, in this package's canonical JSON (`{"tools": [...]}`, keys sorted, no
spaces), as 0.4.2 saves it on mcp 1.  Both lanes are held to those bytes, computed from the
fixture's own `TOOLS`, so the two lanes' files are equal because each equals them.  The tool with
the invalid annotation is in it: a client on the 2026-07-28 revision drops such a tool, the
handshake `init` makes negotiates an earlier one, and the file is what the server lists.

**2. The lister is `poisson_tasks.mcp_list.list_mcp_tools(command, *, consent)`**, outside the
hashed modules, with `ANSWER_SECONDS` 15 and `MAX_PAGES` 1000 as 0.4.2's.  `own.list_mcp_tools`
stays in the package (removing it would edit two hashed modules), and `init` does not call it.

**3. `init` runs in this process, as every in-process test of the command does**, with a standard
error that has no file behind it (as a notebook's has none).  So the lister cannot hand its own
standard error to the server's process unconditionally; where it has no file, the server's goes
elsewhere, and the listing is the same.

**4. "Stopped before `init` returns"**: the server's pid, the first line of its log, names no
running process when `init` has returned (a process that has exited and not yet been reaped
counts as stopped).
"""

from __future__ import annotations

import importlib
import importlib.metadata
import importlib.util
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import World, error_lines, invoke, world
from tests.lr_support import FIXTURES, PACKAGE, sha256, verifiers_installed

__all__ = ["world"]

SERVER = FIXTURES / "mcp_server.py"
QUIET = ["init", "--yes", "--no-fetch", "--no-check-key"]

SERVER_PY_AT_0_4_2 = "3eb5b30519a83b37b5ba8f1b7106203ff97cf08be6c27a9a125d548821b01884"
"""sha256 of `src/poisson_tasks/own/_server.py` at `v0.4.2`."""


def fixture() -> Any:
    spec = importlib.util.spec_from_file_location("lr_mcp_server", SERVER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def expected_file() -> bytes:
    """What `init` saves for the fixture's listing: the merged tools, canonical JSON."""
    return json.dumps({"tools": fixture().TOOLS}, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def server_command(where: Path, mode: str = "pages") -> tuple[str, Path, Path]:
    log, marker = where / f"server-{mode}.log", where / f"server-{mode}.marker"
    words = [sys.executable, str(SERVER), mode, str(log), str(marker)]
    return shlex.join(words), log, marker


def log_lines(log: Path) -> list[str]:
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def stopped(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True,
                           text=True, check=False).stdout.strip()
    return state == "" or state.startswith("Z")


def mcp_list() -> Any:
    return importlib.import_module("poisson_tasks.mcp_list")


# ---------------------------------------------------------------------------
# which mcp this lane runs
# ---------------------------------------------------------------------------


def test_lr_13_the_lane_holds_the_mcp_major_it_is_for() -> None:
    """Lane V (the extra, `constraints.txt`) holds mcp 2.2.0, the one verifiers installs with; lane
    P (the plain install beside the lab's `mcp>=2.3,<3`) holds a later 2.x.  mcp 1 is held by the
    plain install at its lowest versions."""
    version = importlib.metadata.version("mcp")
    if verifiers_installed():
        assert version == "2.2.0"
    else:
        assert version.split(".", 1)[0] == "2", version


# ---------------------------------------------------------------------------
# the file
# ---------------------------------------------------------------------------


def test_lr_13_init_saves_the_servers_three_pages_as_one_canonical_file(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    command, log, marker = server_command(world.tmp)
    ran = invoke([*QUIET, "--mcp-command", command], prog="poisson-tasks", monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    saved = world.work / "tools.mcp.json"
    assert saved.read_bytes() == expected_file()
    lines = log_lines(log)
    assert [line for line in lines if line.startswith("tools/list")] == [
        "tools/list cursor=None", "tools/list cursor='page-2'", "tools/list cursor='page-3'"
    ], lines
    assert "tools/call" not in lines and not marker.exists()


def test_lr_13_the_tool_with_an_invalid_x_mcp_header_is_kept(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    command, _, _ = server_command(world.tmp)
    ran = invoke([*QUIET, "--mcp-command", command], prog="poisson-tasks", monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    tools = json.loads((world.work / "tools.mcp.json").read_bytes())["tools"]
    assert [tool["name"] for tool in tools] == [tool["name"] for tool in fixture().TOOLS]
    found = next(tool for tool in tools if tool["name"] == "find_crate")
    assert found["inputSchema"]["properties"]["region"]["x-mcp-header"] == "Warehouse Region"


def test_lr_13_the_server_is_stopped_before_init_returns(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    command, log, _ = server_command(world.tmp)
    ran = invoke([*QUIET, "--mcp-command", command], prog="poisson-tasks", monkeypatch=monkeypatch)
    pid = int(log_lines(log)[0])
    assert stopped(pid), f"the server (pid {pid}) is still running after init returned"
    assert ran.code == 0, ran


# ---------------------------------------------------------------------------
# refusals
# ---------------------------------------------------------------------------


def test_lr_13_a_repeated_cursor_is_refused_in_one_line(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    command, log, _ = server_command(world.tmp, "repeat")
    ran = invoke([*QUIET, "--mcp-command", command], prog="poisson-tasks", monkeypatch=monkeypatch)
    assert ran.code == 1, ran
    errors = error_lines(ran)
    assert len(errors) == 1 and "cursor" in errors[0], ran
    assert not (world.work / "tools.mcp.json").exists()
    assert not (world.work / "tasks.toml").exists()
    pid = int(log_lines(log)[0])
    assert stopped(pid), f"the server (pid {pid}) is still running after init returned"


def test_lr_13_a_program_that_is_not_a_server_is_refused_in_one_line(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    command = shlex.join([sys.executable, "-c", "print('this is not an MCP server')"])
    ran = invoke([*QUIET, "--mcp-command", command], prog="poisson-tasks", monkeypatch=monkeypatch)
    assert ran.code == 1, ran
    assert len(error_lines(ran)) == 1, ran
    assert not (world.work / "tools.mcp.json").exists()
    assert not (world.work / "tasks.toml").exists()


def test_lr_13_nothing_starts_without_consent(world: World) -> None:
    command, log, _ = server_command(world.tmp)
    with pytest.raises(Exception) as refused:
        mcp_list().list_mcp_tools(command, consent=False)
    assert "consent" in str(refused.value)
    assert not log.exists(), "the server was started without consent"


# ---------------------------------------------------------------------------
# where the lister lives
# ---------------------------------------------------------------------------


def test_lr_13_the_lister_keeps_0_4_2s_limits_and_lists_the_same_bytes(world: World) -> None:
    lister = mcp_list()
    assert (lister.ANSWER_SECONDS, lister.MAX_PAGES) == (15, 1000)
    command, _, _ = server_command(world.tmp)
    assert lister.list_mcp_tools(command, consent=True) == expected_file()


def test_lr_13_init_does_not_call_the_hashed_modules_lister(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import own
    from poisson_tasks.own import _server

    assert callable(own.list_mcp_tools), "own.list_mcp_tools stays in the package"

    def not_this(*args: Any, **kwargs: Any) -> bytes:
        raise AssertionError("init called own.list_mcp_tools, the hashed module's lister")

    monkeypatch.setattr(own, "list_mcp_tools", not_this)
    monkeypatch.setattr(_server, "list_mcp_tools", not_this)
    command, _, _ = server_command(world.tmp)
    ran = invoke([*QUIET, "--mcp-command", command], prog="poisson-tasks", monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    assert (world.work / "tools.mcp.json").read_bytes() == expected_file()


def test_lr_13_own_server_is_0_4_2s_byte_for_byte() -> None:
    assert sha256(PACKAGE / "own" / "_server.py") == SERVER_PY_AT_0_4_2


def test_lr_13_the_lister_is_outside_the_own_tools_generators_hashed_modules() -> None:
    from poisson_tasks.own import generator

    hashed = {str(name) for name in generator.HASHED_MODULES}
    assert not any("mcp_list" in name for name in hashed), hashed
    assert (PACKAGE / "mcp_list.py").is_file()
    assert not (PACKAGE / "own" / "mcp_list.py").exists()
