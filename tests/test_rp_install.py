"""`export --to prove` and the installs: Prove is an extra, at 0.7.5 or later.

- Without it, or with an older one, the export is refused with the line that installs it, and the
  rest of the package works as it did.
- What is used of Prove is what it promises: six names and the methods named here.
- Nothing that makes or judges a task moves: a job's id is the same before and after, and so are
  the adapter's public names.
"""

from __future__ import annotations

import ast
import sys
import tomllib
import types
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import json_keys, strict_json, tree
from tests.rp_support import (
    SCHEMA,
    Bench,
    bench,
    elsewhere,
    failing,
    needs_prove,
    without_prove,
    world,
)

__all__ = ["bench", "world"]

REPO = Path(__file__).resolve().parents[1]
SOURCE = REPO / "src" / "poisson_tasks"
MISSING = "export --to prove needs Poisson Prove"
OLD = "export --to prove needs Poisson Prove 0.7.5 or later; this is {0}"
INSTALL = 'pip install "poisson-tasks[prove]"'
UPGRADE = 'pip install --upgrade "poisson-tasks[prove]"'


# ---------------------------------------------------------------------------
# without Prove, and with an old one
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("version", [None, "0.7.4", "0.6.12"])
def test_rp_21_without_prove_or_with_an_old_one_the_export_says_how_to_install_it(
    bench: Bench, version: str | None
) -> None:
    said, step = (MISSING, INSTALL) if version is None else (OLD.format(version), UPGRADE)
    path = without_prove(bench.world.home / "install", version)
    bench.folder("a")
    bench.folder("b", failing(("landed:l1", 1)))
    before = tree(bench.work)
    lines = [f"error: {said}", f"  next: {step}"]
    ran = elsewhere(bench, path, "export", "--to", "prove", "a", "b")
    assert (ran.code, ran.out, ran.err_lines) == (1, "", lines), ran
    ran = elsewhere(bench, path, "export", "--to", "prove", "a", "b", "--json")
    assert (ran.code, ran.err_lines) == (1, lines), ran
    assert json_keys(ran.out) == ["schema", "verdict", "sentence", "next"]
    assert strict_json(ran.out) == {
        "schema": SCHEMA, "verdict": "refused", "sentence": said, "next": [step]}

    # a wrong command line is said before it, and a folder that is not there after it
    ran = elsewhere(bench, path, "export", "--to", "prove", "a")
    assert (ran.code, ran.err) == (
        2, "error: --to prove takes two folders, the earlier run first\n"), ran
    ran = elsewhere(bench, path, "export", "--to", "prove", "gone", "b")
    assert (ran.code, ran.err_lines) == (1, lines), ran
    assert tree(bench.work) == before


def test_rp_21_the_rest_of_the_command_needs_no_prove(bench: Bench) -> None:
    path = without_prove(bench.world.home / "install")
    ran = elsewhere(bench, path, "export", "--to", "verifiers", "--help")
    assert (ran.code, ran.err) == (0, ""), ran
    assert "--to prove" in ran.out, ran
    assert elsewhere(bench, path, "test", "--help").code == 0


@needs_prove
@pytest.mark.parametrize("version", ["0.7.5", "0.7.10", "0.10.0", "1.0.0"])
def test_rp_21_a_newer_prove_is_new_enough(bench: Bench, version: str) -> None:
    """Versions are compared number by number: 0.7.10 comes after 0.7.5."""
    bench.folder("a")
    bench.folder("b", failing(("landed:l1", 1)))
    ran = elsewhere(bench, without_prove(bench.world.home / "install", version), "export", "--to",
                    "prove", "a", "b")
    assert ran.code == 0, ran
    assert ran.first.startswith("ok  both runs are in prove-runs: "), ran


def test_rp_21_the_extra_asks_for_the_first_prove_that_promises_what_is_used() -> None:
    project = tomllib.loads((REPO / "pyproject.toml").read_text("utf-8"))["project"]
    assert project["optional-dependencies"]["prove"] == ["poisson-prove>=0.7.5"]


# ---------------------------------------------------------------------------
# what is used of Prove
# ---------------------------------------------------------------------------


NAMES = {"poisson_prove": {"Episode"},
         "poisson_prove.store": {"EpisodeRecord", "RunManifest", "Store", "StoreError"},
         "poisson_prove.trace": {"Declaration"}}
METHODS = {"Store": {"create_run", "append", "mark_complete", "count", "runs", "manifest"},
           "EpisodeRecord": {"from_episode", "errored"}, "Episode": set(), "RunManifest": set(),
           "Declaration": set(), "StoreError": set()}


