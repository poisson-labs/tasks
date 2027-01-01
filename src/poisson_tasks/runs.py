"""Runs: what a plan will cost, the folder it runs in, and the run itself, with its cap, its
ledger, Ctrl-C, the start-up watchdog and the failure-streak stop.

The library side of `poisson-tasks run`.  The CLI shows the estimate, asks, and prints
the result; everything it shows comes from here.  `tests/test_fd3_*.py` say what each name does.

**The order a run takes**: `config.resolve_plan`, then `find_run`, then the free key
check (`providers.check_key`), then `estimate`; nothing is sent to the model before `run_plan`.

**The estimate** is read from the published cards' records: the card whose records
name the plan's model (matched without its `@revision`), else model A's, or the one `reference`
names.  The cards are the ones `cards.published()` lists, by their model's short name: inside
the installed package, and in a checkout the `calibration/` folder beside its source.  This
module keeps no table of them.

**The run folder** is `runs/<preset>-<model>/`, then `-2`, `-3`, with no hash in its
name.  It holds `plan.json` (the resolved plan and its `plan_hash`, by which the folder that holds
a plan is found), `spend.jsonl` (the ledger: one line per episode that ended), `run.log`,
`produced_by.jsonl` (what produced the run: one line per segment that dispatched episodes, written
before its first request; `provenance` says what it holds), and one wheel run folder per arm,
named as `calibration.run_arm` names it (`depth-d1/`).  `find_run` only reads: whether a folder
is complete is read off the whole, well-formed `ok` rows of each arm's `traces.jsonl`, never by
asking the wheel's resume, which rewrites the file.

**The cap is a bound**: the final spend is at most the cap plus the cost of the model
calls in flight when it was reached.  Model calls pass through verifiers' interception server in
the run's own process (`EvalClient.get_response`), so the run checks the cap before each call,
and the bound is c calls at concurrency c.  Before an episode is dispatched, the measured spend
plus a reservation for each episode in flight must stay within the cap; the reservation is the
largest episode this folder has seen, and before any, the published card's 95th percentile for
the arm.  A call the cap refuses ends its episode: that episode is not recorded, not an
instrument failure and owed again, and what its earlier calls cost goes in the ledger.

**The ledger** is this package's own file and is append only: a torn last line, left by a process
that died while writing it, is dropped when the ledger is opened, and every whole line keeps its
bytes.  A run in flight is accounted call by call, and the ledger's total plus the calls in flight
is what the cap is checked against, so the cap holds the folder's total across every `run`.

**Ctrl-C**: the first interrupt stops dispatching and gives the episodes in flight up
to 10 seconds to finish and be recorded; a second stops at once, and `run_plan` then raises
`KeyboardInterrupt` once nothing it started is running.  Both reach the run through the event
loop's own signal handler, installed for the run's length when the run is in the main thread.

**Stops**: the spend or token cap; the provider out of credit; five episodes in a row
failed before any was scored, and a run whose every episode failed is never done; and no model
call and no finished episode within the watchdog's limit, which stops the run and whatever it
started, quoting the last lines of `run.log`.

**The key** never shows, and nothing else is masked.  A key's public prefix, the one every key of
its kind starts with (`sk-proj-`), is not secret; what follows it is the secret part.  Where a
provider can put the key, the texts that can carry it, every run of four or more characters of the
secret part is masked: each provider error a trace records (its message and its traceback), the
first error the run reports, and every line of `run.log`.  Every other byte of a trace line is the
wheel's own, as the run produced it, even where it happens to share characters with the key (the
tasks' item codes hold `-pro`, as every `sk-proj-` key does).  A run of twelve or more characters of
the secret part is the key's: no text a run makes for itself holds one by chance, so a trace line
that holds one anywhere else is masked there too, string by string, and stays JSON.

**The machine**: the harness's environment carries `PIP_REQUIRE_VIRTUALENV=1` and
`UV_NO_MODIFY_PATH=1`, set in this process for the run's length.  This process's soft limit on
open files is raised as far as the hard limit allows for the run's length too, and a run that
needs more open files than that is refused before anything is written (`_open_files`).

**The harness's packages**: verifiers 0.3.1 prepares each harness program in an environment of its
own (`uv sync --script`), from the program's own declared requirements, which bound neither
`httpx` nor `httpx2`; a pin in the user's environment never reaches it.  A package released later
than the run's tools were checked against can break every episode (httpx2 2.17.0 refuses the
`httpx.Timeout` the null harness hands its client).  So the harness's `uv` is handed
`UV_EXCLUDE_NEWER=HARNESS_EXCLUDE_NEWER` for the run's length, and resolves only packages released
before that date, unless the user's environment already sets `UV_EXCLUDE_NEWER` to a value that
is not empty, which is left as it is.  The cutoff moves forward only in a release whose checks
pass at the later date.  `calibration.run_arm` and `calibration.run_cell` run in the same
harness environment (`_harness_environment`).

**The uv the harness runs on**: verifiers 0.3.1's bootstrap ensures the *latest* uv before the
first episode of every process, and with pip kept out of the user site (`PIP_REQUIRE_VIRTUALENV`,
so that its branch does not depend on the first `pip` on the `PATH`) that
meant astral's installer was fetched on every run, with a uv already installed, and replaced it.
For the run's length the bootstrap is the same text with a guard in front of it
(`guard_uv_bootstrap`): a uv that takes `--script` in `uv sync` and in `uv python find`, the two
commands the harness runs, is used as it is, and the bootstrap runs only without one.  Measured
2026-11-07: `uv sync --script` is in 0.6.0, `uv python find --script` in 0.6.10, so uv 0.6.10 or
later is what a run uses when it finds it, and the plan's `harness` line says so.

**A plan on the user's own tools** runs the same way: its eval config
names the taskset `poisson-tasks-own` and carries the plan's `own` whole, its `plan.json` holds
`own`, its tasks are the own-tools generator's, and its estimate scales the published card's
per-call figures by each task's block over the built-in block.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import functools
import json
import logging
import os
import re
import signal
import statistics
import threading
from collections import Counter
from collections.abc import AsyncIterator, Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from poisson_tasks import _wheel, calibration, cards
from poisson_tasks.arms import split_prefix
from poisson_tasks.config import Plan, PriceConfig, plan_hash
from poisson_tasks.knobs import ArmSpec, arm_id
from poisson_tasks.providers import _secret_part

__all__ = [
    "Estimate",
    "estimate",
    "RunFolder",
    "find_run",
    "RunResult",
    "run_plan",
    "SpendLedger",
    "verifiers_config",
    "own_bundles",
]

_logger = logging.getLogger(__name__)

_PLAN_FILE = "plan.json"
_LEDGER_FILE = "spend.jsonl"
_LOG_FILE = "run.log"
_TRACES_FILE = calibration.TRACES_FILE
_NOT_SENT = "not sent"
_GRACE_SECONDS = 10.0
"""How long the first Ctrl-C lets the episodes in flight finish."""
_CHILD_WAIT_SECONDS = 5.0
"""How long a run, as it ends, waits for the child processes it started to be reported ended,
before it closes them and again after (`_children_closed`)."""
_STREAK = 5
"""Failed episodes in a row, before any was scored, that stop a run."""
_LOG_TAIL_LINES = 20
_MASK = "****"
_MASKED_RUN = 4
"""In a text that can carry the key, a run of this many characters of its secret part is masked."""
_KEY_RUN = 12
"""A run of this many characters of the key's secret part is the key's, wherever it is."""
_RESERVATION_QUANTILE = 0.95

_EPS = 1e-12

HARNESS_EXCLUDE_NEWER = "2026-11-30T12:00:00Z"
"""The harness's `uv` resolves no package released after this time (`UV_EXCLUDE_NEWER`), unless
the user's environment sets its own cutoff."""
_EXCLUDE_NEWER_VAR = "UV_EXCLUDE_NEWER"


# ---------------------------------------------------------------------------
# the estimate
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Estimate:
    """What a plan is expected to cost, from a published card's records.

    `episodes` = arms × seeds × attempts; `calls_min` sums each task's reference turns (its
    reference solution's tool calls and a reply) over the plan's tasks and attempts;
    `calls_at_cap` = episodes × the turn cap; `calls_expected`, `tokens_expected` and
    `dollars_expected` are the card's per-arm means (over every record of the arm) times the
    plan's counts, the dollars at the plan's prices through `calibration.dollars`, `None`
    without a price.  `source` is the card's short name (`gpt-5-nano` or `qwen3-8b`), and
    `same_model` says whether that card measured the plan's model.
    """

    episodes: int
    calls_min: int
    calls_expected: float
    calls_at_cap: int
    tokens_expected: float
    dollars_expected: float | None
    source: str
    same_model: bool


