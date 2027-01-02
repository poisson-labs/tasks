"""The calibration runner's token budget counts what was paid for, and stops where it cannot count.

- An episode that failed was paid for too.  A resume runs it again and leaves it out of the rows
  it keeps, so its tokens are in the arm's own `spend.jsonl`, and the budget counts from there.
- A folder an earlier version left has no such file.  What its rows hold, the failed ones too, is
  counted before the resume drops them, once.
- An episode that Ctrl-C cut was paid for as far as it got.
- An answer that reports no usage leaves the budget with nothing to go by: no more episodes start,
  and the drivers start no more arms.  The next call asks the endpoint again.

Everything goes through `calibration.run_arm`, or a driver's own loop over the arms, against the
fixture model on loopback.
"""

from __future__ import annotations

import os
import signal
import threading
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.fd3_support import KEY_VAR, harness_env, needs_uv
from tests.fixtures.model_server import FixtureModel
from tests.vu_support import CALL_TOKENS, ledger, model, rows_of, wait_until

__all__ = ["harness_env", "model"]

pytestmark = [needs_uv, pytest.mark.usefixtures("harness_env")]

EPISODE_TOKENS = 2 * CALL_TOKENS
"""What a whole episode at depth 1 uses: one tool call and one reply."""
ROOM = 10**9
REFUSED = "fixture-429-after-1"
"""The first call is answered and every later one refused, so each episode fails; the first one
after a call that was paid for."""
ATTEMPTS = 2


def calibration() -> Any:
    from poisson_tasks import calibration as module

    return module


def client(model: FixtureModel) -> Any:
    import verifiers.v1 as vf

    return vf.EvalClientConfig(base_url=model.base_url, api_key_var=KEY_VAR)


@pytest.fixture(autouse=True)
def one_task_one_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """One task, two attempts, one episode in flight, through both ways into the runner."""
    module = calibration()
    monkeypatch.setattr(module, "_SEEDS", (404,))
    monkeypatch.setattr(module, "N", ATTEMPTS)
    real = module._run_arm_with_room

    def alone(config: Any, budget: Any, *, episodes: int) -> Any:
        return real(config.model_copy(update={"max_concurrent": 1}), budget, episodes=episodes)

    monkeypatch.setattr(module, "_run_arm_with_room", alone)


def run(folder: Path, model: FixtureModel, *, tokens: int = ROOM) -> Any:
    module = calibration()
    return module.run_arm(
        module.arm_specs()[0], output_dir=folder, model="fixture-reference", client=client(model),
        budget={"tokens": tokens, "wall_clock_seconds": 3600})


def after_failures(folder: Path, model: FixtureModel) -> Any:
    """Both episodes failed, and one call between them was answered and paid for."""
    model.mode = REFUSED
    ended = run(folder, model)
    model.mode = None
    assert (model.calls(), ended.episodes_run, ended.stop) == (1, ATTEMPTS, None), ended
    assert [row["ok"] for row in rows_of(ended.run_dir)] == [False] * ATTEMPTS
    assert ended.tokens == CALL_TOKENS
    return ended


# ---------------------------------------------------------------------------
# failed episodes, on a resume
# ---------------------------------------------------------------------------


def test_sr_1_a_resume_counts_the_tokens_of_the_episodes_that_failed(
    tmp_path: Path, model: FixtureModel
) -> None:
    after_failures(tmp_path, model)
    resumed = run(tmp_path, model, tokens=CALL_TOKENS)
    assert resumed.stop is not None and resumed.stop.reason == "tokens", resumed
    assert (resumed.episodes_kept, resumed.episodes_run, resumed.episodes_owed) == (0, 0, 2)
    assert (resumed.tokens, model.calls()) == (CALL_TOKENS, 1)


def test_sr_1_the_count_holds_them_after_the_rows_are_gone(
    tmp_path: Path, model: FixtureModel
) -> None:
    after_failures(tmp_path, model)
    whole = CALL_TOKENS + ATTEMPTS * EPISODE_TOKENS
    resumed = run(tmp_path, model)
    assert (resumed.stop, resumed.episodes_run, resumed.tokens) == (None, ATTEMPTS, whole)
    assert all(row["ok"] for row in rows_of(resumed.run_dir)), "the failed rows are gone"
    assert whole == CALL_TOKENS * model.calls(), "the count is what the endpoint served"
    again = run(tmp_path, model, tokens=1)
    assert (again.stop, again.episodes_kept, again.episodes_run) == (None, ATTEMPTS, 0), again
    assert again.tokens == whole


def test_sr_1_a_folder_of_an_earlier_version_is_counted_by_its_rows_once(
    tmp_path: Path, model: FixtureModel
) -> None:
    first = after_failures(tmp_path, model)
    (first.run_dir / "spend.jsonl").unlink(missing_ok=True)
    with (first.run_dir / "traces.jsonl").open("a", encoding="utf-8") as handle:
        handle.write('{"task": {"key": "')  # as a runtime that died in the middle of a row
    stopped = run(tmp_path, model, tokens=CALL_TOKENS)
    assert stopped.stop is not None and stopped.stop.reason == "tokens", stopped
    assert (stopped.tokens, model.calls()) == (CALL_TOKENS, 1)
    assert not rows_of(stopped.run_dir), "the resume dropped the failed rows"
    resumed = run(tmp_path, model)
    assert resumed.tokens == CALL_TOKENS + ATTEMPTS * EPISODE_TOKENS
    assert run(tmp_path, model).tokens == resumed.tokens


