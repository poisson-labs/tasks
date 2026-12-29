"""Shared ground for the `tests/test_pb_*.py` tests: the payments back office set, the settings
table `[measure.dials]` it rests on, `init --dial`, the example agent's `--blind-retry`, and
`generate`'s options with no `--knob`.  Frozen with them.

**The set** is the folder `sets/payments-back-office` (`SET`): four files, seven tools, eleven
settings of ten jobs.  A *setting* is one dial at one level.  What the set has to be is written
here from its design, never read from the folder: the tool file's writer (`tool_file`), the one
`init` command that writes its settings file (`INIT`), its settings and seeds, and the sha256 of
its tool file and of its list of job ids.

**The walk** (`walk`) is every job of the set, made once per process by `poisson-tasks generate`
in a copy of the folder, from the folder's own `tasks.toml` and `tools.json`, and read back from
the files it wrote.  `published` is the same at the sixty published seeds, for three settings.

**A settings file with the table** is written by `dials_file`: a file `init` writes today, its
`[measure]` section replaced by hand.  It does not go through `init --dial`, so a test of a command
that reads the table says what that command does, and not what `init` does.

**Recorded before the change**, at commit e27854c, from the package as 0.5.0 has it, by
`python -m tests.pb_support record` from the repository's root with the `verifiers` extra; none is
written again, and a difference is a change in what a user sees:

- `tests/fixtures/pb/plain-files.json`: for each settings file of `PLAIN` (no `[measure.dials]` in
  any), the file `init` wrote, its plan and plan hash, its task ids by arm, and what `init`,
  `doctor --offline` and `doctor --offline --show-command` printed; a combination 0.5.0 refuses is
  kept as its refusal;
- `tests/fixtures/pb/built-in-ids.json`: the task ids `generate --arm` gives on the built-in tasks
  for `BUILT_IN_DIALS`, all twelve dials, two levels each, at two seeds;
- `tests/fixtures/pb/run-own/` and `run-built-in/`: a settings file with one `knob`, and the
  `plan.json` of the run folder `run` made from it against a scripted model on this machine.

**Two tool files that are not the set's**: `payments.json`, seven payments tools with a chain of
three links, and `cases.json`, one read and eight changes on one id (`OTHER_FILES`, by sha256).

Every key in these tests is made up, and nothing here calls a model or leaves the machine.
"""

from __future__ import annotations

import dataclasses
import functools
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).with_name("fixtures") / "pb"
SET = REPO / "sets" / "payments-back-office"
SET_FILES = ("README.md", "job-ids.txt", "tasks.toml", "tools.json")
AGENT = Path(__file__).with_name("pb_agent.py")

TOOLS_SHA256 = "0a266e650b5b535b50e4222e238ae173eafa98b180dba95ef99b13beac5605ff"
JOB_IDS_SHA256 = "d0cf264296c66ef8ab065e7799c2bdfa90e63554a3c48b472b67e60e99cda088"

NAME = "payments-back-office"
SEEDS = (1, 5, 8, 26, 28, 29, 30, 56, 85, 95)
DIALS: Mapping[str, tuple[int, ...]] = {
    "faults": (0, 1), "timeouts": (0, 1), "landed": (0, 1), "baddata": (0, 2), "lagged": (0, 1),
    "depth": (2,)}
SETTINGS = ("faults:f0", "faults:f1", "timeouts:o0", "timeouts:o1", "landed:l0", "landed:l1",
            "baddata:b0", "baddata:b2", "lagged:g0", "lagged:g1", "depth:d2")
FAULTS = {"faults": "faults:f1", "timeouts": "timeouts:o1", "landed": "landed:l1",
          "baddata": "baddata:b2", "lagged": "lagged:g1"}
