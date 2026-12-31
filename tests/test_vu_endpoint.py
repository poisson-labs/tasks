"""What a run sends an endpoint, and what it makes of the answers an endpoint may give.

- **The request.**  It asks for a stream, with its usage.  But for that it is, field by field, the
  request Tasks 0.7.1 sent (`fixtures/vu/requests-before.jsonl`), so a model is measured on the
  same request as before.
- **An endpoint that does not stream.**  One that answers such a request with a whole document
  works, whatever content type it puts on it, and the card it gives is the card a streaming one
  gives.
- **The context window.**  An episode the provider refused as past the model's context window ends
  without a reply, and it is counted, in a row written now and in one written by Tasks 0.7.1.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.fd3_support import harness_env, needs_uv
from tests.fd5_support import World, world
from tests.fixtures.model_server import CALL_ID_PREFIX, FixtureModel
from tests.fixtures.vu import make
from tests.vu_support import (
    BEFORE,
    command,
    model,
    outcome,
    ready_to_run,
    rewrite,
    rows_of,
    run_folder,
    settings,
    write,
)

__all__ = ["harness_env", "model", "world"]

pytestmark = needs_uv
TIMES = ("episode_seconds", "harness_seconds", "model_seconds", "setup_seconds")


def as_made(model: FixtureModel, levels: str) -> str:
    """The settings the older files were made with, one task a level and one attempt, against this
    model."""
    text = make.settings(levels=levels, tasks=1, attempts=1)
    return text.replace(f"http://127.0.0.1:{make.PORT}/v1", model.base_url)


# ---------------------------------------------------------------------------
# the request
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def one_run(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[FixtureModel, Path]]:
    """The run `requests-before.jsonl` was taken from, made again: the model, and the run's
    folder."""
    work = tmp_path_factory.mktemp("requests")
    with FixtureModel() as asked, ready_to_run(tmp_path_factory, work) as patch:
        write(work, as_made(asked, "[3]"))
        ran = command(patch, "run", "--yes")
        assert ran.code == 0, ran
        yield asked, run_folder(work)


def numbered(body: dict[str, Any]) -> Any:
    """The request with its tool calls numbered from 1: the model that plays along names each by
    how many calls it had served."""
    text, seen = json.dumps(body), dict[str, str]()
    return json.loads(re.sub(re.escape(CALL_ID_PREFIX) + r"\d+", lambda found: seen.setdefault(
        found.group(), f"call-{len(seen) + 1}"), text))


def test_a_request_is_what_it_was_but_for_the_stream(one_run: tuple[FixtureModel, Path]) -> None:
    lines = (BEFORE / "requests-before.jsonl").read_text(encoding="utf-8").splitlines()
    before = [json.loads(line) for line in lines]
    now = [dict(seen.body) for seen in one_run[0].posts()]
    assert len(before) == len(now) == 4
    for old, new in zip(before, now, strict=True):
        assert "stream" not in old and "stream_options" not in old
        assert new.pop("stream") is True
        assert new.pop("stream_options") == {"include_usage": True}
        assert numbered(new) == numbered(old)


def test_a_runs_log_holds_no_complaint_about_checkpoints(
    one_run: tuple[FixtureModel, Path]
) -> None:
    log = (one_run[1] / "run.log").read_text(encoding="utf-8")
    assert log.strip()
    assert [line for line in log.splitlines() if "checkpointing" in line.lower()] == []


# ---------------------------------------------------------------------------
# an endpoint that answers whole
# ---------------------------------------------------------------------------


def records(monkeypatch: pytest.MonkeyPatch, work: Path) -> list[dict[str, Any]]:
    """The episodes of the run in `work`, as its card holds them, less the times."""
    made = command(monkeypatch, "card")
    assert made.code == 0, made
    text = (run_folder(work) / "card" / "episodes.jsonl").read_text(encoding="utf-8")
    held = [json.loads(line) for line in text.splitlines()]
    for one in held:
        for name in TIMES:
            assert one.pop(name) >= 0
    return held


@pytest.fixture(scope="module")
def streamed(tmp_path_factory: pytest.TempPathFactory) -> list[dict[str, Any]]:
    """The records of the run at depth 1 and 3 against a model that streams its answers."""
    work = tmp_path_factory.mktemp("streamed")
    with FixtureModel() as asked, ready_to_run(tmp_path_factory, work) as patch:
        write(work, as_made(asked, "[1, 3]"))
        assert command(patch, "run", "--yes").code == 0
        return records(patch, work)


@pytest.mark.parametrize("sent_as", ["application/json", "text/plain", "text/event-stream", None],
                         ids=["json", "plain-text", "event-stream", "none"])
def test_an_endpoint_that_answers_whole_gives_the_card_a_streaming_one_does(
    sent_as: str | None, streamed: list[dict[str, Any]], world: World, harness_env: Path,
    model: FixtureModel, monkeypatch: pytest.MonkeyPatch,
) -> None:
    model.whole, model.whole_type = True, sent_as
    write(world.work, as_made(model, "[1, 3]"))
    ran = command(monkeypatch, "run", "--yes")
    assert ran.code == 0 and outcome(ran)[0].startswith("done  2 of 2 episodes, $0."), ran
    assert model.calls() == 6 and all(seen.body["stream"] is True for seen in model.posts())
    assert len(streamed) == 2
    assert records(monkeypatch, world.work) == streamed


# ---------------------------------------------------------------------------
# past the context window
# ---------------------------------------------------------------------------


def counted(arm: Path) -> int:
    from poisson_tasks import calibration_run

    facts = calibration_run.trace_facts(arm)
    assert facts["episodes"] == 1
    return facts["context_stops"]


def labels(arm: Path) -> list[str]:
    from poisson_tasks import calibration

    return [one.label for one in calibration.records_from_run(arm, model="fixture-reference")]


def test_an_episode_that_outgrew_the_context_window_is_counted(
    world: World, harness_env: Path, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    model.mode = "fixture-context-after-1"
    write(world.work, settings(model.base_url, levels=(3,)))
    ran = command(monkeypatch, "run", "--yes")
    assert ran.code == 0 and outcome(ran)[0].startswith("done  1 of 1 episodes"), ran
    arm = run_folder(world.work) / "depth-d3"
    assert counted(arm) == 1
    assert labels(arm) == ["verifier_error"]

    # the same row, had its last call been refused for the rate of calls, and had it not been made
    (row,) = rows_of(arm)
    (trace,) = row["traces"]
    refused = trace["calls"][-1]
    assert refused["error"]["status_code"] == 400
    refused["error"].update(status_code=429, message=(
        'upstream 429: {"error": {"message": "Rate limit reached", "code": '
        '"rate_limit_exceeded"}}'))
    rewrite(arm, [row])
    assert counted(arm) == 0
    trace["calls"].pop()
    trace["stop_condition"] = "agent_completed"
    rewrite(arm, [row])
    assert counted(arm) == 0


def test_so_is_one_whose_row_tasks_0_7_1_wrote(tmp_path: Path) -> None:
    shutil.copy(BEFORE / "context-stop-before.jsonl", tmp_path / "traces.jsonl")
    (row,) = rows_of(tmp_path)
    assert row["traces"][0]["stop_condition"] == "context_length"
    assert counted(tmp_path) == 1
    assert labels(tmp_path) == ["verifier_error"]


@pytest.mark.parametrize("ok", [True, False])
def test_that_older_stop_is_the_models_and_not_the_instruments(ok: bool) -> None:
    """verifiers 0.5.2 gives no episode this stop, and older rows have it.  Only an episode that is
    not `ok` is asked for its stop."""
    from poisson_tasks import calibration

    assert calibration.label_from_signals(calibration.EpisodeSignals(
        ok=ok, errors=(), has_error=False, stop_condition="context_length")) is None
