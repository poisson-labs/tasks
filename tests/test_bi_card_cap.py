"""The version 2 card's run takes a spend cap that is a finite number above zero.

- **BI10** `card_run.run_card` with a cap of `nan`, `inf`, `-inf`, 0 or below refuses in one
  `error:` line, exit 1, before the key is read or anything is written in the folder; the same
  through `python -m poisson_tasks.card_run run --cap`.  `inf` used to run with no cap at all, and
  `nan` with one no spend is ever over.
"""

from __future__ import annotations

import contextlib
import io
import subprocess
import sys
from pathlib import Path

import pytest

from tests.c2_support import KEY_VAR, LUNA, card_run, env_file
from tests.fd2_fakes import network_guard

CAPS = ["nan", "inf", "-inf", "0", "-1"]


@pytest.mark.parametrize("cap", CAPS)
def test_bi10_run_card_refuses_a_cap_that_is_not_a_finite_number_above_zero(
    cap: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "run"
    err = io.StringIO()
    with network_guard(monkeypatch), contextlib.redirect_stderr(err):
        code = card_run().run_card(folder, model=LUNA, cap=float(cap), concurrency=1,
                                   env_file=env_file(tmp_path / "keys", "not-a-key"),
                                   key_var=KEY_VAR,
                                   base_url="http://127.0.0.1:9/v1")
    assert code == 1, err.getvalue()
    lines = err.getvalue().splitlines()
    assert len(lines) == 1 and lines[0].startswith("error: the cap is "), lines
    assert "above zero" in lines[0], lines
    assert not folder.exists() or not list(folder.iterdir()), list(folder.rglob("*"))


@pytest.mark.parametrize("cap", ["nan", "inf"])
def test_bi10_the_command_line_refuses_it_too(cap: str, tmp_path: Path) -> None:
    folder = tmp_path / "run"
    done = subprocess.run(
        [sys.executable, "-m", "poisson_tasks.card_run", "run", "--model", LUNA, "--folder",
         str(folder), "--cap", cap, "--env-file", str(env_file(tmp_path / "keys", "not-a-key")),
         "--key-var", KEY_VAR, "--base-url", "http://127.0.0.1:9/v1"],
        capture_output=True, text=True, timeout=120, cwd=tmp_path)
    assert done.returncode == 1, done
    assert done.stdout == "", done
    assert done.stderr.startswith("error: the cap is "), done.stderr
    assert not folder.exists() or not list(folder.iterdir()), list(folder.rglob("*"))
