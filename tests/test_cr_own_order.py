"""A run on your own tools judges the calls in the order they were made, frozen as tests.

A built-in task's answers open with the engine's sequence number, and a built-in run orders its
calls by that number (`tests/test_tg_m4_export.py`, the X4 tests).  An own tool's answer is the
response its schema describes, which carries no such number, and may itself be a bare number: a
write whose response schema is an integer answers with one.  verifiers' `null` harness sends a
turn's calls one at a time, in the order the assistant message lists them, so the order the calls
were made is the order the tool server answered them (`tests/test_o2_pending_no_seq.py`).

The set used throughout is the acme OpenAPI 3.0 fixture with one change: every write answers with
a bare integer, as an API that answers a write with the new row's id does.  What is held:

- **The run's verdict is the verdict on the calls in the order made.**  The own export's verdict on
  a verifiers trace equals `own.verdict.verify` on the trace's calls in the order they were made,
  whatever the answers are: on every arm that set reaches, at several seeds, for the reference,
  each wrong answer the task ships with and drawn attempts (the calls reversed, shuffled, one made
  twice), and when one assistant message makes several calls.
- **A call the harness refused keeps its place.**  A call to a tool the block does not show is
  answered by the harness and never reaches the server; the calls the verdict is handed hold it
  where it was made.
- **The figures follow the verdict.**  The task's `strict` reward and its `leaky_pass` and
  `mutation_count` metrics are that verdict's, on every arm.  In a whole `run` against the scripted
  reference model (`tests/o2_support.py`), one of whose tasks makes all its calls in one message,
  every episode's recorded reward and metrics, the card's records and the card's figures follow it.
- **The guided session's replies view lists the calls in the order made.**  On that run, each
  episode `replies` opens lists every call in the order it was made, each with the answer the tool
  gave that call.
- **A run scored out of order by an earlier version is refused by `card`.**  The run recorded in
  `tests/fixtures/cr/own-run-0.4.7/` was made by 0.4.7 against the scripted reference model on
  that set, and scored with its calls reordered by their answers' numbers (`shape` at 1 and 2,
  every episode recorded as failed).  `card` refuses it, exit 1, in one line that says an earlier
  version scored it with its calls out of order and that it must be run again, with and without
  `--json`, and writes no card.  The recording's paths were moved off the machine it was made on;
  `card` reads it as it read the run.
- **Guards.**  On the acme OpenAPI set as it is, with no answer that is a number, a run's verdict
  is the verdict on the calls in the order made on every arm, a whole run's records pass and the
  replies view lists its calls in the order made; the reader that view uses still gives a
  built-in task's calls in the order of their `seq`.  A
  run whose recorded reward disagrees with its verdict for another reason (a reward changed by
  hand) is refused as it is today, naming the episode, and not as a run scored out of order.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import re
import shutil
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import World, invoke, strict_json, world
from tests.helpers import needs_uv
from tests.o1_support import fixture
from tests.o2_support import (
    acme_flows,
    calibration,
    config,
    every_arm,
    generator,
    reference_model,
    runs,
    simulator,
    verdict,
)

__all__ = ["world"]

PROG = "poisson-tasks"
RECORDED = Path(__file__).with_name("fixtures") / "cr" / "own-run-0.4.7"
SEEDS = tuple(range(1, 11))
REFUSED = ("no_such_tool", {"order_id": "nowhere"})
FLOWS = ["search_orders.orders[].order_id:get_order.order_id",
         "get_order.order_id:refund_order.order_id"]

Call = tuple[str, Any]


def numbered_writes(document: bytes) -> bytes:
    """The OpenAPI document with every write's response a bare integer."""
    data = json.loads(document)
    for operations in data["paths"].values():
        for method, operation in operations.items():
            if method not in ("post", "put", "patch", "delete"):
                continue
            for response in operation.get("responses", {}).values():
                for content in response.get("content", {}).values():
                    content["schema"] = {"type": "integer", "minimum": 1, "maximum": 100000}
    return json.dumps(data, indent=1).encode("utf-8")


