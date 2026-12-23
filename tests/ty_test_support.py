"""Shared ground for the `tests/test_ty_test*.py` tests: `poisson-tasks test --agent CMD`, the
user's agent run on every task, judged, gated and reported.  Frozen with them.

**How the command is driven.**  `test` starts processes, waits on them and handles signals, so
each test that runs agents runs the command in a process of its own, through
`tests/ty_serve_child.py` (`Running`), which records each socket event as it happens and refuses
any connection or name lookup off this machine.  Standard input is closed at once: no terminal,
nothing to answer.  A test that ends before any agent could start (a wrong command line, a
refusal) calls the command in this process (`tests.ty_support.call`).

**The agents** are made up for the tests and call no model.  `tests/ty_test_agent.py` does what a
`Script` says, task by task and attempt by attempt, and logs what it was handed; the example
agent, `python -m poisson_tasks.agent_example`, is the package's own.  Each agent command names
this interpreter by its full path, so `shutil.which` finds it on any PATH.

**The tasks** are acme's, from the tool file shipped with the package, in a folder that
`tests/ty_support.own_folder` sets up: every `depth` level (d1 and d2 on this set), `PER_ARM`
tasks each unless a test asks for another count, strict.  `plan` lists them as the command must
number them: arms in plan order, then seeds, tasks counted from 1 within their arm.

**What every expectation is computed from**: `agent_session.load_tasks` and `ToolSession`, which
pair 1 froze; each task's reference calls; `verify`, which judges a transcript the command wrote;
and `expected`, the gate and the task counts written out from the rules for them, apart from any
code of the command's.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable, Sequence
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import World, base_env, strict_json
from tests.ty_support import PER_ARM, SET_NAME, own_folder

REPO = Path(__file__).resolve().parents[1]
CHILD = Path(__file__).with_name("ty_serve_child.py")
AGENT = Path(__file__).with_name("ty_test_agent.py")
PROG = "poisson-tasks"
SCHEMA = "poisson-tasks.test/1"
REPORT_SCHEMA = "poisson-tasks.test-report/1"
TRANSCRIPT = "poisson-tasks.transcript/1"
RUNS = "test-runs"
URL = re.compile(r"^http://127\.0\.0\.1:(\d+)/mcp$")
WAIT = 180.0
"""Seconds one run of the command may take before the test fails."""
WORDS = frozenset({"plan", "ok", "failed", "refused", "stopped"})
ERRORS = frozenset({"wall_timeout", "verifier_error"})
"""The labels that are errors; every other label but `passed` is a failure."""
MARK = "a-variable-of-the-users-own"
"""`TY_TEST_MARK`'s value in the environment the command is started with."""

DOCUMENT_KEYS = ("schema", "verdict", "sentence", "set", "agent", "attempts", "require", "gate",
                 "counts", "report", "junit", "records", "next")
REFUSAL_KEYS = ("schema", "verdict", "sentence", "next")
REPORT_KEYS = ("schema", "package_version", "set", "generator_hashes", "agent", "attempts",
               "timeout_seconds", "require", "stopped", "gate", "counts", "notes", "records",
               "what_the_agent_did", "episodes")
SET_KEYS = ("name", "source_format", "file_digest")
HASH_KEYS = ("own_tools", "built_in")
GATE_KEYS = ("met", "passed", "total", "share_passed", "pass_k")
COUNT_KEYS = ("tests", "failures", "flaky", "errors")
EPISODE_KEYS = ("arm", "task", "seed", "task_id", "attempt", "label", "strict_label",
                "leaky_pass", "calls", "replied", "exit_code", "seconds", "transcript", "did")


# ---------------------------------------------------------------------------
# the folder and its tasks
# ---------------------------------------------------------------------------


def folder(world: World, *, knob: str = "depth", per_arm: int = PER_ARM,
           strictness: str = "strict") -> Path:
    """The world's working folder, set up for acme's tools with a plan of every level of
    `knob`, `per_arm` tasks each."""
    own_folder(world.work, knob, strictness, per_arm)
    return world.work


@dataclasses.dataclass(frozen=True)
class Planned:
    """One task of the plan as the command numbers it."""

    arm: str
    place: int
    bundle: Any

    @property
    def name(self) -> str:
        return task_name(self.bundle, self.place)

    @property
    def folder(self) -> str:
        """`episodes/<this>`: the arm with `:`, `/` and `@` made `-`, a dash, the place."""
        return f"{safe_arm(self.arm)}-{self.place}"


