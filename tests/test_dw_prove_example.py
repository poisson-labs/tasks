"""The commands the Prove example ends with run as they are printed.

`python -m poisson_tasks.prove_example` ends by printing how to look at its episodes. Prove's
`inspect` then ends with a `next:` line that calls one episode again. Every one of these commands
runs, copied as it is and in the order it is printed, with nothing set beforehand: no `PYTHONPATH`,
and no path changed by hand. The example then names the page that compares an agent before and
after a change, and so does `docs/prove.md`.

The wheel is installed with its `prove` extra into an environment of its own, from PyPI, as
`tests/test_px_prove_example.py` does: this needs the network.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from tests.fd6_support import REPO, built_wheel, wheel_names
from tests.test_px_prove_example import MODULE, child_env, run, with_prove

__all__ = ["built_wheel", "wheel_names", "with_prove"]

TRACE_PAGE = "https://github.com/poisson-labs/trace/blob/main/docs/recipes/with-tasks-and-prove.md"


def shell(python: Path, script: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    """`script` under bash, with the environment's commands first on the path."""
    env = child_env(cwd.parent / "home")
    env["PATH"] = f"{python.parent}:{env['PATH']}"
    assert "PYTHONPATH" not in env
    return subprocess.run(["bash", "-e", "-c", script], cwd=cwd, env=env, capture_output=True,
                          text=True, timeout=600, check=False)


@pytest.mark.parametrize("store", [None, "a folder/of my own"])
def test_dw_the_examples_printed_commands_run_as_printed(
    with_prove: Path, tmp_path: Path, store: str | None
) -> None:
    work = tmp_path / "work"
    done = run(with_prove, ["-m", MODULE, *(["--store", store] if store else [])], work)
    assert done.returncode == 0, (done.stdout + done.stderr)[-3000:]
    ending = done.stdout[done.stdout.index("\nthe store is at "):]
    printed = [line[2:] for line in ending.splitlines() if line.startswith("  ")]
    assert printed[-1] == TRACE_PAGE, ending
    commands = printed[:-1]
    assert [command.split()[0] for command in commands] == ["cd", "poisson-prove"], ending

    looked = shell(with_prove, "\n".join(commands), work)
    assert looked.returncode == 0, looked.stdout + looked.stderr
    assert looked.stdout.startswith("ok  8 of 8 episodes"), looked.stdout
    again = re.findall(r"^  next: (.*)$", looked.stdout, re.MULTILINE)
    assert len(again) == 1 and " --try " in again[0], looked.stdout

    called = shell(with_prove, f"{commands[0]}\n{again[0]} --yes", work)
    assert called.returncode == 0, called.stdout + called.stderr
    assert 'the rollout ran once and returned "passed"' in called.stdout, called.stdout


def test_dw_the_page_leads_on_to_the_same_comparison() -> None:
    text = (REPO / "docs" / "prove.md").read_text(encoding="utf-8")
    after = text[text.index("### The scripted path, end to end"):]
    assert f"]({TRACE_PAGE})" in after[:after.index("\n### ", 1)]
