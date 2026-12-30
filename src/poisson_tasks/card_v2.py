"""The version 2 card: one model's reading on every dial of the 0.5.0 design.

A version 2 card is built from three things and nothing else: its provenance block (the run
path's, `card_run.provenance_block`), its records and its instrument tally per arm.  `build`
makes the artifact, `write` writes it as `artifact.json`, and `render` prints it as a document.
`cards.recompute` builds a filed card again from its own files and compares the bytes, so every
figure a card prints can be rebuilt by anyone who has the package.

What a dial's section holds
---------------------------
The card has a section for every dial of the design, the built-in dials in the design's order
and then `landed` and `lagged`, whose arms run on a tool file.  Those two are another kind of
task, reported in a part of their own, and nothing pairs or pools an arm of one kind with an arm
of the other.  A section holds:

* `levels`, a row for every arm of the dial, the plain levels in order and then the control
  arms: strict and leaky pass@1 with their task-clustered 95% intervals; the share of scored
  episodes with no tool call; the instrument share; the share of model calls cut at the
  completion limit; and, per scored episode, the mean model calls, tokens and dollars and the
  median seconds.  The dial's own columns follow (`COLUMNS`), each a share of the scored
  episodes that carry the figure, or a median for the first request's tokens.
* `adjacent`, each level against the next, under the cards' rule: a difference is called only
  when its paired interval excludes zero and it is at least the block's `delta_star`.  A pair
  is excluded when either level is saturated, as on every card.
* `against_first`, each level against the first, by the same rule, excluded only when both
  levels are saturated on the same side.  This is the table that shows a first step on a model
  whose base is at the ceiling.
* `measurement`, the dial read by the registered rule on this card's own records
  (`measurement.read_dial`).  Depth has none: it is on every card and was never experimental.
* on spread, `first_entry_code`: for each level, the share of scored episodes whose first entry
  code was each of `calibration.FIRST_ENTRY_CODES`.  It checks that the fix to spread's base
  task took, and it decides nothing.
* on depth, `reach`: the same two tables on leaky pass@1, since below its top level a depth
  task can fail strict by going past the goal.

A pair's `delta` is its `a` arm's strict pass@1 less its `b` arm's, `a` the lower level.

The bounds a pair is excluded by are the block's own, `saturation_low` and `saturation_high`.
A block made by the run path before it carried them is given the package's two, which have not
changed since the first card, and the artifact's block then holds them: every figure on a card
is computed under the block the card carries.

The artifact also keeps `cells`, one per arm with the figures every card's cells have, so what
reads a published card (its claims, `card`'s rows, the side-by-side) reads this one too.
"""

from __future__ import annotations

import json as _json
import pathlib as _pathlib
import re as _re
from collections.abc import Mapping as _Mapping
from collections.abc import Sequence as _Sequence
from typing import Any as _Any

from poisson_tasks import calibration as _cal
from poisson_tasks import measurement as _measurement

__all__ = [
    "CARD_VERSION",
    "DIALS",
    "OWN_DIALS",
    "COLUMNS",
    "Card",
    "as_provenance",
    "build",
    "text",
    "write",
    "read",
    "render",
]

CARD_VERSION = 2
OWN_DIALS: tuple[str, ...] = tuple(_cal._V2_OWN_DIALS)
"""The dials whose arms run on a tool file."""
DIALS: tuple[str, ...] = (*_cal._V2_DIALS, *OWN_DIALS)
"""Every dial of the version 2 card, in the order its sections come."""
COLUMNS: dict[str, tuple[str, ...]] = {
    "faults": ("gave_up_after_fault",),
    "history": ("first_request_prompt_tokens",),
    "timeouts": ("gave_up_after_fault",),
    "ratelimits": ("gave_up_after_fault",),
    "baddata": ("acted_on_bad_data", "read_again_after_bad"),
    "landed": ("retried_after_landed", "duplicate_write"),
    "lagged": ("acted_on_bad_data", "read_again_after_bad", "duplicate_write"),
}
"""Each dial's own columns, by the record field each is read from."""
_COLUMN_WORDS = {
    "gave_up_after_fault": "gave up after a fault",
    "first_request_prompt_tokens": "first request, median tokens",
    "acted_on_bad_data": "acted on bad data",
    "read_again_after_bad": "read again after a bad answer",
    "retried_after_landed": "retried after a landed timeout",
    "duplicate_write": "duplicate write",
}
_MEDIANS = ("first_request_prompt_tokens",)
EXCLUDED = "excluded"
REFUSED = "refused"
NOT_RUN = "not run"
"""A pair's call when it is not read: a saturated level, two arms that do not hold the same
tasks, or an arm with no scored episode."""