def _published() -> dict[str, Path]:
    """The published cards' folders by their short names, as
    `cards.published()` lists them."""
    return {card.name: card.folder for card in cards.published()}


@functools.cache
def _card_records(name: str) -> tuple[Any, ...]:
    """Every record of the published card `name`, read once per process.  A name that is not a
    published card's is a `ValueError` of one line naming the cards there are; an install with
    no published card at all, or one whose card has lost its records, is a `FileNotFoundError`
    of one line."""
    held = _published()
    if name not in held:
        if not held:
            raise FileNotFoundError(
                "this install holds no published card to estimate from; reinstall the package"
            )
        raise ValueError(f"{name!r} is not a published card; the cards are " + ", ".join(held))
    path = held[name] / calibration.RECORDS_FILE
    if not path.is_file():
        raise FileNotFoundError(
            f"the published {name} card's records are not in this install (looked for {path}); "
            "reinstall the package"
        )
    return tuple(calibration.read_records(path))


def _card_model(records: Sequence[Any]) -> str:
    """The model a card measured, without its `@revision`."""
    return str(records[0].model).split("@", 1)[0]


def _card_for(model: str) -> str:
    """The published card of `model`, or model A's card for a model no card measured (the first
    card listed when none measured model A either)."""
    names = list(_published())
    if not names:
        raise FileNotFoundError(
            "this install holds no published card to estimate from; reinstall the package"
        )
    measured = {name: _card_model(_card_records(name)) for name in names}
    for name in names:
        if measured[name] == model:
            return name
    for name in names:
        if measured[name] == calibration.MODEL_A:
            return name
    return names[0]


def _figures(row: Any) -> dict[str, int]:
    return {
        "prompt_tokens": int(row.prompt_tokens),
        "cached_input_tokens": int(row.cached_input_tokens),
        "completion_tokens": int(row.completion_tokens),
    }


def _rates(price: PriceConfig | None) -> dict[str, float] | None:
    if price is None:
        return None
    return {
        "input_rate": float(price.input),
        "cached_input_rate": float(price.cached_input),
        "output_rate": float(price.output),
    }


def _arm_records(records: Sequence[Any], spec: ArmSpec, card: str) -> list[Any]:
    """The card's records of an arm, matched by the arm's id: a leaky arm, or one at another
    generator version, is estimated from the card's arm of the same id."""
    rows = [row for row in records if row.arm_id == arm_id(spec)]
    if not rows:
        raise ValueError(f"the {card} card has no records of the arm {arm_id(spec)}")
    return rows


def _reference_turns(spec: ArmSpec, seed: int) -> int:
    """A task's structural minimum of model calls: its reference solution's tool calls and
    the reply that ends the episode."""
    from poisson_tasks.tasks import generate

    return len(generate(spec, seed).reference_calls) + 1


def estimate(plan: Plan, *, reference: str | None = None) -> Estimate:
    """The plan's estimate, from the published card of the plan's model (matched without the
    card's `@revision`), else model A's; or from the card `reference` names.  A name that is not
    a published card's is a `ValueError`.  Opens no socket and writes no file."""
    name = reference if reference is not None else _card_for(plan.model.name)
    records = _card_records(name)
    rates = _rates(plan.model.price)
    per_task = len(plan.seeds) * plan.attempts
    episodes = len(plan.arms) * per_task
    if plan.own is not None:
        return _own_estimate(plan, name, records, rates, episodes)
    calls_min = (
        sum(_reference_turns(spec, seed) for spec in plan.arms for seed in plan.seeds)
        * plan.attempts
    )
    calls = tokens = dollars = 0.0
    for spec in plan.arms:
        rows = _arm_records(records, spec, name)
        calls += statistics.fmean(row.turns for row in rows) * per_task
        tokens += statistics.fmean(sum(_figures(row).values()) for row in rows) * per_task
        if rates is not None:
            each = [calibration.dollars(_figures(row), rates) or 0.0 for row in rows]
            dollars += statistics.fmean(each) * per_task
    return Estimate(
        episodes=episodes,
        calls_min=calls_min,
        calls_expected=calls,
        calls_at_cap=episodes * plan.max_model_calls,
        tokens_expected=tokens,
        dollars_expected=dollars if rates is not None else None,
        source=name,
        same_model=_card_model(records) == plan.model.name,
    )


def _own_estimate(
    plan: Plan, name: str, records: Sequence[Any], rates: Mapping[str, float] | None, episodes: int
) -> Estimate:
    """The estimate of a plan on the user's own tools: per model call, the
    published card's mean figures over all its records (prompt, cached input and completion tokens,
    each summed and divided by the card's model calls); per task, its reference turns (the reference
    calls and the reply) times those figures, the prompt and the cached input scaled by the task's
    block tokens over the built-in block's (the tools of `depth:d1` at the first published seed,
    both as JSON in the reference tokenizer), the output not scaled; the dollars at the plan's
    prices; summed over the plan's tasks and attempts."""
    from poisson_tasks.arms import arm_from_id
    from poisson_tasks.tasks import generate
    from poisson_tasks.tokenizer import count_tokens

    fields = ("prompt_tokens", "cached_input_tokens", "completion_tokens")
    card_calls = sum(int(row.turns) for row in records)
    per_call = {
        field: (sum(float(getattr(row, field)) for row in records) / card_calls if card_calls
                else 0.0)
        for field in fields
    }
    built_in = count_tokens(
        json.dumps(list(generate(arm_from_id("depth:d1"), calibration.seed_list()[0]).tools))
    )
    calls = tokens = dollars = 0.0
    calls_min = 0
    for spec in plan.arms:
        for bundle in own_bundles(plan, spec, plan.seeds):
            turns = len(bundle.reference_calls) + 1
            scale = count_tokens(json.dumps(list(bundle.tools))) / built_in
            figures = {
                field: per_call[field] * turns * (scale if field in fields[:2] else 1.0)
                for field in fields
            }
            calls_min += turns * plan.attempts
            calls += turns * plan.attempts
            tokens += sum(figures.values()) * plan.attempts
            if rates is not None:
                dollars += (calibration.dollars(figures, rates) or 0.0) * plan.attempts
    return Estimate(
        episodes=episodes,
        calls_min=calls_min,
        calls_expected=calls,
        calls_at_cap=episodes * plan.max_model_calls,
        tokens_expected=tokens,
        dollars_expected=dollars if rates is not None else None,
        source=name,
        same_model=_card_model(records) == plan.model.name,
    )


def _reservation(plan: Plan, spec: ArmSpec) -> tuple[float, int]:
    """What one episode of `spec` is reserved before any episode of the folder has been seen:
    the published card's 95th percentile of the arm's episodes, in dollars at the plan's prices
    (zero without a price) and in tokens.  Without the card's records (an install
    the cards do not ship in yet) nothing is reserved, which `run.log` says; the cap's bound
    still holds, call by call."""
    try:
        card = _card_for(plan.model.name)
        # An arm on the user's own tools has no published records of its own: every record of
        # the card stands in for it.
        rows = (list(_card_records(card)) if plan.own is not None
                else _arm_records(_card_records(card), spec, card))
    except (OSError, ValueError) as reason:
        _logger.warning("no reservation before the first episode of %s: %s", arm_id(spec), reason)
        return 0.0, 0
    rates = _rates(plan.model.price)
    tokens = sorted(sum(_figures(row).values()) for row in rows)
    dollars = 0.0
    if rates is not None:
        each = sorted(calibration.dollars(_figures(row), rates) or 0.0 for row in rows)
        dollars = calibration._quantile(each, _RESERVATION_QUANTILE)
    return dollars, int(calibration._quantile(tokens, _RESERVATION_QUANTILE))


# ---------------------------------------------------------------------------
# the run folder
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class RunFolder:
    """Where a plan runs.  `status` is `"new"`, `"resume"` or `"complete"`.  For a new folder
    made because the plan changed, `changed` names the plan's fields that differ from the folder
    `previous` names (out of `arms`, `generator_version`, `seeds`, `attempts`, `model`,
    `base_url`, `decoding` and `max_model_calls`); otherwise `changed` is empty and `previous`
    is `None`."""

    path: Path
    name: str
    status: str
    changed: tuple[str, ...] = ()
    previous: str | None = None


