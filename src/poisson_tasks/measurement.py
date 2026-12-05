"""The measurement of the experimental dials on the version 2 cards: the rule, the outcome and
the block it adds to `knob_status.json`.

0.5.0 measures nine dials that no card had measured, on each current model's own card: similarity,
block, arguments and spread, which the knob probe did not ship, and timeouts, ratelimits, baddata,
landed and lagged, which no model had run.  The rule was registered before any run, and this
module is that rule and nothing a run can change.  `python -m poisson_tasks.measurement analyze`
reads a `calibration/` folder and writes the outcome; run again it writes the same bytes.

What is compared
----------------
On one model, on its card's own records (sixty tasks, five attempts an arm), strict pass@1.  A
contrast `a` to `b` is `a`'s strict pass@1 less `b`'s, paired over the tasks, each task its mean
over its attempts, with the cards' task-clustered bootstrap (`calibration.paired_delta` with no
provenance block: 2,000 resamples, seed 20260922) and its 95% interval.

* `DECISIONS`: each dial's first level against its last.
* `CONTROLS`: for the four dials whose top level also makes the prompt longer, the control arm
  (the first level at the top's length) against the top.  It separates the dial from the length.
* `REPORTED`: the levels between, each against the first.  They are printed and decide nothing.

The rule
--------
With 0.15 as the size, 0.15 as the floor and 0.85 as the ceiling:

* **moves**: the decision contrast's interval excludes zero and its difference is at least 0.15,
  and, for a dial with a control, the control contrast meets the same.
* **top easier**: the decision contrast's interval excludes zero, its difference is at most
  -0.15, and the top arm's strict pass@1 is at most 0.85.  Above that it is "cannot tell".
* **does not move**: the interval of the contrast that carries the dial's own effect (the
  control contrast where there is one, else the decision contrast) lies inside -0.15 to 0.15,
  ends not included, and the base arm's strict pass@1 is at least 0.15.
* **cannot tell**, with its reason, one of `REASONS`: the base below the floor; the top above the
  ceiling; an interval too wide to rule a change of 0.15 in or out; or not run.  A dial is read
  only on complete arms that are not void, so a dial whose decision or control arm is missing,
  short of an episode or void is "cannot tell", "not run", and its words name the arm.

faults, history and shape shipped from the knob probe and stay shipped whatever these cards show.
They are read here too, by the same rule on the probe's own contrasts (`SHIPPED_CONTRASTS`), and
printed.  Shape's change counts either way, with its length control within 0.15 of its base, as
the probe registered it.  Their readings decide nothing.

When a dial loses "experimental"
--------------------------------
When it moves on at least one of the three current models and its top is easier on none.  The
gpt-5-nano bridge record is read by the same rule, printed under its own key, and counts toward
nothing.  `arms.labels` applies this to the block `status_block` makes, so the labels follow
the status file and not this module.

The replication check
---------------------
The depth arms' tasks are the same in content at every generator, seed for seed.  `replication`
compares the bridge's depth arms with the generator-0 gpt-5-nano card's, paired by seed, on
strict and on leaky.  Drift is an interval that excludes zero with a difference of at least
0.15.  It is a change in the model or its serving between the two runs.  It is no dial's effect
and it triggers nothing.
"""

from __future__ import annotations

import argparse as _argparse
import json as _json
import pathlib as _pathlib
import sys as _sys
from collections.abc import Mapping as _Mapping
from collections.abc import Sequence as _Sequence
from typing import Any as _Any

from poisson_tasks import calibration as _cal
from poisson_tasks import cards as _cards
from poisson_tasks.arms import MEASURED_KNOBS as _MEASURED_KNOBS
from poisson_tasks.arms import loses_experimental as _loses_experimental

__all__ = [
    "RULE_VERSION",
    "RULE",
    "DELTA_STAR",
    "FLOOR",
    "CEILING",
    "DIALS",
    "DECISIONS",
    "CONTROLS",
    "REPORTED",
    "SHIPPED_DIALS",
    "SHIPPED_CONTRASTS",
    "MOVES",
    "TOP_EASIER",
    "DOES_NOT_MOVE",
    "CANNOT_TELL",
    "STATUSES",
    "REASONS",
    "read_dial",
    "void_arms",
    "replication",
    "analyze",
    "render_outcome",
    "render_reading",
    "render_replication",
    "status_block",
    "write_status",
    "main",
    # read by `card --page` for the bridge record
    "REPLICATION_WORDS",
    "BRIDGE_WORDS",
]

RULE_VERSION = "0.5.0"
"""The rule's version, as every version 2 card's provenance block names it."""
DELTA_STAR = 0.15
FLOOR = 0.15
CEILING = 0.85
_EXACT = 1e-9
"""A rate of exactly 0.15 or 0.85 is a sum of floats; the bounds are read within this of it."""