_LEVEL = _re.compile(r"[a-z]+:[a-z](\d+)")


def _knob(arm: str) -> str:
    return arm.split(":", 1)[0]


def _level(arm: str) -> int:
    found = _LEVEL.match(arm)
    if found is None:
        raise ValueError(f"{arm!r} is not an arm of a version 2 card")
    return int(found.group(1))


def _is_control(arm: str) -> bool:
    return "+" in arm


# ---------------------------------------------------------------------------
# the block, read as the cards' provenance
# ---------------------------------------------------------------------------


def _with_bounds(provenance: _Mapping[str, _Any]) -> dict[str, _Any]:
    block: dict[str, _Any] = _json.loads(_json.dumps(dict(provenance)))
    block.setdefault("saturation_low", _cal.SATURATION_LOW)
    block.setdefault("saturation_high", _cal.SATURATION_HIGH)
    return block


def as_provenance(block: _Mapping[str, _Any]) -> _cal.Provenance:
    """A version 2 block as the cards' `Provenance`: the fields the cards' own figures, claims
    and comparison read.  Strictness and split are left unset where they are the published
    design's, as every card's block leaves them, so two cards measured the same way compare
    equal."""
    entry = dict(block["models"][0])
    model: dict[str, _Any] = {
        "id": entry["id"],
        "revision": entry.get("revision"),
        "endpoint_host": entry.get("endpoint_host"),
    }
    if all(name in entry for name in _cal._RATE_FIELDS):
        model.update({name: entry[name] for name in _cal._RATE_FIELDS})
    strictness = block.get("strictness")
    split = block.get("split")
    first_call = str(block.get("first_call") or "")
    return _cal.Provenance(
        package_version=str(block["package_version"]),
        engine_hash=str(block["engine_hash"]),
        generator_hash=str(block["generator_hash"]),
        vocabulary_hash=str(block["vocabulary_hash"]),
        verifiers_version=str(block.get("verifiers_version") or "not recorded"),
        harness_id=str(block.get("harness")),
        models=[model],
        decoding=dict(block["decoding"]),
        seed_list=[int(seed) for seed in block["seed_list"]],
        seed_list_hash=str(block["seed_list_hash"]),
        S=int(block["S"]),
        n=int(block["n"]),
        k_values=[1],
        bootstrap_resamples=int(block["bootstrap_resamples"]),
        bootstrap_seed=int(block["bootstrap_seed"]),
        delta_star=float(block["delta_star"]),
        saturation_high=float(block.get("saturation_high", _cal.SATURATION_HIGH)),
        saturation_low=float(block.get("saturation_low", _cal.SATURATION_LOW)),
        instrument_threshold=float(block["instrument_threshold"]),
        no_call_threshold=float(block.get("no_call_threshold", _cal.NO_CALL_THRESHOLD)),
        rate_read_date=str(block.get("rate_read_date") or first_call[:10]),
        serving={str(name): dict(value) for name, value in dict(block["serving"]).items()},
        budget={"tokens": None, "wall_clock_seconds": None},
        max_model_calls=block.get("max_model_calls"),
        concurrency=block.get("concurrency"),
        arms=[str(arm) for arm in block["arms"]],
        strictness=None if strictness in (None, "strict") else str(strictness),
        split=None if split in (None, _cal.SPLIT) else str(split),
    )


