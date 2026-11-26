"""What the reading's tests share: made-up version 2 records, a version 2 provenance block built
by the run path's own functions, the tables of spec section 5.1 typed by hand, and a copy of the
package in which a test sets the published cards or the status file and runs the package as a
user would.

The test files are `tests/test_d2_*.py`; each says in its own docstring which of Pair 2b's
invariants (D2.1 to D2.10, plan section 3.4) it pins.  Nothing here asserts anything.

Shapes decided here
-------------------
The spec says what the reading does and leaves its names to the tests.  These are the names the
build is held to; each is used in at least one test file.

**1. The measurement** (spec section 5) is a module of its own, `poisson_tasks.measurement`, as
`knob_probe` was the probe's:

* `DIALS`, the nine experimental dials in section 5.1's order; `DECISIONS` (dial to its decision
  contrast `(a, b)`), `CONTROLS` (dial to its control contrast, for the four dials that have one)
  and `REPORTED` (dial to the contrasts reported beside it, which decide nothing).
* The four statuses `MOVES`, `TOP_EASIER`, `DOES_NOT_MOVE`, `CANNOT_TELL` (the strings "moves",
  "top easier", "does not move", "cannot tell"), and the reasons a "cannot tell" carries,
  `REASONS`: "floor", "ceiling", "wide interval", "not run".
* `read_dial(dial, records, *, model, seeds=None, attempts=None) -> dict`: one dial on one model,
  from that model's records keyed by arm id, on the card's sixty seeds and five attempts unless
  `seeds` and `attempts` say otherwise.  It returns `dial`, `model`, `status`, `reason` (`None`
  unless the status is "cannot tell"), `base` and `top` (each `arm` and `strict`, the arm's strict
  pass@1 or `None` when it has no scored episode), `contrasts` (each `role`, one of "decision",
  "control", "reported"; `a`; `b`; `delta`, `a`'s strict pass@1 minus `b`'s; `low`; `high`;
  `meets`, the rule for "moves" met; `the_other_way`, the rule met in reverse) and `words`, the
  verdict in a sentence.
* `replication(bridge, card) -> list[dict]`: the bridge's replication check (spec section 2.4,
  Spec Knobs 11.3), one row per depth arm and predicate: `arm`, `predicate` ("strict" or
  "leaky"), `bridge`, `card` (each side's pass@1), `delta` (the bridge's less the card's),
  `low`, `high`, `drift`.
* `analyse(root) -> dict`: the outcome, from a `calibration/` folder: the current cards in
  `root/<model>/`, the bridge in `root/bridge/<model>/` and the archive in
  `root/generator-0/<model>/`.  It holds `rule_version`, `rule` (the rule in words), `generator`,
  `models` (one entry per current card: `id`, `name`, `role`, `run`), `knobs` (dial to `models`,
  model id to `read_dial`'s mapping, and `shipped`, whether the dial loses "experimental" by spec
  section 5.5), `bridge` (`None`, or the bridge's `models` and `knobs` alike) and `replication`
  (`replication`'s rows, or `None`).
* `render_outcome(outcome) -> str`, the outcome as a page; `status_block(outcome) -> dict`,
  `knob_status.json`'s `measured_0_5_0`; `write_status(outcome, path)`, which adds that block to a
  status file and changes nothing else in it.
* `python -m poisson_tasks.measurement analyse ROOT --into DIR` writes `outcome.json` and
  `outcome.md` into `DIR`; `analyse ROOT --check DIR` writes nothing and exits 0 when both files
  rebuild byte for byte, 4 when either differs.

**2. The version 2 card** is `poisson_tasks.card_v2`:

* `build(provenance, records, tallies) -> dict`, the card's artifact from its provenance block
  (`card_run.provenance_block`'s), its records and its instrument tally per arm.  It holds
  `card_version` (2), `provenance` (the block as given) and `dials`: dial name to its section, in
  the design's order of dials, the built-in dials first and then `landed` and `lagged`.  A
  section holds `own_tools` (whether its arms are on the tool file), `levels` (one row per arm of
  the dial, the plain levels in order and then the control arms: `arm`, `level`, `control`,
  `strict`, `strict_interval`, `leaky`, `leaky_interval`, `no_call_share`, `instrument_share`,
  `length_stop_share`, `model_calls`, `tokens`, `dollars`, `seconds`, and the dial's own columns
  by their record names), `columns` (the dial's own columns' record names), `adjacent` and
  `against_first` (rows of `a`, `b`, `delta` (`b`'s strict pass@1 less `a`'s: a level less the one
  before it, or less the first), `low`, `high`, `call`), `measurement` (`read_dial`'s mapping on the
  card's model, for the nine; `None` for the others) and, on spread only, `first_entry_code`
  (arm id to the share of its scored episodes for each code of `calibration.FIRST_ENTRY_CODES`).
* `render(artifact) -> str`, the card as a document; `write(artifact, path) -> Path`, its
  `artifact.json`, which `cards.recompute` compares a rebuilt card with.
* `card_run.build_artifact(folder)` is `build` over the folder's block, records and tallies.

**3. The published cards** (`poisson_tasks.cards`): `published(root=None)` lists the current
cards only, those in `<root>/<folder>/`; `archived(root=None)` lists the archive's, in
`<root>/generator-0/<folder>/`; neither lists `<root>/bridge/`.  `recompute` rebuilds a version 2
card as it rebuilds a generator-0 one.  `card --published --json` carries `cards` (the current
cards) and `archive`.

**4. The labels** (`poisson_tasks.arms`): `labels(status) -> Labels`, with `shipped` (the
generator's knob order), `experimental` (knob to its reason) and `recipes` (as `recipe_table`
gives them), computed from a status table as `knob_status()` returns it; `SHIPPED_KNOBS`,
`EXPERIMENTAL_KNOBS` and `RECIPES` are `labels(knob_status())`'s.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from poisson_tasks import calibration as cal

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src"
STATUS_FILE = SRC / "poisson_tasks" / "knob_status.json"

# ---------------------------------------------------------------------------
# the models
# ---------------------------------------------------------------------------

LUNA = "gpt-6-luna"
HAIKU = "claude-haiku-5-5"
QWEN = "Qwen/Qwen3.8-27B-FP8@c3a462cc3d38cf351f3b26cbd763469eeb74ef81"
NANO = "gpt-5-nano-2025-08-07"
CURRENT = (LUNA, HAIKU, QWEN)
"""The three current models whose cards count (spec section 5.5): Claude, OpenAI, open."""
SHORT = {LUNA: "gpt-6-luna", HAIKU: "claude-haiku-5-5", QWEN: "qwen3.8-27b-fp8", NANO: "gpt-5-nano"}
"""Each model's short name, as `cards.published()` names its card."""
FOLDER = {LUNA: "gpt-6-luna", HAIKU: "claude-haiku-5-5", QWEN: "qwen3.8-27b-fp8-c3a462cc",
          NANO: "gpt-5-nano-2025-08-07"}
