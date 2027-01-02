"""Shared ground for the `tests/test_ty_*.py` tests: `verify` on tasks made from a user's own
tools, and the Python session an agent is tested through.  Frozen with them.

**The tool set** is the one shipped with the package, `data/fixtures/acme-openai-chat.json`
(`PACKAGED`), five tools as an OpenAI tool list.  That format states no effects, so its three reads
are declared (`READS`), and one flow (`FLOW`) lets a task chain two calls.  With both, the set
reaches 39 arms over twelve knobs (`arm_ids`); no test lists them by hand.

**The seeds** are the published sixty's first few (`SEEDS`), the ones a settings file's plan takes.

**What every expectation is computed from**: the own generator, the own simulator and
`own.verdict.verify`, whose bytes the own generator hash covers; each wrong answer's name
(`named_for`, written out here); and two files recorded before the change these tests describe:

- `tests/fixtures/ty/acme-task-ids.json`: for each arm the set reaches, with and without the flow,
  strict and leaky, the SHA-256 of its sixty task ids joined by newlines;
- `tests/fixtures/ty/verify-built-in.json`: the exit code, stdout and stderr of each command in
  `BUILT_IN`, run in a folder holding `built_in_files()`.

Both were written at commit 2635eb1 by `python -m tests.ty_support` from the repository's root.  The
second was written again when `verify` began to compare a transcript's tool answers: the attempts in
chat messages hold the engine's own answers since, and each command that judges a transcript prints
an `answers` row, or holds an `answers` key.  It was written again when `verify` began to list the
calls of a failed job: a transcript that did not pass has the list and the row at its top, the row on
the tools' answers is `tool answers`, `--json` holds the calls, and the sentences say "The agent".
Neither is written again for another reason: a difference is a change in what a user sees.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import os
import random
import shutil
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import Ran, World, invoke, strict_json, write_config
from tests.o2_support import every_arm, generator, simulator, turns_of, verdict

REPO = Path(__file__).resolve().parents[1]
PACKAGE = REPO / "src" / "poisson_tasks"
PACKAGED = PACKAGE / "data" / "fixtures" / "acme-openai-chat.json"
FIXTURES = Path(__file__).with_name("fixtures") / "ty"
TASK_IDS = FIXTURES / "acme-task-ids.json"
BUILT_IN_OUTPUT = FIXTURES / "verify-built-in.json"

PROG = "poisson-tasks"
SET_NAME = "acme-openai-chat"
READS = ("get_order", "search_orders", "list_channels")
FLOW = "get_order.id:refund_order.order_id"
STRICTNESSES = ("strict", "leaky")
PER_ARM = 3
"""Tasks per arm in the settings files these tests write."""
SCHEMA = "poisson-tasks.transcript/1"

OUTCOMES = ("malformed_call", "collateral_mutation", "wrong_state", "turn_limit", "overshoot")


def named_for(control: str) -> str:
    """The outcome a wrong answer is named for: `malformed_call_clause_3` is `malformed_call`,
    `collateral_mutation_lookalike` is `collateral_mutation`."""
    (label,) = [name for name in OUTCOMES if control == name or control.startswith(name + "_")]
    return label


# ---------------------------------------------------------------------------
# the set, its arms and its tasks
# ---------------------------------------------------------------------------


def seed_list() -> tuple[int, ...]:
    from poisson_tasks import calibration

    return tuple(calibration.seed_list())


@functools.cache
def toolset() -> Any:
    from poisson_tasks import own

    return own.apply_effects(own.read_tools(PACKAGED.read_bytes(), name=SET_NAME).toolset,
                             read=READS)


@functools.cache
def flows() -> tuple[Any, ...]:
    return (generator().Flow("get_order", "id", "refund_order", "order_id"),)


@functools.cache
def arm_ids(flow: bool = True) -> tuple[str, ...]:
    """Every arm the set reaches, knob by knob and level by level."""
    from poisson_tasks.knobs import arm_id

    return tuple(arm_id(spec) for spec in every_arm(toolset(), flows() if flow else ()))


@functools.cache
def task(arm: str, strictness: str = "strict", place: int = 1, *, flow: bool = True) -> Any:
    """The arm's task at one of the plan's seeds, by the own generator."""
    from poisson_tasks.arms import arm_from_id

    spec = arm_from_id(arm, strictness=strictness,
                       generator_version=generator().GENERATOR_VERSION)
    return generator().generate(toolset(), spec, seed_list()[place - 1],
                                flows=flows() if flow else ())


def knob_of(arm: str) -> str:
    return arm.split(":")[0]


KNOBS = ("similarity", "faults", "history", "arguments", "spread", "depth", "shape", "timeouts",
         "ratelimits", "landed", "baddata", "lagged")
"""The knobs the set reaches, written out: `test_ty_guards.py` holds it to `arm_ids()`."""


def arms_of(knob: str) -> list[str]:
    return [arm for arm in arm_ids() if knob_of(arm) == knob]


# ---------------------------------------------------------------------------
# a folder set up for the tools, and the files generate writes there
# ---------------------------------------------------------------------------


def own_folder(folder: Path, knob: str = "depth", strictness: str = "strict",
               per_arm: int = PER_ARM) -> Path:
    """`folder` with the tool file and a `tasks.toml` whose plan is every level of `knob`."""
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(PACKAGED, folder / "tools.json")
    here = Path.cwd()
    os.chdir(folder)
    try:
        write_config(folder / "tasks.toml", [
            "--own-file", "tools.json", *[w for tool in READS for w in ("--own-read", tool)],
            "--own-name", SET_NAME, "--own-flow", FLOW, "--recipe", "custom", "--knob", knob,
            "--strictness", strictness, "--tasks-per-level", str(per_arm)])
    finally:
        os.chdir(here)
    return folder


def call(argv: Sequence[str], monkeypatch: pytest.MonkeyPatch, *, check: bool = True) -> Ran:
    return invoke(argv, prog=PROG, monkeypatch=monkeypatch, check=check)


def document(argv: Sequence[str], monkeypatch: pytest.MonkeyPatch) -> tuple[int, dict[str, Any]]:
    """The exit code and the one JSON document of `argv` under `--json`."""
    ran = call([*argv, "--json"], monkeypatch)
    assert ran.out, f"no document on stdout\n{ran}"
    held = strict_json(ran.out)
    assert isinstance(held, dict), ran
    return ran.code, held


def generated(world: World, monkeypatch: pytest.MonkeyPatch, knob: str = "depth",
              strictness: str = "strict", per_arm: int = PER_ARM) -> dict[str, str]:
    """The tasks files `generate` writes in the world's working folder, by arm id."""
    own_folder(world.work, knob, strictness, per_arm)
    ran = call(["generate"], monkeypatch)
    assert ran.code == 0, ran
    return {arm: f"tasks/{arm.replace(':', '-')}.jsonl" for arm in arms_of(knob)}


