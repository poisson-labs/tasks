"""Arms by their readable id, the one generator-version constant, the pin ledger in words, the
recipes, and each probe knob's measured status.

The names cannot go in `knobs.py`, whose public surface frozen tests pin exactly;
`tests/test_fd1_arms.py` and `tests/test_r0_recipes.py` say what each one does.  Importing this
module imports no `verifiers` and none of `tasks`, `calibration` and `export`.

The module also holds, privately, which arms the published cards measured.  `calibration` is
where that design is declared (`arm_specs()`), and it cannot be imported here or by the two
modules that need the answer without it: `config` reads a settings file with no tokenizer in the
environment, and `export` is imported by `calibration`.  The tests hold this copy equal to
`calibration`'s.
"""

from __future__ import annotations

import dataclasses as _dataclasses
import difflib as _difflib
import itertools as _itertools
import json as _json
import pathlib as _pathlib
import types as _types
from collections.abc import Iterable as _Iterable
from collections.abc import Mapping as _Mapping
from typing import Any as _Any

from poisson_tasks import cards as _cards
from poisson_tasks.knobs import _KNOBS, _parse_arm_id, _render_arm_id
from poisson_tasks.knobs import ArmSpec as _ArmSpec
from poisson_tasks.knobs import PinReport as _PinReport
from poisson_tasks.knobs import levels as _levels
from poisson_tasks.knobs import pin_ledger as _pin_ledger

__all__ = [
    "arm_from_id",
    "DEFAULT_GENERATOR_VERSION",
    "DIAL_ORDER",
    "EXPERIMENTAL_KNOBS",
    "describe_pins",
    "knob_status",
    "labels",
    "Labels",
    "loses_experimental",
    "MEASURED",
    "MEASURED_KNOBS",
    "Recipe",
    "RECIPES",
    "SHIPPED_KNOBS",
    "recipe_table",
    "split_prefix",
]

# "1" from 0.1.0, when the seven knobs changed the generator and every task id moved; "2" from
# 0.3.0, when the three transport-fault knobs changed it again, so that one label names one
# generator; "3" from 0.4.0, when the two stale-data knobs changed it a third time; "4" from
# 0.5.0, when the fix to what a spread answer that holds no part says changed it a fourth.
DEFAULT_GENERATOR_VERSION = "4"
DIAL_ORDER: tuple[str, ...] = _KNOBS
"""Every dial there is, in the one order a document lists them in."""
# The labels before this one, each with the release whose generator change retired it.  A
# settings file that names one is refused in one line that says what moved and what the label
# is now (ruled 2026-11-18): the label would make tasks no release at that label ever made.
# "0" is not here: it is the published cards' generator, and a label of the user's own stays
# allowed, each making tasks apart from every other.
_GENERATOR_VERSIONS_BEFORE: _Mapping[str, str] = _types.MappingProxyType(
    {"1": "0.3.0", "2": "0.4.0", "3": "0.5.0"}
)

# The knobs that were experimental before any version 2 card was measured, each with the reason
# in words.  `EXPERIMENTAL_KNOBS`, further down, is what every surface that names a knob reads
# (the card's claims and `--json`, `doctor`'s rows and `--json`, `init`'s choices, the plan's
# words, the settings file's comment, the export's arm help, the own-tools card's probe lines),
# so the word never appears beside a knob without its reason.  It is computed from the status
# file (`labels`): with no measurement in the file it is this table.  The distractor dial did not
# make tasks harder on either calibrated model; the three knobs of 0.3.0 and the two of 0.4.0 had
# not been measured on any model.
_EXPERIMENTAL_BEFORE: _Mapping[str, str] = _types.MappingProxyType({
    "distractor": "it did not make tasks harder for either calibrated model",
    "timeouts": "no model has been measured on it yet",
    "ratelimits": "no model has been measured on it yet",
    "landed": "no model has been measured on it yet",
    "baddata": "no model has been measured on it yet",
    "lagged": "no model has been measured on it yet",
})

# The published cards' control arms, as (level, the level it stands in for): equal to
# `calibration.D_CONTROLS` and `calibration.R_CONTROLS`.
_CONTROL_PAIRS: dict[str, tuple[tuple[int, int], ...]] = {
    "depth": ((1, 8), (2, 5)),
    "distractor": ((0, 8), (2, 14)),
}
_CARD_STRICTNESS = "strict"
# The two strictnesses an arm is judged under, as the settings file spells them.
_STRICTNESSES = ("strict", "leaky")
_CARD_SPLIT = "eval"


