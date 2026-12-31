"""LR.6, LR.7 and LR.24: what the plain install declares, where `verifiers` may be imported, and the
plain install's tested versions.

The invariants.
- **LR.6** the built wheel's metadata: the plain `Requires-Dist` is exactly ten names
  (`tiktoken`, `pyyaml`, `rich`, `questionary`, `prompt-toolkit`, `mcp`, `pydantic`, `anyio`,
  `starlette`, `uvicorn`), each
  a floor with no ceiling but `tiktoken`'s exact pin; `verifiers` appears only under
  `extra == "verifiers"`, as `==0.5.2`, and beside it only `renderers`, held below the
  0.5.0 that verifiers 0.5.2 does not load beside; the `prove` extra is
  `poisson-prove>=0.7.5` alone, the first that compares what `export --to prove` stores; the only
  exact pins are `tiktoken` and `verifiers`; `Requires-Python`
  is `>=3.11`, with no upper bound, and the classifiers name 3.11, 3.12 and 3.13.  `mcp` is
  admitted on both majors: its floor is on 1.x, so a plain install's mcp 1.30.0, the extra's
  2.2.0 and the lab's 2.3 all satisfy it.
- **LR.7** every third-party module imported anywhere under `src/` is declared: the plain list's
  modules anywhere; `poisson_prove` only in the Prove route's adapter and in what writes
  finished runs for Prove (`prove_export`); `verifiers` (and mcp's
  server class, `mcp.server.mcpserver`) only in the modules only the extra's commands import
  (`export`, `own.export`, `taskset`, `calibration_run`, `knob_probe`, `poisson_tasks_own`) and
  inside the functions that only those commands reach.  And no other module imports one of those
  modules at its top, directly or through another module's top.
- **LR.24** `constraints-plain.txt` pins one version of every package the plain lane installs, each
  inside what the package (and the lab, for `mcp`, `openai` and `anthropic`) asks for, and neither
  Tasks nor Prove.

Shapes decided here
-------------------

**1. The wheel is built from this working tree** by `hatchling` (`tests/fd6_support.py`), and its
`METADATA` is read from the zip; nothing is installed.

**2. A floor's value is not pinned here**: the floors are measured when the requirement is
written, and the comment above `dependencies` says how.  What is held is that each is a floor
(`>=`), that this environment's installed version satisfies it, and that `mcp`'s admits 1.x.

**3. The scan is an AST walk of every module under `src/`**: each `import` and `from … import`, the
function it sits in (module level when none), lines under `if TYPE_CHECKING:` left out.  A module
is the standard library's when `sys.stdlib_module_names` holds its top name.
"""

from __future__ import annotations

import email.message
import email.parser
import importlib.metadata
import sys
import zipfile
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import Version

from tests.fd6_support import built_wheel
from tests.lr_support import (
    REPO,
    plain_only,
    source_modules,
    top_level_imports,
    type_checking_lines,
)

__all__ = ["built_wheel"]

PLAIN = {"tiktoken", "pyyaml", "rich", "questionary", "prompt-toolkit", "mcp", "pydantic", "anyio",
         "starlette", "uvicorn"}
"""The plain install's requirements, by canonical name.  Retrofitted for `serve`: it was the eight
above without `starlette` and `uvicorn`, which `serve --http` imports and mcp already brought."""

MODULE_OF = {"tiktoken": {"tiktoken", "tiktoken_ext"}, "pyyaml": {"yaml"}, "rich": {"rich"},
             "questionary": {"questionary"}, "prompt-toolkit": {"prompt_toolkit"},
             "mcp": {"mcp"}, "pydantic": {"pydantic"}, "anyio": {"anyio"},
             "starlette": {"starlette"}, "uvicorn": {"uvicorn"}}
"""The top-level modules each plain requirement installs."""

EXTRA_ONLY = {
    "poisson_tasks.export", "poisson_tasks.own.export", "poisson_tasks.taskset",
    "poisson_tasks.calibration_run", "poisson_tasks.knob_probe", "poisson_tasks_own",
    "poisson_tasks.card_run",
}
"""The modules only the extra's commands import: each may import `verifiers` at its top.
Retrofitted on main: `card_run`, main's driver for a hosted model's version 2 card, runs a
model as `calibration_run` does and is listed with it."""

