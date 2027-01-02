"""The install line of the `verifiers` extra, as it works in the environment it is printed in.

Every place that tells a user to install the extra asks here: a verb's refusal and its `--json`
document, `doctor`'s harness row, the calibration driver and the knob probe, the guided session's
replies view, and the import error of the three modules that need verifiers.  Three cases, the
first that holds:

- on Python 3.14 and later verifiers 0.3.1 does not install, so the extra installs nothing there.
  The line makes an environment on a Python it does install on;
- where `mcp` 2 or later is installed and another installed distribution requires `mcp`,
  verifiers, which needs `mcp` below 2, cannot go in beside it: pip would fail to resolve, or put
  `mcp` 1 under the other package.  The line installs the extra in an environment of its own;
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
    "not_loading",
    "refusal",
]

PIP_LINE = 'pip install "poisson-tasks[verifiers]"'
"""Where nothing but this package and verifiers asks for `mcp`."""
OWN_ENVIRONMENT_LINE = 'uv tool install "poisson-tasks[verifiers]"'
"""Beside `mcp` 2 and a distribution that requires it: an environment of the extra's own."""
PYTHON_313_LINE = 'uv tool install --python 3.13 "poisson-tasks[verifiers]"'
"""On Python 3.14 and later: an environment of the extra's own, on the newest Python verifiers
installs on."""

_NOT_HERE = "which this install does not have"
_OWN_ENVIRONMENT = ("in an environment of its own: verifiers needs mcp below 2, and this "
                    "environment needs mcp 2")
_REQUIRES_MCP = re.compile(r"^\s*mcp\s*(?:[<>=!~;\[(]|$)", re.IGNORECASE)
_BESIDE = frozenset({"poisson-tasks", "verifiers", "mcp"})
"""The distributions whose own requirement of `mcp` does not keep `mcp` 2 here."""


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


def _requires_mcp(requirement: str) -> bool:
    """Whether a `Requires-Dist` line asks for `mcp` wherever the distribution is installed: one
    that sits under an extra of the distribution (`mcp; extra == "mcp"`) does not."""
    if not _REQUIRES_MCP.match(requirement):
        return False
    marker = requirement.partition(";")[2]
    return re.search(r"\bextra\b", marker) is None


def _mcp_2_is_needed_here() -> bool:
    """Whether `mcp` 2 or later is installed and a distribution other than this package and
    verifiers requires `mcp`.  An environment whose metadata cannot be read counts as plain."""
    try:
        version = importlib.metadata.version("mcp")
    except importlib.metadata.PackageNotFoundError:
        return False
    major = re.match(r"\d+", version or "")
    if major is None or int(major.group()) < 2:
        return False
    for found in importlib.metadata.distributions():
        try:
            name = _normal(found.metadata["Name"] or "")
            requirements = list(found.requires or ())
        except Exception:  # noqa: BLE001 - a broken distribution is not a reason to refuse here
            continue
        if name not in _BESIDE and any(_requires_mcp(line) for line in requirements):
            return True
    return False


def extra_line() -> ExtraLine:
    """The install line that works in this environment, with its words."""
    if sys.version_info >= (3, 14):
        minor = f"{sys.version_info[0]}.{sys.version_info[1]}"
        return ExtraLine(PYTHON_313_LINE, f"which does not install on Python {minor}", "")
    if _mcp_2_is_needed_here():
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


def not_loading(what: str, why: str) -> tuple[str, str]:
    """As `refusal`, where verifiers is installed and `why` says what stopped its load.  The line
    is the same: it puts the versions the extra needs in place of the ones that are here."""
    return f"{what} needs verifiers, which is installed here and does not load ({why})", (
        extra_line().line)


def missing_verifiers(module: str) -> ModuleNotFoundError:
    """The error `module` raises when it is imported without verifiers: still a missing
    `verifiers`, saying how to install the extra here and where a reader of task lines goes."""
    sentence, line = refusal(module)
    return ModuleNotFoundError(
        f"No module named 'verifiers': {sentence}. Install it with: {line}. To read the task "
        "lines generate writes, import poisson_tasks.task_lines, which needs no extra.",
        name="verifiers",
    )
