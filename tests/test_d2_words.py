"""D2.9: no rendered "does not move" or "did not move" without its interval and the 0.15 bound.

Spec section 5.2: "does not move" has to be shown, and it is said with the limitation that
travels with it: "did not move strict pass@1 by 0.15 or more on <model> (95% interval lo to hi);
a smaller change could not be told apart".  So wherever the reading renders either phrase (a
card, the outcome's page, the reason an experimental dial's label gives, `card --page`), the same
line carries an interval of two figures and the bound 0.15.  The scan reads every line of each
rendered text; each text is made from records where some dials do not move, so the phrase is
there to be checked.  The same scan holds the words the company uses for Tasks outside: no line
says "hidden checks".
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from poisson_tasks import arms
from tests import d2_tree
from tests.d2_support import (
    CANNOT_TELL,
    CURRENT,
    DOES_NOT_MOVE,
    FOLDER,
    HAIKU,
    LUNA,
    MOVES,
    QWEN,
    TOP_EASIER,
    card_v2,
    cli_in,
    design_records,
    flat,
    measured_status,
    measurement,
    package_copy,
    tallies_of,
    v2_block,
)

PHRASE = re.compile(r"\b(?:does|did) not move\b", re.IGNORECASE)
INTERVAL = re.compile(r"[-−]?\d\.\d{3}\s*(?:to|,|–|—)\s*[-−]?\d\.\d{3}")
BOUND = re.compile(r"(?<![\d.])0\.15(?![\d])")
OUTSIDE = re.compile(r"hidden checks?", re.IGNORECASE)


def offending(text: str) -> list[str]:
    return [line for line in text.splitlines()
            if PHRASE.search(line) and not (INTERVAL.search(line) and BOUND.search(line))]


def said(text: str) -> int:
    return sum(1 for line in text.splitlines() if PHRASE.search(line))


@pytest.fixture(scope="module")
def tree(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return d2_tree.build(tmp_path_factory.mktemp("d2-words") / "calibration")


@pytest.fixture(scope="module")
def outcome(tree: Path) -> dict[str, Any]:
    return dict(measurement().analyse(tree))


def test_a_card_says_does_not_move_only_with_its_interval_and_the_bound(tree: Path) -> None:
    import json

    for model in CURRENT:
        stored = json.loads((tree / FOLDER[model] / "artifact.json").read_text(encoding="utf-8"))
        document = card_v2().render(stored)
        assert said(document) > 0, model
        assert offending(document) == [], (model, offending(document))
        assert not OUTSIDE.search(document)


def test_a_small_card_says_it_the_same_way() -> None:
    seeds = d2_tree.SEEDS[:10]
    records = design_records({}, seeds=seeds, attempts=2, default=5)
    artifact = card_v2().build(v2_block(seeds=seeds, attempts=2), flat(records),
                               tallies_of(records))
    document = card_v2().render(artifact)
    assert said(document) > 0
    assert offending(document) == []


def test_the_outcomes_page_says_it_only_with_its_interval_and_the_bound(outcome: dict[str, Any]
                                                                       ) -> None:
    page = measurement().render_outcome(outcome)
    assert said(page) > 0
    assert offending(page) == [], offending(page)
    assert not OUTSIDE.search(page)


def test_each_readings_words_say_it_only_with_its_interval_and_the_bound(outcome: dict[str, Any]
                                                                        ) -> None:
    seen = 0
    for row in outcome["knobs"].values():
        for found in row["models"].values():
            if found["status"] == DOES_NOT_MOVE:
                seen += 1
                assert PHRASE.search(found["words"]), found["words"]
            assert offending(found["words"]) == [], found["words"]
    assert seen > 0


def test_an_experimental_dials_reason_says_it_only_with_its_interval_and_the_bound() -> None:
    found = arms.labels(measured_status({
        "timeouts": {LUNA: DOES_NOT_MOVE, HAIKU: DOES_NOT_MOVE, QWEN: DOES_NOT_MOVE},
        "ratelimits": {LUNA: DOES_NOT_MOVE, HAIKU: TOP_EASIER, QWEN: (CANNOT_TELL, "floor")},
        "baddata": {LUNA: MOVES, HAIKU: TOP_EASIER, QWEN: DOES_NOT_MOVE},
    }))
    for dial in ("timeouts", "ratelimits", "baddata"):
        reason = found.experimental[dial]
        assert said(reason) > 0, reason
        for part in re.split(r";\s*", reason):
            if PHRASE.search(part):
                assert INTERVAL.search(part) and BOUND.search(part), part


def test_the_cards_page_says_it_only_with_its_interval_and_the_bound(tree: Path, tmp_path: Path
                                                                     ) -> None:
    pkg = package_copy(tmp_path, cards=tree)
    target = tmp_path / "page.md"
    done = cli_in(pkg, ["card", "--page", "--out", str(target)], cwd=tmp_path)
    assert done.returncode == 0, done.stderr
    page = target.read_text(encoding="utf-8")
    assert said(page) > 0
    assert offending(page) == [], offending(page)
    assert not OUTSIDE.search(page)
