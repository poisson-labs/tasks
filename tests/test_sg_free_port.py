"""`test` when this machine has no free port for an attempt's own server.

It stopped at once with an unexpected failure (exit 3), though a port is free again some seconds
later: the example agent's connection is tried again for as long.

- **SG.12** a server that finds no free port is tried again for a while, and the run goes on.
- **SG.12** one that never finds a port ends as it did, once the while is over; what finished is
  kept.
- **SG.12** any other reason is not tried again, and neither is a port that `serve` was given.
- **SG.12** a run that is stopped does not wait for the while to end.
- **SG.12** `docs/commands.md` says so.
"""

from __future__ import annotations

import errno
import socket
import time
from typing import Any

import pytest

from poisson_tasks import agent_server
from tests import pb_support as pb
from tests.fd5_support import World, world
from tests.test_sg_example_agent import run
from tests.ty_test_support import example

__all__ = ["world"]

NO_PORT = [errno.EADDRNOTAVAIL, errno.EADDRINUSE]


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent_server, "PORT_SECONDS", 0.5, raising=False)
    monkeypatch.setattr(agent_server, "PORT_WAIT", 0.01, raising=False)


class Taken:
    """`agent_server.bind` that finds no port for its first `times` calls."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, times: float, code: int) -> None:
        self.calls = 0
        real = agent_server.bind

        def bind(port: int) -> socket.socket:
            self.calls += 1
            if self.calls <= times:
                raise OSError(code, "no port")
            return real(port)

        monkeypatch.setattr(agent_server, "bind", bind)


@pytest.mark.parametrize("code", NO_PORT, ids=errno.errorcode.get)
def test_sg_12_a_run_goes_on_once_a_port_is_free(
    code: int, quick: None, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    taken = Taken(monkeypatch, 5, code)
    ran, report = run(world, example(), monkeypatch)
    assert ran.code == 0 and report["stopped"] is None, ran
    assert taken.calls == 5 + report["gate"]["total"], report


@pytest.mark.parametrize("code", NO_PORT, ids=errno.errorcode.get)
def test_sg_12_one_that_is_never_free_ends_the_wait(
    code: int, quick: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    taken = Taken(monkeypatch, float("inf"), code)
    began = time.monotonic()
    with pytest.raises(OSError) as ended, agent_server.serving(None):
        pass
    assert ended.value.errno == code and 0.5 <= time.monotonic() - began < 10
    assert taken.calls > 5


def test_sg_12_another_reason_is_not_tried_again(
    quick: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    taken = Taken(monkeypatch, float("inf"), errno.EMFILE)
    with pytest.raises(OSError), agent_server.serving(None):
        pass
    assert taken.calls == 1


def test_sg_12_a_port_that_was_named_is_refused_at_once() -> None:
    """`serve --port N` opens its port with `bind`, which never waits."""
    with agent_server.bind(0) as held:
        began = time.monotonic()
        with pytest.raises(OSError) as ended:
            agent_server.bind(held.getsockname()[1])
    assert agent_server.port_in_use(ended.value) and time.monotonic() - began < 5


def test_sg_12_a_run_that_is_stopped_does_not_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    taken = Taken(monkeypatch, float("inf"), errno.EADDRNOTAVAIL)
    began = time.monotonic()
    stopping: Any = lambda: taken.calls >= 3  # noqa: E731
    with pytest.raises(OSError), agent_server.serving(None, stopping=stopping):
        pass
    assert taken.calls == 3 and time.monotonic() - began < 5


def test_sg_12_test_hands_its_own_stop_to_the_wait(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One attempt meets an unexpected failure while the other waits for a port: the run ends then,
    and not once the whole wait is over."""
    from poisson_tasks.cli import _test

    real = _test._Run.attempt

    def attempt(self: Any, at: int, task: Any, number: int) -> Any:
        if at == 1:
            time.sleep(0.5)
            raise RuntimeError("planted")
        return real(self, at, task, number)

    monkeypatch.setattr(_test._Run, "attempt", attempt)
    Taken(monkeypatch, float("inf"), errno.EADDRNOTAVAIL)
    began = time.monotonic()
    ran, _ = run(world, example(), monkeypatch, "--jobs", "2")
    assert ran.code == 3 and time.monotonic() - began < 10, ran


def test_sg_12_the_page_says_so() -> None:
    page = " ".join((pb.REPO / "docs" / "commands.md").read_text(encoding="utf-8").split())
    assert ("When this machine has no free port for an attempt's server, `test` tries again for "
            "20 seconds.") in page
    assert agent_server.PORT_SECONDS == 20