@pytest.fixture
def ctrl_c() -> Iterator[None]:
    """Ctrl-C as at a terminal, whatever this process was started with."""
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, before)


@pytest.mark.usefixtures("ctrl_c")
def test_sr_1_an_episode_that_ctrl_c_cut_is_counted_as_far_as_it_got(
    tmp_path: Path, model: FixtureModel
) -> None:
    model.stall_from = 2  # the first call is answered, the second never

    def press() -> None:
        if wait_until(lambda: model.stalled() > 0, 120):
            os.kill(os.getpid(), signal.SIGINT)

    pressing = threading.Thread(target=press, daemon=True)
    pressing.start()
    with pytest.raises(KeyboardInterrupt):
        run(tmp_path, model)
    pressing.join(10)
    model.stall_from = None
    assert model.calls() == 1
    resumed = run(tmp_path, model, tokens=CALL_TOKENS)
    assert resumed.stop is not None and resumed.stop.reason == "tokens", resumed
    assert (resumed.tokens, model.calls()) == (CALL_TOKENS, 1)


def test_sr_1_the_ledger_is_the_arms_own_and_has_a_line_an_episode(
    tmp_path: Path, model: FixtureModel
) -> None:
    ended = run(tmp_path, model)
    lines = ledger(ended.run_dir)
    assert [(line["arm"], line["seed"], line["attempt"], line["tokens"]) for line in lines] == [
        ("depth:d1", 404, attempt, EPISODE_TOKENS) for attempt in range(ATTEMPTS)]
    assert not (tmp_path / "spend.jsonl").exists()


# ---------------------------------------------------------------------------
# answers that report no usage
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("quiet", ["fixture-no-usage", "fixture-zero-usage"])
def test_sr_2_an_answer_with_no_usage_starts_no_more_episodes(
    quiet: str, tmp_path: Path, model: FixtureModel
) -> None:
    model.mode = quiet
    stopped = run(tmp_path, model)
    assert stopped.stop is not None and stopped.stop.reason == "no_usage", stopped
    assert (stopped.episodes_run, stopped.episodes_owed, model.calls()) == (1, 1, 2), stopped
    assert [row["ok"] for row in rows_of(stopped.run_dir)] == [True], "what ran is kept"
    assert ledger(stopped.run_dir)[0]["answers_without_usage"] == 2
    model.mode = None
    went_on = run(tmp_path, model)
    assert (went_on.stop, went_on.episodes_kept, went_on.episodes_run) == (None, 1, 1), went_on


def test_sr_2_an_arm_that_reports_its_usage_is_not_stopped(
    tmp_path: Path, model: FixtureModel
) -> None:
    ended = run(tmp_path, model)
    assert (ended.stop, ended.episodes_run, ended.episodes_owed) == (None, ATTEMPTS, 0), ended
    assert ended.tokens == ATTEMPTS * EPISODE_TOKENS


ARMS = ("depth:d1", "depth:d2")


def published_arms(folder: Path, model: FixtureModel) -> str | None:
    from poisson_tasks import calibration_run

    ctx = SimpleNamespace(local=folder, pin=SimpleNamespace(served_name="fixture-reference"),
                          client=lambda: client(model))
    stop = calibration_run._run_arms(
        ctx, "phase1", ARMS, budget_for=lambda _: {"tokens": ROOM, "wall_clock_seconds": 3600})
    assert stop is None or isinstance(stop, str)
    return stop


def version_2_arms(folder: Path, model: FixtureModel) -> str | None:
    from poisson_tasks import calibration_run

    ctx = SimpleNamespace(local=folder, pin=SimpleNamespace(served_name="fixture-reference"),
                          client=lambda: client(model))
    stop, _ran = calibration_run._v2_run_arms(
        ctx, "phase1", SimpleNamespace(arms=ARMS), (404,), ATTEMPTS,
        budget_for=lambda _: {"tokens": ROOM, "wall_clock_seconds": 3600})
    return stop


DRIVERS = pytest.mark.parametrize(
    "arms", [published_arms, version_2_arms], ids=["published", "version-2"])


@DRIVERS
def test_sr_2_an_arm_whose_last_answer_had_no_usage_is_the_last_arm(
    arms: Any, tmp_path: Path, model: FixtureModel
) -> None:
    """The arm is whole, so nothing in it was left to stop."""
    model.mode = f"fixture-no-usage-from-{2 * ATTEMPTS}"
    assert arms(tmp_path, model) == "no_usage"
    assert len(rows_of(tmp_path / "phase1" / "depth-d1")) == ATTEMPTS
    assert not (tmp_path / "phase1" / "depth-d2").exists()
    assert model.calls() == 2 * ATTEMPTS
    model.mode = None
    assert arms(tmp_path, model) is None
    assert len(rows_of(tmp_path / "phase1" / "depth-d2")) == ATTEMPTS


@DRIVERS
def test_sr_2_an_answer_with_no_usage_at_the_very_end_stops_nothing(
    arms: Any, tmp_path: Path, model: FixtureModel
) -> None:
    calls = ATTEMPTS * (2 + 3)
    model.mode = f"fixture-no-usage-from-{calls}"
    assert arms(tmp_path, model) is None
    assert model.calls() == calls
