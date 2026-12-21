"""Shared ground for the `tests/test_lr_*.py` tests: 0.4.3's plain install beside `mcp` 2, the
`verifiers` extra, init's current defaults, the card files' schema names and an offline
`--version`.  Frozen with them.

**Two installs, one suite.**  The plain install (`pip install poisson-tasks`) has no `verifiers`;
the `verifiers` extra (`pip install "poisson-tasks[verifiers]"`) adds it, with `mcp` 1.x.  A test
that needs the extra is named in `tests/needs_verifiers.txt` (`tests/lr_lanes.py`).  A test of the
plain install alone, such as a command refused for want of the extra, is marked `plain_only`: with
`verifiers` installed it is skipped, and says why.

**What every expectation is computed from**: the library, the files on disk, the fixture servers'
own logs and counts, and the facts this release states (the extra's name and install line, the two
schema names, the refusal's form); never the command under test.
"""

from __future__ import annotations

import ast
import contextlib
import hashlib
import importlib.abc
import importlib.machinery
import importlib.util
import json
import re
import socket
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
PACKAGE = SRC / "poisson_tasks"
FIXTURES = Path(__file__).with_name("fixtures") / "lr"

EXTRA = "verifiers"
INSTALL_LINE = 'pip install "poisson-tasks[verifiers]"'
NEXT_LINE = f"next: {INSTALL_LINE}"
REFUSAL = re.compile(r"^error: (?P<command>.+?) needs verifiers, which this install does not have$")
"""The first line a command that needs the extra prints without it; `command` is what was typed,
from the verb on (`run`, `export --to verifiers`, `card --run …`, `verify --transcript …`), or
the module that was run (`python -m poisson_tasks.calibration_run`)."""

ARTIFACT_SCHEMA = "poisson-tasks.artifact/1"
TALLIES_SCHEMA = "poisson-tasks.tallies/1"

# Retrofitted on main for generator 4, which moves both hashes on purpose: these are main's,
# which the merge of 0.4.3 leaves unmoved (0.4.3's were 38a8db83…2921c and f941d7f8…5933a).
BUILT_IN_GENERATOR_HASH = "98cbd21dc912bed4dbde5398748b832aae4711c2096f0092c296eab77b52eac3"
OWN_TOOLS_GENERATOR_HASH = "f01bcf327965f6c8c5351cc7c985b9e1bf6cf5caacbeb8fbba2cc06215886032"

# Key-shaped values planted in the environment, none of which any command may print.  Their
# bodies share no four characters in a row with each other or with the suite's other made-up keys.
MARKERS = {
    "OPENAI_API_KEY": "sk-proj-LRMRKAEIOUAEIOUQAEIOUAEIOUQAEIOUAEIOUQ",
    "ANTHROPIC_API_KEY": "sk-ant-api03-LRMRKBYBYBYBQYBYBYBYQYBYBYBYQYBY",
    "MODEL_API_KEY": "sk-LRMRKCUCUCUCQCUCUCUCQCUCUCUCQCUC",
    "HF_TOKEN": "hf_LRMRKDWDWDWDQDWDWDWDQDWDWDWDQDWD",
}


def marker_parts() -> list[str]:
    """Each marker's secret part, after its public prefix: what must never be printed."""
    return [value.split("LRMRK", 1)[1] for value in MARKERS.values()]


def holds_a_marker(text: str) -> list[str]:
    """Every marker of which `text` holds twelve characters in a row."""
    found = []
    for part in marker_parts():
        if any(part[i:i + 12] in text for i in range(len(part) - 11)):
            found.append(part)
    return found


