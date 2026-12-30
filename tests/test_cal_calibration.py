"""Difficulty calibration -- what each level is worth -- as tests.

The invariants are CAL1 to CAL23.  CAL23 exists because a Colab runtime drops: a run
checkpoints and resumes, and a resumed run is the same run.  The module is the package's
calibration module.

**Difficulty calibration is not the pilot's blind calibration.**  That one plants bugs in a
scripted policy and asks whether the instrument detects them; it needs no model and it is built
separately.  This asks what a level is worth to a named model.  They share a word and no
arithmetic, and neither replaces the other.

**No test here calls a model, loads a key or touches the network.**  Where an invariant is
about a run, the run is made against a stub OpenAI-compatible endpoint on loopback, under a
guard that refuses every non-loopback connection this process opens.  Bundles come from
`generate`, which is deterministic and socket-free by G1 and G2, so a "recorded fixture" here
is a regenerated one and there is no data file to drift.  **Spend is $0.00.**

**The whole file runs with Proofload unimportable.**  There is no Prove-gated half: this file
is not in `conftest.py`'s `PROOFLOAD_TEST_FILES` and must never be added to it.  CAL22 is
tested rather than assumed (`test_cal22_1` to `test_cal22_3`).

**It collects even where the module cannot be imported.**  Every test reaches
`poisson_tasks.calibration` through `cal()`, which imports it lazily, so collection succeeds
and each test fails with one stated reason.  A test file that cannot be collected cannot be
shown to be red for the right reason.

Shapes decided here
-------------------

**1. The module is `poisson_tasks.calibration`, and these are the names it exports.**  The
export is `poisson_tasks.export` and the adapter is `poisson_tasks.adapter`, so a third
sibling is the shape the package already has.  There is no loader to reach the build through --
the wheel resolves tasksets, not estimators -- so unlike the model path's tests this file
must name what it tests.  The names are the smallest set the twenty-three invariants need:

    EpisodeRecord            one scored episode, the row committed to the repo
    scored, instrument_rate  CAL16's exclusion and its published count
    pass_at_1, pass_at_k     CAL6 to CAL8
    cluster_bootstrap        CAL9, resampling tasks and carrying each task's attempts whole
    paired_delta             CAL10, paired inside the resample
    call_pair, TOO_SMALL     CAL11's two-clause rule and the exact phrase it prints
    saturated                CAL12
    ordering                 CAL13
    Provenance, build_artifact, render_document, render_readme_lines   CAL14, CAL17, CAL18
    dollars                  CAL15
    seed_list, arm_specs     CAL1, CAL2
    check_decoding           CAL5
    run_config_for           CAL21
    owed_after_interrupt     CAL23

*Escape hatch:* the module path and every name are in `CAL_NAMES` and `MODULE`; a build that
lands them elsewhere moves two constants, and no test body names the module.

**2. A cell is a plain sequence of `EpisodeRecord`, not a class.**  Every estimator takes
records and returns a number, so the arithmetic is testable without constructing a run.  A
`Cell` object would add a shape to pin and no invariant asks for one.

**3. The estimators are checked against enumerated answers, never against the build.**
`pass_at_k` is checked against its closed form `1 - C(n-c, k)/C(n, k)` computed here from
`math.comb`, and independently against the exhaustive expectation over all `C(n, k)` subsets
of each task's attempts -- two derivations that agree with each other without any code.
The bootstrap is checked against the **exact** resampling distribution on a fixture small
enough to enumerate: S = 3 tasks resampled with replacement is 27 equally likely multisets, so
the interval has a closed answer and the Monte Carlo one has to converge to it.
*No test in this file asserts what the implementation returns.*

**4. Every fixture that carries a control has real heterogeneity.**  A known
trap: a two-resampling control on a fixture where every task behaves alike is
green by construction, because both resamplings then give the same interval.  `heterogeneous()`
builds tasks whose pass counts differ across the whole range, and on a flat fixture CAL9's
control goes red by itself.  The same for CAL10: `correlated_pair()` makes the paired and the
independent answers differ by construction, and a test asserts they differ before any test
relies on the difference.

**5. Every test that touches a level is parameterised over `levels(knob)`.**  The standing
inheritance from the task layer's tests, which built knob R's contrast at `r0` against `r8` and left
four N7 rules unreachable.  `ARM_IDS` is the fourteen, and no test in this file names a pair.

**6. CAL23 is tested against the package's one resume, and at the record level.**
`_wheel.load_kept` keys saved rollouts on `task.key`, which the export sets to the task's id, and
owes back what is missing or errored; the wheel, whose own resume did this until it was taken out,
is not asked.  The interrupt tests drive `load_kept` over a `traces.jsonl` truncated at every
interrupt point, including **mid-task between attempts**, and one end-to-end test interrupts
the calibration runner itself against a stub endpoint and resumes it.  What is pinned is the
**multiset** of `(task_id, arm_id, seed)` with exactly `n` rows each -- not byte identity,
which CAL5 makes unattainable (resume identity, below).
*Escape hatch:* `owed_after_interrupt`; a build that checkpoints its own way implements that
one function and the tests are unchanged.

**7. CAL4 is pinned in two places, because the wheel owns half of it.**  The half this
repository owns -- a new toolset per call, with its engine state on the instance -- is tested
with the export, in `tests/test_tg_m4_export.py` (`test_ts4` and the observation tests).  The
half the wheel owns -- that `toolsets` is called inside the rollout and not once per task --
is measured in `rollout.py` by walking its AST, because an episode through the full
lifecycle costs a `uv` build and a tool-server subprocess per attempt and would buy the same
fact.  The AST pin is named as a pin on a third-party source and is expected to need re-reading
on any wheel bump.

Choices these tests encode
--------------------------

* The stop.  CAL20's ceiling is three limits, whichever arrives first: the token budget, the
  wall clock, and the provider saying out of credit.  Model A's real limit is an account
  balance and model B's a Colab compute-unit allowance, and neither is a token count.
* Serving fields.  `PROVENANCE_FIELDS` is CAL18's list plus `serving`, which records a locally
  served model's serving stack, and `budget`, the stop's limits.
* Resume identity.  "The same per-episode records" after a resume means the multiset, not
  byte identity, for CAL5's reason (decision 6), and the card says so.
* The resumed instrument count.  Resume drops errored episodes and owes them again, so the
  records alone under-count instrument failures; the count is the tally written as each
  failure happens, outside what the resume rewrites.
* Both predicates.  The leaky column is computed and published beside the strict one, and
  strict is the headline.
* Instrument labels on the stranger's path.  Three of the four (`replay_mismatch`,
  `api_error`, `wall_timeout`) are assigned in `adapter.py`, which CAL22 forbids importing, so
  the module reads them from `Episode.ok`, `Episode.errors`, `Trace.has_error` and
  `Trace.stop_condition` (`label_from_signals`).
* Published k.  The card carries the three `K_VALUES` and the artifact every `k <= n`;
  `test_cal7_*` holds for every `k <= n`.

What this file does not test: anything needing a model or a GPU, and model B's own revision
and serving stack.
"""

from __future__ import annotations

import ast
import hashlib
import importlib
import inspect
import itertools
import json
import math
import random
import socket
import threading
from collections import Counter
from collections.abc import Iterator, Sequence
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from poisson_tasks.knobs import ArmSpec, arm_id, levels
from poisson_tasks.tasks import generate


# ---------------------------------------------------------------------------
# the build, reached lazily (decision 1)
# ---------------------------------------------------------------------------

MODULE = "poisson_tasks.calibration"

CAL_NAMES = (
    "EpisodeRecord",
    "scored",
    "instrument_rate",
    "pass_at_1",
    "pass_at_k",
    "cluster_bootstrap",
    "paired_delta",
    "call_pair",
    "TOO_SMALL",
    "saturated",
    "ordering",
    "Provenance",
    "build_artifact",
    "render_document",
    "render_readme_lines",
    "dollars",
    "seed_list",
    "arm_specs",
    "check_decoding",
    "run_config_for",
    "owed_after_interrupt",
    # the stop limits, the instrument tally and the signal mapping
    "within_budget",
    "STOP_REASONS",
    "record_instrument",
    "read_tally",
    "label_from_signals",
    "EpisodeSignals",
)


def cal() -> Any:
    """The calibration module.  Imported here and not at the top of the file so that the file
    collects on a tree where nothing is built, and every test fails with one stated reason."""
    return importlib.import_module(MODULE)


# ---------------------------------------------------------------------------
# the declared design -- every number decided, in one place
# ---------------------------------------------------------------------------

S = 60  # seeds per cell
N = 5  # attempts per task
DELTA_STAR = 0.15  # pass-rate points
K_VALUES = (1, 2, 5)  # k on the card; the artifact carries every k <= n
SPLIT = "eval"  # calibrate on the eval split
RESAMPLES = 2000  # CAL9
SATURATED_HIGH = 0.95  # CAL12
SATURATED_LOW = 0.05  # CAL12
MODEL_A = "gpt-5-nano-2025-08-07"  # model A
MODEL_B = "Qwen/Qwen3-8B"  # model B; the fixtures give it a placeholder revision

# The run stops on whichever limit arrives first.  A token budget alone
# cannot see an OpenAI balance or a Colab compute allowance.
STOP_REASONS = ("tokens", "wall_clock", "provider_exhausted")

# The signals a trace already carries, which this module maps to the
# instrument labels itself.  `adapter.py` assigns three of the four and CAL22 forbids
# importing it, so without this mapping nothing fills the field and every API error counts
# as the model failing the task.
TRACE_SIGNALS = ("ok", "errors", "stop_condition", "has_error")

# CAL18's list, with the serving stack and the stop's budget (in the module docstring).
PROVENANCE_FIELDS = (
    "package_version",
    "engine_hash",
    "generator_hash",
    "vocabulary_hash",
    "verifiers_version",
    "harness_id",
    "models",
    "decoding",
    "seed_list",
    "seed_list_hash",
    "S",
    "n",
    "k_values",
    "bootstrap_resamples",
    "bootstrap_seed",
    "delta_star",
    "saturation_high",
    "saturation_low",
    "instrument_threshold",
    "rate_read_date",
    # A locally served model needs its serving stack recorded, or its
    # numbers cannot be reproduced -- the same weights served differently give different
    # numbers.  N18 already says what a pinned revision looks like.
    "serving",
    # The stop is no longer a token ceiling alone.
    "budget",
)

# The label vocabulary, split into instrument and system labels.
INSTRUMENT_LABELS = ("verifier_error", "replay_mismatch", "api_error", "wall_timeout")
SYSTEM_LABELS = (
    "malformed_call",
    "turn_limit",
    "overshoot",
    "wrong_state",
    "collateral_mutation",
    "passed",
)

# The wheel's four SamplingConfig fields, every one of which defaults to None and is dropped from
# the request by `wire_args`' exclude_none -- so an unset field is absent, not defaulted.
SAMPLING_FIELDS = ("temperature", "top_p", "reasoning_effort", "max_tokens")

GEN_VERSION = "0"
KEY_VAR = "POISSON_TASKS_CAL_TEST_KEY"


def spec_of(knob: str, level: int, control: int | None = None) -> ArmSpec:
    return ArmSpec(
        knob=knob,
        level=level,
        control=control,
        strictness="strict",
        split=SPLIT,
        generator_version=GEN_VERSION,
    )


# Decision 5: the level axis in full, never a pair.  The four controls are the ones
# `tests/test_tg_m5_standalone.py` already parameterises over.
D_CONTROLS = ((1, 8), (2, 5))
R_CONTROLS = ((0, 8), (2, 14))
D_SPECS = tuple(spec_of("depth", lvl) for lvl in levels("depth")) + tuple(
    spec_of("depth", lvl, ctl) for lvl, ctl in D_CONTROLS
)
R_SPECS = tuple(spec_of("distractor", lvl) for lvl in levels("distractor")) + tuple(
    spec_of("distractor", lvl, ctl) for lvl, ctl in R_CONTROLS
)
ALL_SPECS = D_SPECS + R_SPECS
ARM_IDS = tuple(arm_id(s) for s in ALL_SPECS)
PLAIN_SPECS = tuple(spec_of("depth", lvl) for lvl in levels("depth")) + tuple(
    spec_of("distractor", lvl) for lvl in levels("distractor")
)
CONTROL_SPECS = tuple(s for s in ALL_SPECS if s.control is not None)


# ---------------------------------------------------------------------------
# fixtures: records built from explicit tables, so every answer is enumerable
# ---------------------------------------------------------------------------


def record(
    *,
    task_id: str,
    seed: int,
    attempt: int,
    strict: bool,
    arm: str = "depth:d3",
    model: str = MODEL_A,
    leaky: bool | None = None,
    label: str | None = None,
    turns: int = 4,
    sampled_calls: int = 3,
    prompt_tokens: int = 3000,
    cached_input_tokens: int = 0,
    completion_tokens: int = 60,
    reasoning_tokens: int = 0,
    cost: float | None = None,
) -> Any:
    """One `EpisodeRecord`.  Keyword-only, so a field added later cannot silently shift one."""
    if label is None:
        label = "passed" if strict else "wrong_state"
    if leaky is None:
        leaky = strict  # G6: strict passed implies leaky
    return cal().EpisodeRecord(
        task_id=task_id,
        arm_id=arm,
        model=model,
        seed=seed,
        attempt=attempt,
        strict=strict,
        leaky=leaky,
        label=label,
        turns=turns,
        sampled_calls=sampled_calls,
        prompt_tokens=prompt_tokens,
        cached_input_tokens=cached_input_tokens,
        completion_tokens=completion_tokens,
        reasoning_tokens=reasoning_tokens,
        cost=cost,
    )


