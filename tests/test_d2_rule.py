"""D2.2: the measurement's rule, on made-up records built to each case.

Spec section 5 (the pre-registration, ruled yes 2026-11-15, rulings 15 to 17).  On each model, on
the version 2 card's own records (60 card seeds, 5 attempts an arm), strict pass@1:

* **Δ** for a contrast a → b is a's strict pass@1 minus b's, paired over the 60 tasks (each task's
  mean over its attempts), with the cards' task-clustered bootstrap: `calibration.paired_delta`
  with no provenance block, 2,000 resamples, seed 20260922, its quantile rule (section 5.1).
* **Moves**: the decision contrast's interval excludes 0 and Δ ≥ 0.15; and for a dial with a
  control, the control contrast meets the same.
* **Top easier**: the decision contrast's interval excludes 0, Δ ≤ −0.15, and the top arm's strict
  pass@1 is at most 0.85; above that ceiling it is "cannot tell".
* **Does not move**: the interval of the contrast that carries the dial's own effect lies inside
  (−0.15, 0.15), and the base arm's strict pass@1 is at least 0.15.  That contrast is the decision
  contrast for a dial without a control and the control contrast for a dial with one.
* **Cannot tell**: anything else, with its reason: below the floor, above the ceiling, an
  interval too wide to rule 0.15 in or out, or (section 5.4) not run, since a dial is decided
  only on complete arms.

The records: an arm "passing on its first k seeds" passes every attempt at the first k of the
card's sixty seeds and fails every attempt elsewhere (`tests/d2_support.arm_records`), so two such
arms differ only on the seeds between them and their paired interval is tight.  Every expected
interval is read from `calibration.paired_delta` itself, the cards' public bootstrap, so the
tests hold the rule and not a figure typed by hand.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import pytest

from poisson_tasks import calibration as cal
from tests.d2_support import (
    ARMS_OF,
    BOOTSTRAP_SEED,
    CANNOT_TELL,
    CEILING_REASON,
    CONTRAST_KEYS,
    CONTROLS,
    DECISIONS,
    DOES_NOT_MOVE,
    FLOOR_REASON,
    HAIKU,
    LUNA,
    MOVES,
    NINE,
    NOT_RUN,
    REASONS,
    REPORTED,
    RESAMPLES,
    SHORT,
    STATUSES,
    TOP_EASIER,
    WIDE,
    card_seeds,
    design_records,
    measurement,
    three,
)


def read(dial: str, records: Mapping[str, Sequence[cal.EpisodeRecord]], model: str = LUNA
         ) -> dict[str, Any]:
    found = measurement().read_dial(dial, records, model=model)
    assert isinstance(found, dict)
    return dict(found)


def dial(name: str, passes: Mapping[str, Any] | None = None, *, default: int = 30,
         model: str = LUNA, options: Mapping[str, Mapping[str, Any]] | None = None
         ) -> dict[str, list[cal.EpisodeRecord]]:
    return design_records(passes, arms=ARMS_OF[name], default=default, model=model,
                          options=options)


def role(found: Mapping[str, Any], wanted: str) -> list[dict[str, Any]]:
    return [dict(c) for c in found["contrasts"] if c["role"] == wanted]


def decision(found: Mapping[str, Any]) -> dict[str, Any]:
    (only,) = role(found, "decision")
    return only


def control(found: Mapping[str, Any]) -> dict[str, Any]:
    (only,) = role(found, "control")
    return only


def bootstrap(records: Mapping[str, Sequence[cal.EpisodeRecord]], a: str, b: str
              ) -> cal.PairedDelta:
    return cal.paired_delta(cal.scored(records[a]), cal.scored(records[b]),
                            resamples=RESAMPLES, seed=BOOTSTRAP_SEED)


# ---------------------------------------------------------------------------
# the registered tables
# ---------------------------------------------------------------------------


def test_the_nine_dials_and_their_contrasts_are_section_5_1s_table() -> None:
    """Bugs caught: a dial missing or added (distractor, or one of the three shipped); baddata
    decided on b0 → b1 (ruling 17 says b3); a control contrast reversed or given to a dial that
    has none; a reported contrast promoted to a decision, or dropped."""
    m = measurement()
    assert tuple(m.DIALS) == NINE
    assert dict(m.DECISIONS) == DECISIONS
    assert dict(m.CONTROLS) == CONTROLS
    assert {key: tuple(tuple(pair) for pair in value) for key, value in m.REPORTED.items()} \
        == REPORTED
    assert (m.MOVES, m.TOP_EASIER, m.DOES_NOT_MOVE, m.CANNOT_TELL) == STATUSES
    assert tuple(m.REASONS) == REASONS


@pytest.mark.parametrize("name", NINE)
def test_each_dial_is_read_on_its_own_contrasts_and_nothing_else(name: str) -> None:
    """Every dial on records where every arm passes at the same seeds.  Bugs caught: the wrong
    arms read; a control contrast computed where none is registered, or skipped where one is;
    a reported contrast left out; a contrast's fields missing; Δ computed the other way."""
    found = read(name, dial(name))
    assert found["dial"] == name and found["model"] == LUNA
    a, b = DECISIONS[name]
    assert found["base"]["arm"] == a and found["top"]["arm"] == b
    for contrast in found["contrasts"]:
        assert set(CONTRAST_KEYS) <= set(contrast), contrast
    assert [(c["a"], c["b"]) for c in role(found, "decision")] == [DECISIONS[name]]
    wanted = [CONTROLS[name]] if name in CONTROLS else []
    assert [(c["a"], c["b"]) for c in role(found, "control")] == wanted
    assert [(c["a"], c["b"]) for c in role(found, "reported")] == list(REPORTED[name])
    assert {c["role"] for c in found["contrasts"]} <= {"decision", "control", "reported"}
    assert found["status"] == DOES_NOT_MOVE, found


