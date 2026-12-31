"""The harness's dated cutoff, as the harness's own `uv` sees it, on every route that has verifiers
prepare a harness program.  These need the `verifiers` extra (`tests/needs_verifiers.txt`).

Why the cutoff exists is in `tests/test_hx_plain.py`.  In short: verifiers 0.3.1 prepares the null
harness's program with `uv sync --script <program> -q --no-config`; the program bounds no
`httpx2`, so it takes 2.17.0 or later, whose client refuses the `httpx.Timeout` the program passes,
and every episode fails.  `UV_EXCLUDE_NEWER` reaches that `uv` (verifiers' subprocess runtime
passes the caller's environment through, but for names holding `API_KEY`); a pin in the user's
environment and `UV_CONSTRAINT` do not.

**How the harness's environment is seen.**  A fake `uv` sits first on the `PATH`, in a home of the
test's own (verifiers' bootstrap puts `~/.local/bin` first, and that folder is empty there).  It
answers `--help` with `--script`, so the bootstrap's guard takes it as a uv that can run the
harness and nothing is fetched; on `uv sync` it writes down what it was handed in
`UV_EXCLUDE_NEWER` and exits 1, so the harness is never prepared, no package is resolved and no
model is called.  What it wrote is exactly what the real `uv` would have been handed.

**The routes** (each a caller of verifiers' `Environment.run_slot` inside `serving()`):

- `runs.run_plan`: `poisson-tasks run` (`cli/_run.py`) and the knob probe (`knob_probe.py`);
- `calibration.run_arm` and `calibration.run_cell`: the calibration driver
  (`calibration_run.py`, through `run_arm`).

What each test holds:

- H1: on each route the harness's `uv` is handed `UV_EXCLUDE_NEWER=2026-11-30T12:00:00Z`, the
  package's `runs.HARNESS_EXCLUDE_NEWER`, when the user's environment has none, and when it holds
  the variable set empty;
- H2: a cutoff the user set, not empty, is handed on exactly as set;
- H3: the process's own environment is the same after the run as before it, whether or not the
  user set the variable;
- H5 (network): with a fresh private uv cache, verifiers' real `null/program.py`, prepared as
  verifiers prepares it with the environment the run hands the harness, resolves httpx2 below
  2.17, and the client the program builds is made; with the user's environment alone the same
  preparation gives the `Invalid timeout` TypeError.  It reads today's PyPI, so it runs only in
  the release's wheel gate, with `POISSON_TASKS_WHEEL_GATE=1`; elsewhere it is skipped.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest

from tests.fd3_support import KEY, KEY_VAR, make_plan, run_here
from tests.fd3_support import runs as runs_module
from tests.fixtures.model_server import FixtureModel

CUTOFF = "2026-11-30T12:00:00Z"
USER_CUTOFF = "2025-06-01T00:00:00Z"
VARIABLE = "UV_EXCLUDE_NEWER"
GATE = "POISSON_TASKS_WHEEL_GATE"

FAKE_UV = """#!/bin/sh
case "$*" in
  "sync --help"|"python find --help") echo "      --script <SCRIPT>  the script"; exit 0 ;;
esac
if [ "$1" = "sync" ]; then
  if [ -n "${UV_EXCLUDE_NEWER+x}" ]; then
    printf 'set:%s\\n' "$UV_EXCLUDE_NEWER" >> "$HX_LOG"
  else
    echo unset >> "$HX_LOG"
  fi
  echo "the harness's preparation is stopped here by the test" >&2
  exit 1
