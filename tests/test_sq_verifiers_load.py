"""A verifiers that is installed and does not load is said, by `doctor`, `run` and `export`.

Two ways it does not load: beside a `renderers` without a name it takes, and with a module of its
own that a run asks for late. In both `import verifiers` itself works.

- **SQ8.1**: `doctor`'s harness row is not ok, says what failed and the line that mends it;
- **SQ8.2**: `run` and `export --to verifiers` are refused in one line with the same reason and
  the same command, before a plan is shown, a key is read or a file written;
- **SQ8.3**: where it loads, nothing is said, and it is loaded once, in a process of its own.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.fd3_support import KEY_VAR
from tests.fd5_support import World, fixture_flags, invoke, next_commands, world, write_config
from tests.ty_support import PROG

__all__ = ["world"]

MENDS = 'pip install "poisson-tasks[verifiers]"'
LATE = """
import sys
class Gone:
    def find_spec(self, name, path=None, target=None):
        if name == "verifiers.v1.cli.output":
            raise ImportError("no such part as cli.output")
sys.meta_path.insert(0, Gone())
"""
WHY = {"renderers": "cannot import name 'RendererConfig' from 'renderers'",
       "late": "no such part as cli.output"}


@pytest.fixture(autouse=True)
def looked_at_afresh() -> Iterator[None]:
    from poisson_tasks.cli._common import verifiers_fault

    verifiers_fault.cache_clear()
    yield
    verifiers_fault.cache_clear()


@pytest.fixture
def settings(world: World) -> Path:
    path = world.work / "tasks.toml"
    write_config(path, fixture_flags("http://127.0.0.1:9/v1"))
    return path


@pytest.fixture(params=list(WHY))
def why(request: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    beside = tmp_path / "beside"
    if request.param == "renderers":
        (beside / "renderers").mkdir(parents=True)
        for name in ("__init__.py", "base.py"):
            (beside / "renderers" / name).write_text("", encoding="utf-8")
    else:
        beside.mkdir()
        (beside / "sitecustomize.py").write_text(LATE, encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(beside))
    assert subprocess.run([sys.executable, "-c", "import verifiers"], check=False).returncode == 0
    return WHY[request.param]


def test_sq8_1_doctor_says_that_it_does_not_load(
    why: str, settings: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(KEY_VAR, "made-up")
    ran = invoke(["doctor", "--offline", "--json"], prog=PROG, monkeypatch=monkeypatch)
    row = json.loads(ran.out)["checks"]["harness"]
    assert ran.code == 4 and row["status"] == "bad", ran
    assert row["text"] == (
        f"verifiers is installed and does not load ({why}), so run and export --to verifiers are "
        f"not available here; {MENDS} puts that right")
    settings.unlink()
    ran = invoke(["doctor", "--offline", "--json"], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0 and json.loads(ran.out)["checks"]["harness"]["status"] == "note", ran


@pytest.mark.parametrize("argv", [["run", "--yes"], ["run", "--dry-run"],
                                  ["export", "--to", "verifiers"]], ids=lambda argv: argv[-1])
def test_sq8_2_run_and_export_are_refused_in_the_same_line(
    argv: list[str], why: str, settings: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = sorted(world.work.rglob("*"))
    ran = invoke(argv, prog=PROG, monkeypatch=monkeypatch, check=False)
    what = " ".join(argv) if argv[0] == "export" else "run"
    assert ran.code == 1 and ran.out == "", ran
    assert " ".join(ran.err.split()).startswith(
        f"error: {what} needs verifiers, which is installed here and does not load ({why})"), ran
    assert next_commands(ran.err) == [MENDS], ran
    assert sorted(world.work.rglob("*")) == before


def test_sq8_3_where_it_loads_nothing_is_said_and_it_is_loaded_once(
    settings: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks.cli import _common

    started: list[Any] = []
    real = subprocess.run
    monkeypatch.setattr(subprocess, "run",
                        lambda argv, **how: (started.append(argv), real(argv, **how))[1])
    assert [_common.verifiers_fault(), _common.verifiers_fault()] == [None, None]
    assert len(started) == 1 and started[0][0] == sys.executable
    ran = invoke(["doctor", "--offline", "--json"], prog=PROG, monkeypatch=monkeypatch)
    assert json.loads(ran.out)["checks"]["harness"]["status"] == "ok", ran
    assert len(started) == 1

    # a process that cannot be started says nothing of verifiers
    _common.verifiers_fault.cache_clear()
    monkeypatch.setattr(sys, "executable", "/no/such/python")
    assert _common.verifiers_fault() is None and len(started) == 2


def test_sq8_3_without_the_tokenizer_file_verifiers_is_not_blamed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import poisson_tasks
    from poisson_tasks.cli import _common

    package = Path(poisson_tasks.__file__).parent
    shutil.copytree(package, tmp_path / "poisson_tasks",
                    ignore=shutil.ignore_patterns("*.tiktoken", "__pycache__"))
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    assert _common.verifiers_fault() is None
