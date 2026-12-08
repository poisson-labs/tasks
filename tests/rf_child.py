"""Run the command once in a process of its own, for `tests/rf_support.py`:
`python -P tests/rf_child.py JOB.json`.

The job is JSON: `argv` and `prog`, passed to `poisson_tasks.cli.main`; `record`, the file this
writes when the command has returned; and, when given, `soft` and `hard`, the limits on open files
set before anything is imported.  A copy of the package is put first on the path by the parent
(`PYTHONPATH`), so this child sees an install without the tokenizer file or without the published
cards.

The record holds the exit code and every refusal the command built, as the file and line of the
`raise` that built it.  A connection to anything but this machine raises, as the fd5 child's do.
"""

from __future__ import annotations

import json
import resource
import signal
import sys
from pathlib import Path
from typing import Any

LOOPBACK = ("127.0.0.1", "::1", "localhost")


def _guard(event: str, args: tuple[Any, ...]) -> None:
    if event == "socket.connect":
        address = args[1]
        host = address[0] if isinstance(address, tuple) and address else address
        if isinstance(host, str) and host not in LOOPBACK and not host.startswith("/"):
            raise OSError(f"the network is refused in this test: {address!r}")


def main() -> int:
    job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    signal.signal(signal.SIGINT, signal.default_int_handler)
    if job.get("soft") is not None:
        hard = job.get("hard")
        hard = resource.getrlimit(resource.RLIMIT_NOFILE)[1] if hard is None else int(hard)
        resource.setrlimit(resource.RLIMIT_NOFILE, (min(int(job["soft"]), hard), hard))
    sys.addaudithook(_guard)

    from poisson_tasks.cli import _result, main as command

    reached: list[tuple[str, int]] = []
    original = _result.Refusal.__init__

    def built(self: Any, *args: Any, **kwargs: Any) -> None:
        frame = sys._getframe(1)
        reached.append((Path(frame.f_code.co_filename).name, frame.f_lineno))
        original(self, *args, **kwargs)

    _result.Refusal.__init__ = built  # type: ignore[method-assign]
    code = 0
    try:
        code = int(command(list(job["argv"]), prog=job["prog"]) or 0)
    except SystemExit as stop:
        code = stop.code if isinstance(stop.code, int) else 1
    finally:
        sys.stdout.flush()
        Path(job["record"]).write_text(json.dumps({"code": code, "reached": reached}),
                                       encoding="utf-8")
    return code


if __name__ == "__main__":
    sys.exit(main())