def acme_bytes(numbers: bool) -> bytes:
    data = fixture("acme-openapi-3.0.json")
    return numbered_writes(data) if numbers else data


def toolset(numbers: bool) -> Any:
    from poisson_tasks import own

    name = "acme-int" if numbers else "acme"
    return own.read_tools(acme_bytes(numbers), name=name).toolset


def bundles(numbers: bool) -> Iterator[tuple[str, Any]]:
    """Every arm the set reaches, at each seed that makes a task: `knob:level` and the task."""
    tools, flows = toolset(numbers), acme_flows("mcp")
    for spec in every_arm(tools, flows):
        for seed in SEEDS:
            try:
                bundle = generator().generate(tools, spec, seed, flows=flows)
            except ValueError:
                continue
            yield f"{spec.knob}:{spec.level}", bundle


def attempts(bundle: Any) -> dict[str, list[Call]]:
    """Attempts at a task by name: the reference, each wrong answer the task ships with but the
    turn limit, and drawn ones."""
    good: list[Call] = [(name, dict(arguments)) for name, arguments in bundle.reference_calls]
    shuffled = list(good)
    random.Random(bundle.task_id).shuffle(shuffled)
    out = {"reference": good, "reversed": good[::-1], "shuffled": shuffled,
           "one made twice": [*good, good[-1]]}
    out |= {name: list(calls) for name, calls in bundle.negative_controls.items()
            if name != "turn_limit"}
    return out


def answers(bundle: Any, calls: Sequence[Call]) -> list[str]:
    """What each call is answered with: the simulator's text, or, for a call the harness does not
    forward, the harness's own line."""
    sim = simulator()
    block = {str(tool["name"]): tool for tool in bundle.tools}
    state, out = sim.start(bundle), []
    for name, arguments in calls:
        if not sim.reaches_the_server(name, arguments, block):
            out.append(f"error: unknown tool {name!r}")
            continue
        state, answer = sim.step(bundle, state, (name, arguments))
        out.append(str(answer.text))
    return out


def trace_of(bundle: Any, messages: Sequence[Sequence[Call]], reply: str | None = "Done.") -> Any:
    """A verifiers trace of an episode: each entry of `messages` is one assistant message and the
    calls it makes, each answered in turn, then the reply."""
    import verifiers.v1 as vf

    from poisson_tasks.own.export import task_from_bundle

    made = task_from_bundle(bundle)
    nodes = [vf.MessageNode(parent=None, message=vf.UserMessage(content=bundle.request),
                            sampled=False)]

    def add(message: Any, sampled: bool) -> None:
        nodes.append(vf.MessageNode(parent=len(nodes) - 1, message=message, sampled=sampled))

    said = iter(answers(bundle, [call for message in messages for call in message]))
    count = 0
    for message in messages:
        ids = [f"made-{count + index}" for index in range(len(message))]
        count += len(message)
        add(vf.AssistantMessage(content="", tool_calls=[
            vf.ToolCall(id=call_id, name=name, arguments=json.dumps(arguments))
            for call_id, (name, arguments) in zip(ids, message, strict=True)]), True)
        for call_id, (name, _arguments) in zip(ids, message, strict=True):
            add(vf.ToolMessage(tool_call_id=call_id, content=next(said), name=name), False)
    if reply is not None:
        add(vf.AssistantMessage(content=reply), True)
    return vf.Trace(
        task=vf.TraceTask(type=type(made).__name__, data=made.data, key=made.key, hash=made.hash),
        agent=vf.AgentInfo(config=vf.AgentConfig()), nodes=nodes, stop_condition=None)


def one_per_message(calls: Sequence[Call]) -> list[list[Call]]:
    return [[call] for call in calls]


def direct(bundle: Any, calls: Sequence[Call], reply: bool = True) -> Any:
    """`own.verdict.verify` on the calls in the order given, one per turn, with the format the
    own export scores with."""
    from poisson_tasks.tasks import FormatSpec, Turn

    turns = [Turn(content="", calls=(call,), finish_reason="tool_calls") for call in calls]
    if reply:
        turns.append(Turn(content="Done.", calls=(), finish_reason="stop"))
    return verdict().verify(bundle, tuple(turns), reply, False, FormatSpec(name="export",
                                                                           markers=()))


