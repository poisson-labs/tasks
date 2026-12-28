"""Shared ground for `tests/test_rp_*.py`: `poisson-tasks export --to prove BEFORE AFTER`, which
takes two finished `poisson-tasks test` folders to Poisson Prove.

**The folders** are made here, small, in the shape `test` writes: a `report.json` of schema
`poisson-tasks.test-report/1` and one `tasks/<setting>.jsonl` a setting.  No agent runs and no
model is called.  `Bench.folder` is the base folder with what is named changed: the set
`payments`, `SETTINGS` (eleven of them), seeds 1 to 10, one attempt a job, every one passed, 300
seconds allowed.  Its 110 jobs ask for 40 different things: the settings of `faults`, `landed` and
`timeouts` ask for one thing a seed, and `baddata`, `lagged` and `depth` for one each.  A line of a
tasks file holds the five keys the export needs and not the rest of a job.
`tests/test_rp_test_line.py` runs `test` itself and holds this shape to what it writes.

**The command** runs in this process (`Bench.export`), inside the network guard, with no terminal.
Every call is held to the shared look of the command's output (`docs/cli-look.md`), but for one
rule: the next step after an export is a command of Prove's, and after a missing Prove it is pip's.

**What is stored** is read with Prove's own `Store`, and Prove's commands run in a process of
their own.

**Another install.**  `without_prove` is this install with Prove taken out of it, or with an older
or a newer one in its place, for a command run in a process of its own (`elsewhere`).

**Where these tests run.**  What needs Prove is marked `needs_prove` and is skipped where it is not
installed; the rest runs in every install.  Nothing here needs verifiers.  The export asks for
Prove 0.7.5, so beside an older one every test marked `needs_prove` is refused.
"""

from __future__ import annotations

import dataclasses
import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import sysconfig
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import (
    Ran,
    World,
    base_env,
    conformance,
    invoke,
    joined_lines,
    strict_json,
    tree,
    world,
)

__all__ = ["bench", "world"]

PROG = "poisson-tasks"
STORE = "prove-runs"
"""The store when `--store` is not typed."""
SCHEMA = "poisson-tasks.export/1"
WHOLE = "whole set"

SETTINGS = ("faults:f0", "faults:f1", "landed:l0", "landed:l1", "timeouts:o0", "timeouts:o1",
            "baddata:b0", "baddata:b2", "lagged:g0", "lagged:g1", "depth:d2")
ASKS = {"faults": "refund", "landed": "refund", "timeouts": "refund", "baddata": "read",
        "lagged": "stale", "depth": "chain"}
"""What each dial's settings ask for: six settings ask for the one refund of a seed."""
SIX = ["faults:f0", "faults:f1", "landed:l0", "landed:l1", "timeouts:o0", "timeouts:o1"]
SEEDS = range(1, 11)
OWN_TOOLS = "f01bcf327965f6c8c5351cc7c985b9e1bf6cf5caacbeb8fbba2cc06215886032"
BUILT_IN = "98cbd21dc912bed4dbde5398748b832aae4711c2096f0092c296eab77b52eac3"
FILE_DIGEST = "f" * 64

NOT_JUDGED = ("verifier_error", True)
"""An attempt whose agent replied and whose check broke: nobody judged it."""
NO_REPLY = ("verifier_error", False)
"""An attempt that ended with an error or without a reply."""
LATE = "wall_timeout"
FAILED = "wrong_state"

FIGURES = ("met_fault", "gave_up_after_fault", "retried_after_landed", "duplicate_write",
           "acted_on_bad_data", "read_again", "unasked_write", "cut_off")
"""What an attempt's `did` counts, beside its words."""

SMALL = ("the smallest setting here has 10 jobs: so few that a change in one setting is seen only "
         "when it is very large, and not always then; more jobs show smaller changes, more "
         "attempts do not")
"""The note every pair of base folders gets."""

Word = str | tuple[str, bool]
"""An attempt's label, or its label and whether the agent replied."""
Words = Callable[[str, int, int], Word]
"""The word of each attempt, by setting, seed and attempt number."""


