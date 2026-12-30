"""LR.23, LR.14, LR.15 and the wheel's half of LR.21, LR.22 and LR.25: the lanes the release is
checked in.

The invariants.
- **LR.23** `tests/needs_verifiers.txt` is exact: on the plain install every listed test is skipped
  with "needs the verifiers extra", a listed test that passes fails the run, a listed file that
  cannot be imported is skipped, a listed test that hangs is stopped and skipped, a line naming
  nothing collected stops a whole-suite run, and every test the list does not name runs.  With the extra installed the list changes nothing.
- **LR.14** (lane R) from the built wheel, on Python 3.11, 3.12 and 3.13, with a cache of its own,
  `uv pip compile` against PyPI resolves A (the plain install beside the lab: `mcp>=2.3,<3`,
  `openai>=3.59`, `anthropic>=2.14`, `poisson-prove>=0.4.0`), B (the same with
  `poisson-prove>=0.5.0`), C (the `prove` extra at its floor, `poisson-prove==0.7.5`, beside the
  lab) and D (the `verifiers` extra), and fails E (the `verifiers` extra beside the lab) and F
  (0.4.2 from PyPI beside the lab), each failure naming the verifiers it pins and what stands in
  its way.
- **LR.15** (lane W) the Prove route passes: `scripts/release/prove_e2e.py` on the built wheel,
  against every final Prove release from the `prove` extra's floor on, pinned, and unpinned.
- **LR.21, LR.22** (lane W) `--version`'s exact line, and no connection as the lab's doctor runs
  it, from each venv the built wheel is installed in.
- **LR.25** (lane W) every `docs-check: run` block passes from the wheel, each in the install it
  names: `scripts/docs_blocks.py --venv VENV --install plain` on the plain install and
  `--install verifiers` on the `[verifiers]` install.

Shapes decided here
-------------------

**1. A lane names what it checks through the environment.**  Lane R sets `POISSON_TASKS_WHEEL` to
the built wheel; lane W sets it and `POISSON_TASKS_WHEEL_VENVS` to the venvs the wheel is installed
in (plain, `[verifiers]`, `[prove]`, on each Python), separated as `PATH` is.  Without them these
tests are skipped and say which variable they need; lanes V and P run everything else.  Both need
the network (PyPI), as the release's own checks do.

**2. LR.23 is shown on a suite of its own**, three small test files in a temporary folder run by a
child pytest with this plugin and a list of their own, the plain install stood in for by setting
`plain_install`.  The real list is held by running the whole suite in lane P.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import urllib.request
from pathlib import Path

import pytest

from tests.lr_support import REPO, write_sitecustomize

WHEEL = os.environ.get("POISSON_TASKS_WHEEL")
VENVS = [Path(p) for p in os.environ.get("POISSON_TASKS_WHEEL_VENVS", "").split(os.pathsep) if p]

lane_r = pytest.mark.skipif(
    not WHEEL, reason="lane R: set POISSON_TASKS_WHEEL to the built wheel (needs PyPI)")
lane_w = pytest.mark.skipif(
    not (WHEEL and VENVS),
    reason="lane W: set POISSON_TASKS_WHEEL and POISSON_TASKS_WHEEL_VENVS (needs PyPI)")

# ---------------------------------------------------------------------------
# LR.23
# ---------------------------------------------------------------------------

TOY = {
    "test_needs.py": """
        def test_needs_it():
            raise ModuleNotFoundError("No module named 'verifiers'")

        def test_listed_and_passes():
            assert True
    """,
    "test_plain.py": """
        def test_not_listed():
            assert True
    """,
    "test_cannot_import.py": """
        import verifiers_that_is_missing  # noqa: F401

        def test_never_runs():
            assert True
    """,
}


HANGS = """
    import time

    def test_waits_for_ever():
        while True:
            time.sleep(0.05)
