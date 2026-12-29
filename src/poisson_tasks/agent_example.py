"""An agent for `poisson-tasks test` that needs no model and no key, to try the command with and
to read as an example of what an agent is handed:

    poisson-tasks test --agent 'python -m poisson_tasks.agent_example'

`test` starts it once for each attempt.  It reads three of the variables `test` sets,
`POISSON_TASKS_MCP_URL` (the address of the MCP server that serves the task's simulated tools),
`POISSON_TASKS_TASK` (the task's name, which holds its arm and its seed) and
`POISSON_TASKS_CONFIG` (the settings file `test` was given), makes the same task from that file,
or from the one its own `--config` names, calls the task's reference calls over MCP, and prints
`Done.`, its reply.  A real agent reads the request from standard input, or from
`POISSON_TASKS_REQUEST`, and decides its own calls; this one knows the answer, so every attempt
passes.

`--wrong NAME` plays one of the wrong answers the task ships with instead, and the attempt
earns the outcome that answer is named for.  For `turn_limit` it repeats its last call until the
server answers that the call limit is reached, and prints nothing.  A wrong answer whose arguments
are not a JSON object (`malformed_call_clause_2`) cannot be sent over MCP, which carries arguments
as an object, so it is refused with exit 2 before anything is sent.

`--blind-retry` plays an agent that takes a timeout for a failure.  It plays the reference calls,
and when a call answers that it timed out, and the next call due is not that same call, it makes
the call once more without checking whether the first went through.  Where it had gone through, the
tool has then run twice.  It goes by the answer alone, so it works on any tool file.

The MCP client below is the standard library's `urllib` and `json`: Streamable HTTP is one POST
for each message, answered as JSON or as one server-sent event.  It connects to 127.0.0.1 only,
and through no proxy.  Each message has a connection of its own.  One that cannot be opened is
tried again for `CONNECT_SECONDS`, since a machine that is short of ports for a moment refuses
every new one; nothing has been sent by then.  A message that may have reached the server is never
sent again, because a call made twice is another answer.  Without the first two variables it exits
2 with one line, and without the third it looks for `tasks.toml` in the current folder.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import Any

__all__ = ["main", "unreached"]

PROTOCOL = "2025-06-18"
"""The MCP protocol version this client asks for."""
TASK_NAME = re.compile(r"^(?P<arm>\S+) task \d+ \(seed (?P<seed>-?\d+)\)$")
"""A task's name as `test` gives it: `depth:d2 task 4 (seed 55)`."""
LOCAL = "http://127.0.0.1:"
LIMIT_REACHED = "call limit reached"
"""How the server's answer starts once the task's call allowance is used up."""
TIMED_OUT = " timed out; whether it went through is not known"
"""What a simulated tool's answer to a call that timed out says after the tool's name."""
MOST_CALLS = 10_000
"""Where `--wrong turn_limit` gives up, should no limit ever answer."""
TIMEOUT_SECONDS = 60
CONNECT_SECONDS = 20.0
"""How long a connection that cannot be opened is tried for."""
CONNECT_WAIT = 0.1
"""The seconds between two tries."""
UNREACHED = "could not be reached or understood"


class _Stop(Exception):
    """One line for standard error, and the exit code."""

    def __init__(self, line: str, code: int) -> None:
        super().__init__(line)
        self.line = line
        self.code = code


class _Connection(http.client.HTTPConnection):
    """A connection that is tried again for a while when it cannot be opened.  `connect` runs before
    the first byte of a message is sent, so no try sends anything twice; what goes wrong later is
    raised and never tried again.  The socket alone is dropped between two tries: `close` would
    forget the message that is waiting."""

    def connect(self) -> None:
        until = time.monotonic() + CONNECT_SECONDS
        while True:
            try:
                super().connect()
                return
            except OSError:
                if self.sock is not None:
                    self.sock.close()
                    self.sock = None
                if time.monotonic() >= until:
                    raise
                time.sleep(CONNECT_WAIT)


class _Opening(urllib.request.HTTPHandler):
    def http_open(self, request: urllib.request.Request) -> http.client.HTTPResponse:
        return self.do_open(_Connection, request)


def _reason(failed: Exception) -> str:
    """The kind of error and what it says of itself, on one line."""
    said = " ".join(str(failed.reason if isinstance(failed, urllib.error.URLError)
                        else failed).split())
    kind = type(failed).__name__
    return f"{kind}: {said}" if said else kind