INSIDE = {
    "poisson_tasks.calibration": {"owed_after_interrupt", "_env_config", "run_config_for",
                                  "_run_arm", "_cell_config", "records_from_run",
                                  "answers_recorded"},
    "poisson_tasks.runs": {"_arm_config", "_metered_client", "_harness_environment",
                           "_errors_masked", "_append_trace", "_run_arm_of_plan"},
    "poisson_tasks.cli._session": {"_answers"},
    "poisson_tasks.transcripts": {"_from_traces_row"},
}
"""The functions outside those modules that may import `verifiers`, each on a path only `run`,
`export`, a card built from a run's traces or a transcript of a traces row reaches.  Retrofitted
on main: `calibration.answers_recorded`, which only the two run drivers call while they run."""

ANY_FUNCTION = {"poisson_tasks._wheel"}
"""The one module that reaches inside `verifiers`: any function of it may import it, and its
module level may not, since the plain install's commands import the module."""


def metadata(wheel: Path) -> email.message.Message:
    with zipfile.ZipFile(wheel) as archive:
        name = next(n for n in archive.namelist() if n.endswith(".dist-info/METADATA"))
        return email.parser.Parser().parsestr(archive.read(name).decode("utf-8"))


def requirements(wheel: Path) -> list[Requirement]:
    return [Requirement(text) for text in metadata(wheel).get_all("Requires-Dist") or []]


def extra_of(requirement: Requirement) -> str | None:
    """The extra a requirement's marker names, or `None` for a plain requirement."""
    if requirement.marker is None:
        return None
    for extra in ("verifiers", "prove", "dev"):
        if requirement.marker.evaluate({"extra": extra}):
            return extra
    return "?"


# ---------------------------------------------------------------------------
# LR.6
# ---------------------------------------------------------------------------


def test_lr_6_the_plain_requirements_are_exactly_the_ten(built_wheel: Path) -> None:
    plain = [r for r in requirements(built_wheel) if extra_of(r) is None]
    assert sorted(canonicalize_name(r.name) for r in plain) == sorted(PLAIN)


def test_lr_6_each_plain_requirement_is_a_floor_with_no_ceiling_but_tiktokens_pin(
    built_wheel: Path,
) -> None:
    for requirement in requirements(built_wheel):
        if extra_of(requirement) is not None:
            continue
        name = canonicalize_name(requirement.name)
        specs = list(requirement.specifier)
        if name == "tiktoken":
            assert [(s.operator, s.version) for s in specs] == [("==", "0.14.0")], requirement
            continue
        assert len(specs) == 1 and specs[0].operator == ">=", requirement
        installed = importlib.metadata.version(requirement.name)
        assert requirement.specifier.contains(installed, prereleases=True), (
            f"{requirement} does not admit the {installed} this lane passes on")


def test_lr_6_mcps_floor_admits_both_majors(built_wheel: Path) -> None:
    (mcp,) = [r for r in requirements(built_wheel)
              if extra_of(r) is None and canonicalize_name(r.name) == "mcp"]
    floor = Version(next(iter(mcp.specifier)).version)
    assert floor.major == 1 and floor <= Version("1.30.0"), mcp
    for version in ("1.30.0", "2.2.0", "2.3.0", "2.99.0"):
        assert mcp.specifier.contains(version), (mcp, version)


def test_lr_6_verifiers_is_only_in_its_extra_with_the_renderers_it_can_import(built_wheel: Path) -> None:
    found = [(extra_of(r), str(r.specifier)) for r in requirements(built_wheel)
             if canonicalize_name(r.name) == "verifiers"]
    assert found == [("verifiers", "==0.5.2")], found
    in_extra = [canonicalize_name(r.name) for r in requirements(built_wheel)
                if extra_of(r) == "verifiers"]
    # Retrofitted 2026-12-31: verifiers 0.5.2 does not load beside renderers 0.5.0.
    assert sorted(in_extra) == ["renderers", "verifiers"], in_extra
    assert sorted(metadata(built_wheel).get_all("Provides-Extra") or []) == [
        "dev", "prove", "verifiers"]


def test_lr_6_the_prove_extra_is_one_floor(built_wheel: Path) -> None:
    found = [str(r).split(";")[0].strip() for r in requirements(built_wheel)
             if extra_of(r) == "prove"]
    assert found == ["poisson-prove>=0.7.5"], found


