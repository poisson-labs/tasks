"""`scripts/release/install_from_pypi.py` asked for pipx installs alone.

- **SG.10** it stopped after the install, with "No such file or directory", since only the pip and uv
  installs made the folder it links the environment into.  It now ends as they do: the link, the
  frozen list and the record are there.

pipx, uv and Python are stand-ins on the script's own terms (`SCRATCH/pipx-venv/bin/pipx`, `uv` on
the PATH, `RELEASE_PY311`), so nothing is fetched and nothing is installed.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "release" / "install_from_pypi.py"
PIPX = """#!/bin/sh
case "$1" in
  install) mkdir -p "$PIPX_HOME/venvs/poisson-tasks/bin"
           : > "$PIPX_HOME/venvs/poisson-tasks/bin/python";;
  --version) echo 1.18.4;;
esac
"""
UV = """#!/bin/sh
echo "poisson-tasks==9.9.9"
"""


def program(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def test_sg_10_pipx_installs_alone_end_as_the_others_do(tmp_path: Path) -> None:
    scratch = tmp_path / "scratch"
    program(scratch / "pipx-venv" / "bin" / "pipx", PIPX)
    program(tmp_path / "bin" / "uv", UV)
    tags = ["py311-pipx", "py312-pipx"]
    done = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "9.9.9", str(scratch), *tags],
        env={"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin", "HOME": str(tmp_path),
             "RELEASE_PY311": sys.executable, "RELEASE_PY312": sys.executable},
        capture_output=True, text=True, timeout=120)
    assert done.returncode == 0 and "ALL INSTALLED" in done.stdout, done
    for tag in tags:
        made = scratch / "venvs" / tag
        home = scratch / f"pipx-home-{tag.split('-')[0]}" / "venvs" / "poisson-tasks"
        assert made.is_symlink() and made.resolve() == home.resolve(), tag
        assert (scratch / "matrix" / f"{tag}.freeze.txt").read_text() == "poisson-tasks==9.9.9\n"
        record = json.loads((scratch / "matrix" / f"{tag}.install.json").read_text())
        assert (record["exit"], record["packages"], record["how"]) == (0, 1, "pipx"), record
