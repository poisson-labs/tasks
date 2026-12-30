"""How the package reaches verifiers: through one module.

`_wheel.py` is the one file that imports from inside verifiers.  Any other may only import its
public module, `verifiers.v1`, under a name of its own.  An import from deeper in works until the
release that moves the thing, and then breaks where nobody looks.

And the published cards are remade from their own records with no verifiers at all.
"""

from __future__ import annotations

import ast
from pathlib import Path

import poisson_tasks
from tests.vu_support import without_verifiers

SOURCE = Path(poisson_tasks.__file__).parent
THE_ONE = "_wheel.py"


def reaches(tree: ast.Module) -> list[str]:
    """Each import of verifiers in a file that is not `import verifiers.v1 as <name>`."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0:
            if (node.module or "").split(".")[0] == "verifiers":
                found.append(f"line {node.lineno}: {ast.unparse(node)}")
        elif isinstance(node, ast.Import):
            found += [f"line {node.lineno}: import {ast.unparse(name)}" for name in node.names
                      if name.name.split(".")[0] == "verifiers"
                      and not (name.name == "verifiers.v1" and name.asname)]
    return found


def test_one_module_reaches_inside_verifiers() -> None:
    trees = {path.relative_to(SOURCE).as_posix(): ast.parse(path.read_text(encoding="utf-8"))
             for path in sorted(SOURCE.rglob("*.py"))}
    assert THE_ONE in trees
    assert reaches(trees.pop(THE_ONE)), "the one module that may imports nothing of it"
    assert {name: found for name, tree in trees.items() if (found := reaches(tree))} == {}


def test_the_published_cards_are_remade_without_verifiers(tmp_path: Path) -> None:
    said = without_verifiers("""
from poisson_tasks import cards

for card in cards.published():
    print(card.name, cards.recompute(card).identical)
""", tmp_path)
    remade = dict(line.rsplit(" ", 1) for line in said.splitlines())
    assert remade and set(remade.values()) == {"True"}, said