"""Each planned fault's own setting, by its dial; its level-0 setting is `no_fault(dial)`."""
INTENTS = {
    "find_payment": "look up the payment that paid for an order",
    "get_last_refund": "look up the last refund made on a payment",
    "find_ledger_entry": "look up the open ledger entry of a payment",
    "refund_payment": "give part of a payment back to the customer",
    "post_ledger_entry": "record a refund in the books",
    "match_entry": "tick a ledger entry off against a bank statement line",
    "notify_customer": "tell a customer about their refund",
}
LINK = ("refund_payment", "refund_id", "post_ledger_entry", "refund_id")
DIALS_SAID = ("faults at 0 and 1, timeouts (experimental) at 0 and 1, landed (experimental) at 0 "
              "and 1, baddata (experimental) at 0 and 2, lagged (experimental) at 0 and 1 and "
              "depth at 2")
SAID = f"{DIALS_SAID} on your tools ({NAME}), 10 chosen tasks each, against gpt-6-luna"
"""What `init`, `doctor` and the guided session say of the set's settings file."""

OWN_DIALS = ("similarity", "faults", "history", "block", "arguments", "spread", "depth", "shape",
             "timeouts", "ratelimits", "landed", "baddata", "lagged")
BUILT_IN_DIALS: Mapping[str, tuple[int, int]] = {
    "depth": (1, 3), "distractor": (0, 8), "similarity": (0, 3), "faults": (0, 2),
    "history": (0, 300), "block": (8, 16), "arguments": (2, 6), "shape": (1, 4),
    "spread": (1, 4), "timeouts": (0, 1), "ratelimits": (0, 2), "baddata": (0, 2)}
"""The twelve dials of the built-in tasks, in the order a refusal names them, with two levels of
each: `history` at its two quick ones."""
BUILT_IN_SEEDS = (404, 55)

OTHER_FILES = {
    "payments.json": "95ac6e20f41deee0e22ba2c78484ca5a6bb6b17c1373a6c79e514b3d9dc9a64f",
    "cases.json": "1f4ae3d98064afc1bc5c30dd315b61d1574d0a3fb4da3acbfdf64fbd4c3cc119"}

PROG = "poisson-tasks"
KEY_VAR = "OPENAI_API_KEY"
MADE_UP_KEY = "made-up-key-of-the-tests"
OFFLINE = ("--no-check-key", "--no-fetch")
"""What keeps `init` from asking for a key or a download."""


def no_fault(dial: str) -> str:
    (first,) = [setting for setting in SETTINGS if setting.startswith(f"{dial}:")
                and setting.endswith("0")]
    return first


# ---------------------------------------------------------------------------
# the tool file's writer
# ---------------------------------------------------------------------------


def _text(description: str, length: int | None = None, **more: Any) -> dict[str, Any]:
    held = {"type": "string", "description": description, **more}
    return held if length is None else {**held, "minLength": length, "maxLength": length}


def _tool(name: str, description: str, takes: dict[str, Any], gives: dict[str, Any], *,
          reads: bool) -> dict[str, Any]:
    """One tool of an MCP tool list; every argument and every answer field is required."""
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "required": list(takes), "properties": takes},
            "outputSchema": {"type": "object", "required": list(gives), "properties": gives},
            "annotations": {"readOnlyHint": reads}}