# ---------------------------------------------------------------------------
# moves
# ---------------------------------------------------------------------------


def test_a_clear_drop_moves() -> None:
    records = dial("similarity", {"similarity:s0": 54, "similarity:s3": 24})
    found = read("similarity", records)
    first = decision(found)
    expected = bootstrap(records, "similarity:s0", "similarity:s3")
    assert abs(first["delta"] - 0.5) < 1e-12 and first["low"] > 0
    assert (first["low"], first["high"]) == (expected.low, expected.high)
    assert first["meets"] is True and first["the_other_way"] is False
    assert found["status"] == MOVES and found["reason"] is None
    assert found["base"]["strict"] == pytest.approx(0.9)
    assert found["top"]["strict"] == pytest.approx(0.4)


def test_an_interval_that_holds_zero_does_not_move_whatever_the_size() -> None:
    """Δ = 0.2 with every seed differing: the interval holds 0.  Not a move, and not inside
    (−0.15, 0.15) either: cannot tell, the interval too wide."""
    records = dial("similarity", {"similarity:s0": range(36), "similarity:s3": range(36, 60)})
    found = read("similarity", records)
    first = decision(found)
    assert abs(first["delta"] - 0.2) < 1e-12
    assert first["low"] <= 0 <= first["high"]
    assert first["meets"] is False
    assert (found["status"], found["reason"]) == (CANNOT_TELL, WIDE)


def test_a_drop_below_0_15_does_not_move_however_sure() -> None:
    """Δ = 0.1 with an interval that excludes zero: the rule's size is not met."""
    records = dial("similarity", {"similarity:s0": 54, "similarity:s3": 48})
    found = read("similarity", records)
    first = decision(found)
    assert abs(first["delta"] - 0.1) < 1e-12 and first["low"] > 0
    assert first["meets"] is False
    assert found["status"] != MOVES


def test_a_drop_of_exactly_0_15_with_its_interval_clear_of_zero_moves() -> None:
    """The size clause is Δ ≥ 0.15, inclusive: 54 and 45 of sixty seeds."""
    records = dial("similarity", {"similarity:s0": 54, "similarity:s3": 45})
    found = read("similarity", records)
    first = decision(found)
    assert abs(first["delta"] - 0.15) < 1e-9 and first["low"] > 0
    assert found["status"] == MOVES


def test_a_base_at_1_000_still_moves_the_ceiling_never_stops_a_move() -> None:
    records = dial("similarity", {"similarity:s0": 60, "similarity:s3": 30})
    found = read("similarity", records)
    assert found["base"]["strict"] == 1.0
    assert found["status"] == MOVES


# ---------------------------------------------------------------------------
# a dial with a control
# ---------------------------------------------------------------------------


def test_a_dial_with_a_control_moves_only_when_its_control_contrast_moves_too() -> None:
    both = dial("block", {"block:k8": 54, "block:k64": 24, "block:k8+len(k64)": 54})
    found = read("block", both)
    assert decision(found)["meets"] and control(found)["meets"]
    assert found["status"] == MOVES
    # the control arm as hard as the top: the drop is the longer prompt's, not the dial's
    longer = dial("block", {"block:k8": 54, "block:k64": 24, "block:k8+len(k64)": 27})
    found = read("block", longer)
    assert decision(found)["meets"] and not control(found)["meets"]
    assert found["status"] != MOVES


