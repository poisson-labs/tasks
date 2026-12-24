"""Two things the docs say about what a number or a pass shows.

- **WS.1** the payments set's page says, under its table of settings, that passing `landed` or
  `lagged` shows there was no second refund, and not that the agent checked.
- **WS.2** the README's `depth` row gives gpt-5-nano's hardest level and its easiest: strict pass@1
  at d1, d5 and d8 as the published card's records have them, d5 the lowest of the card's levels
  and d8 the highest.  `docs/knobs-and-arms.md` gives the same figures.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SET = REPO / "sets" / "payments-back-office" / "README.md"
CARD = REPO / "calibration" / "gpt-5-nano-2025-08-07" / "artifact.json"
A_PASS = ("Passing `landed` or `lagged` shows that there was no second refund, and does not show "
          "that the agent checked.")


def test_ws_1_the_sets_page_says_what_passing_landed_or_lagged_shows() -> None:
    text = SET.read_text(encoding="utf-8")
    section = text[text.index("\n## The eleven settings\n"):]
    section = section[:section.index("\n## ", 5)]
    assert A_PASS in section[section.index("| `depth:d2` |"):]


def test_ws_2_the_readmes_depth_row_has_the_cards_lowest_and_highest_level() -> None:
    cells = json.loads(CARD.read_text(encoding="utf-8"))["cells"]
    depth = {cell["arm_id"].partition(":")[2]: f"{cell['pass_at_1']:.3f}" for cell in cells
             if re.fullmatch(r"depth:d\d+", cell["arm_id"])}
    assert min(depth, key=lambda level: depth[level]) == "d5", depth
    assert max(depth, key=lambda level: depth[level]) == "d8", depth
    rows = {}
    for page in ("README.md", "docs/knobs-and-arms.md"):
        (rows[page],) = [line for line in (REPO / page).read_text(encoding="utf-8").splitlines()
                         if line.startswith("| `depth` | how many chained calls")]
    said = rows["README.md"]
    assert f"from {depth['d1']} at d1 to {depth['d5']} at d5" in said, said
    assert re.search(rf"easiest at d8,? \(?(at )?{re.escape(depth['d8'])}\b", said), said
    for level in ("d1", "d5", "d8"):
        assert f"{depth[level]} at {level}" in rows["docs/knobs-and-arms.md"], level
