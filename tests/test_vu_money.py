"""Every model call is counted as it is made, and the cap holds in the middle of an episode.

- A run's calls all pass the gate: it is told of each one before it is sent, once with its usage
  and once with its answer, whether the endpoint streams or answers whole, and the usage it adds
  up is what the endpoint said.
- A spend cap stops a run in the middle of an episode, at most one call late for each other
  episode in flight, and the same under a second gate.
- The record of which model answered holds the name in the answer, not the one asked for.
- The calibration's own runner sends what `run` sends and is recorded the same way.
- A limit that is not sent stays not sent, on every request.

A finished episode's cost is read from its saved row, so a run that counts nothing as it goes
still ends with the right dollars.  That is why these look at the gate and at what was served.
"""

from __future__ import annotations

import contextlib
import json
from pathlib import Path
from typing import Any

import pytest

from tests.fd3_support import KEY_VAR, harness_env, needs_uv, run_here
from tests.fixtures.model_server import FixtureModel, usage_per_call
from tests.vu_support import (
    CALL,
    MONEY_CALLS,
    MONEY_PLAN,
    counting,
    ledger,
    model,
    plan_in,
    rows_of,
    settings,
    summed,
    write,
)

__all__ = ["harness_env", "model"]

pytestmark = [needs_uv, pytest.mark.usefixtures("harness_env")]


def answered_by(folder: Path) -> list[Any]:
    path = folder / "answer-models.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("whole", [False, True], ids=["streamed-when-asked", "always-whole"])
def test_every_call_of_a_run_passes_the_gate_with_its_usage(
    whole: bool, tmp_path: Path, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.whole = whole
    write(tmp_path, settings(model.base_url, attempts=2, concurrency=2))
    seen = counting(monkeypatch)
    _, done = run_here(plan_in(tmp_path), tmp_path / "runs", monkeypatch)
    served = model.calls()
    assert (done.verdict, served) == ("done", 4)
    assert (seen.before, seen.used, seen.after, seen.broke_off) == (served, served, served, 0)
    assert seen.tokens == {kind: count * served for kind, count in usage_per_call().items()}
    assert done.spend == pytest.approx(served * CALL)


@pytest.mark.parametrize("recorded", [False, True], ids=["alone", "under-a-second-gate"])
def test_the_spend_cap_stops_a_run_in_the_middle_of_an_episode(
    recorded: bool, tmp_path: Path, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import calibration

    write(tmp_path, settings(model.base_url, **MONEY_PLAN))
    with calibration.answers_recorded() if recorded else contextlib.nullcontext():
        folder, stopped = run_here(plan_in(tmp_path), tmp_path / "runs", monkeypatch,
                                   caps={"spend_usd": 16 * CALL, "tokens": None}, concurrency=3)
    served = model.calls()
    assert (stopped.verdict, stopped.stop_reason) == ("stopped", "spend_cap"), stopped
    assert 16 <= served <= 18 < MONEY_CALLS
    assert stopped.spend == pytest.approx(served * CALL)
    assert summed(Path(folder.path), "dollars") == pytest.approx(served * CALL)
    # ten to twelve calls went to the three deep episodes, which need nine each: one may have ended
    assert stopped.episodes_owed >= 2, "the ones in flight were cut"
    assert stopped.episodes_run == 6 - stopped.episodes_owed
    assert len(ledger(Path(folder.path))) == 6, "a cut episode's calls are in the ledger too"


def test_the_record_of_which_model_answered_holds_the_answers_name(
    tmp_path: Path, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import calibration

    model.answers_as = "served-by-another"
    write(tmp_path, settings(model.base_url, attempts=2, concurrency=2))
    with calibration.answers_recorded():
        folder, done = run_here(plan_in(tmp_path), tmp_path / "runs", monkeypatch)
    assert done.verdict == "done"
    arm = Path(folder.path) / "depth-d1"
    held = answered_by(arm)
    assert len(held) == len(rows_of(arm)) == 2
    for line in held:
        assert "served-by-another" in json.dumps(line)
        assert "fixture-reference" not in json.dumps(line)


def test_the_calibrations_own_runner_sends_what_run_sends_and_is_recorded(
    tmp_path: Path, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    import verifiers.v1 as vf

    from poisson_tasks import calibration

    model.whole = True
    seen = counting(monkeypatch)
    monkeypatch.setattr(calibration, "_SEEDS", (404,))
    monkeypatch.setattr(calibration, "N", 2)
    with calibration.answers_recorded():
        ended = calibration.run_arm(
            calibration.arm_specs()[0], output_dir=tmp_path, model="fixture-reference",
            client=vf.EvalClientConfig(base_url=model.base_url, api_key_var=KEY_VAR),
            budget={"tokens": 10**9, "wall_clock_seconds": 3600})
    assert (ended.stop, ended.episodes_run, ended.episodes_owed) == (None, 2, 0), ended
    rows = rows_of(ended.run_dir)
    assert len(rows) == 2 and all(row["ok"] and not row["errors"] for row in rows)
    sent = [seen.body for seen in model.posts()]
    assert len(sent) == model.calls() > 0
    for body in sent:
        assert "max_completion_tokens" in body and "max_tokens" not in body
    replies = [message for body in sent for message in body["messages"]
               if message["role"] == "tool"]
    assert replies and all("name" not in message for message in replies)
    assert len(answered_by(ended.run_dir)) == 2
    # two gates are open, the recorder's and the runner's own, and each is told of every call
    assert (seen.before, seen.after) == (2 * len(sent), 2 * len(sent))


def test_a_limit_that_is_not_sent_stays_not_sent(
    tmp_path: Path, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(tmp_path, settings(model.base_url, max_tokens="not sent"))
    _, done = run_here(plan_in(tmp_path), tmp_path / "runs", monkeypatch)
    assert done.verdict == "done"
    sent = [seen.body for seen in model.posts()]
    assert sent and all(
        "max_tokens" not in body and "max_completion_tokens" not in body for body in sent)
