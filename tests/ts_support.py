"""Shared ground for the `tests/test_ts_*.py` tests: the train split a settings file asks for with
`[tasks] split = "train"`, and `poisson-tasks holdout`, which writes down which tasks are held out
from training and checks a training log against that file.  Frozen with them.

**Three sets of tools.**  `lights` (`tests/fixtures/ts/lights.json`, written by hand): three tools
whose values come from short lists, so a training task often repeats a test task.  `payments`: the
seven tools of `tests/pb_support.py`, whose values are many, so none does.  `acme`: the tool list
the suite already ships.  `None` is the built-in tasks.

**A settings file** is written by `settings`: a file `init` writes today, with its version, its
`[measure]` section and the `split` line written by hand.  It does not go through `init --split`,
so a test of a command that reads the file says what that command does, and not what `init` does.

**What is expected is worked out here**, from the task generator and from the rules, apart from any
code of the command's: `tasks_of` makes a file's tasks from arms written in Python, `job` says what
makes two of them the same job, `must_go` which seeds a list has to give up, and `written_out` is
the held-out file's JSON.

**Recorded before the change**, at commit bbbf321, from the package as 0.5.0 has it plus the
report of what the agent did, by `python -m tests.ts_support record` from the repository's root with
the `verifiers` extra; none is written again, and a difference is a change in what a user sees.
The one exception: `generate --arm` and `--knob` took the settings file's count on the built-in
tasks after 0.6.1, so what those two commands print and write there was recorded again, alone.

- `tests/fixtures/ts/kept.json`: for each file of `KEPT`, what every command that needs no extra
  printed, and the files it wrote (`transcript`);
- `tests/fixtures/ts/kept-with-verifiers.json`: the same for `run --dry-run` and `export`;
- `tests/fixtures/ts/train-ids.json`: the task ids of the twelve built-in dials on the train split,
  two levels each at two seeds, from arms made in Python;
- `tests/fixtures/ts/card-pages.json`: the sha256 of the page of each card in `calibration/`.

Every key in these tests is made up, and nothing here calls a model or leaves the machine.
"""

from __future__ import annotations

import dataclasses
import functools
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from tests import pb_support as pb
from tests.fd5_support import Ran, error_lines, invoke, patch_everywhere

REPO = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).with_name("fixtures") / "ts"
LIGHTS = FIXTURES / "lights.json"
LIGHTS_SHA256 = "e7088bef09ee635608d58d0228c7cf96dbc4989b8a011d74d9b3254b94ab5f41"
ACME = Path(__file__).with_name("fixtures") / "o1" / "acme-mcp-tools-list.json"

RUN_TMP = tempfile.gettempdir()
"""The run's temporary folder, read here because a test under way moves `TMPDIR` to its own."""

PROG = pb.PROG
ON_TRAIN = " on the train split"
"""What a plan's words gain on the train split."""
FILE_SCHEMA = "poisson-tasks.holdout-file/1"
SCHEMA = "poisson-tasks.holdout/1"
ROLES = ("train", "validation", "test")

HASHES = {
    "builtin_generator_hash": "98cbd21dc912bed4dbde5398748b832aae4711c2096f0092c296eab77b52eac3",
    "own_generator_hash": "f01bcf327965f6c8c5351cc7c985b9e1bf6cf5caacbeb8fbba2cc06215886032",
    "engine_hash": "03ade70a2fb8c7dbd9369fef45f1e3dac9b409b8965cdf79ad372a80a5ab640c",
    "vocabulary_hash": "9f3a8c4f4711574e947ec8b3396ff552c9b7aa730fbb5d565db4f10776653037",
}
"""The four hashes that say which tasks this package makes, as 0.5.0 has them."""
TOKENIZER = {"encoding": "o200k_base",
             "sha256": "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"}

DIAL_ORDER = ("depth", "distractor", "similarity", "faults", "history", "block", "arguments",
              "shape", "spread", "timeouts", "ratelimits", "landed", "baddata", "lagged")
"""The order in which the held-out file lists a plan's dials, whatever its settings file's."""
LETTERS = {"depth": "d", "distractor": "n", "similarity": "s", "faults": "f", "history": "h",
           "timeouts": "o", "ratelimits": "r", "landed": "l", "baddata": "b", "lagged": "g"}
"""The letter before the level in an arm's name, for the dials these tests name arms of."""

Dials = Mapping[str, Sequence[int]]


# ---------------------------------------------------------------------------
# settings files
# ---------------------------------------------------------------------------

LIGHTS_FLAGS = ("--own-file", "lights.json", "--own-name", "lights", "--own-read", "get_light",
                "--own-write", "set_light", "--own-write", "set_heat")