fi
echo "unexpected uv call: $*" >> "$HX_LOG"
exit 1
"""

DO_NOTHING_PIP = "#!/bin/sh\nexit 0\n"


def _script(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


@pytest.fixture
def harness_seen(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Path]:
    """This process set up for one run that stops at the harness's preparation: the fake `uv`
    and a do-nothing `pip` first on the `PATH`, a home of its own, the fixture's key, no proxy,
    no `UV_EXCLUDE_NEWER`, and no harness program recorded as prepared.  Yields the file the fake `uv` writes to."""
    where = tmp_path_factory.mktemp("hx")
    stubs, home = where / "bin", where / "home"
    stubs.mkdir()
    home.mkdir()
    _script(stubs / "uv", FAKE_UV)
    _script(stubs / "pip", DO_NOTHING_PIP)
    log = where / "uv-saw.txt"
    log.write_text("", encoding="utf-8")
    monkeypatch.setenv("PATH", f"{stubs}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("HX_LOG", str(log))
    monkeypatch.setenv(KEY_VAR, KEY)
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy",
                 "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.delenv(VARIABLE, raising=False)
    # verifiers keeps, for the whole process, the interpreter of every harness program it has
    # prepared (`_UV_INTERPRETERS`); after any earlier episode in this process the
    # null harness's program is in it and `uv sync` is never run.  A record of its own makes this
    # run prepare the program, as the first run of a process does.
    from verifiers.v1.runtimes.backends import subprocess as kept

    for name in ("_UV_INTERPRETERS", "_UV_LOCKS"):
        monkeypatch.setattr(kept, name, {})
    monkeypatch.setattr(kept, "_UV_READY", set())
    monkeypatch.setattr(kept, "_UV_BOOTSTRAP_LOCKS", {})
    yield log


@pytest.fixture
def fixture_model() -> Iterator[FixtureModel]:
    model = FixtureModel()
    model.start()
    try:
        yield model
    finally:
        model.close()


def _through_run(model: FixtureModel, where: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """One episode through `runs.run_plan`, the function `poisson-tasks run` calls."""
    plan = make_plan(model.base_url, seeds=(404,))
    run_here(plan, where / "runs", monkeypatch, concurrency=1)


def _through_calibration(model: FixtureModel, where: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """One episode through `calibration.run_cell`, the runner the calibration driver's
    `run_arm` is."""
    import verifiers.v1 as vf

    from poisson_tasks import calibration as cal
    from poisson_tasks import calibration_run as run

    client = vf.EvalClientConfig(base_url=model.base_url, api_key_var=KEY_VAR)
    try:
        cal.run_cell(run.spec_for("depth:d1"), seeds=(404,), attempts=1, decoding=cal.DECODING,
                     output_dir=where / "cal", model="fixture-reference", client=client)
    except Exception:
        # The fake `uv` refuses to prepare the harness; how the runner reports that is not what
        # these tests hold.  What `uv` was handed is.
        pass


ROUTES = {"run": _through_run, "calibration": _through_calibration}


def _seen(log: Path) -> list[str]:
    lines = log.read_text(encoding="utf-8").splitlines()
    assert lines, "the harness's uv was never asked to prepare the program: the route did not run"
    return sorted(set(lines))


def _environment() -> dict[str, str]:
    return dict(os.environ)


# ---------------------------------------------------------------------------
# H1: the cutoff reaches the harness on every route
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("route", sorted(ROUTES))
def test_hx_h1_the_harness_uv_is_handed_the_cutoff(
    route: str, harness_seen: Path, fixture_model: FixtureModel, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Red before the change: the harness's `uv` is handed no `UV_EXCLUDE_NEWER`, resolves
    today's PyPI, and takes the httpx2 that breaks the program."""
    ROUTES[route](fixture_model, tmp_path, monkeypatch)
    assert _seen(harness_seen) == [f"set:{CUTOFF}"]


