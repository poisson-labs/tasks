"""A made-up agent for the `tests/test_ty_test*.py` tests: `poisson-tasks test --agent CMD` starts
it once per attempt.  It calls no model; what it does is written down by the test beforehand.

    python tests/ty_test_agent.py SCRIPT
    python tests/ty_test_agent.py --example-without-verifiers [ARGS ...]

**SCRIPT** is a JSON file:

- `log`: a file each attempt appends one JSON line to as it starts, and one as it ends;
- `counters`: a folder in which each attempt claims its number for its task, so the test can give
  the first attempt at a task one behaviour and the second another, whatever runs at once;
- `tasks`: for a task's name (`POISSON_TASKS_TASK`), the behaviours of its attempts in order (the
  last one repeats); `default`: the behaviour of a task not listed.

A behaviour is an object, every key optional:

- `stdout_hex`, `stderr_hex`: bytes written to that stream first, as hex;
- `sleep_before`: seconds to wait before any call;
- `child`: start a child process in this one's process group that writes its process id to the
  log and then sleeps; with `child_ignores_term`, the child ignores SIGTERM;
- `ignore_term`: this process ignores SIGTERM;
- `calls`: the tool calls to make over MCP, `[name, arguments]` each, in order; with
  `past_errors`, one the server answers with a protocol error, as mcp 2 does where a tool raises,
  does not end the agent;
- `until_limit`: after `calls`, repeat the last call until the server answers that the call
  limit is reached;
- `sleep_after`: seconds to wait after the calls;
- `reply`: printed on standard output, as UTF-8, when not null;
- `exit`: the exit code (default 0).

Every attempt's start line holds the five `POISSON_TASKS_*` variables, the marker variable
`TY_TEST_MARK`, the folder it runs in, every byte read from standard input until it closed, and
the messages file's contents, so the test sees what the command handed over.

The MCP client is written here with the standard library, Streamable HTTP by hand: `initialize`,
`notifications/initialized`, then each `tools/call`, answered as JSON or as server-sent events.
It needs neither `mcp` major, so an attempt costs little more than starting Python.

**`--example-without-verifiers`** runs `python -m poisson_tasks.agent_example ARGS` with
`verifiers` made unimportable, recording any attempt to import it in the log named by
`TY_TEST_LOG`: the example agent on the plain install.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

PROTOCOL = "2025-06-18"
VARIABLES = ("POISSON_TASKS_MCP_URL", "POISSON_TASKS_REQUEST", "POISSON_TASKS_SYSTEM",
             "POISSON_TASKS_TASK", "POISSON_TASKS_MESSAGES")


def entries(path: str) -> list[dict[str, Any]]:
    """The log's entries so far.  Agents add to it while it is read, so what follows the last
    line ending is a line still being written, and is passed over; a whole line that is not JSON
    is an error."""
    whole = Path(path).read_bytes().rpartition(b"\n")[0]
    return [json.loads(line) for line in whole.split(b"\n") if line]


def _log(path: str, entry: dict[str, Any]) -> None:
    line = (json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8")
    descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(descriptor, line)
    finally:
        os.close(descriptor)


def _claim(folder: str, task: str) -> int:
    """This attempt's number at its task, from 1: the first number whose file this process
    makes."""
    Path(folder).mkdir(parents=True, exist_ok=True)
    safe = "".join(ch if ch.isalnum() else "-" for ch in task)
    number = 1
    while True:
        try:
            os.close(os.open(os.path.join(folder, f"{safe}.{number}"),
                             os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            return number
        except FileExistsError:
            number += 1


class Client:
    """A Streamable HTTP MCP client, enough for `tools/call`."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.session: str | None = None
        self.ids = iter(range(1, 1_000_000))

    def _post(self, body: dict[str, Any]) -> Any:
        headers = {"Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream",
                   "MCP-Protocol-Version": PROTOCOL}
        if self.session is not None:
            headers["Mcp-Session-Id"] = self.session
        request = urllib.request.Request(self.url, data=json.dumps(body).encode("utf-8"),
                                         headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=60) as response:
            found = response.headers.get("mcp-session-id")
            if found:
                self.session = found
            kind = response.headers.get("content-type", "")
            text = response.read().decode("utf-8")
        if "id" not in body or not text.strip():
            return None
        if kind.startswith("text/event-stream"):
            for line in text.splitlines():
                if line.startswith("data:"):
                    held = json.loads(line[len("data:"):].strip())
                    if held.get("id") == body["id"]:
                        return held
            raise RuntimeError(f"no answer to request {body['id']} in {text!r}")
        return json.loads(text)

    def request(self, method: str, params: dict[str, Any]) -> Any:
        answered = self._post({"jsonrpc": "2.0", "id": next(self.ids), "method": method,
                               "params": params})
        if "error" in answered:
            raise RuntimeError(f"{method}: {answered['error']}")
        return answered["result"]

    def open(self) -> None:
        self.request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                    "clientInfo": {"name": "ty-test-agent", "version": "0"}})
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def call(self, name: str, arguments: Any) -> str:
        result = self.request("tools/call", {"name": name, "arguments": arguments})
        return "".join(str(part.get("text", "")) for part in result.get("content", [])
                       if part.get("type") == "text")