def unreached(printed: str, url: str) -> str | None:
    """Why this agent ended without its server at `url`, from what it `printed` on standard error;
    `None` when that does not end in the line it prints then."""
    line = printed.rstrip("\n").rpartition("\n")[2]
    start = f"error: the MCP server at {url} {UNREACHED} ("
    return line[len(start):-1] if line.startswith(start) and line.endswith(")") else None


class _Client:
    """An MCP client over Streamable HTTP, enough to call a tool."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.session: str | None = None
        self.sent = 0
        # no proxy, whatever the environment names: the server is on this machine
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Opening)

    def _post(self, message: dict[str, Any]) -> dict[str, Any] | None:
        """Send one JSON-RPC message; the answer to it, or `None` for a notification."""
        headers = {"Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream",
                   "MCP-Protocol-Version": PROTOCOL}
        if self.session is not None:
            headers["Mcp-Session-Id"] = self.session
        request = urllib.request.Request(self.url, data=json.dumps(message).encode("utf-8"),
                                         headers=headers, method="POST")
        with self.opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            self.session = response.headers.get("Mcp-Session-Id") or self.session
            kind = response.headers.get("Content-Type", "")
            text = response.read().decode("utf-8")
        if "id" not in message:
            return None
        if kind.startswith("text/event-stream"):
            answers = [json.loads(line[len("data:"):]) for line in text.splitlines()
                       if line.startswith("data:") and line[len("data:"):].strip()]
        else:
            answers = [json.loads(text)] if text.strip() else []
        for answer in answers:
            if isinstance(answer, dict) and answer.get("id") == message["id"]:
                return answer
        raise _Stop(f"error: the server at {self.url} gave no answer to {message['method']}", 1)

    def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self.sent += 1
        answer = self._post({"jsonrpc": "2.0", "id": self.sent, "method": method,
                             "params": params})
        assert answer is not None
        return answer

    def open(self) -> None:
        """MCP's opening: `initialize`, then the notification that this side is ready."""
        answer = self._request("initialize", {
            "protocolVersion": PROTOCOL, "capabilities": {},
            "clientInfo": {"name": "poisson-tasks-agent-example", "version": "1"}})
        if "error" in answer:
            raise _Stop(f"error: the server at {self.url} refused to start a session", 1)
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def call(self, name: str, arguments: Any) -> str:
        """Call one tool; the text of its answer.  An answer that is an error is still an answer:
        a wrong call is what `--wrong` is for."""
        try:
            answer = self._request("tools/call", {"name": name, "arguments": arguments})
        except urllib.error.HTTPError:
            # the server would not take the message at all, so there is no answer to read
            return ""
        result = answer.get("result")
        if not isinstance(result, dict):
            return ""
        return "".join(str(part.get("text", "")) for part in result.get("content", [])
                       if isinstance(part, dict) and part.get("type") == "text")


def _parser() -> argparse.ArgumentParser:
    return argparse.ArgumentParser(
        prog="python -m poisson_tasks.agent_example",
        description="An agent for poisson-tasks test that needs no model and no key. It makes "
                    "the task test names from the settings file, calls the task's reference "
                    "calls over MCP at POISSON_TASKS_MCP_URL, and prints Done., so every attempt "
                    "passes. test sets POISSON_TASKS_MCP_URL and POISSON_TASKS_TASK; without "
                    "them this exits 2.",
        epilog="examples:\n"
               "  poisson-tasks test --agent 'python -m poisson_tasks.agent_example'\n"
               "  poisson-tasks test --agent 'python -m poisson_tasks.agent_example --wrong "
               "wrong_state'\n"
               "  poisson-tasks test --agent 'python -m poisson_tasks.agent_example "
               "--blind-retry'",
        formatter_class=argparse.RawDescriptionHelpFormatter)