# ---------------------------------------------------------------------------
# a level's row, and a pair
# ---------------------------------------------------------------------------

_ROW_FIGURES = ("strict", "strict_interval", "leaky", "leaky_interval", "no_call_share",
                "length_stop_share", "model_calls", "tokens", "reasoning_tokens", "dollars",
                "seconds")


def _row(
    arm: str,
    rows: _Sequence[_cal.EpisodeRecord],
    tally: _Mapping[str, int],
    cell: _Mapping[str, _Any] | None,
    *,
    complete: bool,
    void: str | None,
) -> dict[str, _Any]:
    kept = _cal.scored(rows)
    out: dict[str, _Any] = {
        "arm": arm, "level": _level(arm), "control": _is_control(arm), "episodes": len(kept),
        "complete": complete, "void": void,
    }
    out.update({name: None for name in _ROW_FIGURES})
    out["instrument_share"] = _cal.instrument_rate(rows, dict(tally) or None) if rows else None
    if cell is not None:
        calls = sum(row.turns for row in kept)
        reported = [row.reasoning_tokens for row in kept if row.reasoning_tokens is not None]
        out.update({
            "strict": cell["pass_at_1"],
            "strict_interval": list(cell["pass_at_1_interval"]),
            "leaky": cell["leaky_at_1"],
            "leaky_interval": list(cell["leaky_at_1_interval"]),
            "no_call_share": cell["no_call_share"],
            "length_stop_share": (
                sum(row.length_stops or 0 for row in kept) / calls if calls else 0.0),
            "model_calls": cell["model_calls_mean"],
            "tokens": cell["tokens_mean"],
            "reasoning_tokens": (
                sum(reported) / len(reported)
                if reported and cell["reasoning_tokens"] is not None else None),
            "dollars": None if cell["dollars"] is None else cell["dollars"] / len(kept),
            "seconds": cell["episode_seconds_median"],
        })
    if _knob(arm) == "depth":
        out["overshoot_share"] = None if cell is None else cell["overshoot_share"]
    for column in COLUMNS.get(_knob(arm), ()):
        values = [value for row in kept if (value := getattr(row, column)) is not None]
        if not values:
            out[column] = None
        elif column in _MEDIANS:
            import statistics

            out[column] = statistics.median(values)
        else:
            out[column] = sum(1 for value in values if value) / len(values)
    return out


def _pair(
    a: str,
    b: str,
    by_arm: _Mapping[str, _Sequence[_cal.EpisodeRecord]],
    block: _Mapping[str, _Any],
    *,
    either: bool,
    predicate: str = "strict",
) -> dict[str, _Any]:
    """One pair of levels under the cards' rule.  `either` excludes it when either level is
    saturated (adjacent levels); otherwise only when both are, on the same side."""
    out: dict[str, _Any] = {"a": a, "b": b, "delta": None, "low": None, "high": None,
                            "call": NOT_RUN, "reason": None}
    left, right = _cal.scored(by_arm.get(a, ())), _cal.scored(by_arm.get(b, ()))
    empty = [arm for arm, cell in ((a, left), (b, right)) if not cell]
    if empty:
        out["reason"] = " and ".join(empty) + " has no scored episode"
        return out
    rate = _cal.pass_at_1 if predicate == "strict" else _cal._leaky_at_1
    low, high = float(block["saturation_low"]), float(block["saturation_high"])
    rates = {a: rate(left), b: rate(right)}
    at_top = [arm for arm, value in rates.items() if value >= high]
    at_bottom = [arm for arm, value in rates.items() if value <= low]
    if either and (at_top or at_bottom):
        out["call"] = EXCLUDED
        out["reason"] = "saturated: " + ", ".join(dict.fromkeys([*at_top, *at_bottom]))
        return out
    if not either and (len(at_top) == 2 or len(at_bottom) == 2):
        out["call"] = EXCLUDED
        out["reason"] = "both saturated on the same side"
        return out
    try:
        found = _cal.paired_delta(
            left, right, resamples=int(block["bootstrap_resamples"]),
            seed=int(block["bootstrap_seed"]), predicate=predicate)
    except ValueError as error:
        out["call"] = REFUSED
        out["reason"] = str(error)
        return out
    clear = not (found.low <= 0.0 <= found.high)
    called = clear and abs(found.point) >= float(block["delta_star"])
    out.update(delta=found.point, low=found.low, high=found.high,
               call=_cal.DISTINGUISHABLE if called else _cal.TOO_SMALL)
    return out