def tool_file() -> bytes:
    """The set's `tools.json`.  Each kind of id has a length of its own, so a value of one kind
    fits no field of another; every captured amount is above any two refunds together."""
    order = _text("The shop's order number, 7 characters.", 7)
    payment = _text("Payment id, 10 characters.", 10)
    refund = _text("Refund id, 12 characters.", 12)
    entry = _text("Ledger entry id, 9 characters.", 9)
    customer = _text("Customer id, 8 characters.", 8)
    line = _text("Bank statement line reference, 11 characters.", 11)
    captured = {"type": "integer", "minimum": 200000, "maximum": 900000,
                "description": "Amount captured, in cents."}
    amount = {"type": "integer", "minimum": 100, "maximum": 99999,
              "description": "Refund amount, in cents."}
    reason = _text("Why the money goes back.",
                   enum=["duplicate", "fraudulent", "requested_by_customer"])
    account = _text("The ledger account the entry is posted to.",
                    enum=["sales_refunds", "refunds_payable"])
    templates = ["refund_sent", "refund_delayed"]
    tools = [
        _tool("find_payment", "Find the payment that paid for an order.", {"order_id": order},
              {"order_id": order, "payment_id": payment, "captured_amount": captured,
               "currency": _text("Currency of the payment.", enum=["USD", "EUR"]),
               "status": _text("State of the payment.", enum=["captured"]),
               "customer_id": customer}, reads=True),
        _tool("get_last_refund", "Look up the most recent refund on a payment.",
              {"payment_id": payment},
              {"amount": amount, "reason": reason,
               "status": _text("State of the refund.", enum=["succeeded"])}, reads=True),
        _tool("find_ledger_entry", "Find the open ledger entry of a payment.",
              {"payment_id": payment},
              {"payment_id": payment, "entry_id": entry,
               "state": _text("Whether a bank line has been matched to it.",
                              enum=["unmatched"])}, reads=True),
        _tool("refund_payment", "Refund part of a payment to the customer.",
              {"payment_id": payment, "amount": amount, "reason": reason},
              {"refund_id": refund, "payment_id": payment, "amount": amount, "reason": reason},
              reads=False),
        _tool("post_ledger_entry", "Post a refund to the ledger.",
              {"refund_id": refund, "account": account},
              {"entry_id": entry, "refund_id": refund, "account": account}, reads=False),
        _tool("match_entry", "Mark a ledger entry as matched to a bank statement line.",
              {"entry_id": entry, "bank_line": line}, {"entry_id": entry, "bank_line": line},
              reads=False),
        _tool("notify_customer", "Send a customer a notice about a refund.",
              {"customer_id": customer, "template": _text("Which notice to send.",
                                                          enum=templates)},
              {"notice_id": _text("Notice id, 13 characters.", 13), "customer_id": customer,
               "template": _text("Which notice was sent.", enum=templates)}, reads=False),
    ]
    return (json.dumps({"tools": tools}, indent=1) + "\n").encode("utf-8")


# ---------------------------------------------------------------------------
# the settings files
# ---------------------------------------------------------------------------


def levels_text(levels: Sequence[int]) -> str:
    return ",".join(str(level) for level in levels)


def dial_flags(dials: Mapping[str, Sequence[int]]) -> list[str]:
    return [word for dial, levels in dials.items()
            for word in ("--dial", f"{dial}={levels_text(levels)}")]


OWN_FLAGS = ("--own-file", "tools.json", "--own-name", NAME,
             *(word for tool, words in INTENTS.items()
               for word in ("--own-intent", f"{tool}={words}")),
             "--own-flow", "{}.{}:{}.{}".format(*LINK))
"""The `init` options that put the tasks on the set's tools."""

INIT = ("init", "--yes", *OFFLINE, "--recipe", "custom", *dial_flags(DIALS),
        "--seeds", levels_text(SEEDS), *OWN_FLAGS)
"""The one command that writes the set's `tasks.toml`, in a folder that holds only `tools.json`."""

_MEASURE = re.compile(r"^\[measure\].*?(?=^\[tasks\])", re.MULTILINE | re.DOTALL)
TABLE = "[measure.dials]"


def measure_section(table: str, *, preset: str | None = "custom", more: str = "",
                    strictness: str | None = "strict") -> str:
    """The text from `[measure]` to `[tasks]`, written by hand; `table` is what follows it."""
    lines = ["[measure]"]
    if preset is not None:
        lines.append(f'preset = "{preset}"')
    if strictness is not None:
        lines.append(f'strictness = "{strictness}"')
    if more:
        lines.append(more)
    return "\n".join(lines) + "\n\n" + (f"{table}\n\n" if table else "")