def prove_installed() -> bool:
    try:
        return importlib.util.find_spec("poisson_prove") is not None
    except (ImportError, ValueError):
        return False


needs_prove = pytest.mark.skipif(
    not prove_installed(), reason="Poisson Prove is not installed here (the `prove` extra)")


# ---------------------------------------------------------------------------
# made folders
# ---------------------------------------------------------------------------


def passes(setting: str, seed: int, attempt: int) -> Word:
    return "passed"


def words(held: dict[tuple[Any, ...], Word], other: Words = passes) -> Words:
    """The word `held` gives an attempt, by (setting, seed, attempt), by (setting, seed) for every
    attempt at a job, or by (setting,) for a whole setting; `other`'s for the rest."""
    def word(setting: str, seed: int, attempt: int) -> Word:
        for key in ((setting, seed, attempt), (setting, seed), (setting,)):
            if key in held:
                return held[key]
        return other(setting, seed, attempt)

    return word


def failing(*jobs: tuple[Any, ...]) -> Words:
    """`words` with every one of `jobs` failed."""
    return words({job: FAILED for job in jobs})


def job_id(setting: str, seed: int, *, file: str = FILE_DIGEST, own_tools: str = OWN_TOOLS,
           split: str = "eval") -> str:
    """A made job's id: like a real one, it follows from the tool file, the generator, the split,
    the setting and the seed."""
    return hashlib.sha256("|".join((file, own_tools, split, setting, str(seed))).encode()).hexdigest()


def request_of(setting: str, seed: int) -> str:
    dial = setting.split(":")[0]
    return f"{ASKS.get(dial, dial)} request of seed {seed}"


def tasks_file(setting: str) -> str:
    return f"tasks/{setting.replace(':', '-')}.jsonl"


def seconds_of(seed: int, attempt: int) -> float:
    return round(0.1 + (seed * 7 + attempt) % 13 / 100, 3)