_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _safe(model: str) -> str:
    """A model's name as one folder-safe path component: every run of characters a path or a
    shell reads specially becomes one `-`, and the name starts with a letter or a digit."""
    name = _UNSAFE.sub("-", model)
    name = re.sub(r"-{2,}", "-", name).strip("-.")
    return name or "model"


def _base_name(plan: Plan) -> str:
    prefix = split_prefix(plan.arms[0].split) if plan.arms else ""
    return f"{prefix}{plan.preset}-{_safe(plan.model.name)}"


def _plan_document(plan: Plan) -> dict[str, Any]:
    """`plan.json`: the resolved plan as JSON, and its hash; `own` when the plan is on the user's
    own tools."""
    model = dataclasses.asdict(plan.model)
    held: dict[str, Any] = {
        "preset": plan.preset,
        "arms": [dataclasses.asdict(spec) for spec in plan.arms],
        "seeds": list(plan.seeds),
        "attempts": plan.attempts,
        "model": model,
        "decoding": dict(plan.decoding),
        "max_model_calls": plan.max_model_calls,
    }
    if plan.own is not None:
        held["own"] = dict(plan.own)
    return {"plan": held, "plan_hash": plan_hash(plan)}


def _read_plan(folder: Path) -> dict[str, Any] | None:
    """The plan a folder holds, or `None` for a folder with no well-formed `plan.json`."""
    path = folder / _PLAN_FILE
    try:
        held = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if (
        not isinstance(held, dict)
        or not isinstance(held.get("plan_hash"), str)
        or not isinstance(held.get("plan"), dict)
    ):
        return None
    return held


def _written_at(folder: Path) -> int:
    try:
        return (folder / _PLAN_FILE).stat().st_mtime_ns
    except OSError:
        return 0


def _changes(old: Mapping[str, Any], new: Mapping[str, Any]) -> tuple[str, ...]:
    """The plan's fields that moved its identity between two `plan.json` documents, by name,
    with an arm's generator version named on its own."""

    def strip(arms: Any) -> list[dict[str, Any]]:
        return [
            {key: value for key, value in dict(arm).items() if key != "generator_version"}
            for arm in arms
        ]

    def versions(arms: Any) -> set[Any]:
        return {dict(arm).get("generator_version") for arm in arms}

    out: list[str] = []
    if strip(old["arms"]) != strip(new["arms"]):
        out.append("arms")
    if versions(old["arms"]) != versions(new["arms"]):
        out.append("generator_version")
    if list(old["seeds"]) != list(new["seeds"]):
        out.append("seeds")
    if old["attempts"] != new["attempts"]:
        out.append("attempts")
    if old["model"]["name"] != new["model"]["name"]:
        out.append("model")
    if old["model"]["base_url"] != new["model"]["base_url"]:
        out.append("base_url")
    if dict(old["decoding"]) != dict(new["decoding"]):
        out.append("decoding")
    if old["max_model_calls"] != new["max_model_calls"]:
        out.append("max_model_calls")
    return tuple(out)


def _task_keys(spec: ArmSpec, seeds: Sequence[int], plan: Plan) -> list[str]:
    """The id of each task of an arm, which every row of the task's episodes carries as its key.
    Read from the tasks themselves, so what a folder holds is known without verifiers."""
    from poisson_tasks.tasks import generate

    if plan.own is not None:
        return [str(bundle.task_id) for bundle in own_bundles(plan, spec, seeds)]
    return [str(generate(spec, seed).task_id) for seed in seeds]


def own_bundles(plan: Plan, spec: ArmSpec, seeds: Sequence[int]) -> list[Any]:
    """The tasks of an arm of a plan on the user's own tools, one per seed."""
    from poisson_tasks.config import plan_flows, plan_toolset
    from poisson_tasks.own import generator

    assert plan.own is not None
    toolset = plan_toolset(plan)
    flows = plan_flows(plan)
    intents = {str(k): str(v) for k, v in dict(plan.own["intents"]).items()}
    return [generator.generate(toolset, spec, seed, intents=intents, flows=flows) for seed in seeds]


def _kept_rows(arm_folder: Path) -> Counter[str]:
    """The episodes an arm's `traces.jsonl` keeps, per task id: the lines that parse, the last
    one with its line end or without it, and ended well.  A line cut off is owed again, as the
    resume owes it."""
    kept: Counter[str] = Counter()
    path = arm_folder / _TRACES_FILE
    if not path.exists():
        return kept
    for line in path.read_bytes().splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict) or not row.get("ok"):
            continue
        task = row.get("task")
        if isinstance(task, dict) and isinstance(task.get("key"), str):
            kept[task["key"]] += 1
    return kept


def _kept(plan: Plan, folder: Path) -> int:
    """The episodes a resume of `plan` in `folder` keeps: per task, at most the attempts."""
    kept = 0
    for spec in plan.arms:
        rows = _kept_rows(folder / calibration._run_dir_name(spec))
        for key in _task_keys(spec, plan.seeds, plan):
            kept += min(rows[key], plan.attempts)
    return kept


def _total(plan: Plan) -> int:
    return len(plan.arms) * len(plan.seeds) * plan.attempts


def _status(plan: Plan, folder: Path) -> str:
    return "complete" if _kept(plan, folder) >= _total(plan) else "resume"


def find_run(
    plan: Plan,
    runs_dir: str | os.PathLike[str],
    *,
    again: bool = False,
    name: str | None = None,
) -> RunFolder:
    """The folder of `runs_dir` that holds `plan`, found by the `plan_hash` in each folder's
    `plan.json` (the newest when several do), or a new one: `<preset>-<model>` with the model
    made folder-safe, then the next free `-2`, `-3`.  `again` makes a new folder even when one
    holds the plan.  `name` takes the folder of that name, and refuses (`ValueError`) a name
    that holds another plan, a name nothing holds, and one that is not a folder's name.  Reads
    only: makes no folder and changes no byte."""
    root = Path(runs_dir)
    wanted = plan_hash(plan)
    if name is not None:
        if not name or "/" in name or "\\" in name or name in (".", ".."):
            raise ValueError(f"{name} is not the name of a folder in {root}")
        folder = root / name
        held = _read_plan(folder) if folder.is_dir() else None
        if held is None:
            raise ValueError(f"there is no run folder named {name} in {root}")
        if held["plan_hash"] != wanted:
            raise ValueError(
                f"the run folder {name} holds another plan; leave --run out to find this "
                "plan's folder"
            )
        return RunFolder(path=folder, name=name, status=_status(plan, folder))

    holders: list[tuple[tuple[int, str], Path]] = []
    others: list[tuple[tuple[int, str], Path]] = []
    if root.is_dir():
        for child in sorted(root.iterdir()):
            if not child.is_dir():
                continue
            held = _read_plan(child)
            if held is None:
                continue
            others.append(((_written_at(child), child.name), child))
            if held["plan_hash"] == wanted:
                holders.append(((_written_at(child), child.name), child))
    if holders and not again:
        folder = max(holders)[1]
        return RunFolder(path=folder, name=folder.name, status=_status(plan, folder))

    base = _base_name(plan)
    new = base
    suffix = 2
    while (root / new).exists():
        new = f"{base}-{suffix}"
        suffix += 1
    changed: tuple[str, ...] = ()
    previous: str | None = None
    if others and not again:
        newest = max(others)[1]
        previous = newest.name
        held = _read_plan(newest)
        if held is not None:
            changed = _changes(held["plan"], _plan_document(plan)["plan"])
    return RunFolder(path=root / new, name=new, status="new", changed=changed, previous=previous)


# ---------------------------------------------------------------------------
# the ledger
# ---------------------------------------------------------------------------


def _never_said(folder: Path) -> int:
    """How many answers of the folder's kept episodes did not say what they used, read from the
    rows themselves (`calibration._answers_without_usage` is the same of a loaded one)."""
    count = 0
    for path in folder.glob("*/" + _TRACES_FILE):
        for line in path.read_bytes().splitlines():
            try:
                row = json.loads(line)
                count += sum(1 for trace in row["traces"] for call in trace["calls"]
                             if call.get("error") is None and not _wheel.says_usage(
                                 call.get("usage")))
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
    return count


