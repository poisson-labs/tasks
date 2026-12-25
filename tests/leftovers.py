"""Stop the processes a test run leaves running, however the run ends.

A test stops the servers it starts, but not when an assertion fails first or the run is killed: a
fixture's teardown does not run after SIGKILL, and a server in a session of its own outlives the
run. Left alone, each holds its memory until the machine restarts.

`watching(folder)` starts this file as a process of its own, holding a pipe from the run. The pipe
closes when the run ends in any way. The watcher then stops every process whose working directory
is in `folder`, the run's own temporary folder, and prints a line for each. A run that ends by
itself repeats those lines as a warning, so a test that leaves a server is seen.

A process is stopped only when the run started it: its parent is the run or has ended, or it has
no terminal. A shell someone opened in the folder is left alone.

Not a test module.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import warnings
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

#: How long a process has to end after SIGTERM before it is killed.
GRACE = 10.0
#: How many times the folder is looked at again: a process may start another as it stops.
ROUNDS = 3


def _asked(*command: str) -> str:
    try:
        return subprocess.run(command, capture_output=True, text=True, check=False).stdout
    except OSError:
        return ""


def _working_directories(pids: list[int]) -> dict[int, str]:
    """Each process's working directory, also one that has been removed since."""
    if sys.platform == "linux":
        found = {}
        for pid in pids:
            try:
                found[pid] = os.readlink(f"/proc/{pid}/cwd").removesuffix(" (deleted)")
            except OSError:
                pass
        return found
    if not pids:
        return {}
    found, pid = {}, 0
    asked = _asked("lsof", "-a", "-d", "cwd", "-Fpn", "-p", ",".join(map(str, pids)))
    for line in asked.splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("n"):
            found[pid] = line[1:]
    return found


def left(folder: str, run: int) -> dict[int, str]:
    """The processes the run `run` left in `folder`: each one's id and command line."""
    commands = {}
    for line in _asked("ps", "-axo", "pid=,ppid=,uid=,tty=,stat=,command=").splitlines():
        pid, parent, uid, terminal, state, command = [*line.split(None, 5), ""][:6]
        ours = parent in ("1", str(run)) or terminal.startswith("?")
        if (ours and int(uid) == os.getuid() and not state.startswith("Z")
                and int(pid) not in (run, os.getpid())):
            commands[int(pid)] = command
    inside = os.path.join(folder, "")
    return {pid: commands[pid] for pid, where in _working_directories(list(commands)).items()
            if os.path.join(where, "").startswith(inside)}


def _running(pids: Iterable[int]) -> list[int]:
    """Those of `pids` that still run; one that has ended and only waits to be reaped does not."""
    asked = _asked("ps", "-o", "pid=,stat=", "-p", ",".join(map(str, pids)))
    return [int(line.split()[0]) for line in asked.splitlines() if line.split()[1][0] != "Z"]


def _signal(pids: Iterable[int], number: int) -> None:
    for pid in pids:
        try:
            os.kill(pid, number)
        except OSError:
            pass


def stop(folder: str, run: int) -> dict[int, str]:
    """Stop what the run left in `folder`; every process that was stopped."""
    stopped: dict[int, str] = {}
    for _ in range(ROUNDS):
        found = left(folder, run)
        if not found:
            break
        stopped |= found
        _signal(found, signal.SIGTERM)
        deadline = time.monotonic() + GRACE
        while (still := _running(found)) and time.monotonic() < deadline:
            time.sleep(0.1)
        _signal(still, signal.SIGKILL)
    return stopped


@contextmanager
def watching(folder: Path) -> Iterator[None]:
    """Stop what is left running in `folder` once the block, or the process it runs in, ends."""
    if os.name != "posix":
        yield
        return
    watcher = subprocess.Popen(
        [sys.executable, "-I", __file__, str(folder.resolve()), str(os.getpid())], cwd="/",
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        start_new_session=True)
    try:
        yield
    finally:
        said, _ = watcher.communicate()
        if said:
            warnings.warn(f"the tests left these processes running, and they were stopped:\n{said}",
                          stacklevel=2)


def main() -> None:
    folder, run = sys.argv[1], int(sys.argv[2])
    sys.stdin.read()
    for pid, command in stop(folder, run).items():
        try:
            print(f"  {pid}  {command[:200]}", flush=True)
        except BrokenPipeError:
            pass


if __name__ == "__main__":
    main()