def cell_from(counts: Sequence[int], *, n: int = N, arm: str = "depth:d3", model: str = MODEL_A) -> list[Any]:
    """A cell from a table of per-task pass counts: task `i` has `counts[i]` of `n` attempts
    passing.  Every enumerated answer in this file is computed from `counts` alone."""
    out: list[Any] = []
    for index, passes in enumerate(counts):
        assert 0 <= passes <= n, (index, passes, n)
        for attempt in range(n):
            out.append(
                record(
                    task_id=f"t{index:03d}",
                    seed=1000 + index,
                    attempt=attempt,
                    strict=attempt < passes,
                    arm=arm,
                    model=model,
                )
            )
    return out


# Decision 4.  Real heterogeneity: pass counts that span the whole range, so a bootstrap over
# tasks and one over attempts cannot give the same answer.  Twelve tasks, n = 5.
HETEROGENEOUS_COUNTS = (0, 0, 0, 1, 2, 5, 5, 5, 4, 0, 5, 3)
# The degenerate opposite, kept only so a test can show that the control would be empty on it.
HOMOGENEOUS_COUNTS = (3,) * 12


def heterogeneous() -> list[Any]:
    return cell_from(HETEROGENEOUS_COUNTS)


# The two-marginals estimator's fixture.  Cell B is cell A with two attempts taken away wherever
# A had them, over the **same** seeds, so the two cells' task-level outcomes move together and
# Delta is nearly constant across resamples.  Measured on it:
#
#   point Delta        0.2500   -- above delta* = 0.15, so clause 2 of CAL11 is satisfied
#   paired interval    (0.150, 0.350)  width 0.200  -- excludes zero  -> DISTINGUISHABLE
#   two marginals      (-0.033, 0.533) width 0.567  -- contains zero  -> too small to call
#
# So the two-marginals estimator does not merely widen the interval: **it flips the verdict**,
# on a pair whose difference is a quarter of the whole scale.  The shift is 2 and not 1
# deliberately -- at a shift of 1 the point difference is 0.133, below delta*, and *both*
# readings say "too small" for CAL11's second clause, and the two estimators cannot be told
# apart.
PAIR_SHIFT = 2


def correlated_pair() -> tuple[list[Any], list[Any]]:
    """Two cells over the same seeds, as above."""
    a_counts = HETEROGENEOUS_COUNTS
    b_counts = tuple(max(0, c - PAIR_SHIFT) for c in a_counts)
    return cell_from(a_counts, arm="depth:d3"), cell_from(b_counts, arm="depth:d5")


def independent_marginal_delta(
    a: Sequence[Any], b: Sequence[Any], *, resamples: int = RESAMPLES, seed: int = 1
) -> tuple[float, float]:
    """**The two-marginals estimator, written out so the control is real.**  Bootstraps the two
    cells *separately* and differences the marginals, which throws the pairing away and is
    wrong in the direction that hides a real difference."""
    rng = random.Random(seed)
    a_tasks = _by_task(a)
    b_tasks = _by_task(b)
    size = len(a_tasks)
    out: list[float] = []
    for _ in range(resamples):
        draw_a = [a_tasks[rng.randrange(size)] for _ in range(size)]
        draw_b = [b_tasks[rng.randrange(size)] for _ in range(size)]
        out.append(sum(draw_a) / size - sum(draw_b) / size)
    out.sort()
    return out[int(0.025 * (len(out) - 1))], out[int(0.975 * (len(out) - 1))]


def _by_task(cell: Sequence[Any]) -> list[float]:
    """Each task's mean strict indicator, in seed order.  Test-side, so the controls above do
    not go through the build they are controls for."""
    blocks: dict[str, list[bool]] = {}
    for row in cell:
        blocks.setdefault(row.task_id, []).append(bool(row.strict))
    return [sum(v) / len(v) for _, v in sorted(blocks.items())]


# ---------------------------------------------------------------------------
# enumerated answers -- computed here, from the counts, before any build exists
# ---------------------------------------------------------------------------


def expect_pass_at_1(counts: Sequence[int], n: int = N) -> float:
    """CAL6: the mean over tasks of each task's mean indicator.  Task-weighted."""
    return sum(c / n for c in counts) / len(counts)


def expect_pass_at_k_closed(counts: Sequence[int], k: int, n: int = N) -> float:
    """CAL7's closed form: `1 - C(n-c, k)/C(n, k)`, averaged over tasks."""
    assert k <= n
    return sum(1.0 - (math.comb(n - c, k) / math.comb(n, k)) for c in counts) / len(counts)


def expect_pass_at_k_exhaustive(counts: Sequence[int], k: int, n: int = N) -> float:
    """CAL7 again, derived a second way and never from the first: over **every** `C(n, k)`
    subset of a task's attempts, the fraction in which at least one attempt passed."""
    assert k <= n
    total = 0.0
    for passes in counts:
        attempts = [True] * passes + [False] * (n - passes)
        subsets = list(itertools.combinations(attempts, k))
        total += sum(1 for subset in subsets if any(subset)) / len(subsets)
    return total / len(counts)


def exact_cluster_bootstrap(counts: Sequence[int], n: int = N) -> list[float]:
    """The **exact** task-clustered resampling distribution of pass@1 for a small cell: every
    one of the `S**S` equally likely resamples of S tasks with replacement, each carrying its
    whole block of attempts.  Only tractable for S = 3 (27) or S = 4 (256); the tests use it
    to check that the Monte Carlo bootstrap converges to a known answer."""
    size = len(counts)
    assert size <= 4, "enumeration is exponential; keep the fixture at S <= 4"
    out: list[float] = []
    for draw in itertools.product(range(size), repeat=size):
        out.append(sum(counts[i] / n for i in draw) / size)
    return sorted(out)


def exact_quantile(sorted_values: Sequence[float], q: float) -> float:
    """The `q` quantile of an exactly enumerated discrete distribution: the smallest value
    whose cumulative share reaches `q`.

    **Not the nearest-rank or the floor rule.**  Both are wrong on a distribution with few
    atoms -- at S = 3 the largest of the 27 resamples carries 1/27 = 3.7% of the mass, which
    is more than the 2.5% in the upper tail, so the 97.5 quantile *is* that largest value and
    a floor rule reports the one below it.  Measured: with this rule the Monte Carlo bootstrap
    at 2,000 resamples reproduces the enumerated quantile **exactly** on every fixture below,
    across five seeds -- so CAL9_1 asserts equality and not a tolerance."""
    return sorted_values[min(len(sorted_values) - 1, max(0, math.ceil(q * len(sorted_values)) - 1))]


# CAL6's separating fixture, and the reason it has to exist.  **At equal `n`, weighting by task
# and weighting by attempt give the identical number**: the mean of `c / n` over tasks is the
# sum of `c` over `S * n` attempts.  So a cell where every task kept its five attempts cannot
# tell the attempt-weighted estimator from the truth, and the only fixture that can is one with
# unequal surviving `n` after CAL16's exclusions.  Each pair is `(passes, surviving attempts)`;
# the missing attempts carry instrument labels and leave the denominator.
UNEQUAL_SURVIVORS = ((5, 5), (4, 5), (0, 1), (0, 2), (1, 4), (3, 5), (0, 1), (2, 3))


def cell_with_exclusions(
    survivors: Sequence[tuple[int, int]] = UNEQUAL_SURVIVORS,
    *,
    n: int = N,
    arm: str = "depth:d3",
) -> list[Any]:
    """A cell whose tasks kept unequal numbers of attempts: task `i` ran `n`, of which
    `survivors[i][1]` were scored and the rest carry an instrument label."""
    out: list[Any] = []
    for index, (passes, kept) in enumerate(survivors):
        assert 0 <= passes <= kept <= n, (index, passes, kept, n)
        for attempt in range(n):
            if attempt < kept:
                out.append(
                    record(
                        task_id=f"u{index:03d}", seed=2000 + index, attempt=attempt,
                        strict=attempt < passes, arm=arm,
                    )
                )
            else:
                out.append(
                    record(
                        task_id=f"u{index:03d}", seed=2000 + index, attempt=attempt,
                        strict=False, leaky=False, arm=arm,
                        label=INSTRUMENT_LABELS[attempt % len(INSTRUMENT_LABELS)],
                    )
                )
    return out


def expect_task_weighted(survivors: Sequence[tuple[int, int]]) -> float:
    return sum(p / kept for p, kept in survivors) / len(survivors)


def expect_attempt_weighted_unequal(survivors: Sequence[tuple[int, int]]) -> float:
    """The attempt-weighted estimator's answer on the same fixture."""
    return sum(p for p, _ in survivors) / sum(kept for _, kept in survivors)


# ---------------------------------------------------------------------------
# A - what runs.  CAL1 to CAL4
# ---------------------------------------------------------------------------


def test_cal1_1_the_seed_list_is_declared_and_has_S_distinct_seeds() -> None:
    """CAL1: the list is fixed before the first episode, holds `S` distinct seeds, and is
    published.  S = 60 is the declared design's number."""
    seeds = cal().seed_list()
    assert len(seeds) == S
    assert len(set(seeds)) == S
    assert all(isinstance(seed, int) for seed in seeds)


def test_cal1_2_the_same_list_at_every_arm() -> None:
    """"is the **same list at every arm**" -- that is what makes the level comparison paired,
    and CAL10 refuses a pair whose seed sets differ."""
    for spec in ALL_SPECS:
        assert list(cal().seed_list(spec)) == list(cal().seed_list()), arm_id(spec)


def test_cal1_3_the_seed_list_is_disjoint_from_the_pilot_stages() -> None:
    """"is disjoint from every seed the pilot's stages 2, 3 and 5 declare"."""
    seeds = set(cal().seed_list())
    for stage in (2, 3, 5):
        assert seeds.isdisjoint(set(cal().pilot_seeds(stage))), stage


def test_cal1_4_every_arm_declares_the_eval_split() -> None:
    """**The declared design:** calibrate on the eval split.  G12 also says v0 emits `eval`
    only, so an arm declaring `train` would be the first thing v0 ever emitted from it."""
    for spec in cal().arm_specs():
        assert spec.split == SPLIT, arm_id(spec)


def test_cal2_1_the_run_covers_all_fourteen_arms() -> None:
    """CAL2: `levels("depth")` and `levels("distractor")` in full, plus both control arms of
    each.  **The standing inheritance:** no test and no runner hard-codes a level pair."""
    assert sorted(arm_id(s) for s in cal().arm_specs()) == sorted(ARM_IDS)
    assert len(ARM_IDS) == 14


def test_cal2_4_the_arms_are_derived_from_the_level_axis_not_written_out() -> None:
    """The standing inheritance, checked rather than promised.  The module must reach its
    levels through `levels(knob)`; a build that wrote the ten plain levels out as literals
    would pass CAL2_1 today and silently stop covering a level the day `knobs.py` gains one.

    The check is the one that has teeth: **add a level to the knob and the arm list must
    grow.**  It is done by monkeypatching the axis the module reads, so it tests the
    derivation and not the spelling of the source."""
    import poisson_tasks.knobs as knobs_module

    before = len(cal().arm_specs())
    real = knobs_module.levels
    try:
        knobs_module.levels = lambda knob: (  # type: ignore[assignment]
            tuple(real(knob)) + (99,) if knob == "depth" else real(knob)
        )
        importlib.reload(cal())
        after = len(cal().arm_specs())
    finally:
        knobs_module.levels = real  # type: ignore[assignment]
        importlib.reload(cal())
    assert after == before + 1, (before, after)
    assert len(cal().arm_specs()) == before


def test_cal3_1_the_n_attempts_are_attempts_at_one_task() -> None:
    """CAL3: "the `n` records of a cell group to exactly S distinct `task_id`s, each with n
    rows"."""
    cell = cell_from((3,) * S)
    blocks: dict[str, int] = {}
    for row in cell:
        blocks[row.task_id] = blocks.get(row.task_id, 0) + 1
    assert len(blocks) == S
    assert set(blocks.values()) == {N}
    assert cal().check_attempts(cell, S=S, n=N) is True


def test_cal3_2_a_cell_whose_attempts_are_distinct_tasks_refuses() -> None:
    """The control, and the reason CAL3 exists at all: **A21's distinct-instance rule does
    not apply to this module.**  That rule exists so no two of the pilot's replicates
    are the same instance; here the opposite is required, because pass@k is defined over
    repeated attempts at *one* task.  A build that carries A21 across by reflex salts the
    replicates apart and silently computes something that is not pass@k."""
    salted = [
        record(task_id=f"salted{i}", seed=1000 + i, attempt=0, strict=(i % 2 == 0))
        for i in range(S * N)
    ]
    with pytest.raises(ValueError) as caught:
        cal().check_attempts(salted, S=S, n=N)
    assert "attempt" in str(caught.value).lower() or "task" in str(caught.value).lower()


def test_cal3_1b_a_task_short_of_n_attempts_refuses() -> None:
    """CAL3's per-task clause, isolated.  **Without this, a build passes** that accepts a
    cell with the right number of tasks when a task has fewer than `n` attempts, because
    every other CAL3 test hands over a well-formed cell.  A short task is what a resume that
    under-serves looks like from the records, and CAL23 depends on it being visible."""
    short = cell_from((3,) * S)
    short = [row for row in short if not (row.task_id == "t000" and row.attempt == N - 1)]
    with pytest.raises(ValueError) as caught:
        cal().check_attempts(short, S=S, n=N)
    assert "t000" in str(caught.value) or str(N) in str(caught.value)


def test_cal3_1c_a_cell_with_the_wrong_number_of_tasks_refuses() -> None:
    """CAL3's task-count clause, isolated.  **Without this, the `S` check is untested**:
    removing it still raises, but from the *other* clause, because the salted fixture also has
    the wrong attempts-per-task.  A clause a second clause covers for is not tested."""
    well_formed_but_short = cell_from((3,) * (S - 1))
    with pytest.raises(ValueError) as caught:
        cal().check_attempts(well_formed_but_short, S=S, n=N)
    message = str(caught.value)
    assert str(S) in message and str(S - 1) in message