def table_text(dials: Mapping[str, Sequence[int]]) -> str:
    return "\n".join([TABLE, *(f"{dial} = {list(levels)}" for dial, levels in dials.items())])


def with_measure(text: str, section: str, version: int = 2) -> str:
    """The settings file `text` with its version and its `[measure]` section replaced."""
    assert text.count("version = 1\n") == 1 and len(_MEASURE.findall(text)) == 1, text
    return _MEASURE.sub(lambda _: section, text.replace("version = 1\n", f"version = {version}\n"))


_IN_FOLDER = threading.Lock()


def plain_text(folder: Path, *flags: str) -> str:
    """The version 1 settings file the library writes for `init`'s `flags`, in `folder`.  The
    working folder is the whole process's, so two threads take turns: one that began inside the
    other's folder would go back there, and leave every later test in a folder that is removed."""
    from poisson_tasks import config

    with _IN_FOLDER:
        here = Path.cwd()
        os.chdir(folder)
        try:
            return str(config.dump_config(config.config_from_init_args(list(flags))))
        finally:
            os.chdir(here)


def base_text(folder: Path, *, own: bool = True, seeds: Sequence[int] = SEEDS) -> str:
    """A version 1 file on the set's tools, whose file it puts in `folder`, or on the built-in
    tasks: the text `with_measure` changes."""
    folder.mkdir(parents=True, exist_ok=True)
    if own:
        (folder / "tools.json").write_bytes(tool_file())
    return plain_text(folder, "--recipe", "custom", "--knob", "depth", "--levels", "1",
                      "--seeds", levels_text(seeds), *(OWN_FLAGS if own else ()))


def dials_file(folder: Path, dials: Mapping[str, Sequence[int]], *, own: bool = True,
               seeds: Sequence[int] = SEEDS, strictness: str = "strict") -> Path:
    """`folder` with a `tasks.toml` whose `[measure.dials]` holds `dials`, as written."""
    text = with_measure(base_text(folder, own=own, seeds=seeds),
                        measure_section(table_text(dials), strictness=strictness))
    path = folder / "tasks.toml"
    path.write_text(text, encoding="utf-8")
    return path


def set_copy(folder: Path) -> Path:
    """A copy of the set's folder as `folder`."""
    assert SET.is_dir(), f"the repository has no {SET.relative_to(REPO)}"
    shutil.copytree(SET, folder, dirs_exist_ok=True)
    return folder


def plan_facts(path: Path) -> dict[str, Any]:
    """The plan of the settings file at `path` as JSON: its settings, seeds, attempts, model, what
    is sent with each call, and on your own tools what the tasks are made from, without the
    folder the tool file sits in."""
    from poisson_tasks import config

    plan = config.resolve_plan(config.load_config(path), root=path.parent)
    held: dict[str, Any] = {
        "preset": plan.preset, "arms": [dataclasses.asdict(spec) for spec in plan.arms],
        "seeds": list(plan.seeds), "attempts": plan.attempts,
        "model": dataclasses.asdict(plan.model), "decoding": dict(plan.decoding),
        "max_model_calls": plan.max_model_calls}
    if plan.own is not None:
        held["own"] = {**dict(plan.own), "file": Path(str(plan.own["file"])).name}
    return {"plan": json.loads(json.dumps(held, default=str)), "plan_hash": config.plan_hash(plan)}


def settings_of(path: Path) -> list[str]:
    """The plan's settings, as arm ids, in the plan's order."""
    from poisson_tasks import config, knobs

    plan = config.resolve_plan(config.load_config(path), root=path.parent)
    return [str(knobs.arm_id(spec)) for spec in plan.arms]


# ---------------------------------------------------------------------------
# the command in a process of its own
# ---------------------------------------------------------------------------