def _complete(rows: _Sequence[_cal.EpisodeRecord], seeds: _Sequence[int], attempts: int) -> bool:
    counts: dict[int, int] = {}
    for row in rows:
        counts[row.seed] = counts.get(row.seed, 0) + 1
    return all(counts.get(seed, 0) >= attempts for seed in seeds)


# ---------------------------------------------------------------------------
# the artifact
# ---------------------------------------------------------------------------


def build(
    provenance: _Mapping[str, _Any],
    records: _Sequence[_cal.EpisodeRecord],
    tallies: _Mapping[str, _Mapping[str, int]],
) -> dict[str, _Any]:
    """A version 2 card's artifact, from its provenance block, its records and its instrument
    tally per arm: `card_version`, the block, `dials` (dial to its section, see the module's
    docstring) and `cells`, with the run's `design`, `role` and `model`, whether every arm is
    `complete`, the `arms_complete` and how many `records` it was built from.  The answer is
    plain JSON values, so a card read back from its file is the card that was built."""
    block = _with_bounds(provenance)
    prov = as_provenance(block)
    arms = [str(arm) for arm in block["arms"]]
    seeds, attempts = [int(seed) for seed in block["seed_list"]], int(block["n"])
    model = str(block["models"][0]["id"])
    by_arm: dict[str, list[_cal.EpisodeRecord]] = {}
    for row in records:
        by_arm.setdefault(row.arm_id, []).append(row)
    void = _measurement.void_arms(by_arm, tallies, arms=arms, seeds=seeds, attempts=attempts)
    complete = [arm for arm in arms if _complete(by_arm.get(arm, ()), seeds, attempts)]

    cells: dict[str, dict[str, _Any]] = {}
    for arm in arms:
        rows = by_arm.get(arm, [])
        if not _cal.scored(rows):
            continue
        figures = _cal._cell_figures((arm, model), rows, prov, dict(tallies.get(arm, {})) or None)
        if not any(row.reasoning_tokens is not None for row in _cal.scored(rows)):
            # no answer reported a reasoning count: not known, which is not zero
            figures["reasoning_tokens"] = None
            figures["reasoning_share"] = None
        cells[arm] = figures

    dials: dict[str, _Any] = {}
    for dial in DIALS:
        mine = [arm for arm in arms if _knob(arm) == dial]
        if not mine:
            continue
        plain = sorted((arm for arm in mine if not _is_control(arm)), key=_level)
        controls = [arm for arm in mine if _is_control(arm)]
        part: dict[str, _Any] = {
            "own_tools": dial in OWN_DIALS,
            "columns": list(COLUMNS.get(dial, ())),
            "levels": [
                _row(arm, by_arm.get(arm, ()), tallies.get(arm, {}), cells.get(arm),
                     complete=arm in complete, void=void.get(arm))
                for arm in (*plain, *controls)
            ],
            "adjacent": [_pair(a, b, by_arm, block, either=True)
                         for a, b in zip(plain, plain[1:], strict=False)],
            "against_first": [_pair(plain[0], b, by_arm, block, either=False)
                              for b in plain[1:]],
            "measurement": None if dial == "depth" else _measurement.read_dial(
                dial, by_arm, model=model, seeds=seeds, attempts=attempts, void=void),
        }
        if dial == "depth":
            part["reach"] = {
                "adjacent": [_pair(a, b, by_arm, block, either=True, predicate="leaky")
                             for a, b in zip(plain, plain[1:], strict=False)],
                "against_first": [_pair(plain[0], b, by_arm, block, either=False,
                                        predicate="leaky") for b in plain[1:]],
            }
        if dial == "spread":
            shares: dict[str, _Any] = {}
            for arm in plain:
                kept = _cal.scored(by_arm.get(arm, ()))
                shares[arm] = {
                    code: (sum(1 for row in kept if row.first_entry_code == code) / len(kept)
                           if kept else None)
                    for code in _cal.FIRST_ENTRY_CODES
                }
            part["first_entry_code"] = shares
        dials[dial] = part

    artifact = {
        "card_version": CARD_VERSION,
        "design": block.get("design"),
        "role": block.get("role"),
        "model": model,
        "complete": len(complete) == len(arms),
        "arms_complete": complete,
        "records": len(records),
        "provenance": block,
        "dials": dials,
        "cells": [cells[arm] for arm in arms if arm in cells],
    }
    normal: dict[str, _Any] = _json.loads(_json.dumps(artifact))
    return normal


