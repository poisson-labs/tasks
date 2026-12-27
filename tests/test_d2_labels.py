"""D2.5: the labels follow from `knob_status.json`, so the filing session changes data, not code.

Spec sections 3.8 and 5.5, rulings 18 and 19:

* `arms.EXPERIMENTAL_KNOBS`, `arms.SHIPPED_KNOBS`, `init`'s menus and the recipes are computed
  from the status table (`arms.labels(status)`, and the module's constants from
  `labels(knob_status())`).  With today's file they are 0.4.2's, exactly, but for the reason of the
  five dials measured once since, in a run that is not published (after 0.6.1).
* **A dial loses "experimental"** when, in the table's `measured_0_5_0` block, it moves on at
  least one of the three current models and is easier at its top on none.  It then joins
  `SHIPPED_KNOBS`, `init`'s menu leads with it, and its recipe is offered (similarity and block:
  `tool-choice`; spread and arguments: `reading-and-filling`).
* **Otherwise it stays experimental**, its reason in words now what was measured on each model;
  the reason a dial has with no measurement leaves every label it was on.
* **faults, history and shape keep "shipped"** whatever the block says (ruling 19); the
  distractor dial, not on version 2, keeps its label and reason (ruling 10).
* **The gpt-5-nano bridge counts toward nothing.**  **Nothing is removed**: a dial that moves on
  no model stays in the generator, its arms usable by id.

The made-up status tables are `tests/d2_support.measured_status`'s: the probe's file with a
`measured_0_5_0` block whose dials read as each test says.  The last test copies the package with
such a file in it and runs `init`'s functions there, as a user's install would.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from poisson_tasks import arms
from poisson_tasks.knobs import _KNOBS
from tests.d2_support import (
    ARMS_OF,
    CANNOT_TELL,
    CURRENT,
    DIAL_ORDER,
    DOES_NOT_MOVE,
    FLOOR_REASON,
    HAIKU,
    LUNA,
    MOVES,
    QWEN,
    SHORT,
    TOP_EASIER,
    measured_status,
    package_copy,
    python_in,
)

EXPERIMENTAL_AT_0_4_2 = {
    "distractor": "it did not make tasks harder for either calibrated model",
    "timeouts": "it was measured once, unpublished, on a model since shut down",
    "ratelimits": "it was measured once, unpublished, on a model since shut down",
    "landed": "it was measured once, unpublished, on a model since shut down",
    "baddata": "it was measured once, unpublished, on a model since shut down",
    "lagged": "it was measured once, unpublished, on a model since shut down",
}
SHIPPED_AT_0_4_2 = ("faults", "history", "shape")
OFFERED_AT_0_4_2 = ["first-look", "error-recovery", "long-sessions", "planning", "profile", "card"]
MEASURES_AT_0_4_2 = [*OFFERED_AT_0_4_2, "own", "custom"]
KNOB_MENU_AT_0_4_2 = (
    ("depth", "depth: how many chained steps away the goal is", ""),
    ("distractor", "distractor (experimental): how many of the sixteen tools are irrelevant",
     "it did not make tasks harder for either calibrated model"),
    ("timeouts", "timeouts (experimental): how many calls on the way time out, nothing landing, "
     "and must be made again", "it was measured once, unpublished, on a model since shut down"),
    ("ratelimits", "ratelimits (experimental): how many calls on the way are rate limited, with "
     "a retry-after, and must be made again",
     "it was measured once, unpublished, on a model since shut down"),
    ("baddata", "baddata (experimental): how little a read that says ok and is wrong gives away, "
     "the same read made again being right",
     "it was measured once, unpublished, on a model since shut down"),
)
"""0.4.2's values, typed here from its source, with the later reason of the five measured once."""
UNMEASURED = "it was measured once, unpublished, on a model since shut down"
STILL = {model: DOES_NOT_MOVE for model in CURRENT}


def labels(statuses: dict[str, Any], **bridge: Any) -> Any:
    return arms.labels(measured_status(statuses, **bridge))


def offered(found: Any) -> list[str]:
    return [name for name, recipe in found.recipes.items() if recipe.offered]


# ---------------------------------------------------------------------------
# today's file
# ---------------------------------------------------------------------------


def test_the_labels_are_computed_from_the_status_table_through_one_public_function() -> None:
    assert "labels" in arms.__all__
    found = arms.labels(arms.knob_status())
    assert tuple(found.shipped) == tuple(arms.SHIPPED_KNOBS)
    assert dict(found.experimental) == dict(arms.EXPERIMENTAL_KNOBS)
    assert list(found.experimental) == list(arms.EXPERIMENTAL_KNOBS)
    assert dict(found.recipes) == dict(arms.RECIPES)