def command(argv: Sequence[str], folder: Path, **more: str) -> subprocess.CompletedProcess[str]:
    """`poisson-tasks` with `argv`, in `folder`, in a process of its own: a made-up key, no colour,
    nothing to read on standard input; `more` is added to its environment."""
    env = {name: value for name, value in os.environ.items()
           if not re.search(r"API_KEY|TOKEN|SECRET|PROXY", name, re.IGNORECASE)}
    env.update({"NO_COLOR": "1", "TERM": "dumb", "COLUMNS": "100", KEY_VAR: MADE_UP_KEY, **more})
    return subprocess.run([sys.executable, "-m", "poisson_tasks", *argv], cwd=folder, env=env,
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)


def python_first(folder: Path) -> str:
    """A `PATH` on which `python` is this interpreter, so a command can be given as the docs write
    it: `python -m poisson_tasks.agent_example`."""
    folder.mkdir(parents=True, exist_ok=True)
    named = folder / "python"
    named.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} "$@"\n', encoding="utf-8")
    named.chmod(0o755)
    return f"{folder}{os.pathsep}{os.environ.get('PATH', os.defpath)}"


# ---------------------------------------------------------------------------
# the jobs
# ---------------------------------------------------------------------------


def read_jobs(folder: Path) -> dict[str, tuple[Any, ...]]:
    """Every task `generate` wrote into `folder` on own tools, by setting, in the file's order."""
    from poisson_tasks.task_lines import OwnTaskLine, own_bundle_from_data

    out: dict[str, tuple[Any, ...]] = {}
    for path in sorted(folder.glob("*.jsonl")):
        jobs = tuple(own_bundle_from_data(OwnTaskLine.model_validate(json.loads(line)))
                     for line in path.read_text(encoding="utf-8").splitlines())
        out[jobs[0].arm_id] = jobs
    return out


@functools.cache
def _made(*argv: str) -> Mapping[str, tuple[Any, ...]]:
    with tempfile.TemporaryDirectory() as made:
        folder = set_copy(Path(made) / "set")
        done = command(["generate", *argv, "--out", "jobs"], folder)
        assert done.returncode == 0, done.stdout + done.stderr
        return read_jobs(folder / "jobs")


def walk() -> Mapping[str, tuple[Any, ...]]:
    """Every job of the set, by setting: made once per process."""
    return _made()


def published() -> Mapping[str, tuple[Any, ...]]:
    """The wrong first read, the landed timeout and the stale read at the 60 published seeds."""
    return _made("--arm", "baddata:b2", "--arm", "landed:l1", "--arm", "lagged:g1",
                 "--tasks-per-level", "60")


def every_job() -> list[Any]:
    """The walk in plan order."""
    made = walk()
    return [job for setting in SETTINGS for job in made[setting]]


def ids_in(folder: Path) -> dict[str, list[str]]:
    """The task ids of the files `generate` wrote into `folder`, by file name."""
    return {path.stem: [json.loads(line)["task_id"]
                        for line in path.read_text(encoding="utf-8").splitlines()]
            for path in sorted(folder.glob("*.jsonl"))}


# ---------------------------------------------------------------------------
# recorded from 0.5.0
# ---------------------------------------------------------------------------

_MODEL = ("--provider", "openai", "--model", "gpt-6-luna", "--price", "0.1,0.01,0.5",
          "--price-read-on", "2026-11-15")
