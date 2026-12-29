"""The training reward and a card's records compare the answers a trace holds, as `verify` does.

An attempt is judged by replaying its calls, so a trace whose tool messages are not what those
calls get is no measurement of the model on this task.  Frozen as tests:

- **JB1**: on a trace that holds the tools' own answers the reward is 1.0 exactly when the task's
  verdict on its calls is strict `passed`, on every knob, built-in and on a user's own tools;
- **JB2**: one tool message changed by one character gives reward 0.0 and `leaky_pass` 0.0, on
  every knob, `depth` and `distractor` with the others, and one warning in the log names the
  task, the call and its tool; the trace gains no reward or metric of another name;
- **JB3**: `verify` on the trace's row and the card's record say `replay_mismatch` for the same
  trace, and the reward, the row's verdict and the record agree on whether it passed;
- **JB4**: a run whose reward was recorded before the answers were compared is read, not refused:
  its record is `replay_mismatch`, which scores nothing;
- **JB5**: an attempt cut off at its turn limit, whose last call the tool never answered, is
  `turn_limit` for the reward, for `verify` and in its record, built-in and on your own tools;
- **JB6**: a trace that holds no tool message is judged on its calls, as it was;
- **JB7**: calls made at once on a built-in task are compared in the order the tools numbered their
  answers, as they are judged, whatever order the message lists them in, and also where the trace
  holds each answer as a list of one text part;
- **JB8**: on your own tools a trace with a number too large to compare is `verifier_error` in its
  record and its row, its reward is 0.0, and scoring it raises nothing.
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import World, world
from tests.test_ja_answers import BOTH, MISMATCH, changed, named, verified, with_too_large
from tests.ty_support import attempts, judged

__all__ = ["world"]

SOME = [("built-in", "depth:d3"), ("built-in", "distractor:r4@k16"), ("built-in", "faults:f2"),
        ("own", "depth:d2"), ("own", "faults:f2")]


def said_by_the_server(kind: str, bundle: Any, calls: Any) -> list[str]:
    if kind == "own":
        from tests.ty_support import answers

        return answers(bundle, calls)
    from tests.k3_support import answers as served

    return served(bundle, calls)


def trace_of(kind: str, bundle: Any, calls: Any, said: Any, *, reply: str | None = "Done.",
             limit: bool = False) -> Any:
    """An unscored `vf.Trace` in the `null` harness's shape: the task's own prompt, one sampled
    message per call with its tool message (none where `said` holds `None`), then the reply."""
    import verifiers.v1 as vf

    from poisson_tasks import export
    from poisson_tasks.own import export as own_export
    from tests.helpers import seeded_nodes

    task = (own_export if kind == "own" else export).task_from_bundle(bundle)
    nodes = seeded_nodes(task)

    def add(message: Any, sampled: bool) -> None:
        nodes.append(vf.MessageNode(parent=len(nodes) - 1, message=message, sampled=sampled))

    for index, ((name, arguments), text) in enumerate(zip(calls, said, strict=True)):
        add(vf.AssistantMessage(content=None, tool_calls=[vf.ToolCall(
            id=f"made-{index}", name=name, arguments=json.dumps(arguments))]), True)
        if text is not None:
            add(vf.ToolMessage(tool_call_id=f"made-{index}", content=text, name=name), False)
    if reply is not None:
        add(vf.AssistantMessage(content=reply), True)
    return task, vf.Trace(
        task=vf.TraceTask(type=type(task).__name__, data=task.data, key=task.key, hash=task.hash),
        agent=vf.AgentInfo(config=vf.AgentConfig()), nodes=nodes, ok=True,
        is_completed=True, is_truncated=limit,
        stop_condition="max_turns" if limit else "agent_completed")


def scored(task: Any, trace: Any) -> tuple[float, float]:
    asyncio.run(task.score(trace, None))
    assert set(trace.rewards) == {"strict"}
    assert set(trace.metrics) == {"leaky_pass", "mutation_count", "sampled_calls", "turns"}
    return float(trace.rewards["strict"].score), float(trace.metrics["leaky_pass"])


def record_of(tmp_path: Path, trace: Any) -> Any:
    from tests.k3_support import records_of

    (record,) = records_of(tmp_path, trace)
    return record


def row_label(argv: list[str], trace: Any, monkeypatch: pytest.MonkeyPatch) -> str:
    Path("attempt.json").write_text(
        json.dumps({"traces": [trace.model_dump(mode="json")]}), encoding="utf-8")
    return str(verified(argv, monkeypatch)["label"])


@pytest.mark.parametrize(("kind", "arm"), BOTH)
def test_jb1_jb2_jb3_the_reward_the_row_and_the_record_compare_the_answers(
    kind: str, arm: str, world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    argv, bundle, calls, _said = named(kind, arm, world, monkeypatch)
    said = said_by_the_server(kind, bundle, calls)
    with caplog.at_level(logging.WARNING, logger="poisson_tasks"):
        task, trace = trace_of(kind, bundle, calls, said)
        assert scored(task, trace) == (1.0, 1.0)
        assert row_label(argv, trace, monkeypatch) == "passed"
        record = record_of(tmp_path, trace)
        assert (record.label, record.strict, record.leaky) == ("passed", True, True)
        assert not [r for r in caplog.records if r.name.startswith("poisson_tasks")]
        for index in range(len(calls)):
            caplog.clear()
            other = [changed(text) if n == index else text for n, text in enumerate(said)]
            task, trace = trace_of(kind, bundle, calls, other)
            assert scored(task, trace) == (0.0, 0.0), index
            (warned,) = [r for r in caplog.records if r.name.startswith("poisson_tasks")]
            text = warned.getMessage()
            assert bundle.task_id[:12] in text and f"call {index + 1}, {calls[index][0]}" in text
            assert "\n" not in text, text
            assert row_label(argv, trace, monkeypatch) == MISMATCH, index
            record = record_of(tmp_path, trace)
            assert (record.label, record.strict, record.leaky) == (MISMATCH, False, False), index


@pytest.mark.parametrize("strictness", ["strict", "leaky"])
def test_jb1_the_reward_on_your_tools_is_the_verdict_on_the_calls(
    strictness: str, world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv, bundle, _calls, _said = named("own", "depth:d2", world, monkeypatch, strictness)
    for name, (calls, reply, limit) in attempts(bundle).items():
        want = judged(bundle, calls, reply=reply, limit=limit)
        said = said_by_the_server("own", bundle, calls)
        task, trace = trace_of("own", bundle, calls, said, reply="Done." if reply else None,
                               limit=limit)
        assert scored(task, trace) == (float(want.strict_label == "passed"),
                                       float(want.leaky_pass)), name
        assert row_label(argv, trace, monkeypatch) == want.label, name
        assert record_of(tmp_path, trace).label == want.strict_label, name


@pytest.mark.parametrize(("kind", "arm"), SOME)
def test_jb4_a_run_scored_before_the_answers_were_compared_is_read(
    kind: str, arm: str, world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.k3_support import run_dir_of
    from poisson_tasks import calibration

    _argv, bundle, calls, _said = named(kind, arm, world, monkeypatch)
    said = said_by_the_server(kind, bundle, calls)
    task, trace = trace_of(kind, bundle, calls, said)
    assert scored(task, trace) == (1.0, 1.0)  # the reward it recorded
    run_dir = run_dir_of(tmp_path, trace)
    path = run_dir / calibration.TRACES_FILE
    row = json.loads(path.read_text(encoding="utf-8"))
    tools = [node["message"] for node in row["traces"][0]["nodes"]
             if node["message"]["role"] == "tool"]
    tools[-1]["content"] = changed(tools[-1]["content"])
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    (record,) = calibration.records_from_run(run_dir, model="m")
    assert (record.label, record.strict, record.leaky) == (MISMATCH, False, False)


@pytest.mark.parametrize(("kind", "arm"), SOME)
def test_jb5_an_attempt_cut_off_at_its_turn_limit_is_turn_limit_everywhere(
    kind: str, arm: str, world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv, bundle, calls, _said = named(kind, arm, world, monkeypatch)
    calls = [calls[0]] * 3
    said = said_by_the_server(kind, bundle, calls)
    task, trace = trace_of(kind, bundle, calls, [*said[:-1], None], reply=None, limit=True)
    strict, leaky = scored(task, trace)
    assert strict == 0.0
    assert row_label(argv, trace, monkeypatch) == "turn_limit"
    record = record_of(tmp_path, trace)
    assert (record.label, record.strict, record.leaky) == ("turn_limit", False, leaky == 1.0)


@pytest.mark.parametrize(("kind", "arm"), SOME)
def test_jb6_a_trace_with_no_tool_message_is_judged_on_its_calls(
    kind: str, arm: str, world: World, monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    argv, bundle, calls, _said = named(kind, arm, world, monkeypatch)
    with caplog.at_level(logging.WARNING, logger="poisson_tasks"):
        task, trace = trace_of(kind, bundle, calls, [None] * len(calls))
        assert scored(task, trace) == (1.0, 1.0)
    assert not [r for r in caplog.records if r.name.startswith("poisson_tasks")]
    assert row_label(argv, trace, monkeypatch) == "passed"


@pytest.mark.parametrize("parts", [False, True])
@pytest.mark.parametrize(("arm", "listed"), [
    ("depth:d3", [2, 0, 1]),  # the third call listed first; the server took them as numbered
    ("shape:w4", [1, 0, 2, 3]),
])
def test_jb7_calls_made_at_once_are_compared_in_the_order_their_answers_were_numbered(
    arm: str, listed: list[int], parts: bool, world: World, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import verifiers.v1 as vf

    argv, bundle, calls, _said = named("built-in", arm, world, monkeypatch)
    served = said_by_the_server("built-in", bundle, calls)

    def content(text: str) -> Any:
        return [vf.TextContentPart(text=text)] if parts else text

    def at_once(said: list[str]) -> tuple[Any, Any]:
        task, trace = trace_of("built-in", bundle, (), (), reply=None)
        for message, sampled in (
                (vf.AssistantMessage(content=None, tool_calls=[
                    vf.ToolCall(id=f"made-{n}", name=calls[n][0],
                                arguments=json.dumps(calls[n][1])) for n in listed]), True),
                *((vf.ToolMessage(tool_call_id=f"made-{n}", content=content(said[n]),
                                  name=calls[n][0]), False) for n in listed),
                (vf.AssistantMessage(content="Done."), True)):
            trace.nodes.append(vf.MessageNode(parent=len(trace.nodes) - 1, message=message,
                                              sampled=sampled))
        return task, trace

    task, trace = at_once(served)
    assert scored(task, trace) == (1.0, 1.0)
    assert row_label(argv, trace, monkeypatch) == "passed"
    assert record_of(tmp_path, trace).label == "passed"
    task, trace = at_once([served[0], changed(served[1]), *served[2:]])
    assert scored(task, trace) == (0.0, 0.0)
    assert row_label(argv, trace, monkeypatch) == MISMATCH
    assert record_of(tmp_path, trace).label == MISMATCH


def test_jb8_a_number_too_large_to_compare_scores_nothing_and_raises_nothing(
    world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    argv, bundle, right, said = named("own", "depth:d2", world, monkeypatch)
    calls = with_too_large(right, 1)
    with caplog.at_level(logging.WARNING, logger="poisson_tasks"):
        for held in ([said[0], "int too large to convert to float"], [None, None]):
            task, trace = trace_of("own", bundle, calls, held)
            assert scored(task, trace) == (0.0, 0.0)
            assert row_label(argv, trace, monkeypatch) == "verifier_error"
            record = record_of(tmp_path, trace)
            assert (record.label, record.strict, record.leaky) == ("verifier_error", False, False)
            assert record.ended_without_text is None
    assert not [r for r in caplog.records if r.name.startswith("poisson_tasks")]
