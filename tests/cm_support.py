"""Shared ground for the `tests/test_cm_*.py` tests: the install line the verifiers extra is
offered with, in the environments where it has to differ, frozen with them.

**Three environments, one install line each.**  Every place that tells a user to install the
verifiers extra gives the line that works where it is printed:

- `pip install "poisson-tasks[verifiers]"` (`PIP_LINE`) in a plain environment, where nothing but
  Tasks (and verifiers) asks for `mcp`;
- `uv tool install "poisson-tasks[verifiers]"` (`OWN_ENVIRONMENT_LINE`) where another installed
  distribution requires `mcp` and the installed `mcp` is not 2.2.0, or requires `openai` and the
  installed `openai` is 3 or later (the lab's environment): there, verifiers, which needs `mcp`
  2.2.0 and `openai` below 3, cannot be installed beside it, and the sentence says it goes in an
  environment of its own (`OWN_ENVIRONMENT_WORDS`);
- `uv tool install --python 3.13 "poisson-tasks[verifiers]"` (`PYTHON_313_LINE`) on Python 3.14
  and later, where the extra brings no verifiers, and the sentence says so
  (`does_not_install`).  This case comes first.

**How a test makes each environment in this process, on either install.**  `no_verifiers()`
blocks `verifiers` outright: importing it raises, and asking whether it is there
(`importlib.util.find_spec`) raises `ModuleNotFoundError`, which every check in the package
counts as not installed; its distribution is hidden from `importlib.metadata` too.
`distributions_view()` decides which distributions `importlib.metadata` sees: stub
distributions written into a folder put first on `sys.path` (an `mcp` of a chosen version, a
distribution that requires `mcp>=2.3`), the real ones they replace hidden, and, for the plain
environment, every real distribution other than Tasks that requires `mcp` or `openai` hidden.
Everything that reads installed distributions through `importlib.metadata` sees the view.
`python_314()` fakes `sys.version_info` as 3.14 while a call runs; the package reads it when it
decides, not when it is imported.

**What every expectation is computed from**: the three lines and the sentences' words above,
written out; never the code under test.
"""

from __future__ import annotations

import collections
import contextlib
import importlib.abc
import importlib.machinery
import importlib.metadata
import re
import sys
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[1]
DOCS = REPO / "docs"

PIP_LINE = 'pip install "poisson-tasks[verifiers]"'
OWN_ENVIRONMENT_LINE = 'uv tool install "poisson-tasks[verifiers]"'
PYTHON_313_LINE = 'uv tool install --python 3.13 "poisson-tasks[verifiers]"'
OWN_ENVIRONMENT_WORDS = ("in an environment of its own: verifiers needs mcp 2.2.0 and openai "
                         "below 3, and this environment needs another")
NOT_HERE = "which this install does not have"


def does_not_install(minor: str = "3.14") -> str:
    """The words a refusal says on a Python the extra brings no verifiers on."""
    return f"which does not install on Python {minor}"


# ---------------------------------------------------------------------------
# verifiers, blocked outright
# ---------------------------------------------------------------------------


def _probing() -> bool:
    """Whether the import system is being asked by `importlib.util.find_spec`, which looks a
    module up without importing it, rather than by an import."""
    frame = sys._getframe(2)
    while frame is not None:
        code = frame.f_code
        where = code.co_filename.replace("\\", "/")
        if code.co_name == "find_spec" and (where.endswith("importlib/util.py")
                                            or where == "<frozen importlib.util>"):
            return True
        frame = frame.f_back
    return False


class _NoVerifiers(importlib.abc.MetaPathFinder):
    """First on `sys.meta_path`: `verifiers` and every module under it cannot be imported or
    found.  Each import tried is recorded; asking whether it is there is not an import."""

    def __init__(self) -> None:
        self.attempts: list[str] = []

    def find_spec(self, fullname: str, path: Any = None, target: Any = None
                  ) -> importlib.machinery.ModuleSpec | None:
        if fullname == "verifiers" or fullname.startswith("verifiers."):
            if not _probing():
                self.attempts.append(fullname)
            raise ModuleNotFoundError(f"No module named {fullname!r}", name=fullname)
        return None