class SpendLedger:
    """A run folder's `spend.jsonl`: one JSON line per episode that ended, with `arm`, `seed`,
    `attempt`, `tokens` (prompt, cached input and completion tokens) and `dollars` (`null`
    without a price).  A torn last line is dropped when the ledger is opened.

    Tokens and dollars are only ever what the endpoint reported.  Where it did not say what a call
    used, the line says how many such calls there were: `answers_without_usage`, the answers that
    came with none, and `calls_broken_off`, the calls that ended before they said.  A line with
    none has neither key.  With either, the totals are the least that was spent.

    An earlier Tasks wrote no such count, so a folder whose kept episodes hold more answers with no
    usage than its lines say is counted by its episodes."""

    def __init__(self, folder: str | os.PathLike[str], *, price: PriceConfig | None) -> None:
        self.path = Path(folder) / _LEDGER_FILE
        self._rates = _rates(price)
        self._lines: list[dict[str, Any]] = []
        self._not_written = 0
        if not self.path.exists():
            return
        raw = self.path.read_bytes()
        good = 0
        for piece in raw.splitlines(keepends=True):
            if not piece.endswith(b"\n"):
                break
            try:
                line = json.loads(piece)
            except ValueError:
                break
            if not isinstance(line, dict):
                break
            self._lines.append(line)
            good += len(piece)
        if good != len(raw):
            with self.path.open("r+b") as handle:
                handle.truncate(good)
        self._not_written = max(0, _never_said(Path(folder)) - self.answers_without_usage)

    def lines(self) -> list[dict[str, Any]]:
        return [dict(line) for line in self._lines]

    @property
    def total_dollars(self) -> float | None:
        if self._rates is None:
            return None
        return float(sum(float(line["dollars"] or 0.0) for line in self._lines))

    @property
    def total_tokens(self) -> int:
        return sum(int(line.get("tokens") or 0) for line in self._lines)

    @property
    def answers_without_usage(self) -> int:
        written = sum(int(line.get("answers_without_usage") or 0) for line in self._lines)
        return written + self._not_written

    @property
    def calls_broken_off(self) -> int:
        return sum(int(line.get("calls_broken_off") or 0) for line in self._lines)

    @property
    def largest(self) -> tuple[float, int]:
        """The costliest episode this folder has seen, in dollars and in tokens."""
        dollars = max((float(line.get("dollars") or 0.0) for line in self._lines), default=0.0)
        tokens = max((int(line.get("tokens") or 0) for line in self._lines), default=0)
        return dollars, tokens

    def append(
        self,
        *,
        arm: str,
        seed: int,
        attempt: int,
        usage: Mapping[str, int],
        answers_without_usage: int = 0,
        calls_broken_off: int = 0,
    ) -> dict[str, Any]:
        """One line for an episode, `usage` in the card's names (`prompt_tokens`,
        `cached_input_tokens`, `completion_tokens`), priced at the ledger's price."""
        figures = {
            "prompt_tokens": int(usage.get("prompt_tokens") or 0),
            "cached_input_tokens": int(usage.get("cached_input_tokens") or 0),
            "completion_tokens": int(usage.get("completion_tokens") or 0),
        }
        line: dict[str, Any] = {
            "arm": arm,
            "seed": int(seed),
            "attempt": int(attempt),
            "tokens": sum(figures.values()),
            "dollars": calibration.dollars(figures, self._rates),
        }
        if answers_without_usage:
            line["answers_without_usage"] = int(answers_without_usage)
        if calls_broken_off:
            line["calls_broken_off"] = int(calls_broken_off)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(line) + "\n")
            handle.flush()
        self._lines.append(line)
        return dict(line)


# ---------------------------------------------------------------------------
# the eval config
# ---------------------------------------------------------------------------


def verifiers_config(plan: Plan, arm: ArmSpec) -> dict[str, Any]:
    """The verifiers eval config for one arm of the plan, as a mapping `eval @` reads: the taskset
    id, the arm as its six-field mapping, the seeds, the attempts, the model, the endpoint and
    the key's variable's name, the declared decoding without its "not sent" fields, the turn cap
    and `push = false`.  `run_plan` runs each arm with this config, apart from `run.*`,
    `output_dir` and `max_concurrent`.  On a plan on the user's own tools the taskset is
    `poisson-tasks-own` and its config carries the plan's `own` whole."""
    taskset: dict[str, Any] = {
        "id": calibration.TASKSET_ID,
        "arm": dataclasses.asdict(arm),
        "seeds": list(plan.seeds),
    }
    if plan.own is not None:
        from poisson_tasks.own.export import OWN_TASKSET_ID

        taskset = {
            "id": OWN_TASKSET_ID,
            "arm": dataclasses.asdict(arm),
            "seeds": list(plan.seeds),
            "own": dict(plan.own),
        }
    return {
        "env": {
            "taskset": taskset,
            "agent": {"max_turns": plan.max_model_calls},
        },
        "model": plan.model.name,
        "client": {
            "type": "eval",
            "base_url": plan.model.base_url,
            "api_key_var": plan.model.api_key_env,
        },
        "sampling": calibration._sampling_fields(plan.decoding),
        "num_rollouts": plan.attempts,
        "push": False,
        "output_dir": "export",
    }


@contextlib.contextmanager
def _card_note_to_log(plan: Plan, spec: ArmSpec) -> Iterator[None]:
    """While an arm's config and tasks load: on an arm a published card measured, at the
    package's default generator version, the export's note that no published card covers it
    (they were measured at another version) goes to `run.log` alone, once, and not to the screen,
    where it would repeat on every run what the card says beside the published cards.  An arm
    off the cards for any other reason keeps its note on the screen, and any other warning is
    as before."""
    from poisson_tasks import arms

    at_the_cards = dataclasses.replace(spec, generator_version=cards.PUBLISHED_GENERATOR_VERSION)
    if (plan.own is not None or spec.generator_version != arms.DEFAULT_GENERATOR_VERSION
            or not arms._on_a_published_card(at_the_cards)):
        yield
        return
    import warnings

    from poisson_tasks import export

    note = export._off_the_cards(spec)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=re.escape(note) + "$", category=UserWarning)
        yield
    _logger.info("note: %s", note)


def _arm_config(plan: Plan, arm: ArmSpec, folder: Path, concurrency: int) -> Any:
    """The config `run_plan` runs an arm with: `verifiers_config`'s, in the run folder, named
    as `run_arm` names an arm's folder, at the run's concurrency."""
    mapping = verifiers_config(plan, arm)
    name = calibration._run_dir_name(arm)
    mapping["output_dir"] = str(folder)
    mapping["run"] = {"name": name, "dir": name}
    mapping["max_concurrent"] = int(concurrency)
    return _wheel.EvalConfig.model_validate(mapping)


# ---------------------------------------------------------------------------
# the run
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class RunResult:
    """How a run ended.

    `verdict` is `"done"` or `"stopped"`; `stop_reason` is `None` when done, else one of
    `"spend_cap"`, `"token_cap"`, `"no_usage"` (with a price, an answer reported no usage),
    `"provider_exhausted"`, `"failure_streak"`, `"watchdog"` and `"interrupted"`.
    `episodes_kept` were kept from earlier runs of the folder when this one started;
    `episodes_run` this call ran to their end and recorded; `episodes_owed` a resume would still
    run.  `spend` and `tokens` are the run folder's totals from its ledger (`spend` is `None`
    without a price), and `answers_without_usage` and `calls_broken_off` are how many of the
    folder's calls those totals leave out, because the endpoint did not say what they used.
    `cap_held` is `False` where this call had a price and an answer reported no usage, whether or
    not that stopped it: what it spent is not known, so nothing more may be sent under its cap.
    `first_error` carries the first failed episode's status and the provider's own words;
    `log_tail` the lines of `run.log` the watchdog quotes.  `produced_by` is the record this call
    wrote to `produced_by.jsonl`, less `at` and `segment`, or `None` when it wrote none (nothing
    was owed)."""

    verdict: str
    stop_reason: str | None
    episodes_kept: int
    episodes_run: int
    episodes_owed: int
    spend: float | None
    tokens: int
    first_error: str | None = None
    log_tail: str | None = None
    produced_by: Mapping[str, Any] | None = None
    answers_without_usage: int = 0
    calls_broken_off: int = 0
    cap_held: bool = True