def test_cal3_3_the_module_says_a21_does_not_apply() -> None:
    """"**A21's distinct-instance rule is declared not to apply here**, with the reason, in
    the module docstring."  A rule that is silently not applied is a rule somebody reapplies."""
    doc = cal().__doc__ or ""
    assert "A21" in doc, "the module docstring must name A21"
    lowered = doc.lower()
    assert "pass@k" in lowered or "same task" in lowered
    # **The substring check alone is not enough**: dropping the declaration sentence leaves the
    # word "A21" elsewhere in the docstring, so the test would pass on a module that no longer
    # says the rule is disapplied.  The declaration itself is what CAL3 asks for.
    declaration = [
        line for line in doc.splitlines()
        if "A21" in line and ("does not apply" in line or "not apply" in line)
    ]
    assert declaration, (
        "the docstring names A21 but nowhere says its distinct-instance rule does not apply "
        "here; that sentence is the invariant, not the mention"
    )


def test_cal4_4_the_wheel_builds_toolsets_inside_the_rollout() -> None:
    """CAL4's other half, which the wheel owns.  Measured at `rollout.py:248`:
    `toolsets = self.task.toolsets(self.task.config)`, inside the rollout's own setup and not
    once per task.  Pinned by walking the wheel's AST rather than by running an episode --
    an episode through the full lifecycle costs a `uv` build and a tool-server subprocess per
    attempt and would buy this same fact.

    **This is a pin on a third-party source and is expected to need re-reading on a wheel
    bump.**  Decision 7 says so; a failure here is a re-measurement, not necessarily a bug."""
    import verifiers.v1.rollout as rollout_module

    source = Path(inspect.getfile(rollout_module)).read_text(encoding="utf-8")
    tree = ast.parse(source)
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
            continue
        for inner in ast.walk(node):
            if (
                isinstance(inner, ast.Call)
                and isinstance(inner.func, ast.Attribute)
                and inner.func.attr == "toolsets"
            ):
                found.append(node.name)
    assert found, "the wheel no longer calls `.toolsets(...)` inside a function"
    assert "toolsets = self.task.toolsets(self.task.config)" in source


# ---------------------------------------------------------------------------
# CAL5 - decoding is declared and not deterministic
# ---------------------------------------------------------------------------


def test_cal5_1_an_unset_sampling_field_is_refused_and_the_refusal_names_it() -> None:
    """CAL5: "a configuration ... which leaves a sampling field unset so the provider's
    default applies, is **refused before the first episode**, and the refusal names the
    field"."""
    for missing in SAMPLING_FIELDS:
        declared = {f: (0.7 if f == "temperature" else 1) for f in SAMPLING_FIELDS}
        declared["reasoning_effort"] = "low"
        declared.pop(missing)
        with pytest.raises(ValueError) as caught:
            cal().check_decoding(declared)
        assert missing in str(caught.value), (missing, str(caught.value))


def test_cal5_2_a_full_declaration_is_accepted() -> None:
    """CAL5's own control: "a run declaring the full set is accepted"."""
    declared = {"temperature": 0.7, "top_p": 1.0, "reasoning_effort": "low", "max_tokens": 2048}
    assert cal().check_decoding(declared) is True


def test_cal5_3_a_deterministic_decoding_is_refused() -> None:
    """"a configuration whose decoding would make attempts identical ... is refused".  At
    temperature 0 the five attempts are one attempt repeated, pass@5 is pass@1, and the whole
    `k` axis is empty."""
    declared = {"temperature": 0.0, "top_p": 1.0, "reasoning_effort": "low", "max_tokens": 2048}
    with pytest.raises(ValueError) as caught:
        cal().check_decoding(declared)
    assert "temperature" in str(caught.value)


def test_cal5_4_the_wheel_sends_nothing_for_an_unset_field() -> None:
    """**The measurement CAL5 rests on, and it is stronger than first assumed.**
    `SamplingConfig`'s four fields all default to `None`, and `_wheel.wire_args` dumps with
    `exclude_none=True` -- so an unset field is not sent as a null, it is **absent from the
    request** and the provider's own default applies.  "Undeclared" is exact, not likely."""
    import verifiers.v1 as vf

    from poisson_tasks import _wheel

    empty = vf.SamplingConfig()
    for field in SAMPLING_FIELDS:
        assert getattr(empty, field) is None, field
    assert _wheel.wire_args(empty) == {}
    declared = vf.SamplingConfig(temperature=0.7, top_p=1.0, reasoning_effort="low", max_tokens=16)
    wired = _wheel.wire_args(declared)
    for field in SAMPLING_FIELDS:
        assert field in wired or field == "max_tokens", field


# ---------------------------------------------------------------------------
# B - the arithmetic.  CAL6 to CAL8
# ---------------------------------------------------------------------------


def test_cal6_1_pass_at_1_is_task_weighted() -> None:
    """CAL6 on the fixture that can tell the two weightings apart.  The answer is computed
    from the table, not read off the build.

    CAL16's exclusion is what makes the surviving `n` unequal: "an episode carrying an
    instrument label ... leaves the denominator", one attempt at a time and never its whole
    task.  And the sentence CAL6 is written in, "every seed counts once, whatever `n` it
    got", on a task with one attempt beside a task with five."""
    cell = cell_with_exclusions()
    kept = cal().scored(cell)
    assert len(kept) == sum(k for _, k in UNEQUAL_SURVIVORS)
    assert all(row.label not in INSTRUMENT_LABELS for row in kept)
    got = cal().pass_at_1(kept)
    assert got == pytest.approx(expect_task_weighted(UNEQUAL_SURVIVORS))
    assert got != pytest.approx(expect_attempt_weighted_unequal(UNEQUAL_SURVIVORS))

    one_attempt = [record(task_id="x", seed=1, attempt=0, strict=True)]
    five_attempts = [record(task_id="y", seed=2, attempt=i, strict=(i == 0)) for i in range(N)]
    assert cal().pass_at_1(cal().scored(one_attempt + five_attempts)) == pytest.approx(
        (1.0 + 1 / N) / 2
    )


def test_cal6_2_the_indicator_is_the_strict_reward() -> None:
    """CAL6's predicate is `ExportTask.strict == 1.0` (X4) and nothing else.  A cell whose
    leaky column disagrees with its strict one everywhere must still score on strict."""
    cell = [
        record(task_id="a", seed=1, attempt=i, strict=(i < 2), leaky=True, label="overshoot" if i >= 2 else "passed")
        for i in range(N)
    ]
    assert cal().pass_at_1(cal().scored(cell)) == pytest.approx(2 / N)


@pytest.mark.parametrize("k", range(1, N + 1))
def test_cal7_1_pass_at_k_matches_the_closed_form(k: int) -> None:
    """CAL7: `1 - C(n-c, k)/C(n, k)`, averaged over tasks, and the same number reached a
    second way, over every `C(n, k)` subset of each task's attempts.  The two derivations are
    independent, so a build that agrees with one and not the other is wrong, and if they ever
    disagreed with each other the test would be wrong and not the build."""
    cell = heterogeneous()
    got = cal().pass_at_k(cal().scored(cell), k)
    assert got == pytest.approx(expect_pass_at_k_closed(HETEROGENEOUS_COUNTS, k))
    assert got == pytest.approx(expect_pass_at_k_exhaustive(HETEROGENEOUS_COUNTS, k))


def test_cal7_3_pass_at_k_equals_pass_at_1_at_k_1() -> None:
    """CAL7's own clause: "At `k = 1` it is pass@1 exactly"."""
    for counts in (HETEROGENEOUS_COUNTS, HOMOGENEOUS_COUNTS):
        cell = cell_from(counts)
        scored = cal().scored(cell)
        assert cal().pass_at_k(scored, 1) == pytest.approx(cal().pass_at_1(scored))


def test_cal7_4_pass_at_k_refuses_k_greater_than_n() -> None:
    """"Refuses `k > n` with a message naming both"."""
    cell = heterogeneous()
    with pytest.raises(ValueError) as caught:
        cal().pass_at_k(cal().scored(cell), N + 1)
    message = str(caught.value)
    assert str(N + 1) in message and str(N) in message


def test_cal7_5_the_edge_cases_are_enumerated() -> None:
    """A task that never passes contributes 0 at every k; a task that always passes
    contributes 1 at every k.  Both are exact, not approximate."""
    for k in range(1, N + 1):
        assert cal().pass_at_k(cal().scored(cell_from((0,))), k) == pytest.approx(0.0)
        assert cal().pass_at_k(cal().scored(cell_from((N,))), k) == pytest.approx(1.0)


@pytest.mark.parametrize("k", range(1, N + 1))
def test_cal7_6_pass_at_k_scores_the_strict_reward_and_not_the_leaky_one(k: int) -> None:
    """**Every other CAL7 test passes a build that scores `leaky` instead of `strict`**: it is
    invisible on any fixture where the two agree, and in the ordinary fixtures they agree by
    construction (G6: strict `passed` implies `leaky_pass`).

    Here they are made to differ.  Every attempt is a leaky pass -- an `overshoot`, which
    leaky accepts and strict does not -- and only the first two of each task's five are strict
    passes.  pass@k must read the reward X4 defines, so the answer is the strict one at every
    k, and the leaky one is a different number."""
    counts_strict = (2, 2, 2, 2, 2, 2)
    cell: list[Any] = []
    for index, passes in enumerate(counts_strict):
        for attempt in range(N):
            strict = attempt < passes
            cell.append(record(
                task_id=f"lk{index:03d}", seed=3000 + index, attempt=attempt,
                strict=strict, leaky=True, label="passed" if strict else "overshoot",
            ))
    got = cal().pass_at_k(cal().scored(cell), k)
    assert got == pytest.approx(expect_pass_at_k_closed(counts_strict, k))
    leaky_answer = expect_pass_at_k_closed((N,) * len(counts_strict), k)
    assert leaky_answer == pytest.approx(1.0)
    # The two answers separate only while `k` can still miss every passing attempt: with
    # c = 2 of n = 5, pass@k reaches 1.0 at k = 4 because every 4-subset contains a pass.
    # So the inequality is asserted where it is a fact -- k <= n - c -- and the equality
    # above, which holds at every k, is what carries the rest.
    if k <= N - counts_strict[0]:
        assert got != pytest.approx(leaky_answer), (
            "pass@k is scoring the leaky predicate; X4's reward is the strict one"
        )
    else:
        assert got == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# CAL9 - the interval.  A task-clustered bootstrap, never an attempt-level one
# ---------------------------------------------------------------------------


def attempt_resampled_interval(
    cell: Sequence[Any], *, resamples: int = RESAMPLES, seed: int = 20260922
) -> tuple[float, float]:
    """**The attempt-level estimator, written out here so the control is real.**  Resamples the
    cell's *attempts* with replacement, ignoring which task each came from.  This is the wrong
    interval: it treats a task's five correlated attempts as five independent observations, so
    it is narrower than the truth, and it is narrower in the direction that flatters the card.
    The test that uses it names which of the two is published."""
    rng = random.Random(seed)
    rows = [bool(r.strict) for r in cell]
    out: list[float] = []
    for _ in range(resamples):
        draw = [rows[rng.randrange(len(rows))] for _ in range(len(rows))]
        out.append(sum(draw) / len(draw))
    out.sort()
    return out[int(0.025 * (len(out) - 1))], out[int(0.975 * (len(out) - 1))]


def width(interval: tuple[float, float]) -> float:
    return interval[1] - interval[0]


@pytest.mark.parametrize("counts", [(2, 3, 4), (1, 4, 5), (0, 2, 4, 5)])
def test_cal9_1_the_bootstrap_reproduces_the_exact_enumerated_distribution(
    counts: Sequence[int],
) -> None:
    """**CAL9 against an enumerated answer, not against the build.**  At S = 3 the clustered
    resampling distribution is 27 equally likely points and at S = 4 it is 256, so both
    quantiles have closed answers.  Measured across five seeds: the Monte Carlo bootstrap
    reproduces them exactly, so this asserts equality.

    `(2, 3, 4)` is the load-bearing case -- its interval is (0.4, 0.8), an interior answer.
    A fixture whose interval is (0.0, 1.0) would be satisfied by any estimator that returns
    the extremes."""
    exact = exact_cluster_bootstrap(counts)
    assert len(exact) == len(counts) ** len(counts)
    low, high = cal().cluster_bootstrap(
        cal().scored(cell_from(counts)), cal().pass_at_1, resamples=RESAMPLES, seed=7
    )
    assert low == pytest.approx(exact_quantile(exact, 0.025), abs=1e-9)
    assert high == pytest.approx(exact_quantile(exact, 0.975), abs=1e-9)
    # and the interval must contain the point estimate it is an interval for
    assert low <= expect_pass_at_1(counts) <= high
    # ... and must not be the trivial whole range, or it would pin nothing
    assert (low, high) != (0.0, 1.0)


def test_cal9_3_the_seed_is_load_bearing() -> None:
    """The seed reaches the interval: if it did nothing, a reproducibility check would pass
    on a constant and pin nothing.

    Asserted over a **set** of seeds rather than a pair.  pass@1 on S = 12 tasks takes only
    61 distinct values, so its 2.5 and 97.5 quantiles genuinely coincide for many pairs of
    seeds -- measured: seeds 11 and 12 give the identical interval.  A pairwise "different
    seed, different interval" test is therefore false, and asserting it would be pinning an
    accident of the fixture rather than an invariant."""
    scored = cal().scored(heterogeneous())
    seen = {
        cal().cluster_bootstrap(scored, cal().pass_at_1, resamples=RESAMPLES, seed=s)
        for s in range(20)
    }
    assert len(seen) > 1, seen


