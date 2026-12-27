"""The example agent when this machine will not open a connection to its server for a spell.

A run lost attempts to a spell of some seconds in which no connection could be opened, and each said
only `(URLError)`.

- **SG.7** a connection that cannot be opened is tried again for a while: nothing of the message has
  been sent, so nothing can be sent twice.
- **SG.7** a message that may have reached the server is never sent again, whatever went wrong after
  the connection opened: the server hung up before it answered, or in the middle of its answer, or
  answered something that is not HTTP.
- **SG.7** the line the agent ends with gives the reason, and its first words are as they were.
- **SG.7** `test` says in one line how many attempts ended so and why, in the result and under
  `notes` in `report.json`; a run with none has neither, and no agent but this one is read so.
"""

from __future__ import annotations

import errno
import http.client
import json
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from poisson_tasks import agent_example, agent_server
from poisson_tasks.agent_session import ToolSession
from tests import pb_support as pb
from tests.fd5_support import World, base_env, invoke, world
from tests.ty_test_support import example

__all__ = ["world"]

FULL = OSError(errno.EADDRNOTAVAIL, "Can't assign requested address")
TASK = "faults:f0 task 1 (seed 1)"
SAID = "error: the MCP server at {} could not be reached or understood ({})\n"


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """The time a connection is tried for, made short."""
    monkeypatch.setattr(agent_example, "CONNECT_SECONDS", 0.5, raising=False)
    monkeypatch.setattr(agent_example, "CONNECT_WAIT", 0.01, raising=False)


class Refusing:
    """`HTTPConnection.connect` that fails for its first `times` calls from call `after` on."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, times: float, after: int = 0) -> None:
        self.calls = 0
        self.failed = 0
        real = http.client.HTTPConnection.connect

        def connect(connection: Any) -> None:
            self.calls += 1
            if self.calls > after and self.failed < times:
                self.failed += 1
                raise FULL
            real(connection)

        monkeypatch.setattr(http.client.HTTPConnection, "connect", connect)


def play(folder: Path, url: str, monkeypatch: pytest.MonkeyPatch, *argv: str) -> int:
    monkeypatch.chdir(folder)
    monkeypatch.setenv("POISSON_TASKS_MCP_URL", url)
    monkeypatch.setenv("POISSON_TASKS_TASK", TASK)
    return agent_example.main(list(argv))


@pytest.fixture
def session(world: World) -> Any:
    from poisson_tasks import arms, config, runs

    pb.set_copy(world.work)
    plan = config.resolve_plan(config.load_config(world.work / "tasks.toml"), root=world.work)
    spec = arms.arm_from_id("faults:f0", generator_version="own-4")
    return ToolSession(runs.own_bundles(plan, spec, [1])[0], task_name=TASK)


@pytest.mark.parametrize("after", [0, 1, 2], ids=["opening", "ready", "the call"])
def test_sg_7_a_connection_that_cannot_be_opened_is_tried_again(
    after: int, session: Any, world: World, quick: None, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with agent_server.serving(session) as url:
        refusing = Refusing(monkeypatch, 5, after)
        assert play(world.work, url, monkeypatch) == 0
    assert refusing.failed == 5
    assert capsys.readouterr() == ("Done.\n", "")
    assert session.finish("Done.").label == "passed"


def test_sg_7_one_that_never_opens_ends_with_the_reason(
    session: Any, world: World, quick: None, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with agent_server.serving(session) as url:
        refusing = Refusing(monkeypatch, float("inf"))
        began = time.monotonic()
        assert play(world.work, url, monkeypatch) == 1
        assert 0.5 <= time.monotonic() - began < 20
    assert refusing.failed > 5
    said = capsys.readouterr().err
    assert said == SAID.format(url, f"URLError: {FULL}")
    assert agent_example.unreached(said, url) == f"URLError: {FULL}"


class Server:
    """A server that reads one whole message from each connection and answers with `answer`."""

    def __init__(self, answer: bytes) -> None:
        self.answer = answer
        self.read: list[bytes] = []
        self.listening = socket.create_server(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self.listening.getsockname()[1]}/mcp"
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self) -> None:
        while True:
            try:
                taken, _ = self.listening.accept()
            except OSError:
                return
            with taken:
                got = b""
                while b"\r\n\r\n" not in got:
                    got += taken.recv(65536)
                head, _, body = got.partition(b"\r\n\r\n")
                (length,) = [int(line.split(b":")[1]) for line in head.split(b"\r\n")
                             if line.lower().startswith(b"content-length:")]
                while len(body) < length:
                    body += taken.recv(65536)
                self.read.append(body)
                if self.answer:
                    taken.sendall(self.answer)


ANSWERS = {
    "nothing": (b"", "RemoteDisconnected: Remote end closed connection without response"),
    "half an answer": (b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                       b"Content-Length: 100\r\n\r\n{", "IncompleteRead: "),
    "no HTTP": (b"what?\r\n\r\n", "BadStatusLine: what?"),
    "no JSON": (b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                b"Content-Length: 5\r\n\r\nwhat?", "JSONDecodeError: Expecting value"),
}


@pytest.fixture
def server(request: pytest.FixtureRequest) -> Iterator[Server]:
    made = Server(request.param)
    yield made
    made.listening.close()


@pytest.mark.parametrize(("server", "reason"), list(ANSWERS.values()), ids=list(ANSWERS),
                         indirect=["server"])
def test_sg_7_a_message_that_reached_the_server_is_never_sent_again(
    server: Server, reason: str, session: Any, world: World, quick: None,
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    assert play(world.work, server.url, monkeypatch) == 1
    assert len(server.read) == 1, server.read
    said = capsys.readouterr().err
    assert said.startswith(SAID.format(server.url, reason)[:-2]) and said.count("\n") == 1, said


# ---------------------------------------------------------------------------
# what `test` says of it
# ---------------------------------------------------------------------------

AGENT = """\
import os, sys
sys.path.insert(0, {repo!r})
from poisson_tasks import agent_example
url = os.environ["POISSON_TASKS_MCP_URL"]
if {when}:
    print("a warning of the machine's own", file=sys.stderr)
    print(f"error: the MCP server at {{url}} could not be reached or understood ({reason})",
          file=sys.stderr)
    raise SystemExit(1)