def arm_from_id(
    arm_id: str,
    *,
    strictness: str = "strict",
    split: str = "eval",
    generator_version: str = DEFAULT_GENERATOR_VERSION,
) -> _ArmSpec:
    """The arm an id names: the inverse of `knobs.arm_id`.

    An id carries the knob, the level and the control, and the other three fields are the
    caller's.  It is read with the parser `check_pins` uses, and then must render back to itself,
    so only the ids `knobs.arm_id` writes are taken: that parser also reads `depth:d03` and
    `distractor:r4@k8`, and neither is an arm's id.  The level is not judged here; `depth:d4`
    is a well-formed id, and whether an arm at that level may run is the caller's to say.  A
    strictness other than `strict` or `leaky` is refused, as the settings file refuses it.
    """
    if strictness not in _STRICTNESSES:
        raise ValueError(
            f"{strictness!r} is not a strictness: an arm's strictness is strict or leaky"
        )
    if not isinstance(arm_id, str):
        raise ValueError(f"an arm id is text such as depth:d3; got {type(arm_id).__name__}")
    try:
        parsed = _parse_arm_id(arm_id)
    except ValueError as refused:
        raise ValueError(_with_nearest(arm_id, str(refused))) from None
    spec = _ArmSpec(
        knob=parsed.knob,
        level=parsed.level,
        control=parsed.control,
        strictness=strictness,
        split=split,
        generator_version=generator_version,
    )
    canonical = _render_arm_id(spec.knob, spec.level, spec.control)
    if canonical != arm_id:
        raise ValueError(f"{arm_id!r} is not an arm id: the arm it reads as is written {canonical}")
    return spec


# The knobs whose arms the built-in tasks take, for the refusal of a text that is not an arm id;
# `landed` and `lagged` are the other two and are offered on your own tools only.
_BUILT_IN_KNOBS = ("depth", "distractor", "similarity", "faults", "history", "block", "arguments",
                   "shape", "spread", "timeouts", "ratelimits", "baddata")


def split_prefix(split: str) -> str:
    """What the name of a file or a folder of that split's tasks starts with: `train-` for tasks
    to train on, and nothing for the tasks to test on, whose names have never said it."""
    return "" if split == "eval" else f"{split}-"


def _known_arm_ids() -> list[str]:
    """The id of every plain arm of the built-in knobs at each of its candidate levels, and of a
    control arm for each pair of levels (the lower standing in for the higher): what a mistyped
    id is held against.  It is not a list of what may be typed, since the generator makes some
    arms at other levels too."""
    found: list[str] = []
    for knob in _BUILT_IN_KNOBS:
        levels = _levels(knob)
        pairs: list[tuple[int, int | None]] = [(level, None) for level in levels]
        pairs += list(_itertools.combinations(levels, 2))
        for level, control in pairs:
            try:
                _ArmSpec(knob=knob, level=level, control=control, strictness=_CARD_STRICTNESS,
                         split=_CARD_SPLIT, generator_version=DEFAULT_GENERATOR_VERSION)
            except ValueError:
                continue
            found.append(_render_arm_id(knob, level, control))
    return list(dict.fromkeys(found))


def _with_nearest(arm_id: str, text: str) -> str:
    """The refusal of a text that is not an arm id (`text`, the parser's own), then the arm the
    text is nearest to when one is near, and the knobs the built-in tasks take."""
    close = _difflib.get_close_matches(arm_id, _known_arm_ids(), n=1)
    guess = f"; did you mean {close[0]}?" if close else "."
    return f"{text}{guess} The knobs the built-in tasks take are {_listed(list(_BUILT_IN_KNOBS))}."


def _on_a_published_card(spec: _ArmSpec) -> bool:
    """Whether `spec` is one of the published cards' fourteen arms, as the cards measured it, at
    the generator version they were measured at (`cards.PUBLISHED_GENERATOR_VERSION`).

    The cards' knobs are the table's; an arm of any other knob, similarity's first, is on no
    card at any level.
    """
    if (spec.strictness, spec.split, spec.generator_version) != (
        _CARD_STRICTNESS,
        _CARD_SPLIT,
        _cards.PUBLISHED_GENERATOR_VERSION,
    ):
        return False
    if spec.knob not in _CONTROL_PAIRS:
        return False
    if spec.control is None:
        return spec.level in _levels(spec.knob)
    return (spec.level, spec.control) in _CONTROL_PAIRS[spec.knob]