@contextlib.contextmanager
def no_verifiers() -> Iterator[_NoVerifiers]:
    """`verifiers` neither importable nor findable while active, on either install."""
    blocker = _NoVerifiers()
    saved = {name: module for name, module in sys.modules.items()
             if name == "verifiers" or name.startswith("verifiers.")}
    for name in saved:
        del sys.modules[name]
    sys.meta_path.insert(0, blocker)
    try:
        yield blocker
    finally:
        sys.meta_path.remove(blocker)
        sys.modules.update(saved)


class _Refuse(importlib.abc.MetaPathFinder):
    def __init__(self, names: Sequence[str]) -> None:
        self.names = tuple(names)

    def find_spec(self, fullname: str, path: Any = None, target: Any = None
                  ) -> importlib.machinery.ModuleSpec | None:
        if any(fullname == name or fullname.startswith(name + ".") for name in self.names):
            raise ModuleNotFoundError(f"No module named {fullname!r}", name=fullname)
        return None


@contextlib.contextmanager
def refused(*names: str) -> Iterator[None]:
    """Each module of `names`, and every module under it, cannot be imported while active."""
    finder = _Refuse(names)
    saved = {name: module for name, module in sys.modules.items()
             if any(name == n or name.startswith(n + ".") for n in names)}
    for name in saved:
        del sys.modules[name]
    sys.meta_path.insert(0, finder)
    try:
        yield
    finally:
        sys.meta_path.remove(finder)
        for name in [n for n in sys.modules
                     if any(n == m or n.startswith(m + ".") for m in names)]:
            del sys.modules[name]
        sys.modules.update(saved)


@contextlib.contextmanager
def fresh_modules(*names: str) -> Iterator[None]:
    """`names` taken out of `sys.modules` while active, so an import runs their code again, and
    put back as they were after."""
    saved = {name: sys.modules[name] for name in names if name in sys.modules}
    for name in names:
        sys.modules.pop(name, None)
    try:
        yield
    finally:
        for name in names:
            sys.modules.pop(name, None)
        sys.modules.update(saved)


# ---------------------------------------------------------------------------
# which distributions are installed
# ---------------------------------------------------------------------------

_MCP = re.compile(r"^\s*mcp\s*(?:[<>=!~;\[(]|$)")
_OPENAI = re.compile(r"^\s*openai\s*(?:[<>=!~;\[(]|$)")


def _normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def requires_mcp(distribution: importlib.metadata.Distribution) -> bool:
    """Whether `distribution` names `mcp` among its requirements, under any marker."""
    return any(_MCP.match(line) for line in distribution.requires or ())


def requires_openai(distribution: importlib.metadata.Distribution) -> bool:
    """Whether `distribution` requires `openai` wherever it is installed, under no extra."""
    return any(_OPENAI.match(line) and "extra" not in line for line in distribution.requires or ())


def _write_stub(site: Path, name: str, version: str, requires: Iterable[str]) -> None:
    folder = site / f"{name.replace('-', '_')}-{version}.dist-info"
    folder.mkdir(parents=True)
    lines = ["Metadata-Version: 2.1", f"Name: {name}", f"Version: {version}",
             *(f"Requires-Dist: {line}" for line in requires)]
    (folder / "METADATA").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (folder / "INSTALLER").write_text("test\n", encoding="utf-8")


