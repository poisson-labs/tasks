"""LR.8 to LR.12: the plain install runs every command that makes, checks and reads tasks as 0.4.2
did, refuses the ones that need the `verifiers` extra before anything is spent, and `doctor` says
which the install is.

The invariants.
- **LR.8** on the plain install, `import poisson_tasks`, `import poisson_tasks.cli` and each command
  that needs no model (the "left column": every `--help`, `--version`, `init` with each kind of
  tools, `generate`, `verify` without a traces row, `card --published`, `card --check`,
  `card --page`, `doctor`, the guided session's first screen and `quit`) leave `verifiers` out of
  `sys.modules`, with an import blocker that raises on `verifiers` and records every attempt.
- **LR.9** each left-column command prints the same standard output, standard error and exit code,
  and writes the same files byte for byte, in the plain lane as in the extra's lane (but
  `--version`'s parenthetical, LR.21); and `export.ExportTaskData`'s JSON equals the plain task
  line's for every task of every published arm, on the cards' seeds, and of an own-tools set.
  Retrofitted for verifiers 0.5.2, whose task data has fields the line does not: the line keeps
  every key it had, each side reads the other's and says what its own maker says, and the task
  rebuilt from either is the task.
- **LR.10** `generate`'s files are 0.4.2's byte for byte and every task id is 0.4.2's: the files of
  four plans equal the digests 0.4.2 wrote; both generator hashes are unmoved; the digest gate's
  438 tests are collected in this lane and none is on the plain lane's list.  Retrofitted on main
  for generator 4, which moves every task id on purpose: the digests are those main wrote before
  0.4.3 was merged into it (`generate-g4.json`, made the way `generate-0.4.2.json` was), and the
  hashes main's, so the test holds that the merge moved no task.
- **LR.11** without the extra, `run` (every form), `export --to verifiers`, a card built from a
  run's traces, `verify --transcript` of a verifiers traces row, the guided session's run and
  export steps, `python -m poisson_tasks.calibration_run` and the knob probe each exit 1 before
  any key is read, folder made or model called: `error: <command> needs verifiers, which this
  install does not have` then `next: pip install "poisson-tasks[verifiers]"`; with `--json` the
  verb's document with verdict `refused`; the session stays open.
- **LR.12** `doctor` on the plain install: its `harness` row says the extra is not installed and
  gives the install line; with a settings file `run` would read it ends `not ready`, exit 4;
  `doctor --offline` opens no connection.

Shapes decided here
-------------------

**1. The left column's commands are `LEFT` below**, each with the folder it runs in: `bare` (an
empty folder), `plan` (a `tasks.toml` on the built-in tasks against a loopback endpoint that
answers nothing), `own` (a `tasks.toml` on the Petstore file), `card` (0.4.2's run folder and the
card 0.4.2 built from it, `tests/fixtures/lr/run-0.4.2/`, under `runs/`).

**2. Two lanes are compared through files.**  Each lane writes what each command did (exit code,
both streams and every file under the folder, with the test's own folders written as `<home>`,
`<work>` and `<tmp>`) to a folder named by the source tree's digest, under
`POISSON_TASKS_LANES` when it is set and the system's temporary folder otherwise; the second lane
to run a command compares its record with every other lane's.  So running lane V and then lane P
on one tree compares them; a tree that changed starts a new folder.  `doctor`'s `python`,
`package` and `harness` rows name the interpreter, the install and the extra, which differ
between the lanes by design (LR.12), and are left out of the comparison; the running Python's
version, which the guided session's first screen names too, is written `<python>`.

**3. "Before any key is read"**: `providers.key_is_set`, `providers.check_key` and
`providers.server_facts` record each call, and no file named `.env` is opened.  "No folder made":
the folder's listing is the same before and after.  "No model called": the fixture model the
settings file points at records no request.

**4. The plain task line** is `poisson_tasks.task_lines`: `_data_from_bundle(bundle)` for a
built-in bundle and `_own_data_from_bundle(bundle)` for one on your own tools, each a pydantic
model whose `model_dump_json()` is the line `generate` writes.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import (
    KEY,
    KEY_VAR,
    World,
    config,
    fixture_flags,
    invoke,
    recording_opens,
    world,
    write_config,
)
from tests.lr_support import (
    BUILT_IN_GENERATOR_HASH,
    FIXTURES,
    INSTALL_LINE,
    OWN_TOOLS_GENERATOR_HASH,
    REPO,
    SRC,
    holds_a_marker,
    lane,
    listing,
    look_problems,
    no_connections,
    plain_only,
    plant_markers,
    refusal_problems,
    verifiers_blocked,
    verifiers_installed,
)

__all__ = ["world"]

PETSTORE = REPO / "tests" / "fixtures" / "o1" / "petstore-openapi-3.0.json"
RUN_042 = FIXTURES / "run-0.4.2"
DEAD_URL = "http://127.0.0.1:9/v1"
QUIET = ["--yes", "--no-fetch", "--no-check-key"]
VERBS = ("init", "generate", "run", "card", "verify", "serve", "test", "export", "doctor")

TURNS = [{"content": "I cannot do that.", "calls": [], "finish_reason": "stop"}]
MESSAGES = [{"role": "user", "content": "hello"},
            {"role": "assistant", "content": "I cannot do that."}]

# ---------------------------------------------------------------------------
# the folders the commands run in
# ---------------------------------------------------------------------------


def prepare(world: World, kind: str, base_url: str = DEAD_URL) -> None:
    work = world.work
    if kind == "plan":
        write_config(work / "tasks.toml", fixture_flags(base_url, levels="1,3", tasks_per_level=2,
                                                        concurrency=1))
    elif kind == "own":
        shutil.copy(PETSTORE, work / "petstore.json")
        made = config().config_from_init_args(
            ["--own-file", "petstore.json", "--recipe", "error-recovery", "--tasks-per-level", "2",
             "--model", "fixture-reference", "--base-url", base_url, "--api-key-env", KEY_VAR,
             "--price", "0.10,0.01,0.50", "--price-read-on", "2026-11-15", "--spend-cap", "1"])
        (work / "tasks.toml").write_text(config().dump_config(made), encoding="utf-8")
    elif kind == "card":
        shutil.copytree(RUN_042, work / "runs" / "custom-fixture-reference")
    elif kind == "petstore":
        shutil.copy(PETSTORE, work / "petstore.json")
    elif kind == "tasks":
        work.joinpath("tasks").mkdir()
    elif kind == "transcripts":
        (work / "turns.json").write_text(json.dumps(TURNS), encoding="utf-8")
        (work / "messages.json").write_text(json.dumps(MESSAGES), encoding="utf-8")
    elif kind != "bare":
        raise AssertionError(kind)


LEFT: dict[str, tuple[tuple[str, ...], list[str]]] = {
    "help": (("bare",), ["--help"]),
    **{f"help-{verb}": (("bare",), [verb, "--help"]) for verb in VERBS},
    "init": (("bare",), ["init", *QUIET]),
    "init-anthropic": (("bare",), ["init", *QUIET, "--provider", "anthropic", "--model",
                                   "claude-haiku-5-5"]),
    "init-own": (("petstore",), ["init", *QUIET, "--own-file", "petstore.json", "--recipe",
                                 "error-recovery"]),
    "generate": (("plan",), ["generate"]),
    "generate-print": (("bare",), ["generate", "--print", "--arm", "depth:d1",
                                   "--tasks-per-level", "2"]),
    "generate-show": (("bare",), ["generate", "--show", "--arm", "depth:d3", "--task", "2"]),
    "generate-own": (("own",), ["generate"]),
    "verify-arm": (("bare",), ["verify", "--arm", "depth:d3", "--task", "1", "--self-check"]),
    "verify-plan": (("plan",), ["verify", "--arm", "depth:d1", "--task", "2"]),
    "verify-tasks": (("bare",), ["verify", "--tasks", "depth-d1.jsonl", "--task", "2",
                                 "--self-check"]),
    "verify-turns": (("transcripts",), ["verify", "--arm", "depth:d3", "--task", "1",
                                        "--transcript", "turns.json"]),
    "verify-messages": (("transcripts",), ["verify", "--arm", "depth:d1", "--task", "1",
                                           "--transcript", "messages.json"]),
    "card-published": (("bare",), ["card", "--published"]),
    "card-check": (("card",), ["card", "--check", "runs/custom-fixture-reference/card"]),
    "card-page": (("bare",), ["card", "--page", "--out", "page.md"]),
    "doctor": (("bare",), ["doctor"]),
    "doctor-offline-own": (("own",), ["doctor", "--offline", "--json"]),
}
"""The left column: each command with the folders it needs.  `verify-tasks` reads a file
`generate` wrote (`before`)."""

LEFT_IN_V_AND_P = [name for name in LEFT if name != "doctor-offline-own"]
"""The commands LR.9 compares: `doctor` with a settings file `run` would read ends `not ready` on
the plain install (LR.12), so it is in LR.8's list and not compared."""