def test_a_dial_with_a_control_does_not_move_on_its_control_contrast() -> None:
    """The decision contrast drops by 0.5, but the control arm is exactly as hard as the top:
    the contrast that carries the dial's own effect is the control's, it sits at zero, and the
    dial does not move."""
    records = dial("block", {"block:k8": 54, "block:k64": 24, "block:k8+len(k64)": 24})
    found = read("block", records)
    assert decision(found)["meets"]
    assert control(found)["delta"] == 0 and control(found)["low"] == control(found)["high"] == 0
    assert found["status"] == DOES_NOT_MOVE


def test_a_dial_with_a_control_is_not_read_as_still_on_its_decision_contrast() -> None:
    """The decision contrast sits at zero, but the control contrast's interval is wide: the
    dial's own effect is not ruled out, so it cannot tell."""
    records = dial("block", {"block:k8": 30, "block:k64": 30,
                             "block:k8+len(k64)": range(30, 60)})
    found = read("block", records)
    assert decision(found)["low"] == decision(found)["high"] == 0
    assert control(found)["low"] < -0.15 or control(found)["high"] > 0.15
    assert (found["status"], found["reason"]) == (CANNOT_TELL, WIDE)


@pytest.mark.parametrize("name", sorted(CONTROLS))
def test_every_dial_with_a_control_needs_both(name: str) -> None:
    a, b = DECISIONS[name]
    c, _ = CONTROLS[name]
    assert read(name, dial(name, {a: 54, b: 24, c: 54}))["status"] == MOVES
    assert read(name, dial(name, {a: 54, b: 24, c: 24}))["status"] == DOES_NOT_MOVE


# ---------------------------------------------------------------------------
# top easier, and the ceiling
# ---------------------------------------------------------------------------


def test_a_rise_at_the_top_is_top_easier() -> None:
    records = dial("similarity", {"similarity:s0": 24, "similarity:s3": 48})
    found = read("similarity", records)
    first = decision(found)
    assert first["delta"] < 0 and first["high"] < 0
    assert first["the_other_way"] is True and first["meets"] is False
    assert found["top"]["strict"] == pytest.approx(0.8)
    assert (found["status"], found["reason"]) == (TOP_EASIER, None)


def test_a_top_at_exactly_0_85_is_still_top_easier() -> None:
    records = dial("similarity", {"similarity:s0": 24, "similarity:s3": 51})
    found = read("similarity", records)
    assert found["top"]["strict"] == pytest.approx(0.85)
    assert found["status"] == TOP_EASIER


def test_above_the_ceiling_a_top_easier_reading_cannot_tell() -> None:
    records = dial("similarity", {"similarity:s0": 24, "similarity:s3": 57})
    found = read("similarity", records)
    assert decision(found)["the_other_way"] is True
    assert found["top"]["strict"] == pytest.approx(0.95)
    assert (found["status"], found["reason"]) == (CANNOT_TELL, CEILING_REASON)


# ---------------------------------------------------------------------------
# does not move, and the floor
# ---------------------------------------------------------------------------


def test_an_interval_inside_0_15_either_way_with_the_base_above_the_floor_does_not_move() -> None:
    records = dial("similarity", {"similarity:s0": 30, "similarity:s3": 30})
    found = read("similarity", records)
    first = decision(found)
    assert -0.15 < first["low"] <= first["high"] < 0.15
    assert (found["status"], found["reason"]) == (DOES_NOT_MOVE, None)


def test_an_interval_that_reaches_0_15_is_not_inside_it() -> None:
    """The interval must lie inside the open (−0.15, 0.15).  Here it is [−0.050, 0.150]: the data
    do not rule out a change of 0.15, so it cannot tell."""
    records = dial("similarity", {"similarity:s0": 30,
                                  "similarity:s3": [*range(24), *range(30, 33)]})
    expected = bootstrap(records, "similarity:s0", "similarity:s3")
    assert abs(expected.high - 0.15) < 1e-9 and expected.low > -0.15
    found = read("similarity", records)
    assert (found["status"], found["reason"]) == (CANNOT_TELL, WIDE)