def task_name(bundle: Any, place: int) -> str:
    return f"{bundle.arm_id} task {place} (seed {bundle.seed})"


def safe_arm(arm: str) -> str:
    return re.sub(r"[:/@]", "-", arm)


def plan(world: World, arms: Sequence[str] | None = None,
         config: Path | None = None) -> list[Planned]:
    """The plan's tasks in plan order: arms first, then seeds; only `arms`, when given."""
    from poisson_tasks.agent_session import load_tasks

    places: dict[str, int] = {}
    out: list[Planned] = []
    for bundle in load_tasks(config or world.work / "tasks.toml"):
        places[bundle.arm_id] = places.get(bundle.arm_id, 0) + 1
        if arms is None or bundle.arm_id in arms:
            out.append(Planned(bundle.arm_id, places[bundle.arm_id], bundle))
    if arms is not None:
        out.sort(key=lambda planned: list(arms).index(planned.arm))
    return out


def plain(value: Any) -> Any:
    return json.loads(json.dumps(value))


def reference(bundle: Any) -> list[list[Any]]:
    return [[name, plain(arguments)] for name, arguments in bundle.reference_calls]


def messages_of(bundle: Any) -> Any:
    from poisson_tasks.agent_session import ToolSession

    return plain(ToolSession(bundle).messages)


# ---------------------------------------------------------------------------
# what a made-up agent does
# ---------------------------------------------------------------------------


def passes(bundle: Any) -> dict[str, Any]:
    """The reference calls, then `Done.`: `passed`."""
    return {"calls": reference(bundle), "reply": "Done."}


def wrong() -> dict[str, Any]:
    """No call and a reply: the goal is not reached, `wrong_state`, a failure."""
    return {"reply": "Done."}


def no_reply(bundle: Any) -> dict[str, Any]:
    """The reference calls and nothing on standard output: `verifier_error`, an error."""
    return {"calls": reference(bundle)}


def sleeps(seconds: float = 600) -> dict[str, Any]:
    """Sleeps past any short timeout: `wall_timeout`, an error."""
    return {"sleep_before": seconds, "reply": "Done."}


def broken() -> dict[str, Any]:
    """Exits 1 having made no call: what the broken-agent rule counts."""
    return {"exit": 1}


BEHAVIOUR: dict[str, Callable[[Any], dict[str, Any]]] = {
    "P": passes,
    "F": lambda bundle: wrong(),
    "E": no_reply,
    "T": lambda bundle: sleeps(),
    "X": lambda bundle: broken(),
}
LABEL = {"P": "passed", "F": "wrong_state", "E": "verifier_error", "T": "wall_timeout",
         "X": "verifier_error"}
"""What each letter's attempt is judged: P passes, F fails, E and T are errors, X is broken."""


class Script:
    """What `tests/ty_test_agent.py` does, task by task: written to a file the agent reads."""

    def __init__(self, world: World) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="agent-", dir=world.tmp))
        self.path = self.home / "script.json"
        self.log = self.home / "log.jsonl"
        self.tasks: dict[str, list[dict[str, Any]]] = {}
        self.default: dict[str, Any] = {}

    def on(self, planned: Planned, *behaviours: dict[str, Any]) -> Script:
        self.tasks[planned.name] = list(behaviours)
        return self

    def letters(self, planned: Planned, letters: str) -> Script:
        return self.on(planned, *[BEHAVIOUR[letter](planned.bundle) for letter in letters])

    def command(self) -> str:
        self.path.write_text(json.dumps({"log": str(self.log), "counters": str(self.home / "n"),
                                         "tasks": self.tasks, "default": self.default}),
                             encoding="utf-8")
        return shlex.join([sys.executable, str(AGENT), str(self.path)])

    def again(self) -> None:
        """Count attempts from 1 again, for a second run of the same agent: each attempt claims
        its number for its task in the order it starts, so a second run would go on from the
        first run's."""
        shutil.rmtree(self.home / "n", ignore_errors=True)

    def entries(self) -> list[dict[str, Any]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()
                if line]

    def starts(self) -> list[dict[str, Any]]:
        return [entry for entry in self.entries() if entry.get("event") == "start"]

    def ends(self) -> list[dict[str, Any]]:
        return [entry for entry in self.entries() if entry.get("event") == "end"]

    def children(self) -> list[dict[str, Any]]:
        return [entry for entry in self.entries() if "child" in entry]


