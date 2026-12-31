"""The lanes: which tests need the `verifiers` extra and which need `mcp` 1, and the hook that holds
each list exact.

`pip install poisson-tasks` installs no `verifiers`; `pip install "poisson-tasks[verifiers]"` does.
The suite runs on both.  On the plain install (no `verifiers` importable) the tests that need the
extra are named in `tests/needs_verifiers.txt`, one per line: a test's node id
(`tests/test_x.py::test_y`, with its parameters when it has them) or a test file
(`tests/test_x.py`, every test in it).  Blank lines and lines starting with `#` are comments.

On the plain install each listed test still runs, and:

* when it fails or errors, it is reported as skipped, with the reason `needs the verifiers extra`;
* when it passes, it is a failure: the list is exactly the tests that need the extra, and a test
  that passes without it comes off the list;
* a listed file that cannot be imported without the extra is reported as skipped, with the same
  reason, rather than as an error of collection;
* a listed test has `LISTED_SECONDS` to end; one that has not (a guided session's run-through
  that waits for a run the plain install refuses, say) is stopped and counts as failing, so a
  test that hangs without the extra cannot hold up the lane;
* when the whole suite is collected, a line that names no collected test or file is a usage
  error, so the list cannot keep a test that was renamed or removed.

Every test the list does not name runs as it always does.  With `verifiers` installed this module
does nothing, and every test runs exactly as it would without it.  It adds no assertion to any test
and changes none, so no frozen test file is edited for the lane.

`tests/needs_mcp_1.txt` is a second list, held the same way: the tests that need `mcp` 1, because
they call `poisson_tasks.own.list_mcp_tools`, which is written for it.  It applies wherever the
installed `mcp` is not 1.x, with the reason `needs mcp 1`.  verifiers brings `mcp` 2, so these run
where the plain install is at its lowest versions, and nowhere else.

`conftest.py` registers it as a plugin.  `plain_install`, `without_mcp_1`, `LIST` and `MCP_1_LIST`
are read through this module's attributes, so a test of the hook can set them
(`tests/test_lr_lanes.py`).
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import signal
import threading
from collections.abc import Iterable
from pathlib import Path
from typing import Any, NamedTuple

import pytest

LIST = Path(__file__).with_name("needs_verifiers.txt")
REASON = "needs the verifiers extra"
MCP_1_LIST = Path(__file__).with_name("needs_mcp_1.txt")
MCP_1_REASON = "needs mcp 1"
LISTED_SECONDS = 120
"""How long a listed test may run on the plain install before it is stopped."""


class Overran(BaseException):
    """Raised in a listed test that has run past `LISTED_SECONDS`.  A `BaseException`, so a
    command's own `except Exception` does not swallow it."""



class Listed(NamedTuple):
    """The line of a list that names a test here, and what the tests of that list need."""

    entry: str
    reason: str


_LISTED = pytest.StashKey[Listed]()
_SEEN_FILES: set[str] = set()
_SKIPPED_FILES: set[str] = set()


def plain_install() -> bool:
    """Whether this environment is the plain install: `verifiers` cannot be found."""
    try:
        return importlib.util.find_spec("verifiers") is None
    except (ImportError, ValueError):
        return True


def without_mcp_1() -> bool:
    """Whether the installed `mcp` is not 1.x."""
    try:
        return importlib.metadata.version("mcp").split(".", 1)[0] != "1"
    except importlib.metadata.PackageNotFoundError:
        return True


def read_list(path: Path | None = None) -> list[str]:
    """The list's entries, in file order: node ids or test files, comments and blanks left out."""
    import tests.lr_lanes as here

    path = here.LIST if path is None else path
    if not path.is_file():
        return []
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            entries.append(stripped)
    return entries


def entry_for(nodeid: str, entries: Iterable[str]) -> str | None:
    """The entry that names `nodeid`: the node id itself, or the file it is in."""
    for entry in entries:
        if nodeid == entry:
            return entry
        if "::" not in entry and nodeid.split("::", 1)[0] == entry:
            return entry
    return None


def _lists() -> list[tuple[Path, str]]:
    """The lists that apply on this install, each with the reason its tests are skipped for."""
    import tests.lr_lanes as here

    return [*([(here.LIST, REASON)] if here.plain_install() else []),
            *([(here.MCP_1_LIST, MCP_1_REASON)] if here.without_mcp_1() else [])]


def pytest_sessionstart(session: Any) -> None:
    _SEEN_FILES.clear()
    _SKIPPED_FILES.clear()


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector: Any) -> Any:
    outcome = yield
    if not isinstance(collector, pytest.Module):
        return
    report = outcome.get_result()
    _SEEN_FILES.add(report.nodeid)
    if not report.failed:
        return
    for path, reason in _lists():
        if report.nodeid in read_list(path):
            report.sections.append((f"{reason}: how it failed here", str(report.longrepr)[-4000:]))
            report.outcome = "skipped"
            report.longrepr = (report.nodeid, 0, f"Skipped: {reason}")
            _SKIPPED_FILES.add(report.nodeid)
            return


def _whole_suite(config: Any) -> bool:
    """Whether every test file under the list's folder was collected in this session."""
    import tests.lr_lanes as here

    root = Path(str(config.rootpath))
    on_disk = {str(path.relative_to(root)) for path in here.LIST.parent.glob("test_*.py")}
    return bool(on_disk) and on_disk <= _SEEN_FILES


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config: Any, items: list[Any]) -> None:
    for path, reason in _lists():
        entries = read_list(path)
        used: set[str] = set(_SKIPPED_FILES)
        for item in items:
            entry = entry_for(item.nodeid, entries)
            if entry is not None:
                item.stash[_LISTED] = Listed(entry, reason)
                used.add(entry)
        stale = [entry for entry in entries if entry not in used]
        if stale and _whole_suite(config):
            raise pytest.UsageError(
                f"{path.name} names tests that were not collected: {', '.join(stale)}; "
                "take each off the list or name it as it is now"
            )


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item: Any) -> Any:
    timed = (item.stash.get(_LISTED, None) is not None and hasattr(signal, "setitimer")
             and threading.current_thread() is threading.main_thread())
    if not timed:
        return (yield)

    def overran(signum: int, frame: Any) -> None:
        raise Overran(f"still running after {LISTED_SECONDS} seconds")

    previous = signal.signal(signal.SIGALRM, overran)
    signal.setitimer(signal.ITIMER_REAL, LISTED_SECONDS, 5)
    try:
        return (yield)
    except Overran:
        # Raised afresh here: the signal can land on a frame whose line is unknown, and the
        # report of that frame's traceback cannot be written.
        raise Overran(f"{item.nodeid} was stopped after {LISTED_SECONDS} seconds") from None
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: Any, call: Any) -> Any:
    outcome = yield
    listed = item.stash.get(_LISTED, None)
    if listed is None:
        return
    report = outcome.get_result()
    if report.failed:
        report.sections.append(
            (f"{listed.reason}: how it failed here", str(report.longrepr)[-4000:]))
        report.outcome = "skipped"
        path, line = item.location[0], (item.location[1] or 0) + 1
        report.longrepr = (path, line, f"Skipped: {listed.reason}")
    elif report.when == "call" and report.passed:
        report.outcome = "failed"
        without, need = (("verifiers", "the extra") if listed.reason == REASON
                         else ("mcp 1", "mcp 1"))
        report.longrepr = (
            f"{item.nodeid} passes without {without}, yet the list of tests that need it names "
            f"it (as {listed.entry}): take it off the list, which holds only the tests that need "
            f"{need}"
        )