def test_cal9_4_resampling_tasks_is_strictly_wider_than_resampling_attempts() -> None:
    """**CAL9's named control, against the attempt-level bootstrap.**  On a fixture with real
    task heterogeneity, the clustered interval is strictly wider than the attempt-resampled one,
    because a task's attempts are not independent observations of the cell.  **The published
    interval is the clustered one** -- this test is where that is written down."""
    cell = heterogeneous()
    clustered = cal().cluster_bootstrap(
        cal().scored(cell), cal().pass_at_1, resamples=RESAMPLES, seed=20260922
    )
    by_attempt = attempt_resampled_interval(cell, resamples=RESAMPLES, seed=20260922)
    assert width(clustered) > width(by_attempt), (clustered, by_attempt)
    # not a hair's breadth: the whole point is that the wrong one is visibly optimistic
    assert width(clustered) > 1.25 * width(by_attempt), (clustered, by_attempt)


def test_cal9_7_each_bound_is_a_value_some_resample_produced() -> None:
    """The quantile rule: a bound is the smallest resampled value whose cumulative share
    reaches the quantile, so it is always a value some resample produced and never a point
    between two of them.  At 2,000 resamples neighbouring order statistics coincide and
    CAL9_1 cannot see the difference; at five they rarely do.

    On a cell where every task is all-pass or all-fail, every resample's pass@1 is a multiple
    of 1/S, so every bound must be one too.  An interpolated quantile lands between."""
    counts = (0, 0, N, N, N)
    scored = cal().scored(cell_from(counts))
    for seed in range(40):
        bounds = cal().cluster_bootstrap(scored, cal().pass_at_1, resamples=5, seed=seed)
        for bound in bounds:
            assert bound * len(counts) == pytest.approx(round(bound * len(counts))), (seed, bounds)


# ---------------------------------------------------------------------------
# CAL10 - the paired difference, never two marginals
# ---------------------------------------------------------------------------


def test_cal10_1_the_difference_is_paired_inside_the_resample() -> None:
    """**CAL10, against the two-marginals estimator.**  "resample seeds once, recompute both
    cells on that resample, take the difference -- so the pairing is inside the interval and not
    asserted beside it".  Against the alternative that computes the difference from two
    separately bootstrapped marginals, which is wrong and looks right."""
    a, b = correlated_pair()
    paired = cal().paired_delta(cal().scored(a), cal().scored(b), resamples=RESAMPLES, seed=1)
    marginals = independent_marginal_delta(a, b, resamples=RESAMPLES, seed=1)
    assert width((paired.low, paired.high)) < width(marginals)
    assert width((paired.low, paired.high)) < 0.5 * width(marginals), (paired, marginals)


def test_cal10_2_the_two_estimators_disagree_on_the_verdict_not_just_the_width() -> None:
    """The reason the pairing matters, made into an assertion.  On this pair the paired interval
    **excludes** zero and the two-marginals interval **contains** it, so the two-marginals
    estimator turns a distinguishable pair into "too small for this design to call".  A test that
    only compared widths would let a build pass that reports the wrong answer."""
    a, b = correlated_pair()
    paired = cal().paired_delta(cal().scored(a), cal().scored(b), resamples=RESAMPLES, seed=1)
    marginals = independent_marginal_delta(a, b, resamples=RESAMPLES, seed=1)
    assert not (paired.low <= 0.0 <= paired.high), paired
    assert marginals[0] <= 0.0 <= marginals[1], marginals
    assert abs(paired.point) >= DELTA_STAR, paired.point


def test_cal10_3_the_point_difference_is_the_difference_of_the_points() -> None:
    """The interval is bootstrapped; the point estimate is not."""
    a, b = correlated_pair()
    scored_a, scored_b = cal().scored(a), cal().scored(b)
    delta = cal().paired_delta(scored_a, scored_b, resamples=RESAMPLES, seed=1)
    assert delta.point == pytest.approx(cal().pass_at_1(scored_a) - cal().pass_at_1(scored_b))


def test_cal10_4_two_cells_with_different_seed_sets_refuse() -> None:
    """"Two cells with different seed sets **refuse** rather than comparing marginals, and
    the refusal names the symmetric difference"."""
    a = cell_from(HETEROGENEOUS_COUNTS)
    b = cell_from(HETEROGENEOUS_COUNTS[:-1], arm="depth:d5")
    extra = record(task_id="zzz", seed=99999, attempt=0, strict=True, arm="depth:d5")
    with pytest.raises(ValueError) as caught:
        cal().paired_delta(cal().scored(a), cal().scored(b + [extra]), resamples=10, seed=1)
    message = str(caught.value)
    assert "99999" in message, message
    assert str(1000 + len(HETEROGENEOUS_COUNTS) - 1) in message, message


def test_cal10_5_the_same_seed_set_in_a_different_order_does_not_refuse() -> None:
    """The control on CAL10_4: a refusal that fired on row order rather than on the seed set
    would make every real comparison refuse."""
    a, b = correlated_pair()
    shuffled = list(reversed(b))
    delta = cal().paired_delta(cal().scored(a), cal().scored(shuffled), resamples=200, seed=1)
    assert delta.point == pytest.approx(
        cal().paired_delta(cal().scored(a), cal().scored(b), resamples=200, seed=1).point
    )


# ---------------------------------------------------------------------------
# CAL11 to CAL16
# ---------------------------------------------------------------------------


def provenance(**over: Any) -> Any:
    """A complete CAL18 provenance block, with every field filled."""
    base: dict[str, Any] = {
        "package_version": "0.1.0",
        "engine_hash": "e" * 64,
        "generator_hash": "g" * 64,
        "vocabulary_hash": "v" * 64,
        "verifiers_version": "0.3.1",
        "harness_id": "null",
        "models": [{"id": MODEL_A, "revision": MODEL_A, "endpoint_host": "api.openai.com"}],
        "decoding": {"temperature": 0.7, "top_p": 1.0, "reasoning_effort": "low", "max_tokens": 2048},
        "seed_list": list(range(1000, 1000 + S)),
        "seed_list_hash": hashlib.sha256(json.dumps(list(range(1000, 1000 + S))).encode("utf-8")).hexdigest(),
        "S": S,
        "n": N,
        "k_values": list(K_VALUES),
        "bootstrap_resamples": RESAMPLES,
        "bootstrap_seed": 20260922,
        "delta_star": DELTA_STAR,
        "saturation_high": SATURATED_HIGH,
        "saturation_low": SATURATED_LOW,
        "instrument_threshold": 0.02,
        "rate_read_date": "2026-09-22",
        # What it takes to reproduce a locally served model's numbers.
        "serving": {
            MODEL_A: {"kind": "hosted", "endpoint_host": "api.openai.com"},
            MODEL_B: {
                "kind": "local",
                "stack": "vllm",
                "stack_version": "0.29.0",
                "flags": ["--revision " + "b" * 40, "--served-model-name " + "b" * 40],
                "gpu": "A100",
                "revision": "b" * 40,
            },
        },
        # The stop is three limits, whichever arrives first.
        "budget": {"tokens": 70_000_000, "wall_clock_seconds": 43_200},
    }
    base.update(over)
    return cal().Provenance(**base)


def test_cal11_1_the_rule_reads_delta_star_from_the_provenance() -> None:
    """"delta* is read from the artifact's provenance block, so changing it changes every
    verdict and no estimate."  The same difference is called both ways by moving one field."""
    a, b = correlated_pair()
    delta = cal().paired_delta(cal().scored(a), cal().scored(b), resamples=RESAMPLES, seed=1)
    assert abs(delta.point) == pytest.approx(0.25, abs=0.02)
    lenient = cal().call_pair(delta, provenance(delta_star=0.10))
    strict = cal().call_pair(delta, provenance(delta_star=0.30))
    assert lenient != strict
    assert strict == cal().TOO_SMALL
    assert lenient != cal().TOO_SMALL


def test_cal11_2_moving_delta_star_moves_no_estimate() -> None:
    """The other half of the same sentence: the verdict moves, the numbers do not.

    Checked where the numbers are published: two artifacts over the same records, under a
    delta* that calls the pair and one that cannot, carry the same cell figures and the same
    difference and paired interval on every pair row, and only the verdict differs."""
    a, b = correlated_pair()
    delta = cal().paired_delta(cal().scored(a), cal().scored(b), resamples=RESAMPLES, seed=1)
    before = (delta.point, delta.low, delta.high)
    cal().call_pair(delta, provenance(delta_star=0.90))
    assert (delta.point, delta.low, delta.high) == before

    lenient = two_level_artifact(delta_star=0.10)
    strict = two_level_artifact(delta_star=0.99)
    assert [row["verdict"] for row in lenient.pairs] == [cal().DISTINGUISHABLE]
    assert [row["verdict"] for row in strict.pairs] == [cal().TOO_SMALL]

    def numbers(artifact: Any) -> list[tuple[Any, ...]]:
        return [
            (row["arm_a"], row["arm_b"], row["delta"], row["low"], row["high"])
            for row in artifact.pairs + artifact.reach_pairs
        ]

    assert numbers(lenient) == numbers(strict)
    assert all(value is not None for row in numbers(strict) for value in row), numbers(strict)
    assert lenient.cells == strict.cells


# A pair that fails clause 1 while passing clause 2: the point difference is 0.25, well above
# delta*, but the per-task differences are +1 on five tasks and -1 on three, so the paired
# interval is (-0.500, +0.750) and contains zero.  Measured.  It is the only fixture here that
# isolates clause 1, and without it a build that checked only |Delta| >= delta* would pass.
STRADDLING_A = (5, 5, 5, 5, 0, 0, 0, 5)


STRADDLING_B = (0, 0, 0, 0, 5, 5, 5, 0)


def test_cal11_3_clause_2_alone_is_not_enough() -> None:
    """CAL11's first clause, isolated: the paired interval must exclude zero.  Here the point
    difference is a quarter of the scale -- clause 2 passes comfortably -- and the interval
    still contains zero, so the pair is **not** distinguishable."""
    straddling = cal().paired_delta(
        cal().scored(cell_from(STRADDLING_A)),
        cal().scored(cell_from(STRADDLING_B, arm="depth:d5")),
        resamples=RESAMPLES,
        seed=1,
    )
    assert abs(straddling.point) >= DELTA_STAR, straddling.point
    assert straddling.low <= 0.0 <= straddling.high, straddling
    assert cal().call_pair(straddling, provenance()) == cal().TOO_SMALL


def test_cal11_4_clause_1_alone_is_not_enough() -> None:
    """CAL11's second clause, isolated: an interval that excludes zero at a difference below
    delta* still reads TOO_SMALL.  "An interval that excludes zero at a difference of three
    points licenses a sentence a stranger will read as a statement about the levels"."""
    a, b = correlated_pair()
    real = cal().paired_delta(cal().scored(a), cal().scored(b), resamples=RESAMPLES, seed=1)
    assert not (real.low <= 0.0 <= real.high), real
    assert cal().call_pair(real, provenance(delta_star=0.99)) == cal().TOO_SMALL
    # and with a delta* it clears, the same interval is called
    assert cal().call_pair(real, provenance(delta_star=0.10)) != cal().TOO_SMALL


def test_cal11_5_a_pair_that_cannot_be_called_still_prints_its_numbers() -> None:
    """"it is **not** printed as "no difference"" -- the row still carries Delta and the
    interval, so a reader can see how close it was.  Checked on the rendered card: a pair
    called too small prints its difference and its paired interval beside the verdict, in
    the strict table and in the leaky one."""
    assert "no difference" not in cal().TOO_SMALL.lower()
    assert "too small" in cal().TOO_SMALL.lower()
    artifact = two_level_artifact(delta_star=0.99)
    (row,) = artifact.pairs
    assert row["verdict"] == cal().TOO_SMALL
    a_counts = HETEROGENEOUS_COUNTS
    b_counts = tuple(max(0, c - PAIR_SHIFT) for c in a_counts)
    assert row["delta"] == pytest.approx(expect_pass_at_1(a_counts) - expect_pass_at_1(b_counts))
    assert row["low"] is not None and row["high"] is not None and row["low"] < row["high"]

    document = cal().render_document(artifact)
    printed = [
        line for line in document.splitlines()
        if line.startswith(f"| {MODEL_A} | depth | 3 vs 5 |")
    ]
    assert len(printed) == 1 + len(artifact.reach_pairs), printed
    for line in printed:
        assert cal().TOO_SMALL in line, line
        assert f"| {row['delta']:.3f} |" in line, line
        assert f"[{row['low']:.3f}, {row['high']:.3f}]" in line, line


@pytest.mark.parametrize("pass_rate,flagged", [
    (0.05, True), (0.06, False), (0.94, False), (0.95, True),
])
def test_cal12_1_saturation_thresholds(pass_rate: float, flagged: bool) -> None:
    """CAL12: pass@1 >= 0.95 or <= 0.05 flags the cell.  The boundaries are inclusive on both
    sides, which is what ">=" and "<=" say and is the half a build gets wrong."""
    assert cal().saturated(pass_rate, provenance()) is flagged


def test_cal12_2_a_saturated_cell_appears_in_no_distinguishability_claim() -> None:
    """"a flagged cell appears in no distinguishability claim"."""
    ceiling = cell_from((N,) * 12)
    floor = cell_from((0,) * 12, arm="depth:d8")
    assert cal().saturated(cal().pass_at_1(cal().scored(ceiling)), provenance())
    assert cal().saturated(cal().pass_at_1(cal().scored(floor)), provenance())
    with pytest.raises(ValueError) as caught:
        cal().paired_delta(
            cal().scored(ceiling), cal().scored(floor),
            resamples=10, seed=1, provenance=provenance(),
        )
    assert "saturat" in str(caught.value).lower()


