"""The PyPI read-back expects the Python range the package declares, frozen as tests.

`scripts/release/readback_pypi.py` reads a release back from PyPI after it is published and checks,
among other things, the `Requires-Python` PyPI shows.  The value it expects is written once, as the
constant `REQUIRES_PYTHON` near the script's top, and held here to `pyproject.toml`, so the next
change to the range fails in the suite rather than at a release's read-back.

The invariants:
- **I15.1** the script's `REQUIRES_PYTHON`, read with `ast` (the script runs on import, so it is
  never imported), equals `pyproject.toml`'s `[project] requires-python`, compared as a set of
  comma-separated specifiers with spaces removed;
- **I15.2** the script's check of `info["requires_python"]` compares with that constant, and the
  script holds no other Python-version literal: no `3.14`, no `<3.`;
- **I15.3** `docs/releasing.md`'s step 10 names the same value: the backticked value after
  "`Requires-Python` is" equals `REQUIRES_PYTHON`, and no `<3.14` appears anywhere in the page.

No network: the script is read, never run.
"""

from __future__ import annotations

import ast
import re
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "release" / "readback_pypi.py"
RELEASING = REPO / "docs" / "releasing.md"


def specifiers(text: str) -> set[str]:
    return {part.replace(" ", "") for part in text.split(",") if part.strip()}


def declared() -> str:
    project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    return str(project["requires-python"])


def script_tree() -> ast.Module:
    return ast.parse(SCRIPT.read_text(encoding="utf-8"))


def the_constant() -> str:
    found = [node.value.value for node in script_tree().body
             if isinstance(node, ast.Assign) and len(node.targets) == 1
             and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "REQUIRES_PYTHON"
             and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)]
    assert len(found) == 1, "the script states REQUIRES_PYTHON once, as a string, at its top level"
    return found[0]


def test_rb_i15_1_the_scripts_expected_range_is_pyprojects() -> None:
    assert specifiers(the_constant()) == specifiers(declared()), (the_constant(), declared())


def _reads_requires_python(node: ast.AST) -> bool:
    return (isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant)
            and node.slice.value == "requires_python")


def test_rb_i15_2_the_check_compares_with_the_constant() -> None:
    compares = [node for node in ast.walk(script_tree()) if isinstance(node, ast.Compare)
                and any(_reads_requires_python(part)
                        for part in [node.left, *node.comparators])]
    assert len(compares) == 1, "one check of requires_python"
    parts = [compares[0].left, *compares[0].comparators]
    assert any(isinstance(part, ast.Name) and part.id == "REQUIRES_PYTHON" for part in parts), \
        ast.unparse(compares[0])


def test_rb_i15_2_the_script_holds_no_other_python_version_literal() -> None:
    held = [node.value for node in ast.walk(script_tree())
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
            and ("3.14" in node.value or "<3." in node.value)]
    assert held == [], held
    assert "3.14" not in SCRIPT.read_text(encoding="utf-8")


def test_rb_i15_3_releasing_md_names_the_same_value() -> None:
    text = " ".join(RELEASING.read_text(encoding="utf-8").split())
    named = re.findall(r"`Requires-Python` is `([^`]+)`", text)
    assert named, "step 10 says what Requires-Python is"
    assert all(specifiers(value) == specifiers(the_constant()) for value in named), named
    assert "<3.14" not in RELEASING.read_text(encoding="utf-8")
