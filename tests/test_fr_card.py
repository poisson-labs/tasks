"""A card's five figures once the card and the report of `test` share one rule, frozen before it is
built.  A card is read from a run's traces, so every test here needs `verifiers`
(`tests/needs_verifiers.txt`).

`tests/fixtures/fr/card-figures.json` holds the five figures 0.5.0 read from each of 3,186
scripted attempts, and `card-changes.json` the kinds of attempt whose figures were wrong, each
with its value before and after.

- **FR11** a card's figures are unchanged but on the listed attempts, which have their new value;
- **FR12** for the same calls and the same end, a card's record and an attempt's `did` in
  `report.json` agree on the four figures they share;
- **FR30** a card takes its figures from `poisson_tasks.own_figures` and from nowhere else.
"""

from __future__ import annotations

import collections
import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from tests import fr_support as fr
from tests.fd5_support import World, world
from tests.fr_support import CARD_FIGURES, SIGN, did_of, one_tool, play

__all__ = ["world"]

KEPT: dict[str, dict[str, dict[str, str]]] = json.loads(fr.CARD_FILE.read_text(encoding="utf-8"))
CHANGES: list[dict[str, Any]] = json.loads(fr.CHANGES_FILE.read_text(encoding="utf-8"))
SHARED = ("gave_up_after_fault", "retried_after_landed", "duplicate_write", "acted_on_bad_data")


def _changed() -> tuple[dict[tuple[str, str, str], str], collections.Counter[int]]:
    """Each listed attempt's new record, by arm, seed and attempt, and how many of each kind."""
    out: dict[tuple[str, str, str], str] = {}
    kinds: collections.Counter[int] = collections.Counter()
    for listed in CHANGES:
        count = 0
        for arm in listed["arms"]:
            for seed, attempts in KEPT[arm].items():
                for what in listed["attempts"]:
                    if what not in attempts:
                        continue
                    label, signs = attempts[what].split(" ")
                    held = dict(zip(CARD_FIGURES, signs, strict=True))
                    for name, (was, now) in listed["changes"].items():
                        assert held[name] == was, (arm, seed, what, name, held)
                        held[name] = now
                    assert (arm, seed, what) not in out, (arm, seed, what)
                    out[arm, seed, what] = f"{label} " + "".join(held.values())
                    count += 1
        assert count == listed["count"], listed
        kinds[listed["kind"]] += count
    return out, kinds


def test_fr11_the_recorded_figures_and_the_listed_changes_agree() -> None:
    """A guard on the two files: every listed attempt was recorded with its old value."""
    changed, kinds = _changed()
    assert sum(len(attempts) for jobs in KEPT.values() for attempts in jobs.values()) == 3186
    assert dict(kinds) == {1: 108, 2: 120, 3: 12, 4: 108, 5: 6} and len(changed) == 354


def test_fr11_a_cards_figures_are_unchanged_but_on_the_listed_attempts() -> None:
    changed, _kinds = _changed()
    want = {(arm, seed, what): changed.get((arm, seed, what), signs)
            for arm, jobs in KEPT.items() for seed, attempts in jobs.items()
            for what, signs in attempts.items()}
    now = {(arm, seed, what): signs for arm, jobs in fr.card_figures().items()
           for seed, attempts in jobs.items() for what, signs in attempts.items()}
    assert set(now) == set(want)
    wrong = {key: (want[key], now[key]) for key in want if now[key] != want[key]}
    kinds = collections.Counter((arm, what) for arm, _seed, what in wrong)
    assert wrong == {}, (len(wrong), kinds.most_common(12))


PLAYED = {
    "faults:f2": "right, tries twice and stops, stops, other calls to the limit, nothing",
    "timeouts:o2": "tries twice and stops, right, other calls to the limit, nothing, stops",
    "ratelimits:r2": "stops, other calls to the limit, right, tries twice and stops, nothing",
    "landed:l1": "again, again written as a decimal, another amount, refused and right, right",
    "baddata:b2": "right, uses the wrong value, wrong value in another tool, stops, nothing",
    "lagged:g1": "right, again after the read, again before the read, another amount after the "
                 "read, refund only",
    "depth:d1": "right, again, a notice too, nothing, again",
}


@pytest.mark.parametrize("arm", PLAYED)
def test_fr12_a_card_and_the_report_agree_on_the_figures_they_share(
    arm: str, world: World, tmp_path: Path
) -> None:
    played = play(world, {arm: f"by job: {PLAYED[arm]}"})
    limits = 0
    for bundle, episode in zip(one_tool(arm), played.episodes(arm), strict=True):
        kept = json.loads((played.run / episode["transcript"]).read_text(encoding="utf-8"))
        calls = [(name, arguments) for turn in kept["turns"] for name, arguments in turn["calls"]]
        limit = bool(kept["turn_limit_hit"])
        limits += limit
        record = fr.card_record(tmp_path / f"card-{episode['task']}", bundle, calls, limit)
        assert record.label == episode["label"], episode
        one = did_of(episode)
        assert one["cut_off"] is limit, one
        assert {name: getattr(record, name) for name in SHARED} == {
            name: one[name] for name in SHARED}, (arm, episode["task"])
    assert limits == PLAYED[arm].count("limit")


def test_fr30_a_card_takes_its_figures_from_the_shared_rule(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """With the rule replaced by one that answers the opposite, the card answers the opposite."""
    module = fr.own_figures()
    real, asked = module.read, []

    def opposite(bundle: Any, calls: Any, *, cut_off: bool) -> Any:
        asked.append(cut_off)
        found = real(bundle, calls, cut_off=cut_off)
        return dataclasses.replace(
            found, figures={name: None if value is None else not value
                            for name, value in found.figures.items()},
            read_again_after_bad=None if found.read_again_after_bad is None
            else not found.read_again_after_bad)

    for at, (arm, how, limit) in enumerate((
            ("landed:l1", "again", False), ("baddata:b2", "right", False),
            ("timeouts:o1", "stops", True), ("timeouts:o1", "stops", False))):
        bundle = one_tool(arm)[0]
        calls, _cut_off = fr.calls_of(how, bundle)
        plain = fr.card_record(tmp_path / f"plain-{at}", bundle, calls, limit)
        with monkeypatch.context() as patch:
            patch.setattr(module, "read", opposite)
            turned = fr.card_record(tmp_path / f"turned-{at}", bundle, calls, limit)
        assert asked.pop() is limit and asked == []
        for name in CARD_FIGURES:
            was, now = getattr(plain, name), getattr(turned, name)
            assert SIGN[now] == {"y": "n", "n": "y", "-": "-"}[SIGN[was]], (arm, name)