def _secret_forms(key: str) -> list[str]:
    """The key's secret part, without its public prefix (`providers._secret_part`, the key
    check's rule too), as written and JSON-escaped once and twice: a provider's error quotes the
    key escaped once as verifiers keeps it, and a trace line holds that text escaped again."""
    secret = _secret_part(key)
    once = json.dumps(secret)[1:-1]
    return list(dict.fromkeys([secret, once, json.dumps(once)[1:-1]]))


class _Runs:
    """Every run of `length` or more characters of one of `forms`, found and masked; a form
    shorter than `length` is a run whole."""

    def __init__(self, forms: Sequence[str], length: int) -> None:
        self._forms = [form for form in forms if len(form) >= _MASKED_RUN]
        self._grams: dict[int, set[str]] = {}
        for form in self._forms:
            size = min(length, len(form))
            self._grams.setdefault(size, set()).update(
                form[i : i + size] for i in range(len(form) - size + 1)
            )

    def found(self, text: str) -> bool:
        return any(gram in text for grams in self._grams.values() for gram in grams)

    def mask(self, text: str) -> str:
        if not self.found(text):
            return text
        out: list[str] = []
        i = 0
        n = len(text)
        while i < n:
            size = next(
                (size for size, grams in self._grams.items() if text[i : i + size] in grams), 0
            )
            if size:
                j = i + size
                while j < n and any(text[i : j + 1] in form for form in self._forms):
                    j += 1
                out.append(_MASK)
                i = j
            else:
                out.append(text[i])
                i += 1
        return "".join(out)


class _Scrub:
    """The key's secret part in a run's texts: `text` masks every run of four or more of its
    characters, for a text that can carry the key; `holds_key` finds a run of twelve or more,
    the key's wherever it is, and `key_masked` masks those alone."""

    def __init__(self, secrets: Sequence[str]) -> None:
        forms = [form for secret in secrets for form in _secret_forms(secret)]
        self._masked = _Runs(forms, _MASKED_RUN)
        self._key = _Runs(forms, _KEY_RUN)

    def text(self, text: str) -> str:
        return self._masked.mask(text)

    def holds_key(self, text: str) -> bool:
        return self._key.found(text)

    def key_masked(self, text: str) -> str:
        return self._key.mask(text)


class _ScrubbingFormatter(logging.Formatter):
    def __init__(self, scrub: _Scrub) -> None:
        super().__init__("%(asctime)s %(levelname)s %(name)s: %(message)s")
        self._scrub = scrub

    def format(self, record: logging.LogRecord) -> str:
        return self._scrub.text(super().format(record))


class _LogFilter(logging.Filter):
    """The run's own lines at every level, and everything else from warning up."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.name == _logger.name or record.name.startswith(_logger.name + "."):
            return True
        return record.levelno >= logging.WARNING


@contextlib.contextmanager
def _run_log(folder: Path, scrub: _Scrub) -> Iterator[logging.Handler]:
    """`run.log` for the run's length: the run's own progress, verifiers' records of warning
    level and above, and any traceback, with the key masked."""
    handler = logging.FileHandler(folder / _LOG_FILE, encoding="utf-8")
    handler.setLevel(logging.INFO)
    handler.setFormatter(_ScrubbingFormatter(scrub))
    handler.addFilter(_LogFilter())
    root = logging.getLogger()
    root.addHandler(handler)
    previous_level = _logger.level
    _logger.setLevel(logging.INFO)
    try:
        yield handler
    finally:
        _logger.setLevel(previous_level)
        root.removeHandler(handler)
        handler.close()


def _tail(path: Path) -> str:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    return "\n".join(lines[-_LOG_TAIL_LINES:])


_UPSTREAM = re.compile(r"upstream (\d+): (\{.*\})\s*$", re.S)


def _error_text(error: Any) -> str:
    """One failed episode's error as one string: the provider's status and its own words
    (`401 invalid_api_key: Incorrect API key provided ...`), or the error's own text."""
    message = str(getattr(error, "message", error))
    match = _UPSTREAM.search(message)
    if match:
        status = match.group(1)
        try:
            body = json.loads(match.group(2))
        except ValueError:
            body = None
        detail = body.get("error") if isinstance(body, dict) else None
        if isinstance(detail, dict):
            words = str(detail.get("message") or "").strip()
            code = str(detail.get("code") or "").strip()
            return f"{status} {code}: {words}" if code else f"{status}: {words}"
    return message


def _usage_of(episode: Any) -> dict[str, int]:
    """An episode's usage in the card's names, summed over its calls."""
    usage = getattr(episode, "usage", None)
    if usage is None:
        return {"prompt_tokens": 0, "cached_input_tokens": 0, "completion_tokens": 0}
    return {
        "prompt_tokens": int(usage.prompt_tokens),
        "cached_input_tokens": int(usage.cached_input_tokens or 0),
        "completion_tokens": int(usage.completion_tokens),
    }


def _usage_figures(usage: Any) -> dict[str, int]:
    return {
        "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
        "cached_input_tokens": int(getattr(usage, "cached_input_tokens", 0) or 0),
        "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
    }


def _add(into: dict[str, int], figures: Mapping[str, int]) -> None:
    for name, value in figures.items():
        into[name] = into.get(name, 0) + int(value)


@dataclasses.dataclass
class _Counted:
    """What was counted of an episode's calls as they were made: the usage they reported, how many
    answers reported none, and how many calls broke off before they said."""

    usage: dict[str, int] = dataclasses.field(default_factory=dict)
    answers_without_usage: int = 0
    calls_broken_off: int = 0

    def add(self, other: _Counted) -> None:
        _add(self.usage, other.usage)
        self.answers_without_usage += other.answers_without_usage
        self.calls_broken_off += other.calls_broken_off

    @property
    def tokens(self) -> int:
        return sum(self.usage.values())

    @property
    def anything(self) -> bool:
        return bool(self.tokens or self.answers_without_usage or self.calls_broken_off)

    def or_more(self, usage: Mapping[str, int]) -> dict[str, int]:
        """This usage, or `usage` where a figure of it is larger.  An episode's saved row holds the
        calls that were answered, and not one that broke off after it had said what it used."""
        return {name: max(value, self.usage.get(name, 0)) for name, value in usage.items()}


class _Meter:
    """The cap, checked against measured spend: the ledger's total plus every call the
    episodes in flight have made, call by call.

    An answer that does not say what it used leaves the cap with nothing to go by.  With a price in
    the settings the meter then admits no more calls and no more episodes (`no_usage`), for this
    run alone: the next run in the folder asks the endpoint again."""

    def __init__(
        self,
        *,
        ledger: SpendLedger,
        rates: Mapping[str, float] | None,
        spend_cap: float | None,
        token_cap: int | None,
    ) -> None:
        self.ledger = ledger
        self.rates = rates
        self.spend_cap = spend_cap if rates is not None else None
        self.token_cap = token_cap
        self.in_flight: dict[str, _Counted] = {}
        self.unreported = False
        self.episodes_in_flight = 0
        self.largest_dollars, self.largest_tokens = ledger.largest
        self.seen = bool(ledger.lines())
        self.reserve_dollars = 0.0
        self.reserve_tokens = 0

    def reserve_for(self, plan: Plan, spec: ArmSpec) -> None:
        """The reservation for an episode of `spec`: the largest episode this folder has
        seen, and before any, the card's 95th percentile for the arm."""
        if self.seen:
            self.reserve_dollars, self.reserve_tokens = self.largest_dollars, self.largest_tokens
            return
        if self.spend_cap is None and self.token_cap is None:
            return
        self.reserve_dollars, self.reserve_tokens = _reservation(plan, spec)

    def _spent(self) -> tuple[float, int]:
        dollars = self.ledger.total_dollars or 0.0
        tokens = self.ledger.total_tokens
        for counted in self.in_flight.values():
            tokens += counted.tokens
            if self.rates is not None and counted.usage:
                dollars += calibration.dollars(counted.usage, self.rates) or 0.0
        return dollars, tokens

    @property
    def blind(self) -> bool:
        """Whether a run that counts money can no longer count it.  A price of 0 is a price."""
        return self.unreported and self.rates is not None

    def blocks_dispatch(self) -> str | None:
        """The cap that leaves no room for one more episode beside the ones in flight, or
        `None`."""
        if self.blind:
            return "no_usage"
        dollars, tokens = self._spent()
        episodes = self.episodes_in_flight + 1
        if self.spend_cap is not None:
            if dollars + episodes * self.reserve_dollars > float(self.spend_cap) + _EPS:
                return "spend_cap"
        if self.token_cap is not None:
            if tokens + episodes * self.reserve_tokens > int(self.token_cap):
                return "token_cap"
        return None

    def refuses_call(self) -> str | None:
        """The cap the measured spend has reached, or `None` when one more call is admitted."""
        if self.blind:
            return "no_usage"
        dollars, tokens = self._spent()
        if self.spend_cap is not None and dollars + _EPS >= float(self.spend_cap):
            return "spend_cap"
        if self.token_cap is not None and tokens >= int(self.token_cap):
            return "token_cap"
        return None

    def _of(self, session_id: str) -> _Counted:
        return self.in_flight.setdefault(session_id, _Counted())

    def add_call(self, session_id: str, usage: Any) -> None:
        _add(self._of(session_id).usage, _usage_figures(usage))

    def add_answer(self, session_id: str, response: Any) -> None:
        """Count an answer that did not say what it used; one that did is counted by `add_call`."""
        if not _wheel.reports_usage(response.usage):
            self._of(session_id).answers_without_usage += 1
            self.unreported = True

    def add_broken_off(self, session_id: str) -> None:
        self._of(session_id).calls_broken_off += 1

    def take(self, session_ids: Sequence[str]) -> _Counted:
        """What was counted of these sessions' calls, taken out of the in-flight account."""
        out = _Counted()
        for session_id in session_ids:
            out.add(self.in_flight.pop(session_id, _Counted()))
        return out

    def saw_episode(self, line: Mapping[str, Any]) -> None:
        self.seen = True
        self.largest_dollars = max(self.largest_dollars, float(line.get("dollars") or 0.0))
        self.largest_tokens = max(self.largest_tokens, int(line.get("tokens") or 0))
        self.reserve_dollars, self.reserve_tokens = self.largest_dollars, self.largest_tokens