MOVES, TOP_EASIER, DOES_NOT_MOVE, CANNOT_TELL = (
    "moves", "top easier", "does not move", "cannot tell")
STATUSES = (MOVES, TOP_EASIER, DOES_NOT_MOVE, CANNOT_TELL)
_FLOOR, _CEILING, _WIDE, _NOT_RUN = "floor", "ceiling", "wide interval", "not run"
REASONS = (_FLOOR, _CEILING, _WIDE, _NOT_RUN)
"""Why a dial cannot be told.  The list is closed."""

RULE = (
    "Read on each model's own card: sixty tasks, five attempts an arm, strict pass@1. A "
    "contrast is its first arm's strict pass@1 less its second's, paired over the tasks, with "
    "the cards' task-clustered bootstrap (2,000 resamples, seed 20260922) and its 95% interval. "
    "A dial moves when its decision contrast's interval excludes zero and the difference is at "
    "least 0.15, and, for a dial with a control arm, its control contrast meets the same. Its "
    "top is easier when the decision contrast's interval excludes zero, the difference is at "
    "most -0.15 and the top arm's strict pass@1 is at most 0.85. It does not move when the "
    "interval of the contrast that carries its own effect lies inside -0.150 to 0.150, which "
    "rules out a change of 0.15 either way, and the base arm's strict pass@1 is at least 0.15. "
    "Anything else "
    "cannot be told, and says why: the base below the floor of 0.15, the top above the ceiling "
    "of 0.85, an interval too wide to rule 0.15 in or out, or an arm not run. A dial loses "
    "\"experimental\" when it moves on at least one of the three current models and its top is "
    "easier on none."
)
"""The rule in words, as the outcome and the status file carry it."""

DIALS: tuple[str, ...] = _MEASURED_KNOBS
"""The nine dials the version 2 cards measure, in the registered order."""
DECISIONS: dict[str, tuple[str, str]] = {
    "similarity": ("similarity:s0", "similarity:s3"),
    "block": ("block:k8", "block:k64"),
    "arguments": ("arguments:a2", "arguments:a8"),
    "spread": ("spread:p1", "spread:p4"),
    "timeouts": ("timeouts:o0", "timeouts:o4"),
    "ratelimits": ("ratelimits:r0", "ratelimits:r4"),
    "baddata": ("baddata:b0", "baddata:b3"),
    "landed": ("landed:l0", "landed:l1"),
    "lagged": ("lagged:g0", "lagged:g1"),
}
"""Each dial's decision contrast: its first level against its last."""
CONTROLS: dict[str, tuple[str, str]] = {
    "block": ("block:k8+len(k64)", "block:k64"),
    "arguments": ("arguments:a2+len(a8)", "arguments:a8"),
    "timeouts": ("timeouts:o0+len(o4)", "timeouts:o4"),
    "ratelimits": ("ratelimits:r0+len(r4)", "ratelimits:r4"),
}
"""The control contrast of each dial that has one: it must move too."""
REPORTED: dict[str, tuple[tuple[str, str], ...]] = {
    "similarity": (("similarity:s0", "similarity:s1"), ("similarity:s0", "similarity:s2")),
    "block": (("block:k8", "block:k16"), ("block:k8", "block:k32")),
    "arguments": (("arguments:a2", "arguments:a4"), ("arguments:a2", "arguments:a6")),
    "spread": (("spread:p1", "spread:p2"),),
    "timeouts": (("timeouts:o0", "timeouts:o1"), ("timeouts:o0", "timeouts:o2")),
    "ratelimits": (("ratelimits:r0", "ratelimits:r1"), ("ratelimits:r0", "ratelimits:r2")),
    "baddata": (("baddata:b0", "baddata:b1"), ("baddata:b0", "baddata:b2")),
    "landed": (),
    "lagged": (),
}
"""What is reported beside each dial's decision and decides nothing."""

SHIPPED_DIALS = ("faults", "history", "shape")
"""The three dials the knob probe shipped.  They stay shipped; their readings are printed."""
_SHAPE = "shape"
SHIPPED_CONTRASTS: dict[str, tuple[tuple[str, str], tuple[str, str] | None]] = {
    "faults": (("faults:f0", "faults:f4"), ("faults:f0+len(f4)", "faults:f4")),
    "history": (("history:t0", "history:t2400"), None),
    "shape": (("shape:w1", "shape:w4"), ("shape:w1", "shape:w1+len(w4)")),
}
"""The probe's own contrasts for the three: the decision contrast and the control contrast.
Shape's control contrast is its base against its length control, which must differ by less than
0.15; it is no second contrast that must move."""

_DEPTH_CONTROLS = ("depth:d1+h8", "depth:d2+h5")


# ---------------------------------------------------------------------------
# small things
# ---------------------------------------------------------------------------


def _name(model: str) -> str:
    """A model's short name, as its published card is named."""
    return _cards._short(model)


