"""What `poisson-tasks test` writes about a run of your own agent: `report.json`, the JUnit file,
and the gate both are computed from.

**The gate.**  An attempt passes when its label is `passed`.  The gate is met when passed
attempts over all attempts is at least the required share, compared exactly: both sides are
fractions, the share read from the decimal as it was typed, so `0.28` of 25 attempts is 7 and
never the float just above it.  `pass_k` is the share of tasks whose every attempt passed; it is
reported and never gated on.  A run that was stopped has no gate: `met` is `None`.

**The task counts** are the same in the report and in JUnit:

| count | gate met | gate not met, or the run stopped |
|---|---|---|
| `tests` | every task with an attempt | every task with an attempt |
| `flaky` | tasks with an attempt that did not pass | 0 |
| `failures` | 0 | tasks with an attempt that failed |
| `errors` | 0 | tasks whose attempts that did not pass were all errors |

An error is an attempt that could not be judged (`ERRORS`: it ran out of time, it ended with no
reply, or the judge failed on it); every other label but `passed` is a failure.  A failure outranks
an error: a task that timed out once and gave a wrong answer once is a failure.

**What the agent did** is said beside the outcomes and never moves one: `what_the_agent_did` has an
entry for each arm, and each attempt's `did` its own figures and words, both as `own_figures` made
them.

**What no verdict compared** is said the same way: `not_compared` lists the arguments that a wrong
value still passes in (`own_compared`), and the key is not there when there are none.

**The report** (`SCHEMA`) holds no time of day and nothing of the environment, so two runs of an
agent that does the same thing write the same report but for each attempt's `seconds`.

**JUnit** has one `<testsuite>` per arm and one `<testcase>` per task.  When the gate is met, a
task with attempts that did not pass still passes, with one `<flakyFailure>` per such attempt
(Maven Surefire's convention, which CI readers show as a pass).  When it is not met, such a task
is one `<failure>`, or one `<error>` when all of them were errors, whose message lists each
attempt's label and its sentence, and then, for an attempt that could not be judged, why
(`Episode.why_unscored`).  Each attempt's line ends with what the agent did, where there is
something to say, and an arm with lines has them in a `<system-out>` at the end of its suite.
The flaky count is a property of the root, and so is the sentence that says every record is
synthetic (`RECORDS`).  Where an argument was not compared, the root has a property `not_compared`
that names them and says what makes them compared, and the `<system-out>` of each suite whose tasks
hold one ends with a line that names its own.
"""

from __future__ import annotations

import dataclasses
import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from decimal import Decimal
from fractions import Fraction
from typing import Any

__all__ = ["ERRORS", "RECORDS", "SCHEMA", "Episode", "by_task", "counts", "gate", "junit",
           "number", "passed_gate", "report"]

SCHEMA = "poisson-tasks.test-report/1"
"""The schema of a run folder's `report.json`."""

ERRORS = frozenset({"wall_timeout", "verifier_error"})
"""The labels that are errors: the attempt could not be judged."""

RECORDS = ("Every record in this run is synthetic: Tasks made it from the tool file, and Tasks "
           "called no backend.")
"""The report's `records`.  It says what Tasks did, since it cannot see what the agent calls on its
own."""

PASSED = "passed"