def test_lr_6_the_only_exact_pins_are_tiktoken_and_verifiers(built_wheel: Path) -> None:
    exact = sorted(canonicalize_name(r.name) for r in requirements(built_wheel)
                   if any(s.operator == "==" for s in r.specifier) and extra_of(r) != "dev")
    assert exact == ["tiktoken", "verifiers"], exact
    ceilings = [str(r) for r in requirements(built_wheel) if extra_of(r) != "dev"
                and any(s.operator in ("<", "<=", "~=", "!=", "===") for s in r.specifier)]
    # Retrofitted 2026-12-31: one ceiling, on what verifiers 0.5.2 imports.
    assert [Requirement(text).name for text in ceilings] == ["renderers"], ceilings
    (renderers,) = [r.specifier for r in requirements(built_wheel) if r.name == "renderers"]
    assert renderers == SpecifierSet(">=0.4.1,<0.5"), renderers


def test_lr_6_python_stays_3_11_to_3_13(built_wheel: Path) -> None:
    """The classifiers name 3.11 to 3.13; `Requires-Python` has no upper bound, since the
    extra's own bound sits on it as a marker."""
    meta = metadata(built_wheel)
    assert SpecifierSet(meta["Requires-Python"]) == SpecifierSet(">=3.11")
    versions = sorted(c.rsplit(" :: ", 1)[1] for c in meta.get_all("Classifier") or []
                      if c.startswith("Programming Language :: Python :: 3."))
    assert versions == ["3.11", "3.12", "3.13"], versions


# ---------------------------------------------------------------------------
# LR.7
# ---------------------------------------------------------------------------


def third_party_imports() -> list[tuple[str, str, int, str | None]]:
    """Every import of a module outside the standard library and this package, as (module of
    this package, imported name, line, function)."""
    std = set(sys.stdlib_module_names)
    found = []
    for module, path in source_modules().items():
        skipped = type_checking_lines(path)
        for name, line, function in top_level_imports(path):
            top = name.split(".", 1)[0]
            if line in skipped or top in std or top in (
                    "__future__", "poisson_tasks", "poisson_tasks_own"):
                continue
            found.append((module, name, line, function))
    return found


def test_lr_7_every_third_party_module_is_declared() -> None:
    plain = set().union(*MODULE_OF.values())
    stray = [(module, name, line) for module, name, line, _ in third_party_imports()
             if name.split(".", 1)[0] not in plain | {"verifiers", "poisson_prove"}]
    assert stray == [], f"imported but not declared: {stray}"


def test_lr_7_prove_is_imported_only_by_its_two_routes() -> None:
    places = {module for module, name, _, _ in third_party_imports()
              if name.split(".", 1)[0] == "poisson_prove"}
    assert places <= {"poisson_tasks.adapter", "poisson_tasks.prove_export"}, places


def test_lr_7_verifiers_and_mcp_1s_server_only_where_the_extra_runs() -> None:
    misplaced = []
    for module, name, line, function in third_party_imports():
        if not (name == "verifiers" or name.startswith("verifiers.")
                or name.startswith(("mcp.server.fastmcp", "mcp.server.mcpserver"))):
            continue
        if module in EXTRA_ONLY or module.startswith("poisson_tasks_own"):
            continue
        outer = function.split(".", 1)[0] if function else None
        if outer is not None and (module in ANY_FUNCTION or outer in INSIDE.get(module, set())):
            continue
        misplaced.append(f"{module}:{line} {name} ({'module level' if outer is None else outer})")
    assert misplaced == [], "\n".join(misplaced)


def module_level_edges() -> dict[str, set[str]]:
    """Each module's module-level imports of this package's modules."""
    modules = source_modules()
    edges: dict[str, set[str]] = {}
    for module, path in modules.items():
        skipped = type_checking_lines(path)
        targets: set[str] = set()
        for name, line, function in top_level_imports(path):
            if function is not None or line in skipped:
                continue
            for candidate in (name, name.rsplit(".", 1)[0]):
                if candidate in modules and candidate != module:
                    targets.add(candidate)
                    break
        edges[module] = targets
    return edges


