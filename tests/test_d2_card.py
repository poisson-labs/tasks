"""D2.1: the version 2 card's sections, for every dial (spec section 3.2).

A version 2 card is built from its provenance block, its records and its instrument tally
(`card_v2.build`), and rendered as a document (`card_v2.render`).  For every dial on the card it
holds, as spec section 3.2 lists them:

* **the level table**: strict and leaky pass@1, each with its task-clustered 95% interval, the
  no-call share, the instrument share, the share of model calls cut at the completion cap (new in
  version 2), and model calls, tokens, dollars and seconds per episode;
* **adjacent pairs**, under the cards' two-clause rule, a pair excluded when either level is
  saturated, as today;
* **each level against the first**, paired, under the same rule, a pair excluded only when both
  levels are saturated on the same side;
* **the dial's own columns**, read from the fields every record of that dial carries;
* **the measurement block** for each of the nine experimental dials: the dial read by the rule
  of section 5.2 on this card's own records (`measurement.read_dial`);
* on spread, **the diagnostic line**: the share of each level's episodes whose first entry code
  was right, joined an empty answer's marker, kept filler, was something else or was never sent.
  It decides nothing.

Every row's `delta` is its `a` arm's strict pass@1 minus its `b` arm's, as the cards' adjacent
pairs and the measurement read it.  The own-tools arms are reported in their own part of the
card, never pooled with or compared against the built-in arms (section 3.1).

The card here is every arm of the design on ten of the card's seeds at two attempts, so it builds
in seconds; nothing it holds depends on the size.  Tests pin structure and facts, never prose: a
dial's section in the document is found by its heading, and each figure by its three decimals.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from typing import Any

import pytest

from poisson_tasks import calibration as cal
from tests.d2_support import (
    ALL_ARMS,
    ARMS_OF,
    DIAL_COLUMNS,
    DIAL_ORDER,
    LEVEL_KEYS,
    LUNA,
    NINE,
    OWN_DIALS,
    PAIR_KEYS,
    card_seeds,
    card_v2,
    control_arms,
    design_records,
    flat,
    measurement,
    plain_arms,
    section,
    tallies_of,
    three,
    v2_block,
)

SEEDS = card_seeds(10)
ATTEMPTS = 2
PASSES: dict[str, Any] = {
    "depth:d1": 10, "depth:d8": 2, "similarity:s0": 9, "similarity:s3": 3,
    "block:k8": 10, "block:k16": 10, "block:k64": 0, "block:k8+len(k64)": 10,
    "spread:p1": 5, "spread:p4": 8, "baddata:b0": 6, "baddata:b3": 6,
    "landed:l0": 10, "landed:l1": 4, "lagged:g0": 7, "lagged:g1": 7,
}
OPTIONS: dict[str, dict[str, Any]] = {
    "history:t2400": {"cut": [0, 1, 2]},
    "faults:f4": {"no_call": [8, 9]},
    "timeouts:o2": {"instrument": [(9, 1)]},
    "arguments:a4": {"leaky_only": [6, 7]},
}


@pytest.fixture(scope="module")
def made() -> dict[str, Any]:
    records = design_records(PASSES, seeds=SEEDS, attempts=ATTEMPTS, default=5, options=OPTIONS)
    block = v2_block(seeds=SEEDS, attempts=ATTEMPTS)
    tallies = tallies_of(records)
    artifact = card_v2().build(block, flat(records), tallies)
    return {"records": records, "block": block, "tallies": tallies, "artifact": artifact,
            "document": card_v2().render(artifact)}


def dials(made: dict[str, Any]) -> dict[str, Any]:
    return dict(made["artifact"]["dials"])


def rows_of(made: dict[str, Any], dial: str) -> dict[str, dict[str, Any]]:
    return {row["arm"]: dict(row) for row in dials(made)[dial]["levels"]}


def scored(made: dict[str, Any], arm: str) -> list[cal.EpisodeRecord]:
    return cal.scored(made["records"][arm])


def interval(rows: Sequence[cal.EpisodeRecord], statistic: Any, block: dict[str, Any]
             ) -> list[float]:
    low, high = cal.cluster_bootstrap(rows, statistic, resamples=block["bootstrap_resamples"],
                                      seed=block["bootstrap_seed"])
    return [low, high]


# ---------------------------------------------------------------------------
# the artifact
# ---------------------------------------------------------------------------


def test_the_artifact_is_version_2_and_carries_its_block_as_given(made: dict[str, Any]) -> None:
    artifact = made["artifact"]
    assert artifact["card_version"] == 2
    assert artifact["provenance"] == made["block"]


def test_every_dial_has_a_section_in_the_designs_order_with_the_own_tools_dials_last(
    made: dict[str, Any]
) -> None:
    """Bugs caught: a dial left out (a middle-level dial, or one of the own-tools two); the
    distractor dial given a section the design does not run; the own-tools dials pooled among the
    built-in ones or marked as built-in."""
    assert tuple(dials(made)) == DIAL_ORDER
    assert "distractor" not in dials(made)
    for dial, part in dials(made).items():
        assert part["own_tools"] is (dial in OWN_DIALS), dial


def test_the_artifact_lists_a_cell_per_arm_as_every_card_does(made: dict[str, Any]) -> None:
    """Every card's artifact has `cells`, one per arm with the arm's model and pass rates, which
    the readers of a published card (its claims, `card`'s rows, `card --published`'s tamper
    check) read.  A version 2 artifact keeps them, in the design's order, with the same figures
    as its dials' level tables."""
    cells = made["artifact"]["cells"]
    assert [cell["arm_id"] for cell in cells] == list(made["block"]["arms"])
    rows = {row["arm"]: row for part in dials(made).values() for row in part["levels"]}
    for cell in cells:
        assert cell["model"] == LUNA
        row = rows[cell["arm_id"]]
        assert cell["pass_at_1"] == pytest.approx(row["strict"])
        assert cell["pass_at_1_interval"] == pytest.approx(row["strict_interval"])
        assert cell["leaky_at_1"] == pytest.approx(row["leaky"])
        assert cell["leaky_at_1_interval"] == pytest.approx(row["leaky_interval"])