def _f(value: float | None) -> str:
    """A figure as the cards print it: three decimals, and a plain minus sign."""
    if value is None:
        return "n/a"
    text = f"{value:.3f}"
    return "0.000" if text == "-0.000" else text


def _span(low: float | None, high: float | None) -> str:
    return f"{_f(low)} to {_f(high)}"


def _rate(rows: _Sequence[_cal.EpisodeRecord]) -> float | None:
    kept = _cal.scored(rows)
    return _cal.pass_at_1(kept) if kept else None


def _short_of(rows: _Sequence[_cal.EpisodeRecord], seeds: _Sequence[int], attempts: int
              ) -> str | None:
    """What an arm is short of, in words, or `None` for a complete arm: every seed with at least
    `attempts` episodes recorded, scored or labeled."""
    counts: dict[int, int] = {}
    for row in rows:
        counts[row.seed] = counts.get(row.seed, 0) + 1
    held = sum(min(counts.get(seed, 0), attempts) for seed in seeds)
    wanted = len(seeds) * attempts
    return None if held == wanted else f"{held} of its {wanted} episodes were recorded"


def void_arms(
    records: _Mapping[str, _Sequence[_cal.EpisodeRecord]],
    tallies: _Mapping[str, _Mapping[str, int]],
    *,
    arms: _Sequence[str],
    seeds: _Sequence[int],
    attempts: int,
) -> dict[str, str]:
    """The complete arms of a card that are void, each with its causes in words, by the rule the
    run path applies (`card_void.void_arms`): an instrument rate or a share of model calls cut at
    the completion limit above 0.02, or a no-call share above 0.10 where the dial's base arm's is
    too.  A void arm that was run again is read on its re-run, which is what the records hold.
    The rule imports nothing from `verifiers`, so a card is recomputed on the plain install."""
    from poisson_tasks import card_void as _void

    words = {"instrument": "instrument failures", "length_stops": "calls cut at the completion "
             "limit", "no_call": "episodes with no tool call"}
    return {
        str(entry["arm"]): "; ".join(
            f"{words.get(str(cause['cause']), str(cause['cause']))} {_f(float(cause['share']))}, "
            f"above {cause['above']}" for cause in entry["causes"])
        for entry in _void.void_arms(records, tallies, arms=tuple(arms), seeds=tuple(seeds),
                                     attempts=attempts)
    }


# ---------------------------------------------------------------------------
# one dial on one model
# ---------------------------------------------------------------------------


def _contrast(role: str, a: str, b: str,
              records: _Mapping[str, _Sequence[_cal.EpisodeRecord]]) -> dict[str, _Any]:
    """One contrast: `a`'s strict pass@1 less `b`'s with the cards' paired interval, whether it
    meets the rule for "moves", and whether it meets it the other way.  Its figures are `None`
    where an arm has no scored episode or the two do not hold the same tasks."""
    out: dict[str, _Any] = {"role": role, "a": a, "b": b, "delta": None, "low": None,
                            "high": None, "meets": False, "the_other_way": False}
    left, right = _cal.scored(records.get(a, ())), _cal.scored(records.get(b, ()))
    if not left or not right:
        return out
    try:
        found = _cal.paired_delta(left, right, resamples=_cal.BOOTSTRAP_RESAMPLES,
                                  seed=_cal.BOOTSTRAP_SEED)
    except ValueError:
        return out
    clear = not (found.low <= 0.0 <= found.high)
    out.update(
        delta=found.point, low=found.low, high=found.high,
        meets=clear and found.point >= DELTA_STAR - _EXACT,
        the_other_way=clear and found.point <= -DELTA_STAR + _EXACT,
    )
    return out


def _inside(contrast: _Mapping[str, _Any]) -> bool:
    """The interval lies inside (-0.15, 0.15): a change of 0.15 either way is ruled out."""
    return bool(contrast["low"] > -DELTA_STAR + _EXACT and contrast["high"] < DELTA_STAR - _EXACT)


def _contrasts_of(dial: str) -> tuple[tuple[str, str], tuple[str, str] | None,
                                      tuple[tuple[str, str], ...]]:
    if dial in SHIPPED_CONTRASTS:
        decision, control = SHIPPED_CONTRASTS[dial]
        return decision, control, ()
    if dial not in DECISIONS:
        raise ValueError(
            f"{dial!r} is not a dial the version 2 cards read; they are "
            + ", ".join((*DIALS, *SHIPPED_DIALS))
        )
    return DECISIONS[dial], CONTROLS.get(dial), REPORTED[dial]