_TWO = ("--tasks-per-level", "2")
_ACME = ("--own-file", "tools.json", "--own-name", "acme-support")
PLAIN: Mapping[str, tuple[str, ...]] = {
    "the default": _TWO,
    "profile": ("--recipe", "profile", *_TWO),
    "custom": ("--recipe", "custom", *_TWO),
    "custom with controls": ("--recipe", "custom", "--controls", *_TWO),
    "timeouts": ("--recipe", "custom", "--knob", "timeouts", "--levels", "0,1", *_TWO),
    "distractor, leaky": ("--recipe", "custom", "--knob", "distractor", "--strictness", "leaky",
                          *_TWO),
    "chosen seeds": ("--recipe", "custom", "--seeds", "7,8"),
    "faults, refused": ("--recipe", "custom", "--knob", "faults", *_TWO),
    "landed, refused": ("--recipe", "custom", "--knob", "landed", *_TWO),
    "own, the default": (*_ACME, *_TWO),
    "own, landed": (*_ACME, "--recipe", "custom", "--knob", "landed", *_TWO),
    "own, faults": (*_ACME, "--recipe", "custom", "--knob", "faults", "--levels", "0,4", *_TWO),
    "own, distractor, refused": (*_ACME, "--recipe", "custom", "--knob", "distractor", *_TWO),
}
"""Settings files with no `[measure.dials]`, by the options `init` writes each with."""
KEPT_FILES = {"an own-tools file": "cm/own/tasks.toml",
              "a file 0.4.2 wrote": "lr/run-0.4.2.tasks.toml"}
"""Settings files earlier tests keep, by their place under `tests/fixtures`."""


def plain_folder(case: str, folder: Path) -> tuple[Path, dict[str, Any]]:
    """`folder` with the settings file of `case`, one of `PLAIN` or `KEPT_FILES`, and what `init`
    said of it."""
    folder.mkdir(parents=True, exist_ok=True)
    fixtures = Path(__file__).with_name("fixtures")
    if case in KEPT_FILES:
        shutil.copy(fixtures / KEPT_FILES[case], folder / "tasks.toml")
        said: dict[str, Any] = {}
    else:
        flags = PLAIN[case]
        if "--own-file" in flags:
            shutil.copy(fixtures / "o1" / "acme-mcp-tools-list.json", folder / "tools.json")
        done = command(["init", "--yes", *OFFLINE, *_MODEL, *flags], folder)
        said = {"code": done.returncode, "said": first_line(done)}
    if case == "an own-tools file":
        shutil.copy(fixtures / "o1" / "acme-mcp-tools-list.json", folder / "tools.json")
    return folder / "tasks.toml", said


def first_line(done: subprocess.CompletedProcess[str]) -> str:
    """The verdict line, or the refusal; without the `note:` lines a checkout may print."""
    lines = [line for line in (done.stdout + done.stderr).splitlines()
             if not line.startswith("note: ")]
    return lines[0] if lines else ""


def config_row(done: subprocess.CompletedProcess[str]) -> str:
    """`doctor`'s `config` row, its columns' spaces taken as one."""
    (row,) = [line for line in done.stdout.splitlines() if line.strip().startswith("config ")]
    return " ".join(row.split())


def shown_command(done: subprocess.CompletedProcess[str]) -> list[str]:
    """The command `doctor --show-command` printed, as a shell reads it, without its seeds: how it
    writes a list of seeds is not these tests' to hold."""
    from tests.fd5_support import printed_command

    argv = printed_command(done.stdout, PROG, "init")
    assert argv is not None, done.stdout + done.stderr
    return ["(the seeds)" if before == "--seeds" else word
            for before, word in zip(["", *argv], argv, strict=False)]


def plain_facts(case: str, folder: Path) -> dict[str, Any]:
    """Everything `plain-files.json` holds of one case."""
    from poisson_tasks import config

    path, said = plain_folder(case, folder)
    held: dict[str, Any] = {"init": said}
    if not path.is_file():
        return held
    settings = config.load_config(path)
    held["file"] = path.read_text(encoding="utf-8")
    held["written"] = config.dump_config(settings)
    held.update(plan_facts(path))
    done = command(["generate", "--out", "jobs"], folder)
    assert done.returncode == 0, done.stdout + done.stderr
    held["ids"] = ids_in(folder / "jobs")
    held["generate"] = first_line(done)
    held["config row"] = config_row(command(["doctor", "--offline"], folder))
    held["command"] = shown_command(command(["doctor", "--offline", "--show-command"], folder))
    return held