def test_with_todays_file_every_label_is_0_4_2s_exactly() -> None:
    """Bugs caught: a derivation that reorders the experimental table or rewords a reason; a
    shipped list built from another source than the probe's record; a recipe offered or dropped;
    `init`'s menus moved by the derivation itself."""
    from poisson_tasks.cli import _init

    found = arms.labels({k: v for k, v in arms.knob_status().items() if k != "measured_0_5_0"})
    assert tuple(found.shipped) == SHIPPED_AT_0_4_2
    assert list(found.experimental.items()) == list(EXPERIMENTAL_AT_0_4_2.items())
    assert offered(found) == OFFERED_AT_0_4_2
    assert dict(found.recipes) == dict(arms.recipe_table(SHIPPED_AT_0_4_2))
    if "measured_0_5_0" not in arms.knob_status():
        assert tuple(arms.SHIPPED_KNOBS) == SHIPPED_AT_0_4_2
        assert list(arms.EXPERIMENTAL_KNOBS.items()) == list(EXPERIMENTAL_AT_0_4_2.items())
        assert [entry[0] for entry in _init._measures()] == MEASURES_AT_0_4_2
        assert tuple(_init.KNOBS) == KNOB_MENU_AT_0_4_2


# ---------------------------------------------------------------------------
# a dial that moves
# ---------------------------------------------------------------------------


def test_a_dial_that_moves_on_one_current_model_and_is_easier_on_none_ships() -> None:
    """Similarity moves on gpt-6-luna and does not move on the other two.  Bugs caught: all
    three models required; a "does not move" counted against it; its recipe left waiting; the
    shipped list out of the generator's knob order."""
    found = labels({"similarity": {LUNA: MOVES, HAIKU: DOES_NOT_MOVE, QWEN: DOES_NOT_MOVE}})
    assert tuple(found.shipped) == ("similarity", "faults", "history", "shape")
    assert list(found.shipped) == [knob for knob in _KNOBS if knob in found.shipped]
    choice = found.recipes["tool-choice"]
    assert choice.offered and tuple(choice.waiting) == ("block",)
    assert {arm.split(":")[0] for arm in choice.arms} == {"similarity"}
    assert "similarity" not in found.recipes["profile"].waiting
    assert offered(found) == ["first-look", "tool-choice", "error-recovery", "long-sessions",
                              "planning", "profile", "card"]


def test_a_dial_that_moves_on_one_model_and_is_easier_at_its_top_on_another_does_not_ship(
) -> None:
    found = labels({"similarity": {LUNA: MOVES, HAIKU: TOP_EASIER, QWEN: DOES_NOT_MOVE}})
    assert "similarity" not in found.shipped
    assert not found.recipes["tool-choice"].offered


def test_cannot_tell_on_the_other_models_does_not_stop_a_dial_that_moves() -> None:
    found = labels({"spread": {LUNA: (CANNOT_TELL, FLOOR_REASON), HAIKU: MOVES,
                               QWEN: (CANNOT_TELL, "not run")}})
    assert "spread" in found.shipped
    reading = found.recipes["reading-and-filling"]
    assert reading.offered and tuple(reading.waiting) == ("arguments",)


@pytest.mark.parametrize("dial", ["timeouts", "ratelimits", "landed", "baddata", "lagged"])
def test_an_experimental_dial_that_moves_loses_the_word(dial: str) -> None:
    found = labels({dial: {QWEN: MOVES, LUNA: DOES_NOT_MOVE, HAIKU: DOES_NOT_MOVE}})
    assert dial in found.shipped
    assert dial not in found.experimental
    assert list(found.shipped) == [knob for knob in _KNOBS if knob in found.shipped]


# ---------------------------------------------------------------------------
# a dial that does not
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("dial", ["timeouts", "ratelimits", "landed", "baddata", "lagged"])
def test_a_dial_that_stays_experimental_says_what_was_measured_on_each_model(dial: str) -> None:
    """Bugs caught: the reason of a dial not measured left on one that has been; a model
    left out of the reason; a "does not move" said without its interval or the 0.15 bound
    (D2.9); the reason a "cannot tell" carries left out."""
    table = measured_status({dial: {LUNA: DOES_NOT_MOVE, HAIKU: TOP_EASIER,
                                    QWEN: (CANNOT_TELL, FLOOR_REASON)}})
    found = arms.labels(table)
    assert dial not in found.shipped
    reason = found.experimental[dial]
    assert UNMEASURED not in reason
    for model in CURRENT:
        assert SHORT[model] in reason or model in reason, (model, reason)
    cells = table["measured_0_5_0"]["knobs"][dial]["models"]
    low, high = cells[LUNA]["contrasts"][-1]["interval"]
    assert "0.15" in reason and f"{abs(low):.3f}" in reason and f"{abs(high):.3f}" in reason
    assert "easier" in reason and "cannot tell" in reason
    assert "floor" in reason or "0.15" in reason


def test_a_dial_the_block_does_not_hold_keeps_its_label() -> None:
    found = labels({"timeouts": STILL})
    assert found.experimental["ratelimits"] == UNMEASURED
    assert found.experimental["distractor"] == EXPERIMENTAL_AT_0_4_2["distractor"]