def read_dial(
    dial: str,
    records: _Mapping[str, _Sequence[_cal.EpisodeRecord]],
    *,
    model: str,
    seeds: _Sequence[int] | None = None,
    attempts: int | None = None,
    void: _Mapping[str, str] | None = None,
) -> dict[str, _Any]:
    """One dial on one model, by the rule, from that model's records keyed by arm id.

    The arms are held to the card's sixty seeds and five attempts unless `seeds` and `attempts`
    say otherwise.  `void` names the card's void arms with their causes (`void_arms`).  The
    answer holds `dial`, `model`, `status`, `reason` (`None` unless the status is "cannot
    tell"), `base` and `top` (each `arm` and `strict`, `None` where the arm has no scored
    episode), `contrasts` (each `role`, `a`, `b`, `delta`, `low`, `high`, `meets` and
    `the_other_way`) and `words`, the verdict in a sentence."""
    chosen = list(_cal.seed_list() if seeds is None else seeds)
    each = _cal.N if attempts is None else int(attempts)
    held = dict(void or {})
    (a, b), control, reported = _contrasts_of(dial)
    name = _name(model)
    first = _contrast("decision", a, b, records)
    contrasts = [first]
    second = None
    if control is not None:
        second = _contrast("control", control[0], control[1], records)
        contrasts.append(second)
    contrasts += [_contrast("reported", x, y, records) for x, y in reported]
    x, y = _rate(records.get(a, ())), _rate(records.get(b, ()))
    base = {"arm": a, "strict": x}
    top = {"arm": b, "strict": y}
    out: dict[str, _Any] = {"dial": dial, "model": model, "status": CANNOT_TELL, "reason": None,
                            "base": base, "top": top, "contrasts": contrasts, "words": ""}

    needed = list(dict.fromkeys([a, b, *(control or ())]))
    missing = []
    for arm in needed:
        short = _short_of(records.get(arm, ()), chosen, each)
        if short is not None:
            missing.append(f"{arm} is not complete: {short}")
        elif arm in held:
            missing.append(f"{arm} is void: {held[arm]}")
    if not missing:
        missing = [f"{c['a']} and {c['b']} do not hold a scored attempt at the same tasks"
                   for c in contrasts if c["role"] != "reported" and c["delta"] is None]
    if missing:
        out["reason"] = _NOT_RUN
        out["words"] = f"cannot tell on {name}: not run ({'; '.join(missing)})"
        return out

    assert x is not None and y is not None
    drop = f"base less top {_f(first['delta'])}, 95% interval {_span(first['low'], first['high'])}"
    if dial == _SHAPE:
        assert second is not None
        near = abs(second["delta"]) < DELTA_STAR - _EXACT
        effect, beside = first, ""
        moved = (first["meets"] or first["the_other_way"]) and near
        apart = (f"its length control {second['b']} differs from its base by "
                 f"{_f(abs(second['delta']))}")
    else:
        effect = second if second is not None else first
        beside = "" if second is None else f", {second['a']} against {second['b']}"
        moved = first["meets"] and (second is None or second["meets"])
        near, apart = True, ""

    if moved and dial == _SHAPE:
        out["status"] = MOVES
        way = "a drop" if first["delta"] > 0 else "a rise"
        out["words"] = (
            f"moved strict pass@1 on {name}: from {_f(x)} to {_f(y)}, {way} of "
            f"{_f(abs(first['delta']))} ({drop}); {apart}, less than 0.15"
        )
    elif moved:
        out["status"] = MOVES
        out["words"] = (
            f"made the task harder on {name}: strict pass@1 from {_f(x)} to {_f(y)}, a drop of "
            f"{_f(first['delta'])} (95% interval {_span(first['low'], first['high'])})"
        )
        if second is not None:
            out["words"] += (
                f"; against its control arm, a drop of {_f(second['delta'])} (95% interval "
                f"{_span(second['low'], second['high'])})"
            )
    elif first["the_other_way"] and dial != _SHAPE:
        if y <= CEILING + _EXACT:
            out["status"] = TOP_EASIER
            out["words"] = (
                f"made the task easier at its top on {name}: strict pass@1 from {_f(x)} to "
                f"{_f(y)} ({drop})"
            )
        else:
            out["reason"] = _CEILING
            out["words"] = (
                f"cannot tell on {name}: the top arm passed more than the base ({drop}), and "
                f"its strict pass@1 is {_f(y)}, above the ceiling of 0.85"
            )
    elif x < FLOOR - _EXACT:
        out["reason"] = _FLOOR
        out["words"] = (
            f"cannot tell on {name}: the base arm's strict pass@1 is {_f(x)}, below the floor "
            "of 0.15, so a drop of 0.15 could not show"
        )
    elif not near:
        out["reason"] = _WIDE
        out["words"] = (
            f"cannot tell on {name}: {apart}, not less than 0.15, so a change in width cannot "
            f"be told from the longer prompt ({drop})"
        )
    elif _inside(effect):
        out["status"] = DOES_NOT_MOVE
        out["words"] = (
            f"did not move strict pass@1 by 0.15 or more on {name} (95% interval "
            f"{_span(effect['low'], effect['high'])}{beside}); a smaller change could not be "
            "told apart"
        )
        if second is not None and first["meets"]:
            out["words"] += (
                f". From its base to its top it dropped {_f(first['delta'])}, and its control "
                "arm dropped as far, so that drop is the longer prompt's"
            )
    else:
        out["reason"] = _WIDE
        out["words"] = (
            f"cannot tell on {name}: the 95% interval, {_span(effect['low'], effect['high'])}"
            f"{beside}, is too wide to rule a change of 0.15 in or out"
        )
    return out