def _listed(items: list[str]) -> str:
    if len(items) < 2:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def describe_pins(report: _PinReport) -> str:
    """A pin report as one sentence in plain words.

    It says which knob's contrast it is, across which arms, and whether everything else was held
    fixed.  A refused report names each thing that differed, and a report with something measured
    and reported (the distractor knob's tool-block size) names that.  Each is named as the pin
    ledger names it; the ledger's own detail strings are left to the report.
    """
    names = {row.row_id: row.held for row in _pin_ledger(report.knob)}
    arms = _listed(sorted(report.records))
    contrast = f"The {report.knob} contrast across {arms}"
    reported = [names[row_id] for row_id, _ in report.reported]
    if report.violations:
        differed = [names[row_id] for row_id, _ in report.violations]
        sentence = (
            f"{contrast} is refused, because its arms differ in more than the {report.knob} "
            f"level: {'; '.join(differed)}"
        )
        if reported:
            sentence += f" (also reported: {'; '.join(reported)})"
        return sentence + "."
    sentence = f"{contrast} holds everything but the {report.knob} level fixed"
    if reported:
        sentence += (
            f", apart from what is measured and reported rather than held: {'; '.join(reported)}"
        )
    return sentence + "."


# ---------------------------------------------------------------------------
# recipes
# ---------------------------------------------------------------------------

# The knobs the knob probe shipped are faults, history and shape: each made tasks harder on at
# least one of the two models it ran on, and easier at the top on neither.  Depth and the
# distractor dial are on the generator-0 cards and needed no probe.  The other four probe knobs
# did not ship: they stay in the generator and their arms work.  `knob_status()` says what each
# knob did on each model, and `SHIPPED_KNOBS`, further down, is computed from it (`labels`).

_PROBE_KNOBS = ("similarity", "faults", "history", "block", "arguments", "shape", "spread")

# Which of a knob's levels a recipe takes.
_EVERY = "every"
_ENDS = "first and last"
_THREE = "first, middle and last"