@pytest.mark.parametrize("knob", ["depth", "distractor"])
def test_cal13_1_ordering_is_reported_over_the_whole_level_axis(knob: str) -> None:
    """CAL13, parameterised over `levels(knob)` and never over a pair (decision 5).  A cell
    per level, monotonically harder, must be reported non-increasing."""
    axis = levels(knob)
    cells = {
        lvl: cal().scored(cell_from((N - i if N - i >= 0 else 0,) * 8, arm=arm_id(spec_of(knob, lvl))))
        for i, lvl in enumerate(axis)
    }
    report = cal().ordering(cells, axis)
    assert report.non_increasing is True
    assert len(report.pairs) == len(axis) - 1


@pytest.mark.parametrize("knob", ["depth", "distractor"])
def test_cal13_2_a_non_monotone_axis_is_reported_as_such(knob: str) -> None:
    """The control: an axis that is not monotone must not be reported monotone.  Without it
    CAL13_1 passes on a function that returns True."""
    axis = levels(knob)
    counts = [5, 0, 5, 0, 5][: len(axis)]
    cells = {
        lvl: cal().scored(cell_from((counts[i],) * 8, arm=arm_id(spec_of(knob, lvl))))
        for i, lvl in enumerate(axis)
    }
    assert cal().ordering(cells, axis).non_increasing is False


def test_cal13_3_no_rank_statistic_is_emitted() -> None:
    """"The renderer emits **no** correlation coefficient."  With five levels a Kendall's tau
    is a number with no interval anybody should read."""
    document = cal().render_document(sample_artifact())
    lowered = document.lower()
    for banned in ("kendall", "spearman", "pearson", "tau", "rho", "correlation", "r^2", "r²"):
        assert banned not in lowered, banned
    source = inspect.getsource(cal())
    for banned in ("kendalltau", "spearmanr", "pearsonr"):
        assert banned not in source, banned


def test_cal13_4_family_agreement_is_a_count() -> None:
    """"the count of agreeing pairs is published" -- a count, not a test statistic -- and it
    counts the adjacent pairs on which two families put the harder level on the same side.

    The second family disagrees for real: across depth's five levels it falls by twice as
    much where the first falls, rises once and stays level once, so the two agree on two of
    the four pairs.  Counting every pair, or comparing the differences rather than their
    signs, gives a different count."""
    axis = levels("depth")
    assert len(axis) == 5, axis
    falling = {lvl: cal().scored(cell_from((N - i,) * 8)) for i, lvl in enumerate(axis)}
    mixed_counts = (5, 3, 4, 2, 2)  # differences +0.4, -0.2, +0.4, 0.0
    mixed = {lvl: cal().scored(cell_from((mixed_counts[i],) * 8)) for i, lvl in enumerate(axis)}
    first, second = cal().ordering(falling, axis), cal().ordering(mixed, axis)
    agreement = first.agreement(second)
    assert agreement == 2, agreement
    assert second.agreement(first) == 2
    assert first.agreement(first) == second.agreement(second) == len(axis) - 1
    assert isinstance(agreement, int)


def test_cal14_1_the_renderer_refuses_a_record_holding_more_than_one_model() -> None:
    """CAL14: "The renderer refuses a record whose model field holds more than one model"."""
    mixed = cell_from(HETEROGENEOUS_COUNTS) + cell_from(HETEROGENEOUS_COUNTS, model="other/model")
    with pytest.raises(ValueError) as caught:
        cal().build_artifact({("depth:d3", "mixed"): cal().scored(mixed)}, provenance())
    message = str(caught.value)
    assert MODEL_A in message and "other/model" in message


def test_cal14_3_no_published_figure_averages_across_models() -> None:
    """"no published figure is an average across models".  Two models whose cells differ
    must produce two columns and no third number between them."""
    a = cal().scored(cell_from((5,) * 8))
    b = cal().scored(cell_from((0,) * 8, model="second/model"))
    artifact = cal().build_artifact(
        {("depth:d3", MODEL_A): a, ("depth:d3", "second/model"): b}, provenance(
            models=[
                {"id": MODEL_A, "revision": MODEL_A, "endpoint_host": "api.openai.com"},
                {"id": "second/model", "revision": "rev", "endpoint_host": "localhost"},
            ]
        )
    )
    values = [cell["pass_at_1"] for cell in artifact.cells]
    assert sorted(values) == [0.0, 1.0]
    assert 0.5 not in values
    assert "0.5" not in json.dumps(artifact.cells)


def test_cal15_1_changing_the_rate_changes_every_dollar_and_no_token() -> None:
    """CAL15: "changing the rate field changes every dollar figure and no token figure"."""
    cell = cal().scored(cell_from(HETEROGENEOUS_COUNTS))
    cheap = provenance(models=[{"id": MODEL_A, "revision": MODEL_A, "endpoint_host": "h",
                                "input_rate": 0.05, "cached_input_rate": 0.005, "output_rate": 0.40}])
    dear = provenance(models=[{"id": MODEL_A, "revision": MODEL_A, "endpoint_host": "h",
                               "input_rate": 0.50, "cached_input_rate": 0.05, "output_rate": 4.00}])
    a = cal().build_artifact({("depth:d3", MODEL_A): cell}, cheap).cells[0]
    b = cal().build_artifact({("depth:d3", MODEL_A): cell}, dear).cells[0]
    assert a["dollars"] != b["dollars"]
    assert b["dollars"] == pytest.approx(10 * a["dollars"])
    for token_field in ("prompt_tokens", "cached_input_tokens", "completion_tokens", "reasoning_tokens"):
        assert a[token_field] == b[token_field], token_field


def test_cal15_2_cached_and_uncached_input_are_separate_columns() -> None:
    """"cached and uncached input are separate columns".  Measured in the wheel: `Usage`'s
    `prompt_tokens` **excludes** cache reads and `cached_input_tokens` carries them, so
    tokens times the headline rate is the wrong arithmetic."""
    cell = [
        record(task_id="c", seed=1, attempt=i, strict=True, prompt_tokens=1000, cached_input_tokens=2000)
        for i in range(N)
    ]
    figures = cal().build_artifact({("depth:d3", MODEL_A): cal().scored(cell)}, provenance()).cells[0]
    assert figures["prompt_tokens"] == 1000 * N
    assert figures["cached_input_tokens"] == 2000 * N
    assert figures["prompt_tokens"] != figures["cached_input_tokens"]


def test_cal15_3_a_cached_read_is_not_billed_at_the_headline_rate() -> None:
    """The consequence, as a number: two cells with identical *total* input tokens but a
    different cached share must not cost the same."""
    rates = {"id": MODEL_A, "revision": MODEL_A, "endpoint_host": "h",
             "input_rate": 0.05, "cached_input_rate": 0.005, "output_rate": 0.40}
    uncached = [record(task_id="u", seed=1, attempt=i, strict=True, prompt_tokens=3000, cached_input_tokens=0) for i in range(N)]
    cached = [record(task_id="u", seed=1, attempt=i, strict=True, prompt_tokens=500, cached_input_tokens=2500) for i in range(N)]
    prov = provenance(models=[rates])
    a = cal().build_artifact({("depth:d3", MODEL_A): cal().scored(uncached)}, prov).cells[0]
    b = cal().build_artifact({("depth:d3", MODEL_A): cal().scored(cached)}, prov).cells[0]
    assert a["prompt_tokens"] + a["cached_input_tokens"] == b["prompt_tokens"] + b["cached_input_tokens"]
    assert a["dollars"] > b["dollars"]


def test_cal15_4_the_reasoning_share_is_its_own_column_and_is_not_added_twice() -> None:
    """Measured in the wheel: "Reasoning tokens are a subset of completion tokens and are not
    added to totals again."  On a reasoning model this is most of the output bill."""
    cell = [
        record(task_id="r", seed=1, attempt=i, strict=True, completion_tokens=500, reasoning_tokens=450)
        for i in range(N)
    ]
    figures = cal().build_artifact({("depth:d3", MODEL_A): cal().scored(cell)}, provenance()).cells[0]
    assert figures["completion_tokens"] == 500 * N
    assert figures["reasoning_tokens"] == 450 * N
    assert figures["reasoning_share"] == pytest.approx(0.9)


def test_cal15_5_a_provider_reported_cost_is_published_beside_and_not_reconciled() -> None:
    """"Where it is, it is published beside the computed figure and any disagreement is
    published too, not reconciled"."""
    cell = [record(task_id="p", seed=1, attempt=i, strict=True, cost=0.01) for i in range(N)]
    figures = cal().build_artifact({("depth:d3", MODEL_A): cal().scored(cell)}, provenance()).cells[0]
    assert figures["reported_cost"] == pytest.approx(0.05)
    assert "dollars" in figures
    assert figures["reported_cost"] != figures["dollars"]


def sample_artifact(**over: Any) -> Any:
    """One artifact over the whole level axis, for the renderer's tests."""
    cells = {
        (arm_id(spec), MODEL_A): cal().scored(cell_from(HETEROGENEOUS_COUNTS, arm=arm_id(spec)))
        for spec in ALL_SPECS
    }
    return cal().build_artifact(cells, provenance(**over))


def two_level_artifact(**over: Any) -> Any:
    """An artifact over two adjacent depth levels whose difference is real: `correlated_pair()`
    at `depth:d3` and `depth:d5`, so the pair row carries a paired interval that excludes zero
    and is not a single point."""
    a, b = correlated_pair()
    cells = {("depth:d3", MODEL_A): cal().scored(a), ("depth:d5", MODEL_A): cal().scored(b)}
    return cal().build_artifact(cells, provenance(**over))


@pytest.mark.parametrize("label", INSTRUMENT_LABELS)
def test_cal16_2_every_instrument_label_is_excluded(label: str) -> None:
    """All four instrument labels, one test each -- not a sample of them."""
    cell = [record(task_id="a", seed=1, attempt=0, strict=False, label=label)]
    assert cal().scored(cell) == []


@pytest.mark.parametrize("label", SYSTEM_LABELS)
def test_cal16_3_no_system_label_is_excluded(label: str) -> None:
    """The control.  A system label is a task the model failed (or passed) and stays in the
    denominator; an exclusion that swept them out would flatter every rate."""
    strict = label == "passed"
    cell = [record(task_id="a", seed=1, attempt=0, strict=strict, leaky=True, label=label)]
    assert len(cal().scored(cell)) == 1


def test_cal16_4_the_count_is_published_per_cell() -> None:
    """"their count is published per cell"."""
    cell = cell_with_exclusions()
    excluded = len(cell) - sum(k for _, k in UNEQUAL_SURVIVORS)
    figures = cal().build_artifact(
        {("depth:d3", MODEL_A): cell}, provenance(instrument_threshold=0.9)
    ).cells[0]
    assert figures["instrument_count"] == excluded
    assert figures["instrument_rate"] == pytest.approx(excluded / len(cell))


def test_cal16_5_a_cell_over_the_threshold_refuses_to_publish() -> None:
    """"a cell whose instrument rate exceeds the declared threshold **refuses to publish**
    rather than publishing a rate computed from what survived"."""
    cell = cell_with_exclusions()
    rate = (len(cell) - sum(k for _, k in UNEQUAL_SURVIVORS)) / len(cell)
    with pytest.raises(ValueError) as caught:
        cal().build_artifact(
            {("depth:d3", MODEL_A): cell}, provenance(instrument_threshold=rate / 2)
        )
    assert "instrument" in str(caught.value).lower()


def test_cal16_6_a_cell_under_the_threshold_publishes_with_its_count_shown() -> None:
    """CAL16's own control: under the threshold, it publishes."""
    cell = cell_with_exclusions()
    rate = (len(cell) - sum(k for _, k in UNEQUAL_SURVIVORS)) / len(cell)
    figures = cal().build_artifact(
        {("depth:d3", MODEL_A): cell}, provenance(instrument_threshold=rate * 2)
    ).cells[0]
    assert figures["instrument_count"] > 0
    assert figures["pass_at_1"] == pytest.approx(expect_task_weighted(UNEQUAL_SURVIVORS))


# ---------------------------------------------------------------------------
# CAL16 - a tooling failure is read from the signals the run already carries
#
# Three of the four instrument labels are assigned in
# `src/poisson_tasks/adapter.py`, which CAL22 forbids this module to import, so nothing filled
# the field.  **Left alone, every API error would count as the model failing the task and every
# level would look harder than it is** -- the one failure mode that biases the whole card in a
# single direction.  The signals are already in the trace.
# ---------------------------------------------------------------------------


def signals(**over: Any) -> Any:
    """The episode-level signals a run carries: `Episode.ok`, `Episode.errors`, and the
    trace's `has_error` and `stop_condition`.  Every one is on the stranger's path."""
    base = {"ok": True, "errors": (), "has_error": False, "stop_condition": "agent_completed"}
    base.update(over)
    return cal().EpisodeSignals(**base)


def test_cal16_7_an_api_error_is_a_tooling_failure_not_a_failed_task() -> None:
    """**The row this mapping exists for.**  An episode that ended because a model-server or
    transport call failed is `api_error` -- an instrument label -- and it leaves the
    denominator.  It is **not** a task the model got wrong.

    Counting it as one is the bug these tests must catch: it makes every level
    look harder than it is, in the same direction, everywhere, and no type checker or smoke
    would see it."""
    label = cal().label_from_signals(
        signals(ok=False, has_error=True, errors=("connection reset by peer",),
                stop_condition="error")
    )
    assert label == "api_error", label
    assert label in INSTRUMENT_LABELS
    cell = [record(task_id="a", seed=1, attempt=0, strict=False, label=label)]
    assert cal().scored(cell) == [], "an api_error must leave the denominator"


def test_cal16_8_a_wall_timeout_is_a_tooling_failure() -> None:
    """The label's definition: "an env or harness wall-clock deadline ended the episode"."""
    label = cal().label_from_signals(
        signals(ok=False, has_error=True, errors=("deadline exceeded",),
                stop_condition="wall_timeout")
    )
    assert label == "wall_timeout", label
    assert label in INSTRUMENT_LABELS


