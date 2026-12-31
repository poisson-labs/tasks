"""What the move to verifiers 0.5.2 leaves on a machine: modules that import, sentences that say
what is fetched, an install line that knows the new versions, and the tests that need `mcp` 1.

- Every module that needs verifiers imports by itself.
- The harness's program asks for six packages, and wherever Tasks says how many are fetched it says
  six.
- `pip install "poisson-tasks[verifiers]"` is what a person is told to run beside `mcp` 2.2.0 and
  `openai` 2, and an environment of its own where another package needs a later one.
- verifiers brings `mcp` 2, so the three tests that hold what Tasks does on `mcp` 1 run in the one
  job that installs the plain package at its lowest versions, and are skipped by name elsewhere.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from tests.cm_support import distributions_view
from tests.fd5_support import REPO, World, world
from tests.test_lr_lanes import run_toy
from tests.vu_support import command, row, settings, write

__all__ = ["world"]

NEED_VERIFIERS = ("runs", "calibration", "calibration_run", "export", "own.export", "taskset",
                  "transcripts", "cli._session", "card_run", "knob_probe")


@pytest.mark.parametrize("module", NEED_VERIFIERS)
def test_a_module_that_needs_verifiers_imports_by_itself(module: str, tmp_path: Path) -> None:
    done = subprocess.run([sys.executable, "-c", f"import poisson_tasks.{module}"], cwd=tmp_path,
                          capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr[-3000:]


# ---------------------------------------------------------------------------
# how many packages the harness fetches
# ---------------------------------------------------------------------------

FETCHED = re.compile(r"\b(\w+) packages and their dependencies")


def test_doctor_and_the_plan_say_the_harness_fetches_six_packages(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(world.work, settings("http://127.0.0.1:9/v1"))
    for argv in (("doctor",), ("run", "--dry-run")):
        said = str(row(command(monkeypatch, *argv).lines, "harness"))
        assert FETCHED.findall(said) == ["six"], (argv, said)


@pytest.mark.parametrize(("page", "lines"), [
    ("docs/before-a-run.md", 2), ("docs/commands.md", 1), ("docs/own-tools.md", 1)])
def test_so_do_the_docs(page: str, lines: int) -> None:
    assert FETCHED.findall((REPO / page).read_text(encoding="utf-8")) == ["six"] * lines


# ---------------------------------------------------------------------------
# the install line
# ---------------------------------------------------------------------------

NEEDS_MCP = ("needs-mcp", "0.1.0", ("mcp>=2.2",))
NEEDS_OPENAI = ("needs-openai", "0.1.0", ("openai>=2.54",))
PLAIN = ('pip install "poisson-tasks[verifiers]"', "")
OWN = ('uv tool install "poisson-tasks[verifiers]"',
       "in an environment of its own: verifiers needs mcp 2.2.0 and openai below 3, and this "
       "environment needs another")


@pytest.mark.skipif(sys.version_info >= (3, 14), reason="another line on Python 3.14")
@pytest.mark.parametrize(("mcp", "openai", "line"), [
    ("2.4.0", "2.54.0", OWN), ("2.2.0", "3.0.0", OWN), ("2.2.0", "2.54.0", PLAIN),
    ("1.28.0", "2.54.0", OWN),
], ids=["a-later-mcp", "openai-3", "what-verifiers-needs", "mcp-1"])
def test_the_install_line_goes_by_what_verifiers_needs(
    mcp: str, openai: str, line: tuple[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks._extra_line import extra_line

    stubs = [("openai", openai, ()), NEEDS_MCP, NEEDS_OPENAI]
    with distributions_view(tmp_path / "site", monkeypatch, mcp=mcp, stubs=stubs):
        found = extra_line()
    assert (found.line, found.where) == line


# ---------------------------------------------------------------------------
# the tests that need mcp 1
# ---------------------------------------------------------------------------

MCP_1 = [
    "tests/test_o1_mcp_command.py::"
    "test_a_command_that_is_not_an_mcp_server_is_refused_in_one_line",
    "tests/test_o1_mcp_command.py::"
    "test_the_command_lists_the_servers_tools_across_pages_stops_it_and_calls_nothing",
    "tests/test_o2_pending_mcp_consent.py::"
    "test_init_yes_lists_the_servers_tools_without_asking",
]


def test_the_list_of_tests_that_need_mcp_1_is_these_three() -> None:
    from tests import lr_lanes

    assert sorted(lr_lanes.read_list(lr_lanes.MCP_1_LIST)) == MCP_1
    others = lr_lanes.read_list(lr_lanes.LIST)
    assert [one for one in others if one in MCP_1 or one in {
        name.split("::")[0] for name in MCP_1}] == []


def test_with_mcp_2_a_listed_test_is_skipped_by_name_and_one_that_passes_fails(
    tmp_path: Path
) -> None:
    root = tmp_path / "toy"
    tests = root / "tests"
    tests.mkdir(parents=True)
    shutil.copy(REPO / "tests" / "lr_lanes.py", tests / "lr_lanes.py")
    (tests / "needs_verifiers.txt").write_text("", encoding="utf-8")
    (tests / "needs_mcp_1.txt").write_text(
        "tests/test_toy.py::test_needs_it\ntests/test_toy.py::test_does_not\n", encoding="utf-8")
    (tests / "test_toy.py").write_text(
        "def test_needs_it():\n    raise RuntimeError('mcp 1')\n\n\n"
        "def test_does_not():\n    pass\n", encoding="utf-8")
    (root / "pyproject.toml").write_text('[tool.pytest.ini_options]\npythonpath = ["."]\n',
                                         encoding="utf-8")

    def with_mcp(version: str) -> tuple[int, dict[str, tuple[str, str]], str]:
        (tests / "conftest.py").write_text(textwrap.dedent(f"""
            import importlib.metadata

            import tests.lr_lanes

            real = importlib.metadata.version
            importlib.metadata.version = lambda name: {version!r} if name == "mcp" else real(name)
            tests.lr_lanes.plain_install = lambda: False

            def pytest_configure(config):
                config.pluginmanager.register(tests.lr_lanes, "poisson-tasks-lanes")
        """), encoding="utf-8")
        return run_toy(root)

    code, outcomes, text = with_mcp("2.2.0")
    assert code == 1, text
    assert outcomes["tests.test_toy.test_needs_it"] == ("skipped", "needs mcp 1"), text
    state, message = outcomes["tests.test_toy.test_does_not"]
    assert state == "failure" and "passes without mcp 1" in message, text

    code, outcomes, text = with_mcp("1.28.0")
    assert outcomes["tests.test_toy.test_needs_it"][0] == "failure", text
    assert outcomes["tests.test_toy.test_does_not"] == ("passed", ""), text


def test_the_job_at_the_lowest_versions_runs_them() -> None:
    """The plain half of that job has `mcp` 1.  Its step names the files it runs."""
    text = (REPO / ".github" / "workflows" / "suite.yml").read_text(encoding="utf-8")
    (job,) = re.findall(r"^  floors:\n(.*?)(?=^  \S|\Z)", text, re.MULTILINE | re.DOTALL)
    assert re.search(r"extra: \[.*\"\".*\]", job), "the job has no plain half"
    commands = "\n".join(line for line in job.splitlines() if not line.lstrip().startswith("#"))
    for name in sorted({one.split("::")[0] for one in MCP_1}):
        assert re.search(rf"(?<!\S){re.escape(name)}(?!\S)", commands), name