def example(*extra: str) -> str:
    """The example agent's command, as the docs give it, with this interpreter."""
    return shlex.join([sys.executable, "-m", "poisson_tasks.agent_example", *extra])


# ---------------------------------------------------------------------------
# the command in a process of its own
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Done:
    """How one `test` process ended: its exit code, everything it printed, its socket events."""

    code: int
    out: str
    err: str
    events: list[list[Any]]

    @property
    def out_lines(self) -> list[str]:
        return self.out.splitlines()

    @property
    def err_lines(self) -> list[str]:
        return self.err.splitlines()

    def document(self) -> dict[str, Any]:
        """Standard output, whole, as one strict JSON object."""
        assert self.out.strip(), f"nothing on stdout\n{self}"
        held = strict_json(self.out)
        assert isinstance(held, dict), self
        return held

    def __str__(self) -> str:
        return f"exited {self.code}\n--- stdout\n{self.out}--- stderr\n{self.err[-6000:]}"


class Running:
    """`test` with `argv`, started in the world's working folder in a process of its own, its
    standard input closed at once."""

    def __init__(self, argv: Sequence[str], world: World, *, block_verifiers: bool = False,
                 env: dict[str, str] | None = None, package_root: Path | None = None,
                 cwd: Path | None = None) -> None:
        work = Path(tempfile.mkdtemp(prefix="test-", dir=world.tmp))
        self.events_path = work / "events.jsonl"
        self.out_path = work / "stdout"
        self.err_path = work / "stderr"
        job: dict[str, Any] = {"argv": ["test", *argv], "prog": PROG,
                               "events": str(self.events_path),
                               "block_verifiers": block_verifiers}
        extra = {"TY_TEST_MARK": MARK, **(env or {})}
        if package_root is not None:
            extra["PYTHONPATH"] = str(package_root)
            job["package_must_be"] = str(package_root)
        job_path = work / "job.json"
        job_path.write_text(json.dumps(job), encoding="utf-8")
        with open(self.out_path, "wb") as out, open(self.err_path, "wb") as err:
            self.proc = subprocess.Popen(
                [sys.executable, "-P", str(CHILD), str(job_path)], cwd=cwd or world.work,
                env=base_env(world, extra), stdin=subprocess.PIPE, stdout=out, stderr=err)
        assert self.proc.stdin is not None
        self.proc.stdin.close()

    def signal(self, name: str) -> None:
        self.proc.send_signal(getattr(signal, name))

    def wait(self, timeout: float = WAIT) -> Done:
        try:
            code = self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=30)
            pytest.fail(f"test did not end within {timeout} seconds\n"
                        f"{self.err_path.read_text(encoding='utf-8', errors='replace')[-6000:]}")
        return Done(code=code,
                    out=self.out_path.read_bytes().decode("utf-8", "replace"),
                    err=self.err_path.read_bytes().decode("utf-8", "replace"),
                    events=_events(self.events_path))


def _events(path: Path) -> list[list[Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def run_test(argv: Sequence[str], world: World, *, timeout: float = WAIT,
             **kwargs: Any) -> Done:
    """`test` with `argv`, to its end."""
    return Running(argv, world, **kwargs).wait(timeout)


def wait_for(found: Callable[[], bool], what: str, timeout: float = WAIT,
             testing: Running | None = None) -> None:
    """Wait until `found()`; fail at once if `testing` ends first, with how it ended."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if found():
            return
        if testing is not None and testing.proc.poll() is not None:
            pytest.fail(f"test ended before {what}\n{testing.wait()}")
        time.sleep(0.05)
    pytest.fail(f"waited {timeout} seconds for {what}")


def gone(pid: int, timeout: float = 30.0) -> bool:
    """Whether process `pid` has ended (or is only waiting to be reaped) within `timeout`."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            return False
        state = _state(pid)
        if state is not None and state.startswith("Z"):
            return True
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)


def _state(pid: int) -> str | None:
    done = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True,
                          text=True, check=False)
    return done.stdout.strip() or None