# ---------------------------------------------------------------------------
# the bridge's replication check
# ---------------------------------------------------------------------------


def _depth_arms() -> list[str]:
    from poisson_tasks.knobs import levels

    return [f"depth:d{level}" for level in levels("depth")] + list(_DEPTH_CONTROLS)


def replication(
    bridge: _Mapping[str, _Sequence[_cal.EpisodeRecord]],
    card: _Mapping[str, _Sequence[_cal.EpisodeRecord]],
) -> list[dict[str, _Any]]:
    """The bridge run's depth arms against the generator-0 card's, paired by seed: one row for
    each depth arm on strict and on leaky, with each side's pass@1, the bridge's less the
    card's, its 95% interval, and `drift`, an interval that excludes zero with a difference of
    at least 0.15.  A row's figures are `None` where either side has no scored episode of the
    arm or the two do not hold the same seeds."""
    out: list[dict[str, _Any]] = []
    for arm in _depth_arms():
        mine, theirs = _cal.scored(bridge.get(arm, ())), _cal.scored(card.get(arm, ()))
        for predicate in ("strict", "leaky"):
            rate = _cal.pass_at_1 if predicate == "strict" else _cal._leaky_at_1
            row: dict[str, _Any] = {
                "arm": arm, "predicate": predicate,
                "bridge": rate(mine) if mine else None, "card": rate(theirs) if theirs else None,
                "delta": None, "low": None, "high": None, "drift": None,
            }
            if mine and theirs:
                try:
                    found = _cal.paired_delta(
                        mine, theirs, resamples=_cal.BOOTSTRAP_RESAMPLES,
                        seed=_cal.BOOTSTRAP_SEED, predicate=predicate)
                except ValueError:
                    found = None
                if found is not None:
                    clear = not (found.low <= 0.0 <= found.high)
                    row.update(delta=found.point, low=found.low, high=found.high,
                               drift=clear and abs(found.point) >= DELTA_STAR - _EXACT)
            out.append(row)
    return out


# ---------------------------------------------------------------------------
# the outcome
# ---------------------------------------------------------------------------


def _registered() -> list[str]:
    """The three current models, in the order the outcome lists them: the hosted cards' models
    as the run's table has them, then the open model at its pinned revision."""
    from poisson_tasks import calibration_run as _run
    from poisson_tasks import card_run as _card

    hosted = [model for model, row in _card.MODELS.items() if row.role == "card"]
    return [*hosted, _run.QWEN3_8_27B.served_name]


def _by_arm(rows: _Sequence[_cal.EpisodeRecord]) -> dict[str, list[_cal.EpisodeRecord]]:
    out: dict[str, list[_cal.EpisodeRecord]] = {}
    for row in rows:
        out.setdefault(row.arm_id, []).append(row)
    return out


def _read_card(folder: _pathlib.Path) -> dict[str, _Any] | None:
    """A filed version 2 card's records and what its block says they are held to, or `None`
    for a folder whose artifact is not a version 2 card."""
    stored = _json.loads((folder / "artifact.json").read_text(encoding="utf-8"))
    if stored.get("card_version") != 2:
        return None
    block = stored["provenance"]
    records = _by_arm(_cal.read_records(folder / _cal.RECORDS_FILE))
    path = folder / _cards.TALLIES_FILE
    tallies = _json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    seeds, attempts = [int(seed) for seed in block["seed_list"]], int(block["n"])
    return {
        "id": str(block["models"][0]["id"]), "role": block.get("role"), "run": folder.name,
        "generator": str(block["generator_hash"]), "records": records, "seeds": seeds,
        "attempts": attempts,
        "void": void_arms(records, tallies, arms=list(block["arms"]), seeds=seeds,
                          attempts=attempts),
    }


def _read(dial: str, card: _Mapping[str, _Any] | None, model: str) -> dict[str, _Any]:
    if card is None:
        return read_dial(dial, {}, model=model)
    return read_dial(dial, card["records"], model=model, seeds=card["seeds"],
                     attempts=card["attempts"], void=card["void"])