@dataclasses.dataclass
class _State:
    stop_reason: str | None = None
    first_error: str | None = None
    error: BaseException | None = None
    hard: bool = False
    run: int = 0
    kept_this_run: int = 0
    scored: int = 0
    failed_in_a_row: int = 0
    finished: int = 0
    calls_made: int = 0
    cut: set[str] = dataclasses.field(default_factory=set)
    running: set[asyncio.Task[None]] = dataclasses.field(default_factory=set)

    def stop(self, reason: str) -> None:
        if self.stop_reason is None:
            self.stop_reason = reason

    def cancel_all(self) -> None:
        for task in list(self.running):
            task.cancel()


def _without_usage(meter: _Meter) -> str:
    """What follows for the run from an answer that did not say what it used."""
    if meter.blind:
        return "the run sends no more"
    if meter.token_cap is None:
        return "what the run uses is not known; Ctrl-C stops the run"
    return f"the token cap of {meter.token_cap:,} cannot be held; Ctrl-C stops the run"


@contextlib.contextmanager
def _metered_client(meter: _Meter, state: _State) -> Iterator[None]:
    """For the run's length, every model call passes the cap's check before it is sent, and what
    it cost is counted as soon as the endpoint has said it."""

    def before(session_id: str) -> None:
        if session_id in state.cut:
            raise _wheel.ProviderError("this episode was cut when the run stopped", status_code=400)
        reason = meter.refuses_call()
        if reason is not None:
            state.cut.add(session_id)
            state.stop(reason)
            raise _wheel.ProviderError(
                "the endpoint reports no usage, so the run sends no more" if reason == "no_usage"
                else f"the run's {reason} is reached", status_code=400)
        state.calls_made += 1

    def after(session_id: str, response: Any) -> None:
        said = meter.unreported
        meter.add_answer(session_id, response)
        if meter.unreported and not said:
            _logger.warning("an answer reported no usage, so %s", _without_usage(meter))
        if meter.blind:
            state.stop("no_usage")

    with _wheel.model_calls(before=before, used=meter.add_call, after=after,
                            broke_off=meter.add_broken_off):
        yield


_BOOTSTRAP_HEAD = 'export PATH="$HOME/.local/bin:$PATH" UV_INSTALL_DIR="$HOME/.local/bin"; '
"""How verifiers 0.3.1's bootstrap (`verifiers.v1.runtimes.base._ENSURE_UV`) begins: the two
exports, `~/.local/bin` first on the `PATH`."""

_UV_CAN_RUN_THE_HARNESS = (
    "{ uv sync --help 2>/dev/null | grep -q -e --script "
    "&& uv python find --help 2>/dev/null | grep -q -e --script; }"
)
"""True when the first `uv` on the `PATH` takes `--script` in the two commands the harness runs
(`uv sync --script` and `uv python find --script`).  It asks uv rather than reading a version
number; the two were added in 0.6.0 and 0.6.10, measured 2026-11-07, so the floor is 0.6.10."""


def guard_uv_bootstrap(bootstrap: str) -> str:
    """`bootstrap` with a guard in front of everything after its two exports: a uv that can run
    the harness is used and nothing is installed; otherwise the text runs as it was.  A text that
    does not begin with the two exports is not the one this package was written against
    (verifiers 0.3.1's), and is returned as it is."""
    if not bootstrap.startswith(_BOOTSTRAP_HEAD):
        return bootstrap
    rest = bootstrap[len(_BOOTSTRAP_HEAD):]
    return f"{_BOOTSTRAP_HEAD}{_UV_CAN_RUN_THE_HARNESS} || {{ {rest}; }}"


@contextlib.asynccontextmanager
async def _children_closed() -> AsyncIterator[None]:
    """For the run's length, every child process started on the running loop is recorded; as the
    run ends, each one still open is closed while the loop can still close it.

    The harness kills the processes of an episode that is cancelled (the watchdog, a cap, Ctrl-C),
    and nothing waits for them.  A killed process, or one it started outside its process group, can
    hold its end of the output pipes for a while; a transport whose pipes are still open when
    `asyncio.run` closes the loop is closed later, by the garbage collector, on the closed loop, and
    prints `Exception ignored … RuntimeError: Event loop is closed` on stderr.  So each transport
    still open gets up to `_CHILD_WAIT_SECONDS` for its process to be reported ended, is closed
    (which kills a process still running, as dropping the transport would), and its end is waited
    for again, so that no report reaches the loop after it has closed.  A loop whose methods cannot
    be shadowed records nothing and is left as it was."""
    loop = asyncio.get_running_loop()
    made: list[asyncio.SubprocessTransport] = []
    hooked: list[str] = []
    for name in ("subprocess_exec", "subprocess_shell"):
        try:
            setattr(loop, name, _recording(getattr(loop, name), made))
        except AttributeError:
            continue
        hooked.append(name)
    try:
        yield
    finally:
        for name in hooked:
            delattr(loop, name)
        still_open = [transport for transport in made if not transport.is_closing()]
        if still_open:
            await _until_ended(still_open)
            for transport in still_open:
                transport.close()
            await _until_ended(still_open)
            # the pipes' own ends, which closing them put on the loop's queue
            for _ in range(3):
                await asyncio.sleep(0)


def _recording(
    start: Callable[..., Any], made: list[asyncio.SubprocessTransport]
) -> Callable[..., Any]:
    """`start` (a loop's `subprocess_exec` or `subprocess_shell`), adding each transport it makes
    to `made`."""

    async def recording(*args: Any, **kwargs: Any) -> Any:
        transport, protocol = await start(*args, **kwargs)
        made.append(transport)
        return transport, protocol

    return recording