"""Each model's card folder, as `card_run.card_folder_name` names it."""

BUILT_IN_HASH = "98cbd21dc912bed4dbde5398748b832aae4711c2096f0092c296eab77b52eac3"
OWN_HASH = "f01bcf327965f6c8c5351cc7c985b9e1bf6cf5caacbeb8fbba2cc06215886032"
GENERATOR_0_HASH = "3a379aa5bc4e2bc9e1d2c97357b2dfbcd4bc42e12d64e158fc2af1416c326fd4"
GENERATOR_3_HASH = "38a8db83a79c9d42059b77a3ef5ba018ec715fff9dcfda3c146ad27d8ba2921c"
"""The frozen generators of 0.5.0 (built-in "4", own tools "own-4"), the published cards'
generator 0, and 0.4.2's generator "3"."""
SHOWN = 12
"""How many characters of a hash a sentence shows (`provenance.SHOWN`)."""

ARCHIVE = ("gpt-5-nano-2025-08-07", "qwen3-8b-b968826d")
"""The generator-0 cards' folders."""
ARCHIVE_NAMES = {"gpt-5-nano", "qwen3-8b"}
ARCHIVE_SHA256 = {
    "40446353be3f9b4f349df674245e29029188ebee3b66936c1b5b9d4e31a7d6de",
    "a595d8b1bb4246162e94ec47cd81e026723f69337880fa30ab346e6800343361",
}
"""The two generator-0 cards' `artifact.json`, as shipped (`tests/test_pv_compare.py`)."""

# ---------------------------------------------------------------------------
# the design, typed from spec section 3.1 and the measurement's table, section 5.1
# ---------------------------------------------------------------------------