@dataclasses.dataclass(frozen=True)
class Episode:
    """One attempt at one task, as the report lists it.  `task` and `attempt` count from 1;
    `exit_code` is `None` for an attempt that ran out of time; `transcript` is the path of the
    attempt's transcript, relative to the run folder; `did` is what the agent did, as
    `own_figures.did` gives it."""

    arm: str
    task: int
    seed: int
    task_id: str
    attempt: int
    label: str
    strict_label: str
    leaky_pass: bool
    calls: int
    replied: bool
    exit_code: int | None
    seconds: float
    transcript: str
    did: Mapping[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    def why_unscored(self) -> str | None:
        """Why an attempt that ended in time could not be judged: the agent's command ended with an
        error, or it gave no reply, or it did neither and the judge failed on it.  `None` for any
        other label."""
        if self.label != "verifier_error":
            return None
        if self.exit_code:
            how = (f"with exit code {self.exit_code}" if self.exit_code > 0
                   else f"on signal {-self.exit_code}")
            return f"the agent's command ended {how}"
        if not self.replied:
            return "the agent gave no reply (its command printed no text)"
        return ("Tasks could not judge it: the agent replied, and its command ended without an "
                "error")


def by_task(episodes: Sequence[Episode]) -> dict[tuple[str, int], list[Episode]]:
    """The attempts of each task, by its arm and place, tasks and attempts in the order given."""
    found: dict[tuple[str, int], list[Episode]] = {}
    for episode in episodes:
        found.setdefault((episode.arm, episode.task), []).append(episode)
    return found


def passed_gate(passed: int, total: int, require: str) -> bool:
    """Whether `passed` of `total` attempts is at least the share `require`, a decimal as typed
    (`"0.9"`).  Exact: no float is compared.  No attempts meet no gate."""
    if total < 1:
        return False
    return Fraction(passed, total) >= Fraction(Decimal(require))


def gate(episodes: Sequence[Episode], require: str, *, stopped: bool = False) -> dict[str, Any]:
    """The report's `gate`: `met` (`None` for a run that was stopped), `passed`, `total`,
    `share_passed` and `pass_k`."""
    total = len(episodes)
    passed = sum(1 for episode in episodes if episode.label == PASSED)
    tasks = by_task(episodes)
    every = sum(1 for found in tasks.values() if all(e.label == PASSED for e in found))
    return {
        "met": None if stopped else passed_gate(passed, total, require),
        "passed": passed,
        "total": total,
        "share_passed": float(Fraction(passed, total)) if total else 0.0,
        "pass_k": float(Fraction(every, len(tasks))) if tasks else 0.0,
    }


def _kind(found: Sequence[Episode]) -> str | None:
    """What a task's attempts make it when the gate is not met: `None` (every one passed),
    `"error"` (those that did not were all errors) or `"failure"`."""
    missed = [episode.label for episode in found if episode.label != PASSED]
    if not missed:
        return None
    return "error" if all(label in ERRORS for label in missed) else "failure"


def counts(episodes: Sequence[Episode], met: bool | None) -> dict[str, int]:
    """The report's `counts`, by the table above; `met` is the gate's."""
    kinds = [_kind(found) for found in by_task(episodes).values()]
    if met:
        return {"tests": len(kinds), "failures": 0,
                "flaky": sum(1 for kind in kinds if kind is not None), "errors": 0}
    return {"tests": len(kinds), "failures": kinds.count("failure"), "flaky": 0,
            "errors": kinds.count("error")}


def number(value: str | float) -> int | float:
    """A count of seconds, or a share as it was typed, as the number the report holds: a whole
    one as an `int`, so it says 300 and 1, not 300.0 and 1.0."""
    as_float = float(Decimal(value)) if isinstance(value, str) else float(value)
    return int(as_float) if as_float.is_integer() else as_float


def report(*, package_version: str, set_: Mapping[str, Any], generator_hashes: Mapping[str, str],
           agent: str, attempts: int, timeout_seconds: float, require: str,
           stopped: str | None, notes: Sequence[str], what: Sequence[Mapping[str, Any]],
           episodes: Sequence[Episode], split: str = "eval",
           not_compared: Sequence[Mapping[str, str]] = ()) -> dict[str, Any]:
    """The `report.json` document.  `agent` is the command as it was given, `require` the share
    as it was typed, `stopped` `None` or why the run stopped (`"interrupted"`,
    `"broken_agent"`, `"failure"`), `what` each arm's entry as `own_figures.entry` gives it, and
    `episodes` the finished attempts in plan order.  `split` is the document's second key for
    tasks to train on, and no key at all for tasks to test on: no mark means the eval split.
    `not_compared` is a key only when it names an argument."""
    held = gate(episodes, require, stopped=stopped is not None)
    return {
        "schema": SCHEMA,
        **({} if split == "eval" else {"split": split}),
        "package_version": package_version,
        "set": {key: set_[key] for key in ("name", "source_format", "file_digest")},
        "generator_hashes": {key: generator_hashes[key] for key in ("own_tools", "built_in")},
        "agent": agent,
        "attempts": attempts,
        "timeout_seconds": number(timeout_seconds),
        "require": number(require),
        "stopped": stopped,
        "gate": held,
        "counts": counts(episodes, held["met"]),
        **({"not_compared": [dict(one) for one in not_compared]} if not_compared else {}),
        "notes": list(notes),
        "records": RECORDS,
        "what_the_agent_did": [dict(held) for held in what],
        "episodes": [episode.as_dict() for episode in episodes],
    }


# ---------------------------------------------------------------------------
# JUnit
# ---------------------------------------------------------------------------

_NOT_XML = re.compile("[^\u0009\u000a\u000d -퟿-�\U00010000-\U0010ffff]")
"""Every character an XML 1.0 document cannot hold."""


def _clean(text: str) -> str:
    return _NOT_XML.sub("", text)


def _time(episodes: Sequence[Episode]) -> str:
    return f"{sum(episode.seconds for episode in episodes):.3f}"


def _attempt_line(episode: Episode) -> str:
    from poisson_tasks import outcomes

    line = f"attempt {episode.attempt}: {episode.label}: {outcomes.describe(episode.label)}"
    why = episode.why_unscored()
    if why is not None:
        line += f" {why[0].upper()}{why[1:]}."
    words = episode.did["words"]
    return f"{line} What it did: {words}." if words else line


def junit(report_: Mapping[str, Any], names: Mapping[tuple[str, int], str], *,
          not_compared: str = "", not_compared_by_arm: Mapping[str, str] | None = None) -> str:
    """The JUnit file for a report: `names` gives each task's name by its arm and place.  The
    root's `tests`, `failures` and `errors` and its `flaky` property are the report's `counts`;
    each `time` is the sum of its attempts' seconds; and a suite ends with its arm's lines, when
    it has any.  `not_compared` is the root's property of that name, and `not_compared_by_arm`
    names each arm's own arguments for the last of its lines; nothing is written for no words."""
    episodes = [Episode(**held) for held in report_["episodes"]]
    met = report_["gate"]["met"]
    held_counts = report_["counts"]
    root = ET.Element("testsuites", {
        "name": "poisson-tasks test", "tests": str(held_counts["tests"]),
        "failures": str(held_counts["failures"]), "errors": str(held_counts["errors"]),
        "time": _time(episodes)})
    properties = ET.SubElement(root, "properties")
    ET.SubElement(properties, "property", {"name": "flaky", "value": str(held_counts["flaky"])})
    ET.SubElement(properties, "property", {"name": "records", "value": _clean(report_["records"])})
    if "split" in report_:
        ET.SubElement(properties, "property", {"name": "split", "value": report_["split"]})
    if not_compared:
        ET.SubElement(properties, "property",
                      {"name": "not_compared", "value": _clean(not_compared)})
    said = {held["arm"]: list(held["lines"]) for held in report_["what_the_agent_did"]}
    for arm, named in (not_compared_by_arm or {}).items():
        if named:
            said[arm].append(f"not compared: {named}; a wrong value there still passes")
    tasks = by_task(episodes)
    for arm in dict.fromkeys(episode.arm for episode in episodes):
        cases = {key: found for key, found in tasks.items() if key[0] == arm}
        mine = [episode for found in cases.values() for episode in found]
        arm_counts = counts(mine, met)
        suite = ET.SubElement(root, "testsuite", {
            "name": _clean(arm), "tests": str(arm_counts["tests"]),
            "failures": str(arm_counts["failures"]), "errors": str(arm_counts["errors"]),
            "time": _time(mine)})
        for key, found in cases.items():
            case = ET.SubElement(suite, "testcase", {
                "classname": _clean(arm), "name": _clean(names[key]), "time": _time(found)})
            missed = [episode for episode in found if episode.label != PASSED]
            if not missed:
                continue
            if met:
                for episode in missed:
                    ET.SubElement(case, "flakyFailure", {
                        "type": episode.label, "message": _clean(_attempt_line(episode))})
                continue
            kind = _kind(found)
            assert kind is not None
            first = next(episode for episode in missed
                         if kind == "error" or episode.label not in ERRORS)
            lines = [_clean(_attempt_line(episode)) for episode in missed]
            element = ET.SubElement(case, kind, {"type": first.label,
                                                 "message": "; ".join(lines)})
            element.text = "\n".join(lines)
        if said.get(arm):
            ET.SubElement(suite, "system-out").text = "\n".join(map(_clean, said[arm]))
    ET.indent(root)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            + ET.tostring(root, encoding="unicode") + "\n")
