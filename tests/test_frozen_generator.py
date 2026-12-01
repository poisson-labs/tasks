"""The built-in generator is frozen: its hash, and the content of every knob's tasks, held in one
place, frozen as a test.

Each knob's build edited the generator, and when the last of them, information spread, merged it
was frozen.  Its hash is recorded in the lab's private notes and in the probe's record, and any
later edit to `tasks.py`, `surface.py` or `knobs.py` before the rerun needs a decision; the one
the design foresees is a redesign after the probe, which refreezes the generator and records the
new hash.  The design gave the freeze no invariant a test holds, and
`calibration_run.EXPECTED_GENERATOR_HASH` moves with every edit by design, so it does not hold
the freeze.  Decided 2026-10-09: one test file, added after the spread knob's build as its own
commit, holding the frozen generator hash as a literal beside every
knob's content digests, so any later change to the built-in generator fails here, in one named
place, with a message saying the generator is frozen and what a deliberate change must update.

Shapes decided here
-------------------

**1. The hash** is the generator hash of a task made at the default generator version, `"1"`,
on the tree this file was committed to (`k8-a` at `af67549`, the build of information spread),
and the driver expects the same one.  A literal: the point of the file is that it does not
follow the source.

**2. Every knob's content digests are the ones the kept files hold**, read from them and not
copied: similarity's and faults' (`tests/test_k4_kept.py`, both splits at the sixty card seeds),
history's (`tests/test_k5_kept.py`), block's (`tests/test_k6_kept.py`), arguments'
(`tests/test_k7_kept.py`), shape's (`tests/test_k8_kept.py`) and spread's
(`tests/test_k8b_kept.py`), the last five eval at the sixty card seeds and train at twelve
(`tests/k4_support.py`), each of every field but `task_id`, `generator_hash` and `pins`.  Depth's
and distractor's tasks are the 840 the published cards measured, held by the frozen
`tests/test_k1_content.py`, whose fixture and regeneration this file reads for the same check.
Each kept file keeps its own test, so a change to one knob's tasks still fails where that knob's
module pinned them; this file is where it also fails as a change to the frozen generator.

**3. What a deliberate change updates**, as every message here says: the literal below,
`calibration_run.EXPECTED_GENERATOR_HASH`, and the content digests of every knob whose tasks
the change moves, in the kept file that holds them.

Retrofitted 2026-10-29 for 0.3.0 (the faults spec's ruled change to the frozen generator, Q1):
the timeouts and ratelimits knobs' content digests, kept in `tests/test_f2_kept.py` at the sixty
card seeds on both splits as faults' are, are read here beside the seven, so the knob set this
file holds grows to nine.  The `landed` knob has no built-in tasks (ruled, Q2 option a), so it
has no digest here; its own-tools tasks are kept in the same file's own-tools half.  The kept file
is written by the build, so it is read by name and a tree without it reads no digests from it
and fails the knob set, naming what is missing.  The literal below was moved by the build to the
hash it measured, with the digests, as shape 3 says a deliberate change does; the labels moved to
"2" and "own-2" with it (Q4).

Retrofitted 2026-11-04 for 0.4.0 (the stale-data spec's ruled change to both generators, Q1): the
`baddata` knob's content digests, kept in `tests/test_bd_kept.py` as the K-sessions' were (eval at the
sixty card seeds, train at twelve, `tests/k4_support.py`), are read here beside the nine, so the knob
set this file holds grows to ten.  `lagged` has no built-in tasks (Q5), so it has no digest here; its
own-tools tasks are kept in the same file's own-tools half.  The kept file is written by the build, so
it is read by name, and a tree without it fails the knob set.  The literal below was moved by the
build's first commit to the hash it measured, as shape 3 says a deliberate change does; the labels
moved to "3" and "own-3" with it.

Retrofitted 2026-11-18 for 0.5.0 (the ruled fix to spread's base task, 2026-11-15: an answer that
holds no part has nothing before its full stop, and the request says to leave it out): the knob set
is the ten it was.  The literal below was moved by the build to the hash it measured, with spread's
eight digests in `tests/test_k8b_kept.py`; no other knob's digest moved, which
`tests/test_g4_kept.py` holds.  The labels moved to "4" and "own-4" with it.
"""

from __future__ import annotations

import dataclasses
import hashlib
import importlib
import json
from typing import Any

import pytest

from poisson_tasks.arms import arm_from_id
from poisson_tasks.tasks import generate
from tests import test_k1_content as published
from tests import (
    test_k4_kept,
    test_k5_kept,
    test_k6_kept,
    test_k7_kept,
    test_k8_kept,
    test_k8b_kept,
)
from tests.k3_support import CARD_SEEDS, made
from tests.k4_support import SPLITS

# The frozen generator: the hash of version "4" over tasks.py, surface.py and knobs.py as the
# 0.5.0 build of spread's fix left them, 2026-11-18 (the ruled change of 2026-11-15).  From
# 2026-11-05 to then it was version "3"'s, the 0.4.0 stale-data build's,
# 38a8db83a79c9d42059b77a3ef5ba018ec715fff9dcfda3c146ad27d8ba2921c; from
# 2026-10-29 to 2026-11-05 it was version "2"'s, the 0.3.0 faults build's,
# b0aa26c77259dd16a07f814fc4b250ce0ba69d372aff520663db089daa9b0db4; from 2026-10-09 to 2026-10-29 it
# was version "1"'s, b460964dc153fab4535af3b39abd41d50198f3dcc644ae3e43ddee85544b57f9.
FROZEN_GENERATOR_HASH = "98cbd21dc912bed4dbde5398748b832aae4711c2096f0092c296eab77b52eac3"