def before(name: str, world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """What a command needs made first, by another command."""
    if name == "verify-tasks":
        made = invoke(["generate", "--arm", "depth:d1", "--tasks-per-level", "3", "--out", "."],
                      prog="poisson-tasks", monkeypatch=monkeypatch)
        assert made.code == 0, made


def run_left(name: str, world: World, monkeypatch: pytest.MonkeyPatch) -> Any:
    kinds, argv = LEFT[name]
    for kind in kinds:
        prepare(world, kind)
    before(name, world, monkeypatch)
    return invoke(argv, prog="poisson-tasks", monkeypatch=monkeypatch, check=False)


def session_first_screen(world: World, monkeypatch: pytest.MonkeyPatch, kind: str) -> Any:
    from tests.fd9_support import Keys, in_session

    prepare(world, kind)
    return in_session(Keys(["quit"]), monkeypatch)


# ---------------------------------------------------------------------------
# LR.8
# ---------------------------------------------------------------------------


@plain_only
def test_lr_8_the_package_and_its_command_import_no_verifiers_in_a_fresh_interpreter(
    tmp_path: Path,
) -> None:
    log = tmp_path / "attempts.log"
    from tests.lr_support import blocker_source

    code = blocker_source(log) + (
        "import poisson_tasks, poisson_tasks.cli, sys\n"
        "assert not [m for m in sys.modules if m == 'verifiers' or m.startswith('verifiers.')]\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          timeout=120, check=False, cwd=tmp_path)
    assert done.returncode == 0, done.stderr
    assert not log.exists(), log.read_text()


@plain_only
@pytest.mark.parametrize("name", list(LEFT))
def test_lr_8_a_left_column_command_imports_no_verifiers(
    name: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    with verifiers_blocked() as blocker:
        ran = run_left(name, world, monkeypatch)
    assert blocker.attempts == [], (blocker.attempts, str(ran))
    assert not [m for m in sys.modules if m == "verifiers" or m.startswith("verifiers.")]
    assert "needs verifiers" not in ran.err, ran


@plain_only
@pytest.mark.parametrize("kind", ["bare", "plan", "own"])
def test_lr_8_the_guided_sessions_first_screen_and_quit_import_no_verifiers(
    kind: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    with verifiers_blocked() as blocker:
        session = session_first_screen(world, monkeypatch, kind)
    assert session.code == 0, session
    assert blocker.attempts == [], blocker.attempts


# ---------------------------------------------------------------------------
# LR.9
# ---------------------------------------------------------------------------


def _tree_digest() -> str:
    digest = hashlib.sha256()
    for path in sorted([*SRC.rglob("*.py"), *(REPO / "tests").glob("test_lr_*.py"),
                        *(REPO / "tests").glob("lr_*.py")]):
        digest.update(str(path.relative_to(REPO)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


LANES = Path(os.environ.get("POISSON_TASKS_LANES")
             or Path(tempfile.gettempdir()) / "poisson-tasks-lanes") / _tree_digest()
"""Where the lanes' records of one source tree are kept (shape 2); fixed when the module is
imported, before any test sets its own temporary folder."""

ENVIRONMENT_ROWS = ("python", "package", "harness")


def normalised(text: str, world: World) -> str:
    for path, token in ((world.tmp, "<tmp>"), (world.work, "<work>"), (world.home, "<home>"),
                        (Path(sys.prefix), "<prefix>")):
        text = text.replace(str(path), token)
        text = text.replace(str(Path(path).resolve()), token)
    text = text.replace(platform.python_version(), "<python>")
    lines = []
    for line in text.splitlines():
        if any(line.strip().startswith(row + " ") for row in ENVIRONMENT_ROWS):
            line = line.split(line.strip().split()[0], 1)[0] + line.strip().split()[0] + " <lane>"
        lines.append(line)
    return "\n".join(lines)


def record_of(ran: Any, world: World) -> dict[str, Any]:
    files = {path: digest for path, digest in listing(world.work).items()}
    return {"code": ran.code, "out": normalised(ran.out, world),
            "err": normalised(ran.err, world), "files": files}


def compare_lanes(name: str, record: dict[str, Any]) -> list[str]:
    """Write this lane's record of `name` and compare it with every other lane's; returns the
    lanes it was compared with."""
    mine = LANES / lane()
    mine.mkdir(parents=True, exist_ok=True)
    (mine / f"{name}.json").write_text(json.dumps(record, indent=1, sort_keys=True),
                                       encoding="utf-8")
    compared = []
    for other in sorted(LANES.iterdir()):
        if other == mine or not (other / f"{name}.json").is_file():
            continue
        theirs = json.loads((other / f"{name}.json").read_text(encoding="utf-8"))
        for key in ("code", "out", "err", "files"):
            assert record[key] == theirs[key], (
                f"{name}: {key} differs between {mine.name} and {other.name}\n"
                f"--- {mine.name}\n{record[key]}\n--- {other.name}\n{theirs[key]}")
        compared.append(other.name)
    return compared


@pytest.mark.parametrize("name", LEFT_IN_V_AND_P)
def test_lr_9_a_left_column_command_does_the_same_on_both_installs(
    name: str, world: World, monkeypatch: pytest.MonkeyPatch,
    record_property: Callable[[str, object], None],
) -> None:
    ran = run_left(name, world, monkeypatch)
    assert "needs verifiers" not in ran.err, ran
    record_property("compared_with", compare_lanes(name, record_of(ran, world)))


@pytest.mark.parametrize("kind", ["bare", "plan", "own"])
def test_lr_9_the_guided_sessions_first_screen_is_the_same_on_both_installs(
    kind: str, world: World, monkeypatch: pytest.MonkeyPatch,
    record_property: Callable[[str, object], None],
) -> None:
    session = session_first_screen(world, monkeypatch, kind)
    record = {"code": session.code, "out": normalised(session.out, world),
              "err": normalised(session.err, world), "files": listing(world.work)}
    record_property("compared_with", compare_lanes(f"session-{kind}", record))


def dumped(value: Any) -> Any:
    """A default as JSON: a model's default is compared by what it writes, not by its class."""
    from pydantic import BaseModel

    return value.model_dump(mode="json") if isinstance(value, BaseModel) else value


THE_LINES_OWN = ["network_allow", "network_block"]
"""What a task line has under names of its own: verifiers 0.5.2 holds the two in one, `network`."""


def shared_fields(line: Any, export: Any) -> list[str]:
    """The fields of a task line's model, less `THE_LINES_OWN`: every one is a field of the
    export's task data too, in the same order."""
    ours = [field for field in line.model_fields if field not in THE_LINES_OWN]
    assert [field for field in line.model_fields if field in THE_LINES_OWN] == THE_LINES_OWN
    assert [field for field in export.model_fields if field in ours] == ours
    return ours


def without_namespace(prompt: Any) -> Any:
    """The prompt less the `namespace` verifiers 0.5.2 writes on each tool call, always null here:
    the line's tool calls have none."""
    if not isinstance(prompt, list):
        return prompt
    kept = json.loads(json.dumps(prompt))
    for call in (call for message in kept for call in message.get("tool_calls") or []):
        assert call.pop("namespace") is None
    return kept


def each_reads_the_others(line: Any, text: str, theirs: Any) -> Any:
    """A task's line `text` and the export's data of the same task hold the same values, and each
    side's model reads the other's text and writes what its own maker writes.  Gives the export's
    data as read from the line."""
    mine, other = json.loads(text), json.loads(theirs.model_dump_json())
    other["prompt"] = without_namespace(other["prompt"])
    assert {key: mine[key] for key in mine if key not in THE_LINES_OWN} == {
        key: other[key] for key in other if key in mine}
    read = type(theirs).model_validate_json(text)
    assert read.model_dump_json() == theirs.model_dump_json()
    assert line.model_validate_json(theirs.model_dump_json()).model_dump_json() == text
    return read


def test_lr_9_the_plain_task_line_and_the_export_read_each_other_for_every_published_task() -> None:
    import verifiers.v1 as vf

    from poisson_tasks import calibration, export, task_lines, tasks

    assert issubclass(export.ExportTaskData, vf.TaskData)
    first = task_lines._data_from_bundle(tasks.generate(calibration.arm_specs()[0],
                                                        calibration.seed_list()[0]))
    for field in shared_fields(type(first), export.ExportTaskData):
        info, plain = export.ExportTaskData.model_fields[field], type(first).model_fields[field]
        assert dumped(plain.get_default(call_default_factory=True)) == dumped(
            info.get_default(call_default_factory=True)), field
    for spec in calibration.arm_specs():
        for seed in calibration.seed_list():
            bundle = tasks.generate(spec, seed)
            theirs = export.task_from_bundle(bundle).data
            assert isinstance(theirs, export.ExportTaskData)
            line = task_lines._data_from_bundle(bundle).model_dump_json()
            assert type(first).model_validate_json(line).model_dump_json() == line
            read = each_reads_the_others(type(first), line, theirs)
            assert export.bundle_from_data(read) == bundle, (spec, seed)
            assert export.bundle_from_data(theirs) == bundle, (spec, seed)


def test_lr_9_the_plain_own_task_line_and_the_own_export_read_each_other(tmp_path: Path) -> None:
    from poisson_tasks import runs, task_lines
    from poisson_tasks.own import export as own_export

    shutil.copy(PETSTORE, tmp_path / "petstore.json")
    made = config().config_from_init_args(["--own-file", "petstore.json", "--recipe",
                                           "error-recovery", "--tasks-per-level", "3"])
    (tmp_path / "tasks.toml").write_text(config().dump_config(made), encoding="utf-8")
    plan = config().resolve_plan(config().load_config(tmp_path / "tasks.toml"), root=tmp_path)
    count = 0
    for spec in plan.arms:
        for bundle in runs.own_bundles(plan, spec, plan.seeds):
            theirs = own_export.task_from_bundle(bundle).data
            plain = task_lines._own_data_from_bundle(bundle)
            assert shared_fields(type(plain), own_export.OwnTaskData)
            read = each_reads_the_others(type(plain), plain.model_dump_json(), theirs)
            assert own_export.bundle_from_data(read) == bundle, (spec, bundle.seed)
            assert own_export.bundle_from_data(theirs) == bundle, (spec, bundle.seed)
            count += 1
    assert count >= 6, count


# ---------------------------------------------------------------------------
# LR.10
# ---------------------------------------------------------------------------

DIGEST_GATE = (
    "tests/test_frozen_generator.py", "tests/test_k1_hash.py", "tests/test_fd4_published.py",
    "tests/test_fd4_pending_published_page.py", "tests/test_k0_published_concurrency.py",
    "tests/test_k3_kept.py", "tests/test_k4_kept.py", "tests/test_k5_kept.py",
    "tests/test_k6_kept.py", "tests/test_k7_kept.py", "tests/test_k8_kept.py",
    "tests/test_k8b_kept.py", "tests/test_f2_kept.py", "tests/test_bd_kept.py",
    "tests/test_o2b_kept.py", "tests/test_pv_canonical.py",
)
"""The sixteen files of CI's digest step: every knob's content digests, the published tasks', the
frozen files' bytes and the tool file's contract hash."""


def generated_cases() -> dict[str, Any]:
    return json.loads((FIXTURES / "generate-g4.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", sorted(generated_cases()))
def test_lr_10_generates_files_are_0_4_2s_byte_for_byte(
    case: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = generated_cases()[case]
    out = world.work / "out"
    if case.startswith("own-"):
        prepare(world, "own")
        argv = ["generate", "--out", str(out)]
    else:
        argv = [*expected["argv"], "--out", str(out)]
    ran = invoke(argv, prog="poisson-tasks", monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    got = {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
           for path in sorted(out.iterdir())}
    assert got == expected["files"]


def test_lr_10_both_generator_hashes_are_unmoved() -> None:
    from poisson_tasks.arms import arm_from_id
    from poisson_tasks.own import generator as own
    from poisson_tasks.tasks import generate

    assert generate(arm_from_id("distractor:r0@k16"), 404).generator_hash == (
        BUILT_IN_GENERATOR_HASH)
    assert own.generator_hash() == OWN_TOOLS_GENERATOR_HASH


def test_lr_10_the_digest_gate_runs_in_this_lane(tmp_path: Path) -> None:
    from tests.lr_lanes import entry_for, read_list

    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--collect-only",
         "--basetemp", str(tmp_path / "bt"), *DIGEST_GATE],
        cwd=REPO, capture_output=True, text=True, timeout=900, check=False,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    ids = [line for line in done.stdout.splitlines() if "::" in line]
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    assert len(ids) == 438, len(ids)
    if not verifiers_installed():
        entries = read_list()
        listed = [nodeid for nodeid in ids if entry_for(nodeid, entries) is not None]
        allowed = {"tests/test_frozen_generator.py::test_the_generator_is_the_frozen_one_and_the_driver_expects_it"}
        assert set(listed) <= allowed, listed


# ---------------------------------------------------------------------------
# LR.11
# ---------------------------------------------------------------------------


class KeyReads:
    """`providers`' key readers, each recording its calls; with `inside`, only the calls made
    while a verb runs (the guided session reads whether the key's variable is set to draw its
    own screen, before and after a step)."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, inside: Any = None) -> None:
        from poisson_tasks import providers

        self.calls: list[str] = []
        for name in ("key_is_set", "check_key", "server_facts"):
            original = getattr(providers, name)

            def recorded(*args: Any, _name: str = name, _original: Any = original,
                         **kwargs: Any) -> Any:
                if inside is None or inside.running:
                    self.calls.append(_name)
                return _original(*args, **kwargs)

            monkeypatch.setattr(providers, name, recorded)


class VerbsRunning:
    """`cli._VERBS` wrapped: `running` is true while a verb's function runs."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from poisson_tasks import cli

        self.running = False
        real = cli._VERBS
        outer = self

        class Wrapped:
            def __getitem__(self, name: str) -> Any:
                verb = real[name]

                def run(ctx: Any) -> Any:
                    outer.running = True
                    try:
                        return verb(ctx)
                    finally:
                        outer.running = False

                return run

        monkeypatch.setattr(cli, "_VERBS", Wrapped())


@pytest.fixture
def served() -> Any:
    from tests.fixtures.model_server import FixtureModel

    model = FixtureModel(slow_seconds=1.0)
    model.start()
    try:
        yield model
    finally:
        model.close()


def refusal_world(world: World, monkeypatch: pytest.MonkeyPatch, base_url: str,
                  kind: str = "plan") -> None:
    prepare(world, kind, base_url)
    if kind == "plan":
        shutil.copytree(RUN_042, world.work / "runs" / "custom-fixture-reference")
    plant_markers(monkeypatch)
    monkeypatch.setenv(KEY_VAR, KEY)
    (world.work / ".env").write_text("OPENAI_API_KEY=sk-proj-LRMRKENVFILEENVFILEENVFILE\n",
                                     encoding="utf-8")


REFUSED: dict[str, tuple[str, list[str]]] = {
    "run": ("run", ["run"]),
    "run-yes": ("run", ["run", "--yes"]),
    "run-dry-run": ("run", ["run", "--dry-run"]),
    "run-dry-run-offline": ("run", ["run", "--dry-run", "--offline"]),
    "run-again": ("run", ["run", "--again", "--yes"]),
    "run-named": ("run", ["run", "--run", "runs/custom-fixture-reference", "--yes"]),
    "export": ("export", ["export", "--to", "verifiers"]),
    "export-out": ("export", ["export", "--to", "verifiers", "--out", "elsewhere"]),
    "card": ("card", ["card"]),
    "card-run": ("card", ["card", "runs/custom-fixture-reference", "--force"]),
    "card-compare": ("card", ["card", "runs/custom-fixture-reference", "--compare",
                              "published"]),
    "card-page-run": ("card", ["card", "--page", "runs/custom-fixture-reference", "--out",
                               "page.md"]),
    "verify-traces-row": ("verify", ["verify", "--arm", "depth:d1", "--task", "1",
                                     "--transcript", "row.json"]),
}


def traces_row(world: World) -> None:
    line = (RUN_042 / "depth-d1" / "traces.jsonl").read_text(encoding="utf-8").splitlines()[0]
    (world.work / "row.json").write_text(line, encoding="utf-8")


@plain_only
@pytest.mark.parametrize("name", list(REFUSED))
def test_lr_11_a_command_that_needs_the_extra_refuses_before_anything_happens(
    name: str, world: World, monkeypatch: pytest.MonkeyPatch, served: Any
) -> None:
    refusal_world(world, monkeypatch, served.base_url)
    traces_row(world)
    typed, argv = REFUSED[name]
    keys = KeyReads(monkeypatch)
    listed = listing(world.home), listing(world.work)
    with recording_opens() as opened:
        ran = invoke(argv, prog="poisson-tasks", monkeypatch=monkeypatch, check=False)
    assert refusal_problems(ran.code, ran.err, typed) == [], str(ran)
    assert look_problems(ran, typed) == [], str(ran)
    assert ran.out == "", f"the refusal comes before anything is shown\n{ran}"
    assert keys.calls == [], keys.calls
    assert not [path for path in opened if Path(path).name == ".env"], opened
    assert (listing(world.home), listing(world.work)) == listed, "a file or folder was made"
    assert served.requests == [], "the endpoint was asked something"
    assert ran.connections == [], ran.connections
    assert holds_a_marker(ran.out + ran.err) == []


@plain_only
@pytest.mark.parametrize("name", ["run-yes", "export", "card-run", "verify-traces-row"])
def test_lr_11_with_json_the_refusal_is_the_verbs_document_with_verdict_refused(
    name: str, world: World, monkeypatch: pytest.MonkeyPatch, served: Any
) -> None:
    refusal_world(world, monkeypatch, served.base_url)
    traces_row(world)
    typed, argv = REFUSED[name]
    ran = invoke([*argv, "--json"], prog="poisson-tasks", monkeypatch=monkeypatch, check=False)
    assert refusal_problems(ran.code, ran.err, typed) == [], str(ran)
    document = json.loads(ran.out)
    assert document["schema"] == f"poisson-tasks.{typed}/1", document
    assert document["verdict"] == "refused", document
    assert served.requests == []


@plain_only
def test_lr_11_an_own_tools_plan_is_refused_the_same_way(
    world: World, monkeypatch: pytest.MonkeyPatch, served: Any
) -> None:
    refusal_world(world, monkeypatch, served.base_url, kind="own")
    listed = listing(world.work)
    ran = invoke(["run", "--yes"], prog="poisson-tasks", monkeypatch=monkeypatch, check=False)
    assert refusal_problems(ran.code, ran.err, "run") == [], str(ran)
    assert listing(world.work) == listed and served.requests == []


@plain_only
@pytest.mark.parametrize(("word", "typed"), [("run", "run"), ("export", "export")])
def test_lr_11_the_sessions_run_and_export_steps_show_the_refusal_and_it_stays_open(
    word: str, typed: str, world: World, monkeypatch: pytest.MonkeyPatch, served: Any
) -> None:
    from tests.fd9_support import Keys, in_session

    refusal_world(world, monkeypatch, served.base_url)
    keys = KeyReads(monkeypatch, inside=VerbsRunning(monkeypatch))
    listed = listing(world.work)
    session = in_session(Keys([word, "quit"]), monkeypatch)
    assert session.code == 0, session
    lines = session.err.splitlines()
    at = [i for i, line in enumerate(lines) if line.startswith("error: ")]
    assert at, session
    assert refusal_problems(1, "\n".join(lines[at[0]:]), typed) == [], session
    assert session.keys.prompts >= 2, "the session did not ask for the next word"
    assert keys.calls == [] and served.requests == []
    assert listing(world.work) == listed


def module_run(argv: list[str], world: World, *, timeout: float = 120) -> Any:
    env = {name: value for name, value in os.environ.items() if name != "PYTHONPATH"}
    env.update({"HOME": str(world.home), "TMPDIR": str(world.tmp), "NO_COLOR": "1",
                "PYTHONDONTWRITEBYTECODE": "1", "OPENAI_API_KEY": KEY})
    return subprocess.run([sys.executable, "-m", *argv], cwd=world.work, env=env,
                          capture_output=True, text=True, timeout=timeout, check=False)


@plain_only
def test_lr_11_the_calibration_driver_refuses_before_it_makes_a_folder(
    world: World, served: Any
) -> None:
    argv = ["poisson_tasks.calibration_run", "phase1", "--local", "local", "--durable",
            "durable", "--port", str(served.port)]
    done = module_run(argv, world)
    assert refusal_problems(done.returncode, done.stderr,
                            "python -m poisson_tasks.calibration_run") == [], done.stderr
    assert not (world.work / "local").exists() and not (world.work / "durable").exists()
    assert served.requests == []


@plain_only
def test_lr_11_the_knob_probe_refuses_before_it_reads_the_key_or_makes_a_folder(
    world: World, served: Any
) -> None:
    env_file = world.work / "probe.env"
    env_file.write_text("MODEL_API_KEY=sk-LRMRKPROBEPROBEPROBEPROBE\n", encoding="utf-8")
    env_file.chmod(0)
    try:
        argv = ["poisson_tasks.knob_probe", "run", "--folder", "probe", "--cap", "1",
                "--env-file", str(env_file), "--base-url", served.base_url]
        done = module_run(argv, world)
    finally:
        env_file.chmod(0o600)
    assert refusal_problems(done.returncode, done.stderr,
                            "python -m poisson_tasks.knob_probe") == [], done.stderr
    assert not (world.work / "probe").exists()
    assert served.requests == []


# ---------------------------------------------------------------------------
# LR.12
# ---------------------------------------------------------------------------


def harness_row(ran: Any) -> dict[str, Any]:
    document = json.loads(ran.out)
    row: dict[str, Any] = document["checks"]["harness"]
    return row


@plain_only
def test_lr_12_doctors_harness_row_says_the_extra_is_not_installed(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = invoke(["doctor", "--json"], prog="poisson-tasks", monkeypatch=monkeypatch, check=False)
    row = harness_row(ran)
    assert "not installed" in row["text"] and INSTALL_LINE in row["text"], row
    plain = invoke(["doctor"], prog="poisson-tasks", monkeypatch=monkeypatch, check=False)
    assert INSTALL_LINE in " ".join(plain.out.split()), plain


@plain_only
def test_lr_12_with_a_settings_file_doctor_is_not_ready_and_exits_4(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    prepare(world, "plan")
    monkeypatch.setenv(KEY_VAR, KEY)
    ran = invoke(["doctor", "--offline", "--json"], prog="poisson-tasks", monkeypatch=monkeypatch,
                 check=False)
    assert ran.code == 4, ran
    document = json.loads(ran.out)
    assert document["verdict"] == "not ready", document
    row = harness_row(ran)
    assert row["status"] == "bad" and INSTALL_LINE in row["text"], row
    plain = invoke(["doctor", "--offline"], prog="poisson-tasks", monkeypatch=monkeypatch,
                   check=False)
    assert plain.code == 4 and plain.word == "not ready", plain
    assert "harness" in plain.lines[0], plain


@plain_only
@pytest.mark.parametrize("kind", ["bare", "plan", "own"])
def test_lr_12_doctor_offline_opens_no_connection(
    kind: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    prepare(world, kind)
    monkeypatch.setenv(KEY_VAR, KEY)
    with no_connections(monkeypatch) as tried:
        ran = invoke(["doctor", "--offline"], prog="poisson-tasks", monkeypatch=monkeypatch,
                     check=False)
    assert tried == [], tried
    assert ran.code in (0, 4), ran


def test_lr_12_with_the_extra_the_harness_row_is_0_4_2s(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    importlib.import_module("verifiers")
    ran = invoke(["doctor", "--json"], prog="poisson-tasks", monkeypatch=monkeypatch, check=False)
    row = harness_row(ran)
    assert row["status"] == "ok" and "not installed" not in row["text"], row