@pytest.mark.parametrize("dial", DIAL_ORDER)
def test_the_level_table_has_a_row_per_arm_with_every_column(made: dict[str, Any], dial: str
                                                             ) -> None:
    """Bugs caught: an arm of the dial missing, or a control arm put among the levels; a column
    missing; strict or leaky not the scored episodes' pass@1, or its interval not the cards'
    task-clustered bootstrap at the block's resamples and seed."""
    rows = rows_of(made, dial)
    assert list(rows) == [*plain_arms(dial), *control_arms(dial)]
    block = made["block"]
    for arm, row in rows.items():
        assert set(LEVEL_KEYS) <= set(row), (arm, sorted(set(LEVEL_KEYS) - set(row)))
        assert row["control"] is ("+" in arm), arm
        kept = scored(made, arm)
        assert row["strict"] == pytest.approx(cal.pass_at_1(kept)), arm
        assert row["leaky"] == pytest.approx(cal._leaky_at_1(kept)), arm
        assert row["strict_interval"] == pytest.approx(interval(kept, cal.pass_at_1, block)), arm
        assert row["leaky_interval"] == pytest.approx(interval(kept, cal._leaky_at_1, block)), arm


def test_the_shares_are_the_episodes_and_calls_they_count(made: dict[str, Any]) -> None:
    """No-call share over the scored episodes; instrument share as the cards read it, the tally
    counted; the length-stop share over the model calls (new in version 2).  Bugs caught: the
    length-stop share left out or always zero, or counted over episodes; the instrument share
    reading only the records; a no-call share counting a failed episode with calls."""
    cut = rows_of(made, "history")["history:t2400"]
    rows = scored(made, "history:t2400")
    calls = sum(row.turns for row in rows)
    assert cut["length_stop_share"] == pytest.approx(sum(r.length_stops or 0 for r in rows) / calls)
    assert cut["length_stop_share"] > 0
    assert rows_of(made, "history")["history:t0"]["length_stop_share"] == 0
    silent = rows_of(made, "faults")["faults:f4"]
    assert silent["no_call_share"] == pytest.approx(4 / 20)
    labelled = rows_of(made, "timeouts")["timeouts:o2"]
    assert labelled["instrument_share"] == pytest.approx(
        cal.instrument_rate(made["records"]["timeouts:o2"], made["tallies"]["timeouts:o2"]))
    assert labelled["instrument_share"] > 0
    assert rows_of(made, "timeouts")["timeouts:o0"]["instrument_share"] == 0


def test_calls_tokens_dollars_and_seconds_are_per_episode(made: dict[str, Any]) -> None:
    """Every made-up episode costs 1,000 prompt, 200 cached and 300 completion tokens and takes 4
    or 5 seconds; dollars are at the block's own rates.  Model calls differ by episode, so their
    per-episode figure is the mean."""
    entry = made["block"]["models"][0]
    each = (1000 * entry["input_rate"] + 200 * entry["cached_input_rate"]
            + 300 * entry["output_rate"]) / 1_000_000
    for arm in ("depth:d1", "faults:f4", "landed:l1"):
        row = rows_of(made, arm.split(":")[0])[arm]
        kept = scored(made, arm)
        assert row["model_calls"] == pytest.approx(statistics.mean(r.turns for r in kept)), arm
        assert row["tokens"] == pytest.approx(1500), arm
        assert row["dollars"] == pytest.approx(each), arm
        assert row["seconds"] == pytest.approx(4.5), arm


