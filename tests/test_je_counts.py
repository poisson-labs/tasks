"""An episode that ended with no reply counts as a failed attempt, in every count and gate.

A model that ends on a message holding no text did run, and did not finish the task.  Its record is
labelled `verifier_error`, since the verdict has no other word for it, and says why with one more
key.  Frozen as tests, on records alone:

- **JE1**: the key is `ended_without_text`, written as `true` and left out of every other record's
  line, so a line written before the key existed reads and writes back as it was; it stands on a
  `verifier_error` record only, and never says `false`;
- **JE2**: such a record is scored: it stays in the denominator, fails both measures, and adds
  nothing to the instrument count or rate; a `verifier_error` without the key, and each other
  instrument label, leaves the denominator as before;
- **JE3**: it does not void an arm of a card and does not stop the plumbing gate; the same episode
  without the key does both;
- **JE4**: it is still an attempt for the no-call share, as any scored attempt is.
"""

from __future__ import annotations

import dataclasses
import json
from typing import Any

import pytest

from poisson_tasks import calibration as cal
from tests.k9_support import episode

INSTRUMENT = ("verifier_error", "replay_mismatch", "api_error", "wall_timeout")
SEEDS = tuple(range(1, 11))


def silent(arm: str = "depth:d1", seed: int = 1, attempt: int = 0, calls: int = 2) -> Any:
    """The record of an episode that ended with no reply."""
    return dataclasses.replace(episode(arm, seed, attempt, label="verifier_error", calls=calls),
                               ended_without_text=True)


def broken(row: Any) -> Any:
    """The same record without the key: the verdict could not be reached for another reason."""
    return dataclasses.replace(row, ended_without_text=None)


def level(last: Any, arm: str = "depth:d1") -> list[Any]:
    """Ten tasks of one attempt: eight passed, one ended in the wrong state, and `last`."""
    rows = [episode(arm, seed, 0, passed=seed <= 8) for seed in SEEDS[:-1]]
    return [*rows, dataclasses.replace(last, task_id=f"{arm}/{SEEDS[-1]}", seed=SEEDS[-1])]


# --- JE1: the record ---


def test_je1_the_key_is_written_only_where_it_is_true() -> None:
    line = cal.EpisodeRecord.to_json(silent())
    assert json.loads(line)["ended_without_text"] is True
    assert cal.EpisodeRecord.from_json(line) == silent()
    for label in ("passed", "wrong_state", *INSTRUMENT):
        line = cal.EpisodeRecord.to_json(episode("depth:d1", 1, 0, label=label))
        assert "ended_without_text" not in json.loads(line), label
        read = cal.EpisodeRecord.from_json(line)
        assert read.ended_without_text is None
        assert cal.EpisodeRecord.to_json(read) == line


@pytest.mark.parametrize("label", sorted(cal.OUTCOME_LABELS - {"verifier_error"}))
def test_je1_the_key_stands_on_no_other_label(label: str) -> None:
    with pytest.raises(ValueError, match="ended_without_text"):
        dataclasses.replace(episode("depth:d1", 1, 0, label=label), ended_without_text=True)


@pytest.mark.parametrize("value", [False, 0, 1, "yes"])
def test_je1_the_key_is_true_or_absent(value: Any) -> None:
    with pytest.raises(ValueError, match="ended_without_text"):
        dataclasses.replace(silent(), ended_without_text=value)


# --- JE2: the counts ---


def test_je2_it_is_scored_as_a_failed_attempt() -> None:
    rows = level(silent())
    assert cal.scored(rows) == rows
    assert cal.instrument_rate(rows) == 0.0
    assert cal.pass_at_1(rows) == pytest.approx(0.8)
    failed = level(episode("depth:d1", 10, 0, label="wrong_state"))
    assert cal.pass_at_1(rows) == cal.pass_at_1(failed)


@pytest.mark.parametrize("label", INSTRUMENT)
def test_je2_every_other_instrument_failure_leaves_the_denominator(label: str) -> None:
    rows = level(episode("depth:d1", 10, 0, label=label))
    assert cal.scored(rows) == rows[:-1]
    assert cal.instrument_rate(rows) == pytest.approx(0.1)
    both = [*rows, silent(seed=11)]
    assert cal.scored(both) == [*rows[:-1], both[-1]]
    assert cal.instrument_rate(both) == pytest.approx(1 / 11)


def test_je2_a_tally_counts_what_it_counted() -> None:
    """The run's own failures, re-run on a resume, are the tally's; the silent episode adds none."""
    assert cal.instrument_rate(level(silent()), {"api_error": 2}) == pytest.approx(2 / 12)


# --- JE3: the gates ---


def test_je3_it_voids_no_arm() -> None:
    from poisson_tasks import card_void

    def void(last: Any) -> list[dict[str, Any]]:
        return card_void.void_arms({"depth:d1": level(last)}, {}, arms=("depth:d1",), seeds=SEEDS,
                                   attempts=1)

    assert void(silent()) == []
    (found,) = void(broken(silent()))
    assert [cause["cause"] for cause in found["causes"]] == ["instrument"]


def test_je3_it_does_not_stop_the_plumbing_gate() -> None:
    assert cal.plumbing_gate(level(silent())).passed
    found = cal.plumbing_gate(level(broken(silent())))
    assert not found.passed and "carry an instrument label" in " ".join(found.reasons)


# --- JE4: the no-call share ---


def test_je4_with_no_tool_call_it_counts_in_the_no_call_share() -> None:
    from poisson_tasks import card_void

    assert card_void.no_call_share(level(silent(calls=0))) == pytest.approx(0.1)
    assert card_void.no_call_share(level(broken(silent(calls=0)))) == 0.0
    (reason,) = cal.plumbing_gate(level(silent(calls=0))).reasons
    assert "made no tool call" in reason
