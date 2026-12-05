"""The rule that leaves a version 2 card's arm void, read from its records alone.

A complete arm is void when its instrument rate is above `VOID_INSTRUMENT`, when more than
`PHASE1_LENGTH_STOPS` of its model calls were cut at the completion limit, or when more than
`PHASE1_NO_CALL` of its scored episodes made no tool call and its dial's base arm's share is above
that too (on a top arm alone that share is the dial's effect, scored as failures).

The card's run driver (`card_run`) applies the rule while it runs; recomputing a stored card
(`card_v2.build`, through `measurement.void_arms`) applies it to the records on disk.  The rule
lives here, apart from the driver, because the driver runs a model and needs the `verifiers`
extra, and recomputing a card does not: this module imports nothing from `verifiers`, so
`card --check` of a version 2 card works on the plain install.
"""

from __future__ import annotations

import functools as _functools
from collections.abc import Mapping as _Mapping
from collections.abc import Sequence as _Sequence
from typing import Any as _Any

from poisson_tasks import calibration as _cal
from poisson_tasks.knobs import arm_id as _arm_id

__all__ = [
    "PHASE1_LENGTH_STOPS",
    "PHASE1_NO_CALL",
    "VOID_INSTRUMENT",
    "base_of",
    "complete",
    "length_stop_share",
    "no_call_share",
    "void_arms",
]

PHASE1_LENGTH_STOPS = 0.02
"""Phase 1 stops when more than this share of its model calls ended at the completion limit;
an arm of the run above it is void."""
PHASE1_NO_CALL = _cal.NO_CALL_THRESHOLD
VOID_INSTRUMENT = _cal.INSTRUMENT_THRESHOLD


def _knob(arm: str) -> str:
    return arm.split(":", 1)[0]


@_functools.cache
def _first_levels() -> tuple[str, ...]:
    """The version 2 card's base arms, then its arms on a tool file, in the card's order: for
    each dial the first of these with its knob is the dial's first level."""
    groups = _cal.card_v2_groups()
    return tuple(_arm_id(spec) for spec in (*groups["bases"], *groups["own"]))


def no_call_share(rows: _Sequence[_cal.EpisodeRecord]) -> float | None:
    """The share of the scored episodes in `rows` that made no tool call, or `None` with none
    scored."""
    kept = _cal.scored(rows)
    if not kept:
        return None
    return sum(1 for row in kept if _cal._made_no_call(row)) / len(kept)


def length_stop_share(rows: _Sequence[_cal.EpisodeRecord]) -> float:
    """The share of the model calls in `rows` cut at the completion limit, 0 with no call."""
    calls = sum(row.turns for row in rows)
    return sum(row.length_stops or 0 for row in rows) / calls if calls else 0.0


def base_of(arm: str) -> str:
    """The arm a no-call share is read against: the dial's first level."""
    knob = _knob(arm)
    return next((base for base in _first_levels() if _knob(base) == knob), arm)


def complete(rows: _Sequence[_cal.EpisodeRecord], *, seeds: _Sequence[int], attempts: int) -> bool:
    """Whether `rows` hold at least `attempts` episodes on every one of `seeds`."""
    counts: dict[int, int] = {}
    for row in rows:
        counts[row.seed] = counts.get(row.seed, 0) + 1
    return all(counts.get(seed, 0) >= attempts for seed in seeds)


def void_arms(
    records: _Mapping[str, _Sequence[_cal.EpisodeRecord]],
    tallies: _Mapping[str, _Mapping[str, int]],
    *,
    arms: _Sequence[str],
    seeds: _Sequence[int],
    attempts: int,
) -> list[dict[str, _Any]]:
    """The complete arms among `arms` that are void, each with its causes, in the order of `arms`:
    an instrument rate above `VOID_INSTRUMENT` (`instrument`); more than `PHASE1_LENGTH_STOPS` of
    the arm's model calls cut by the completion limit, an instrument cause too (`length_stops`);
    and a no-call share above `PHASE1_NO_CALL` when the dial's base arm's is above it as well
    (`no_call`)."""
    shares = {arm: no_call_share(records.get(arm, ())) for arm in arms}
    out: list[dict[str, _Any]] = []
    for arm in arms:
        rows = list(records.get(arm, ()))
        if not complete(rows, seeds=seeds, attempts=attempts):
            continue
        causes: list[dict[str, _Any]] = []
        rate = _cal.instrument_rate(rows, tallies.get(arm, {}))
        if rate > VOID_INSTRUMENT:
            causes.append({"cause": "instrument", "share": rate, "above": VOID_INSTRUMENT})
        length = length_stop_share(rows)
        if length > PHASE1_LENGTH_STOPS:
            causes.append({"cause": "length_stops", "share": length,
                           "above": PHASE1_LENGTH_STOPS})
        share, base = shares[arm], shares.get(base_of(arm))
        if (share is not None and share > PHASE1_NO_CALL
                and base is not None and base > PHASE1_NO_CALL):
            causes.append({"cause": "no_call", "share": share, "above": PHASE1_NO_CALL,
                           "base_arm": base_of(arm), "base_share": base})
        if causes:
            out.append({"arm": arm, "causes": causes})
    return out
