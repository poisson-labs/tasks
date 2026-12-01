"""LR.21 and LR.22: `--version` prints one exact line on either install and opens no connection.

The invariants.
- **LR.21** `--version` prints exactly `poisson-tasks VERSION (verifiers V, Python P)` and a newline
  with the `verifiers` extra installed, and `poisson-tasks VERSION (verifiers not installed,
  Python P)` and a newline without it; VERSION is the distribution's metadata version, so the first
  two words are what the lab's doctor reads; exit 0; nothing on standard error.
- **LR.22** `--version` attempts no connection: in the process, with `socket.socket.connect`,
  `connect_ex`, `socket.create_connection` and `socket.getaddrinfo` recording and raising, nothing
  is recorded; started as the lab's doctor starts a tool (the installed script, an argument list
  and no shell, standard input closed, an environment of only `PATH`, `HOME`, `TMPDIR`, `LANG`,
  `LC_ALL` and `NO_COLOR=1`, and a `sitecustomize` on `PYTHONPATH` that makes every connection
  raise and logs the try), it prints the same line, exits 0 within 10 seconds and logs nothing;
  and no key-shaped value in the environment is printed.

Both run on this environment's install (lanes V and P: the editable install's script) and, in
lane W, on each venv the built wheel is installed in (`tests/test_lr_lanes.py` says how a lane W
run names them).
"""

from __future__ import annotations

import importlib.metadata
import io
import os
import platform
import subprocess
import sys
import sysconfig
import time
from pathlib import Path

import pytest

from tests.lr_support import (
    holds_a_marker,
    no_connections,
    plant_markers,
    verifiers_installed,
    write_sitecustomize,
)

DOCTOR_KEEPS = ("PATH", "HOME", "TMPDIR", "LANG", "LC_ALL")


def expected_line() -> str:
    tasks = importlib.metadata.version("poisson-tasks")
    extra = (f"verifiers {importlib.metadata.version('verifiers')}" if verifiers_installed()
             else "verifiers not installed")
    return f"poisson-tasks {tasks} ({extra}, Python {platform.python_version()})\n"


def in_process(argv: list[str]) -> tuple[int, str, str]:
    from poisson_tasks import cli

    out, err = io.StringIO(), io.StringIO()
    saved = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = out, err
    try:
        try:
            code = cli.main(argv, prog="poisson-tasks")
        except SystemExit as stop:
            code = stop.code if isinstance(stop.code, int) else 1
    finally:
        sys.stdout, sys.stderr = saved
    return int(code or 0), out.getvalue(), err.getvalue()


def installed_script() -> Path:
    script = Path(sysconfig.get_path("scripts")) / "poisson-tasks"
    assert script.is_file(), f"no poisson-tasks script at {script}"
    return script


def as_the_labs_doctor_runs_it(script: Path, tmp: Path, *, sitecustomize: bool = True
                               ) -> tuple[subprocess.CompletedProcess[str], float, Path]:
    log = tmp / "connections.log"
    env = {name: os.environ[name] for name in DOCTOR_KEEPS if name in os.environ}
    env["NO_COLOR"] = "1"
    if sitecustomize:
        env["PYTHONPATH"] = str(write_sitecustomize(tmp / "site", log))
    started = time.monotonic()
    done = subprocess.run([str(script), "--version"], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, env=env, cwd=tmp, timeout=30,
                          check=False)
    return done, time.monotonic() - started, log


# ---------------------------------------------------------------------------
# LR.21
# ---------------------------------------------------------------------------


def test_lr_21_version_prints_exactly_one_line_in_this_install() -> None:
    code, out, err = in_process(["--version"])
    assert (code, out, err) == (0, expected_line(), "")


def test_lr_21_the_line_names_this_install() -> None:
    _, out, _ = in_process(["--version"])
    if verifiers_installed():
        assert "(verifiers not installed," not in out
    else:
        assert "(verifiers not installed, Python " in out


def test_lr_21_the_first_two_words_are_the_distribution_and_its_version() -> None:
    _, out, _ = in_process(["--version"])
    assert out.split()[:2] == ["poisson-tasks", importlib.metadata.version("poisson-tasks")]


def test_lr_21_the_installed_script_prints_the_same_line(tmp_path: Path) -> None:
    done, _, _ = as_the_labs_doctor_runs_it(installed_script(), tmp_path, sitecustomize=False)
    assert (done.returncode, done.stdout, done.stderr) == (0, expected_line(), ""), done


# ---------------------------------------------------------------------------
# LR.22
# ---------------------------------------------------------------------------


def test_lr_22_version_attempts_no_connection_in_the_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plant_markers(monkeypatch)
    with no_connections(monkeypatch) as tried:
        code, out, err = in_process(["--version"])
    assert tried == [], tried
    assert (code, out, err) == (0, expected_line(), "")
    assert holds_a_marker(out + err) == []


def test_lr_22_as_the_labs_doctor_runs_it_nothing_connects(tmp_path: Path) -> None:
    done, seconds, log = as_the_labs_doctor_runs_it(installed_script(), tmp_path)
    assert done.returncode == 0, done
    assert done.stdout == expected_line() and done.stderr == "", done
    assert seconds < 10, seconds
    assert not log.exists() or log.read_text(encoding="utf-8") == "", log.read_text()


def test_lr_22_the_sitecustomize_does_catch_a_connection(tmp_path: Path) -> None:
    """The check above is not vacuous: in the same environment, a connection is caught and
    logged."""
    log = tmp_path / "connections.log"
    site = write_sitecustomize(tmp_path / "site", log)
    env = {name: os.environ[name] for name in DOCTOR_KEEPS if name in os.environ}
    env.update({"NO_COLOR": "1", "PYTHONPATH": str(site)})
    code = "import socket\ntry:\n    socket.create_connection(('127.0.0.1', 9), 1)\nexcept OSError:\n    pass\n"
    python = Path(sysconfig.get_path("scripts")) / "python"
    subprocess.run([str(python), "-c", code], env=env, cwd=tmp_path, timeout=30, check=True,
                   stdin=subprocess.DEVNULL)
    assert log.read_text(encoding="utf-8").strip() == "create_connection"


def test_lr_22_no_key_in_the_environment_is_printed_by_the_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plant_markers(monkeypatch)
    env = {**os.environ, "NO_COLOR": "1"}
    env.pop("PYTHONPATH", None)
    done = subprocess.run([str(installed_script()), "--version"], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, env=env, cwd=tmp_path, timeout=30,
                          check=False)
    assert done.returncode == 0, done
    assert holds_a_marker(done.stdout + done.stderr) == []
