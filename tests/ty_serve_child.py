"""Run the command once in a fresh interpreter, for the `tests/test_ty_serve*.py` tests:
`python -P tests/ty_serve_child.py JOB`.

The job is JSON: `argv` and `prog`, passed to `poisson_tasks.cli.main`; `events`, a file this
appends to; and, when the test sets them:
- `block_verifiers`: `verifiers` cannot be imported, and every attempt to import it is recorded;
- `break_session`: making a `ToolSession` raises, an unexpected failure before anything is served;
- `package_must_be`: a folder the imported `poisson_tasks` must come from (a copy on the path).

Before anything is imported it installs an audit hook that records every socket event, with the
address and the socket's family of each `bind` and `connect`, and refuses any connection or name
lookup that is not on this machine.  Each event is one JSON line, written and flushed the moment it
happens, so the file holds every event however the process ends, also when the command writes
what it must and leaves at once.  SIGINT is Python's default here: a process started from a
background job inherits it ignored, and these tests send it.  Stdout, stderr and stdin are the
process's own: the test reads and writes them as an agent or a user would.
"""

from __future__ import annotations

import importlib.abc
import importlib.machinery
import ipaddress
import json
import signal
import socket
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

_EVENTS: list[Any] = []


def _write(*event: Any) -> None:
    handle = _EVENTS[0]
    handle.write(json.dumps(list(event), default=str) + "\n")
    handle.flush()


def _loopback(host: Any) -> bool:
    if isinstance(host, bytes):
        host = host.decode()
    if not isinstance(host, str):
        return False
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:
        return False


def _family(sock: Any) -> str:
    try:
        return socket.AddressFamily(sock.family).name
    except (AttributeError, ValueError):
        return "unknown"


def _hook(event: str, args: tuple[Any, ...]) -> None:
    if not event.startswith("socket."):
        return
    if event == "socket.getaddrinfo":
        host = args[0].decode() if isinstance(args[0], bytes) else args[0]
        _write("getaddrinfo", str(host))
        if host is not None and not _loopback(host):
            raise socket.gaierror(socket.EAI_NONAME, f"{host}: the test allows no network")
    elif event in ("socket.bind", "socket.connect"):
        sock, address = args[0], args[1]
        shown = list(address) if isinstance(address, tuple) else str(address)
        _write(event.removeprefix("socket."), _family(sock), shown)
        if event == "socket.connect" and _family(sock) in ("AF_INET", "AF_INET6") and not (
            isinstance(address, tuple) and _loopback(address[0])
        ):
            raise ConnectionRefusedError(f"{address}: the test allows no network")
    else:
        _write(event.removeprefix("socket."))


class _NoVerifiers(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname: str, path: Sequence[str] | None = None,
                  target: Any = None) -> importlib.machinery.ModuleSpec | None:
        if fullname == "verifiers" or fullname.startswith("verifiers."):
            _write("import verifiers", fullname)
            raise ModuleNotFoundError(f"No module named {fullname!r}", name=fullname)
        return None


def main() -> int:
    signal.signal(signal.SIGINT, signal.default_int_handler)
    job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    _EVENTS.append(open(job["events"], "a", encoding="utf-8"))  # noqa: SIM115 - open to the end
    sys.addaudithook(_hook)
    if job.get("block_verifiers"):
        for name in [n for n in sys.modules if n == "verifiers" or n.startswith("verifiers.")]:
            del sys.modules[name]
        sys.meta_path.insert(0, _NoVerifiers())
    import poisson_tasks

    if job.get("package_must_be"):
        where = Path(poisson_tasks.__file__ or "").resolve().parent.parent
        if where != Path(job["package_must_be"]).resolve():
            raise SystemExit(f"poisson_tasks came from {where}, not the copy")
    if job.get("break_session"):
        from poisson_tasks import agent_session

        def broken(self: Any, *args: Any, **kwargs: Any) -> None:
            raise RuntimeError("a failure planted by the test")

        agent_session.ToolSession.__init__ = broken  # type: ignore[method-assign]
    from poisson_tasks.cli import main as command

    code = command(list(job["argv"]), prog=job["prog"])
    for stream in (sys.stdout, sys.stderr):
        if not stream.closed:  # as the interpreter does on the way out
            stream.flush()
    return code if isinstance(code, int) else 1


if __name__ == "__main__":
    raise SystemExit(main())