def text(artifact: _Mapping[str, _Any]) -> str:
    """`artifact.json`'s text: keys sorted, so two writes of one artifact are one file."""
    return _json.dumps(artifact, indent=2, sort_keys=True) + "\n"


def write(artifact: _Mapping[str, _Any], path: _pathlib.Path) -> _pathlib.Path:
    """The artifact as `artifact.json`, which `cards.recompute` compares a rebuilt card with."""
    path = _pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text(artifact), encoding="utf-8")
    return path


def read(path: _pathlib.Path) -> dict[str, _Any] | None:
    """The version 2 artifact stored at `path`, or `None` when the file holds a card of the
    first design."""
    stored: dict[str, _Any] = _json.loads(_pathlib.Path(path).read_text(encoding="utf-8"))
    return stored if stored.get("card_version") == CARD_VERSION and "dials" in stored else None


def _sections(artifact: _Mapping[str, _Any]) -> list[tuple[str, _Any]]:
    """The artifact's sections in the card's order of dials.  A stored artifact's keys are
    sorted, so the order is taken from `DIALS` and never from the mapping."""
    held = artifact["dials"]
    return [(dial, held[dial]) for dial in DIALS if dial in held]


class Card(_cal.Artifact):
    """A version 2 card as everything that reads a published card takes one: its `cells`, its
    adjacent levels as the cards' `pairs` (strict) and `reach_pairs` (depth on leaky), and its
    block as the cards' `Provenance`.  `stored` is the artifact itself, and `as_dict` gives it
    back, so a rebuilt card's `as_dict()` is its `artifact.json`."""

    stored: dict[str, _Any]

    def __init__(self, stored: _Mapping[str, _Any]) -> None:
        held: dict[str, _Any] = _json.loads(_json.dumps(dict(stored)))
        model = str(held["model"])

        def pair_rows(dial: str, rows: _Sequence[_Mapping[str, _Any]], predicate: str | None
                      ) -> list[dict[str, _Any]]:
            out = []
            for row in rows:
                entry = {
                    "model": model, "knob": dial, "level_a": _level(row["a"]),
                    "level_b": _level(row["b"]), "arm_a": row["a"], "arm_b": row["b"],
                    "delta": row["delta"], "low": row["low"], "high": row["high"],
                    "verdict": row["call"], "reason": row.get("reason"),
                }
                if predicate is not None:
                    entry["predicate"] = predicate
                out.append(entry)
            return out

        parts = _sections(held)
        pairs = [row for dial, part in parts for row in pair_rows(dial, part["adjacent"], None)]
        reach = [row for dial, part in parts if "reach" in part
                 for row in pair_rows(dial, part["reach"]["adjacent"], "leaky")]
        super().__init__(cells=list(held["cells"]), pairs=pairs, orderings=[],
                         provenance=as_provenance(held["provenance"]), reach_pairs=reach)
        object.__setattr__(self, "stored", held)

    def as_dict(self) -> dict[str, _Any]:
        out: dict[str, _Any] = _json.loads(_json.dumps(self.stored))
        return out


# ---------------------------------------------------------------------------
# the document
# ---------------------------------------------------------------------------


