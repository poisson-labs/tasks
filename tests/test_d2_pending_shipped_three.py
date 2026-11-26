"""Pending a decision (A2b yes/no 5): how faults, history and shape are read on the new models.

Ruling 19: the three dials the probe shipped keep "shipped" whatever version 2 shows, and their
statuses on the new models are printed beside the probe's (spec section 5.5).  Section 5.1's table
gives contrasts for the nine only.  Read here: the three are read by the same three-way rule on the
probe's own contrasts (faults `f0` → `f4` with its control `f0+len(f4)` → `f4`; history `t0` →
`t2400`; shape `w1` → `w4`, its drop counted either way, with its control `w1+len(w4)` required to
differ from `w1` by less than 0.15, as the probe registered it), their statuses are on each card's
section, in the outcome and in `measured_0_5_0`, and they decide nothing.  A no gives the three
another reading, and this file changes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests import d2_tree
from tests.d2_support import ARMS_OF, CURRENT, STATUSES, design_records, measurement

THREE = ("faults", "history", "shape")


def read(dial: str, passes: dict[str, int]) -> dict[str, Any]:
    records = design_records(passes, arms=ARMS_OF[dial], default=30)
    return dict(measurement().read_dial(dial, records, model=CURRENT[0]))


def test_faults_is_read_on_its_contrast_and_its_control() -> None:
    assert read("faults", {"faults:f0": 54, "faults:f4": 24, "faults:f0+len(f4)": 54})[
        "status"] == "moves"
    assert read("faults", {"faults:f0": 54, "faults:f4": 24, "faults:f0+len(f4)": 24})[
        "status"] == "does not move"


def test_history_is_read_on_its_contrast() -> None:
    assert read("history", {"history:t0": 54, "history:t2400": 24})["status"] == "moves"


def test_shape_counts_its_drop_either_way_with_its_control_near_its_base() -> None:
    narrow = read("shape", {"shape:w1": 24, "shape:w4": 54, "shape:w1+len(w4)": 24})
    assert narrow["status"] == "moves"
    far = read("shape", {"shape:w1": 24, "shape:w4": 54, "shape:w1+len(w4)": 54})
    assert far["status"] != "moves"


@pytest.fixture(scope="module")
def outcome(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    root: Path = d2_tree.build(tmp_path_factory.mktemp("d2-three") / "calibration")
    return dict(measurement().analyse(root))


def test_the_three_are_in_the_outcome_and_the_block_and_stay_shipped(outcome: dict[str, Any]
                                                                     ) -> None:
    block = measurement().status_block(outcome)
    for dial in THREE:
        assert outcome["knobs"][dial]["shipped"] is True
        assert block["knobs"][dial]["shipped"] is True
        for model in CURRENT:
            assert outcome["knobs"][dial]["models"][model]["status"] in STATUSES
            assert block["knobs"][dial]["models"][model]["status"] in STATUSES


def test_each_card_carries_their_reading_too(tmp_path: Path) -> None:
    import json

    root = d2_tree.build(tmp_path / "calibration", models=(CURRENT[0],), bridge=False)
    folder = next(p for p in root.iterdir() if p.is_dir() and p.name != "generator-0")
    stored = json.loads((folder / "artifact.json").read_text(encoding="utf-8"))
    for dial in THREE:
        assert stored["dials"][dial]["measurement"]["status"] in STATUSES