"""


def toy_suite(root: Path, entries: list[str], *, plain: bool, hang: bool = False) -> Path:
    tests = root / "tests"
    tests.mkdir(parents=True)
    shutil.copy(REPO / "tests" / "lr_lanes.py", tests / "lr_lanes.py")
    (tests / "needs_verifiers.txt").write_text("\n".join(entries) + "\n", encoding="utf-8")
    (tests / "conftest.py").write_text(textwrap.dedent(f"""
        import tests.lr_lanes

        tests.lr_lanes.plain_install = lambda: {plain!r}
        tests.lr_lanes.LISTED_SECONDS = 2

        def pytest_configure(config):
            config.pluginmanager.register(tests.lr_lanes, "poisson-tasks-lanes")
    """), encoding="utf-8")
    for name, body in TOY.items():
        (tests / name).write_text(textwrap.dedent(body), encoding="utf-8")
    if hang:
        (tests / "test_hangs.py").write_text(textwrap.dedent(HANGS), encoding="utf-8")
    (root / "pyproject.toml").write_text('[tool.pytest.ini_options]\npythonpath = ["."]\n',
                                         encoding="utf-8")
    return root


def run_toy(root: Path, *args: str) -> tuple[int, dict[str, tuple[str, str]], str]:
    report = root / "report.xml"
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-rA", "-q",
         f"--junitxml={report}", "--basetemp", str(root / "bt"), *args],
        cwd=root, capture_output=True, text=True, timeout=300, check=False,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    outcomes: dict[str, tuple[str, str]] = {}
    if report.exists():
        import xml.etree.ElementTree as ElementTree

        for case in ElementTree.parse(report).iter("testcase"):
            name = f"{case.get('classname')}.{case.get('name')}"
            state, message = "passed", ""
            for kind in ("skipped", "failure", "error"):
                found = case.find(kind)
                if found is not None:
                    state, message = kind, found.get("message", "")
            outcomes[name] = (state, message)
    return done.returncode, outcomes, done.stdout + done.stderr


def test_lr_23_a_listed_test_is_skipped_and_a_listed_test_that_passes_fails(
    tmp_path: Path,
) -> None:
    root = toy_suite(tmp_path / "toy", ["tests/test_needs.py::test_needs_it",
                                        "tests/test_needs.py::test_listed_and_passes",
                                        "tests/test_cannot_import.py"], plain=True)
    code, outcomes, text = run_toy(root)
    assert outcomes["tests.test_needs.test_needs_it"] == ("skipped", "needs the verifiers extra"), text
    state, message = outcomes["tests.test_needs.test_listed_and_passes"]
    assert state == "failure" and "passes without verifiers" in message, text
    assert outcomes["tests.test_plain.test_not_listed"] == ("passed", ""), text
    assert code == 1, text
    assert "error" not in [state for state, _ in outcomes.values()], text


def test_lr_23_a_listed_file_that_cannot_be_imported_is_skipped(tmp_path: Path) -> None:
    root = toy_suite(tmp_path / "toy", ["tests/test_needs.py::test_needs_it",
                                        "tests/test_cannot_import.py"], plain=True)
    code, outcomes, text = run_toy(root)
    assert code == 0, text
    assert "needs the verifiers extra" in text and "error" not in text.lower().split("passed")[-1]


def test_lr_23_a_listed_test_that_hangs_is_stopped_and_skipped(tmp_path: Path) -> None:
    root = toy_suite(tmp_path / "toy", ["tests/test_needs.py::test_needs_it",
                                        "tests/test_cannot_import.py",
                                        "tests/test_hangs.py::test_waits_for_ever"],
                     plain=True, hang=True)
    code, outcomes, text = run_toy(root)
    assert outcomes["tests.test_hangs.test_waits_for_ever"] == (
        "skipped", "needs the verifiers extra"), text
    assert code == 0, text


def test_lr_23_an_unlisted_file_that_cannot_be_imported_is_an_error(tmp_path: Path) -> None:
    root = toy_suite(tmp_path / "toy", ["tests/test_needs.py::test_needs_it"], plain=True)
    code, _, text = run_toy(root)
    assert code != 0 and "verifiers_that_is_missing" in text, text


def test_lr_23_a_line_that_names_nothing_stops_a_whole_suite_run(tmp_path: Path) -> None:
    root = toy_suite(tmp_path / "toy", ["tests/test_needs.py::test_needs_it",
                                        "tests/test_cannot_import.py",
                                        "tests/test_needs.py::test_that_was_renamed"], plain=True)
    code, _, text = run_toy(root)
    assert code == 4 and "test_that_was_renamed" in text, text
    code, outcomes, text = run_toy(root, "tests/test_plain.py")
    assert code == 0 and outcomes["tests.test_plain.test_not_listed"][0] == "passed", text


def test_lr_23_with_the_extra_the_list_changes_nothing(tmp_path: Path) -> None:
    root = toy_suite(tmp_path / "toy", ["tests/test_needs.py::test_needs_it",
                                        "tests/test_needs.py::test_listed_and_passes"], plain=False)
    code, outcomes, text = run_toy(root, "tests/test_needs.py", "tests/test_plain.py")
    assert outcomes["tests.test_needs.test_needs_it"][0] == "failure", text
    assert outcomes["tests.test_needs.test_listed_and_passes"] == ("passed", ""), text
    assert code == 1, text


def test_lr_23_the_lists_entries_are_node_ids_or_files_of_this_suite() -> None:
    from tests.lr_lanes import read_list

    entries = read_list()
    assert len(entries) == len(set(entries)), "an entry is listed twice"
    for entry in entries:
        assert entry.startswith("tests/test_") and entry.split("::")[0].endswith(".py"), entry
        assert (REPO / entry.split("::")[0]).is_file(), entry


# ---------------------------------------------------------------------------
# LR.14 (lane R)
# ---------------------------------------------------------------------------

LAB = ["mcp>=2.3,<3", "openai>=3.59", "anthropic>=2.14"]
RESOLVES = {
    "A": (lambda w: [f"poisson-tasks @ {w}", *LAB, "poisson-prove>=0.4.0"], True),
    "B": (lambda w: [f"poisson-tasks @ {w}", *LAB, "poisson-prove>=0.5.0"], True),
    # Retrofitted for 0.7.0: at the extra's new floor, 0.7.5; it was 0.5.0, which the extra took.
    "C": (lambda w: [f"poisson-tasks[prove] @ {w}", "poisson-prove==0.7.5", *LAB,
                     "poisson-prove>=0.4.0"], True),
    "D": (lambda w: [f"poisson-tasks[verifiers] @ {w}"], True),
    "E": (lambda w: [f"poisson-tasks[verifiers] @ {w}", *LAB, "poisson-prove>=0.4.0"], False),
    "F": (lambda w: ["poisson-tasks==0.4.2", "mcp>=2.3,<3"], False),
}


@lane_r
@pytest.mark.parametrize("python", ["3.11", "3.12", "3.13"])
@pytest.mark.parametrize("name", sorted(RESOLVES))
def test_lr_14_the_resolves_from_the_built_wheel(name: str, python: str, tmp_path: Path) -> None:
    uv = shutil.which("uv")
    assert uv is not None, "lane R needs uv"
    assert WHEEL is not None
    wheel = Path(WHEEL).resolve().as_uri()
    lines, resolves = RESOLVES[name]
    inputs = tmp_path / f"{name}.in"
    inputs.write_text("\n".join(lines(wheel)) + "\n", encoding="utf-8")
    done = subprocess.run(
        [uv, "pip", "compile", "--no-config", "--python-version", python, "--index-url",
         "https://pypi.org/simple", str(inputs), "--no-header", "--no-annotate"],
        capture_output=True, text=True, timeout=600, check=False,
        env={**os.environ, "UV_CACHE_DIR": str(tmp_path / "cache"), "UV_NO_CONFIG": "1"},
    )
    if resolves:
        assert done.returncode == 0, done.stderr
        pins = dict(line.split("==", 1) for line in done.stdout.splitlines() if "==" in line)
        if name in "ABC":
            assert pins["mcp"].startswith("2."), pins.get("mcp")
            assert "verifiers" not in pins
        if name == "D":
            assert (pins["verifiers"], pins["mcp"]) == ("0.5.2", "2.2.0"), pins
            assert int(pins["openai"].split(".")[0]) < 3, pins
    else:
        assert done.returncode != 0, done.stdout
        # the lab's openai clashes with verifiers' as its mcp does, and the resolver names one
        pin, clash = {"E": ("verifiers==0.5.2", ("mcp", "openai")),
                      "F": ("verifiers==0.3.1", ("mcp",))}[name]
        assert pin in done.stderr and any(f"{word}>=" in done.stderr for word in clash), done.stderr


# ---------------------------------------------------------------------------
# LR.15 (lane W)
# ---------------------------------------------------------------------------


# Retrofitted for 0.7.0: the `prove` extra needs 0.7.5, so the releases the route must pass on start
# there.  They were 0.1.0 to 0.5.0, which the extra no longer takes.
PROVE_FLOOR = (0, 7, 5)


def prove_releases() -> list[str]:
    with urllib.request.urlopen("https://pypi.org/pypi/poisson-prove/json", timeout=60) as answer:
        releases = json.load(answer)["releases"]
    found = []
    for version, files in releases.items():
        if not re.fullmatch(r"\d+\.\d+\.\d+", version) or not files:
            continue
        if all(file.get("yanked") for file in files):
            continue
        key = tuple(int(x) for x in version.split("."))
        if key >= PROVE_FLOOR:
            found.append(version)
    return sorted(found, key=lambda v: tuple(int(x) for x in v.split(".")))


@lane_w
def test_lr_15_the_prove_route_passes_on_every_prove_from_the_extras_floor(tmp_path: Path) -> None:
    assert WHEEL is not None
    versions = prove_releases()
    assert versions[0] == "0.7.5", versions
    tokenizer = REPO / "src" / "poisson_tasks" / "data" / "o200k_base.tiktoken"
    failed = []
    for version in [*versions, None]:
        work = tmp_path / (version or "unpinned")
        argv = [sys.executable, "-I", str(REPO / "scripts" / "release" / "prove_e2e.py"),
                "--wheel", WHEEL, "--work", str(work), "--tokenizer", str(tokenizer),
                "--pip-cache", str(tmp_path / "pip-cache")]
        if version is not None:
            argv += ["--prove-version", version]
        done = subprocess.run(argv, capture_output=True, text=True, timeout=1800, check=False)
        last = (done.stdout.strip().splitlines() or [""])[-1]
        if done.returncode != 0 or not last.startswith("PROVE E2E OK"):
            failed.append(f"{version or 'unpinned'}: {last}")
        shutil.rmtree(work, ignore_errors=True)
    assert failed == [], failed


# ---------------------------------------------------------------------------
# LR.21, LR.22, LR.25 (lane W)
# ---------------------------------------------------------------------------


def venv_facts(venv: Path) -> dict[str, str]:
    code = ("import importlib.metadata as m, importlib.util as u, platform, json\n"
            "def v(n):\n"
            "    try:\n        return m.version(n)\n"
            "    except m.PackageNotFoundError:\n        return None\n"
            "print(json.dumps({'tasks': v('poisson-tasks'), 'verifiers': v('verifiers'),"
            " 'prove': v('poisson-prove'), 'python': platform.python_version()}))\n")
    done = subprocess.run([str(venv / "bin" / "python"), "-I", "-c", code], capture_output=True,
                          text=True, timeout=120, check=True)
    facts: dict[str, str] = json.loads(done.stdout)
    return facts


@lane_w
def test_lr_21_22_each_wheel_install_prints_its_line_and_connects_nowhere(tmp_path: Path) -> None:
    for venv in VENVS:
        facts = venv_facts(venv)
        extra = (f"verifiers {facts['verifiers']}" if facts["verifiers"]
                 else "verifiers not installed")
        expected = f"poisson-tasks {facts['tasks']} ({extra}, Python {facts['python']})\n"
        log = tmp_path / venv.name / "connections.log"
        site = write_sitecustomize(tmp_path / venv.name / "site", log)
        env = {name: os.environ[name] for name in ("PATH", "HOME", "TMPDIR", "LANG", "LC_ALL")
               if name in os.environ}
        env.update({"NO_COLOR": "1", "PYTHONPATH": str(site)})
        done = subprocess.run([str(venv / "bin" / "poisson-tasks"), "--version"],
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, env=env,
                              cwd=tmp_path, timeout=10, check=False)
        assert (done.returncode, done.stdout, done.stderr) == (0, expected, ""), (venv, done)
        assert not log.exists() or not log.read_text(encoding="utf-8"), venv


@lane_w
@pytest.mark.parametrize("install", ["plain", "verifiers"])
def test_lr_25_every_docs_block_passes_from_the_wheel_in_its_install(
    install: str, tmp_path: Path
) -> None:
    chosen = []
    for venv in VENVS:
        facts = venv_facts(venv)
        if (install == "verifiers") == bool(facts["verifiers"]) and not facts["prove"]:
            chosen.append(venv)
    assert chosen, f"lane W names no {install} venv"
    venv = chosen[0]
    done = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "docs_blocks.py"), "--venv", str(venv),
         "--install", install, "--out", str(tmp_path / "docs.txt")],
        cwd=REPO, capture_output=True, text=True, timeout=3600, check=False,
    )
    assert done.returncode == 0, (done.stdout[-4000:], done.stderr[-2000:])