def analyze(root: _pathlib.Path) -> dict[str, _Any]:
    """The outcome, from a `calibration/` folder: the current cards in `root/<model>/`, the
    bridge in `root/bridge/<model>/` and the archive in `root/generator-0/<model>/`.

    It holds `rule_version`, `rule`, `generator`, `models` (the three current models in their
    registered order, each `id`, `name`, `role` and `run`, the card's folder or `None` where no
    card is filed), `knobs` (dial to `shipped`, whether it loses "experimental", and `models`,
    model id to `read_dial`'s answer), `bridge` (`None`, or the bridge's `models` and `knobs`
    alike, with no `shipped`) and `replication` (`replication`'s rows, or `None`).  A model with
    no card filed reads "cannot tell", "not run", on every dial.  A card of a model that is not
    one of the three, or made on another generator than the frozen one, is refused
    (`ValueError`)."""
    from poisson_tasks import card_run as _card

    root = _pathlib.Path(root)
    generator = _card.FROZEN_GENERATOR_HASH
    registered = _registered()

    def held(base: _pathlib.Path) -> dict[str, dict[str, _Any]]:
        out: dict[str, dict[str, _Any]] = {}
        for path in sorted(base.glob("*/artifact.json")):
            card = _read_card(path.parent)
            if card is None:
                continue
            if card["generator"] != generator:
                raise ValueError(
                    f"the card in {path.parent} was made on generator "
                    f"{card['generator'][:12]}, not the frozen {generator[:12]}: the rule is "
                    "registered for the frozen one"
                )
            out[card["id"]] = card
        return out

    current = held(root)
    strangers = [model for model in current if model not in registered]
    if strangers:
        raise ValueError(
            f"{root} holds a card for {', '.join(strangers)}, which is not one of the three "
            f"registered models ({', '.join(registered)})"
        )
    models = [
        {"id": model, "name": _name(model), "role": "card",
         "run": current[model]["run"] if model in current else None}
        for model in registered
    ]
    knobs: dict[str, _Any] = {}
    for dial in (*DIALS, *SHIPPED_DIALS):
        per = {model: _read(dial, current.get(model), model) for model in registered}
        statuses = [found["status"] for found in per.values()]
        knobs[dial] = {
            "shipped": dial in SHIPPED_DIALS or _loses_experimental(statuses),
            "models": per,
        }
    bridge: dict[str, _Any] | None = None
    replicated: list[dict[str, _Any]] | None = None
    bridges = held(root / "bridge")
    if bridges:
        bridge = {
            "models": [{"id": model, "name": _name(model), "role": "bridge", "run": card["run"]}
                       for model, card in bridges.items()],
            "knobs": {dial: {"models": {model: _read(dial, card, model)
                                        for model, card in bridges.items()}}
                      for dial in (*DIALS, *SHIPPED_DIALS)},
        }
        for card in bridges.values():
            archived = root / "generator-0" / str(card["run"]) / _cal.RECORDS_FILE
            if archived.is_file():
                replicated = replication(card["records"],
                                         _by_arm(_cal.read_records(archived)))
    outcome = {"rule_version": RULE_VERSION, "rule": RULE, "generator": generator,
               "models": models, "knobs": knobs, "bridge": bridge, "replication": replicated}
    normal: dict[str, _Any] = _json.loads(_json.dumps(outcome))
    return normal


# ---------------------------------------------------------------------------
# the outcome as a page
# ---------------------------------------------------------------------------


def render_reading(found: _Mapping[str, _Any], *, who: str | None = None) -> list[str]:
    """One reading as lines: the verdict and its sentence on one line, then each contrast.  A
    line that says a dial did not move carries its interval and the 0.15 bound, since the
    sentence does."""
    lead = f"{who}: " if who else ""
    words = str(found["words"])
    lines = [f"- {lead}**{found['status']}**. {words[:1].upper()}{words[1:]}."]
    for contrast in found["contrasts"]:
        if contrast["delta"] is None:
            lines.append(f"  - {contrast['role']}, `{contrast['a']}` less `{contrast['b']}`: "
                         "not computed")
            continue
        met = "meets the rule" if contrast["meets"] else (
            "meets the rule the other way" if contrast["the_other_way"] else "not met")
        lines.append(
            f"  - {contrast['role']}, `{contrast['a']}` less `{contrast['b']}`: "
            f"{_f(contrast['delta'])}, 95% interval "
            f"{_span(contrast['low'], contrast['high'])}; {met}"
        )
    return lines