def write_folder(
    path: Path,
    word: Words = passes,
    *,
    seeds: Iterable[int] = SEEDS,
    attempts: int = 1,
    settings: Sequence[str] = SETTINGS,
    file: str = FILE_DIGEST,
    own_tools: str = OWN_TOOLS,
    built_in: str = BUILT_IN,
    timeout: float = 300,
    split: str = "eval",
    stopped: str | None = None,
    agent: str = "python v1.py",
    calls: int | Callable[[str, int, int], int] = 2,
    version: str = "0.6.1",
    did: Callable[[str, int, int], dict[str, Any]] | None = None,
    skip: Callable[[str, int, int], bool] = lambda setting, seed, attempt: False,
    set_name: str = "payments",
    backwards: bool = False,
    reply: str | None = None,
) -> None:
    """Write a finished `test` folder at `path`.  `skip` leaves an attempt out, as a run that was
    stopped does; `backwards` writes the report's attempts and every tasks file's lines in the
    other order; `reply` also writes each attempt's transcript, its reply holding that text."""
    seeds = list(seeds)
    (path / "tasks").mkdir(parents=True)
    episodes: list[dict[str, Any]] = []
    for setting in settings:
        lines = [json.dumps({
            "task_id": job_id(setting, seed, file=file, own_tools=own_tools, split=split),
            "arm_id": setting, "seed": seed, "split": split,
            "request": request_of(setting, seed)}) for seed in seeds]
        if backwards:
            lines.reverse()
        (path / tasks_file(setting)).write_text("".join(line + "\n" for line in lines),
                                                encoding="utf-8")
        for place, seed in enumerate(seeds, 1):
            for attempt in range(1, attempts + 1):
                if skip(setting, seed, attempt):
                    continue
                said = word(setting, seed, attempt)
                label, replied = said if isinstance(said, tuple) else (said, said != LATE)
                transcript = f"episodes/{setting.replace(':', '-')}-{place}/{attempt}.json"
                episodes.append({
                    "arm": setting, "task": place, "seed": seed,
                    "task_id": job_id(setting, seed, file=file, own_tools=own_tools, split=split),
                    "attempt": attempt, "label": label, "strict_label": label,
                    "leaky_pass": label == "passed",
                    "calls": calls if isinstance(calls, int) else calls(setting, seed, attempt),
                    "replied": replied,
                    "exit_code": None if label == LATE else 0 if replied else 1,
                    "seconds": seconds_of(seed, attempt), "transcript": transcript,
                    **({} if did is None else {"did": did(setting, seed, attempt)})})
                if reply is not None:
                    (path / transcript).parent.mkdir(parents=True, exist_ok=True)
                    (path / transcript).write_text(json.dumps({
                        "messages": [{"role": "user", "content": request_of(setting, seed)},
                                     {"role": "assistant", "content": reply}]}), encoding="utf-8")
    if backwards:
        episodes.reverse()
    passed = sum(episode["label"] == "passed" for episode in episodes)
    share = passed / len(episodes) if episodes else 0.0
    report = {
        "schema": "poisson-tasks.test-report/1",
        **({} if split == "eval" else {"split": split}),
        "package_version": version,
        "set": {"name": set_name, "source_format": "openai", "file_digest": file},
        "generator_hashes": {"own_tools": own_tools, "built_in": built_in},
        "agent": agent, "attempts": attempts, "timeout_seconds": timeout, "require": 1,
        "stopped": stopped,
        "gate": {"met": None if stopped else share == 1, "passed": passed, "total": len(episodes),
                 "share_passed": share, "pass_k": share},
        "counts": {"tests": len(settings) * len(seeds), "failures": 0, "flaky": 0, "errors": 0},
        "notes": [], "records": "what the tools were asked", "what_the_agent_did": [],
        "episodes": episodes}
    (path / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def edit_report(folder: Path, change: Callable[[dict[str, Any]], Any]) -> None:
    """Rewrite a folder's `report.json` with `change` made to it."""
    path = folder / "report.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    change(report)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# what is stored
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Stored:
    """One run as Prove reads it back: `document` is its `manifest.json`, `rows` every row, by
    (setting, replicate index)."""

    id: str
    manifest: Any
    document: dict[str, Any]
    rows: dict[tuple[str, int], dict[str, Any]]
    count: int

    def outcome(self, setting: str, index: int) -> str | None:
        return outcome(self.rows[setting, index])

    def outcomes(self) -> dict[tuple[str, int], str | None]:
        return {key: outcome(row) for key, row in self.rows.items()}

    def settings(self) -> list[str]:
        return sorted({setting for setting, _ in self.rows})

    def whole(self) -> list[dict[str, Any]]:
        """The rows of the whole set, by index."""
        return [row for (setting, _), row in sorted(self.rows.items()) if setting == WHOLE]

    def asking(self, seed: int, setting: str) -> dict[str, Any]:
        """The whole-set row of the request that `setting`'s job of `seed` asks for."""
        found = [row for row in self.whole()
                 if row["seed"] == seed and setting in row["meta"]["settings"]]
        assert len(found) == 1, (seed, setting, found)
        return found[0]


def outcome(row: dict[str, Any]) -> str | None:
    """A row's outcome, `None` where it has none (a table gives a missing text as NaN)."""
    return row["outcome"] if isinstance(row["outcome"], str) else None


def error(row: dict[str, Any]) -> str | None:
    return row["error"] if isinstance(row["error"], str) else None


def stored(store: Path | str, run: str) -> Stored:
    from poisson_prove.store import Store

    held = Store(store)
    rows = held.read(run, trace="none").to_dict("records")
    return Stored(
        id=run, manifest=held.manifest(run),
        document=json.loads((Path(store) / run / "manifest.json").read_text(encoding="utf-8")),
        rows={(row["config"]["setting"], int(row["replicate_index"])): row for row in rows},
        count=len(rows))


# ---------------------------------------------------------------------------
# the command
# ---------------------------------------------------------------------------


def next_lines(text: str) -> list[str]:
    """Every command a `next:` line names, in order."""
    return [match.group(1) for line in joined_lines(text)
            if (match := re.match(r"^\s*next: (\S.*)$", line))]


def held_to_the_look(ran: Ran) -> None:
    """The shared look's rules, but that a next step may be Prove's command, or pip's."""
    data = "--json" in ran.argv
    problems = conformance(dataclasses.replace(ran, out="" if data else ran.out),
                           None if data or "--help" in ran.argv else "export")
    problems = [problem for problem in problems if not re.search(
        r"^a next: command does not start with .*: ['\"](poisson-prove|pip install) ", problem)]
    assert not problems, "\n".join(problems) + f"\n{ran}"
    assert ran.events == (), f"the export opened a connection\n{ran}"


@dataclasses.dataclass(frozen=True)
class Answer:
    """An export that was made: what it printed and the two runs in the store."""

    ran: Ran
    before: Stored
    after: Stored

    @property
    def out(self) -> str:
        return self.ran.out

    def line(self, label: str) -> str:
        """The text of the one line with this label."""
        found = [text for name, text in labelled(self.ran) if name == label]
        assert len(found) == 1, f"{len(found)} lines named {label!r}\n{self.ran}"
        return found[0]

    def notes(self) -> list[str]:
        return [text for name, text in labelled(self.ran) if name == "note"]


LABELS = ("before", "after", "left out", "settings", "whole set", "note")


def labelled(ran: Ran) -> list[tuple[str, str]]:
    """The lines between the first and the `next:` line, as (label, text)."""
    out = []
    for line in ran.lines[1:]:
        if line.startswith("next: "):
            continue
        match = re.match(rf"^  ({'|'.join(LABELS)}) +(\S.*)$", line)
        assert match, f"a line of no known label: {line!r}\n{ran}"
        out.append((match.group(1), match.group(2)))
    return out


class Bench:
    """The test's working folder, with folders made in it and the command run from it."""

    def __init__(self, world: World, monkeypatch: pytest.MonkeyPatch) -> None:
        self.world = world
        self.work = world.work
        self.monkeypatch = monkeypatch

    def folder(self, name: str, word: Words = passes, **changed: Any) -> str:
        """Make a finished `test` folder at `name` under the working folder; `name` back."""
        write_folder(self.work / name, word, **changed)
        return name

    def edit(self, name: str, change: Callable[[dict[str, Any]], Any]) -> None:
        edit_report(self.work / name, change)

    def run(self, *argv: str, prog: str = PROG) -> Ran:
        """`export` with these words after it."""
        ran = invoke(["export", *argv], prog=prog, monkeypatch=self.monkeypatch, check=False)
        held_to_the_look(ran)
        return ran

    def export(self, *argv: str, prog: str = PROG) -> Ran:
        return self.run("--to", "prove", *argv, prog=prog)

    def answer(self, *argv: str, prog: str = PROG) -> Answer:
        """An export that must be made, and what is then stored."""
        ran = self.export(*argv, prog=prog)
        assert ran.code == 0, ran
        store = argv[argv.index("--store") + 1] if "--store" in argv else STORE
        if "--json" in argv:
            document = strict_json(ran.out)
            ids = (document["before"]["run"], document["after"]["run"])
        else:
            texts = dict(labelled(ran))
            ids = (texts["before"].split("  ")[0], texts["after"].split("  ")[0])
        return Answer(ran, *(stored(self.work / store, run) for run in ids))

    def refused(self, sentence: str, *argv: str, code: int = 1,
                following: Sequence[str] = (), prog: str = PROG) -> Ran:
        """An export that must be refused with exactly this sentence and these next steps, and
        must leave every file under the working folder as it was."""
        before = tree(self.work)
        ran = self.export(*argv, prog=prog)
        assert ran.err_lines == [f"error: {sentence}", *(f"  next: {line}" for line in following)], ran
        assert ran.code == code, ran
        if "--json" not in argv or code == 2:
            assert ran.out == "", ran
        assert tree(self.work) == before, f"a refusal changed a file\n{ran}"
        return ran

    def prove(self, *argv: str) -> Prove:
        """Prove's own command, in a process of its own, from the working folder."""
        done = subprocess.run([sys.executable, "-m", "poisson_prove", *argv], cwd=self.work,
                              env=base_env(self.world), capture_output=True, stdin=subprocess.DEVNULL,
                              timeout=300, check=False)
        return Prove(argv, done.returncode, done.stdout.decode("utf-8"),
                     done.stderr.decode("utf-8"))

    def diff(self, answer: Answer, *argv: str) -> Prove:
        done = self.prove("diff", answer.before.id, answer.after.id, "--plain", *argv)
        assert done.code == 0, done
        return done


@dataclasses.dataclass(frozen=True)
class Prove:
    """What one of Prove's commands did."""

    argv: tuple[str, ...]
    code: int
    out: str
    err: str

    @property
    def first(self) -> str:
        return self.out.splitlines()[0] if self.out else ""

    def __str__(self) -> str:
        return (f"poisson-prove {' '.join(self.argv)} exited {self.code}\n--- stdout\n{self.out}"
                f"--- stderr\n{self.err}")


@pytest.fixture
def bench(world: World, monkeypatch: pytest.MonkeyPatch) -> Bench:
    return Bench(world, monkeypatch)


# ---------------------------------------------------------------------------
# this install with another Prove, or with none
# ---------------------------------------------------------------------------


CHILD = """
import json, sys
sys.path[:0] = json.loads(sys.argv[1])
from poisson_tasks.cli import main
sys.exit(main(json.loads(sys.argv[2]), prog="poisson-tasks"))
"""


def without_prove(folder: Path, version: str | None = None) -> list[str]:
    """The folders a Python started with `-S` imports from to be this install without Prove: each
    folder on this one's path that holds Prove is replaced by one of links to everything else in
    it.  With `version`, a Prove of that version is there: this install's own, or an empty package
    where it has none, with its version changed in its metadata and in the package."""
    standard = {Path(sysconfig.get_path(name)).resolve() for name in ("stdlib", "platstdlib")}
    out: list[str] = []
    real: Path | None = None
    for place, entry in enumerate(dict.fromkeys(sys.path)):
        path = Path(entry)
        if not entry or not path.is_dir() or path.resolve() in standard or path.name == "lib-dynload":
            continue
        held = list(path.iterdir())
        if any(found.name.startswith("poisson_prove") for found in held):
            if (path / "poisson_prove").is_dir():
                real = path / "poisson_prove"
            path = folder / f"packages-{place}"
            path.mkdir(parents=True)
            for found in held:
                if not found.name.startswith("poisson_prove"):
                    (path / found.name).symlink_to(found)
        out.append(str(path))
    if version is None:
        return out
    other = folder / "other-prove"
    package = other / "poisson_prove"
    if real is not None:
        shutil.copytree(real, package, ignore=shutil.ignore_patterns("__pycache__", "_ui_bundle"))
        text = (package / "__init__.py").read_text(encoding="utf-8")
        text, count = re.subn(r"(?m)^__version__ = .*$", f'__version__ = "{version}"', text)
        assert count == 1, "where Prove says its version has moved"
    else:
        package.mkdir(parents=True)
        text = f'__version__ = "{version}"\n'
    (package / "__init__.py").write_text(text, encoding="utf-8")
    facts = other / f"poisson_prove-{version}.dist-info"
    facts.mkdir()
    (facts / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: poisson-prove\nVersion: {version}\n", encoding="utf-8")
    return [str(other), *out]


def elsewhere(bench: Bench, path: Sequence[str], *argv: str) -> Ran:
    """The command with these words, in a process of its own that imports from `path`."""
    done = subprocess.run([sys.executable, "-S", "-P", "-c", CHILD, json.dumps(list(path)),
                           json.dumps(list(argv))], cwd=bench.work, env=base_env(bench.world),
                          capture_output=True, stdin=subprocess.DEVNULL, timeout=300, check=False)
    return Ran(argv=argv, prog=PROG, code=done.returncode, out=done.stdout.decode("utf-8"),
               err=done.stderr.decode("utf-8"))