def kill_all(pids: Sequence[int]) -> None:
    """Leave nothing running behind a test, whatever the command did."""
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


# ---------------------------------------------------------------------------
# the run folder and what is in it
# ---------------------------------------------------------------------------


def run_folders(where: Path) -> list[Path]:
    if not where.is_dir():
        return []
    return sorted((path for path in where.iterdir() if path.is_dir()),
                  key=lambda path: int(path.name.rsplit("-", 1)[1]))


def the_run(world: World, out: Path | None = None) -> Path:
    """The one run folder the command made."""
    found = run_folders(out or world.work / RUNS)
    assert len(found) == 1, found
    return found[0]


def report_of(run: Path) -> dict[str, Any]:
    held = json.loads((run / "report.json").read_text(encoding="utf-8"))
    assert isinstance(held, dict), held
    return held


def labels_by_task(report: dict[str, Any]) -> dict[tuple[str, int], list[str]]:
    out: dict[tuple[str, int], list[str]] = {}
    for episode in report["episodes"]:
        out.setdefault((episode["arm"], episode["task"]), []).append(episode["label"])
    return out


def junit_of(path: Path) -> ET.Element:
    return ET.fromstring(path.read_bytes())


def without(value: Any, key: str) -> Any:
    """`value` with every `key` taken out, at any depth."""
    if isinstance(value, dict):
        return {k: without(v, key) for k, v in value.items() if k != key}
    if isinstance(value, list):
        return [without(v, key) for v in value]
    return value


def junit_without_time(path: Path) -> bytes:
    root = junit_of(path)
    for element in root.iter():
        element.attrib.pop("time", None)
    return ET.tostring(root)


def junit_counts(root: ET.Element) -> dict[str, int]:
    """The root's `tests`, `failures` and `errors`, and its `flaky` property."""
    flaky = [prop for prop in root.iter("property") if prop.get("name") == "flaky"]
    assert len(flaky) == 1, ET.tostring(root)
    return {"tests": int(root.get("tests", "-1")), "failures": int(root.get("failures", "-1")),
            "errors": int(root.get("errors", "-1")), "flaky": int(str(flaky[0].get("value")))}


# ---------------------------------------------------------------------------
# the gate and the counts, from their rules
# ---------------------------------------------------------------------------


def expected(labels: dict[Any, list[str]], require: str) -> dict[str, Any]:
    """The gate and the task counts for attempts judged `labels` (task: its labels), at
    `--require require`: passed over all at least the decimal as typed; `pass_k` the share of
    tasks whose every attempt passed; the counts by the table for met and not met."""
    every = [label for found in labels.values() for label in found]
    passed = sum(label == "passed" for label in every)
    met = Fraction(passed, len(every)) >= Fraction(Decimal(require))
    not_all = [found for found in labels.values() if any(label != "passed" for label in found)]
    if met:
        counts = {"tests": len(labels), "failures": 0, "flaky": len(not_all), "errors": 0}
    else:
        failures = [found for found in not_all
                    if any(label != "passed" and label not in ERRORS for label in found)]
        counts = {"tests": len(labels), "failures": len(failures), "flaky": 0,
                  "errors": len(not_all) - len(failures)}
    pass_k = Fraction(len(labels) - len(not_all), len(labels))
    return {"met": met, "passed": passed, "total": len(every),
            "share_passed": Fraction(passed, len(every)), "pass_k": pass_k, "counts": counts}


__all__ = [
    "AGENT", "BEHAVIOUR", "CHILD", "COUNT_KEYS", "DOCUMENT_KEYS", "Done", "EPISODE_KEYS",
    "ERRORS", "GATE_KEYS", "HASH_KEYS", "LABEL", "MARK", "PROG", "Planned", "REFUSAL_KEYS",
    "REPORT_KEYS", "REPORT_SCHEMA", "RUNS", "SCHEMA", "SET_KEYS", "SET_NAME", "Script",
    "TRANSCRIPT", "Running", "URL", "WAIT", "WORDS", "broken", "example", "expected", "folder",
    "gone", "junit_counts", "junit_of", "junit_without_time", "kill_all", "labels_by_task",
    "messages_of", "no_reply", "passes", "plan", "reference", "report_of", "run_folders",
    "run_test", "safe_arm", "sleeps", "task_name", "the_run", "wait_for", "without", "wrong",
]
