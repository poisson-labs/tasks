"""One `poisson-tasks` command in a process of its own that records every path it writes, for
`tests/test_vu_places.py`: `python -P tests/vu_writes_child.py RECORD ARGV...`.

The recorder is `tests/fd3_child.py`'s, installed before anything of Tasks is imported.
"""

from __future__ import annotations

import runpy
import sys
from pathlib import Path


def main() -> int:
    recorder = runpy.run_path(str(Path(__file__).with_name("fd3_child.py")), run_name="recorder")
    recorder["_audit"](sys.argv[1])
    from poisson_tasks.cli import main as command

    code = command(sys.argv[2:], prog="poisson-tasks")
    return code if isinstance(code, int) else 0


if __name__ == "__main__":
    raise SystemExit(main())
