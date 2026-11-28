"""D2.8: the gpt-5-nano bridge's replication check, printed in the bridge's own section and never
as a claim (spec section 2.4, ruling 8; Spec Knobs 11.3 as pre-registered).

The depth arms' tasks are the same in content at every generator (K-P6), seed for seed.  For each
depth arm, the bridge run's strict and leaky pass@1 are compared with the generator-0 gpt-5-nano
card's, **paired by seed**, with the cards' bootstrap (2,000 resamples, seed 20260922).  **Drift**
is a paired interval that excludes zero with a difference of at least 0.15.  It is reported as a
change in the model or its serving between the two runs, never as a dial's effect; it triggers
nothing.  The bridge is not a published card and counts toward no dial's status (section 5.5): its
statuses are printed under "bridge", apart from the current models'.

The outcome here is `tests/d2_tree.py`'s; the replication's made-up bridge records are on the
card's sixty seeds at five attempts, read against the generator-0 card's own records.
"""

from __future__ import annotations

import dataclasses
import json
import re
import statistics
from pathlib import Path
from typing import Any

import pytest

from poisson_tasks import calibration as cal
from tests import d2_tree
from tests.d2_support import (
    ARMS_OF,
    BOOTSTRAP_SEED,
    NANO,
    REPO,
    RESAMPLES,
    STATUSES,
    cli_in,
    measurement,
    package_copy,
    section,
    three,
)

DEPTH = ARMS_OF["depth"]
CLAIM_WORDS = re.compile(r"\b(moves|moved|top easier|does not move|did not move|harder|easier)\b",
                         re.IGNORECASE)


def archive_records() -> dict[str, list[cal.EpisodeRecord]]:
    """The generator-0 gpt-5-nano card's depth records, wherever the card is kept."""
    folder = REPO / "calibration" / "generator-0" / NANO
    if not folder.is_dir():
        folder = REPO / "calibration" / NANO
    out: dict[str, list[cal.EpisodeRecord]] = {}
    for row in cal.read_records(folder / "episodes.jsonl"):
        if row.arm_id in DEPTH:
            out.setdefault(row.arm_id, []).append(row)
    return out


def as_bridge(rows: list[cal.EpisodeRecord]) -> list[cal.EpisodeRecord]:
    """The same episodes as the bridge would record them: other task ids (generator "4"), the
    same seeds and outcomes."""
    return [dataclasses.replace(row, task_id=f"g4/{row.arm_id}/{row.seed}") for row in rows]


def expected(bridge: list[cal.EpisodeRecord], card: list[cal.EpisodeRecord], predicate: str
             ) -> cal.PairedDelta:
    return cal.paired_delta(cal.scored(bridge), cal.scored(card), resamples=RESAMPLES,
                            seed=BOOTSTRAP_SEED, predicate=predicate)


# ---------------------------------------------------------------------------
# the check
# ---------------------------------------------------------------------------


def test_the_check_is_every_depth_arm_on_both_predicates_paired_by_seed() -> None:
    card = archive_records()
    bridge = {arm: as_bridge(rows) for arm, rows in card.items()}
    rows = measurement().replication(bridge, card)
    assert [(row["arm"], row["predicate"]) for row in rows] == [
        (arm, predicate) for arm in DEPTH for predicate in ("strict", "leaky")]
    for row in rows:
        assert row["delta"] == pytest.approx(0.0, abs=1e-12)
        assert row["low"] == pytest.approx(0.0, abs=1e-12)
        assert row["high"] == pytest.approx(0.0, abs=1e-12)
        assert row["drift"] is False


