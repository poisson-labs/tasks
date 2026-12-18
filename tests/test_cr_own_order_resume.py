"""A run on your own tools an earlier version scored out of order is not resumed, and the guided
session's replies view refuses it as `card` does.

The run recorded in `tests/fixtures/cr/own-run-0.4.7/` was made by 0.4.7 and scored with its calls
reordered by their answers' numbers; `card` refuses it (`tests/test_cr_own_order.py`).  What is
held here:

- **`run` does not resume it.**  With one episode owed again, as a run stopped partway leaves it,
  `run --yes` refuses before the endpoint is asked anything (no key check, no request), exit 1, in
  `card`'s one line, with and without `--json`, and changes nothing in the folder.
- **Guards.**  The same folder with its recorded rewards the ones its calls in the order made get
  is resumed: `run` goes on to the key check.  So is one whose reward disagrees for another reason
  (changed by hand): that is left for `card` to refuse, naming the episode.
- **The replies view refuses it in `card`'s words** and the session stays at its prompt, where it
  used to end with an unexpected failure.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import World, invoke, strict_json, world
from tests.fd9_support import Keys, drop_one, in_session

__all__ = ["world"]

PROG = "poisson-tasks"
RECORDED = Path(__file__).with_name("fixtures") / "cr" / "own-run-0.4.7"
KEY_VARIABLE = "O2_API_KEY"


def partway(world: World) -> Path:
    """The 0.4.7 run copied into the working folder, its last shape:w1 episode owed again.

    0.4.7 made the run with the own-tools generator `own-3`, and main plans with `own-4`, so main
    finds no run of its plan in the recording and would start a new one.  The copy's `plan.json`
    is written as main's plan, as a run main made before the fix holds it: its calls scored in the
    order of the numbers their answers open with, on tasks that differ from 0.4.7's in their id
    and generator hash alone (`tests/test_cr_own_order.py`)."""
    from poisson_tasks import config, runs

    shutil.copytree(RECORDED, world.work, dirs_exist_ok=True)
    folder = world.work / "runs" / "custom-scripted"
    drop_one(folder, arm="shape-w1")
    plan = config.resolve_plan(config.load_config(world.work / "tasks.toml"), root=world.work)
    runs._write_plan(folder, plan)
    return folder


def contents(folder: Path) -> dict[str, bytes]:
    return {str(path.relative_to(folder)): path.read_bytes()
            for path in sorted(folder.rglob("*")) if path.is_file()}


def sentence() -> str:
    from poisson_tasks import calibration

    return calibration.SCORED_OUT_OF_ORDER


def asked(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Every key check `run` makes, answered as an endpoint nothing listens on, so a run that gets
    that far stops there having sent nothing."""
    from poisson_tasks import providers

    calls: list[Any] = []

    def check_key(model: Any, **_kwargs: Any) -> Any:
        calls.append(model)
        return providers.KeyCheck(status=providers.UNREACHABLE, host="127.0.0.1",
                                  code=None, detail="nothing answers at the test's endpoint")

    monkeypatch.setattr(providers, "check_key", check_key)
    monkeypatch.setenv(KEY_VARIABLE, "EMPTY")
    return calls


def rewrite_rewards(folder: Path, change: Any) -> None:
    """Each row's trace, in every arm, passed through `change(trace, index)`."""
    for traces in sorted(folder.glob("*/traces.jsonl")):
        rows = [json.loads(line) for line in traces.read_text(encoding="utf-8").splitlines()]
        for index, row in enumerate(rows):
            change(row["traces"][0], index)
        traces.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def as_made(trace: dict[str, Any], _index: int) -> None:
    """The rewards the episode's calls get in the order made: every play is the reference."""
    trace["rewards"]["strict"]["score"] = 1.0
    trace["metrics"]["leaky_pass"] = 1.0


def test_run_does_not_resume_a_run_an_earlier_version_scored_out_of_order(
        world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = partway(world)
    before = contents(folder)
    calls = asked(monkeypatch)
    ran = invoke(["run", "--yes"], prog=PROG, monkeypatch=monkeypatch, check=False)
    assert ran.code == 1 and ran.out == "", ran
    assert ran.err_lines == [f"error: {sentence()}"], ran
    assert calls == [], "the endpoint was asked before the refusal"
    assert contents(folder) == before


def test_run_json_does_not_resume_a_run_an_earlier_version_scored_out_of_order(
        world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = partway(world)
    before = contents(folder)
    calls = asked(monkeypatch)
    ran = invoke(["run", "--yes", "--json"], prog=PROG, monkeypatch=monkeypatch, check=False)
    assert ran.code == 1, ran
    document = strict_json(ran.out)
    assert (document["schema"], document["verdict"]) == ("poisson-tasks.run/1", "refused"), ran
    assert document["sentence"] == sentence(), document
    assert calls == []
    assert contents(folder) == before


def test_a_run_whose_rewards_are_the_calls_in_the_order_made_is_resumed(
        world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """Guard: the refusal reads the folder, and is not a refusal of every 0.4.7 own-tools run."""
    folder = partway(world)
    rewrite_rewards(folder, as_made)
    calls = asked(monkeypatch)
    ran = invoke(["run", "--yes"], prog=PROG, monkeypatch=monkeypatch, check=False)
    assert len(calls) == 1, ran
    assert sentence() not in ran.err, ran


def test_a_run_whose_reward_was_changed_by_hand_is_resumed_and_left_for_card(
        world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """Guard: a disagreement that is not the old order's is not called one; `run` goes on, and
    `card` refuses it naming the episode, as it does today."""
    folder = partway(world)

    def by_hand(trace: dict[str, Any], index: int) -> None:
        as_made(trace, index)
        if index == 0:
            trace["rewards"]["strict"]["score"] = 0.0

    rewrite_rewards(folder, by_hand)
    calls = asked(monkeypatch)
    ran = invoke(["run", "--yes"], prog=PROG, monkeypatch=monkeypatch, check=False)
    assert len(calls) == 1, ran
    assert sentence() not in ran.err, ran
    card = invoke(["card"], prog=PROG, monkeypatch=monkeypatch, check=False)
    assert card.code == 1, card
    (line,) = card.err_lines
    assert "the recorded reward and the re-read verdict disagree" in line, card


def test_the_replies_view_refuses_a_run_an_earlier_version_scored_out_of_order(
        world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    shutil.copytree(RECORDED, world.work, dirs_exist_ok=True)
    monkeypatch.setenv(KEY_VARIABLE, "EMPTY")
    session = in_session(Keys(["replies"]), monkeypatch)
    assert session.code == 0, session.text
    text = " ".join(session.text.split())
    assert f"error: {sentence()}" in text, session.text
    assert "unexpected failure" not in text, session.text