PAYMENTS_FLAGS = ("--own-file", "tools.json", "--own-name", "payments",
                  *(word for tool, words in pb.INTENTS.items()
                    for word in ("--own-intent", f"{tool}={words}")),
                  "--own-flow", "{}.{}:{}.{}".format(*pb.LINK))
ACME_FLAGS = ("--own-file", "acme.json", "--own-name", "acme")
FLAGS: Mapping[str | None, tuple[str, ...]] = {
    "lights": LIGHTS_FLAGS, "payments": PAYMENTS_FLAGS, "acme": ACME_FLAGS, None: ()}
"""`init`'s options for each set of tools."""


def put_tools(folder: Path) -> None:
    """The three tool files, in `folder`."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in (("lights.json", LIGHTS.read_bytes()), ("tools.json", pb.tool_file()),
                       ("acme.json", ACME.read_bytes())):
        if not (folder / name).exists():
            (folder / name).write_bytes(data)


@functools.cache
def _base(tools: str | None, flags: tuple[str, ...], seeds: tuple[int, ...] | None) -> str:
    """The version 1 settings file the library writes for one dial, whose measure is replaced."""
    with tempfile.TemporaryDirectory() as made:
        put_tools(Path(made))
        plan = (["--seeds", pb.levels_text(seeds)] if seeds is not None
                else ["--tasks-per-level", "2"])
        dial = ["--knob", "depth", "--levels", "1"] if tools is None else [
            "--knob", "faults", "--levels", "0"]
        return pb.plain_text(Path(made), "--recipe", "custom", *dial, *plan,
                             *(flags or FLAGS[tools]))


def with_split(text: str, split: str) -> str:
    """The settings file `text` with `split = <split>` as the first line of `[tasks]`; `split` is
    written as given, so a string needs its quotes."""
    assert text.count("\n[tasks]\n") == 1 and "\nsplit = " not in text, text
    return text.replace("\n[tasks]\n", f"\n[tasks]\nsplit = {split}\n")


def settings_text(dials: Dials, *, seeds: Iterable[int] | None = None, split: str | None = None,
                  tools: str | None = None, flags: Sequence[str] = (), strictness: str = "strict",
                  controls: bool | None = None, table: bool | None = None,
                  version: int = 2) -> str:
    """A settings file's text: `dials` as one `knob` with its `levels`, or as `[measure.dials]` when
    there are several or `table` asks for it."""
    text = _base(tools, tuple(flags), None if seeds is None else tuple(seeds))
    if table if table is not None else len(dials) > 1:
        section = pb.measure_section(pb.table_text(dials), strictness=strictness)
    else:
        ((dial, levels),) = dials.items()
        more = f'knob = "{dial}"\nlevels = {list(levels)}'
        if controls is not None:
            more += f"\ncontrols = {str(controls).lower()}"
        section = pb.measure_section("", strictness=strictness, more=more)
    text = pb.with_measure(text, section, version=version)
    return text if split is None else with_split(text, f'"{split}"')


def settings(folder: Path, name: str, dials: Dials, **options: Any) -> Path:
    """`folder` with the three tool files and a settings file `name` (`settings_text`)."""
    put_tools(folder)
    path = folder / name
    path.write_text(settings_text(dials, **options), encoding="utf-8")
    return path


def plan_of(path: Path) -> Any:
    from poisson_tasks import config

    return config.resolve_plan(config.load_config(path), root=path.parent)


# ---------------------------------------------------------------------------
# tasks, and what makes two of them the same job
# ---------------------------------------------------------------------------


def arm_of(name: str, split: str, *, own: bool) -> Any:
    """The arm called `name` on `split`, made in Python."""
    from poisson_tasks import arms

    return arms.arm_from_id(name, strictness="strict", split=split,
                            generator_version="own-4" if own else "4")


@functools.cache
def _own_plan(tools: str) -> tuple[Any, Any]:
    """A plan on `tools` to make tasks with: any arm and seed can be asked of it.  It is kept for
    the whole run and its tool file is read again each time, so the folder is made in the run's
    temporary folder and not in that of the first test to ask; it is removed when the run ends."""
    held = tempfile.TemporaryDirectory(dir=RUN_TMP)
    path = settings(Path(held.name), "any.toml", {"faults": (0,)}, seeds=(1,), tools=tools)
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("version = 2\n", "version = 1\n"), encoding="utf-8")
    return plan_of(path), held


@functools.cache
def tasks_of(tools: str, name: str, split: str, seeds: tuple[int, ...]) -> tuple[Any, ...]:
    """The tasks of one arm on a team's own tools, made from an arm written in Python, so they are
    the ones 0.5.0 already made on either split."""
    from poisson_tasks import runs

    plan, _ = _own_plan(tools)
    return tuple(runs.own_bundles(plan, arm_of(name, split, own=True), seeds))


def job(task: Any) -> str:
    """What makes two tasks the same job: the request and the right calls, where a call that stands
    right after the very same call counts once."""
    calls: list[str] = []
    for name, arguments in task.reference_calls:
        call = json.dumps([name, arguments], sort_keys=True)
        if not calls or calls[-1] != call:
            calls.append(call)
    return json.dumps([task.request, calls])


def change(task: Any) -> str | None:
    """The calls of the task's right answer that write, whatever their order; `None` for none."""
    writes = {tool for tool, effect in task.effects if effect == "write"}
    calls = {json.dumps([name, arguments], sort_keys=True)
             for name, arguments in task.reference_calls if name in writes}
    return json.dumps(sorted(calls)) if calls else None