def refused(ran: Ran, *words: str) -> str:
    """Hold `ran` to a refusal in one line, exit 1, with nothing on stdout; returns the line."""
    lines = [line for line in ran.err_lines if line.startswith("error: ")]
    assert ran.code == 1 and ran.out == "", ran
    assert len(lines) == 1, ran
    for word in words:
        assert word in lines[0], (word, str(ran))
    return lines[0]


# ---------------------------------------------------------------------------
# an attempt, in each form verify reads
# ---------------------------------------------------------------------------

Calls = Sequence[tuple[str, Any]]


def answers(bundle: Any, calls: Calls) -> list[str]:
    """What the simulator answers to each call; a call that never reaches the tools is answered
    in the harness's own words."""
    sim = simulator()
    block = {str(tool["name"]): tool for tool in bundle.tools}
    state, out = sim.start(bundle), []
    for name, arguments in calls:
        if not sim.reaches_the_server(name, arguments, block):
            out.append("error: the call was not sent")
            continue
        state, answer = sim.step(bundle, state, (name, arguments))
        out.append(str(answer.text))
    return out


def plain(value: Any) -> Any:
    """`value` as JSON holds it."""
    return json.loads(json.dumps(value))


def turn_rows(calls: Calls, reply: str | None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = [
        {"content": "", "calls": [[name, plain(arguments)]], "finish_reason": "tool_calls"}
        for name, arguments in calls]
    if reply is not None:
        rows.append({"content": reply, "calls": [], "finish_reason": "stop"})
    return rows


def envelope(calls: Calls, reply: str | None, limit: bool = False) -> dict[str, Any]:
    return {"schema": SCHEMA, "turns": turn_rows(calls, reply), "turn_limit_hit": limit}


def chat(bundle: Any, calls: Calls, reply: str | None,
         said: Sequence[str] | None = None) -> list[dict[str, Any]]:
    """The attempt as OpenAI chat messages; `said` replaces the tools' answers."""
    said = answers(bundle, calls) if said is None else said
    rows: list[dict[str, Any]] = [{"role": "system", "content": bundle.system_prompt},
                                  {"role": "user", "content": bundle.request}]
    for index, ((name, arguments), text) in enumerate(zip(calls, said, strict=True)):
        rows.append({"role": "assistant", "content": None, "tool_calls": [
            {"id": f"made-{index}", "type": "function",
             "function": {"name": name, "arguments": json.dumps(arguments)}}]})
        rows.append({"role": "tool", "tool_call_id": f"made-{index}", "content": text})
    if reply is not None:
        rows.append({"role": "assistant", "content": reply})
    return rows


def with_its_id(row: dict[str, Any]) -> dict[str, Any]:
    """A changed line of a tasks file with the task id its other fields make, as `generate` would
    have written it."""
    from poisson_tasks import task_lines, tasks

    if "set_name" not in row:
        bundle: Any = task_lines.bundle_from_data(task_lines.TaskLine.model_validate(row))
        return {**row, "task_id": tasks._task_id(bundle)}
    from poisson_tasks.own.generator import _task_id

    bundle = task_lines.own_bundle_from_data(task_lines.OwnTaskLine.model_validate(row))
    return {**row, "task_id": _task_id(bundle)}


def traces_row(bundle: Any, calls: Calls, reply: str | None, *, limit: bool = False) -> str:
    """The attempt as one row of a verifiers `traces.jsonl`, through the wheel's own types."""
    import verifiers.v1 as vf

    from poisson_tasks.own.export import task_from_bundle

    made = task_from_bundle(bundle)
    nodes = [vf.MessageNode(parent=None, message=vf.UserMessage(content=bundle.request),
                            sampled=False)]

    def add(message: Any, sampled: bool) -> None:
        nodes.append(vf.MessageNode(parent=len(nodes) - 1, message=message, sampled=sampled))

    for index, ((name, arguments), text) in enumerate(
            zip(calls, answers(bundle, calls), strict=True)):
        add(vf.AssistantMessage(content="", tool_calls=[
            vf.ToolCall(id=f"made-{index}", name=name, arguments=json.dumps(arguments))]), True)
        add(vf.ToolMessage(tool_call_id=f"made-{index}", content=text, name=name), False)
    if reply is not None:
        add(vf.AssistantMessage(content=reply), True)
    trace = vf.Trace(
        task=vf.TraceTask(type=type(made).__name__, data=made.data, key=made.key, hash=made.hash),
        agent=vf.AgentInfo(config=vf.AgentConfig()), nodes=nodes,
        stop_condition="max_turns" if limit else None)
    return json.dumps({"traces": [trace.model_dump(mode="json")]})


def judged(bundle: Any, calls: Calls, *, reply: bool = True, limit: bool = False) -> Any:
    """`own.verdict.verify` on the attempt, with the format the own export scores with."""
    from poisson_tasks.tasks import FormatSpec

    return verdict().verify(bundle, turns_of(calls, reply), reply, limit,
                            FormatSpec(name="export", markers=()))


def three(found: Any) -> tuple[str, str, bool]:
    return (found.label, found.strict_label, found.leaky_pass)


def attempts(bundle: Any) -> dict[str, tuple[list[tuple[str, Any]], bool, bool]]:
    """Attempts at a task by name: the calls, whether it ended with a reply, and whether it hit
    its limit.  The reference, each wrong answer, and what a drawn attempt does: the calls in
    another order, one left out, one made twice, a write nobody asked for, no reply, no calls."""
    draw = random.Random(bundle.task_id)
    good = [(name, dict(arguments)) for name, arguments in bundle.reference_calls]
    out: dict[str, tuple[list[tuple[str, Any]], bool, bool]] = {"reference": (good, True, False)}
    for name, calls in bundle.negative_controls.items():
        limit = name == "turn_limit"
        out[name] = (list(calls), not limit, limit)
    shuffled = list(good)
    draw.shuffle(shuffled)
    extra = ("notify_customer", {"order_id": "".join(draw.choices("abcdefgh", k=6)),
                                 "channel": draw.choice(["email", "sms"])})
    broken = ("notify_customer", {"channel": "pigeon"})
    out |= {
        "reversed": (good[::-1], True, False),
        "shuffled": (shuffled, True, False),
        "one left out": (good[:-1], True, False),
        "one made twice": ([*good, good[-1]], True, False),
        "an extra write": ([*good, extra], True, False),
        "an extra write first": ([extra, *good], True, False),
        "a broken call, then the goal": ([broken, *good], True, False),
        "a broken call, no goal": ([broken], True, False),
        "no reply": (good, False, False),
        "the limit, no reply": (good, False, True),
        "the limit, and a reply": (good, True, True),
        "no calls, a reply": ([], True, False),
        "nothing at all": ([], False, False),
    }
    return out


# ---------------------------------------------------------------------------
# the two files recorded before the change
# ---------------------------------------------------------------------------


def task_id_digests() -> dict[str, str]:
    """Each arm's sixty task ids, as one digest, keyed `<with|without> the flow, <strictness>,
    <arm>`."""
    from poisson_tasks.arms import arm_from_id

    out = {}
    for flow in (True, False):
        for strictness in STRICTNESSES:
            for arm in arm_ids(flow):
                spec = arm_from_id(arm, strictness=strictness,
                                   generator_version=generator().GENERATOR_VERSION)
                ids = [generator().generate(toolset(), spec, seed,
                                            flows=flows() if flow else ()).task_id
                       for seed in seed_list()]
                key = f"{'with' if flow else 'without'} the flow, {strictness}, {arm}"
                out[key] = hashlib.sha256("\n".join(ids).encode()).hexdigest()
    return out


BUILT_IN_ARMS = ("depth:d1", "depth:d3", "depth:d8", "distractor:r4@k16", "block:k20",
                 "history:t300", "faults:f2", "timeouts:o2", "ratelimits:r2", "arguments:a2",
                 "shape:w2", "spread:p2")
"""Built-in arms whose self-check held before the change.  `similarity` above level 0 and
`baddata` are not among them: each ships a wrong answer whose name is an outcome and a word more,
which the self-check misread (`test_ty_own_verify.py`, TY1.8)."""


def _built_in_commands() -> list[list[str]]:
    out = [["verify", "--arm", arm, "--task", "2", "--self-check"] for arm in BUILT_IN_ARMS]
    out += [["verify", "--arm", "depth:d3", "--seed", seed, "--self-check"]
            for seed in ("13553586", "404")]
    out.append(["verify", "--tasks", "depth-d3.jsonl", "--task", "2", "--self-check"])
    for name in ("passed", "wrong", "overshot", "cut", "malformed"):
        for form in ("chat", "turns"):
            out.append(["verify", "--arm", "depth:d3", "--task", "2", "--transcript",
                        f"{name}-{form}.json"])
    out.append(["verify", "--arm", "depth:d3", "--task", "2", "--transcript", "cut-turns.json",
                "--hit-turn-limit"])
    out += [
        ["verify"],
        ["verify", "--arm", "depth:d3"],
        ["verify", "--self-check"],
        ["verify", "--arm", "depth:d3", "--task", "61", "--self-check"],
        ["verify", "--arm", "depth:d3", "--task", "1", "--seed", "404", "--self-check"],
        ["verify", "--arm", "depth:d3", "--self-check", "--transcript", "passed-turns.json"],
        ["verify", "--tasks", "depth-d3.jsonl", "--task", "9", "--self-check"],
        ["verify", "--tasks", "nowhere.jsonl", "--self-check"],
    ]
    return out + [[*argv, "--json"] for argv in out]


BUILT_IN = _built_in_commands()
"""The commands whose output on strict built-in tasks is kept.  A transcript in no form is not
among them: that refusal lists the forms `verify` reads."""


def built_in_files() -> dict[str, str]:
    """The files `BUILT_IN` reads, by name: a tasks file, and attempts in the two list forms."""
    from poisson_tasks import arms, task_lines, tasks
    from tests.helpers import live_observations

    spec = arms.arm_from_id("depth:d3")
    bundles = [tasks.generate(spec, seed) for seed in seed_list()[:2]]
    files = {"depth-d3.jsonl": "".join(
        task_lines._data_from_bundle(b).model_dump_json() + "\n" for b in bundles)}
    bundle = bundles[1]
    controls = bundle.negative_controls
    good = list(bundle.reference_calls)
    for name, calls, reply in (
            ("passed", good, "Done."), ("wrong", list(controls["wrong_state"]), "Done."),
            ("overshot", list(controls["overshoot"]), "Done."), ("cut", good[:-1], None),
            ("malformed", list(controls["malformed_call_clause_3"]), "Done.")):
        files[f"{name}-turns.json"] = json.dumps(turn_rows(calls, reply))
        rows: list[dict[str, Any]] = [{"role": "user", "content": "the request"}]
        for index, ((tool, arguments), text) in enumerate(
                zip(calls, live_observations(bundle, calls), strict=True)):
            rows.append({"role": "assistant", "content": None, "tool_calls": [
                {"id": f"made-{index}", "type": "function",
                 "function": {"name": tool, "arguments": json.dumps(arguments)}}]})
            rows.append({"role": "tool", "tool_call_id": f"made-{index}", "content": text})
        if reply is not None:
            rows.append({"role": "assistant", "content": reply})
        files[f"{name}-chat.json"] = json.dumps(rows)
    return files


@contextlib.contextmanager
def _recording(folder: Path) -> Iterator[pytest.MonkeyPatch]:
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HOME", str(folder / "home"))
        patch.setenv("NO_COLOR", "1")
        patch.setenv("TERM", "dumb")
        patch.setenv("COLUMNS", "100")
        (folder / "home").mkdir()
        (folder / "work").mkdir()
        patch.chdir(folder / "work")
        yield patch


def _main() -> None:
    """Write the two recorded files.  Run once, at commit 2635eb1."""
    import tempfile

    FIXTURES.mkdir(parents=True, exist_ok=True)
    TASK_IDS.write_text(json.dumps(task_id_digests(), indent=1) + "\n", encoding="utf-8")
    with tempfile.TemporaryDirectory() as made, _recording(Path(made)) as patch:
        for name, text in built_in_files().items():
            Path(name).write_text(text, encoding="utf-8")
        kept = []
        for argv in BUILT_IN:
            ran = call(argv, patch)
            kept.append({"argv": argv, "code": ran.code, "out": ran.out, "err": ran.err})
    BUILT_IN_OUTPUT.write_text(json.dumps(kept, indent=1, ensure_ascii=False) + "\n",
                               encoding="utf-8")


if __name__ == "__main__":
    _main()