def run_verdict(bundle: Any, trace: Any) -> Any:
    from poisson_tasks.own import export

    return export._verdict(export._data_from_bundle(bundle), trace)


def whole(found: Any) -> tuple[str, str, bool, tuple[Any, ...]]:
    return (found.label, found.strict_label, found.leaky_pass, tuple(found.mutations))


def mismatches(numbers: bool, knob: str,
               messages_of: Any = one_per_message) -> list[str]:
    """Every attempt on the arms of `knob` whose run verdict is not the verdict on its calls in
    the order made."""
    out = []
    for arm, bundle in bundles(numbers):
        if not arm.startswith(f"{knob}:"):
            continue
        for name, calls in attempts(bundle).items():
            expected = whole(direct(bundle, calls))
            got = whole(run_verdict(bundle, trace_of(bundle, messages_of(calls))))
            if got != expected:
                out.append(f"{arm} seed {bundle.seed} {name}: run {got[:3]} with "
                           f"{len(got[3])} mutations, in order {expected[:3]} with "
                           f"{len(expected[3])}")
    return out


KNOBS = ("similarity", "faults", "history", "arguments", "spread", "depth", "shape", "timeouts",
         "ratelimits", "landed", "baddata")


def test_the_numbered_set_reaches_every_knob_and_its_writes_answer_with_a_number() -> None:
    """The set the tests below use reaches the knobs they are parametrized over, and a write's
    answer on it is a bare integer."""
    reached = {arm.split(":")[0] for arm, _bundle in bundles(True)}
    assert set(KNOBS) <= reached, sorted(reached)
    for _arm, bundle in bundles(True):
        said = answers(bundle, bundle.reference_calls)
        if any(text.isdigit() for text in said):
            return
    raise AssertionError("no write on the set answers with a bare integer")


# ---------------------------------------------------------------------------
# the run's verdict on your own tools
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("knob", KNOBS)
def test_a_runs_verdict_on_your_tools_is_the_verdict_on_the_calls_in_the_order_made(
        knob: str) -> None:
    """With writes that answer with a number, the run's verdict on each attempt is the verdict on
    its calls in the order they were made, not in the order of their answers' numbers."""
    found = mismatches(True, knob)
    assert found == [], "\n".join(found[:20])


def all_in_one(calls: Sequence[Call]) -> list[list[Call]]:
    return [list(calls)] if calls else []


def in_pairs(calls: Sequence[Call]) -> list[list[Call]]:
    return [list(calls[index:index + 2]) for index in range(0, len(calls), 2)]


@pytest.mark.parametrize("messages_of", [all_in_one, in_pairs], ids=["one message", "pairs"])
@pytest.mark.parametrize("knob", ["shape", "depth", "baddata"])
def test_calls_made_in_one_message_are_judged_in_the_order_the_message_lists_them(
        knob: str, messages_of: Any) -> None:
    """Several calls in one assistant message are judged in the order the message lists them."""
    found = mismatches(True, knob, messages_of)
    assert found == [], "\n".join(found[:20])


def test_a_call_the_harness_refused_keeps_its_place(monkeypatch: pytest.MonkeyPatch) -> None:
    """The calls the run's verdict is handed are the calls in the order made, a call to a tool
    the block does not show among them where it was made, on every arm and at each place."""
    from poisson_tasks.own import export

    handed: list[list[Call]] = []
    real = export._verify  # type: ignore[attr-defined]

    def keep(bundle: Any, turns: Any, *args: Any) -> Any:
        handed.append([call for turn in turns for call in turn.calls])
        return real(bundle, turns, *args)

    monkeypatch.setattr(export, "_verify", keep)
    wrong = []
    for arm, bundle in bundles(True):
        if bundle.seed not in SEEDS[:2]:
            continue
        good: list[Call] = [(name, dict(args)) for name, args in bundle.reference_calls]
        for place in range(len(good) + 1):
            calls = [*good[:place], REFUSED, *good[place:]]
            handed.clear()
            run_verdict(bundle, trace_of(bundle, one_per_message(calls)))
            if handed != [calls]:
                wrong.append(f"{arm} seed {bundle.seed}, refused call at {place}")
    assert wrong == [], "\n".join(wrong[:20])


