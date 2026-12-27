"""A card counts an episode that ended with no reply as a failed attempt, not as a failed run.

Frozen as tests, on traces and on a finished run:

- **JE5**: the record read from such an episode carries `ended_without_text`, on the built-in tasks
  and on a user's own tools, whatever reward the run recorded; a reply, the turn limit, a tool
  answer that is not the tool's own and a task the verifier cannot judge each leave the key out;
- **JE6**: a small run with one such episode has a card: `card` exits 0, the level counts the
  episode as failed among all its attempts, its instrument count is 0, its outcome mix says
  `verifier_error`, and `card --check` finds the files as written;
- **JE7**: phase 1 of a card run (`card_run.phase1_gate`), phase 1 of the probe and the notebook's
  gates (`knob_probe`) do not stop on it; the same episode without the key stops each.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from poisson_tasks import calibration as cal
from tests.fd3_support import needs_uv
from tests.fd4_support import fd4_runs
from tests.fd5_support import World, invoke, prog, world
from tests.test_fd5_card import copied
from tests.test_ja_answers import named
from tests.test_ja_reward import SOME, record_of, scored
from tests.test_jd_traces import ended_with, recorded
from tests.test_je_counts import broken, level, silent

__all__ = ["fd4_runs", "prog", "world"]


# --- JE5: the record read from a trace ---


@pytest.mark.parametrize("reply", [None, "", " \n"], ids=repr)
@pytest.mark.parametrize(("kind", "arm"), SOME)
def test_je5_the_record_says_the_episode_ended_with_no_text(
    kind: str, arm: str, reply: str | None, world: World, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _argv, bundle, calls, _said = named(kind, arm, world, monkeypatch)
    task, trace = ended_with(kind, bundle, calls, reply)
    scored(task, trace)
    record = record_of(tmp_path, trace)
    assert (record.label, record.ended_without_text) == ("verifier_error", True)
    assert cal.scored([record]) == [record]
    (before,) = cal.records_from_run(recorded(tmp_path, trace, 1.0, 1.0), model="m")
    assert before == record


@pytest.mark.parametrize(("kind", "arm"), SOME)
def test_je5_no_other_episode_carries_the_key(
    kind: str, arm: str, world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _argv, bundle, calls, _said = named(kind, arm, world, monkeypatch)
    task, trace = ended_with(kind, bundle, calls, "Done.")
    scored(task, trace)
    record = record_of(tmp_path, trace)
    assert (record.label, record.ended_without_text) == ("passed", None)

    task, trace = ended_with(kind, bundle, calls, "", limit=True)
    scored(task, trace)
    record = record_of(tmp_path, trace)
    assert (record.label, record.ended_without_text) == ("turn_limit", None)

    task, trace = ended_with(kind, bundle, calls, "")
    answer = next(node.message for node in trace.nodes
                  if getattr(node.message, "role", None) == "tool")
    answer.content = '{"another": "answer"}'
    scored(task, trace)
    record = record_of(tmp_path, trace)
    assert (record.label, record.ended_without_text) == ("replay_mismatch", None)
    assert cal.scored([record]) == []


@pytest.mark.parametrize("damaged", ["goal", "initial_state"])
def test_je5_a_task_that_cannot_be_judged_is_the_runs_failure_however_the_episode_ended(
    damaged: str, world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _argv, bundle, calls, _said = named("built-in", "depth:d3", world, monkeypatch)
    for reply in ("Done.", ""):
        task, trace = ended_with("built-in", bundle, calls, reply)
        scored(task, trace)
        run_dir = recorded(tmp_path, trace, 0.0, 0.0)
        path = run_dir / cal.TRACES_FILE
        row = json.loads(path.read_text(encoding="utf-8"))
        data = (row if "task" in row else row["traces"][0])["task"]["data"]
        data[damaged] = data[damaged][:-1]
        path.write_text(json.dumps(row) + "\n", encoding="utf-8")
        (record,) = cal.records_from_run(run_dir, model="m")
        assert (record.label, record.ended_without_text) == ("verifier_error", None), reply
        assert cal.scored([record]) == [], reply


# --- JE6: the card of a small run ---


def silence(folder: Path, arm: str, *, strict: float, leaky: float) -> None:
    """Make the arm's first episode end on a message with no text, scored as given."""
    path = folder / arm.replace(":", "-") / cal.TRACES_FILE
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    (trace,) = rows[0]["traces"]
    last = [node["message"] for node in trace["nodes"] if node.get("sampled")][-1]
    assert last["content"] and not last.get("tool_calls")
    last["content"] = None
    trace["rewards"]["strict"]["score"] = strict
    trace["metrics"]["leaky_pass"] = leaky
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


