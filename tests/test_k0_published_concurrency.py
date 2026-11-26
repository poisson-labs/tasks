"""Neither published card carries a concurrency.

The card prints the run's concurrency with every time figure, and a provenance block without
one prints *not recorded*.  Both published runs went through the runner with no declared limit
on episodes at once, and neither wrote down how many ran together; neither card recorded any
time either.  So neither gains a concurrency when the cards are re-committed with their new
figures: a number read back from the code's default would be a claim the run never made.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

# Retrofitted 2026-11-26 for 0.5.0 (spec section 3.5, ruling 11): the two published runs of this
# file are the generator-0 cards, which the filing session moves to `calibration/generator-0/`;
# they are read there once that folder exists.  The version 2 cards record their concurrency.
_ROOT = Path(__file__).resolve().parent.parent / "calibration"
CARDS = _ROOT / "generator-0" if (_ROOT / "generator-0").is_dir() else _ROOT
FOLDERS = sorted(path.parent.name for path in CARDS.glob("*/artifact.json"))


@pytest.mark.parametrize("folder", FOLDERS)
def test_k0_7_neither_published_card_records_a_concurrency(folder: str) -> None:
    stored = json.loads((CARDS / folder / "artifact.json").read_text(encoding="utf-8"))
    assert len(FOLDERS) == 2
    assert "concurrency" not in stored["provenance"]