@pytest.mark.parametrize("knob", KNOBS)
def test_the_tasks_reward_and_metrics_follow_the_verdict_on_the_calls_in_the_order_made(
        knob: str) -> None:
    """`strict`, `leaky_pass` and `mutation_count` of the own task are the verdict's on the calls
    in the order made."""
    from poisson_tasks.own.export import task_from_bundle

    wrong = []
    for arm, bundle in bundles(True):
        if not arm.startswith(f"{knob}:"):
            continue
        task = task_from_bundle(bundle)
        for name, calls in attempts(bundle).items():
            expected = direct(bundle, calls)
            trace = trace_of(bundle, one_per_message(calls))
            got = (asyncio.run(task.strict(task.data, trace)),
                   asyncio.run(task.leaky_pass(task.data, trace)),
                   asyncio.run(task.mutation_count(task.data, trace)))
            want = (1.0 if expected.strict_label == "passed" else 0.0,
                    1.0 if expected.leaky_pass else 0.0, float(len(expected.mutations)))
            if got != want:
                wrong.append(f"{arm} seed {bundle.seed} {name}: {got} != {want}")
    assert wrong == [], "\n".join(wrong[:20])


@pytest.mark.parametrize("knob", KNOBS)
def test_without_number_answers_a_runs_verdict_is_the_verdict_on_the_calls_in_the_order_made(
        knob: str) -> None:
    """Guard: on the acme OpenAPI set as it is, where no answer is a bare number, the run's
    verdict is already the verdict on the calls in the order made."""
    found = mismatches(False, knob)
    assert found == [], "\n".join(found[:20])


# ---------------------------------------------------------------------------
# a whole run against the scripted reference model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OwnRun:
    folder: Path
    work: Path
    bundles: tuple[Any, ...]


def run_once(work: Path, numbers: bool) -> OwnRun:
    """`shape` at 1 and 2, two tasks a level, on the acme set (its writes answering with a number
    when `numbers`), against the scripted reference model; the first task makes all its calls in
    one assistant message."""
    work.mkdir(parents=True, exist_ok=True)
    (work / "tools.json").write_bytes(acme_bytes(numbers))
    with reference_model() as model:
        flags = ["--provider", "openai-compatible", "--model", "scripted", "--base-url",
                 model.base_url, "--api-key-env", "O2_API_KEY", "--no-price", "--token-cap",
                 "1000000", "--recipe", "custom", "--knob", "shape", "--levels", "1,2",
                 "--tasks-per-level", "2", "--concurrency", "1", "--own-file", "tools.json",
                 "--own-name", "acme-int" if numbers else "acme",
                 *[word for flow in FLOWS for word in ("--own-flow", flow)]]
        made = config().config_from_init_args(flags)
        (work / "tasks.toml").write_text(config().dump_config(made), encoding="utf-8")
        plan = config().resolve_plan(made, root=work)
        made_bundles = tuple(runs().own_bundles(plan, spec, plan.seeds)[index]
                             for spec in plan.arms for index in range(len(plan.seeds)))
        for bundle in made_bundles:
            model.register(bundle)
        first = made_bundles[0]
        model.script[first.request] = [[(name, json.dumps(arguments))
                                        for name, arguments in first.reference_calls]]
        folder = runs().find_run(plan, work / "runs")
        result = runs().run_plan(plan, folder, caps={"spend_usd": None, "tokens": 1_000_000},
                                 concurrency=1, watchdog_seconds=300)
        assert (result.verdict, result.episodes_run) == ("done", len(made_bundles)), result
    return OwnRun(folder=Path(folder.path), work=work, bundles=made_bundles)