def _child(log: str, ignores_term: bool) -> None:
    code = ("import json, os, signal, sys, time\n"
            + ("signal.signal(signal.SIGTERM, signal.SIG_IGN)\n" if ignores_term else "")
            + "line = json.dumps({'child': os.getpid(), 'parent': os.getppid()}) + '\\n'\n"
            + f"fd = os.open({log!r}, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)\n"
            + "os.write(fd, line.encode()); os.close(fd)\n"
            + "time.sleep(600)\n")
    subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _wait_for_child(log: str, parent: int) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if any(entry.get("parent") == parent for entry in entries(log)):
            return
        time.sleep(0.05)


def run(script_path: str) -> int:
    script = json.loads(Path(script_path).read_text(encoding="utf-8"))
    log = script["log"]
    task = os.environ.get("POISSON_TASKS_TASK", "")
    number = _claim(script["counters"], task)
    plays = script.get("tasks", {}).get(task) or [script.get("default", {})]
    how: dict[str, Any] = plays[min(number, len(plays)) - 1]
    stdin = sys.stdin.buffer.read()
    messages_path = os.environ.get("POISSON_TASKS_MESSAGES")
    messages = None
    if messages_path:
        try:
            messages = json.loads(Path(messages_path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            messages = f"unreadable: {error}"
    _log(log, {"event": "start", "task": task, "attempt": number, "pid": os.getpid(),
               "pgid": os.getpgid(0), "time": time.time(), "cwd": os.getcwd(),
               "env": {name: os.environ.get(name) for name in (*VARIABLES, "TY_TEST_MARK")},
               "stdin_hex": stdin.hex(), "messages": messages})
    if how.get("ignore_term"):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    for stream, key in ((sys.stdout, "stdout_hex"), (sys.stderr, "stderr_hex")):
        if how.get(key):
            stream.buffer.write(bytes.fromhex(how[key]))
            stream.buffer.flush()
    if how.get("child"):
        _child(log, bool(how.get("child_ignores_term")))
        _wait_for_child(log, os.getpid())
    time.sleep(float(how.get("sleep_before", 0)))
    answers: list[str] = []
    calls = how.get("calls") or []
    if calls:
        client = Client(os.environ["POISSON_TASKS_MCP_URL"])
        client.open()
        for name, arguments in calls:
            try:
                answers.append(client.call(name, arguments))
            except RuntimeError as error:
                if not how.get("past_errors"):
                    raise
                answers.append(str(error))
        if how.get("until_limit"):
            name, arguments = calls[-1]
            for _ in range(1000):
                said = client.call(name, arguments)
                answers.append(said)
                if said.startswith("call limit reached"):
                    break
    time.sleep(float(how.get("sleep_after", 0)))
    if how.get("reply") is not None:
        sys.stdout.buffer.write(str(how["reply"]).encode("utf-8"))
        sys.stdout.buffer.flush()
    _log(log, {"event": "end", "task": task, "attempt": number, "pid": os.getpid(),
               "time": time.time(), "answers": answers})
    return int(how.get("exit", 0))


def example_without_verifiers(argv: list[str]) -> int:
    import importlib.abc
    import importlib.machinery
    import runpy
    from collections.abc import Sequence

    log = os.environ["TY_TEST_LOG"]

    class NoVerifiers(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname: str, path: Sequence[str] | None = None,
                      target: Any = None) -> importlib.machinery.ModuleSpec | None:
            if fullname == "verifiers" or fullname.startswith("verifiers."):
                _log(log, {"event": "import verifiers", "name": fullname})
                raise ModuleNotFoundError(f"No module named {fullname!r}", name=fullname)
            return None

    sys.meta_path.insert(0, NoVerifiers())
    sys.argv = ["poisson_tasks.agent_example", *argv]
    try:
        runpy.run_module("poisson_tasks.agent_example", run_name="__main__", alter_sys=True)
    except SystemExit as ended:
        return ended.code if isinstance(ended.code, int) else (0 if ended.code is None else 1)
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["--example-without-verifiers"]:
        raise SystemExit(example_without_verifiers(sys.argv[2:]))
    raise SystemExit(run(sys.argv[1]))
