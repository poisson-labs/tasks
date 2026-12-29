"""The wheel gate of `scripts/release/release_checks.sh`, on both installs the package has.

The step's own lines are run, under bash with a made-up Python that writes down what it is asked and
installs nothing.

- **SN9.1**: the guided session's scenes run on an install with the `verifiers` extra, which `run`
  needs; the build is what is installed, from pypi.org alone;
- **SN9.2**: beside it an install without the extra is checked by the two scripts that hold what the
  plain install refuses, told that it is the plain one, and never given the tokenizer file by hand;
- **SN9.3**: each install and each check that fails, fails the release checks.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts" / "release"
START, END = 'step "the wheel gate"', 'step "the Prove route, end to end"'
PYTHON = r"""#!/bin/bash
printf '%q ' "$0" "$@" >> "$SAID"; echo >> "$SAID"
if [ "$1 $2" = "-m venv" ]; then
  mkdir -p "$3/bin" "$3/data"; ln -s "$STANDIN" "$3/bin/python"
elif [ "$1" = "-c" ]; then
  echo "$(dirname "$(dirname "$0")")/data"
fi
[ -z "$FAILS" ] || [[ "$0 $*" != *"$FAILS"* ]]
"""


@pytest.fixture(scope="module")
def standin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The made-up Python, one file for every test: macOS looks each new program over, for seconds."""
    python = tmp_path_factory.mktemp("standin") / "python"
    python.write_text(PYTHON, encoding="utf-8")
    python.chmod(0o755)
    return python


def gate(tmp_path: Path, python: Path, fails: str = "") -> tuple[int, list[list[str]], Path]:
    """The step run whole: what it leaves in `failed`, each Python command, and its scratch folder."""
    shutil.rmtree(tmp_path / "t", ignore_errors=True)
    for name in ("t", "out/wheel-gate", "w"):
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    (tmp_path / "tokenizer").write_text("made up\n", encoding="utf-8")
    text = (SCRIPTS / "release_checks.sh").read_text(encoding="utf-8")
    lines = text[text.index(START):text.index(END)]
    said = tmp_path / "said"
    said.unlink(missing_ok=True)
    names = {"P": python, "T": tmp_path / "t", "W": tmp_path / "w", "OUT": tmp_path / "out",
             "TOK": tmp_path / "tokenizer", "WHL": "/dist/poisson_tasks-9.9.9-py3-none-any.whl",
             "V": "9.9.9", "S": "/scripts"}
    script = "\n".join(["set -uo pipefail", "step() { :; }", "failed=0",
                        *(f"{name}={shlex.quote(str(value))}" for name, value in names.items()),
                        lines, "exit $failed"])
    ran = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60,
                         env={"PATH": os.environ["PATH"], "SAID": str(said), "FAILS": fails,
                              "STANDIN": str(python)})
    assert "not found" not in ran.stderr and "unbound" not in ran.stderr, ran.stderr
    return ran.returncode, [shlex.split(line) for line in said.read_text().splitlines()], (
        tmp_path / "t")


def installs(said: list[list[str]]) -> dict[str, list[str]]:
    """What each environment is given, by its folder: the words that name a package."""
    out = {}
    for words in said:
        if words[1:4] == ["-m", "pip", "install"]:
            assert words[words.index("--index-url") + 1] == "https://pypi.org/simple", words
            out[words[0]] = [word for word in words[4:] if ".whl" in word]
    return out


def ran(said: list[list[str]], script: str) -> list[str]:
    (words,) = [words for words in said if f"/scripts/{script}" in words]
    return words


def after(words: list[str], flag: str) -> str:
    return words[words.index(flag) + 1]


def test_sn9_1_the_scenes_run_on_the_install_with_the_extra(tmp_path: Path, standin: Path) -> None:
    code, said, scratch = gate(tmp_path, standin)
    assert code == 0, said
    driven = Path(ran(said, "drive.py")[ran(said, "drive.py").index("/scripts/drive.py") + 2])
    product = driven / "venv"
    assert installs(said)[str(product / "bin" / "python")] == [
        "/dist/poisson_tasks-9.9.9-py3-none-any.whl[verifiers]"]
    assert (product / "data" / "tokenizer").is_file()


def test_sn9_2_the_plain_install_is_checked_beside_it(tmp_path: Path, standin: Path) -> None:
    code, said, scratch = gate(tmp_path, standin)
    assert code == 0, said
    for script in ("matrix_cell.py", "bare_first_screen.py"):
        words = ran(said, script)
        plain = Path(after(words, "--venv"))
        assert installs(said)[str(plain / "bin" / "python")] == [
            "/dist/poisson_tasks-9.9.9-py3-none-any.whl"], script
        assert after(words, "--install") == "plain" and after(words, "--expect-version") == "9.9.9"
        assert not list((plain / "data").iterdir()), "the check places the tokenizer file itself"
        assert Path(after(words, "--work")).is_relative_to(scratch)
    assert after(ran(said, "matrix_cell.py"), "--tokenizer") == str(tmp_path / "tokenizer")


@pytest.mark.parametrize("fails", [
    "gate/venv/bin/python -m pip", "driver/bin/python -m pip", "plain/bin/python -m pip",
    "drive.py", "matrix_cell.py", "bare_first_screen.py",
])
def test_sn9_3_whatever_fails_fails_the_checks(
    fails: str, tmp_path: Path, standin: Path
) -> None:
    code, said, _ = gate(tmp_path, standin, fails)
    assert code == 1, (fails, said)
