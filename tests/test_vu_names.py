"""Every name Tasks takes from verifiers is there, each one loaded.

`verifiers.v1` loads its names when they are first asked for, so importing the package says nothing
of them: beside renderers 0.5.0, `import verifiers.v1` passes and `verifiers.v1.ToolsetConfig` ends
in an ImportError.  The names are read from the source, so one that Tasks takes up later is checked
with no change here.
"""

from __future__ import annotations

import ast
import importlib
import importlib.util
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"


def names_taken(source: str) -> set[tuple[str, str]]:
    """Each (module of verifiers, name) one file takes: `from verifiers.x import name`, and `alias.name`
    where the file has `import verifiers.x as alias`."""
    tree = ast.parse(source)
    taken: set[tuple[str, str]] = set()
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "verifiers":
            taken |= {(str(node.module), one.name) for one in node.names}
        elif isinstance(node, ast.Import):
            aliases |= {one.asname: one.name for one in node.names
                        if one.asname and one.name.split(".")[0] == "verifiers"}
    for node in ast.walk(tree):
        if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                and node.value.id in aliases):
            taken.add((aliases[node.value.id], node.attr))
    return taken


TAKEN = sorted(set().union(*(names_taken(path.read_text(encoding="utf-8"))
                             for path in sorted(SRC.rglob("*.py")))))


def test_the_names_are_read_from_the_source() -> None:
    """The control: both ways of taking a name are found, and the ones each part of Tasks is made
    of are among what is checked below."""
    assert names_taken("import verifiers.v1 as vf\nfrom verifiers.v1.a import b\nvf.C\nother.D\n") == {
        ("verifiers.v1", "C"), ("verifiers.v1.a", "b")}
    assert {("verifiers.v1", name) for name in ("Env", "Taskset", "ToolsetConfig", "Trace")} <= set(TAKEN)
    assert ("verifiers.v1.clients.eval", "EvalClient") in TAKEN


@pytest.mark.skipif(importlib.util.find_spec("verifiers") is None,
                    reason="needs the verifiers extra")
@pytest.mark.parametrize("module, name", TAKEN, ids=[f"{m}.{n}" for m, n in TAKEN])
def test_the_installed_verifiers_gives_it(module: str, name: str) -> None:
    assert getattr(importlib.import_module(module), name) is not None