def plant_markers(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in MARKERS.items():
        monkeypatch.setenv(name, value)


# ---------------------------------------------------------------------------
# which install this is
# ---------------------------------------------------------------------------


def verifiers_installed() -> bool:
    try:
        return importlib.util.find_spec("verifiers") is not None
    except (ImportError, ValueError):
        return False


plain_only = pytest.mark.skipif(
    verifiers_installed(),
    reason="a test of the plain install: verifiers is installed in this environment",
)


def lane() -> str:
    """`V` with the extra, `P` without, and the Python version: the name a lane's saved files
    carry."""
    return f"{'V' if verifiers_installed() else 'P'}-{sys.version_info[0]}.{sys.version_info[1]}"


# ---------------------------------------------------------------------------
# an import blocker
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


class VerifiersBlocker(importlib.abc.MetaPathFinder):
    """A finder first on `sys.meta_path` that refuses `verifiers` and every module under it, and
    records each attempt to import one (an attempt a caller catches is still recorded).  Asking
    whether it is there (`importlib.util.find_spec`) imports nothing: it is passed on to the other
    finders, which on the plain install find nothing, and is not recorded."""

    def __init__(self) -> None:
        self.attempts: list[str] = []

    def find_spec(self, fullname: str, path: Any = None, target: Any = None
                  ) -> importlib.machinery.ModuleSpec | None:
        if fullname == "verifiers" or fullname.startswith("verifiers."):
            if _probing():
                return None
            self.attempts.append(fullname)
            raise ModuleNotFoundError(f"No module named {fullname!r} (blocked by the test)",
                                      name=fullname)
        return None



@contextlib.contextmanager
def verifiers_blocked() -> Iterator[VerifiersBlocker]:
    """`verifiers` unimportable while active, and every attempt recorded."""
    blocker = VerifiersBlocker()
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


BLOCKER_SOURCE = '''
import importlib.abc, sys
def _probing():
    frame = sys._getframe(2)
    while frame is not None:
        if frame.f_code.co_name == "find_spec" and (frame.f_code.co_filename.endswith("importlib/util.py") or frame.f_code.co_filename == "<frozen importlib.util>"):
            return True
        frame = frame.f_back
    return False
class _Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "verifiers" or fullname.startswith("verifiers."):
            if _probing():
                return None
            with open(__LOG__, "a", encoding="utf-8") as handle:
                handle.write(fullname + "\\n")
            raise ModuleNotFoundError("No module named %r (blocked by the test)" % fullname,
                                      name=fullname)
        return None
sys.meta_path.insert(0, _Block())
'''
"""The same blocker for a child process, as source: `__LOG__` is replaced by a path literal."""


def blocker_source(log: Path) -> str:
    return BLOCKER_SOURCE.replace("__LOG__", repr(str(log)))


# ---------------------------------------------------------------------------
# every connection refused and recorded
# ---------------------------------------------------------------------------


class ConnectionTried(OSError):
    """What a connection raises while `no_connections` is active."""


GUARDED: tuple[tuple[Any, str], ...] = (
    (socket.socket, "connect"), (socket.socket, "connect_ex"),
    (socket, "create_connection"), (socket, "getaddrinfo"),
)
"""The attributes `no_connections` replaces, as (owner, name)."""


@contextlib.contextmanager
def no_connections(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """`socket.socket.connect`, `connect_ex`, `socket.create_connection` and
    `socket.getaddrinfo` each record the attempt and raise, while active.

    On exit each of the four is what the guard found, and stays so after the test: code run
    inside the guard may patch the same attribute through the test's `monkeypatch` (the
    in-process command runner's network guard does), and that monkeypatch, undone at teardown,
    would put back the refusing function it saw.  So the guard first sets each attribute to its
    found value on the test's `monkeypatch`; its undo runs in reverse order, so that entry is
    undone last and leaves the found value."""
    tried: list[str] = []

    def refuse(kind: str) -> Any:
        def raising(*args: Any, **kwargs: Any) -> Any:
            tried.append(f"{kind} {args[1:] if kind.startswith('socket.') else args}")
            raise ConnectionTried(f"{kind} was called; no connection is allowed here")
        return raising

    for owner, name in GUARDED:
        monkeypatch.setattr(owner, name, getattr(owner, name))
    with monkeypatch.context() as patch:
        patch.setattr(socket.socket, "connect", refuse("socket.connect"))
        patch.setattr(socket.socket, "connect_ex", refuse("socket.connect_ex"))
        patch.setattr(socket, "create_connection", refuse("create_connection"))
        patch.setattr(socket, "getaddrinfo", refuse("getaddrinfo"))
        yield tried


SITECUSTOMIZE = '''
import socket
_LOG = __LOG__
def _tried(kind):
    def raising(*args, **kwargs):
        with open(_LOG, "a", encoding="utf-8") as handle:
            handle.write(kind + "\\n")
        raise OSError(kind + " was called; no connection is allowed here")
    return raising
socket.socket.connect = _tried("socket.connect")
socket.socket.connect_ex = _tried("socket.connect_ex")
socket.create_connection = _tried("create_connection")
socket.getaddrinfo = _tried("getaddrinfo")
'''
"""A `sitecustomize` that makes every connection raise and writes a line to a file for each try."""


def write_sitecustomize(folder: Path, log: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "sitecustomize.py").write_text(SITECUSTOMIZE.replace("__LOG__", repr(str(log))),
                                              encoding="utf-8")
    return folder


# ---------------------------------------------------------------------------
# the refusal of a command that needs the extra
# ---------------------------------------------------------------------------


def refusal_problems(code: int, err: str, typed: str) -> list[str]:
    """How a command's exit code and stderr differ from the refusal of a command that needs the
    extra: exit 1; the first `error:` line in the refusal's form, naming `typed` (the command's
    first words as typed); and the next line the install line."""
    problems = []
    if code != 1:
        problems.append(f"exit {code}, not 1")
    lines = err.splitlines()
    errors = [i for i, line in enumerate(lines) if line.startswith("error: ")]
    if not errors:
        return problems + ["no error: line"]
    first = lines[errors[0]]
    match = REFUSAL.match(first)
    if match is None:
        problems.append(f"the error line is not the refusal's: {first!r}")
    elif not match.group("command").startswith(typed):
        problems.append(f"the refusal names {match.group('command')!r}, not {typed!r}")
    following = [line.strip() for line in lines[errors[0] + 1:] if line.strip()]
    if not following or following[0] != NEXT_LINE:
        problems.append(f"the line after it is not {NEXT_LINE!r}: {following[:1]}")
    return problems


def look_problems(ran: Any, verb: str | None) -> list[str]:
    """`tests/fd5_support.conformance`'s problems with `ran`, but the one a refusal of this kind
    has by design: its `next:` line names the install, which does not start with the prog."""
    from tests.fd5_support import conformance

    allowed = f"a next: command does not start with {ran.prog!r}: {INSTALL_LINE!r}"
    return [problem for problem in conformance(ran, verb) if problem != allowed]


# ---------------------------------------------------------------------------
# files and folders
# ---------------------------------------------------------------------------


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def listing(root: Path) -> dict[str, str | None]:
    """Every path under `root`, relative, with each file's sha256 and `None` for a folder."""
    out: dict[str, str | None] = {}
    if not root.exists():
        return out
    for path in sorted(root.rglob("*")):
        out[str(path.relative_to(root))] = sha256(path) if path.is_file() else None
    return out


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, indent=1, ensure_ascii=False)


# ---------------------------------------------------------------------------
# reading the package's source
# ---------------------------------------------------------------------------


def source_modules() -> dict[str, Path]:
    """Every module under `src/`, by its dotted name."""
    out = {}
    for path in sorted(SRC.rglob("*.py")):
        parts = list(path.relative_to(SRC).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts = parts[:-1]
        out[".".join(parts)] = path
    return out


def top_level_imports(path: Path) -> list[tuple[str, int, str | None]]:
    """Every import in `path`: the module it names, its line, and the function it sits in
    (`None` at module level, which includes a class body and an `if` at the top)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[tuple[str, int, str | None]] = []

    def visit(node: ast.AST, function: str | None) -> None:
        for child in ast.iter_child_nodes(node):
            inner = function
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                inner = child.name if function is None else f"{function}.{child.name}"
            if isinstance(child, ast.Import):
                for alias in child.names:
                    found.append((alias.name, child.lineno, function))
            elif isinstance(child, ast.ImportFrom) and child.level == 0 and child.module:
                found.append((child.module, child.lineno, function))
                for alias in child.names:
                    found.append((f"{child.module}.{alias.name}", child.lineno, function))
            visit(child, inner)

    visit(tree, None)
    return found


def type_checking_lines(path: Path) -> set[int]:
    """The lines inside an `if TYPE_CHECKING:` block, which never run."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.If):
            test = node.test
            name = test.id if isinstance(test, ast.Name) else (
                test.attr if isinstance(test, ast.Attribute) else None)
            if name == "TYPE_CHECKING":
                for inner in node.body:
                    for sub in ast.walk(inner):
                        if hasattr(sub, "lineno"):
                            lines.add(sub.lineno)
    return lines


def argv_words(argv: Sequence[str]) -> str:
    return " ".join(argv)