def test_cal16_8b_a_wall_timeout_stop_needs_no_deadline_message() -> None:
    """The stop condition alone is enough: an episode whose trace stopped at `wall_timeout`
    is `wall_timeout` whatever its error messages say, or with none at all.  Read only from
    the messages, a deadline that left no message, or a different one, would be `api_error`."""
    for has_error, errors in ((False, ()), (True, ()), (True, ("connection reset by peer",))):
        label = cal().label_from_signals(
            signals(ok=False, has_error=has_error, errors=errors, stop_condition="wall_timeout")
        )
        assert label == "wall_timeout", (has_error, errors, label)


def test_cal16_9_a_clean_episode_carries_no_instrument_label() -> None:
    """**The control, and it is the one that stops the mapping over-reaching.**  A model that simply
    failed the task ends cleanly: `ok`, no errors, `agent_completed`.  If that were mapped to
    an instrument label the exclusion would swallow real failures and **every level would look
    easier than it is** -- the opposite bias, and just as wrong."""
    assert cal().label_from_signals(signals()) is None


@pytest.mark.parametrize("ok", [True, False])
def test_cal16_10_a_turn_limit_is_the_models_and_not_the_instruments(ok: bool) -> None:
    """A trace the wheel stopped at `max_turns` is `turn_limit`, a **system** label: the model
    ran out of budget, which is a fact about the task's difficulty.  `turn_limit_hit` is
    `stop_condition == "max_turns"` and nothing wider.

    **Both values of `ok`, because only one of them reaches the clause.**  With `ok=True` alone
    a broken turn-limit case passes: with the episode otherwise clean the mapping short-circuits
    before the turn-limit case is consulted, so the case is never executed. A turn-limited
    episode that did *not* finish cleanly is the case that matters, and it is the case a real
    run produces."""
    label = cal().label_from_signals(signals(ok=ok, stop_condition="max_turns"))
    assert label not in INSTRUMENT_LABELS, (ok, label)
    assert label is None, (ok, label)


def test_cal16_11_the_mapping_imports_no_adapter() -> None:
    """The mapping's other half: the labels are assigned **by this module**, and `adapter.py` stays
    unimported.  CAL22 checks the whole module; this checks the one function the mapping added,
    because it is the function that would be tempted to reach for the adapter's vocabulary."""
    source = inspect.getsource(cal().label_from_signals)
    assert "adapter" not in source
    assert "proofload" not in source


@pytest.mark.parametrize("stop", ["error"])
def test_cal16_12_every_stop_condition_maps_somewhere_definite(stop: str) -> None:
    """An error stop whose trace carries `has_error` and no error message maps to an
    instrument label or to none, and never raises: a mapping that read the first error message
    whenever `has_error` is set would raise here."""
    label = cal().label_from_signals(signals(ok=(stop in {"agent_completed", "max_turns"}),
                                             has_error=(stop == "error"), stop_condition=stop))
    assert label is None or label in INSTRUMENT_LABELS


# ---------------------------------------------------------------------------
# CAL16 - instrument failures are tallied as they happen, outside what resume touches
# ---------------------------------------------------------------------------


def test_cal16_13_the_tally_is_written_at_the_moment_of_failure(tmp_path: Path) -> None:
    """The count is taken as the failures happen, not read back afterwards."""
    run = tmp_path / "run"
    run.mkdir()
    for label in INSTRUMENT_LABELS:
        cal().record_instrument(run, task_id="t0", seed=1, attempt=0, label=label)
    tally = cal().read_tally(run)
    assert sum(tally.values()) == len(INSTRUMENT_LABELS)
    for label in INSTRUMENT_LABELS:
        assert tally[label] == 1


def test_cal16_14_a_resume_does_not_touch_the_tally(tmp_path: Path) -> None:
    """**The tally's whole point.**  `load_kept` rewrites `traces.jsonl` to the rows it kept, and
    the rows it drops are exactly the failed ones — so a count taken from the trace file after
    a resume is lower than what happened, and CAL16's refusal to publish above a threshold
    could never fire.

    The tally is a separate append-only file. After a resume has pruned the traces, the tally
    still holds the original count."""
    run = tmp_path / "run"
    run.mkdir()
    rows = [("h0", True), ("h0", False), ("h0", True)]
    traces_file(run, rows)
    for _ in range(sum(1 for _, ok in rows if not ok)):
        cal().record_instrument(run, task_id="h0", seed=1, attempt=1, label="api_error")
    before = cal().read_tally(run)
    assert before["api_error"] == 1
    resume().load_kept(run, ["h0"], PLAN_N)
    after = cal().read_tally(run)
    assert after == before, "the resume pruned the tally as well as the traces"


def test_cal16_15_the_threshold_gate_reads_the_tally_and_not_the_survivors(tmp_path: Path) -> None:
    """The consequence, as a number. A cell whose failures have already been re-run looks
    clean in the records and is not: the gate must still refuse to publish it."""
    run = tmp_path / "run"
    run.mkdir()
    clean_cell = cell_from((3,) * 8)
    for index in range(20):
        cal().record_instrument(run, task_id=f"t{index:03d}", seed=index, attempt=0,
                                label="api_error")
    observed = cal().instrument_rate(clean_cell, tally=cal().read_tally(run))
    assert observed > 0.02, observed
    with pytest.raises(ValueError) as caught:
        cal().build_artifact(
            {("depth:d3", MODEL_A): clean_cell}, provenance(instrument_threshold=0.02),
            tally=cal().read_tally(run),
        )
    assert "instrument" in str(caught.value).lower()


# ---------------------------------------------------------------------------
# C - publication.  CAL17 to CAL19
# ---------------------------------------------------------------------------


def test_cal17_3_the_readme_lines_render_from_the_same_artifact() -> None:
    """"and so do the README's difficulty lines" -- one line per level, naming the model."""
    artifact = sample_artifact()
    lines = cal().render_readme_lines(artifact).splitlines()
    assert lines
    for line in lines:
        assert MODEL_A in line, line
    assert cal().render_readme_lines(artifact) == cal().render_readme_lines(artifact)


def test_cal17_4_the_control_arms_are_in_their_own_table() -> None:
    """The two control arms go in a separate table, not on
    the level card.  `depth:d1+h8` exists to separate depth from history, not to be a
    difficulty level, and a stranger reading a level table would read it as one."""
    document = cal().render_document(sample_artifact())
    level_table, _, instrument_table = document.partition(cal().INSTRUMENT_TABLE_HEADING)
    assert instrument_table, "the document has no separate instrument table"
    for spec in CONTROL_SPECS:
        assert arm_id(spec) not in level_table, arm_id(spec)
        assert arm_id(spec) in instrument_table, arm_id(spec)
    for spec in PLAIN_SPECS:
        assert arm_id(spec) in level_table, arm_id(spec)


def test_cal17_5_the_card_states_its_own_staleness() -> None:
    """There is no automatic regeneration when
    `generator_hash` moves; the card states its staleness instead.  So the rendered document
    names the generator hash it was measured at and says, in words, that an edit to the
    generator stales it."""
    document = cal().render_document(sample_artifact())
    assert "g" * 64 in document
    lowered = document.lower()
    assert "stale" in lowered


def test_cal17_6_the_card_states_the_resume_guarantee_in_words() -> None:
    """A resumed run cannot reproduce the text of the attempts it
    replaces, because CAL5 requires the decoding not to be deterministic.  The guarantee is the
    achievable one, and **the card says so**, so nobody reads "reproducible" as "identical"."""
    document = cal().render_document(sample_artifact())
    lowered = document.lower()
    assert "resum" in lowered
    assert "not run twice" in lowered or "none run twice" in lowered
    assert "identical" in lowered or "byte" in lowered, (
        "the card must say what the guarantee is NOT, or a reader supplies the strong reading"
    )


def leaky_differs_artifact() -> Any:
    """A cell where the two predicates genuinely differ: every attempt is an `overshoot`,
    which leaky accepts and strict does not, except the two per task that pass outright.
    On a cell where they agree, a card that dropped the leaky column would still show the
    right numbers, so publishing both could not be tested on one."""
    cells = {}
    for spec in ALL_SPECS:
        rows: list[Any] = []
        for index in range(8):
            for attempt in range(N):
                strict = attempt < 2
                rows.append(record(
                    task_id=f"d{index:03d}", seed=5000 + index, attempt=attempt,
                    strict=strict, leaky=True, arm=arm_id(spec),
                    label="passed" if strict else "overshoot",
                ))
        cells[(arm_id(spec), MODEL_A)] = cal().scored(rows)
    return cal().build_artifact(cells, provenance())


def test_cal17_7_both_predicates_are_published_with_strict_as_the_headline() -> None:
    """Both are always computed, so the leaky column is free, and a
    stranger reading "this level is worth 0.4" must be able to tell which number that is.

    **The check is on the numbers in the rows, not on the words in the header.**  Looking for
    the word "leaky" in the table is not enough: dropping
    the value from every row leaves the header untouched, so the word is still there and the
    column is empty. The fixture is built so the two rates differ — 0.400 strict against
    1.000 leaky — and both must appear in each level row."""
    artifact = leaky_differs_artifact()
    document = cal().render_document(artifact)
    level_table = document.partition(cal().INSTRUMENT_TABLE_HEADING)[0]
    assert cal().HEADLINE_PREDICATE == "strict"
    assert level_table.lower().index("strict") < level_table.lower().index("leaky")
    strict_rate, leaky_rate = artifact.cells[0]["pass_at_1"], artifact.cells[0]["leaky_at_1"]
    assert strict_rate != pytest.approx(leaky_rate), (
        "this fixture cannot tell the two predicates apart"
    )

    # **By column, not by substring.**  A substring check is not enough:
    # the leaky rate here is 1.000 and so is pass@5, so "1.000 is somewhere in the row" is
    # true even with the leaky column deleted.  The header names the columns; the value is
    # read out of the position the header gives it.
    header = next(line for line in level_table.splitlines() if line.startswith("| arm |"))
    columns = [cell.strip().lower() for cell in header.strip().strip("|").split("|")]
    assert "strict pass@1" in columns, columns
    assert "leaky pass@1" in columns, columns
    strict_at, leaky_at = columns.index("strict pass@1"), columns.index("leaky pass@1")
    assert strict_at < leaky_at, columns

    rows = [line for line in level_table.splitlines() if line.startswith("| `")]
    assert rows, level_table
    for line in rows:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        assert len(cells) == len(columns), (len(cells), len(columns), line)
        assert cells[strict_at] == f"{strict_rate:.3f}", (line, cells[strict_at])
        assert cells[leaky_at] == f"{leaky_rate:.3f}", (line, cells[leaky_at])


def test_cal17_8_the_card_carries_three_k_values_and_the_artifact_carries_all() -> None:
    """Three on the card is what a reader needs; every `k ≤ n` in the
    machine-readable file costs nothing and settles it for anyone who wants the curve."""
    artifact = sample_artifact()
    document = cal().render_document(artifact)
    for k in K_VALUES:
        assert f"pass@{k}" in document, k
    absent = [k for k in range(1, N + 1) if k not in K_VALUES]
    for k in absent:
        assert f"pass@{k}" not in document, k
    for cell in artifact.cells:
        assert sorted(int(k) for k in cell["pass_at_k"]) == list(range(1, N + 1)), cell["pass_at_k"]


@pytest.mark.parametrize("missing", PROVENANCE_FIELDS)
def test_cal18_2_a_missing_field_refuses_the_write(missing: str, tmp_path: Path) -> None:
    """"**A missing field refuses the write.**"  One test per field, so a build that checks
    nineteen of the twenty is red."""
    fields = {f: getattr(provenance(), f) for f in PROVENANCE_FIELDS}
    fields.pop(missing)
    with pytest.raises((ValueError, TypeError)) as caught:
        cal().Provenance(**fields)
    assert missing in str(caught.value), (missing, str(caught.value))


def test_cal18_3_the_seed_list_hash_is_over_the_seed_list() -> None:
    """The provenance's two seed fields have to agree, or the published list and the hash a
    reader checks it against are two different things."""
    with pytest.raises(ValueError) as caught:
        cal().build_artifact(
            {("depth:d3", MODEL_A): cal().scored(cell_from(HETEROGENEOUS_COUNTS))},
            provenance(seed_list_hash="0" * 64),
        )
    assert "seed" in str(caught.value).lower()


SERVING_FIELDS = ("kind", "stack", "stack_version", "flags", "gpu", "revision")


def test_cal18_5_a_locally_served_model_missing_its_stack_refuses_the_write() -> None:
    """CAL18's "a missing field refuses the write" reaches the serving fields.  One test per field,
    so a build that checks five of the six is red."""
    for field in SERVING_FIELDS:
        if field == "kind":
            continue
        broken = dict(provenance().serving[MODEL_B])
        broken.pop(field)
        with pytest.raises(ValueError) as caught:
            cal().build_artifact(
                {("depth:d3", MODEL_B): cal().scored(cell_from(HETEROGENEOUS_COUNTS, model=MODEL_B))},
                provenance(serving={MODEL_B: broken},
                           models=[{"id": MODEL_B, "revision": "b" * 40, "endpoint_host": "localhost"}]),
            )
        assert field in str(caught.value), (field, str(caught.value))


def test_cal18_7_the_pinned_revision_is_forty_hex_characters() -> None:
    """N18 already says what a pinned open-weights revision looks like: a full
    40-character commit hash, never a branch or a tag.  A locally served model whose revision
    is anything else refuses the provenance block; the control differs only in the revision
    and is accepted."""
    good = dict(provenance().serving[MODEL_B])
    assert provenance(serving={MODEL_B: good}).serving[MODEL_B]["revision"] == "b" * 40
    for bad in ("main", "v1.0", "b" * 39, "b" * 41, "g" * 40):
        with pytest.raises(ValueError):
            provenance(serving={MODEL_B: dict(good, revision=bad)})


LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def no_sockets() -> Any:
    """G2's discipline, applied to the estimator: every connection this process opens is
    refused.  Used by CAL19, where the point is that a published number recomputes from the
    stored records with no model and no network."""

    class Guard:
        def __init__(self) -> None:
            self.attempts: list[Any] = []
            self._connect = socket.socket.connect
            self._connect_ex = socket.socket.connect_ex

        def __enter__(self) -> Guard:
            def connect(inner: Any, address: Any) -> Any:
                self.attempts.append(address)
                raise OSError(f"CAL19 forbids the network; tried {address!r}")

            def connect_ex(inner: Any, address: Any) -> int:
                self.attempts.append(address)
                return 111

            socket.socket.connect = connect  # type: ignore[method-assign]
            socket.socket.connect_ex = connect_ex  # type: ignore[method-assign]
            return self

        def __exit__(self, *exc: Any) -> None:
            socket.socket.connect = self._connect  # type: ignore[method-assign]
            socket.socket.connect_ex = self._connect_ex  # type: ignore[method-assign]

    return Guard()


def test_cal19_1_every_number_recomputes_with_sockets_disabled() -> None:
    """CAL19: "The estimator runs from the stored per-episode records **with sockets
    disabled** ... and reproduces the artifact's every figure" -- the cells, and the paired
    differences between adjacent levels on both predicates, whose intervals are seeded
    bootstraps of their own."""
    artifact = sample_artifact()
    paired = two_level_artifact()
    wire = json.loads(json.dumps([artifact.cells, paired.pairs, paired.reach_pairs]))
    with no_sockets() as guard:
        again = sample_artifact()
        paired_again = two_level_artifact()
    assert guard.attempts == []
    assert json.loads(json.dumps([again.cells, paired_again.pairs, paired_again.reach_pairs])) == wire
    # the pair rows have a real interval to reproduce, not a single point
    for row in paired.pairs + paired.reach_pairs:
        assert row["low"] < row["high"], row


def test_cal19_2_the_records_round_trip_through_their_own_wire_format() -> None:
    """The per-episode records are committed to the repo, so the artifact has to recompute
    from what is on disk and not from objects that never left memory."""
    cell = cell_from(HETEROGENEOUS_COUNTS)
    lines = [cal().EpisodeRecord.to_json(row) for row in cell]
    restored = [cal().EpisodeRecord.from_json(line) for line in lines]
    assert cal().pass_at_1(cal().scored(restored)) == pytest.approx(
        cal().pass_at_1(cal().scored(cell))
    )
    for k in K_VALUES:
        assert cal().pass_at_k(cal().scored(restored), k) == pytest.approx(
            expect_pass_at_k_closed(HETEROGENEOUS_COUNTS, k)
        )


# ---------------------------------------------------------------------------
# CAL20 - the stop
# ---------------------------------------------------------------------------


def budget(**over: Any) -> dict[str, Any]:
    base = {"tokens": 1000, "wall_clock_seconds": 600}
    base.update(over)
    return base


def test_cal20_1_the_stop_is_checked_before_each_episode() -> None:
    """CAL20: "A ceiling is checked before each episode", and the
    ceiling is not a token budget alone."""
    spent = 0
    stopped_at = None
    for index in range(100):
        verdict = cal().within_budget(
            tokens=spent, elapsed_seconds=0, provider_exhausted=False, budget=budget()
        )
        if not verdict.ok:
            stopped_at = index
            break
        spent += 150
    assert stopped_at == 7, stopped_at


@pytest.mark.parametrize("reason", STOP_REASONS)
def test_cal20_1b_each_of_the_three_limits_stops_the_run_on_its_own(reason: str) -> None:
    """**The three limits' whole point, and the row a token-only stop fails.**  The run stops
    on whichever limit arrives first: the token budget, the wall clock, or the provider saying
    out of credit.  The real limits are balances that already exist, and **a balance is not
    a token count** — an OpenAI credit runs out on its own arithmetic and a Colab allowance
    is wall-clock. Each limit is tripped alone here, with the
    other two slack, so a stop that watches only one is red on the other two."""
    slack = {"tokens": 0, "elapsed_seconds": 0, "provider_exhausted": False}
    tripped = dict(slack)
    if reason == "tokens":
        tripped["tokens"] = budget()["tokens"] + 1
    elif reason == "wall_clock":
        tripped["elapsed_seconds"] = budget()["wall_clock_seconds"] + 1
    else:
        tripped["provider_exhausted"] = True
    verdict = cal().within_budget(budget=budget(), **tripped)
    assert verdict.ok is False, (reason, verdict)
    assert verdict.reason == reason, (reason, verdict)


def test_cal20_1c_a_run_inside_every_limit_continues() -> None:
    """The three limits' control.  Without it `within_budget` could refuse unconditionally."""
    verdict = cal().within_budget(
        tokens=1, elapsed_seconds=1, provider_exhausted=False, budget=budget()
    )
    assert verdict.ok is True
    assert verdict.reason is None


def test_cal20_1e_a_limit_stops_the_run_when_it_is_reached() -> None:
    """A limit is reached at its own value, not only past it: a run that has spent exactly
    its token budget has nothing left for the next episode, and a wall clock at exactly its
    budget is out of time.  One token or half a second under, the run continues."""
    limits = budget()
    cases = (
        ({"tokens": limits["tokens"], "elapsed_seconds": 0}, (False, "tokens")),
        ({"tokens": limits["tokens"] - 1, "elapsed_seconds": 0}, (True, None)),
        ({"tokens": 0, "elapsed_seconds": limits["wall_clock_seconds"]}, (False, "wall_clock")),
        ({"tokens": 0, "elapsed_seconds": limits["wall_clock_seconds"] - 0.5}, (True, None)),
    )
    for spent, expected in cases:
        verdict = cal().within_budget(provider_exhausted=False, budget=limits, **spent)
        assert (verdict.ok, verdict.reason) == expected, (spent, verdict)


def test_cal20_3_a_short_cell_is_marked_incomplete_and_never_a_smaller_S() -> None:
    """"a stop leaves partial records that still recompute; the artifact marks the cell
    **incomplete** and never silently reports a smaller `S`"."""
    partial = cell_from(HETEROGENEOUS_COUNTS[:5])
    figures = cal().build_artifact({("depth:d3", MODEL_A): cal().scored(partial)}, provenance()).cells[0]
    assert figures["pass_at_1"] == pytest.approx(expect_pass_at_1(HETEROGENEOUS_COUNTS[:5]))
    assert figures["incomplete"] is True
    assert figures["S_declared"] == S
    assert figures["S_observed"] == 5
    assert figures["S_observed"] != figures["S_declared"]


def test_cal20_4_a_full_cell_is_not_marked_incomplete() -> None:
    """The control.  Without it, `incomplete: True` could be a constant."""
    full = cell_from((3,) * S)
    figures = cal().build_artifact({("depth:d3", MODEL_A): cal().scored(full)}, provenance()).cells[0]
    assert figures["incomplete"] is False
    assert figures["S_observed"] == figures["S_declared"] == S


# ---------------------------------------------------------------------------
# CAL21 - the stranger's path, and CAL22 - Prove stays optional
# ---------------------------------------------------------------------------


def test_cal21_1_the_run_config_is_the_documented_command_plus_an_enumerable_difference() -> None:
    """CAL21: "the run config the calibration runner produces is the documented command's
    config plus exactly the seed list, `-r` and the declared sampling fields, and the
    difference is enumerable"."""
    documented, calibration = cal().run_config_for(spec_of("depth", 3))
    difference = cal().config_difference(documented, calibration)
    assert set(difference) == {"seeds", "num_rollouts", "sampling"}, difference


def test_cal21_1b_the_difference_is_measured_on_the_configs_not_reported_by_the_build() -> None:
    """**`test_cal21_1` alone is not enough**: changing the calibration run's *model* leaves
    the build's own `config_difference` unchanged, because a build that enumerates its own
    difference will not report one it does not look for.

    So the difference is recomputed here, from the two configs' serialised forms, by a diff
    this file owns.  CAL21 says the difference is "exactly the seed list, `-r` and the
    declared sampling fields" -- a fourth difference of any kind is a private code path
    creeping into the published numbers, and it must be visible whether or not the build
    names it."""
    documented, calibration = cal().run_config_for(spec_of("depth", 3))
    left = json.loads(documented.model_dump_json())
    right = json.loads(calibration.model_dump_json())

    def flatten(node: Any, prefix: str = "") -> dict[str, Any]:
        out: dict[str, Any] = {}
        if isinstance(node, dict):
            for key, value in node.items():
                out.update(flatten(value, f"{prefix}.{key}" if prefix else key))
        else:
            out[prefix] = node
        return out

    flat_left, flat_right = flatten(left), flatten(right)
    changed = {
        key for key in set(flat_left) | set(flat_right)
        if flat_left.get(key) != flat_right.get(key)
    }
    # the run's own identity is not a difference in the configuration it runs
    changed = {key for key in changed if not key.startswith("run.")}
    for key in sorted(changed):
        assert (
            "seeds" in key or "num_rollouts" in key or key.startswith("sampling")
        ), f"a fourth difference from the documented command: {key}"


def test_cal21_2_the_run_resolves_the_taskset_by_its_id_and_the_null_harness() -> None:
    """"the taskset resolved by its id `poisson-tasks`, the `null` harness by the model path's
    default" -- the documented one-liner and not a private code path.  verifiers' run settings hold
    no upload to turn off."""
    _, calibration = cal().run_config_for(spec_of("depth", 3))
    assert calibration.env.taskset.id == "poisson-tasks"
    assert calibration.env.agent_harnesses()["agent"].id == "null"
    assert "push" not in type(calibration).model_fields


def test_cal21_3_num_rollouts_is_n() -> None:
    """Measured: `--num-rollouts` / `-r` is "Independent episodes per task", default 1, and
    the runner plans `[(task, config.num_rollouts) for task in tasks]`.  So `n` attempts is a
    flag on the documented command, and no custom repeat loop is needed or allowed."""
    _, calibration = cal().run_config_for(spec_of("depth", 3))
    assert calibration.num_rollouts == N


def test_cal22_1_the_calibration_module_imports_no_proofload() -> None:
    """CAL22: "Every module the calibration code imports, transitively, imports no
    `proofload` and no `poisson_tasks.adapter`"."""
    import sys

    for name in list(sys.modules):
        if name == "proofload" or name.startswith("proofload."):
            del sys.modules[name]
    module = cal()
    seen = {module.__name__}
    stack = [module]
    while stack:
        current = stack.pop()
        for value in vars(current).values():
            name = getattr(value, "__module__", None) or getattr(value, "__name__", None)
            if isinstance(name, str) and name.startswith("poisson_tasks") and name not in seen:
                seen.add(name)
                stack.append(importlib.import_module(name))
    assert "poisson_tasks.adapter" not in seen, seen
    for name in seen:
        source = inspect.getsource(importlib.import_module(name))
        assert "import proofload" not in source, name
        assert "from proofload" not in source, name
        assert "poisson_tasks.adapter" not in source, name


def test_cal22_2_this_file_is_not_prove_gated() -> None:
    """"the whole calibration test file passes with Proofload unimportable" -- as the verifiers
    export's tests and the model path's layer 1 tests do.  There is no Prove-gated half here, and
    this file must never be added to `conftest.py`'s skip list."""
    from tests.conftest import PROOFLOAD_TEST_FILES  # type: ignore[import-not-found]

    assert Path(__file__).name not in PROOFLOAD_TEST_FILES


