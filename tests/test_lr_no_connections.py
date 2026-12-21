"""`lr_support.no_connections` leaves the socket functions as it found them.

The guard replaces `socket.socket.connect`, `connect_ex`, `socket.create_connection` and
`socket.getaddrinfo` with functions that refuse.  Code run inside it may patch the same attributes
through the test's `monkeypatch`, as the in-process command runner's network guard does with
`getaddrinfo`; that monkeypatch then holds the refusing function as the value to restore, and
undoing it at teardown used to put the refusing function back for every later test in the
process.  Here a patch made inside the guard through the test's monkeypatch, and one made inside
and left in place, both leave the originals once the guard exits and once the monkeypatch is
undone.
"""

from __future__ import annotations

import socket
from typing import Any

import pytest

from tests.lr_support import ConnectionTried, no_connections

GUARDED: tuple[tuple[Any, str], ...] = (
    (socket.socket, "connect"), (socket.socket, "connect_ex"),
    (socket, "create_connection"), (socket, "getaddrinfo"),
)
MISSING = object()


def current() -> list[Any]:
    return [getattr(owner, name) for owner, name in GUARDED]


def own_values() -> list[Any]:
    """Each attribute as its owner itself holds it (a method `socket.socket` inherits is
    `MISSING`), so that a failing run can put back exactly what it found."""
    return [vars(owner).get(name, MISSING) for owner, name in GUARDED]


def put_back(values: list[Any]) -> None:
    for (owner, name), value in zip(GUARDED, values):
        if value is MISSING:
            if name in vars(owner):
                delattr(owner, name)
        else:
            setattr(owner, name, value)


def ignore(*args: Any, **kwargs: Any) -> None:
    return None


def test_the_socket_functions_are_the_originals_once_the_guard_exits() -> None:
    found, own = current(), own_values()
    test_patch = pytest.MonkeyPatch()
    try:
        with no_connections(test_patch) as tried:
            with socket.socket() as sock:
                for owner, name in GUARDED:
                    target = sock if owner is socket.socket else owner
                    with pytest.raises(ConnectionTried):
                        getattr(target, name)(("127.0.0.1", 9))
            assert len(tried) == len(GUARDED), tried
            for owner, name in GUARDED:
                test_patch.setattr(owner, name, ignore)
            owner, name = GUARDED[-1]
            setattr(owner, name, ignore)
        assert current() == found, "on exit the guard did not restore what it found"
    finally:
        test_patch.undo()
    after = current()
    put_back(own)
    assert after == found, [f"{name}: {value!r}" for (_, name), value in zip(GUARDED, after)]
