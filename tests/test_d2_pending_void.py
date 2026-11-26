"""Pending a decision (A2b yes/no 7): a dial whose decision arm is void cannot tell, "not run".

Spec section 5.4: an arm whose instrument rate or share of calls cut at the completion cap is
above 0.02 is void (and one whose no-call share is above 0.10 where its base arm's is too); a dial
is decided only on complete arms, and a dial left without its pair is "cannot tell (not run)".
D2.2 names four reasons: floor, ceiling, wide interval, not run.  A void arm is complete but does
not count.  Read here: a dial whose decision or control arm is void (and not re-run) is "cannot
tell" with the reason "not run", its words naming the void arm.  A no adds a fifth reason, "void",
and this file changes.
"""

from __future__ import annotations

from pathlib import Path

from tests import d2_tree
from tests.d2_support import FOLDER, QWEN, card_folder, design_records, measurement, v2_block


def test_a_void_decision_arm_is_not_run(tmp_path: Path) -> None:
    root = d2_tree.build(tmp_path / "calibration", models=(), bridge=False)
    records = design_records({}, model=QWEN, seeds=d2_tree.SEEDS, attempts=d2_tree.ATTEMPTS,
                             options={"similarity:s3": {"instrument": [(50, 0), (51, 0)]}})
    card_folder(root / FOLDER[QWEN], records,
                v2_block(model=QWEN, seeds=d2_tree.SEEDS, attempts=d2_tree.ATTEMPTS))
    found = measurement().analyze(root)["knobs"]["similarity"]["models"][QWEN]
    assert (found["status"], found["reason"]) == ("cannot tell", "not run")
    assert "similarity:s3" in found["words"] and "void" in found["words"]
