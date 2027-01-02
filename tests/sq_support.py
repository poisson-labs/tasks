"""Shared by the `tests/test_sq_*.py` tests: a page of the docs, one of its sections, a copy of the
payments set, and a command run on it."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from tests.test_dw_gate_workflow import SET

REPO = Path(__file__).resolve().parents[1]


def page(name: str) -> str:
    return (REPO / name).read_text(encoding="utf-8")


def flat(text: str) -> str:
    return " ".join(text.split())


def section(text: str, heading: str) -> str:
    """From a heading to the next one of its level or above."""
    level = heading.split(" ")[0]
    start = text.index(f"\n{heading}\n") + 1
    after = re.search(rf"^#{{1,{len(level)}}} ", text[start + len(heading):], re.MULTILINE)
    return text[start:] if after is None else text[start:start + len(heading) + after.start()]


def own_agent() -> str:
    return section(page("sets/payments-back-office/README.md"), "## Run your own agent")


def payments_set(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("tools.json", "tasks.toml"):
        shutil.copy2(SET / name, folder / name)
    return folder


def tasks(folder: Path, *argv: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PATH": f"{Path(sys.executable).parent}:{os.environ['PATH']}"}
    return subprocess.run([sys.executable, "-m", "poisson_tasks", *argv], cwd=folder, env=env,
                          capture_output=True, text=True, timeout=300, check=False)