def _chosen(knob: str, which: str) -> tuple[int, ...]:
    found = _levels(knob)
    if which == _EVERY:
        return found
    if which == _ENDS:
        return found[0], found[-1]
    return found[0], found[len(found) // 2], found[-1]


@_dataclasses.dataclass(frozen=True)
class Recipe:
    """A ready-made measurement: a named set of arms, a task count and an attempt count.

    `knobs` is every knob the recipe's design draws on; `arms` is what it runs now, the arms of
    knobs that have not shipped left out, and nothing when it is not offered; `waiting` is its
    knobs that have not shipped.
    """

    name: str
    asks: str
    knobs: tuple[str, ...]
    arms: tuple[str, ...]
    tasks_per_level: int
    attempts: int
    offered: bool
    waiting: tuple[str, ...]

    @property
    def episodes(self) -> int:
        return len(self.arms) * self.tasks_per_level * self.attempts


# A recipe holds the name, what it asks, each knob with the levels it takes, the tasks per
# level and the attempts.  `card` is the published cards' design and is built apart.
_ROWS: tuple[tuple[str, str, tuple[tuple[str, str], ...], int, int], ...] = (
    ("first-look", "where does depth start to hurt?", (("depth", _THREE),), 10, 1),
    (
        "tool-choice",
        "can it pick the right tool among lookalikes and in a long list?",
        (("similarity", _ENDS), ("block", _ENDS)),
        10,
        1,
    ),
    ("error-recovery", "does it retry when a call fails?", (("faults", _EVERY),), 10, 1),
    (
        "long-sessions",
        "does earlier work in the conversation throw it off?",
        (("history", _THREE),),
        10,
        1,
    ),
    ("planning", "chains and parallel steps", (("depth", _THREE), ("shape", _ENDS)), 10, 1),
    (
        "reading-and-filling",
        "can it assemble a value from outputs and fill arguments exactly?",
        (("spread", _ENDS), ("arguments", _ENDS)),
        10,
        1,
    ),
    (
        "profile",
        "one line per knob: how much each moves this model",
        tuple((knob, _ENDS) for knob in ("depth", *_PROBE_KNOBS)),
        20,
        2,
    ),
)
_CARD = ("card", "the published cards' full design")
_CARD_TASKS = 60
_CARD_ATTEMPTS = 5


def _card_design() -> tuple[str, ...]:
    """Every level of each published knob, then that knob's control arms: `arm_specs()`'s order."""
    out: list[str] = []
    for knob, pairs in _CONTROL_PAIRS.items():
        out += [_render_arm_id(knob, level, None) for level in _levels(knob)]
        out += [_render_arm_id(knob, level, control) for level, control in pairs]
    return tuple(out)


def _recipe(
    name: str,
    asks: str,
    design: tuple[str, ...],
    tasks_per_level: int,
    attempts: int,
    shipped: frozenset[str],
) -> Recipe:
    knobs = tuple(dict.fromkeys(_parse_arm_id(arm).knob for arm in design))
    probed = tuple(knob for knob in knobs if knob not in _CONTROL_PAIRS)
    offered = not probed or any(knob in shipped for knob in probed)
    usable = set(_CONTROL_PAIRS) | shipped
    return Recipe(
        name=name,
        asks=asks,
        knobs=knobs,
        arms=tuple(arm for arm in design if _parse_arm_id(arm).knob in usable) if offered else (),
        tasks_per_level=tasks_per_level,
        attempts=attempts,
        offered=offered,
        waiting=tuple(knob for knob in probed if knob not in shipped),
    )


def recipe_table(shipped: _Iterable[str]) -> _Mapping[str, Recipe]:
    """The recipes of the recipe table with `shipped` as the knobs the probe has shipped.

    A recipe is offered when it uses only the published cards' knobs (depth and the distractor
    dial), or when at least one of its other knobs has shipped; the arms of a knob that has not
    shipped are left out.  `shipped` takes only the seven knobs a probe ships.
    """
    chosen = tuple(shipped)
    for knob in chosen:
        if knob not in _PROBE_KNOBS:
            raise ValueError(
                f"{knob!r} is not a knob the probe ships; those are {_listed(list(_PROBE_KNOBS))}"
            )
    given = frozenset(chosen)
    table: dict[str, Recipe] = {}
    for name, asks, parts, tasks_per_level, attempts in _ROWS:
        design = tuple(
            _render_arm_id(knob, level, None)
            for knob, which in parts
            for level in _chosen(knob, which)
        )
        table[name] = _recipe(name, asks, design, tasks_per_level, attempts, given)
    name, asks = _CARD
    table[name] = _recipe(name, asks, _card_design(), _CARD_TASKS, _CARD_ATTEMPTS, given)
    return _types.MappingProxyType(table)


# ---------------------------------------------------------------------------
# what the knob probe measured
# ---------------------------------------------------------------------------

_STATUS_PATH = _pathlib.Path(__file__).resolve().parent / "knob_status.json"


def knob_status() -> dict[str, _Any]:
    """Each probe knob's measured status on each model the knob probe ran, and whether it shipped.

    Read from the package's `knob_status.json`, a fresh copy on every call.  `models` names each
    model the probe ran.  `knobs` maps the seven probe knobs, in the probe's order, to whether the
    knob `shipped`, its `outcome`, a line that `says` it in words, and per model its `status` (one
    of bites, does not bite, top easier and cannot tell), its `base` and `top` arms with each
    arm's strict pass@1, and each contrast's `delta` with its 95% `interval`.  `probe` says how
    it was measured.  "Cannot tell" replaces "does not bite" where the base arm passed below
    `floor`, so a drop of the rule's size could not show, and replaces "top easier" where the
    top arm passed above `ceiling`; a bite is always a bite.
    """
    table: dict[str, _Any] = _json.loads(_STATUS_PATH.read_text(encoding="utf-8"))
    return table


# ---------------------------------------------------------------------------
# the labels, computed from the status file
# ---------------------------------------------------------------------------

MEASURED_KNOBS: tuple[str, ...] = (
    "similarity", "block", "arguments", "spread", "timeouts", "ratelimits", "baddata", "landed",
    "lagged",
)
"""The nine dials the version 2 cards measure, in the order the measurement registered them:
the four the knob probe did not ship, then the five no model had run."""
_MEASURED_KEY = "measured_0_5_0"
_MOVES, _TOP_EASIER, _DOES_NOT_MOVE = "moves", "top easier", "does not move"


@_dataclasses.dataclass(frozen=True)
class Labels:
    """What a status table makes of the knobs: `shipped`, in the generator's knob order;
    `experimental`, knob to its reason in words, in that order too; `recipes`, as
    `recipe_table` gives them for the shipped knobs a recipe draws on; and `measured`, each knob
    the table's version 2 block holds a reading of, with what was measured on each current
    model in words, whatever its label."""

    shipped: tuple[str, ...]
    experimental: _Mapping[str, str]
    recipes: _Mapping[str, Recipe]
    measured: _Mapping[str, str] = _dataclasses.field(
        default_factory=lambda: _types.MappingProxyType({}))


def loses_experimental(statuses: _Iterable[str]) -> bool:
    """The rule a measured dial loses "experimental" by, on its statuses on the current models:
    it moves on at least one of them and its top is easier on none.  A model it could not be
    told on, or did not move on, does not hold it back."""
    found = list(statuses)
    return _MOVES in found and _TOP_EASIER not in found


def _measured_words(cell: _Mapping[str, _Any], name: str) -> str:
    """One model's reading of a dial that stays experimental, as its reason says it.  A reading
    of no change carries its interval and the 0.15 bound."""
    status = cell.get("status")
    contrasts = list(cell.get("contrasts") or [])
    by_role = {str(c.get("role")): c for c in contrasts}
    decision = by_role.get("decision") or (contrasts[0] if contrasts else {})
    effect = by_role.get("control") or decision

    def interval(contrast: _Mapping[str, _Any]) -> str:
        low, high = contrast.get("interval") or (None, None)
        if low is None or high is None:
            return ""
        return f" (95% interval {low:.3f} to {high:.3f})"

    if status == _DOES_NOT_MOVE:
        return f"did not move strict pass@1 by 0.15 or more on {name}{interval(effect)}"
    if status == _TOP_EASIER:
        return f"made the task easier at its top on {name}{interval(decision)}"
    if status == _MOVES:
        return f"made the task harder on {name}{interval(decision)}"
    base = (cell.get("base") or {}).get("strict")
    top = (cell.get("top") or {}).get("strict")
    reason = cell.get("reason")
    if reason == "floor" and base is not None:
        why = f"its base arm passed {base:.3f}, below the floor of 0.15"
    elif reason == "ceiling" and top is not None:
        why = f"its top arm passed {top:.3f}, above the ceiling of 0.85"
    elif reason == "wide interval":
        why = "the interval is too wide to rule a change of 0.15 in or out"
    else:
        why = str(reason or "not run")
    return f"could not be read on {name} (cannot tell: {why})"


def labels(status: _Mapping[str, _Any]) -> Labels:
    """The labels a status table gives, the table as `knob_status()` returns it.

    A knob is shipped when the knob probe shipped it (the table's `knobs`), and those stay
    shipped whatever was measured since.  One of the nine `MEASURED_KNOBS` that the table's
    `measured_0_5_0` block holds is shipped too when it loses "experimental"
    (`loses_experimental`, on its statuses on the block's current models; the bridge record's
    are under another key and count toward nothing).  Otherwise it is experimental, and its
    reason is what was measured on each of those models.  A knob the block does not hold keeps
    the label it had, and so does the distractor dial, which no version 2 card measures.  No
    knob is removed: every arm works by its id whatever its label."""
    from poisson_tasks.knobs import _KNOBS

    shipped = {knob for knob, row in (status.get("knobs") or {}).items() if row.get("shipped")}
    experimental = {knob: reason for knob, reason in _EXPERIMENTAL_BEFORE.items()
                    if knob not in shipped}
    measured = status.get(_MEASURED_KEY) or {}
    names = {
        str(model): str(entry.get("name", model))
        for model, entry in (measured.get("models") or {}).items()
        if entry.get("role", "card") == "card"
    }
    said: dict[str, str] = {}
    for knob, row in (measured.get("knobs") or {}).items():
        cells = {model: cell for model, cell in (row.get("models") or {}).items()
                 if model in names}
        if knob not in _KNOBS or not cells:
            continue
        said[knob] = "on the version 2 cards it " + "; ".join(
            _measured_words(cell, names[model]) for model, cell in cells.items())
        if knob not in MEASURED_KNOBS or knob in shipped:
            continue
        if loses_experimental(str(cell.get("status")) for cell in cells.values()):
            shipped.add(knob)
            experimental.pop(knob, None)
        else:
            experimental[knob] = said[knob]
    ordered = tuple(knob for knob in _KNOBS if knob in shipped)
    return Labels(
        shipped=ordered,
        experimental=_types.MappingProxyType(
            {knob: experimental[knob] for knob in _KNOBS if knob in experimental}),
        recipes=recipe_table(knob for knob in ordered if knob in _PROBE_KNOBS),
        measured=_types.MappingProxyType({knob: said[knob] for knob in _KNOBS if knob in said}),
    )


_LABELS = labels(knob_status())
SHIPPED_KNOBS: tuple[str, ...] = _LABELS.shipped
"""The knobs that shipped: the probe's three, and each measured dial that lost "experimental"."""
EXPERIMENTAL_KNOBS: _Mapping[str, str] = _LABELS.experimental
"""The knobs that are experimental, each with its reason in words."""
RECIPES: _Mapping[str, Recipe] = _LABELS.recipes
MEASURED: _Mapping[str, str] = _LABELS.measured
"""Each knob the version 2 cards measured, with what was measured on each current model."""
