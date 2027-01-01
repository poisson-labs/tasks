"""The harness's dated cutoff, the parts that hold on both installs: the constant and the plain
install's declared requirements.

**The break.**  verifiers 0.3.1 prepares each harness program in an environment of its own, with
`uv sync --script <program> -q --no-config`.  The null harness's program declares `openai`,
`mcp>=1.24.0,<2`, `httpx` and `tenacity`, with no bound on `httpx2`, so on today's PyPI it takes
httpx2 2.17.0 or later, which refuses the `httpx.Timeout` the program hands `AsyncOpenAI`
(`TypeError: Invalid timeout ...`), and every episode of a fresh `run` fails.  A pin in the user's
environment never reaches that program's environment, and uv does not honour `UV_CONSTRAINT`
there; it does honour `UV_EXCLUDE_NEWER`, which verifiers' subprocess runtime passes through from
the caller's environment.

**The change these tests hold.**  The package hands the harness's `uv` a dated cutoff,
`UV_EXCLUDE_NEWER=2026-11-30T12:00:00Z`, the date the 0.4.3 release checks passed at, kept as one
named constant: `poisson_tasks.runs.HARNESS_EXCLUDE_NEWER`.  What the harness sees on each route,
and what the process's own environment is afterwards, is in `tests/test_hx_harness_cutoff.py`,
which needs the extra.

Here:

- H1: the constant is that date, it is read on the plain install without importing `verifiers`,
  and the date is written once in the package's source;
- H4: the plain install is unchanged: the declared requirements and every extra are the 0.4.3
  release's, string for string.  The rule on where `verifiers` may be imported is LR.7's, in
  `tests/test_lr_install.py`, and holds as it is.
"""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CUTOFF = "2026-11-30T12:00:00Z"

RELEASED_REQUIREMENTS = [
    "tiktoken==0.14.0", "pyyaml>=6.0", "rich>=13.4.2", "questionary>=2.1.1",
    "prompt_toolkit>=3.0.53", "mcp>=1.24.0", "pydantic>=2.12.3", "anyio>=4.7",
    "starlette>=0.27", "uvicorn>=0.31.1",
]
"""`[project].dependencies` as 0.4.3 released them (tag v0.4.3, d066ad4), but for anyio's floor:
4.5 is a floor no install reaches, since sse-starlette, which mcp brings, requires anyio 4.7, the
lowest the floors job installs, and for `starlette` and `uvicorn`, added for `serve --http` at
the floors mcp itself sets; both came with mcp already, so the plain install gains no package."""

RELEASED_EXTRAS = {
    "prove": ["poisson-prove>=0.7.5"],
    "verifiers": ["verifiers==0.3.1; python_version < '3.14'",
                  "renderers>=0.2.0,<0.5; python_version < '3.14'"],
    "dev": ["pytest>=9.1.1", "hypothesis>=6.168.0", "mypy>=2.3.1", "ruff>=0.16.7",
            "jinja2>=3.1.6", "hatchling>=1.27.0"],
}
"""`[project.optional-dependencies]` as 0.4.3 released them, but for the marker on the verifiers
extra: verifiers 0.3.1 declares Python below 3.14, so the extra asks for it only there and the
package itself carries no upper bound. The floor of the prove extra has moved from 0.1.0 to 0.7.5,
the first Prove that compares what `export --to prove` stores. The verifiers extra has gained
renderers, below the 0.5.0 that verifiers 0.3.1 cannot be imported beside."""


# ---------------------------------------------------------------------------
# H1: one named constant
# ---------------------------------------------------------------------------


def test_hx_h1_the_harness_cutoff_is_one_named_constant_read_without_verifiers() -> None:
    """Red before the change: `poisson_tasks.runs` has no `HARNESS_EXCLUDE_NEWER`.  Read in a
    process of its own, so the check of `sys.modules` sees only what the import itself loads."""
    code = (
        "import sys\n"
        "from poisson_tasks import runs\n"
        "print(runs.HARNESS_EXCLUDE_NEWER)\n"
        "print(sorted(name for name in sys.modules if name.split('.')[0] == 'verifiers'))\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          check=False, cwd=REPO)
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.splitlines() == [CUTOFF, "[]"], done.stdout


def test_hx_h1_the_cutoff_date_is_written_once_in_the_package() -> None:
    """The date is held in one place, so a later release that moves it moves every route at once.
    Red before the change: it is written nowhere."""
    import poisson_tasks

    package = Path(poisson_tasks.__file__).resolve().parent
    found = [
        (path.relative_to(package.parent).as_posix(), line)
        for root in (package, package.parent / "poisson_tasks_own")
        for path in sorted(root.rglob("*.py"))
        for line in path.read_text(encoding="utf-8").splitlines()
        if CUTOFF in line
    ]
    assert len(found) == 1, found
    path, line = found[0]
    assert path == "poisson_tasks/runs.py", found
    assert line.startswith("HARNESS_EXCLUDE_NEWER"), line


# ---------------------------------------------------------------------------
# H4: the plain install is unchanged
# ---------------------------------------------------------------------------


def _project() -> dict[str, object]:
    with (REPO / "pyproject.toml").open("rb") as handle:
        project = tomllib.load(handle)["project"]
    assert isinstance(project, dict)
    return project


def test_hx_h4_the_declared_requirements_are_the_released_ones() -> None:
    """Holds before the change and guards it: the cutoff is set for the harness, and nothing the
    package itself installs moves."""
    assert _project()["dependencies"] == RELEASED_REQUIREMENTS


def test_hx_h4_every_extra_is_the_released_one() -> None:
    assert _project()["optional-dependencies"] == RELEASED_EXTRAS


def test_hx_h4_the_supported_pythons_are_the_released_ones() -> None:
    """No upper bound: the bound verifiers 0.3.1 declares sits on the extra, as a marker."""
    assert _project()["requires-python"] == ">=3.11"
