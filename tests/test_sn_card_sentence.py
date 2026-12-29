"""When two cards on your own tools compare, as the card says it.

**SN7.1**: a run's card says that two cards compare only when the tool file, the `[own]` settings
and the seeds are the same, in the words of `docs/own-tools.md`; an artifact with no plan's arms in
it renders as it always did.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

from poisson_tasks import calibration as cal
from tests.test_o2_card import artifact

REPO = Path(__file__).resolve().parents[1]
LEVELS = ("Within this card, levels compare with each other; across two cards, only when the tool "
          "file, the `[own]` settings and the seeds are the same.")
OLD_LEVELS = LEVELS.replace("the `[own]` settings", "the settings")


def test_sn7_1_which_two_cards_compare() -> None:
    old = artifact()
    run = dataclasses.replace(
        old, provenance=dataclasses.replace(old.provenance, arms=["faults:f0", "faults:f2"]))
    assert LEVELS in cal.card_claims(run).not_claimed
    assert f"- {LEVELS}" in cal.render_document(run, claims=True).splitlines()
    assert OLD_LEVELS in cal.card_claims(old).not_claimed
    page = (REPO / "docs" / "own-tools.md").read_text(encoding="utf-8")
    assert LEVELS[0].lower() + LEVELS[1:] in page