@contextlib.contextmanager
def distributions_view(
    site: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    mcp: str = "2.3.0",
    stubs: Sequence[tuple[str, str, Sequence[str]]] = (),
    alone: bool = True,
    verifiers: bool = False,
) -> Iterator[Path]:
    """What `importlib.metadata` sees while active: an `mcp` distribution of version `mcp`, the
    stub distributions `stubs` (name, version, requirement lines), and the real distributions,
    less the real `mcp`, less `verifiers` unless `verifiers`, and, when `alone`, less every real
    distribution other than Tasks that requires `mcp` or `openai`.  The stubs are written into
    `site`, which is put first on `sys.path`."""
    site.mkdir(parents=True, exist_ok=True)
    _write_stub(site, "mcp", mcp, ())
    for name, version, requires in stubs:
        _write_stub(site, name, version, requires)
    stubbed = {_normal(name) for name, _, _ in stubs} | {"mcp"}
    keep = {"poisson-tasks"}
    original = importlib.metadata.Distribution.discover.__func__  # type: ignore[attr-defined]

    def discover(cls: Any, **kwargs: Any) -> Iterator[importlib.metadata.Distribution]:
        for found in original(cls, **kwargs):
            name = _normal(found.metadata["Name"] or "")
            where = getattr(found, "_path", None)
            if where is not None and Path(str(where)).parent == site:
                yield found
                continue
            if name in stubbed:
                continue
            if name == "verifiers" and not verifiers:
                continue
            if alone and name not in keep and (requires_mcp(found) or requires_openai(found)):
                continue
            yield found

    monkeypatch.syspath_prepend(str(site))
    monkeypatch.setattr(importlib.metadata.Distribution, "discover", classmethod(discover))
    importlib.invalidate_caches()
    try:
        yield site
    finally:
        importlib.invalidate_caches()


LAB = ("poisson-labs-stub", "0.1.0", ("mcp>=2.3",))
"""A distribution that requires `mcp` 2, as the lab's does."""

EXTRA_ONLY = ("anthropic-stub", "1.0.0", ('mcp<3,>=1.0; extra == "mcp"',))
"""A distribution that asks for `mcp` only under one of its extras, as `anthropic` does: it does
not require `mcp` where that extra was not asked for."""


def plain_environment(site: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """A fresh plain install: `mcp` 2.3.0, which only Tasks requires, and no verifiers."""
    return distributions_view(site, monkeypatch)


def lab_environment(site: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """`mcp` 2.3.0 and a distribution that requires `mcp>=2.3` beside Tasks, and no verifiers."""
    return distributions_view(site, monkeypatch, stubs=[LAB])


# ---------------------------------------------------------------------------
# the running Python
# ---------------------------------------------------------------------------

_VersionInfo = collections.namedtuple("_VersionInfo", "major minor micro releaselevel serial")


@contextlib.contextmanager
def python_314(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """`sys.version_info` reads 3.14.0 while active."""
    with monkeypatch.context() as patch:
        patch.setattr(sys, "version_info", _VersionInfo(3, 14, 0, "final", 0))
        yield


# ---------------------------------------------------------------------------
# the docs
# ---------------------------------------------------------------------------


def section(path: Path, heading: str) -> str:
    """The text under the heading `heading` (any level) up to the next heading of its level or
    higher, without fenced blocks."""
    lines = path.read_text(encoding="utf-8").splitlines()
    start = level = None
    for at, line in enumerate(lines):
        match = re.match(r"^(#+)\s+(.*?)\s*$", line)
        if match and match.group(2) == heading:
            start, level = at + 1, len(match.group(1))
            break
    assert start is not None and level is not None, f"{path.name} has no heading {heading!r}"
    out, fenced = [], False
    for line in lines[start:]:
        if line.startswith("```"):
            fenced = not fenced
            continue
        if fenced:
            continue
        match = re.match(r"^(#+)\s", line)
        if match and len(match.group(1)) <= level:
            break
        out.append(line)
    return "\n".join(out)


def sentences(text: str) -> list[str]:
    """`text`'s sentences, its lines joined, code marks dropped."""
    flat = " ".join(text.replace("`", "").split())
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+(?=[A-Z(])", flat) if part.strip()]


__all__ = [
    "DOCS",
    "EXTRA_ONLY",
    "LAB",
    "NOT_HERE",
    "OWN_ENVIRONMENT_LINE",
    "OWN_ENVIRONMENT_WORDS",
    "PIP_LINE",
    "PYTHON_313_LINE",
    "REPO",
    "distributions_view",
    "does_not_install",
    "fresh_modules",
    "lab_environment",
    "no_verifiers",
    "plain_environment",
    "python_314",
    "refused",
    "requires_mcp",
    "requires_openai",
    "section",
    "sentences",
]