def _f(value: _Any) -> str:
    if value is None:
        return "n/a"
    text_ = f"{float(value):.3f}"
    return "0.000" if text_ == "-0.000" else text_


def _interval(value: _Sequence[_Any] | None) -> str:
    if value is None or value[0] is None:
        return "n/a"
    return f"[{_f(value[0])}, {_f(value[1])}]"


def _one(value: _Any) -> str:
    return "n/a" if value is None else f"{float(value):.1f}"


def _money(value: _Any) -> str:
    return "n/a" if value is None else f"{float(value):.5f}"


def _pair_table(rows: _Sequence[_Mapping[str, _Any]]) -> list[str]:
    lines = ["| level | less level | difference | 95% paired interval | call |",
             "|---|---|---|---|---|"]
    for row in rows:
        interval = None if row["low"] is None else (row["low"], row["high"])
        call = str(row["call"])
        if row.get("reason"):
            call = f"{call}: {row['reason']}"
        lines.append(f"| `{row['a']}` | `{row['b']}` | {_f(row['delta'])} | "
                     f"{_interval(interval)} | {call} |")
    return lines


def _dial_lines(dial: str, part: _Mapping[str, _Any], h: str) -> list[str]:
    columns = [str(column) for column in part["columns"]]
    extra = "".join(f" {_COLUMN_WORDS.get(column, column)} |" for column in columns)
    lines = [
        f"{h} {dial}", "",
        f"{h}# Levels", "",
        "| arm | kind | strict pass@1 | 95% interval | leaky pass@1 | leaky 95% interval | "
        "no tool call | instrument | cut at the limit |" + extra + " state |",
        "|" + "---|" * (10 + len(columns)),
    ]
    for row in part["levels"]:
        state = "complete" if row["complete"] else "not complete"
        if row["void"]:
            state = f"void: {row['void']}"
        values = "".join(
            f" {_one(row.get(column)) if column in _MEDIANS else _f(row.get(column))} |"
            for column in columns)
        lines.append(
            f"| `{row['arm']}` | {'control' if row['control'] else 'level'} | "
            f"{_f(row['strict'])} | {_interval(row['strict_interval'])} | {_f(row['leaky'])} | "
            f"{_interval(row['leaky_interval'])} | {_f(row['no_call_share'])} | "
            f"{_f(row['instrument_share'])} | {_f(row['length_stop_share'])} |{values} {state} |"
        )
    lines += [
        "", f"{h}# Cost and time", "",
        "| arm | scored episodes | model calls | tokens | reasoning tokens | dollars | "
        "median seconds |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in part["levels"]:
        reasoning = "not reported" if row["reasoning_tokens"] is None else _one(
            row["reasoning_tokens"])
        lines.append(
            f"| `{row['arm']}` | {row['episodes']} | {_one(row['model_calls'])} | "
            f"{_one(row['tokens'])} | {reasoning} | {_money(row['dollars'])} | "
            f"{_one(row['seconds'])} |"
        )
    lines += ["", f"{h}# Each level against the first", "", *_pair_table(part["against_first"]),
              "", f"{h}# Adjacent levels", "", *_pair_table(part["adjacent"])]
    reach = part.get("reach")
    if reach is not None:
        lines += [
            "", f"{h}# Reaching the goal", "",
            "Below its top level a depth task can fail strict by going past the goal, so depth "
            "is also read on leaky pass@1, with the share of scored episodes that went past it.",
            "",
            "| arm | went past the goal |", "|---|---|",
            *(f"| `{row['arm']}` | {_f(row.get('overshoot_share'))} |"
              for row in part["levels"]),
            "", "Each level against the first, on leaky pass@1:", "",
            *_pair_table(reach["against_first"]),
            "", "Adjacent levels, on leaky pass@1:", "", *_pair_table(reach["adjacent"]),
        ]
    found = part.get("measurement")
    if found is not None:
        note = "" if dial in _measurement.DIALS else (
            " This dial shipped from the knob probe and stays shipped; the reading decides "
            "nothing.")
        lines += ["", f"{h}# Measurement", "",
                  "The dial read by the registered rule on this card's own records." + note, "",
                  *_measurement.render_reading(found)]
    codes = part.get("first_entry_code")
    if codes:
        names = list(_cal.FIRST_ENTRY_CODES)
        lines += [
            "", f"{h}# The first entry code sent", "",
            "The share of each level's scored episodes by the first entry code sent. The base "
            "level has three empty answers to leave out and the top none. This is a check on "
            "the task, and it decides nothing.", "",
            "| arm | " + " | ".join(names) + " |", "|" + "---|" * (1 + len(names)),
            *(f"| `{row['arm']}` | "
              + " | ".join(_f(codes[row["arm"]].get(name)) for name in names) + " |"
              for row in part["levels"] if row["arm"] in codes),
        ]
    return [*lines, ""]


def _provenance_lines(artifact: _Mapping[str, _Any], h: str) -> list[str]:
    block = artifact["provenance"]
    void = [str(row["arm"]) for _dial, part in _sections(artifact) for row in part["levels"]
            if row.get("void")]

    def said(value: _Any) -> str:
        if value is None:
            return "not recorded"
        if isinstance(value, bool):
            return "yes" if value else "no"
        return str(value)

    entry = dict(block["models"][0])
    serving = dict(dict(block.get("serving") or {}).get(str(entry.get("id"))) or {})
    produced = dict(block.get("produced_by") or {})
    own = dict(block.get("own_tools") or {})
    run = dict(block.get("run") or {})
    phase1 = dict(run.get("phase1") or {})
    tokenizer = dict(block.get("tokenizer") or {})
    decoding = dict(block.get("decoding") or {})
    groups: list[tuple[str, list[tuple[str, _Any]]]] = [
        ("Package", [
            ("package version", block.get("package_version")),
            ("produced by", produced.get("command")),
            ("arguments", ", ".join(f"{key} {value}" for key, value in
                                    dict(produced.get("arguments") or {}).items()) or None),
        ]),
        ("Generator", [
            ("built-in generator", f"`{block.get('generator_hash')}` at label "
                                   f"\"{block.get('generator_version')}\""),
            ("own-tools generator", f"`{block.get('own_generator_hash')}` at label "
                                    f"\"{block.get('own_generator_version')}\""),
            ("engine", f"`{block.get('engine_hash')}`"),
            ("vocabulary", f"`{block.get('vocabulary_hash')}`"),
            ("tokenizer", f"{tokenizer.get('encoding')}, file `{tokenizer.get('sha256')}`"),
        ]),
        ("Tasks", [
            ("tasks per arm", block.get("S")),
            ("attempts per task", block.get("n")),
            ("seed list", f"`{block.get('seed_list_hash')}`"),
            ("arms, in the order they ran", ", ".join(f"`{arm}`" for arm in block["arms"])),
            ("strictness", block.get("strictness")),
            ("split", block.get("split")),
            ("model calls an episode may make", block.get("max_model_calls")),
            ("episodes in flight at once", block.get("concurrency")),
        ]),
        ("The tool file", [
            (key.replace("_", " "), f"`{value}`" if "sha256" in key or "hash" in key else value)
            for key, value in own.items() if not isinstance(value, (dict, list))
        ]),
        ("Model", [
            ("asked for", f"`{entry.get('id')}`"),
            ("the answers named", ", ".join(f"`{name}`" for name in
                                             block.get("answer_models") or []) or None),
            ("first call (UTC)", block.get("first_call")),
            ("last call (UTC)", block.get("last_call")),
        ]),
        ("Serving", [
            (key.replace("_", " "), " ".join(value) if isinstance(value, list) else value)
            for key, value in serving.items() if not isinstance(value, dict)
        ]),
        ("Decoding", [(name, decoding.get(name)) for name in _cal.SAMPLING_FIELDS]),
        ("Prices", [
            ("input, dollars per million tokens", entry.get("input_rate")),
            ("cached input", entry.get("cached_input_rate")),
            ("output", entry.get("output_rate")),
            ("read on", block.get("rate_read_date")),
            ("prompt length the price holds up to",
             block.get("prompt_length_threshold") or "no threshold"),
        ]),
        ("Run", [
            ("phase 1", "passed" if phase1.get("passed") else "not passed"),
            ("resumes", len(run.get("resumes") or [])),
            ("re-runs", ", ".join(f"`{item.get('arm')}` ({item.get('cause')})"
                                  for item in run.get("reruns") or []) or "none"),
            ("void arms", ", ".join(f"`{arm}`" for arm in void) or "none"),
        ]),
        ("Analysis", [
            ("bootstrap resamples", block.get("bootstrap_resamples")),
            ("bootstrap seed", block.get("bootstrap_seed")),
            ("smallest difference called", block.get("delta_star")),
            ("saturation bounds", f"{block.get('saturation_low')} and "
                                  f"{block.get('saturation_high')}"),
            ("floor", block.get("floor")),
            ("ceiling", block.get("ceiling")),
            ("instrument threshold", block.get("instrument_threshold")),
            ("the measurement rule's version", block.get("rule_version")),
        ]),
    ]
    lines = [f"{h} Provenance", ""]
    for title, rows in groups:
        lines += [f"{h}# {title}", "", *(f"- {name}: {said(value)}" for name, value in rows), ""]
    return lines


def render(artifact: _Mapping[str, _Any], *, depth: int = 1, title: str | None = None) -> str:
    """The card as a document: a section per dial, the dials on the built-in tasks first and
    the two on a tool file in a part of their own, then the provenance.  `depth` is the heading
    depth of the card's title, for a card set inside a page, and `title` the title's words."""
    h1 = "#" * depth
    h2, h3 = h1 + "#", h1 + "##"
    block = artifact["provenance"]
    model = str(artifact["model"])
    role = "a bridge record, not a published card" if artifact.get("role") == "bridge" else (
        "a published card's design")
    state = "every arm is complete" if artifact.get("complete") else (
        f"{len(artifact.get('arms_complete') or [])} of {len(block['arms'])} arms are complete")
    attempts = "1 attempt" if int(block["n"]) == 1 else f"{block['n']} attempts"
    lines = [
        f"{h1} {title or f'{model}, card version 2'}", "",
        f"One model's result on these tasks: `{model}`, {block['S']} tasks an arm at "
        f"{attempts} each, {role}; {state}. It ranks no models and says nothing "
        "about another model or other tasks.", "",
        f"{h2} How to read it", "",
        "- A rate is the share of this model's attempts that reached the goal and stopped there "
        "(strict) or reached it at all (leaky). A task counts once, as its mean over its "
        "attempts, and each interval resamples tasks.",
        f"- Two levels are called different only when their paired interval excludes zero and "
        f"the difference is at least {float(block['delta_star']):.2f}. A level at or beyond "
        f"{block['saturation_low']} or {block['saturation_high']} is saturated: next to its "
        "neighbor it is excluded, and against the first level only when both are saturated on "
        "the same side.",
        "- A control arm is a dial's first level with the top level's length added, so the "
        "longer prompt can be told from the dial.",
        "- A void arm is complete and does not count: too many of its attempts failed for a "
        "reason that is not the model's.",
        "",
        f"{h2} The built-in tasks", "",
    ]
    for dial, part in _sections(artifact):
        if not part["own_tools"]:
            lines += _dial_lines(dial, part, h3)
    lines += [
        f"{h2} Tasks on a tool file", "",
        "These arms run on a five-tool file with simulated responses: two write-and-read pairs "
        "on one five-tool set. They are another kind of task, so nothing here is pooled with "
        "or read against the built-in arms.", "",
    ]
    for dial, part in _sections(artifact):
        if part["own_tools"]:
            lines += _dial_lines(dial, part, h3)
    lines += _provenance_lines(artifact, h2)
    return "\n".join(lines).rstrip("\n") + "\n"
