"""The install line of the `verifiers` extra, as it works in the environment it is printed in.

Every place that tells a user to install the extra asks here: a verb's refusal and its `--json`
document, `doctor`'s harness row, the calibration driver and the knob probe, the guided session's
replies view, and the import error of the three modules that need verifiers.  Three cases, the
first that holds:

- on Python 3.14 and later the extra installs nothing, so verifiers would still be missing.
  The line makes an environment on a Python it does install on;
- where another installed distribution requires `mcp` and the `mcp` here is not the one version
  verifiers needs, or requires `openai` and the `openai` here is 3 or later, verifiers cannot go in
  beside it: pip would fail to resolve, or put another version under the other package.  The line
  installs the extra in an environment of its own;
- anywhere else, the plain `pip` line.

The running Python and the installed distributions are read when a function is called, not when
the module is imported.  It imports only the standard library and nothing of this package, so a
module can call it from a failed import, and the generator, simulator and verdict never load it.
"""

from __future__ import annotations

import importlib.metadata
import re
import sys
from typing import NamedTuple

__all__ = [
    "OWN_ENVIRONMENT_LINE",
    "PIP_LINE",
    "PYTHON_313_LINE",
    "ExtraLine",
    "extra_line",
    "missing_verifiers",
    "refusal",
]

PIP_LINE = 'pip install "poisson-tasks[verifiers]"'
"""Where nothing installed stands in verifiers' way."""
OWN_ENVIRONMENT_LINE = 'uv tool install "poisson-tasks[verifiers]"'
"""Beside a distribution that holds an `mcp` or an `openai` verifiers does not take: an environment
of the extra's own."""
PYTHON_313_LINE = 'uv tool install --python 3.13 "poisson-tasks[verifiers]"'
"""On Python 3.14 and later: an environment of the extra's own, on the newest Python the extra
brings verifiers on."""

_NOT_HERE = "which this install does not have"
VERIFIERS_MCP = "2.2.0"
"""The one version of `mcp` verifiers 0.5.2 installs with."""
VERIFIERS_OPENAI_BELOW = 3
"""The first major version of `openai` verifiers 0.5.2 does not install with."""
_OWN_ENVIRONMENT = (f"in an environment of its own: verifiers needs mcp {VERIFIERS_MCP} and openai "
                    f"below {VERIFIERS_OPENAI_BELOW}, and this environment needs another")
_BESIDE = frozenset({"poisson-tasks", "verifiers"})
"""The distributions whose own requirement keeps nothing here: the two the line installs."""


class ExtraLine(NamedTuple):
    """The extra's install line here, and the words that go with it."""

    line: str
    """The command to run."""
    reason: str
    """Why verifiers is not here: `which this install does not have`, or `which does not install
    on Python 3.14`."""
    where: str
    """Where the line installs it when that is not this environment, else empty."""


def _normal(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _requires(package: str, requirement: str) -> bool:
    """Whether a `Requires-Dist` line asks for `package` wherever the distribution is installed:
    one that sits under an extra of the distribution (`mcp; extra == "mcp"`) does not."""
    if not re.match(rf"\s*{re.escape(package)}\s*(?:[<>=!~;\[(]|$)", requirement, re.IGNORECASE):
        return False
    marker = requirement.partition(";")[2]
    return re.search(r"\bextra\b", marker) is None


def _installed(package: str) -> str:
    """The version of `package` that is installed, or nothing."""
    try:
        return importlib.metadata.version(package) or ""
    except importlib.metadata.PackageNotFoundError:
        return ""


def _not_verifiers_versions() -> frozenset[str]:
    """Which of `mcp` and `openai` are installed at a version verifiers does not take."""
    mcp, openai = _installed("mcp"), re.match(r"\d+", _installed("openai"))
    found = set()
    if mcp and mcp != VERIFIERS_MCP:
        found.add("mcp")
    if openai is not None and int(openai.group()) >= VERIFIERS_OPENAI_BELOW:
        found.add("openai")
    return frozenset(found)


def _another_is_needed_here() -> bool:
    """Whether an `mcp` or `openai` verifiers does not take is installed and a distribution other
    than this package, verifiers and the package itself requires it.  An environment whose metadata
    cannot be read counts as plain."""
    packages = _not_verifiers_versions()
    if not packages:
        return False
    for found in importlib.metadata.distributions():
        try:
            name = _normal(found.metadata["Name"] or "")
            requirements = list(found.requires or ())
        except Exception:  # noqa: BLE001 - a broken distribution is not a reason to refuse here
            continue
        if name not in _BESIDE and any(
            _requires(package, line) for package in packages - {name} for line in requirements
        ):
            return True
    return False


def extra_line() -> ExtraLine:
    """The install line that works in this environment, with its words."""
    if sys.version_info >= (3, 14):
        minor = f"{sys.version_info[0]}.{sys.version_info[1]}"
        return ExtraLine(PYTHON_313_LINE, f"which does not install on Python {minor}", "")
    if _another_is_needed_here():
        return ExtraLine(OWN_ENVIRONMENT_LINE, _NOT_HERE, _OWN_ENVIRONMENT)
    return ExtraLine(PIP_LINE, _NOT_HERE, "")


def refusal(what: str) -> tuple[str, str]:
    """For `what` refused for want of verifiers: the sentence after `error:`, and the install
    line that is its next step."""
    found = extra_line()
    sentence = f"{what} needs verifiers, {found.reason}"
    if found.where:
        sentence += f"; it installs {found.where}"
    return sentence, found.line


def missing_verifiers(module: str) -> ModuleNotFoundError:
    """The error `module` raises when it is imported without verifiers: still a missing
    `verifiers`, saying how to install the extra here and where a reader of task lines goes."""
    sentence, line = refusal(module)
    return ModuleNotFoundError(
        f"No module named 'verifiers': {sentence}. Install it with: {line}. To read the task "
        "lines generate writes, import poisson_tasks.task_lines, which needs no extra.",
        name="verifiers",
    )