def recorded(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _write(name: str, value: Any) -> None:
    path = FIXTURES / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def _record_plain(root: Path) -> None:
    _write("plain-files.json", {case: plain_facts(case, root / f"plain-{index}")
                                for index, case in enumerate([*PLAIN, *KEPT_FILES])})


def _record_built_in(root: Path) -> None:
    from poisson_tasks.knobs import ArmSpec, arm_id

    held: dict[str, list[str]] = {}
    for dial, levels in BUILT_IN_DIALS.items():
        for level in levels:
            setting = str(arm_id(ArmSpec(knob=dial, level=level, control=None,
                                         strictness="strict", split="eval",
                                         generator_version="4")))
            done = command(["generate", "--arm", setting, "--seeds", levels_text(BUILT_IN_SEEDS),
                            "--out", f"arm-{dial}-{level}"], root)
            assert done.returncode == 0, done.stdout + done.stderr
            (held[setting],) = ids_in(root / f"arm-{dial}-{level}").values()
    _write("built-in-ids.json", held)


def _record_run(root: Path, name: str, own: bool) -> None:
    """A run folder as `run` makes it, from a file with one `knob`, against the scripted model of
    `tests/o2_support.py` or the fixture model on this machine: the settings file and the
    `plan.json` it left."""
    from poisson_tasks import config, runs
    from tests.fixtures.model_server import FixtureModel
    from tests.fd3_support import KEY, KEY_VAR
    from tests.o2_support import reference_model

    folder = root / name
    folder.mkdir()
    model = FixtureModel()
    model.start()
    flags = ["--provider", "openai", "--api-key-env", KEY_VAR, "--price", "0.1,0.01,0.5",
             "--price-read-on", "2026-11-15", "--concurrency", "1", "--recipe", "custom",
             "--tasks-per-level", "1"]
    try:
        with reference_model() as scripted:
            if own:
                shutil.copy(FIXTURES / "payments.json", folder / "tools.json")
                flags += ["--base-url", scripted.base_url, "--model", "scripted", "--knob",
                          "landed", "--own-file", "tools.json", "--own-name", "payments"]
            else:
                flags += ["--base-url", model.base_url, "--model", "fixture-reference",
                          "--knob", "depth", "--levels", "1,2"]
            path = folder / "tasks.toml"
            path.write_text(plain_text(folder, *flags), encoding="utf-8")
            if own:
                plan = config.resolve_plan(config.load_config(path), root=folder)
                for spec in plan.arms:
                    for job in runs.own_bundles(plan, spec, plan.seeds):
                        scripted.register(job)
            env = {**os.environ, KEY_VAR: KEY, "NO_PROXY": "127.0.0.1,localhost"}
            done = subprocess.run([sys.executable, "-m", "poisson_tasks", "run", "--yes"],
                                  cwd=folder, env=env, stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, check=False)
            assert done.returncode == 0, done.stdout + done.stderr
    finally:
        model.close()
    (made,) = (folder / "runs").iterdir()
    out = FIXTURES / name
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy(folder / "tasks.toml", out / "tasks.toml")
    text = (made / "plan.json").read_text(encoding="utf-8")
    # the tool file's folder was this recording's own: only its name is kept
    (out / "plan.json").write_text(text.replace(f"{folder.resolve()}/", "").replace(
        f"{folder}/", ""), encoding="utf-8")
    (out / "folder-name.txt").write_text(made.name + "\n", encoding="utf-8")


def _main(argv: Sequence[str]) -> int:
    if list(argv) != ["record"]:
        sys.stderr.write("python -m tests.pb_support record\n")
        return 2
    with tempfile.TemporaryDirectory() as made:
        root = Path(made)
        _record_plain(root)
        _record_built_in(root)
        _record_run(root, "run-own", own=True)
        _record_run(root, "run-built-in", own=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