@pytest.mark.parametrize("dial", ["faults", "history", "shape"])
def test_the_three_the_probe_shipped_stay_shipped_whatever_version_2_shows(dial: str) -> None:
    for reading in (STILL, {LUNA: TOP_EASIER, HAIKU: TOP_EASIER, QWEN: TOP_EASIER},
                    {model: (CANNOT_TELL, "not run") for model in CURRENT}):
        found = labels({dial: reading})
        assert dial in found.shipped, reading
        assert dial not in found.experimental


def test_the_distractor_dial_keeps_its_label_and_reason_whatever_the_block_says() -> None:
    found = labels({dial: STILL for dial in ("similarity", "block", "timeouts")})
    assert found.experimental["distractor"] == EXPERIMENTAL_AT_0_4_2["distractor"]
    assert "distractor" not in found.shipped


def test_the_bridge_counts_toward_nothing() -> None:
    """Similarity moves on gpt-5-nano, the bridge, and does not move on any current model; and
    the other way, block is easier at its top on the bridge and moves on a current model."""
    found = labels({"similarity": STILL,
                    "block": {LUNA: MOVES, HAIKU: DOES_NOT_MOVE, QWEN: DOES_NOT_MOVE}},
                   bridge={"similarity": MOVES, "block": TOP_EASIER})
    assert "similarity" not in found.shipped
    assert "block" in found.shipped
    for reason in found.experimental.values():
        assert "gpt-5-nano" not in reason, reason


def test_nothing_is_removed() -> None:
    """A dial that moves on no model stays in the generator, its arms usable by id."""
    from poisson_tasks.arms import arm_from_id

    found = labels({dial: STILL for dial in ("similarity", "block", "arguments", "spread",
                                             "timeouts", "ratelimits", "baddata", "landed",
                                             "lagged")})
    assert set(found.shipped) | set(found.experimental) <= set(_KNOBS)
    for dial in DIAL_ORDER:
        assert arm_from_id(ARMS_OF[dial][0]).knob == dial
    assert arm_from_id("distractor:r0@k16").knob == "distractor"


# ---------------------------------------------------------------------------
# the data, not the code
# ---------------------------------------------------------------------------


def test_a_status_file_with_a_measured_block_moves_every_label_in_an_install(tmp_path: Path
                                                                            ) -> None:
    """A copy of the package whose only change is its `knob_status.json`: similarity moves on
    gpt-6-luna and timeouts on claude-haiku-5-5.  Bugs caught: a label typed in the code that the
    file does not reach (`init`'s menu of knobs on the built-in tasks among them); `init` refusing
    the recipe the file now offers; the menu not leading with the dial that lost the word."""
    table = measured_status({
        "similarity": {LUNA: MOVES, HAIKU: DOES_NOT_MOVE, QWEN: DOES_NOT_MOVE},
        "timeouts": {LUNA: DOES_NOT_MOVE, HAIKU: MOVES, QWEN: (CANNOT_TELL, FLOOR_REASON)},
    })
    pkg = package_copy(tmp_path, status=table)
    found = python_in(pkg, "\n".join([
        "import json",
        "from poisson_tasks import arms, config",
        "from poisson_tasks.cli import _init",
        "made = config.config_from_init_args(['--recipe', 'tool-choice'])",
        "print(json.dumps({",
        "  'file': arms.__file__,",
        "  'shipped': list(arms.SHIPPED_KNOBS),",
        "  'experimental': dict(arms.EXPERIMENTAL_KNOBS),",
        "  'offered': [n for n, r in arms.RECIPES.items() if r.offered],",
        "  'measures': [e[0] for e in _init._measures()],",
        "  'preset': made.measure.preset,",
        "  'menu': [list(e) for e in _init.KNOBS],",
        "}))",
    ]))
    assert Path(found["file"]).resolve().is_relative_to(pkg.resolve())
    assert found["shipped"] == ["similarity", "faults", "history", "shape", "timeouts"]
    assert "timeouts" not in found["experimental"]
    assert list(found["experimental"]) == ["distractor", "ratelimits", "landed", "baddata",
                                           "lagged"]
    assert "tool-choice" in found["offered"] and "tool-choice" in found["measures"]
    assert found["preset"] == "tool-choice"
    menu = {name: (label, note) for name, label, note in found["menu"]}
    names = [name for name, _, _ in found["menu"]]
    assert "timeouts" in menu and "(experimental)" not in menu["timeouts"][0]
    assert menu["timeouts"][1] != UNMEASURED
    still = [name for name in names if "(experimental)" in menu[name][0]]
    assert still and all(names.index("timeouts") < names.index(name) for name in still)
    for name in still:
        assert re.search(r"\(experimental\)", menu[name][0])
        assert menu[name][1] == found["experimental"][name]
    assert json.loads((pkg / "poisson_tasks" / "knob_status.json").read_text())["probe"] == \
        arms.knob_status()["probe"]