def test_below_the_floor_no_change_cannot_tell() -> None:
    records = dial("similarity", {"similarity:s0": 6, "similarity:s3": 6})
    found = read("similarity", records)
    assert found["base"]["strict"] == pytest.approx(0.1)
    assert (found["status"], found["reason"]) == (CANNOT_TELL, FLOOR_REASON)


def test_a_base_at_exactly_0_15_is_above_the_floor() -> None:
    records = dial("similarity", {"similarity:s0": 9, "similarity:s3": 9})
    found = read("similarity", records)
    assert found["base"]["strict"] == pytest.approx(0.15)
    assert found["status"] == DOES_NOT_MOVE


def test_below_the_floor_a_rise_at_the_top_is_still_top_easier() -> None:
    """As the probe read spread on gpt-5-nano (0.067 to 0.317): the floor turns only a reading
    of no change, never a top-easier one."""
    records = dial("spread", {"spread:p1": 4, "spread:p4": 19})
    found = read("spread", records)
    assert found["base"]["strict"] < 0.15
    assert found["status"] == TOP_EASIER


# ---------------------------------------------------------------------------
# not run, and what counts
# ---------------------------------------------------------------------------


def test_a_dial_without_its_pair_cannot_tell_not_run() -> None:
    records = dial("similarity")
    del records["similarity:s3"]
    found = read("similarity", records)
    assert (found["status"], found["reason"]) == (CANNOT_TELL, NOT_RUN)
    assert found["top"]["strict"] is None


def test_an_arm_short_of_a_seed_or_an_attempt_is_not_complete_so_not_run() -> None:
    """A dial is decided only on complete arms (section 5.4): sixty seeds, five attempts each,
    scored or labelled."""
    short_seed = dial("similarity")
    short_seed["similarity:s3"] = [r for r in short_seed["similarity:s3"]
                                   if r.seed != card_seeds()[-1]]
    assert read("similarity", short_seed)["status"] == CANNOT_TELL
    assert read("similarity", short_seed)["reason"] == NOT_RUN
    short_attempt = dial("similarity")
    short_attempt["similarity:s0"] = [r for r in short_attempt["similarity:s0"]
                                      if not (r.seed == card_seeds()[0] and r.attempt == 4)]
    assert read("similarity", short_attempt)["reason"] == NOT_RUN


def test_a_dial_with_a_control_and_no_control_arm_is_not_run() -> None:
    records = dial("block", {"block:k8": 54, "block:k64": 24})
    del records["block:k8+len(k64)"]
    found = read("block", records)
    assert (found["status"], found["reason"]) == (CANNOT_TELL, NOT_RUN)


def test_an_episode_with_an_instrument_label_leaves_the_denominator() -> None:
    """An instrument failure is not the model's: strict pass@1 is over the scored episodes, as
    the cards read it, and the arm is still complete."""
    records = dial("similarity", {"similarity:s0": 30, "similarity:s3": 30},
                   options={"similarity:s0": {"instrument": [(40, 0), (41, 1)]}})
    found = read("similarity", records)
    kept = cal.scored(records["similarity:s0"])
    assert len(kept) == 298
    assert found["base"]["strict"] == pytest.approx(cal.pass_at_1(kept))
    assert found["status"] == DOES_NOT_MOVE


def test_the_interval_is_the_cards_bootstrap_with_no_provenance_block() -> None:
    """A saturated arm is read, not refused: the cards' saturation refusal belongs to a call made
    with a provenance block, and the measurement makes none."""
    records = dial("block", {"block:k8": 60, "block:k64": 18, "block:k8+len(k64)": 60})
    found = read("block", records)
    for contrast in found["contrasts"]:
        expected = bootstrap(records, contrast["a"], contrast["b"])
        assert (contrast["delta"], contrast["low"], contrast["high"]) == pytest.approx(
            (expected.point, expected.low, expected.high), abs=1e-12)
    assert found["status"] == MOVES


def test_the_seeds_are_paired_not_pooled() -> None:
    """Both arms pass half their tasks, on opposite halves.  Pooled, the two rates are equal and
    the dial would read as still; paired, every task differs, the interval is wide, and it cannot
    tell."""
    records = dial("similarity", {"similarity:s0": range(30), "similarity:s3": range(30, 60)})
    found = read("similarity", records)
    first = decision(found)
    assert first["delta"] == pytest.approx(0.0, abs=1e-12)
    assert first["low"] < -0.15 and first["high"] > 0.15
    assert (found["status"], found["reason"]) == (CANNOT_TELL, WIDE)