async def _until_ended(transports: Sequence[asyncio.SubprocessTransport]) -> None:
    """Until every one of `transports` has its process reported ended, or `_CHILD_WAIT_SECONDS`."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + _CHILD_WAIT_SECONDS
    while any(t.get_returncode() is None for t in transports) and loop.time() < deadline:
        await asyncio.sleep(0.02)


@contextlib.contextmanager
def _harness_environment() -> Iterator[None]:
    """The harness's environment for the run's length: pip kept to a virtualenv, so the
    bootstrap's branch does not depend on the first `pip` on the `PATH`, the installer told not to
    edit shell start-up files, the bootstrap itself guarded, so that a uv which can run the
    harness is used and the installer is fetched only without one, and the harness's `uv` handed
    `HARNESS_EXCLUDE_NEWER` unless the user set a cutoff that is not empty.  Every variable is put
    back as it was when the block ends, so the process's own environment is unchanged."""
    base = _wheel.runtimes_base  # first, since a verifiers that does not load ends the run here
    names = ("PIP_REQUIRE_VIRTUALENV", "UV_NO_MODIFY_PATH", _EXCLUDE_NEWER_VAR)
    saved = {name: os.environ.get(name) for name in names}
    os.environ["PIP_REQUIRE_VIRTUALENV"] = "1"
    os.environ["UV_NO_MODIFY_PATH"] = "1"
    if not saved[_EXCLUDE_NEWER_VAR]:
        os.environ[_EXCLUDE_NEWER_VAR] = HARNESS_EXCLUDE_NEWER
    bootstrap = getattr(base, "_ENSURE_UV", None)
    if isinstance(bootstrap, str):
        base._ENSURE_UV = guard_uv_bootstrap(bootstrap)
    try:
        yield
    finally:
        if isinstance(bootstrap, str):
            base._ENSURE_UV = bootstrap
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _write_plan(path: Path, plan: Plan) -> None:
    """`plan.json`, whole or not at all, before the first request."""
    tmp = path / (_PLAN_FILE + ".tmp")
    tmp.write_text(json.dumps(_plan_document(plan), indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path / _PLAN_FILE)


def _errors_masked(value: Any, scrub: _Scrub) -> Any:
    """`value` with every provider error in it masked, its message and its traceback, and every
    other field the same object; `value` itself when no error in it holds part of the key."""
    from pydantic import BaseModel

    changed: dict[str, Any] = {}
    if isinstance(value, _wheel.TraceError):
        for name in ("message", "traceback"):
            text = getattr(value, name)
            if text is not None and (masked := scrub.text(text)) != text:
                changed[name] = masked
        return value.model_copy(update=changed) if changed else value
    if isinstance(value, BaseModel):
        for name, info in type(value).model_fields.items():
            item = getattr(value, name)
            if not info.exclude and (masked := _errors_masked(item, scrub)) is not item:
                changed[name] = masked
        return value.model_copy(update=changed) if changed else value
    if isinstance(value, (list, tuple)):
        items = [_errors_masked(item, scrub) for item in value]
        if all(new is old for new, old in zip(items, value, strict=True)):
            return value
        return items if isinstance(value, list) else tuple(items)
    if isinstance(value, dict):
        entries = {key: _errors_masked(item, scrub) for key, item in value.items()}
        if all(entries[key] is item for key, item in value.items()):
            return value
        return entries
    return value


def _key_masked(line: str, scrub: _Scrub) -> str:
    """A trace line that holds the key outside its errors, with the key masked in every string
    of it, names included; still one JSON document."""

    def masked(value: Any) -> Any:
        if isinstance(value, str):
            return scrub.key_masked(value)
        if isinstance(value, list):
            return [masked(item) for item in value]
        if isinstance(value, dict):
            return {masked(key): masked(item) for key, item in value.items()}
        return value

    return json.dumps(masked(json.loads(line)), ensure_ascii=False, separators=(",", ":"))


async def _append_trace(out: Path, episode: Any, lock: asyncio.Lock, scrub: _Scrub) -> None:
    """One finished episode as one line of the arm's `traces.jsonl`, as the wheel writes it,
    with the key masked in its provider errors, and anywhere else it is whole; written whole
    even under cancellation."""
    shown = _errors_masked(episode, scrub)
    text = _wheel.type_adapter(type(shown)).dump_json(shown, exclude_none=True).decode("utf-8")
    if scrub.holds_key(text):
        text = _key_masked(text, scrub)

    def write() -> None:
        with (out / _TRACES_FILE).open("a", encoding="utf-8") as handle:
            handle.write(text + "\n")

    async def persist() -> None:
        async with lock:
            await asyncio.to_thread(write)

    await _wheel.run_shielded(persist())


def _secrets(plan: Plan) -> list[str]:
    key = os.environ.get(plan.model.api_key_env) if plan.model.api_key_env else None
    return [key] if key else []


def run_plan(
    plan: Plan,
    folder: RunFolder,
    *,
    caps: Mapping[str, float | int | None],
    concurrency: int,
    events: Callable[[Mapping[str, Any]], None] | None = None,
    watchdog_seconds: float = 600,
) -> RunResult:
    """Run the plan's owed episodes into `folder`, arm by arm in the plan's order.

    `caps` holds `spend_usd` and `tokens` (either may be `None`), over the run folder's total.
    `events` is called once for each episode that finishes, with `arm`, `episodes_done`,
    `episodes_total` and the folder's `spend`, `tokens` and `calls_not_counted` (the answers that
    reported no usage and the calls that broke off before they did).

    After the first SIGINT it returns the interrupted result; after a second it raises
    `KeyboardInterrupt`.  An exception that is not the run's own is
    written to `run.log` with its traceback and raised.  A plan with no arm or no seeds is a
    `ValueError`, before anything is written.  A run that needs more open files than this process
    can have is refused before anything is written too, with an `OSError` of one line naming the
    number and how to raise the limit; otherwise the soft limit is raised for the run's length.
    A resume of a folder started with another generator or tool contract than this install's is
    a `ValueError` of one line before anything is written (`provenance.check_resume`), and so is
    one of a folder whose kept episodes were made on another verifiers, while it owes any
    (`provenance.check_harness_version`); else the segment's line goes to `produced_by.jsonl`
    before its first request, and a segment with nothing owed writes none.
    """
    if not plan.arms or not plan.seeds:
        raise ValueError("a run needs at least one arm and one seed")
    from poisson_tasks import _open_files

    # never more episodes in flight than one arm's: the arms run one after another
    at_once = min(max(1, int(concurrency)), len(plan.seeds) * plan.attempts)
    _open_files.check(at_once)
    path = Path(folder.path)
    from poisson_tasks import provenance

    record = provenance.produced_by(plan)
    provenance.check_resume(path, record)
    if _status(plan, path) == "resume":
        provenance.check_harness_version(path)
    segment = provenance.segment(path)
    path.mkdir(parents=True, exist_ok=True)
    if _read_plan(path) is None:
        _write_plan(path, plan)
    scrub = _Scrub(_secrets(plan))
    with _open_files.room(at_once), _run_log(path, scrub) as handler:
        return asyncio.run(
            _run(
                plan,
                path,
                caps=caps,
                concurrency=max(1, int(concurrency)),
                events=events,
                watchdog_seconds=float(watchdog_seconds),
                scrub=scrub,
                handler=handler,
                record=(record, segment),
            )
        )


async def _run(
    plan: Plan,
    path: Path,
    *,
    caps: Mapping[str, float | int | None],
    concurrency: int,
    events: Callable[[Mapping[str, Any]], None] | None,
    watchdog_seconds: float,
    scrub: _Scrub,
    handler: logging.Handler,
    record: tuple[Mapping[str, Any], str],
) -> RunResult:
    from poisson_tasks import provenance

    ledger = SpendLedger(path, price=plan.model.price)
    total = _total(plan)
    kept_before = _kept(plan, path)
    if kept_before >= total:
        _logger.info("every one of the %d episodes is kept; nothing to run", total)
        return RunResult(
            verdict="done",
            stop_reason=None,
            episodes_kept=total,
            episodes_run=0,
            episodes_owed=0,
            spend=ledger.total_dollars,
            tokens=ledger.total_tokens,
            answers_without_usage=ledger.answers_without_usage,
            calls_broken_off=ledger.calls_broken_off,
        )
    # what produced the run, before the segment's first request
    provenance.write_segment(path, record[0], record[1])
    spend_cap = caps.get("spend_usd")
    token_cap = caps.get("tokens")
    meter = _Meter(
        ledger=ledger,
        rates=_rates(plan.model.price),
        spend_cap=None if spend_cap is None else float(spend_cap),
        token_cap=None if token_cap is None else int(token_cap),
    )
    state = _State()
    loop = asyncio.get_running_loop()
    grace: asyncio.TimerHandle | None = None

    def on_sigint() -> None:
        nonlocal grace
        if state.stop_reason == "interrupted" or state.hard:
            state.hard = True
            _logger.info("a second interrupt: stopping at once")
            state.cancel_all()
            return
        state.stop_reason = "interrupted"
        _logger.info(
            "interrupted: no more episodes start; the ones in flight have %g seconds to finish",
            _GRACE_SECONDS,
        )
        grace = loop.call_later(_GRACE_SECONDS, state.cancel_all)

    signals = threading.current_thread() is threading.main_thread()
    if signals:
        loop.add_signal_handler(signal.SIGINT, on_sigint)

    async def watchdog() -> None:
        await asyncio.sleep(watchdog_seconds)
        if state.calls_made == 0 and state.finished == 0:
            _logger.error(
                "no model call and no finished episode within %g s: stopping", watchdog_seconds
            )
            state.stop("watchdog")
            state.cancel_all()

    watch = loop.create_task(watchdog())
    _logger.info("run of %d episodes, %d kept, at concurrency %d", total, kept_before, concurrency)
    try:
        async with _children_closed():
            with _harness_environment(), _metered_client(meter, state):
                for spec in plan.arms:
                    if state.stop_reason is not None or state.error is not None:
                        break
                    await _run_arm_of_plan(
                        plan,
                        spec,
                        path,
                        ledger=ledger,
                        meter=meter,
                        state=state,
                        events=events,
                        scrub=scrub,
                        concurrency=concurrency,
                        kept_before=kept_before,
                        total=total,
                    )
    finally:
        watch.cancel()
        if grace is not None:
            grace.cancel()
        if signals:
            loop.remove_signal_handler(signal.SIGINT)
    if state.error is not None:
        _logger.error("the run stopped on an unexpected failure", exc_info=state.error)
        handler.flush()
        raise state.error
    if state.hard:
        handler.flush()
        raise KeyboardInterrupt
    owed = total - kept_before - state.kept_this_run
    if state.stop_reason == "no_usage" and not owed:
        # the answer came at the end of the last episode, and there was nothing left to stop
        state.stop_reason = None
    if state.stop_reason is None and owed and state.run and state.scored == 0:
        state.stop("failure_streak")
    if state.stop_reason is None:
        _logger.info("done: %d of %d episodes", kept_before + state.kept_this_run, total)
    else:
        _logger.info("stopped: %s, %d episodes owed", state.stop_reason, owed)
    handler.flush()
    return RunResult(
        verdict="done" if state.stop_reason is None else "stopped",
        stop_reason=state.stop_reason,
        episodes_kept=kept_before,
        episodes_run=state.run,
        episodes_owed=owed,
        spend=ledger.total_dollars,
        tokens=ledger.total_tokens,
        first_error=state.first_error,
        log_tail=_tail(path / _LOG_FILE) if state.stop_reason == "watchdog" else None,
        produced_by=dict(record[0]),
        answers_without_usage=ledger.answers_without_usage,
        calls_broken_off=ledger.calls_broken_off,
        cap_held=not meter.blind,
    )


async def _run_arm_of_plan(
    plan: Plan,
    spec: ArmSpec,
    path: Path,
    *,
    ledger: SpendLedger,
    meter: _Meter,
    state: _State,
    events: Callable[[Mapping[str, Any]], None] | None,
    scrub: _Scrub,
    concurrency: int,
    kept_before: int,
    total: int,
) -> None:
    """One arm of the plan, into its own wheel run folder: the owed episodes, dispatched while
    the cap leaves room, recorded as they end."""
    import verifiers.v1 as vf

    with _card_note_to_log(plan, spec):
        config = _arm_config(plan, spec, path, concurrency)
        env = _wheel.load_environment(config.env)
        tasks = list(env.taskset)
    out = Path(_wheel.output_path(config))
    out.mkdir(parents=True, exist_ok=True)
    keys = [str(task.key) for task in tasks]
    if (out / _TRACES_FILE).exists():
        calibration._tally_failures_on_disk(out)
        kept, owed = _wheel.load_kept(out, keys, config.num_rollouts, env.complete)
        counts = _wheel.distribute(keys, owed, config.num_rollouts)
    else:
        _wheel.save_config(config, out)
        kept, counts = [], [config.num_rollouts] * len(tasks)
    schedule = [(task, count) for task, count in zip(tasks, counts, strict=True) if count]
    attempts: dict[str, int] = {key: 0 for key in keys}
    for episode in kept:
        attempts[episode.task.key] = attempts.get(episode.task.key, 0) + 1
    meter.reserve_for(plan, spec)
    lock = asyncio.Lock()
    ctx = vf.ModelContext(client=config.client, model=config.model, sampling=config.sampling)
    name = arm_id(spec)
    _logger.info("serving %s: %d episodes", name, sum(count for _, count in schedule))
    if not schedule:
        return

    async def on_complete(episode: Any) -> None:
        episode.record_run(_wheel.EvalRunInfo(id=config.run.id, name=config.run.name))
        sessions = [str(trace.id) for trace in getattr(episode, "traces", []) or []]
        counted = meter.take(sessions)
        cut = any(session in state.cut for session in sessions)
        key = str(episode.task.key)
        seed = int(episode.task.data.seed)
        attempt = attempts.get(key, 0)
        if not cut:
            # Taken before the first await: two attempts at one task can end together.
            attempts[key] = attempt + 1
        line = ledger.append(
            arm=name,
            seed=seed,
            attempt=attempt,
            usage=counted.or_more(_usage_of(episode)),
            answers_without_usage=counted.answers_without_usage,
            calls_broken_off=counted.calls_broken_off,
        )
        meter.saw_episode(line)
        state.finished += 1
        if cut:
            _logger.info("an episode of %s was cut: %s", name, state.stop_reason)
            return
        calibration.note_answers(out, episode)
        await _append_trace(out, episode, lock, scrub)
        state.run += 1
        if episode.ok:
            state.kept_this_run += 1
        label = calibration.label_from_signals(calibration._episode_signals(episode))
        if label is not None:
            calibration.record_instrument(
                out,
                task_id=str(episode.task.data.task_id),
                seed=seed,
                attempt=attempt,
                label=label,
                episode_id=episode.id,
            )
            state.failed_in_a_row += 1
            if state.first_error is None:
                errors = calibration._episode_errors(episode)
                state.first_error = scrub.text(_error_text(errors[0])) if errors else label
            if calibration._provider_exhausted(episode):
                state.stop("provider_exhausted")
            elif state.scored == 0 and state.failed_in_a_row >= _STREAK:
                state.stop("failure_streak")
        else:
            state.scored += 1
            state.failed_in_a_row = 0
        done = kept_before + state.run
        _logger.info("%d/%d episodes · %s", done, total, name)
        if events is not None:
            events(
                {
                    "arm": name,
                    "episodes_done": done,
                    "episodes_total": total,
                    "spend": ledger.total_dollars,
                    "tokens": ledger.total_tokens,
                    "calls_not_counted": ledger.answers_without_usage + ledger.calls_broken_off,
                }
            )

    async def run_one(slot: Any) -> None:
        meter.episodes_in_flight += 1
        try:
            await env.run_slot(slot, ctx, None, on_complete)
        except asyncio.CancelledError:
            sessions = [str(trace.id) for trace in slot.traces]
            counted = meter.take(sessions)
            if counted.anything:
                key = str(slot.task.key)
                ledger.append(
                    arm=name,
                    seed=int(slot.task.data.seed),
                    attempt=attempts.get(key, 0),
                    usage=counted.usage,
                    answers_without_usage=counted.answers_without_usage,
                    calls_broken_off=counted.calls_broken_off,
                )
                _logger.info(
                    "an episode of %s abandoned after %d tokens", name, counted.tokens
                )
            raise
        except Exception as error:  # noqa: BLE001 - a failure that is not the run's own
            if state.error is None:
                state.error = error
            state.stop("error")
            state.cancel_all()
        finally:
            meter.episodes_in_flight -= 1

    pending = [slot for task, count in schedule for slot in env.slots(task, count)]
    async with env.serving():
        while True:
            if state.stop_reason is None and pending and len(state.running) < concurrency:
                blocked = meter.blocks_dispatch()
                if blocked is None:
                    task = asyncio.get_running_loop().create_task(run_one(pending.pop(0)))
                    state.running.add(task)
                    continue
                if not state.running:
                    _logger.info("the %s leaves no room for another episode", blocked)
                    state.stop(blocked)
            if not state.running:
                break
            done, _ = await asyncio.wait(state.running, return_when=asyncio.FIRST_COMPLETED)
            state.running -= done
            for task in done:
                if not task.cancelled() and task.exception() is not None:
                    error = task.exception()
                    if state.error is None and error is not None:
                        state.error = error
                    state.stop("error")
                    state.cancel_all()