def all_tasks(tools: str, arms: Sequence[str], split: str, seeds: Iterable[int]) -> list[Any]:
    return [task for name in arms for task in tasks_of(tools, name, split, tuple(seeds))]


def must_go(mine: Sequence[Any], *held: Sequence[Any]) -> set[int]:
    """The seeds of `mine` at which one of its tasks is a job of `held`."""
    theirs = {job(task) for tasks in held for task in tasks}
    return {task.seed for task in mine if job(task) in theirs}


def made_by_hand(monkeypatch: pytest.MonkeyPatch,
                 written: Mapping[tuple[str, int], tuple[str, Sequence[tuple[str, Any]]]]
                 ) -> list[tuple[str, int]]:
    """While the test runs, a task on own tools whose (split, seed) is in `written` has that
    request and those right calls.  Returns the list the (split, seed) of each such task is added
    to as it is made.  The command makes its tasks through `runs.own_bundles`."""
    from poisson_tasks import runs

    real = runs.own_bundles
    made: list[tuple[str, int]] = []

    def own_bundles(plan: Any, spec: Any, seeds: Any) -> list[Any]:
        out = []
        for task in real(plan, spec, seeds):
            if (key := (task.split, task.seed)) in written:
                request, calls = written[key]
                task = dataclasses.replace(task, request=request, reference_calls=tuple(calls))
                made.append(key)
            out.append(task)
        return out

    patch_everywhere(monkeypatch, "poisson_tasks.runs", "own_bundles", own_bundles)
    return made


def as_ranges(seeds: Iterable[int]) -> str:
    """Seeds as `--seeds` takes them: a run of three or more as a range."""
    runs: list[list[int]] = []
    for seed in seeds:
        if runs and runs[-1][-1] == seed - 1:
            runs[-1].append(seed)
        else:
            runs.append([seed])
    return ",".join(f"{run[0]}-{run[-1]}" if len(run) > 2 else ",".join(map(str, run))
                    for run in runs)


def from_ranges(text: str) -> list[int]:
    out: list[int] = []
    for part in text.split(","):
        first, _, last = part.partition("-")
        out += range(int(first), int(last or first) + 1)
    return out


# ---------------------------------------------------------------------------
# the held-out file
# ---------------------------------------------------------------------------


def written_out(value: Any, indent: str = "") -> str:
    """The held-out file's JSON, without its last line end: two spaces a level, a list that holds
    no list and no object on one line, and letters outside ASCII as themselves."""
    if isinstance(value, dict) and value:
        body = ",\n".join(f"{indent}  {json.dumps(key, ensure_ascii=False)}: "
                          f"{written_out(item, indent + '  ')}" for key, item in value.items())
        return f"{{\n{body}\n{indent}}}"
    if isinstance(value, list) and any(isinstance(item, dict | list) for item in value):
        body = ",\n".join(f"{indent}  {written_out(item, indent + '  ')}" for item in value)
        return f"[\n{body}\n{indent}]"
    return json.dumps(value, ensure_ascii=False)


def file_bytes(held: Mapping[str, Any]) -> bytes:
    return (written_out(dict(held)) + "\n").encode("utf-8")


def sha(data: bytes | Path) -> str:
    return hashlib.sha256(data if isinstance(data, bytes) else data.read_bytes()).hexdigest()