def test_lr_7_no_plain_module_reaches_an_extra_only_module_at_import() -> None:
    edges = module_level_edges()
    reached: list[str] = []
    for start in sorted(edges):
        if start in EXTRA_ONLY or start.startswith("poisson_tasks_own"):
            continue
        seen: dict[str, str] = {start: start}
        queue = [start]
        while queue:
            current = queue.pop(0)
            for target in sorted(edges.get(current, ())):
                if target in seen:
                    continue
                seen[target] = current
                if target in EXTRA_ONLY:
                    path = [target]
                    while path[-1] != start:
                        path.append(seen[path[-1]])
                    reached.append(" <- ".join(path))
                    continue
                queue.append(target)
    assert reached == [], "\n".join(reached)


def test_lr_7_the_plain_task_line_module_imports_no_verifiers() -> None:
    path = REPO / "src" / "poisson_tasks" / "task_lines.py"
    assert path.is_file()
    names = [name for name, _, _ in top_level_imports(path)]
    assert not [n for n in names if n == "verifiers" or n.startswith("verifiers.")], names
    assert not [n for n in names if n.split(".")[:2] == ["poisson_tasks", "export"]], names


# ---------------------------------------------------------------------------
# LR.24
# ---------------------------------------------------------------------------

PLAIN_CONSTRAINTS = REPO / "constraints-plain.txt"
LAB = ["mcp>=2.3,<3", "openai>=3.59", "anthropic>=2.14"]
"""The lab's requirements lane P installs beside the plain install (and `poisson-prove>=0.5.0`,
which the file does not pin)."""


def plain_pins() -> dict[str, Requirement]:
    found: dict[str, Requirement] = {}
    for line in PLAIN_CONSTRAINTS.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        requirement = Requirement(line)
        name = canonicalize_name(requirement.name)
        assert name not in found, f"{name} is pinned twice"
        specs = list(requirement.specifier)
        assert len(specs) == 1 and specs[0].operator == "==", line
        assert not requirement.extras, line
        found[name] = requirement
    return found


def project() -> dict[str, object]:
    import tomllib

    return tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def test_lr_24_every_line_pins_one_version_and_neither_tasks_nor_prove_nor_verifiers() -> None:
    pins = plain_pins()
    assert len(pins) > 20, len(pins)
    for name in ("poisson-tasks", "poisson-prove", "proofload", "verifiers"):
        assert name not in pins, name


def test_lr_24_each_requirement_of_the_plain_lane_is_pinned_inside_what_it_asks() -> None:
    pins = plain_pins()
    asked = [*project()["dependencies"], *project()["optional-dependencies"]["dev"], *LAB]  # type: ignore[index, misc]
    for text in asked:
        requirement = Requirement(str(text))
        name = canonicalize_name(requirement.name)
        assert name in pins, f"{name} is not in {PLAIN_CONSTRAINTS.name}"
        (spec,) = list(pins[name].specifier)
        assert requirement.specifier.contains(spec.version, prereleases=True), (text, spec)


@plain_only
def test_lr_24_this_plain_environment_holds_exactly_the_pinned_versions() -> None:
    """In lane P (installed with `-c constraints-plain.txt`), every distribution but Tasks, Prove
    and the installers is the version the file pins, and the file pins nothing that is not
    installed."""
    pins = plain_pins()
    installed = {canonicalize_name(d.metadata["Name"]): d.version
                 for d in importlib.metadata.distributions()}
    own = {"poisson-tasks", "poisson-prove", "pip", "setuptools", "wheel"}
    unpinned = sorted(name for name in installed if name not in pins and name not in own)
    assert unpinned == [], f"installed and not pinned: {unpinned}"
    moved = sorted((name, installed[name], str(pins[name].specifier)) for name in pins
                   if name in installed and not pins[name].specifier.contains(installed[name]))
    assert moved == [], moved
    missing = sorted(name for name, pin in pins.items() if name not in installed
                     and (pin.marker is None or pin.marker.evaluate()))
    assert missing == [], f"pinned and not installed: {missing}"


@pytest.mark.parametrize("name", ["constraints.txt", "constraints-plain.txt"])
def test_lr_24_each_constraints_file_says_how_it_is_made_again(name: str) -> None:
    text = (REPO / name).read_text(encoding="utf-8")
    header = "\n".join(line for line in text.splitlines() if line.startswith("#"))
    assert "pip freeze" in header and "uv pip compile" in header, header