MOVES = {"task_id", "generator_hash", "pins"}
BOTH_AT_CARD_SEEDS = {"eval": CARD_SEEDS, "train": CARD_SEEDS}


def kept_by_name(name: str) -> dict[tuple[str, str], str]:
    """A kept file's `MAIN`, read by name: none when the file is not on this tree."""
    try:
        module = importlib.import_module(f"tests.{name}")
    except ModuleNotFoundError:
        return {}
    return dict(module.MAIN)


# Each knob's digests as the file that pinned them holds them, with the seeds they were taken at.
KEPT: tuple[tuple[str, dict[tuple[str, str], str], dict[str, tuple[int, ...]]], ...] = (
    ("similarity and faults", test_k4_kept.MAIN, BOTH_AT_CARD_SEEDS),
    ("history", test_k5_kept.MAIN, dict(SPLITS)),
    ("block", test_k6_kept.MAIN, dict(SPLITS)),
    ("arguments", test_k7_kept.MAIN, dict(SPLITS)),
    ("shape", test_k8_kept.MAIN, dict(SPLITS)),
    ("spread", test_k8b_kept.MAIN, dict(SPLITS)),
    ("timeouts and ratelimits", kept_by_name("test_f2_kept"), BOTH_AT_CARD_SEEDS),
    ("baddata", kept_by_name("test_bd_kept"), dict(SPLITS)),
)
DIGESTS: dict[tuple[str, str], tuple[str, tuple[int, ...]]] = {
    (arm_id, split): (digest, seeds[split])
    for _knob, main, seeds in KEPT
    for (arm_id, split), digest in main.items()
}


def frozen(what: str) -> str:
    """The one message: what moved, that the generator is frozen, and what a deliberate change
    must update."""
    return (
        f"{what}: the built-in generator is frozen at {FROZEN_GENERATOR_HASH} (since "
        "2026-11-18, the 0.5.0 re-freeze; before it, since 2026-11-05).  A change to tasks.py, surface.py or knobs.py needs a decision, and a "
        "deliberate one updates FROZEN_GENERATOR_HASH in tests/test_frozen_generator.py, "
        "calibration_run.EXPECTED_GENERATOR_HASH, and the content digests of every knob whose "
        "tasks it moves, in the kept file that holds them (tests/test_k4_kept.py to "
        "tests/test_k8b_kept.py, tests/test_f2_kept.py and tests/test_bd_kept.py; the 840 published tasks in "
        "tests/test_k1_content.py)."
    )


def plain(value: Any) -> Any:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    return list(value)


def content_digest(arm_id: str, split: str, seeds: tuple[int, ...]) -> str:
    """The kept files' digest: every field but the three that move, per task, one line each."""
    digest = hashlib.sha256()
    for seed in seeds:
        bundle = made(arm_id, seed, split)
        content = {
            field.name: getattr(bundle, field.name)
            for field in dataclasses.fields(bundle)
            if field.name not in MOVES
        }
        digest.update(
            json.dumps(content, sort_keys=True, separators=(",", ":"), default=plain).encode()
        )
        digest.update(b"\n")
    return digest.hexdigest()


def test_the_generator_is_the_frozen_one_and_the_driver_expects_it() -> None:
    """Shape 1."""
    # The driver is imported here, not at the top, since it needs verifiers: the other tests of
    # this file then run on an install without the verifiers extra (retrofitted for 0.4.3).
    from poisson_tasks import calibration_run as run

    bundle = generate(arm_from_id("distractor:r0@k16"), CARD_SEEDS[0])
    assert bundle.generator_hash == FROZEN_GENERATOR_HASH, frozen(
        f"the generator hash is {bundle.generator_hash}"
    )
    assert run.EXPECTED_GENERATOR_HASH == FROZEN_GENERATOR_HASH, frozen(
        f"the driver expects the generator {run.EXPECTED_GENERATOR_HASH}"
    )


def test_every_knob_with_kept_digests_is_read_here() -> None:
    """Shape 2: the ten knobs whose tasks the kept files pin, each at every card level
    (retrofitted for 0.3.0: seven before it; for 0.4.0: nine before it)."""
    knobs = {arm_id.partition(":")[0] for arm_id, _split in DIGESTS}
    assert knobs == {"similarity", "faults", "history", "block", "arguments", "shape", "spread",
                     "timeouts", "ratelimits", "baddata"}
    assert all(split in {"eval", "train"} for _arm, split in DIGESTS)


@pytest.mark.parametrize(("arm_id", "split"), sorted(DIGESTS))
def test_every_knobs_tasks_keep_their_content(arm_id: str, split: str) -> None:
    """Shape 2."""
    want, seeds = DIGESTS[(arm_id, split)]
    got = content_digest(arm_id, split, seeds)
    assert got == want, frozen(f"the {arm_id} tasks on the {split} split moved ({got})")


def test_the_840_published_tasks_keep_their_content() -> None:
    """Shape 2, depth and distractor: the published cards' tasks, as `tests/test_k1_content.py`
    compares them, through its fixture and its regeneration."""
    differences = []
    for entry in published.fixture()["tasks"]:
        new = published.as_stored(published.regenerated()[(entry["arm_id"], entry["seed"])])
        old = entry["bundle"]
        moved = [name for name in old if name not in published.MOVING and new[name] != old[name]]
        if moved:
            differences.append((entry["arm_id"], entry["seed"], moved))
    assert not differences, frozen(f"{len(differences)} published tasks moved: {differences[:5]}")