def render_replication(rows: _Sequence[_Mapping[str, _Any]]) -> list[str]:
    """The replication check as a table.  No row words a difference as a dial's effect."""
    lines = [
        "| arm | read on | bridge | generator-0 card | bridge less card | 95% interval | drift |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        interval = "n/a" if row["low"] is None else f"{_f(row['low'])} to {_f(row['high'])}"
        drift = "not computed" if row["drift"] is None else ("yes" if row["drift"] else "no")
        lines.append(
            f"| `{row['arm']}` | {row['predicate']} | {_f(row['bridge'])} | {_f(row['card'])} | "
            f"{_f(row['delta'])} | {interval} | {drift} |"
        )
    return lines


REPLICATION_WORDS = (
    "Each depth arm of this run against the generator-0 card of the same model, paired by seed. "
    "The depth tasks are the same in content at every generator, so a difference here is a "
    "change in the model or its serving between the two runs. Drift is an interval that excludes "
    "zero with a difference of at least 0.15. It triggers nothing."
)
BRIDGE_WORDS = (
    "A record of the same design on the model the generator-0 cards and the knob probe ran on. "
    "It is not a published card, and it counts toward no dial's label."
)


def _ordered(knobs: _Mapping[str, _Any]) -> list[str]:
    """The dials a mapping holds in the registered order, the nine and then the three shipped:
    an outcome read back from its file has its keys sorted, so no order is taken from it."""
    return [dial for dial in (*DIALS, *SHIPPED_DIALS) if dial in knobs]


def _says(row: _Mapping[str, _Any], names: _Mapping[str, str]) -> str:
    moved = [name for model, name in names.items() if row["models"][model]["status"] == MOVES]
    easier = [name for model, name in names.items()
              if row["models"][model]["status"] == TOP_EASIER]
    if moved and not easier:
        return f"loses \"experimental\": it moves on {', '.join(moved)}, and its top is easier " \
               "on no current model"
    if moved:
        return (f"stays experimental: it moves on {', '.join(moved)}, and its top is easier on "
                f"{', '.join(easier)}")
    return "stays experimental: it moves on no current model"


def render_outcome(outcome: _Mapping[str, _Any]) -> str:
    """The outcome as a page: the rule, the models, each of the nine dials with its reading on
    each current model, the three shipped dials' readings, and the bridge's own section with
    the replication check."""
    names = {entry["id"]: entry["name"] for entry in outcome["models"]}
    lines = [
        "# The experimental dials, measured on the version 2 cards",
        "",
        "## The rule",
        "",
        str(outcome["rule"]),
        "",
        f"The rule's version is `{outcome['rule_version']}`, and every card here was made on "
        f"generator `{outcome['generator']}`.",
        "",
        "## The models",
        "",
    ]
    for entry in outcome["models"]:
        filed = f"card `{entry['run']}`" if entry["run"] else "no card filed"
        lines.append(f"- {entry['name']} (`{entry['id']}`): {filed}")
    lines += ["", "## The nine dials", ""]
    for dial in DIALS:
        if dial not in outcome["knobs"]:
            continue
        row = outcome["knobs"][dial]
        lines += [f"### {dial}", "", f"It {_says(row, names)}.", ""]
        for model in names:
            lines += render_reading(row["models"][model], who=names[model])
        lines.append("")
    shipped = [dial for dial in SHIPPED_DIALS if dial in outcome["knobs"]]
    if shipped:
        lines += [
            "## The three dials already shipped",
            "",
            "faults, history and shape shipped from the knob probe and stay shipped whatever "
            "these cards show. They are read by the same rule on the probe's own contrasts, and "
            "these readings decide nothing.",
            "",
        ]
        for dial in shipped:
            lines += [f"### {dial}", ""]
            for model in names:
                lines += render_reading(outcome["knobs"][dial]["models"][model],
                                        who=names[model])
            lines.append("")
    bridge = outcome.get("bridge")
    if bridge is not None:
        for entry in bridge["models"]:
            lines += [f"## The bridge record, {entry['id']}", "", BRIDGE_WORDS, ""]
            for dial in _ordered(bridge["knobs"]):
                found = bridge["knobs"][dial]["models"][entry["id"]]
                lines += render_reading(found, who=dial)
            lines.append("")
        if outcome.get("replication") is not None:
            lines += ["### The replication check", "", REPLICATION_WORDS, ""]
            lines += render_replication(outcome["replication"])
            lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


# ---------------------------------------------------------------------------
# the block for knob_status.json
# ---------------------------------------------------------------------------

STATUS_KEY = "measured_0_5_0"
"""The status file's key for this measurement, beside the probe's own, which is never edited."""


def _cell(found: _Mapping[str, _Any], run: str | None, generator: str) -> dict[str, _Any]:
    return {
        "status": found["status"],
        "reason": found["reason"],
        "base": dict(found["base"]),
        "top": dict(found["top"]),
        "contrasts": [
            {"a": c["a"], "b": c["b"], "role": c["role"], "delta": c["delta"],
             "interval": [c["low"], c["high"]], "meets": c["meets"]}
            for c in found["contrasts"] if c["role"] in ("decision", "control")
        ],
        "generator": generator,
        "run": run,
    }


def _models_block(entries: _Sequence[_Mapping[str, _Any]]) -> dict[str, _Any]:
    return {str(entry["id"]): {"name": entry["name"], "role": entry["role"], "run": entry["run"]}
            for entry in entries}


def status_block(outcome: _Mapping[str, _Any]) -> dict[str, _Any]:
    """`knob_status.json`'s `measured_0_5_0`, from an outcome: the rule's version and text, the
    generator, the current models, and per dial whether it loses "experimental" and, per
    model, its status, its reason, its base and top arms with strict pass@1, its decision and
    control contrasts with their difference, interval and whether each met the rule, the
    generator and the card's folder.  The bridge's readings are under `bridge`, and nowhere
    else."""
    generator = str(outcome["generator"])
    runs = {entry["id"]: entry["run"] for entry in outcome["models"]}
    block: dict[str, _Any] = {
        "rule_version": outcome["rule_version"],
        "rule": outcome["rule"],
        "generator": generator,
        "models": _models_block(outcome["models"]),
        "knobs": {
            dial: {"shipped": outcome["knobs"][dial]["shipped"],
                   "models": {model: _cell(outcome["knobs"][dial]["models"][model], run,
                                           generator)
                              for model, run in runs.items()}}
            for dial in _ordered(outcome["knobs"])
        },
        "bridge": None,
    }
    bridge = outcome.get("bridge")
    if bridge is not None:
        bridge_runs = {entry["id"]: entry["run"] for entry in bridge["models"]}
        block["bridge"] = {
            "models": _models_block(bridge["models"]),
            "knobs": {
                dial: {"models": {model: _cell(bridge["knobs"][dial]["models"][model], run,
                                               generator)
                                  for model, run in bridge_runs.items()}}
                for dial in _ordered(bridge["knobs"])
            },
        }
    normal: dict[str, _Any] = _json.loads(_json.dumps(block))
    return normal


_END = "\n}\n"
_MEMBER = f',\n  "{STATUS_KEY}": '


def without_status(text: str) -> str:
    """A status file's text less its `measured_0_5_0` member: the file as the probe left it,
    byte for byte, since `write_status` adds the member last and changes nothing before it."""
    head, found, _ = text.partition(_MEMBER)
    return head + _END if found else text


def write_status(outcome: _Mapping[str, _Any], path: _pathlib.Path) -> None:
    """Add the outcome's block to the status file at `path` as its last member.  Every byte
    before it stays as it was: the probe's record is history and is not rewritten.  Written
    again, the member is replaced and the file is the same."""
    path = _pathlib.Path(path)
    before = without_status(path.read_text(encoding="utf-8"))
    if not before.endswith(_END):
        raise ValueError(f"{path} does not end as a status file does, so nothing is added to it")
    member = _json.dumps(status_block(outcome), indent=2).replace("\n", "\n  ")
    path.write_text(before[: -len(_END)] + _MEMBER + member + _END, encoding="utf-8")


# ---------------------------------------------------------------------------
# the command line (a module, not a command of the tool)
# ---------------------------------------------------------------------------

OUTCOME_FILES = ("outcome.json", "outcome.md")


def _texts(outcome: _Mapping[str, _Any]) -> dict[str, str]:
    return {
        "outcome.json": _json.dumps(outcome, indent=2, sort_keys=True) + "\n",
        "outcome.md": render_outcome(outcome),
    }


def build_parser() -> _argparse.ArgumentParser:
    parser = _argparse.ArgumentParser(
        prog="python -m poisson_tasks.measurement",
        description="The measurement of the experimental dials on the version 2 cards: read a "
        "calibration folder and write the outcome, or check a filed outcome against the records.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("analyze", help="read every card's records by the registered rule")
    p.add_argument("root", type=_pathlib.Path,
                   help="the calibration folder: the cards, bridge/ and generator-0/")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--into", type=_pathlib.Path,
                       help="the folder outcome.json and outcome.md are written into")
    group.add_argument("--check", type=_pathlib.Path,
                       help="a folder holding a filed outcome: write nothing, exit 0 when both "
                            "files rebuild byte for byte and 4 when either differs")
    return parser


def main(argv: _Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(list(_sys.argv[1:] if argv is None else argv))
    try:
        texts = _texts(analyze(args.root))
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=_sys.stderr, flush=True)
        return 1
    if args.into is not None:
        args.into.mkdir(parents=True, exist_ok=True)
        for name, text in texts.items():
            (args.into / name).write_text(text, encoding="utf-8")
        print(f"wrote {args.into / OUTCOME_FILES[0]} and {args.into / OUTCOME_FILES[1]}",
              flush=True)
        return 0
    differ = [
        name for name, text in texts.items()
        if not (args.check / name).is_file()
        or (args.check / name).read_text(encoding="utf-8") != text
    ]
    if differ:
        print(f"{' and '.join(differ)} in {args.check} "
              f"{'is' if len(differ) == 1 else 'are'} not what the records give", flush=True)
        return 4
    print(f"{args.check} holds the outcome the records give, byte for byte", flush=True)
    return 0


if __name__ == "__main__":
    _sys.exit(main())