def uses_of_prove(source: str) -> list[str]:
    """Every use of Prove in `source` that it does not promise, in words.  A name is a store where
    it is given one, or said to be one, inside the same function at the top of the module or of a
    class."""
    module = ast.parse(source)
    wrong: list[str] = []
    for node in ast.walk(module):
        if isinstance(node, ast.Import):
            wrong += [f"import {held.name}" for held in node.names
                      if held.name.split(".")[0] == "poisson_prove"]
        elif isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "poisson_prove":
            wrong += [f"from {node.module} import {held.name}" for held in node.names
                      if held.name not in NAMES.get(str(node.module), set()) or held.asname]
    parts = [part for node in module.body
             for part in (node.body if isinstance(node, ast.ClassDef) else [node])]
    for part in parts:
        stores = {"Store"}
        for node in ast.walk(part):
            if isinstance(node, ast.arg) and node.annotation is not None:
                if "Store" in ast.unparse(node.annotation).strip("'\"").split("."):
                    stores.add(node.arg)
            elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.NamedExpr)):
                if isinstance(node.value, ast.Call) and ast.unparse(node.value.func) == "Store":
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    stores |= {ast.unparse(target) for target in targets}
        for node in ast.walk(part):
            if isinstance(node, ast.Attribute):
                of = ast.unparse(node.value)
                kind = "Store" if of in stores or of.startswith("Store(") else of
                if kind in METHODS and node.attr not in METHODS[kind]:
                    wrong.append(f"{of}.{node.attr}")
    return wrong


def test_rp_25_only_what_prove_promises_is_imported_and_called() -> None:
    """Read in every file of the package that imports Prove, but for the two that hold the older
    way to it, a sweep of the built-in tasks."""
    files = [path for path in sorted(SOURCE.rglob("*.py"))
             if path.name not in ("adapter.py", "prove_example.py")
             and any(isinstance(node, ast.ImportFrom) and str(node.module).startswith("poisson_prove")
                     or isinstance(node, ast.Import) and any(
                         held.name.startswith("poisson_prove") for held in node.names)
                     for node in ast.walk(ast.parse(path.read_text("utf-8"))))]
    assert files, "no file of the package writes a run for Prove"
    for path in files:
        assert uses_of_prove(path.read_text("utf-8")) == [], path.name


def test_rp_25_the_control_a_use_that_is_not_promised_is_seen() -> None:
    """(guard)"""
    head = "from poisson_prove.store import EpisodeRecord, Store\n"
    assert uses_of_prove(head + "def f():\n    s = Store('x')\n    s.append('r', [])\n    "
                         "EpisodeRecord.errored()\ndef g(s):\n    s.get('x')\n") == []
    for wrong in ("from poisson_prove.stats import one_sided_p\n", "import poisson_prove\n",
                  head + "def f():\n    s = Store('x')\n    s._write_manifest(1)\n", head + "Store('x').read('r')\n",
                  head + "def f(held: Store) -> None:\n    held.tally('r')\n",
                  head + "EpisodeRecord.from_dict({})\n"):
        assert len(uses_of_prove(wrong)) == 1, wrong


@needs_prove
def test_rp_25_only_the_stores_promised_methods_are_called_as_it_runs(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_prove.store import Store

    called: set[str] = set()

    def recorded(name: str, real: Callable[..., Any]) -> Callable[..., Any]:
        def call(*args: Any, **kwargs: Any) -> Any:
            if sys._getframe(1).f_globals.get("__name__", "").startswith("poisson_tasks"):
                called.add(name)
            return real(*args, **kwargs)

        return call

    for name, held in list(vars(Store).items()):
        if isinstance(held, types.FunctionType) and not name.startswith("__"):
            monkeypatch.setattr(Store, name, recorded(name, held))
    bench.folder("a")
    bench.folder("b", failing(("landed:l1", 1)))
    for _ in range(2):
        assert bench.export("a", "b").code == 0
    assert {"create_run", "append", "mark_complete"} <= called <= METHODS["Store"], called


# ---------------------------------------------------------------------------
# what does not move
# ---------------------------------------------------------------------------


def test_rp_26_the_generators_the_engine_and_the_words_are_as_they_were() -> None:
    """(guard)  A job's id follows from them, and two runs are compared by their jobs' ids."""
    from poisson_tasks import provenance

    held = provenance.install_hashes()
    assert {name: held[name] for name in held if name != "tokenizer"} == {
        "own_generator_hash": "f01bcf327965f6c8c5351cc7c985b9e1bf6cf5caacbeb8fbba2cc06215886032",
        "builtin_generator_hash": "98cbd21dc912bed4dbde5398748b832aae4711c2096f0092c296eab77b52eac3",
        "engine_hash": "03ade70a2fb8c7dbd9369fef45f1e3dac9b409b8965cdf79ad372a80a5ab640c",
        "vocabulary_hash": "9f3a8c4f4711574e947ec8b3396ff552c9b7aa730fbb5d565db4f10776653037"}


def test_rp_28_the_adapter_has_the_names_it_had() -> None:
    """(guard)"""
    tree_ = ast.parse((SOURCE / "adapter.py").read_text("utf-8"))
    named = next(node.value for node in tree_.body if isinstance(node, ast.Assign)
                 and ast.unparse(node.targets[0]) == "__all__")
    names = ["ArmRegistry", "load_registry", "validate_preregistration", "Run", "to_episode"]
    assert ast.literal_eval(named) == names
    made = {node.name for node in tree_.body if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
    assert set(names) <= made
    assert {name for name in made if not name.startswith("_")} == set(names)