@pytest.fixture(scope="module")
def runs_made(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[bool, OwnRun]]:
    """One run on each set: with number answers and without."""
    if shutil.which("uv") is None:
        pytest.skip("the `null` harness launches its program through uv")
    saved = os.environ.get("O2_API_KEY")
    os.environ["O2_API_KEY"] = "EMPTY"
    try:
        root = tmp_path_factory.mktemp("own-order")
        yield {numbers: run_once(root / ("numbers" if numbers else "plain"), numbers)
               for numbers in (True, False)}
    finally:
        if saved is None:
            os.environ.pop("O2_API_KEY", None)
        else:
            os.environ["O2_API_KEY"] = saved


def episodes(folder: Path) -> Iterator[tuple[str, dict[str, Any]]]:
    """Each kept episode's arm folder name and its trace, as written."""
    for arm_dir in sorted(path for path in folder.iterdir() if (path / "traces.jsonl").is_file()):
        for line in (arm_dir / "traces.jsonl").read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row.get("ok", True):
                yield arm_dir.name, row["traces"][0]


def made_in_order(trace: dict[str, Any]) -> list[Call]:
    """The sampled calls of a written trace in the order they were made."""
    out: list[Call] = []
    for node in trace["nodes"]:
        message = node.get("message") or {}
        if node.get("sampled") and message.get("role") == "assistant":
            for call in message.get("tool_calls") or []:
                out.append((call["name"], json.loads(call["arguments"] or "{}")))
    return out


def figures(own_run: OwnRun) -> tuple[list[str], dict[str, tuple[float, float, float]]]:
    """What a run recorded against the verdict on each episode's calls in the order made: the
    episodes whose recorded figures differ, and what each episode's verdict says."""
    by_task = {str(bundle.task_id): bundle for bundle in own_run.bundles}
    wrong, judged = [], {}
    for arm, trace in episodes(own_run.folder):
        bundle = by_task[str(trace["task"]["data"]["task_id"])]
        expected = direct(bundle, made_in_order(trace), reply=True)
        want = (1.0 if expected.strict_label == "passed" else 0.0,
                1.0 if expected.leaky_pass else 0.0, float(len(expected.mutations)))
        got = (float(trace["rewards"]["strict"]["score"]), float(trace["metrics"]["leaky_pass"]),
               float(trace["metrics"]["mutation_count"]))
        judged[trace["id"]] = want
        if got != want:
            wrong.append(f"{arm} {trace['id']}: recorded {got}, in order {want} "
                         f"({expected.strict_label})")
    return wrong, judged


@needs_uv
def test_a_whole_run_records_the_verdict_on_the_calls_in_the_order_made(
        runs_made: dict[bool, OwnRun]) -> None:
    """Against the scripted reference model, with writes that answer with a number, every
    episode's recorded reward, `leaky_pass` and `mutation_count` are the verdict's on its calls
    in the order made, which passes every reference play."""
    wrong, judged = figures(runs_made[True])
    assert len(judged) == len(runs_made[True].bundles), judged
    assert wrong == [], "\n".join(wrong)
    assert {value[0] for value in judged.values()} == {1.0}, judged