def _task(config: str, name: str) -> Any:
    """The task `test` named, made from the settings file: the plan's arm, at the name's seed,
    which need not be one of the settings file's own."""
    found = TASK_NAME.match(name)
    if found is None:
        raise _Stop(f"error: POISSON_TASKS_TASK is {name!r}, which is not a task name as "
                    "poisson-tasks test gives one (depth:d2 task 4 (seed 55))", 2)
    from poisson_tasks import config as settings_file

    try:
        # loaded before the plan is made: without the tokenizer file this import says so, and
        # names the command that fetches it
        from poisson_tasks.own import generator  # noqa: F401
    except FileNotFoundError as missing:
        raise _Stop(f"error: {missing}", 1) from None
    try:
        settings = settings_file.load_config(config)
        if settings.own is None:
            raise _Stop(f"error: {config} has no [own] table; this agent plays tasks made from "
                        "your own tools", 2)
        plan = settings_file.resolve_plan(settings, root=Path(config).parent)
    except (OSError, settings_file.ConfigError) as refused:
        reason = refused.strerror if isinstance(refused, OSError) else str(refused)
        raise _Stop(f"error: the settings file {config} cannot be read ({reason}); --config "
                    "names it", 2) from None
    from poisson_tasks import knobs
    from poisson_tasks.runs import own_bundles

    specs = [spec for spec in plan.arms if knobs.arm_id(spec) == found["arm"]]
    if not specs:
        raise _Stop(f"error: {found['arm']} is not an arm of the plan in {config}; --config names "
                    "the settings file test was given", 2)
    try:
        return own_bundles(plan, specs[0], [int(found["seed"])])[0]
    except ValueError as refused:
        raise _Stop(f"error: {refused}", 2) from None


def _play(args: argparse.Namespace) -> int:
    url = os.environ.get("POISSON_TASKS_MCP_URL", "")
    name = os.environ.get("POISSON_TASKS_TASK", "")
    if not url or not name:
        raise _Stop("error: POISSON_TASKS_MCP_URL and POISSON_TASKS_TASK are not both set; "
                    "poisson-tasks test sets them when it starts this agent: poisson-tasks test "
                    "--agent 'python -m poisson_tasks.agent_example'", 2)
    if not url.startswith(LOCAL):
        raise _Stop(f"error: POISSON_TASKS_MCP_URL is {url}, which is not on 127.0.0.1; this "
                    "agent connects nowhere else", 2)
    config = args.config or os.environ.get("POISSON_TASKS_CONFIG") or "tasks.toml"
    task = _task(config, name)
    if args.wrong is None:
        calls = list(task.reference_calls)
    elif args.wrong in task.negative_controls:
        calls = list(task.negative_controls[args.wrong])
    else:
        raise _Stop(f"error: --wrong {args.wrong} is not a wrong answer {name} ships with; they "
                    f"are {', '.join(task.negative_controls)}", 2)
    if any(not isinstance(arguments, dict) for _, arguments in calls):
        # MCP carries a call's arguments as a JSON object: a client cannot send anything else,
        # and the server refuses the message before the task sees a call
        raise _Stop(f"error: --wrong {args.wrong} calls a tool with arguments that are not a JSON "
                    "object, which MCP cannot carry, so this agent cannot play it; verify "
                    "--self-check judges it", 2)
    client = _Client(url)
    try:
        client.open()
        for place, (tool, arguments) in enumerate(calls):
            answer = client.call(tool, json.loads(json.dumps(arguments)))
            due_again = calls[place + 1:place + 2] == [(tool, arguments)]
            if args.blind_retry and TIMED_OUT in answer and not due_again:
                client.call(tool, json.loads(json.dumps(arguments)))
        if args.wrong == "turn_limit" and calls:
            tool, arguments = calls[-1]
            for _ in range(MOST_CALLS):
                if client.call(tool, json.loads(json.dumps(arguments))).startswith(LIMIT_REACHED):
                    break
            return 0
    except (OSError, http.client.HTTPException, ValueError) as failed:
        raise _Stop(f"error: the MCP server at {url} {UNREACHED} ({_reason(failed)})", 1) from None
    sys.stdout.write("Done.\n")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Run the example agent on `argv` (the process's own arguments by default); its exit code."""
    parser = _parser()
    parser.add_argument("--config", metavar="FILE", default=None,
                        help="the settings file the task is made from (default: the one test was "
                             "given, which it names in POISSON_TASKS_CONFIG, else tasks.toml)")
    parser.add_argument("--wrong", metavar="NAME", default=None,
                        help="play this wrong answer the task ships with, as wrong_state or "
                             "turn_limit, instead of the reference calls (default: none)")
    parser.add_argument("--blind-retry", action="store_true",
                        help="play the reference calls, and make a call that timed out once more "
                             "without checking whether it went through (default: no)")
    args = parser.parse_args(argv)
    if args.blind_retry and args.wrong is not None:
        parser.error("--blind-retry and --wrong are two ways to go wrong; give one of them")
    try:
        return _play(args)
    except _Stop as stop:
        sys.stderr.write(stop.line + "\n")
        return stop.code


if __name__ == "__main__":
    raise SystemExit(main())