@pytest.mark.parametrize("dial", DIAL_ORDER)
def test_each_dial_carries_its_own_columns_and_no_others(made: dict[str, Any], dial: str
                                                         ) -> None:
    """Bugs caught: a dial's column missing (gave up after a fault on timeouts, read again on
    lagged, duplicate writes on landed, history's first-request tokens); another dial's column
    shown on it; a share counted over episodes that do not carry the figure."""
    part = dials(made)[dial]
    assert tuple(part["columns"]) == DIAL_COLUMNS.get(dial, ()), dial
    for arm, row in rows_of(made, dial).items():
        kept = scored(made, arm)
        for column in part["columns"]:
            values = [getattr(r, column) for r in kept if getattr(r, column) is not None]
            if column == "first_request_prompt_tokens":
                expected: Any = statistics.median(values) if values else None
            else:
                expected = (sum(1 for v in values if v) / len(values)) if values else None
            assert row[column] == pytest.approx(expected) if expected is not None \
                else row[column] is None, (arm, column, row[column], expected)


# ---------------------------------------------------------------------------
# the pairs
# ---------------------------------------------------------------------------


def called(delta: cal.PairedDelta, star: float) -> str:
    excludes = not (delta.low <= 0 <= delta.high)
    return cal.DISTINGUISHABLE if excludes and abs(delta.point) >= star else cal.TOO_SMALL


@pytest.mark.parametrize("dial", DIAL_ORDER)
def test_adjacent_levels_are_paired_under_the_cards_rule(made: dict[str, Any], dial: str) -> None:
    part = dials(made)[dial]
    plain = plain_arms(dial)
    assert [(row["a"], row["b"]) for row in part["adjacent"]] == list(zip(plain, plain[1:]))
    block = made["block"]
    for row in part["adjacent"]:
        assert set(PAIR_KEYS) <= set(row), row
        rates = [cal.pass_at_1(scored(made, arm)) for arm in (row["a"], row["b"])]
        if any(rate in (0.0, 1.0) for rate in rates):
            assert row["call"] == "excluded", row
            continue
        if row["call"] == "excluded":
            continue  # saturated under the block's bounds, which are not 0 and 1
        delta = cal.paired_delta(scored(made, row["a"]), scored(made, row["b"]),
                                 resamples=block["bootstrap_resamples"],
                                 seed=block["bootstrap_seed"])
        assert (row["delta"], row["low"], row["high"]) == pytest.approx(
            (delta.point, delta.low, delta.high)), row
        assert row["call"] == called(delta, block["delta_star"]), row


@pytest.mark.parametrize("dial", DIAL_ORDER)
def test_each_level_is_paired_against_the_first(made: dict[str, Any], dial: str) -> None:
    """Bugs caught: the table missing on built-in dials (it was built for own-tools cards only);
    a level paired against its neighbour; a pair excluded when only one level is saturated."""
    part = dials(made)[dial]
    plain = plain_arms(dial)
    assert [(row["a"], row["b"]) for row in part["against_first"]] == [
        (plain[0], arm) for arm in plain[1:]]
    block = made["block"]
    for row in part["against_first"]:
        assert set(PAIR_KEYS) <= set(row), row
        rates = [cal.pass_at_1(scored(made, arm)) for arm in (row["a"], row["b"])]
        if (rates[0] == rates[1] == 1.0) or (rates[0] == rates[1] == 0.0):
            assert row["call"] == "excluded", row
            continue
        if rates[0] in (0.0, 1.0) or rates[1] in (0.0, 1.0):
            assert row["call"] != "excluded", row
        if row["call"] == "excluded":
            continue
        delta = cal.paired_delta(scored(made, row["a"]), scored(made, row["b"]),
                                 resamples=block["bootstrap_resamples"],
                                 seed=block["bootstrap_seed"])
        assert (row["delta"], row["low"], row["high"]) == pytest.approx(
            (delta.point, delta.low, delta.high)), row
        assert row["call"] == called(delta, block["delta_star"]), row


def test_one_saturated_level_is_still_paired_against_the_first(made: dict[str, Any]) -> None:
    """block:k8 passes everything and block:k64 nothing: against the first the pair is read (the
    two are saturated on opposite sides); as neighbours k32 and k64 are excluded."""
    found = {row["b"]: row for row in dials(made)["block"]["against_first"]}
    assert found["block:k64"]["call"] != "excluded"
    assert found["block:k64"]["delta"] == pytest.approx(1.0)
    assert found["block:k16"]["call"] == "excluded"  # both at 1.0
    adjacent = {(row["a"], row["b"]): row for row in dials(made)["block"]["adjacent"]}
    assert adjacent[("block:k32", "block:k64")]["call"] == "excluded"