TABLE: dict[str, tuple[str, ...]] = {
    "depth": ("d1", "d2", "d3", "d5", "d8", "d1+h8", "d2+h5"),
    "similarity": ("s0", "s1", "s2", "s3"),
    "faults": ("f0", "f1", "f2", "f4", "f0+len(f4)"),
    "history": ("t0", "t300", "t600", "t1200", "t2400"),
    "block": ("k8", "k16", "k32", "k64", "k8+len(k64)"),
    "arguments": ("a2", "a4", "a6", "a8", "a2+len(a8)"),
    "shape": ("w1", "w2", "w4", "w1+len(w4)"),
    "spread": ("p1", "p2", "p4"),
    "timeouts": ("o0", "o1", "o2", "o4", "o0+len(o4)"),
    "ratelimits": ("r0", "r1", "r2", "r4", "r0+len(r4)"),
    "baddata": ("b0", "b1", "b2", "b3"),
    "landed": ("l0", "l1"),
    "lagged": ("g0", "g1"),
}
"""Every dial of the version 2 card and its arms, plain levels then controls."""
DIAL_ORDER = tuple(TABLE)
OWN_DIALS = ("landed", "lagged")
ARMS_OF = {dial: tuple(f"{dial}:{part}" for part in parts) for dial, parts in TABLE.items()}
ALL_ARMS = tuple(arm for arms in ARMS_OF.values() for arm in arms)


def plain_arms(dial: str) -> tuple[str, ...]:
    return tuple(arm for arm in ARMS_OF[dial] if "+" not in arm)


def control_arms(dial: str) -> tuple[str, ...]:
    return tuple(arm for arm in ARMS_OF[dial] if "+" in arm)


NINE = ("similarity", "block", "arguments", "spread", "timeouts", "ratelimits", "baddata",
        "landed", "lagged")