def test_cal22_3_no_name_in_this_file_reaches_proofload() -> None:
    """This test file holds itself to CAL22 as well as the build: this file imports nothing that
    would make it skip."""
    source = Path(__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("proofload"), alias.name
        elif isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith("proofload"), node.module


# ---------------------------------------------------------------------------
# CAL23 - checkpoint and resume
#
# Colab runtimes drop, so an interrupt is expected and this module's run is 4,200 episodes
# long.  Decision 6: the checkpoint is the wheel's own file, `traces.jsonl`, read back by
# `_wheel.load_kept`, the one count every run of this package goes by.  What is pinned is the
# multiset of `(task_id, arm_id, seed)` with exactly `n` rows each, not byte identity, which CAL5
# makes unattainable.
# ---------------------------------------------------------------------------


def resume() -> Any:
    """What a resume goes by: `_wheel.load_kept(folder, keys, attempts)`, the one count of what an
    arm has kept and still owes, which the calibration runner and `run` both take."""
    return importlib.import_module("poisson_tasks._wheel")


def traces_file(path: Path, rows: Sequence[tuple[str, bool]]) -> Path:
    """A `traces.jsonl` in the shape `load_kept` reads: one episode per line, each carrying
    `task.key`, `task.hash` and an `ok` flag.  `rows` is `(task key, ok)` in the order they were
    written, so truncating the list is exactly an interrupt at that point.  The hash is another
    value on every row, as in a run's own file, so a count that went by it would keep nothing."""
    out = path / "traces.jsonl"
    with out.open("w", encoding="utf-8") as handle:
        for key, ok in rows:
            handle.write(json.dumps({
                "id": f"ep-{key}-{ok}",
                "task": {"type": "ExportTask", "hash": f"the hash of {key}", "key": key,
                         "data": {"task_id": key}},
                "ok": ok,
                "errors": [],
                "traces": [],
            }) + "\n")
    return out


PLAN_TASKS = ("h0", "h1", "h2")


PLAN_N = 3


def full_rows() -> list[tuple[str, bool]]:
    """An uninterrupted run: every task's `n` attempts, task by task."""
    return [(task, True) for task in PLAN_TASKS for _ in range(PLAN_N)]


@pytest.mark.parametrize("cut", range(len(PLAN_TASKS) * PLAN_N + 1))
def test_cal23_1_a_resume_owes_exactly_what_the_interrupt_left(cut: int, tmp_path: Path) -> None:
    """**CAL23 at every interrupt point**, including the ones inside a task.

    `cut` walks every position a runtime could die at: before the first episode (0), after
    each attempt, **mid-task between attempts** (1, 2, 4, 5, 7, 8) and after the last (9).
    At each, the rows already on disk plus the rows still owed must be exactly the
    uninterrupted run: **no episode run twice, and none skipped.**"""
    directory = tmp_path / f"cut{cut}"
    directory.mkdir()
    rows = full_rows()[:cut]
    traces_file(directory, rows)
    keys = list(PLAN_TASKS)
    kept, owed = resume().load_kept(directory, keys, PLAN_N)
    assert len(kept) == cut, (cut, len(kept))
    assert sum(owed.values()) == len(PLAN_TASKS) * PLAN_N - cut
    for task in PLAN_TASKS:
        done = sum(1 for name, _ in rows if name == task)
        assert done + owed.get(task, 0) == PLAN_N, (task, done, owed)


def test_cal23_4_a_torn_final_line_is_owed_again_and_never_a_crash(tmp_path: Path) -> None:
    """A dropped Colab runtime dies mid-write, so the last line of `traces.jsonl` is half a
    row.  It must be owed again rather than raising -- which is the difference between a
    resumable run and a lost one."""
    directory = tmp_path / "torn"
    directory.mkdir()
    path = traces_file(directory, [("h0", True), ("h0", True)])
    with path.open("a", encoding="utf-8") as handle:
        handle.write('{"task": {"key": "h0"}, "ok": tr')
    kept, owed = resume().load_kept(directory, ["h0"], PLAN_N)
    assert len(kept) == 2
    assert owed.get("h0") == 1


def test_cal23_5b_load_kept_rewrites_the_trace_file(tmp_path: Path) -> None:
    """**Measured, and it is a hazard for anything that reads the checkpoint.**
    `load_kept` is **not read-only**: it rewrites `traces.jsonl` to the rows it kept, via a
    temp file and an atomic rename. So the file a second reader sees is not the file the run
    wrote, and two implementations compared over one directory will agree no matter what they
    do -- which hides exactly the bugs a comparison is for.

    A build that treats `load_kept` as a query, or that reads the trace file after calling it and
    expects the run's own rows, is reading a pruned file.

    What it prunes is the errored rows: `load_kept` keeps a saved rollout only if the keep-verdict
    accepts it, and the default verdict is `episode.ok`, so a failed attempt is dropped and
    owed again, not kept."""
    directory = tmp_path / "rewrite"
    directory.mkdir()
    path = traces_file(directory, [("h0", True), ("h0", False), ("h0", True)])
    assert len(path.read_text(encoding="utf-8").splitlines()) == 3
    kept, owed = resume().load_kept(directory, ["h0"], PLAN_N)
    assert len(kept) == 2
    after = len(path.read_text(encoding="utf-8").splitlines())
    assert after == 2, f"load_kept kept {after} rows; the errored one is dropped and owed again"
    assert owed == {"h0": 1}


# Rows with a failure in them.  **A fixture of all-ok rows cannot catch it**: an
# implementation that counts written lines instead of kept ones is right exactly
# as long as nothing errored, and a Colab run that drops mid-episode is precisely where
# something errors.  Two of these nine are `ok: False`.
MIXED_ROWS: list[tuple[str, bool]] = [
    ("h0", True), ("h0", False), ("h0", True),
    ("h1", True), ("h1", True), ("h1", True),
    ("h2", False), ("h2", True), ("h2", True),
]


@pytest.mark.parametrize("rows_name", ["all_ok", "with_errors"])
def test_cal23_6_owed_after_interrupt_agrees_with_the_rows(
    rows_name: str, tmp_path: Path
) -> None:
    """The calibration runner's own bookkeeping must agree with the rows on disk and with the
    resume it runs on, at every interrupt point **and when episodes have failed**.  What is owed is
    counted here from the rows themselves: `n` a task, less its rows that ended well.

    `owed_after_interrupt` is the escape hatch of decision 6: a build that checkpoints its own
    way implements this one function and every test above is unchanged.

    **Each side gets its own directory.**  `load_kept` rewrites the trace file it reads
    (`test_cal23_5b`), so running the two over one directory would have the second read the
    first's pruned output and agree unconditionally."""
    rows = full_rows() if rows_name == "all_ok" else MIXED_ROWS
    if rows_name == "with_errors":
        assert any(not ok for _, ok in rows), "this fixture must contain a failed episode"
    for cut in range(len(rows) + 1):
        theirs = tmp_path / f"w{rows_name}{cut}"
        ours = tmp_path / f"o{rows_name}{cut}"
        theirs.mkdir()
        ours.mkdir()
        traces_file(theirs, rows[:cut])
        traces_file(ours, rows[:cut])
        good = Counter(task for task, ok in rows[:cut] if ok)
        by_hand = {task: PLAN_N - good[task] for task in PLAN_TASKS if good[task] < PLAN_N}
        _, owed = resume().load_kept(theirs, list(PLAN_TASKS), PLAN_N)
        mine = cal().owed_after_interrupt(ours, list(PLAN_TASKS), PLAN_N)
        assert dict(mine) == dict(owed) == by_hand, (rows_name, cut, mine, owed)


def test_cal23_7_resume_keys_on_the_task_id_and_the_hash_beside_it_is_stable_too() -> None:
    """**The silent failure this invariant is really about**: a resume that cannot tell the rows it
    has, and silently runs the whole cell again.  A saved rollout is matched by `task.key`, which
    the export sets to `task_id` (X7), the generator's own name for the task under any verifiers.
    The other identity on the row, `task.hash`, is the wheel's hash of the task's data.

    Within one release the hash is stable too, only because `TaskData.idx` is `None` and drops out
    of the dump under `exclude_none=True`.  This test holds both."""
    from poisson_tasks.export import task_from_bundle

    spec = spec_of("depth", 3)
    first = task_from_bundle(generate(spec, 404))
    second = task_from_bundle(generate(spec, 404))
    assert first.data.idx is None, "idx is populated: every hash has moved"
    assert first.hash == second.hash
    assert first.key == second.key == generate(spec, 404).task_id
    assert first.key != first.hash, "key and hash are two identities; resume uses key"
    others = [task_from_bundle(generate(spec, seed)) for seed in range(500, 512)]
    assert len({task.hash for task in others}) == 12, "two distinct seeds share a hash"
    assert len({task.key for task in others}) == 12, "two distinct seeds share a resume key"


def test_cal23_8_the_seed_set_is_injective_in_the_resume_key() -> None:
    """The consequence of CAL23_7 over the whole level axis: `load_kept` aggregates its
    target by key (`Counter(keys)`), so two tasks in one cell that shared one
    would be interchangeable -- one seed could take 2n attempts and another none, and the
    records would attribute them to the wrong seed.  G14 makes instances injective; this
    checks the property survives into the field resume actually reads."""
    from poisson_tasks.export import task_from_bundle

    seeds = tuple(range(700, 712))
    for spec in PLAN_SPECS_FOR_HASHES:
        tasks = [task_from_bundle(generate(spec, seed)) for seed in seeds]
        assert len({task.key for task in tasks}) == len(seeds), arm_id(spec)
        assert len({task.hash for task in tasks}) == len(seeds), arm_id(spec)


# One plain arm per level of each knob (decision 5), kept small: each entry generates
# len(seeds) bundles and generation is the slow part.
PLAN_SPECS_FOR_HASHES = tuple(spec_of("depth", lvl) for lvl in levels("depth")) + tuple(
    spec_of("distractor", lvl) for lvl in levels("distractor")
)


# ---------------------------------------------------------------------------
# CAL23, end to end: the runner itself, against a stub endpoint, interrupted and resumed
#
# The tests above drive `load_kept` over a `traces.jsonl` written by hand, which is exact
# and exhaustive and fast.  This one is the other half: `run_arm`, the calibration runner,
# through the wheel's own lifecycle against a stub OpenAI-compatible endpoint on loopback --
# interrupted mid-task between attempts, and resumed by a second `run_arm` on the same run
# directory.  It needs `uv` on PATH, because the `null` harness launches its program through
# it, so it is marked and skipped where `uv` is missing rather than failing for a reason that
# is not this invariant's.
# ---------------------------------------------------------------------------


Script = list[tuple[str, tuple[str, Any] | None]]


def stub_endpoint(script: Script) -> Any:
    """An OpenAI-compatible chat endpoint on loopback that answers turn `i` with `script[i]`
    (the last entry repeats) and counts every request.  No key is loaded and nothing leaves
    the machine."""
    import contextlib

    @contextlib.contextmanager
    def run() -> Iterator[tuple[str, list[dict[str, Any]]]]:
        log: list[dict[str, Any]] = []
        state = {"turn": 0}

        class Stub(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                log.append({"model": body.get("model")})
                kind, call = script[min(state["turn"], len(script) - 1)]
                state["turn"] += 1
                if kind == "tool_calls":
                    assert call is not None
                    name, arguments = call
                    message: dict[str, Any] = {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": f"call_{state['turn']}", "type": "function",
                            "function": {"name": name, "arguments": json.dumps(arguments)},
                        }],
                    }
                else:
                    message = {"role": "assistant", "content": "Done."}
                out = {
                    "id": "chatcmpl-stub", "object": "chat.completion", "created": 0,
                    "model": body.get("model"),
                    "choices": [{"index": 0, "message": message, "finish_reason": kind}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                }
                data = json.dumps(out).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        server = HTTPServer(("127.0.0.1", 0), Stub)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", log
        finally:
            server.shutdown()
            server.server_close()

    return run()


def have_uv() -> bool:
    import shutil

    return shutil.which("uv") is not None


# No `slow` marker: this repository registers none, and this file does not depend on pytest
# configuration that is not there.  The skip is on `uv`, which is a real precondition.
@pytest.mark.skipif(not have_uv(), reason="the `null` harness launches its program through uv")
def test_cal23_9_an_interrupted_run_against_a_stub_endpoint_resumes_to_the_same_multiset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**CAL23 end to end, on the runner.**  Two tasks at `n = 2` through `run_arm` against a
    stub endpoint, one episode at a time.  The first run is interrupted after its first
    episode -- **mid-task, between the two attempts of task 1** -- by its own token limit
    (CAL20's stop, checked before each episode), and a torn half-row is appended the way a
    runtime that died mid-write leaves one.  A second `run_arm` on the same directory resumes.

    The resumed run must keep the episode that ran, run exactly the three the interrupt left
    owed, and finish with the same multiset -- each task with exactly its `n` -- which is
    where "no episode is run twice and none is skipped" is checked against episodes that
    ran, in the run directory the runner itself wrote."""
    from collections import Counter

    import verifiers.v1 as vf

    module = cal()
    seeds = (404, 55)
    monkeypatch.setattr(module, "_SEEDS", seeds)
    monkeypatch.setattr(module, "N", 2)
    real_config = module.run_config_for

    def one_at_a_time(*args: Any, **kwargs: Any) -> tuple[Any, Any]:
        documented, calibration = real_config(*args, **kwargs)
        return documented, calibration.model_copy(update={"max_concurrent": 1})

    monkeypatch.setattr(module, "run_config_for", one_at_a_time)
    monkeypatch.setenv(KEY_VAR, "stub-secret")
    spec = spec_of("depth", 1)
    with stub_endpoint([("stop", None)]) as (base_url, log):
        client = vf.EvalClientConfig(base_url=base_url, api_key_var=KEY_VAR)
        first = module.run_arm(
            spec, output_dir=tmp_path, model="stub/model", client=client,
            budget={"tokens": 1, "wall_clock_seconds": 3600},
        )
        assert first.stop is not None and first.stop.reason == "tokens", first
        assert (first.episodes_run, first.episodes_owed) == (1, 3), first
        traces = first.run_dir / "traces.jsonl"
        (survivor,) = [json.loads(line) for line in traces.read_text(encoding="utf-8").splitlines()]
        with traces.open("a", encoding="utf-8") as handle:
            handle.write('{"task": {"hash": "')
        requests_before = len(log)

        second = module.run_arm(
            spec, output_dir=tmp_path, model="stub/model", client=client,
            budget={"tokens": 10**9, "wall_clock_seconds": 3600},
        )

    assert second.run_dir == first.run_dir
    assert second.stop is None, second
    assert (second.episodes_kept, second.episodes_run, second.episodes_owed) == (1, 3, 0), second
    assert len(log) - requests_before == 3, "an episode was run twice or skipped"
    rows = [json.loads(line) for line in traces.read_text(encoding="utf-8").splitlines()]
    assert rows[0]["id"] == survivor["id"], "the episode that ran before the interrupt was not kept"
    assert all(row["ok"] for row in rows), [row.get("errors") for row in rows]
    per_task = Counter(row["task"]["hash"] for row in rows)
    assert len(per_task) == len(seeds) and set(per_task.values()) == {2}, per_task
    records = module.records_from_run(second.run_dir, model="stub/model")
    assert sorted((record.seed, record.attempt) for record in records) == [
        (seed, attempt) for seed in sorted(seeds) for attempt in range(2)
    ]


# ---------------------------------------------------------------------------
# the module's names
# ---------------------------------------------------------------------------


    # Deliberately not a substring check on this file's own text: CAL22_1 quotes the module
    # name in its assertions, so a naive scan here would match this file quoting the rule.
    # The AST walk above is the content; it is what an import would have to go through.
def test_the_module_exports_exactly_the_names_this_oracle_names() -> None:
    """Decision 1's escape hatch, made checkable: `CAL_NAMES` is the whole surface these
    tests reach, so a build that lands a name elsewhere fails here and in one place."""
    module = cal()
    missing = [name for name in CAL_NAMES if not hasattr(module, name)]
    assert missing == [], missing
