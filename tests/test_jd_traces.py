"""The reward and a card's records count a reply as `verify` does.

An episode whose last message is `null`, empty or only white space ended with no reply.  Frozen as
tests, on the built-in tasks and on a user's own tools:

- **JD6**: such an episode earns reward 0.0 and `leaky_pass` 0.0 whatever its calls did, `verify` on
  its row and its card's record say `verifier_error`, and `mutation_count` still counts what the
  calls changed;
- **JD7**: a run that recorded another reward for such an episode, as one that counted the message
  as a reply did, is read and not refused: the record is `verifier_error` and scores nothing; a
  recorded reward that disagrees with the verdict on an episode that did reply is still refused;
- **JD8**: such an episode that the turn limit stopped is `turn_limit` for all three.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import World, world
from tests.test_ja_answers import named
from tests.test_ja_reward import (
    SOME,
    record_of,
    row_label,
    said_by_the_server,
    scored,
    trace_of,
)
from tests.ty_support import attempts

__all__ = ["world"]

NO_TEXT = (None, "", " ", "\n\t \r\n", "\u00a0")


def ended_with(kind: str, bundle: Any, calls: Any, reply: str | None, *,
               limit: bool = False) -> tuple[Any, Any]:
    """The episode whose last message holds `reply`, `None` included."""
    import verifiers.v1 as vf

    task, trace = trace_of(kind, bundle, calls, said_by_the_server(kind, bundle, calls),
                           reply=None, limit=limit)
    trace.nodes.append(vf.MessageNode(parent=len(trace.nodes) - 1, sampled=True,
                                      message=vf.AssistantMessage(content=reply)))
    return task, trace


def recorded(tmp_path: Path, trace: Any, strict: float, leaky: float) -> Path:
    """A run folder that holds the episode with this reward and `leaky_pass`."""
    from poisson_tasks import calibration
    from tests.k3_support import run_dir_of

    run_dir: Path = run_dir_of(tmp_path, trace)
    path = run_dir / calibration.TRACES_FILE
    row = json.loads(path.read_text(encoding="utf-8"))
    row["traces"][0]["rewards"]["strict"]["score"] = strict
    row["traces"][0]["metrics"]["leaky_pass"] = leaky
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    return run_dir


@pytest.mark.parametrize("reply", NO_TEXT, ids=repr)
@pytest.mark.parametrize(("kind", "arm"), SOME)
def test_jd6_the_reward_the_row_and_the_record_count_no_reply(
    kind: str, arm: str, reply: str | None, world: World, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    argv, bundle, calls, _said = named(kind, arm, world, monkeypatch)
    task, trace = ended_with(kind, bundle, calls, "Done.")
    assert scored(task, trace) == (1.0, 1.0)
    changed_by_the_calls = trace.metrics["mutation_count"]
    assert changed_by_the_calls > 0
    task, trace = ended_with(kind, bundle, calls, reply)
    assert scored(task, trace) == (0.0, 0.0)
    assert trace.metrics["mutation_count"] == changed_by_the_calls
    assert row_label(argv, trace, monkeypatch) == "verifier_error"
    record = record_of(tmp_path, trace)
    assert (record.label, record.strict, record.leaky) == ("verifier_error", False, False)


@pytest.mark.parametrize("strictness", ["strict", "leaky"])
def test_jd6_whatever_the_calls_did(
    strictness: str, world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv, bundle, _calls, _said = named("own", "depth:d2", world, monkeypatch, strictness)
    for name, (calls, _reply, _limit) in attempts(bundle).items():
        task, trace = ended_with("own", bundle, calls, "")
        assert scored(task, trace) == (0.0, 0.0), name
        assert row_label(argv, trace, monkeypatch) == "verifier_error", name
        assert record_of(tmp_path, trace).label == "verifier_error", name


@pytest.mark.parametrize("before", [(1.0, 1.0), (0.0, 1.0), (0.0, 0.0)])
@pytest.mark.parametrize(("kind", "arm"), SOME)
def test_jd7_a_run_that_recorded_another_reward_is_read(
    kind: str, arm: str, before: tuple[float, float], world: World, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from poisson_tasks import calibration

    _argv, bundle, calls, _said = named(kind, arm, world, monkeypatch)
    for reply in (None, " "):
        task, trace = ended_with(kind, bundle, calls, reply)
        scored(task, trace)
        run_dir = recorded(tmp_path, trace, *before)
        (record,) = calibration.records_from_run(run_dir, model="m")
        assert (record.label, record.strict, record.leaky) == ("verifier_error", False, False)
    task, trace = ended_with(kind, bundle, calls, "Done.")
    assert scored(task, trace) == (1.0, 1.0)
    run_dir = recorded(tmp_path, trace, 0.0, 1.0)
    with pytest.raises(ValueError, match="the recorded reward and the re-read verdict disagree"):
        calibration.records_from_run(run_dir, model="m")


@pytest.mark.parametrize(("kind", "arm"), SOME)
def test_jd8_at_the_turn_limit_it_is_turn_limit(
    kind: str, arm: str, world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import calibration

    argv, bundle, calls, _said = named(kind, arm, world, monkeypatch)
    task, trace = ended_with(kind, bundle, calls, "", limit=True)
    assert scored(task, trace) == (0.0, 1.0)
    assert row_label(argv, trace, monkeypatch) == "turn_limit"
    run_dir = recorded(tmp_path, trace, 1.0, 1.0)
    (record,) = calibration.records_from_run(run_dir, model="m")
    assert (record.label, record.strict, record.leaky) == ("turn_limit", False, True)