SHIPPED_THREE = ("faults", "history", "shape")
DECISIONS = {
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
CONTROLS = {
    "block": ("block:k8+len(k64)", "block:k64"),
    "arguments": ("arguments:a2+len(a8)", "arguments:a8"),
    "timeouts": ("timeouts:o0+len(o4)", "timeouts:o4"),
    "ratelimits": ("ratelimits:r0+len(r4)", "ratelimits:r4"),
}
REPORTED = {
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
"""Spec section 5.1, row by row: each dial's decision contrast, its control contrast where it has
one, and what is reported beside them and decides nothing."""

MOVES, TOP_EASIER, DOES_NOT_MOVE, CANNOT_TELL = "moves", "top easier", "does not move", "cannot tell"
STATUSES = (MOVES, TOP_EASIER, DOES_NOT_MOVE, CANNOT_TELL)
FLOOR_REASON, CEILING_REASON, WIDE, NOT_RUN = "floor", "ceiling", "wide interval", "not run"
REASONS = (FLOOR_REASON, CEILING_REASON, WIDE, NOT_RUN)
DELTA_STAR = 0.15
FLOOR = 0.15
CEILING = 0.85
RESAMPLES = 2000
BOOTSTRAP_SEED = 20260922

DIAL_COLUMNS = {
    "faults": ("gave_up_after_fault",),
    "timeouts": ("gave_up_after_fault",),
    "ratelimits": ("gave_up_after_fault",),
    "baddata": ("acted_on_bad_data", "read_again_after_bad"),
    "lagged": ("acted_on_bad_data", "read_again_after_bad", "duplicate_write"),
    "landed": ("retried_after_landed", "duplicate_write"),
    "history": ("first_request_prompt_tokens",),
}
"""Spec section 3.2's dial columns, by the record field each is read from (A2a's C2.3 table of
which dials' records carry which field): gave up after a fault; acted on bad data and read again
after a bad answer; retried after a landed timeout and duplicate write; and the median
first-request tokens."""
LEVEL_KEYS = ("arm", "level", "control", "strict", "strict_interval", "leaky", "leaky_interval",
              "no_call_share", "instrument_share", "length_stop_share", "model_calls", "tokens",
              "dollars", "seconds")
PAIR_KEYS = ("a", "b", "delta", "low", "high", "call")
CONTRAST_KEYS = ("role", "a", "b", "delta", "low", "high", "meets", "the_other_way")


def measurement() -> Any:
    import importlib

    return importlib.import_module("poisson_tasks.measurement")


def card_v2() -> Any:
    import importlib

    return importlib.import_module("poisson_tasks.card_v2")


def card_run() -> Any:
    import importlib

    return importlib.import_module("poisson_tasks.card_run")


def card_seeds(count: int = 60) -> tuple[int, ...]:
    return tuple(cal.seed_list())[:count]


def knob_of(arm: str) -> str:
    return arm.split(":", 1)[0]


def level_of(arm: str) -> int:
    return int(re.match(r"[a-z]+:[a-z](\d+)", arm).group(1))  # type: ignore[union-attr]


# ---------------------------------------------------------------------------
# made-up version 2 records
# ---------------------------------------------------------------------------


def _figures(arm: str, *, passed: bool) -> dict[str, Any]:
    """The dial columns an arm's record carries, as the run writes them (A2a's C2.3)."""
    dial, level = knob_of(arm), level_of(arm)
    out: dict[str, Any] = {}
    if dial in ("faults", "timeouts", "ratelimits") and level > 0:
        out["gave_up_after_fault"] = not passed
    if dial in ("baddata", "lagged") and level > 0:
        out["acted_on_bad_data"] = not passed
        out["read_again_after_bad"] = passed
    if dial == "landed" and level > 0:
        out["retried_after_landed"] = not passed
    if dial in OWN_DIALS:
        out["duplicate_write"] = False
    if dial == "spread":
        out["first_entry_code"] = "right" if passed else "filler"
    return out


def record(
    arm: str,
    seed: int,
    attempt: int,
    *,
    model: str = LUNA,
    passed: bool = False,
    label: str | None = None,
    calls: int = 2,
    leaky: bool | None = None,
    length_stops: int = 0,
    reasoning: int | None = 100,
    first_request: int = 1500,
    **override: Any,
) -> cal.EpisodeRecord:
    if label is None:
        label = "passed" if passed else "wrong_state"
    figures = _figures(arm, passed=label == "passed")
    figures.update(override)
    return cal.EpisodeRecord(
        task_id=f"{arm}/{seed}",
        arm_id=arm,
        model=model,
        seed=seed,
        attempt=attempt,
        strict=label == "passed",
        leaky=(label == "passed") if leaky is None else leaky,
        label=label,
        turns=calls + 1,
        sampled_calls=calls,
        prompt_tokens=1000,
        cached_input_tokens=200,
        completion_tokens=300,
        reasoning_tokens=reasoning,
        cost=None,
        episode_seconds=4.0 + attempt,
        model_seconds=3.0,
        harness_seconds=1.0,
        first_request_prompt_tokens=first_request,
        length_stops=length_stops,
        answer_models=(model,),
        **figures,
    )


def arm_records(
    arm: str,
    passes: int | Iterable[int],
    *,
    model: str = LUNA,
    seeds: Sequence[int] | None = None,
    attempts: int = 5,
    half: Iterable[int] = (),
    no_call: Iterable[int] = (),
    instrument: Iterable[tuple[int, int]] = (),
    cut: Iterable[int] = (),
    leaky_only: Iterable[int] = (),
) -> list[cal.EpisodeRecord]:
    """An arm's records on `seeds` (the card's sixty by default) at `attempts` attempts.  At the
    seed positions in `passes` (or the first `passes` of them) every attempt passes; at those in
    `half` the first attempt passes and the rest fail; at those in `no_call` every attempt fails
    without a tool call; at those in `leaky_only` every attempt fails strict and passes leaky; at
    those in `cut` every attempt had one model call cut at the completion cap; each
    `(position, attempt)` in `instrument` carries an instrument label.  Everything else fails
    with a wrong state."""
    chosen = list(card_seeds() if seeds is None else seeds)
    passing = set(range(passes)) if isinstance(passes, int) else set(passes)
    halves, silent, labelled = set(half), set(no_call), set(instrument)
    cuts, leaky = set(cut), set(leaky_only)
    out: list[cal.EpisodeRecord] = []
    for index, seed in enumerate(chosen):
        stops = 1 if index in cuts else 0
        for attempt in range(attempts):
            if (index, attempt) in labelled:
                out.append(record(arm, seed, attempt, model=model, label="api_error", calls=0,
                                  length_stops=0))
            elif index in passing or (index in halves and attempt == 0):
                out.append(record(arm, seed, attempt, model=model, passed=True,
                                  length_stops=stops))
            elif index in silent:
                out.append(record(arm, seed, attempt, model=model, calls=0, length_stops=stops))
            elif index in leaky:
                out.append(record(arm, seed, attempt, model=model, leaky=True,
                                  length_stops=stops))
            else:
                out.append(record(arm, seed, attempt, model=model, calls=1, length_stops=stops))
    return out


def design_records(
    passes: Mapping[str, int | Iterable[int]] | None = None,
    *,
    arms: Sequence[str] = ALL_ARMS,
    model: str = LUNA,
    seeds: Sequence[int] | None = None,
    attempts: int = 5,
    default: int = 30,
    options: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, list[cal.EpisodeRecord]]:
    """Every arm of `arms`, each passing on its first `passes[arm]` seed positions (`default`
    otherwise), so an arm that passes more passes on a superset of another's seeds.
    `options[arm]` is passed to that arm's `arm_records`."""
    given = dict(passes or {})
    extra = dict(options or {})
    return {
        arm: arm_records(arm, given.get(arm, default), model=model, seeds=seeds,
                         attempts=attempts, **dict(extra.get(arm, {})))
        for arm in arms
    }


def flat(records: Mapping[str, Sequence[cal.EpisodeRecord]]) -> list[cal.EpisodeRecord]:
    return [row for rows in records.values() for row in rows]


# ---------------------------------------------------------------------------
# a version 2 provenance block, made by the run path's own functions
# ---------------------------------------------------------------------------


def v2_block(
    *,
    model: str = LUNA,
    seeds: Sequence[int] | None = None,
    attempts: int = 5,
    arms: Sequence[str] | None = None,
    role: str = "card",
    decoding: Mapping[str, Any] | None = None,
    **replace: Any,
) -> dict[str, Any]:
    """A version 2 card's provenance block for a hosted model, built from a record
    (`card_run.card_record`) and a finished run's facts (`card_run.provenance_block`), as the
    driver builds them, with no model called.  `replace` sets top-level fields after it is
    built (a test's other decoding, cap or generator)."""
    run = card_run()
    design_arms = tuple(run.ARMS if arms is None else arms)
    design = run.Design(arms=design_arms, phase1_seeds=tuple(run.PHASE1_SEEDS),
                        seeds=tuple(card_seeds() if seeds is None else seeds), attempts=attempts)
    row = run.MODELS[model] if model in run.MODELS else run.MODELS[LUNA]
    chosen = dict(row.decoding if decoding is None else decoding)
    base_url = row.base_url
    host = base_url.split("//", 1)[1].split("/", 1)[0]
    record_ = run.card_record(
        design, model=model, role=role, base_url=base_url, decoding=chosen,
        command="python -m poisson_tasks.card_run run",
        extra={
            "model_entry": {"id": model, "endpoint_host": host, "input_rate": row.price.input,
                            "cached_input_rate": row.price.cached_input,
                            "output_rate": row.price.output},
            "serving": {"kind": "hosted", "endpoint_host": host, "api_surface": row.api_surface,
                        "provider": row.provider},
            "rate_read_date": row.price.read_on,
            "prompt_length_threshold": row.prompt_length_threshold,
        },
    )
    record_["invocations"] = [{"when": "2026-11-26T00:00:00Z", "model": model, "cap": row.cap,
                               "concurrency": 16, "design": "card-v2", "episodes_run": 1}]
    block: dict[str, Any] = run.provenance_block(
        record_,
        phase1={"passed": True, "episodes": len(design_arms) * 3, "spent": 0.0, "stops": [],
                "reasons": [], "length_stop_share": 0.0, "no_call_share": 0.0,
                "answer_models": [model], "instrument_failures": 0},
        run={"resumes": [], "reruns": [], "void_arms": [],
             "spend_by_arm": {arm: 0.0 for arm in design_arms}},
        answer_models=[model],
        first_call="2026-11-26T00:00:01Z",
        last_call="2026-11-26T01:00:00Z",
    )
    block.update(replace)
    return block


def tallies_of(records: Mapping[str, Sequence[cal.EpisodeRecord]]) -> dict[str, dict[str, int]]:
    """The instrument tally a run keeps: each arm's instrument-labelled episodes by label."""
    out: dict[str, dict[str, int]] = {}
    for arm, rows in records.items():
        for row in rows:
            if row.label in cal.INSTRUMENT_LABELS:
                out.setdefault(arm, {})
                out[arm][row.label] = out[arm].get(row.label, 0) + 1
    return out


def card_folder(
    where: Path,
    records: Mapping[str, Sequence[cal.EpisodeRecord]],
    block: Mapping[str, Any],
) -> Path:
    """A filed version 2 card: `artifact.json` (`card_v2.write` of `card_v2.build`), the records
    and the tally, in `where`, which is made."""
    where.mkdir(parents=True, exist_ok=True)
    tallies = tallies_of(records)
    rows = flat(records)
    artifact = card_v2().build(dict(block), rows, tallies)
    card_v2().write(artifact, where / "artifact.json")
    cal.write_records(rows, where / "episodes.jsonl")
    (where / "tallies.json").write_text(json.dumps(tallies, indent=2, sort_keys=True) + "\n",
                                        encoding="utf-8")
    return where


def archive_layout(root: Path) -> Path:
    """`root` as a `calibration/` folder after the archive move: the two generator-0 cards copied
    byte for byte into `root/generator-0/`."""
    for name in ARCHIVE:
        shutil.copytree(REPO / "calibration" / name, root / "generator-0" / name)
    return root


# ---------------------------------------------------------------------------
# a copy of the package, run as a user runs it
# ---------------------------------------------------------------------------


def package_copy(
    where: Path,
    *,
    cards: Path | None = None,
    status: Mapping[str, Any] | None = None,
) -> Path:
    """A copy of this checkout's two packages under `where`, with `cards` (a `calibration/`
    layout) as its `poisson_tasks/cards/` data, as the wheel carries it, and `status` as its
    `knob_status.json`.  Returns the folder to put on `PYTHONPATH`."""
    target = where / "pkg"
    for name in ("poisson_tasks", "poisson_tasks_own"):
        shutil.copytree(SRC / name, target / name,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    if cards is not None:
        shutil.copytree(cards, target / "poisson_tasks" / "cards")
    if status is not None:
        (target / "poisson_tasks" / "knob_status.json").write_text(
            json.dumps(status, indent=2) + "\n", encoding="utf-8")
    return target


def _env(pkg: Path) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if not key.startswith("POISSON_")}
    env["PYTHONPATH"] = str(pkg)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def python_in(pkg: Path, code: str, *, cwd: Path | None = None) -> Any:
    """Run `code` with the copy first on the import path, and return the JSON its last line of
    output prints."""
    done = subprocess.run([sys.executable, "-c", code], cwd=cwd or pkg.parent, env=_env(pkg),
                          capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stderr[-3000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def cli_in(pkg: Path, args: Sequence[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    """`poisson-tasks ARGS` from the copy, as a user runs it, in `cwd`."""
    return subprocess.run([sys.executable, "-m", "poisson_tasks", *args], cwd=cwd, env=_env(pkg),
                          capture_output=True, text=True, timeout=900)


# ---------------------------------------------------------------------------
# a status table with a measured block, made up
# ---------------------------------------------------------------------------


def entry(dial: str, status: str, *, model: str, reason: str | None = None,
          base: float = 0.6, top: float = 0.3) -> dict[str, Any]:
    """One dial on one model as `measured_0_5_0` holds it."""
    a, b = DECISIONS.get(dial, (f"{dial}:base", f"{dial}:top"))
    delta = round(base - top, 4)
    contrasts = [{"a": a, "b": b, "role": "decision", "delta": delta,
                  "interval": [round(delta - 0.08, 4), round(delta + 0.08, 4)],
                  "meets": status == MOVES}]
    if dial in CONTROLS:
        c, d = CONTROLS[dial]
        contrasts.append({"a": c, "b": d, "role": "control", "delta": delta,
                          "interval": [round(delta - 0.08, 4), round(delta + 0.08, 4)],
                          "meets": status == MOVES})
    return {"status": status, "reason": reason, "base": {"arm": a, "strict": base},
            "top": {"arm": b, "strict": top}, "contrasts": contrasts,
            "generator": BUILT_IN_HASH, "run": FOLDER[model]}


def _split(found: str | tuple[str, str]) -> tuple[str, str | None]:
    return (found, None) if isinstance(found, str) else (found[0], found[1])


def _cell(dial: str, status: str, reason: str | None, model: str) -> dict[str, Any]:
    if status == MOVES:
        return entry(dial, status, model=model, base=0.7, top=0.3)
    if status == TOP_EASIER:
        return entry(dial, status, model=model, base=0.3, top=0.7)
    if status == DOES_NOT_MOVE:
        return entry(dial, status, model=model, base=0.5, top=0.5)
    return entry(dial, status, model=model, reason=reason or WIDE, base=0.5, top=0.4)


def loses_experimental(per_model: Mapping[str, str | tuple[str, str]]) -> bool:
    """Spec section 5.5, ruling 18, read by hand: it moves on at least one of the three current
    models and is easier at its top on none."""
    statuses = [_split(per_model[model])[0] for model in CURRENT if model in per_model]
    return MOVES in statuses and TOP_EASIER not in statuses


def measured_status(
    statuses: Mapping[str, Mapping[str, str | tuple[str, str]]],
    *,
    bridge: Mapping[str, str | tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """The package's status file as the probe left it, with a `measured_0_5_0` block whose dials
    read as `statuses` says: dial to model to a status, or to a status and its reason.  `bridge`
    is dial to the bridge's status.  A dial's `shipped` is section 5.5's rule, and true for the
    three shipped by the probe whatever they read (ruling 19)."""
    table: dict[str, Any] = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    table.pop("measured_0_5_0", None)
    knobs: dict[str, Any] = {}
    for dial, per_model in statuses.items():
        knobs[dial] = {
            "shipped": dial in SHIPPED_THREE or loses_experimental(per_model),
            "models": {model: _cell(dial, *_split(per_model[model]), model)
                       for model in CURRENT if model in per_model},
        }
    block: dict[str, Any] = {
        "rule_version": "0.5.0",
        "rule": "made up for a test",
        "generator": BUILT_IN_HASH,
        "models": {model: {"name": SHORT[model], "role": "card", "run": FOLDER[model]}
                   for model in CURRENT},
        "knobs": knobs,
        "bridge": None,
    }
    if bridge is not None:
        block["bridge"] = {
            "models": {NANO: {"name": SHORT[NANO], "role": "bridge", "run": FOLDER[NANO]}},
            "knobs": {dial: {"models": {NANO: _cell(dial, *_split(found), NANO)}}
                      for dial, found in bridge.items()},
        }
    table["measured_0_5_0"] = block
    return table


# ---------------------------------------------------------------------------
# reading what was rendered
# ---------------------------------------------------------------------------

HEADING = re.compile(r"^(#+)\s+(.*)$")


def _titled(words: str, title: str) -> bool:
    return (words == title or words.startswith(title + " ") or words.startswith(title + ":")
            or words.startswith(title + ","))


def section(document: str, title: str) -> str:
    """The text under every heading whose words are `title` or start with it (`` `title` `` and
    `title:` too), each up to the next heading of the same depth or shallower, joined."""
    lines = document.splitlines()
    parts: list[str] = []
    start, depth = None, 0
    for index, line in enumerate(lines):
        found = HEADING.match(line)
        if found is None:
            continue
        if start is not None and len(found.group(1)) <= depth:
            parts.append("\n".join(lines[start:index]))
            start = None
        words = found.group(2).strip().strip("`").strip()
        if start is None and _titled(words, title):
            start, depth = index, len(found.group(1))
    if start is not None:
        parts.append("\n".join(lines[start:]))
    assert parts, f"no heading {title!r} in the document"
    return "\n\n".join(parts)


def three(value: float) -> str:
    """A figure as the cards print it: three decimals, the minus sign either way."""
    return f"{abs(value):.3f}"


NUMBER = re.compile(r"(?<![\w.])[-−]?\d+(?:\.\d+)?(?![\w.])")
ARM_ID = re.compile(r"\b[a-z]+:[a-z]\d+(?:\+[a-z(]+\d+\)?)?(?:@k\d+)?\b")


def facts(text: str) -> list[str]:
    """The numbers and arm ids a text holds, as a multiset (sorted list)."""
    return sorted([*NUMBER.findall(text.replace("−", "-")), *ARM_ID.findall(text)])


def contains_multiset(big: Sequence[str], small: Sequence[str]) -> list[str]:
    """What of `small` is not in `big`, counting repeats."""
    pool: dict[str, int] = {}
    for item in big:
        pool[item] = pool.get(item, 0) + 1
    missing = []
    for item in small:
        if pool.get(item, 0):
            pool[item] -= 1
        else:
            missing.append(item)
    return missing