def test_drift_is_an_interval_clear_of_zero_and_a_difference_of_0_15() -> None:
    """The bridge's depth:d3 passes every attempt (the card's passed 0.237); its depth:d2 differs
    by 0.177 with an interval that holds zero; and its depth:d1 fails one more task than the card
    did.  Bugs caught: drift called on size alone or on the interval alone; the pairing done
    by task id, which differs at every generator; the difference taken card less bridge."""
    card = archive_records()
    bridge = {arm: as_bridge(rows) for arm, rows in card.items()}
    bridge["depth:d3"] = [dataclasses.replace(row, strict=True, leaky=True, label="passed")
                          for row in bridge["depth:d3"]]
    # depth:d2 rearranged: every attempt passes at the 22 seeds the card passed least and fails
    # at the 11 it passed most, the rest as the card had them: a difference of 0.177 whose
    # interval holds zero, so no drift.
    rates = {seed: statistics.mean(r.strict for r in card["depth:d2"] if r.seed == seed)
             for seed in sorted({r.seed for r in card["depth:d2"]})}
    lowest = sorted(rates, key=lambda s: (rates[s], s))
    up, down = set(lowest[:22]), set(lowest[::-1][:11]) - set(lowest[:22])
    bridge["depth:d2"] = [
        dataclasses.replace(row, strict=True, leaky=True, label="passed") if row.seed in up
        else dataclasses.replace(row, strict=False, label="wrong_state") if row.seed in down
        else row for row in bridge["depth:d2"]]
    seed = next(row.seed for row in bridge["depth:d1"] if row.strict)
    bridge["depth:d1"] = [dataclasses.replace(row, strict=False, label="wrong_state")
                          if row.seed == seed and row.strict else row for row in bridge["depth:d1"]]
    rows = {(row["arm"], row["predicate"]): row
            for row in measurement().replication(bridge, card)}
    for (arm, predicate), row in rows.items():
        found = expected(bridge[arm], card[arm], predicate)
        assert (row["delta"], row["low"], row["high"]) == pytest.approx(
            (found.point, found.low, found.high), abs=1e-12), (arm, predicate)
        drift = not (found.low <= 0 <= found.high) and abs(found.point) >= 0.15 - 1e-9
        assert row["drift"] is drift, (arm, predicate)
    assert rows[("depth:d3", "strict")]["drift"] is True
    assert rows[("depth:d3", "strict")]["delta"] > 0
    wide = rows[("depth:d2", "strict")]
    assert abs(wide["delta"]) >= 0.15 and wide["low"] <= 0 <= wide["high"], wide
    assert wide["drift"] is False
    assert rows[("depth:d1", "strict")]["drift"] is False
    assert rows[("depth:d1", "strict")]["delta"] < 0


# ---------------------------------------------------------------------------
# where it is printed
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def tree(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return d2_tree.build(tmp_path_factory.mktemp("d2-bridge") / "calibration")


@pytest.fixture(scope="module")
def outcome(tree: Path) -> dict[str, Any]:
    return dict(measurement().analyze(tree))


def bridge_section(text: str) -> str:
    heads = [line for line in text.splitlines() if line.startswith("#")
             and "bridge" in line.lower()]
    assert heads, "no heading for the bridge"
    title = heads[0].lstrip("#").strip()
    return section(text, title)


def test_the_outcome_holds_the_check_and_the_bridges_statuses_apart(tree: Path,
                                                                    outcome: dict[str, Any]
                                                                    ) -> None:
    card = archive_records()
    bridge_rows = d2_tree.records_of(NANO)
    bridge = {arm: bridge_rows[arm] for arm in DEPTH}
    assert outcome["replication"] == json.loads(json.dumps(
        measurement().replication(bridge, card)))
    assert [entry["id"] for entry in outcome["bridge"]["models"]] == [NANO]
    assert outcome["bridge"]["models"][0]["role"] == "bridge"
    found = outcome["bridge"]["knobs"]["arguments"]["models"][NANO]
    assert found["status"] == "moves"
    for row in outcome["knobs"].values():
        assert NANO not in row["models"]


def test_the_page_prints_the_check_in_the_bridges_section_and_never_as_a_claim(
    outcome: dict[str, Any]
) -> None:
    """Bugs caught: the check printed among the current models' readings; a drift said as a dial
    that moved; the bridge's statuses mixed into a current model's section."""
    page = measurement().render_outcome(outcome)
    part = bridge_section(page)
    assert NANO in part
    for row in outcome["replication"]:
        assert row["arm"] in part
        assert three(row["delta"]) in part
    check = [line for line in part.splitlines() if any(arm in line for arm in DEPTH)]
    assert check, "no line of the check"
    assert not [line for line in check if CLAIM_WORDS.search(line)], check
    assert "moves" in part, "the bridge's own statuses are printed in its section"
    rest = page.replace(part, "")
    assert NANO not in rest
    assert "drift" not in rest.lower()


def test_the_cards_page_has_the_bridges_section_with_the_check(tree: Path, tmp_path: Path
                                                               ) -> None:
    """Spec section 2.4: the bridge is filed with its own page section and the replication
    check.  `card --page` over the filing's layout prints it there and nowhere else."""
    pkg = package_copy(tmp_path, cards=tree)
    target = tmp_path / "page.md"
    done = cli_in(pkg, ["card", "--page", "--out", str(target)], cwd=tmp_path)
    assert done.returncode == 0, done.stderr
    page = target.read_text(encoding="utf-8")
    part = bridge_section(page)
    for arm in DEPTH:
        assert arm in part, arm
    check = [line for line in part.splitlines() if any(arm in line for arm in DEPTH)]
    assert not [line for line in check if CLAIM_WORDS.search(line)], check
    assert "drift" not in page.replace(part, "").lower()


def test_no_status_of_the_bridges_is_a_current_models(outcome: dict[str, Any]) -> None:
    block = measurement().status_block(outcome)
    assert "replication" not in block["knobs"]
    for dial, row in block["knobs"].items():
        assert NANO not in row["models"], dial
    for row in block["bridge"]["knobs"].values():
        for cell in row["models"].values():
            assert cell["status"] in STATUSES