@pytest.mark.parametrize("route", sorted(ROUTES))
def test_hx_h1_a_cutoff_set_empty_counts_as_none(
    route: str, harness_seen: Path, fixture_model: FixtureModel, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`UV_EXCLUDE_NEWER=` (set, empty) is no cutoff to uv, so the package's is handed instead.
    Red before the change: the empty value is passed through."""
    monkeypatch.setenv(VARIABLE, "")
    ROUTES[route](fixture_model, tmp_path, monkeypatch)
    assert _seen(harness_seen) == [f"set:{CUTOFF}"]


# ---------------------------------------------------------------------------
# H2: the user's own cutoff is left as set
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("route", sorted(ROUTES))
def test_hx_h2_a_cutoff_the_user_set_is_handed_on_as_set(
    route: str, harness_seen: Path, fixture_model: FixtureModel, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Holds before the change, which passes the environment through, and guards it."""
    monkeypatch.setenv(VARIABLE, USER_CUTOFF)
    ROUTES[route](fixture_model, tmp_path, monkeypatch)
    assert _seen(harness_seen) == [f"set:{USER_CUTOFF}"]


# ---------------------------------------------------------------------------
# H3: the process's own environment is unchanged by a run
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("user", [None, "", USER_CUTOFF], ids=["unset", "empty", "user-set"])
@pytest.mark.parametrize("route", sorted(ROUTES))
def test_hx_h3_the_process_environment_is_the_same_after_a_run(
    route: str, user: str | None, harness_seen: Path, fixture_model: FixtureModel,
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The cutoff is the harness's, for the run's length: a caller that goes on in the same
    process (a notebook, the calibration driver's next arm, the knob probe) finds its environment
    as it left it.  Holds before the change and guards it."""
    if user is not None:
        monkeypatch.setenv(VARIABLE, user)
    before = _environment()
    ROUTES[route](fixture_model, tmp_path, monkeypatch)
    _seen(harness_seen)
    assert _environment() == before


# ---------------------------------------------------------------------------
# H5: on today's PyPI, the cutoff is what makes the harness's client
# ---------------------------------------------------------------------------

CLIENT_CHECK = '''\
import importlib.metadata as m, httpx
from openai import AsyncOpenAI
for p in ("openai", "httpx", "httpx2", "httpcore2", "mcp", "tenacity"):
    try: print(p, m.version(p))
    except Exception: print(p, "absent")
c = AsyncOpenAI(base_url="http://127.0.0.1:9/v1", api_key="placeholder",
                timeout=httpx.Timeout(None, connect=5.0))
print("client built; timeout =", c.timeout)
'''
"""The constructor call the null harness's program makes, against a port nothing listens on,
with a placeholder key: it builds the client and opens no connection."""


def _null_program() -> str:
    import verifiers

    path = Path(verifiers.__file__).parent / "v1" / "harnesses" / "null" / "program.py"
    return path.read_text(encoding="utf-8")


def _prepared(where: Path, env: Mapping[str, str]) -> tuple[subprocess.CompletedProcess[str], Any]:
    """verifiers' program prepared as verifiers prepares it (`uv sync --script <program> -q
    --no-config`, then `uv python find --script`), in a fresh uv cache of its own, then the client
    check run on the interpreter it resolved.  Returns the check's result and the interpreter."""
    where.mkdir(parents=True)
    program = where / "program.py"
    program.write_text(_null_program(), encoding="utf-8")
    check = where / "client_check.py"
    check.write_text(CLIENT_CHECK, encoding="utf-8")
    full = {name: value for name, value in env.items() if "API_KEY" not in name.upper()}
    full["UV_CACHE_DIR"] = str(where / "uv-cache")
    uv = shutil.which("uv", path=full.get("PATH"))
    assert uv is not None, "the harness is prepared with uv"
    synced = subprocess.run([uv, "sync", "--script", str(program), "-q", "--no-config"],
                            env=full, capture_output=True, text=True, check=False, timeout=600)
    assert synced.returncode == 0, synced.stderr[-2000:]
    found = subprocess.run([uv, "python", "find", "--script", str(program), "--no-config"],
                           env=full, capture_output=True, text=True, check=True, timeout=120)
    interpreter = found.stdout.strip().splitlines()[-1]
    done = subprocess.run([interpreter, str(check)], env=full, capture_output=True, text=True,
                          check=False, timeout=120)
    return done, interpreter


def _version(output: str, name: str) -> tuple[int, ...]:
    match = re.search(rf"^{name} (\S+)$", output, re.MULTILINE)
    assert match, output
    return tuple(int(part) for part in re.findall(r"\d+", match.group(1))[:3])


def _harness_env_of_a_run() -> dict[str, str]:
    """The environment a run's harness is started with: this process's, as the run's harness
    environment leaves it."""
    with runs_module()._harness_environment():
        return dict(os.environ)


@pytest.mark.skipif(os.environ.get(GATE) != "1",
                    reason=f"reads today's PyPI: runs in the release's wheel gate ({GATE}=1)")
def test_hx_h5_on_todays_pypi_the_cutoff_makes_the_harness_client_and_without_it_breaks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Red before the change: the run's harness environment carries no cutoff, so its
    preparation takes httpx2 2.17 or later and the client check fails as the user's does."""
    monkeypatch.delenv(VARIABLE, raising=False)
    users = dict(os.environ)
    users.pop(VARIABLE, None)

    handed = _harness_env_of_a_run()
    handed_cutoff = handed.get(VARIABLE)
    broken, _ = _prepared(tmp_path / "users", users)
    made, _ = _prepared(tmp_path / "handed", handed)
    print("user's environment alone:", broken.stdout, broken.stderr[-400:], sep="\n")
    print("the environment the run hands the harness:", made.stdout, made.stderr[-400:], sep="\n")

    assert broken.returncode != 0, broken.stdout
    assert "TypeError: Invalid timeout" in broken.stderr, broken.stderr[-2000:]
    assert _version(broken.stdout, "httpx2") >= (2, 17), broken.stdout

    # Compared as a value of its own, so a failure never prints the rest of the environment.
    assert handed_cutoff == CUTOFF, handed_cutoff
    assert made.returncode == 0, made.stderr[-2000:]
    assert _version(made.stdout, "httpx2") < (2, 17), made.stdout
    assert "client built" in made.stdout, made.stdout
    assert os.environ.get(VARIABLE) is None
