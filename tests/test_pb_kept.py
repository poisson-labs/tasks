"""What does not change when a settings file can name several dials.

- **(guard)** A settings file with no `[measure.dials]` gives what 0.5.0 gave: the same plan, plan
  hash and job ids, the same file written back, the same sentence in `init`, `generate` and
  `doctor`, the same `doctor --show-command` line and the same description of its run folder.
  `tests/fixtures/pb/plain-files.json` was recorded from 0.5.0's code before anything changed
  (`tests/pb_support.py` says how), one entry for each settings file of `pb_support.PLAIN`, plus two
  settings files the suite already kept.
- **(guard)** The hashes of the two generators and of the engine are the ones 0.5.0 prints, so no
  published job, card or export goes stale; and no hashed module imports one of the modules this
  feature changes, so a later change there cannot move a job either.
"""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

import pytest

from tests import pb_support as pb

OWN_TOOLS = "f01bcf327965f6c8c5351cc7c985b9e1bf6cf5caacbeb8fbba2cc06215886032"
BUILT_IN = "98cbd21dc912bed4dbde5398748b832aae4711c2096f0092c296eab77b52eac3"
ENGINE = "03ade70a2fb8c7dbd9369fef45f1e3dac9b409b8965cdf79ad372a80a5ab640c"

TOUCHED = ("poisson_tasks.config", "poisson_tasks.cli._common", "poisson_tasks.cli._init",
           "poisson_tasks.cli._parser", "poisson_tasks.cli._generate", "poisson_tasks.folder",
           "poisson_tasks.agent_example")
"""The modules a settings table of several dials changes."""


@pytest.mark.parametrize("case", [*pb.PLAIN, *pb.KEPT_FILES])
def test_pb_19_a_file_without_the_table_gives_what_0_5_0_gave(case: str, tmp_path: Path) -> None:
    """(guard)"""
    before = pb.recorded("plain-files.json")[case]
    now = pb.plain_facts(case, tmp_path / "at")
    assert list(now) == list(before)
    for what, held in before.items():
        assert now[what] == held, what


def test_pb_19_the_recording_covers_every_case_and_nothing_else() -> None:
    """(guard)"""
    assert list(pb.recorded("plain-files.json")) == [*pb.PLAIN, *pb.KEPT_FILES]


def test_pb_20_the_three_hashes_are_the_ones_0_5_0_prints() -> None:
    """(guard)"""
    from poisson_tasks import arms, tasks
    from poisson_tasks.own import generator

    job = tasks.generate(arms.arm_from_id("depth:d1"), 404)
    assert generator.generator_hash() == OWN_TOOLS
    assert (job.generator_hash, job.engine_hash) == (BUILT_IN, ENGINE)


def imports_of(module: str) -> set[str]:
    """Every `poisson_tasks` module `module`'s source imports, at its top or inside a function:
    `from poisson_tasks import config` names both the package and `poisson_tasks.config`."""
    spec = importlib.util.find_spec(module)
    assert spec is not None and spec.origin is not None, module
    inside = module if spec.submodule_search_locations else module.rpartition(".")[0]
    found: set[str] = set()
    for node in ast.walk(ast.parse(Path(spec.origin).read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parent = inside.split(".")[:len(inside.split(".")) - node.level + 1]
                base = ".".join([*parent, *([node.module] if node.module else [])])
            found |= {base, *(f"{base}.{alias.name}" for alias in node.names)}
    return {name for name in found if name.partition(".")[0] == "poisson_tasks"}


def test_pb_20_no_hashed_module_imports_one_the_table_changes() -> None:
    """(guard)"""
    from poisson_tasks.own.generator import HASHED_MODULES

    assert set(TOUCHED).isdisjoint(HASHED_MODULES)
    met = {module: sorted(imports_of(module) & set(TOUCHED)) for module in HASHED_MODULES}
    assert {module: names for module, names in met.items() if names} == {}
    # the reader does see an import of one: `folder` reads the settings file
    assert "poisson_tasks.config" in imports_of("poisson_tasks.folder")