# ---------------------------------------------------------------------------
# the measurement block, and spread's line
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("dial", DIAL_ORDER)
def test_each_of_the_nine_carries_its_measurement_read_on_this_cards_records(
    made: dict[str, Any], dial: str
) -> None:
    part = dials(made)[dial]
    if dial == "depth":
        assert part["measurement"] is None
        return
    if dial not in NINE:
        return  # faults, history and shape: tests/test_d2_pending_shipped_three.py
    expected = measurement().read_dial(dial, made["records"], model=LUNA, seeds=SEEDS,
                                       attempts=ATTEMPTS)
    assert part["measurement"] == expected


def test_spread_carries_the_share_of_each_first_entry_code_per_level(made: dict[str, Any]) -> None:
    """A check that the fix to spread's base task took (spec section 4.4).  Bugs caught: the line
    missing; a code missing from the shares; shares over every episode rather than the scored
    ones; the line on another dial."""
    part = dials(made)["spread"]
    shares = part["first_entry_code"]
    assert list(shares) == list(plain_arms("spread"))
    for arm, by_code in shares.items():
        assert list(by_code) == list(cal.FIRST_ENTRY_CODES), arm
        kept = scored(made, arm)
        for code, share in by_code.items():
            assert share == pytest.approx(sum(1 for r in kept if r.first_entry_code == code)
                                          / len(kept)), (arm, code)
        assert sum(by_code.values()) == pytest.approx(1.0)
    for dial, other in dials(made).items():
        if dial != "spread":
            assert other.get("first_entry_code") in (None, {}), dial


# ---------------------------------------------------------------------------
# the document
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("dial", DIAL_ORDER)
def test_the_document_has_a_section_per_dial_holding_its_facts(made: dict[str, Any], dial: str
                                                               ) -> None:
    """Bugs caught: a dial's section missing from the document, or a figure of its tables left
    out of it (each strict and leaky rate, each length-stop share, each pair's delta, the
    measurement's interval)."""
    text = section(made["document"], dial)
    part = dials(made)[dial]
    for row in part["levels"]:
        assert f"`{row['arm']}`" in text, row["arm"]
        for key in ("strict", "leaky", "length_stop_share"):
            assert three(row[key]) in text, (row["arm"], key)
        low, high = row["strict_interval"]
        assert three(low) in text and three(high) in text, row["arm"]
    for row in (*part["adjacent"], *part["against_first"]):
        if row["call"] != "excluded":
            assert three(row["delta"]) in text, row
    if part["measurement"] is not None:
        found = part["measurement"]
        assert found["status"] in text, dial
        first = next(c for c in found["contrasts"] if c["role"] == "decision")
        assert three(first["low"]) in text and three(first["high"]) in text, dial


def test_spreads_section_says_each_first_entry_codes_share(made: dict[str, Any]) -> None:
    text = section(made["document"], "spread")
    for code in cal.FIRST_ENTRY_CODES:
        assert code in text, code
    for by_code in dials(made)["spread"]["first_entry_code"].values():
        for share in by_code.values():
            assert three(share) in text


def test_the_own_tools_arms_are_in_a_part_of_their_own_and_nothing_is_pooled(
    made: dict[str, Any]
) -> None:
    """Spec section 3.1: the own-tools arms are a different kind of task and are reported in their
    own section of the card.  Bugs caught: landed or lagged among the built-in dials; an own-tools
    arm named in a built-in dial's section or the other way; a pair across the two kinds."""
    lines = made["document"].splitlines()
    heads = [(index, line) for index, line in enumerate(lines) if line.startswith("#")]

    def first_heading(dial: str) -> tuple[int, int]:
        for index, line in heads:
            words = line.lstrip("#").strip().strip("`")
            if words == dial or words.startswith(dial + " ") or words.startswith(dial + ":"):
                return index, len(line) - len(line.lstrip("#"))
        raise AssertionError(dial)

    built_in = [first_heading(d) for d in DIAL_ORDER if d not in OWN_DIALS]
    own = [first_heading(d) for d in OWN_DIALS]
    assert max(i for i, _ in built_in) < min(i for i, _ in own)
    own_depth = own[0][1]
    between = [line for index, line in heads
               if max(i for i, _ in built_in) < index < min(i for i, _ in own)
               and len(line) - len(line.lstrip("#")) < own_depth]
    assert between, "no heading of its own above the own-tools dials"
    own_arms = {arm for dial in OWN_DIALS for arm in ARMS_OF[dial]}
    for dial in DIAL_ORDER:
        text = section(made["document"], dial)
        others = own_arms if dial not in OWN_DIALS else set(ALL_ARMS) - own_arms
        assert not [arm for arm in others if f"`{arm}`" in text], dial
    for part in dials(made).values():
        for row in (*part["adjacent"], *part["against_first"]):
            assert (row["a"] in own_arms) == (row["b"] in own_arms), row
