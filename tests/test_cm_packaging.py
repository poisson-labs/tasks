"""No Python ceiling on the package, the marker on the verifiers extra, and anyio's measured
floor, frozen as tests of `pyproject.toml` and the built wheel's `METADATA`.

verifiers 0.3.1 declared Python below 3.14.  The package carried that bound as its own, so on
3.14 `pip install poisson-tasks` found nothing.  The bound moves to the extra, as a marker: the
plain install installs on any Python from 3.11, and on 3.14 the extra installs no verifiers.  The
classifiers claim the Pythons the suite runs on, 3.11 to 3.13.

anyio's declared floor was 4.5, which no install reaches: `sse-starlette`, which `mcp` brings,
requires 4.7, the lowest the floors job installs without the extra.  With the extra, `mcp` 2.2.0,
which verifiers pins, holds anyio at 4.9 or later; the extra declares no anyio line of its own.

- I7.1: the wheel's `METADATA` has `Requires-Python: >=3.11`, verifiers 0.5.2 under the
  `verifiers` extra and Python below 3.14 alone, and the classifiers 3.11, 3.12 and 3.13;
- I7.2: `requires-python` has no upper bound and the classifiers are a run of minors from 3.11
  with no gap;
- I7.4u (packaging half): the wheel's verifiers requirement is false for the marker environment
  of Python 3.14 with the extra asked for, and true for 3.13;
- I12.1: `pyproject.toml`'s dependencies hold `anyio>=4.7` and no other anyio line, and the
  wheel's `METADATA` asks for `anyio>=4.7` with no anyio requirement under the verifiers extra.

I7.3 and I7.4, on a real Python 3.14, are `release.yml`'s `python-3-14` job; I12.2 is the floors
job in `suite.yml`.
"""

from __future__ import annotations

import email.message
import email.parser
import re
import tomllib
import zipfile
from pathlib import Path

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet

from tests.fd6_support import built_wheel

__all__ = ["built_wheel"]

REPO = Path(__file__).resolve().parents[1]


def _project() -> dict[str, object]:
    with (REPO / "pyproject.toml").open("rb") as handle:
        project = tomllib.load(handle)["project"]
    assert isinstance(project, dict)
    return project


def _metadata(wheel: Path) -> email.message.Message:
    with zipfile.ZipFile(wheel) as archive:
        name = next(n for n in archive.namelist() if n.endswith(".dist-info/METADATA"))
        return email.parser.Parser().parsestr(archive.read(name).decode("utf-8"))


def _requirements(wheel: Path) -> list[Requirement]:
    return [Requirement(text) for text in _metadata(wheel).get_all("Requires-Dist") or []]


def _python_minors(classifiers: list[str]) -> list[str]:
    return sorted((c.rsplit(" :: ", 1)[1] for c in classifiers
                   if re.fullmatch(r"Programming Language :: Python :: 3\.\d+", c)),
                  key=lambda v: tuple(int(p) for p in v.split(".")))


def test_cm_i7_1_the_wheel_claims_python_from_3_11_with_no_upper_bound(built_wheel: Path) -> None:
    meta = _metadata(built_wheel)
    assert SpecifierSet(meta["Requires-Python"]) == SpecifierSet(">=3.11"), meta["Requires-Python"]
    assert _python_minors(meta.get_all("Classifier") or []) == ["3.11", "3.12", "3.13"]


def test_cm_i7_1_the_verifiers_extra_asks_for_verifiers_below_python_3_14_only(
    built_wheel: Path,
) -> None:
    found = [r for r in _requirements(built_wheel) if r.name == "verifiers"]
    assert len(found) == 1, [str(r) for r in found]
    verifiers = found[0]
    assert str(verifiers.specifier) == "==0.5.2"
    assert verifiers.marker is not None
    marker = str(verifiers.marker).replace("'", '"')
    assert 'python_version < "3.14"' in marker and 'extra == "verifiers"' in marker, marker


def test_cm_i7_4u_the_extra_installs_no_verifiers_on_python_3_14(built_wheel: Path) -> None:
    (verifiers,) = [r for r in _requirements(built_wheel) if r.name == "verifiers"]
    assert verifiers.marker is not None
    evaluate = verifiers.marker.evaluate
    assert not evaluate({"python_version": "3.14", "extra": "verifiers"})
    assert not evaluate({"python_version": "3.15", "extra": "verifiers"})
    for minor in ("3.11", "3.12", "3.13"):
        assert evaluate({"python_version": minor, "extra": "verifiers"}), minor
        assert not evaluate({"python_version": minor, "extra": ""}), minor


def test_cm_i7_2_requires_python_has_no_upper_bound_and_the_classifiers_no_gap() -> None:
    project = _project()
    bound = SpecifierSet(str(project["requires-python"]))
    assert [s for s in bound if s.operator not in (">=", ">")] == [], str(bound)
    assert bound.contains("3.11.0") and not bound.contains("3.10.99")
    for later in ("3.14.0", "3.15.0", "3.20.0"):
        assert bound.contains(later), later
    classifiers = project["classifiers"]
    assert isinstance(classifiers, list)
    minors = [int(v.split(".")[1]) for v in _python_minors([str(c) for c in classifiers])]
    assert minors and minors[0] == 11, minors
    assert minors == list(range(11, 11 + len(minors))), minors


def test_cm_i12_1_anyio_is_declared_once_at_4_7() -> None:
    project = _project()
    dependencies = project["dependencies"]
    assert isinstance(dependencies, list)
    anyio = [line for line in dependencies if Requirement(str(line)).name == "anyio"]
    assert anyio == ["anyio>=4.7"], anyio
    extras = project["optional-dependencies"]
    assert isinstance(extras, dict)
    in_extras = {extra: line for extra, lines in extras.items() for line in lines
                 if Requirement(str(line)).name == "anyio"}
    assert in_extras == {}, in_extras


def test_cm_i12_1_the_wheel_asks_for_anyio_4_7_and_not_under_the_extra(built_wheel: Path) -> None:
    anyio = [r for r in _requirements(built_wheel) if r.name == "anyio"]
    assert [(str(r.specifier), r.marker) for r in anyio] == [(">=4.7", None)], [str(r) for r in anyio]