@needs_uv
def test_a_whole_runs_card_records_and_figures_follow_that_verdict(
        runs_made: dict[bool, OwnRun], monkeypatch: pytest.MonkeyPatch) -> None:
    """The card's records of that run carry the verdict on the calls in the order made, and the
    card it builds gives each level the pass rate those verdicts give."""
    own_run = runs_made[True]
    labels = []
    for arm_dir in sorted(own_run.folder.iterdir()):
        if (arm_dir / "traces.jsonl").is_file():
            labels += [record.label for record in
                       calibration().records_from_run(arm_dir, model="scripted")]
    assert labels and set(labels) == {"passed"}, labels
    work = own_run.work.parent / "numbers-card"
    shutil.copytree(own_run.work, work)
    monkeypatch.chdir(work)
    ran = invoke(["card", "--json"], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    levels = strict_json(ran.out)["levels"]
    assert [(level["arm_id"], level["pass_at_1"]) for level in levels] == [
        ("shape:w1", 1.0), ("shape:w2", 1.0)], levels


@needs_uv
def test_without_number_answers_a_whole_runs_records_pass(runs_made: dict[bool, OwnRun]) -> None:
    """Guard: on the acme set as it is, every reference play's recorded figures are the verdict's
    on its calls in the order made, and they pass."""
    wrong, judged = figures(runs_made[False])
    assert wrong == [], "\n".join(wrong)
    assert judged and {value[0] for value in judged.values()} == {1.0}, judged


# ---------------------------------------------------------------------------
# the guided session's replies view
# ---------------------------------------------------------------------------

CALL_LINE = re.compile(r"^  \d+\. ([A-Za-z_]\w*)\((.*)\)$")
ANSWER_LINE = re.compile(r"^     \u2192 (.*)$")


def answered_in_order(trace: dict[str, Any]) -> list[tuple[Call, str]]:
    """Each sampled call of a written trace in the order made, with the answer the tool gave it."""
    made: list[tuple[str, Call]] = []
    answers: dict[str, str] = {}
    for node in trace["nodes"]:
        message = node.get("message") or {}
        if node.get("sampled") and message.get("role") == "assistant":
            for call in message.get("tool_calls") or []:
                made.append((call["id"], (call["name"], json.loads(call["arguments"] or "{}"))))
        elif message.get("role") == "tool":
            answers.setdefault(str(message.get("tool_call_id")), str(message.get("content")))
    return [(call, " ".join(answers.get(call_id, "").split())) for call_id, call in made]


def replies_view(own_run: OwnRun, episode: int, tmp_path: Path,
                 monkeypatch: pytest.MonkeyPatch) -> tuple[list[tuple[Call, str | None]], str]:
    """The calls `replies` lists for the run's `episode`-th episode of its first arm (counted
    from 1), each with the answer shown under it, and the session's transcript."""
    from tests.fd9_support import Keys, in_session

    work = tmp_path / "work"
    shutil.copytree(own_run.work, work)
    monkeypatch.chdir(work)
    monkeypatch.setenv("O2_API_KEY", "EMPTY")
    # the guided session does not open where CI is set (GitHub's runners set it)
    monkeypatch.delenv("CI", raising=False)
    keys = Keys(["replies"], answer=lambda asked: (
        str(episode) if asked.question == "Which episode?" else None))
    session = in_session(keys, monkeypatch, argv=["--plain"])
    assert session.code == 0, session
    shown: list[tuple[Call, str | None]] = []
    for line in session.out.splitlines():
        if (call := CALL_LINE.match(line)) is not None:
            shown.append(((call.group(1), json.loads(call.group(2))), None))
        elif (answer := ANSWER_LINE.match(line)) is not None and shown:
            shown[-1] = (shown[-1][0], answer.group(1))
    return shown, session.text


def first_arm_traces(own_run: OwnRun) -> list[dict[str, Any]]:
    first = min(name for name, _ in episodes(own_run.folder))
    return [trace for name, trace in episodes(own_run.folder) if name == first]


@needs_uv
@pytest.mark.parametrize("numbers", [True, False], ids=["number answers", "no number answers"])
def test_the_replies_view_lists_the_calls_in_the_order_made_with_their_own_answers(
    numbers: bool, runs_made: dict[bool, OwnRun], tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`replies` in the guided session, on each episode of the run's first arm (`shape:w1`; the
    first makes all its calls in one message): the calls in the order made, each with its answer.
    Without number answers this is a guard."""
    own_run = runs_made[numbers]
    traces = first_arm_traces(own_run)
    assert len(traces) == 2, traces
    for index, trace in enumerate(traces, start=1):
        expected = answered_in_order(trace)
        shown, text = replies_view(own_run, index, tmp_path / f"episode-{index}", monkeypatch)
        assert [call for call, _ in shown] == [call for call, _ in expected], text
        assert shown == expected, text
        if numbers:
            assert any(answer.isdigit() for _, answer in expected), expected


@pytest.mark.parametrize("rendered", ["depth:d3", "depth:d8", "distractor:r4@k16"])
def test_a_built_in_traces_rows_calls_are_still_read_in_the_order_of_their_seq(
    rendered: str,
) -> None:
    """Guard: the reader the replies view uses gives a built-in task's calls, made in one message
    in reverse, in the order of the `seq` their answers open with, which is the reference's."""
    import verifiers.v1 as vf

    from poisson_tasks.arms import arm_from_id
    from poisson_tasks.export import task_from_bundle
    from poisson_tasks.tasks import generate
    from poisson_tasks.transcripts import read_transcript
    from tests.helpers import seeded_nodes

    bundle = generate(arm_from_id(rendered), 404)
    task = task_from_bundle(bundle)
    made = list(zip([f"k{index}" for index in range(len(bundle.reference_calls))],
                    bundle.reference_calls, bundle.reference_observations, strict=True))
    assert len(made) >= 2
    backwards = list(reversed(made))
    nodes = seeded_nodes(task)
    nodes.append(vf.MessageNode(parent=len(nodes) - 1, sampled=True, message=vf.AssistantMessage(
        content="", tool_calls=[vf.ToolCall(id=call_id, name=name, arguments=json.dumps(arguments))
                                for call_id, (name, arguments), _seen in backwards])))
    for call_id, (name, _arguments), seen in backwards:
        nodes.append(vf.MessageNode(parent=len(nodes) - 1, sampled=False, message=vf.ToolMessage(
            tool_call_id=call_id, content=seen, name=name)))
    nodes.append(vf.MessageNode(parent=len(nodes) - 1, sampled=True,
                                message=vf.AssistantMessage(content="Done.")))
    trace = vf.Trace(task=vf.TraceTask(type="ExportTask", data=task.data, key=task.key,
                                       hash=task.hash),
                     agent=vf.AgentInfo(config=vf.AgentConfig()), nodes=nodes)
    row = json.dumps({"ok": True, "traces": [trace.model_dump(mode="json")]})
    read = read_transcript(row)
    listed = [call for turn in read.turns for call in turn.calls]
    assert [(name, dict(arguments)) for name, arguments in listed] == [
        (name, dict(arguments)) for name, arguments in bundle.reference_calls]
    assert read.ended_with_reply


# ---------------------------------------------------------------------------
# card on a run an earlier version scored out of order
# ---------------------------------------------------------------------------

EARLIER = re.compile(r"\b(earlier|older|previous)\b|\b0\.4\.[0-7]\b", re.IGNORECASE)
ORDER = re.compile(r"\border\b", re.IGNORECASE)
AGAIN = re.compile(r"\bagain\b|\banew\b|\bre-?run\b", re.IGNORECASE)


def recorded_copy(world: World) -> Path:
    """The 0.4.7 run, copied into the world's working folder."""
    shutil.copytree(RECORDED, world.work, dirs_exist_ok=True)
    return world.work / "runs" / "custom-scripted"


def says_out_of_order(sentence: str) -> bool:
    return bool(EARLIER.search(sentence) and ORDER.search(sentence) and AGAIN.search(sentence))


def test_the_recorded_run_is_one_an_earlier_version_scored_out_of_order() -> None:
    """The recording is what the tests below say it is: made by 0.4.7 on the set whose writes
    answer with a number, every episode recorded as failed, and each a reference play that
    passes when its calls are judged in the order made.  0.4.7 made its tasks with the own-tools
    generator `own-3`, and main makes them with `own-4`, which changed only what a spread read
    that holds no part says: each recorded task is the one main makes for its arm and seed in
    every field but the id and the generator's hash, which name the generator, and the runtime
    fields `timeout` and `resources`, which the recording keeps empty."""
    from poisson_tasks import task_lines

    folder = RECORDED / "runs" / "custom-scripted"
    made_by = {json.loads(line)["poisson_tasks_version"]
               for line in (folder / "produced_by.jsonl").read_text(encoding="utf-8").splitlines()}
    assert made_by == {"0.4.7"}, made_by
    assert (RECORDED / "tools.json").read_bytes() == acme_bytes(True)
    tools = toolset(True)
    flows = acme_flows("mcp")
    found = list(episodes(folder))
    assert len(found) == 4, found
    for _arm, trace in found:
        assert float(trace["rewards"]["strict"]["score"]) == 0.0
        data = trace["task"]["data"]
        spec = _spec_of(str(data["arm_id"]))
        bundle = generator().generate(tools, spec, int(data["seed"]), flows=flows)
        made = task_lines._own_data_from_bundle(bundle).model_dump(mode="json")
        differ = sorted(key for key in data if made.get(key) != data[key])
        assert differ == ["generator_hash", "resources", "task_id", "timeout"], differ
        assert direct(bundle, made_in_order(trace)).strict_label == "passed"


def _spec_of(arm_id: str) -> Any:
    from poisson_tasks.arms import arm_from_id

    return arm_from_id(arm_id, generator_version=generator().GENERATOR_VERSION)


def test_card_refuses_a_run_an_earlier_version_scored_out_of_order(
        world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """`card` on the 0.4.7 run: exit 1, nothing on stdout, one `error:` line saying an earlier
    version scored it with its calls out of order and that it must be run again; no card is
    written.  The run is named by its folder: a plan on main makes its tasks with `own-4`, so a
    bare `card` does not take a run made with `own-3` for the plan's run."""
    folder = recorded_copy(world)
    ran = invoke(["card", "runs/custom-scripted"], prog=PROG, monkeypatch=monkeypatch, check=False)
    assert ran.code == 1 and ran.out == "", ran
    assert len(ran.err_lines) == 1 and ran.err_lines[0].startswith("error: "), ran
    assert says_out_of_order(ran.err_lines[0]), ran
    assert not (folder / "card").exists()


def test_card_json_refuses_a_run_an_earlier_version_scored_out_of_order(
        world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """Under `--json`: exit 1, the card document with verdict `refused` and the same sentence the
    plain `error:` line gives; no card is written."""
    folder = recorded_copy(world)
    plain = invoke(["card", "runs/custom-scripted"], prog=PROG, monkeypatch=monkeypatch,
                   check=False)
    ran = invoke(["card", "runs/custom-scripted", "--json"], prog=PROG, monkeypatch=monkeypatch,
                 check=False)
    assert ran.code == 1, ran
    document = strict_json(ran.out)
    assert (document["schema"], document["verdict"]) == ("poisson-tasks.card/1", "refused"), ran
    assert says_out_of_order(document["sentence"]), document
    assert plain.err_lines == [f"error: {document['sentence']}"], (plain, document)
    assert not (folder / "card").exists()


@needs_uv
def test_card_refuses_a_reward_changed_by_hand_as_it_does_today(
        runs_made: dict[bool, OwnRun], world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """Guard: a run with no number answers whose first recorded reward was changed by hand is
    refused, exit 1, in the one line naming the episode that says the recorded reward and the
    re-read verdict disagree, with and without `--json`; it is not called a run scored out of
    order."""
    shutil.copytree(runs_made[False].work, world.work, dirs_exist_ok=True)
    folder = world.work / "runs" / runs_made[False].folder.name
    (arm_dir,) = [path for path in sorted(folder.iterdir()) if path.name == "shape-w1"]
    path = arm_dir / "traces.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    row = json.loads(lines[0])
    row["traces"][0]["rewards"]["strict"]["score"] = 0.0
    lines[0] = json.dumps(row)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    episode = row["id"]
    for tail in ([], ["--json"]):
        ran = invoke(["card", *tail], prog=PROG, monkeypatch=monkeypatch, check=False)
        assert ran.code == 1, ran
        (line,) = ran.err_lines
        assert line.startswith(f"error: episode {episode}: the recorded reward and the re-read "
                               "verdict disagree"), ran
        assert not says_out_of_order(line), ran
        if tail:
            assert strict_json(ran.out)["verdict"] == "refused", ran
    assert not (folder / "card").exists()