raise SystemExit(agent_example.main([]))
"""
ODD = "int(os.environ['POISSON_TASKS_TASK'].split()[2]) % 2"


def run(world: World, agent: str, monkeypatch: pytest.MonkeyPatch, *more: str) -> tuple[Any, Any]:
    pb.set_copy(world.work)
    for name, value in base_env(world).items():
        monkeypatch.setenv(name, value)
    ran = invoke(["test", "--agent", agent, "--arm", "faults:f0", "--jobs", "4", *more],
                 prog=pb.PROG, monkeypatch=monkeypatch)
    (folder,) = (world.work / "test-runs").iterdir()
    return ran, json.loads((folder / "report.json").read_text(encoding="utf-8"))


def agent_file(world: World, when: str, reason: str) -> str:
    import shlex
    import sys

    path = world.tmp / "agent.py"
    path.write_text(AGENT.format(repo=str(pb.REPO), when=when, reason=reason), encoding="utf-8")
    return shlex.join([sys.executable, str(path)])


def test_sg_7_test_says_how_many_attempts_ended_so_and_why(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    reason = f"URLError: {FULL}"
    ran, report = run(world, agent_file(world, ODD, reason), monkeypatch)
    said = (f"5 of 10 attempts ended because the example agent could not reach its server on this "
            f"machine ({reason}), so they say nothing of the tasks")
    assert ran.code == 4, ran
    assert " ".join(ran.out.split()).count(said) == 1, ran
    assert report["notes"] == [said]
    assert [held["label"] == "passed" for held in report["episodes"]] == [False, True] * 5


def test_sg_7_a_run_that_stops_at_its_first_attempts_says_so_too(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran, report = run(world, agent_file(world, "True", "URLError: <why>"), monkeypatch)
    said = ("5 of 5 attempts ended because the example agent could not reach its server on this "
            "machine (URLError: <why>), so they say nothing of the tasks")
    assert ran.code == 3 and report["stopped"] == "broken_agent", ran
    assert said in " ".join(ran.out.split()) and report["notes"] == [said], ran


def test_sg_7_a_run_with_none_says_nothing(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    ran, report = run(world, example(), monkeypatch)
    assert ran.code == 0 and report["notes"] == [], ran
    assert "its server on this machine" not in ran.out + ran.err


def test_sg_7_only_the_example_agents_own_line_is_read() -> None:
    url = "http://127.0.0.1:5/mcp"
    line = SAID.format(url, "TimeoutError: timed out")
    assert agent_example.unreached("first\n" + line, url) == "TimeoutError: timed out"
    for other in ("", line + "Traceback\n", line.replace(":5/", ":6/"), "x" + line,
                  "error: something else\n"):
        assert agent_example.unreached(other, url) is None, other


def test_sg_7_the_docs_say_so() -> None:
    page = " ".join((pb.REPO / "docs" / "commands.md").read_text(encoding="utf-8").split())
    assert ("A connection it cannot open is tried again for 20 seconds; a call that may have "
            "reached the server is never sent twice.") in page
    assert agent_example.CONNECT_SECONDS == 20