def seed_list_hash(seeds: Sequence[int]) -> str:
    """The hash a run and a card already give their list of seeds."""
    return hashlib.sha256(json.dumps(list(seeds)).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# running a command, and reading what it printed
# ---------------------------------------------------------------------------


def run(argv: Sequence[str], monkeypatch: pytest.MonkeyPatch, **options: Any) -> Ran:
    """`poisson-tasks` with `argv` in this process, inside the network guard: a connection or a
    line that breaks the shared look fails the test.  So does a word in what `holdout` prints that
    claims more than it checks."""
    ran = invoke(argv, prog=PROG, monkeypatch=monkeypatch, **options)
    assert ran.connections == [], ran
    if "holdout" in argv:
        assert claims_in(f"{ran.out}\n{ran.err}") == [], ran
    return ran


def claims_in(text: str) -> list[str]:
    """The words of `text` that would say more than a comparison of tasks can show."""
    return re.findall(r"(?i)\w*(?:prove|proof|guarantee|contaminat|leak(?!y))\w*", text)


def error_of(ran: Ran) -> str:
    """The one `error:` line, without its word."""
    (line,) = error_lines(ran)
    return line.removeprefix("error: ")


def rows_of(text: str) -> list[tuple[str, str]]:
    """The rows under the verdict line, as (name, words)."""
    found = []
    for line in text.splitlines():
        match = re.match(r"^  (\S(?:.*?\S)?)  +(\S.*)$", line)
        if match:
            found.append((match.group(1), match.group(2)))
    return found


def rows_named(text: str, name: str) -> list[str]:
    return [words for row, words in rows_of(text) if row == name]


# ---------------------------------------------------------------------------
# what a settings file that does not ask gives: every command, and what it wrote
# ---------------------------------------------------------------------------

FIVE = "1,2,3,4,5"
KEPT: Mapping[str, tuple[str | None, tuple[str, ...], str, str]] = {
    "own tools": ("payments", ("--knob", "faults", "--levels", "0,1"), "faults", "faults:f1"),
    "built-in tasks": (None, ("--knob", "depth", "--levels", "1,2"), "depth", "depth:d2"),
}
"""The two settings files of the recording: their tools, `init`'s options, their dial and an arm."""

EXAMPLE_AGENT = "python -m poisson_tasks.agent_example"


def _masked(text: str, folder: Path) -> str:
    """The text without what differs from one run to the next: the folder, the environment's
    programs, the measured seconds and the package's version."""
    from importlib import metadata

    for spelling in (str(folder.resolve()), str(folder)):
        text = text.replace(spelling, "<folder>")
    for programs in (Path(sys.prefix) / "bin", Path(sys.executable).parent):
        text = text.replace(f"{programs}/", "<bin>/")
    # The whole number only: 0.6.1 is also the start of 0.6.10, a version of uv the plan names.
    version = re.escape(metadata.version("poisson-tasks"))
    text = re.sub(rf"(?<![\d.]){version}(?!\.?\d)", "<version>", text)
    text = re.sub(r'(time=")[\d.]+(")', r"\1<seconds>\2", text)
    text = re.sub(r'("seconds": )[\d.]+', r"\1<seconds>", text)
    return re.sub(r"\b[\d.]+ seconds\b", "<seconds> seconds", text)


def _files(folder: Path) -> dict[str, str]:
    """Every file under `folder` but the tool files: task files and records by their sha256, other
    files by their text, `_masked`."""
    out = {}
    for path in sorted(folder.rglob("*")):
        name = path.relative_to(folder).as_posix()
        if path.is_dir() or name.startswith("bin/") or path.suffix == ".stderr" or (
                path.suffix == ".json" and "/" not in name):
            continue
        if path.suffix == ".jsonl" or "/episodes/" in name:
            out[name] = "sha256 " + sha(_masked(path.read_text(encoding="utf-8"),
                                                folder).encode("utf-8"))
        else:
            out[name] = _masked(path.read_text(encoding="utf-8"), folder)
    return out


def commands_of(case: str, extra: bool) -> list[tuple[str, ...]]:
    """Every command of the recording that reads the settings file, in the form that asks no model
    and opens no connection; with `extra`, the two that need the `verifiers` extra."""
    own, _, dial, arm = KEPT[case]
    if extra:
        return [("run", "--dry-run", "--offline"), ("run", "--dry-run", "--offline", "--json"),
                ("export", "--to", "verifiers"),
                ("export", "--to", "verifiers", "--out", "again", "--json")]
    level = arm[-1]
    out: list[tuple[str, ...]] = [
        ("doctor", "--offline", "--show-command"),
        ("generate",), ("generate", "--force", "--json"),
        ("generate", "--arm", arm, "--tasks-per-level", "2", "--out", "one"),
        ("generate", "--arm", arm, "--strictness", "leaky", "--out", "leaky", "--json"),
        ("generate", "--knob", dial, "--levels", level, "--out", "knob"),
        ("generate", "--show", "--arm", arm),
        ("verify", "--arm", arm, "--task", "2", "--self-check"),
        ("verify", "--arm", arm, "--task", "2", "--self-check", "--json"),
        ("serve", "--arm", arm, "--task", "1", "--show-request"),
        ("test", "--agent", EXAMPLE_AGENT, "--dry-run"),
        ("test", "--agent", EXAMPLE_AGENT, "--dry-run", "--json"),
        ("test", "--agent", EXAMPLE_AGENT, "--junit", "junit.xml"),
        ("test", "--agent", EXAMPLE_AGENT, "--arm", arm, "--json"),
    ]
    return out


def said(done: subprocess.CompletedProcess[str], folder: Path) -> dict[str, Any]:
    """The exit code and the two streams, without the note a checkout prints of itself."""
    err = "".join(line for line in done.stderr.splitlines(keepends=True)
                  if not line.startswith("note: the package at "))
    return {"code": done.returncode, "out": _masked(done.stdout, folder).splitlines(),
            "err": _masked(err, folder).splitlines()}


def transcript(folder: Path, commands: Sequence[Sequence[str]]) -> dict[str, Any]:
    """What each command printed, in `folder`, whose `tasks.toml` it reads, and every file there
    after the last one."""
    path = pb.python_first(folder / "bin")
    held: dict[str, Any] = {" ".join(argv): said(pb.command(argv, folder, PATH=path), folder)
                            for argv in commands}
    held["config row"] = pb.config_row(pb.command(["doctor", "--offline"], folder))
    held["files"] = _files(folder)
    return held


def kept_folder(case: str, folder: Path) -> dict[str, Any]:
    """`folder` with the settings file of `case` as `init` writes it, and what `init` said."""
    tools, flags, _, _ = KEPT[case]
    put_tools(folder)
    done = pb.command(["init", "--yes", *pb.OFFLINE, "--recipe", "custom", *flags, "--seeds", FIVE,
                       *FLAGS[tools]], folder)
    return said(done, folder)


def kept_facts(case: str, folder: Path, extra: bool) -> dict[str, Any]:
    held = {"init": kept_folder(case, folder), **pb.plan_facts(folder / "tasks.toml")}
    held.update(transcript(folder, commands_of(case, extra)))
    return held


# ---------------------------------------------------------------------------
# the recording
# ---------------------------------------------------------------------------


def train_ids() -> dict[str, list[str]]:
    """The ids of the twelve built-in dials' tasks on the train split, from arms made in Python."""
    from poisson_tasks import tasks
    from poisson_tasks.knobs import ArmSpec, arm_id

    out = {}
    for dial, levels in pb.BUILT_IN_DIALS.items():
        for level in levels:
            spec = ArmSpec(knob=dial, level=level, control=None, strictness="strict",
                           split="train", generator_version="4")
            out[str(arm_id(spec))] = [tasks.generate(spec, seed).task_id
                                      for seed in pb.BUILT_IN_SEEDS]
    return out


def card_pages() -> dict[str, dict[str, str]]:
    """The sha256 of the page this install writes for each card in `calibration/`, rebuilt from the
    card's records: as a run's page, and with its claims, as a published one.  Every one of those
    cards was measured on test tasks."""
    from poisson_tasks import calibration
    from tests.fd4_support import shipped_folders
    from tests.helpers import rebuild_committed_card

    out = {}
    for folder in shipped_folders():
        artifact, _ = rebuild_committed_card(folder)
        out[folder.name] = {
            name: sha(calibration.render_document(artifact, claims=claims).encode("utf-8"))
            for name, claims in (("published", False), ("a run's", True))}
    return out


def recorded(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _write(name: str, value: Any) -> None:
    (FIXTURES / name).write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n",
                                 encoding="utf-8")


def _main(argv: Sequence[str]) -> int:
    if list(argv) != ["record"]:
        sys.stderr.write("python -m tests.ts_support record\n")
        return 2
    _write("train-ids.json", train_ids())
    _write("card-pages.json", card_pages())
    with tempfile.TemporaryDirectory() as made, ThreadPoolExecutor(4) as pool:
        facts = {(case, extra): pool.submit(kept_facts, case, Path(made) / f"{index}{extra}", extra)
                 for index, case in enumerate(KEPT) for extra in (False, True)}
        for name, extra in (("kept.json", False), ("kept-with-verifiers.json", True)):
            _write(name, {case: facts[case, extra].result() for case in KEPT})
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
