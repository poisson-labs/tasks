"""A `calibration/` folder after the filing, made up, for the measurement's tests: three current
cards, the gpt-5-nano bridge and the generator-0 archive, each current card and the bridge built
by `card_v2` from made-up records on the card's sixty seeds at one attempt.

What each model's records make each dial read, by spec section 5.2 (`SCENARIO`), is chosen so
that the outcome exercises every part of section 5.5's rule: a dial that moves on one current
model and on none easier at its top (similarity: it loses "experimental"); one that moves on one
and is easier at its top on another (block: it does not); one that moves on the bridge alone
(arguments: it does not, the bridge counting toward nothing); one still on every model (spread);
and one with an arm missing on one model (timeouts on the open model: not run there).
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from tests.d2_support import (
    ALL_ARMS,
    ARCHIVE,
    FOLDER,
    HAIKU,
    LUNA,
    NANO,
    QWEN,
    REPO,
    card_folder,
    card_seeds,
    design_records,
    v2_block,
)

ATTEMPTS = 1
SEEDS = card_seeds(60)
PASSES: dict[str, dict[str, int]] = {
    LUNA: {"similarity:s0": 54, "similarity:s3": 24,
           "block:k8": 54, "block:k64": 24, "block:k8+len(k64)": 54},
    HAIKU: {"similarity:s0": 30, "similarity:s3": 30,
            "block:k8": 24, "block:k64": 48, "block:k8+len(k64)": 24},
    QWEN: {"similarity:s0": 6, "similarity:s3": 6},
    NANO: {"arguments:a2": 54, "arguments:a8": 24, "arguments:a2+len(a8)": 54},
}
MISSING = {QWEN: ("timeouts:o4",)}
SCENARIO = {
    "similarity": {LUNA: ("moves", None), HAIKU: ("does not move", None),
                   QWEN: ("cannot tell", "floor")},
    "block": {LUNA: ("moves", None), HAIKU: ("top easier", None), QWEN: ("does not move", None)},
    "arguments": {LUNA: ("does not move", None), HAIKU: ("does not move", None),
                  QWEN: ("does not move", None)},
    "spread": {LUNA: ("does not move", None), HAIKU: ("does not move", None),
               QWEN: ("does not move", None)},
    "timeouts": {LUNA: ("does not move", None), HAIKU: ("does not move", None),
                 QWEN: ("cannot tell", "not run")},
}
SHIPPED = {"similarity": True, "block": False, "arguments": False, "spread": False,
           "timeouts": False}
BRIDGE = {"arguments": ("moves", None)}


def records_of(model: str) -> dict[str, Any]:
    arms = [arm for arm in ALL_ARMS if arm not in MISSING.get(model, ())]
    return design_records(PASSES.get(model, {}), arms=arms, model=model, seeds=SEEDS,
                          attempts=ATTEMPTS)


def build(root: Path, *, models: tuple[str, ...] = (LUNA, HAIKU, QWEN), bridge: bool = True
          ) -> Path:
    for model in models:
        card_folder(root / FOLDER[model], records_of(model),
                    v2_block(model=model, seeds=SEEDS, attempts=ATTEMPTS))
    if bridge:
        card_folder(root / "bridge" / FOLDER[NANO], records_of(NANO),
                    v2_block(model=NANO, seeds=SEEDS, attempts=ATTEMPTS, role="bridge"))
    for name in ARCHIVE:
        shutil.copytree(REPO / "calibration" / name, root / "generator-0" / name)
    return root
