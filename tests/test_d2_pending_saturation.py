"""Pending a decision (A2b yes/no 6): a version 2 card's block carries the cards' saturation bounds.

Spec section 3.2 keeps the cards' adjacent pairs "as today" (a pair excluded when a level is
saturated) and adds each level against the first (excluded when both are saturated on the same
side); both read the cards' bounds, 0.05 and 0.95 (`calibration.SATURATION_LOW`, `_HIGH`).  Section
3.7's analysis group names Δ*, the floor and the ceiling but not those bounds, so the block B2a
builds does not carry them, and every figure a card prints must be computed under its own block.
Read here: the block carries `saturation_low` 0.05 and `saturation_high` 0.95, and the card's pairs
are excluded by them.  A no has the card read the two from the package's constants, and this file
changes.
"""

from __future__ import annotations

from typing import Any

from tests.d2_support import (
    arm_records,
    card_seeds,
    card_v2,
    design_records,
    flat,
    tallies_of,
    v2_block,
)


def test_the_block_carries_the_cards_two_bounds() -> None:
    block = v2_block()
    assert block["saturation_low"] == 0.05 and block["saturation_high"] == 0.95


def test_the_pairs_are_excluded_by_the_blocks_bounds() -> None:
    """block:k16 passes 19 of 20 attempts (0.950, at the upper bound) and block:k8 all 20."""
    seeds = card_seeds(10)
    records = design_records({"block:k8": 10, "block:k32": 5}, seeds=seeds, attempts=2,
                             default=5)
    records["block:k16"] = arm_records("block:k16", 9, seeds=seeds, attempts=2, half=[9])
    block: dict[str, Any] = v2_block(seeds=seeds, attempts=2)
    artifact = card_v2().build(block, flat(records), tallies_of(records))
    adjacent = {(r["a"], r["b"]): r for r in artifact["dials"]["block"]["adjacent"]}
    assert adjacent[("block:k8", "block:k16")]["call"] == "excluded"
    against = {r["b"]: r for r in artifact["dials"]["block"]["against_first"]}
    assert against["block:k16"]["call"] == "excluded"  # 1.000 and 0.950: both high
    assert against["block:k32"]["call"] != "excluded"