def test_a_task_is_its_mean_over_its_attempts() -> None:
    """At ten seeds one attempt of five passes on the base and none on the top: Δ is 10 × 0.2 / 60,
    the mean of the per-task means, not a count of episodes."""
    records = dial("similarity", {"similarity:s0": 30, "similarity:s3": 30},
                   options={"similarity:s0": {"half": range(40, 50)}})
    found = read("similarity", records)
    assert decision(found)["delta"] == pytest.approx(10 * 0.2 / 60)


# ---------------------------------------------------------------------------
# the contrasts that decide, and those that are only reported
# ---------------------------------------------------------------------------


def test_baddata_is_decided_on_b0_to_b3_and_b1_b2_are_only_reported() -> None:
    """Ruling 17.  b1 and b2 drop hard and b3 not at all: the dial does not move, and the two
    drops are on the reading as reported contrasts that met the rule."""
    records = dial("baddata", {"baddata:b0": 54, "baddata:b1": 24, "baddata:b2": 24,
                               "baddata:b3": 54})
    found = read("baddata", records)
    assert (decision(found)["a"], decision(found)["b"]) == ("baddata:b0", "baddata:b3")
    assert found["status"] == DOES_NOT_MOVE
    reported = {(c["a"], c["b"]): c for c in role(found, "reported")}
    assert set(reported) == {("baddata:b0", "baddata:b1"), ("baddata:b0", "baddata:b2")}
    assert all(c["meets"] for c in reported.values())


def test_a_middle_level_never_decides() -> None:
    records = dial("similarity", {"similarity:s0": 54, "similarity:s1": 6, "similarity:s2": 6,
                                  "similarity:s3": 54})
    assert read("similarity", records)["status"] == DOES_NOT_MOVE
    records = dial("similarity", {"similarity:s0": 54, "similarity:s1": 54, "similarity:s2": 54,
                                  "similarity:s3": 24})
    assert read("similarity", records)["status"] == MOVES


@pytest.mark.parametrize("name", ["landed", "lagged"])
def test_the_own_tools_dials_are_read_on_their_own_tools_arms(name: str) -> None:
    a, b = DECISIONS[name]
    assert read(name, dial(name, {a: 54, b: 24}))["status"] == MOVES
    assert read(name, dial(name, {a: 24, b: 48}))["status"] == TOP_EASIER
    assert read(name, dial(name, {a: 30, b: 30}))["status"] == DOES_NOT_MOVE


def test_the_model_read_is_the_model_named() -> None:
    records = dial("similarity", model=HAIKU)
    found = read("similarity", records, model=HAIKU)
    assert found["model"] == HAIKU


# ---------------------------------------------------------------------------
# the verdict in words
# ---------------------------------------------------------------------------


def test_each_verdict_says_its_figures_in_words() -> None:
    """Section 5.2's sentences.  Prose is not pinned; the facts each carries are: the model,
    both rates and Δ for a move, the interval and the bound 0.15 for every reading, and the
    reason for a "cannot tell"."""
    moved = read("similarity", dial("similarity", {"similarity:s0": 54, "similarity:s3": 24}))
    first = decision(moved)
    for figure in ("0.900", "0.400", "0.500", three(first["low"]), three(first["high"])):
        assert figure in moved["words"], (figure, moved["words"])
    still = read("similarity", dial("similarity"))
    first = decision(still)
    for figure in ("0.15", three(first["low"]), three(first["high"])):
        assert figure in still["words"], (figure, still["words"])
    floor = read("similarity", dial("similarity", default=6))
    assert "floor" in floor["words"] or "0.15" in floor["words"]
    for found in (moved, still, floor):
        assert SHORT[LUNA] in found["words"] or LUNA in found["words"], found["words"]


def test_only_a_cannot_tell_carries_a_reason_and_it_is_one_of_the_four() -> None:
    cases = [
        dial("similarity", {"similarity:s0": 54, "similarity:s3": 24}),
        dial("similarity", {"similarity:s0": 24, "similarity:s3": 48}),
        dial("similarity"),
        dial("similarity", default=6),
        dial("similarity", {"similarity:s0": 24, "similarity:s3": 57}),
        dial("similarity", {"similarity:s0": range(36), "similarity:s3": range(36, 60)}),
    ]
    seen = set()
    for records in cases:
        found = read("similarity", records)
        assert found["status"] in STATUSES
        if found["status"] == CANNOT_TELL:
            assert found["reason"] in REASONS
            seen.add(found["reason"])
        else:
            assert found["reason"] is None
    assert seen == {FLOOR_REASON, CEILING_REASON, WIDE}