@needs_uv
@pytest.mark.parametrize("before", [(0.0, 0.0), (1.0, 1.0)], ids=["scored now", "scored before"])
def test_je6_one_such_episode_in_a_small_run_has_a_card(
    before: tuple[float, float], fd4_runs: Any, prog: str, world: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = copied(fd4_runs, "first_look", world)
    silence(folder, "depth:d8", strict=before[0], leaky=before[1])
    ran = invoke(["card", str(folder)], prog=prog, monkeypatch=monkeypatch)
    assert (ran.code, ran.word) == (0, "ok"), ran
    artifact = json.loads((folder / "card" / "artifact.json").read_text(encoding="utf-8"))
    cells = {cell["arm_id"]: cell for cell in artifact["cells"]}
    for arm, cell in cells.items():
        failed = 1 if arm == "depth:d8" else 0
        assert cell["episodes_scored"] == 6, arm
        assert cell["pass_at_1"] == cell["leaky_at_1"] == pytest.approx((6 - failed) / 6), arm
        assert (cell["instrument_count"], cell["instrument_rate"]) == (0, 0.0), arm
        assert cell["outcome_mix"] == (
            {"passed": 5, "verifier_error": 1} if failed else {"passed": 6}), arm
    records = cal.read_records(folder / "card" / "episodes.jsonl")
    assert [row.arm_id for row in records if row.ended_without_text] == ["depth:d8"]
    ran = invoke(["card", "--check", str(folder / "card")], prog=prog, monkeypatch=monkeypatch)
    assert ran.code == 0, ran


# --- JE7: the gates of a card run and of the probe ---


def test_je7_phase_1_of_a_card_run_does_not_stop_on_it() -> None:
    from poisson_tasks import card_run
    from tests.c2_support import LUNA, small_design

    design = small_design(arms=("depth:d1",))

    def stops(last: Any) -> list[str]:
        found = card_run.phase1_gate({"depth:d1": level(last)}, {}, design=design, model=LUNA)
        return list(found["stops"])

    assert stops(silent()) == []
    assert stops(broken(silent())) == ["instrument"]


@pytest.mark.parametrize("arm", ["shape:w1", "block:k64"])
def test_je7_it_does_not_stop_the_probe(arm: str) -> None:
    """On a base arm, whose gate is pooled, and on another arm, checked for plumbing alone."""
    from poisson_tasks import knob_probe
    from tests.test_k9_phase1 import CAP, facts, phase1

    clean = phase1()
    assert arm in clean

    def ending(change: Any) -> dict[str, list[Any]]:
        first, *rest = clean[arm]
        return {**clean, arm: [change(silent(arm, first.seed, 0, first.sampled_calls)), *rest]}

    kept, lost = ending(lambda row: row), ending(broken)
    assert knob_probe.phase1_verdict(kept, {}).passed
    assert not knob_probe.phase1_verdict(lost, {}).passed
    assert knob_probe.notebook_verdict(kept, {}, facts(), prompt_cap=CAP).proceed
    assert not knob_probe.notebook_verdict(lost, {}, facts(), prompt_cap=CAP).proceed


@needs_uv
def test_je7_a_card_run_reports_no_failure_of_its_own_for_it(
    tmp_path: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """A task of the card's own seeds whose one call is cut at the completion limit, so that each of
    its episodes ends on a message with no text: the run goes on to its end and reports no episode
    failed for instrument reasons, and the arm is void for its cut calls alone."""
    from tests.c2_fake import Play
    from tests.c2_support import GATE_ARMS, drive, lines, registry_cache, small_design

    design = small_design(arms=GATE_ARMS)
    play = Play(length={"shape:w2": frozenset({design.seeds[0]})})
    found = drive(tmp_path, registry_cache(tmp_path_factory), play=play, design=design)
    assert found["code"] == 0, found["out"] + found["err"]
    assert "failed for instrument reasons" not in found["out"]
    rows = [cal.EpisodeRecord.from_json(json.dumps(row)) for row in lines(found["folder"])]
    ended = [row for row in rows if row.ended_without_text]
    assert ended and {(row.arm_id, row.seed) for row in ended} == {("shape:w2", design.seeds[0])}
    assert cal.scored(rows) == rows
    records = {arm: [row for row in rows if row.arm_id == arm] for arm in design.arms}
    from poisson_tasks import card_run

    (void,) = card_run.void_arms(records, {}, design=design)
    assert (void["arm"], [cause["cause"] for cause in void["causes"]]) == (
        "shape:w2", ["length_stops"])
