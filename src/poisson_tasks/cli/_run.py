"""`run`: show the plan and its cost, ask, then run the tasks against the model.

The order of events: the platform, the tokenizer file, the settings file and the plan, the run
folder, whether the model takes a run's calls at all, the free key check, the tasks and their
contrast, what produces them against what started the folder, the plan on stdout, the question on
stderr, then the run. Nothing costs money before the run. A key that is not set is refused once the
plan and its cost are shown, since neither needs it. A plan expected to cost more than its cap is
refused before the question, with a cap that would let it finish; a dry run shows the plan and
stops.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import math
import os
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from poisson_tasks import config, providers
from poisson_tasks.cli import _format
from poisson_tasks.cli._common import (
    HARNESS_LINE,
    WINDOWS_LINE,
    Context,
    arm_folder,
    effort_command,
    is_windows,
    load_settings,
    model_words,
    need_tokenizer,
    need_verifiers,
    not_compared_rows,
    own_plan_words,
    plan_words,
    refused_next,
    resolve,
    settings_root,
    shown,
)
from poisson_tasks.cli._result import Refusal, Result, Row, Stopped, Usage

SCHEMA = "poisson-tasks.run/1"


def _caps(ctx: Context, settings: Any) -> dict[str, float | int | None]:
    args = ctx.args
    spend = args.spend_cap if args.spend_cap is not None else settings.limits.spend_usd
    tokens = args.token_cap if args.token_cap is not None else settings.limits.tokens
    return {"spend_usd": spend, "tokens": tokens}


def _cap_words(caps: dict[str, float | int | None]) -> str:
    parts = []
    if caps["spend_usd"] is not None:
        parts.append(f"{_format.dollars(float(caps['spend_usd']))}")
    if caps["tokens"] is not None:
        parts.append(f"{_format.count(int(caps['tokens']))} tokens")
    return " or ".join(parts)


def _estimate_words(estimate: Any, *, own: bool) -> str:
    """The plan's `estimate` row: where the figure comes from.  On the built-in tasks it is the
    published card's own per-arm means.  On your own tools it is not: the card measured the
    built-in tasks, and the estimate takes its mean usage per model call and scales it to the size
    of your tool block (`runs._own_estimate`), which the row says (#35)."""
    if own:
        words = (f"from the published {estimate.source} card" + (
            " for this model: " if estimate.same_model else ": ")
            + "its per-call usage on the built-in tasks, scaled to your tools' size")
        if not estimate.same_model:
            words += "; your model's usage will differ, and the cap is what holds"
        return words
    if estimate.same_model:
        return f"from the published {estimate.source} card for this model"
    return (f"from the published {estimate.source} card; your model's usage will differ, and the "
            "cap is what holds")


def _suggested_cap(expected: float) -> str:
    return f"{config.default_spend_cap(expected):.2f}"


def _folder_words(ctx: Context, folder: Any) -> str:
    text = shown(folder.path)
    if folder.status == "new" and folder.previous is not None:
        changed = _format.words(folder.changed) if folder.changed else "the plan"
        text += f" (a new run: {changed} changed since {folder.previous})"
    elif folder.status == "new":
        text += " (a new run)"
    return text


def _kept_and_total(plan: Any, folder: Any) -> tuple[int, int]:
    """The episodes already kept in the folder, and the plan's total, read as the engine reads
    them: a kept episode is a whole `ok` row of an arm's traces."""
    total = len(plan.arms) * len(plan.seeds) * plan.attempts
    kept = 0
    for spec in plan.arms:
        path = Path(folder.path) / arm_folder(spec) / "traces.jsonl"
        if not path.is_file():
            continue
        for line in path.read_bytes().splitlines(keepends=True):
            if not line.endswith(b"\n"):
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("ok"):
                kept += 1
    return min(kept, total), total


@dataclasses.dataclass(frozen=True)
class _Spent:
    """What a run folder's calls used, and how many of them never said (`runs.SpendLedger`)."""

    dollars: float | None
    tokens: int
    answers_without_usage: int = 0
    calls_broken_off: int = 0

    @classmethod
    def of(cls, folder: Any, settings: Any) -> _Spent:
        from poisson_tasks import runs

        priced = settings.model.price is not None
        if not Path(folder.path).is_dir():
            return cls(0.0 if priced else None, 0)
        ledger = runs.SpendLedger(folder.path, price=settings.model.price)
        return cls(ledger.total_dollars, ledger.total_tokens, ledger.answers_without_usage,
                   ledger.calls_broken_off)

    @property
    def not_counted(self) -> int:
        return self.answers_without_usage + self.calls_broken_off

    @property
    def words(self) -> str:
        return _format.used(self.dollars, self.tokens, self.not_counted)

    @property
    def token_words(self) -> str:
        """The tokens alone, for a sentence about the token cap."""
        return _format.used(None, self.tokens, self.not_counted)

    @property
    def after(self) -> str:
        """The words as the end of a sentence about something else, which says nothing of a run
        that has no price and whose tokens are all counted."""
        return f", {self.words}" if self.dollars is not None or self.not_counted else ""

    @property
    def rows(self) -> list[Row]:
        """The row for the calls that broke off, on every ending of a run that had some."""
        count = self.calls_broken_off
        if not count:
            return []
        return [Row("not counted", f"{_format.count(count)} " + (
            "call broke off before it said what it used" if count == 1
            else "calls broke off before they said what they used"))]

    @property
    def data(self) -> dict[str, Any]:
        return {"spend": self.dollars, "tokens": self.tokens,
                "answers_without_usage": self.answers_without_usage,
                "calls_broken_off": self.calls_broken_off}


def run(ctx: Context) -> Result:
    args = ctx.args
    ui = ctx.ui
    need_verifiers(ctx, "run", SCHEMA)
    if is_windows():
        raise Refusal(WINDOWS_LINE)
    need_tokenizer(ctx, SCHEMA)
    if args.offline and not args.dry_run:
        raise Usage("--offline skips the key check, and is taken only with --dry-run; a run "
                    "that would send something checks the key first")
    settings = load_settings(ctx)
    plan = resolve(settings, settings_root(ctx))
    if args.spend_cap is not None and settings.model.price is None:
        raise Refusal(f"--spend-cap is given, and {ctx.config_path} has no price for "
                      f"{settings.model.name}, so dollars cannot be counted; add its price under "
                      "[model.price], or cap the run with --token-cap")
    caps = _caps(ctx, settings)
    if caps["spend_usd"] is None and caps["tokens"] is None:
        raise Refusal("the plan has no cap: set spend_usd or tokens under [limits], or pass "
                      "--spend-cap or --token-cap")
    concurrency = args.concurrency if args.concurrency is not None else settings.limits.concurrency
    if not args.dry_run:
        # the open files the run will hold, before anything is sent or written
        from poisson_tasks import _open_files

        try:
            _open_files.check(min(max(1, concurrency), len(plan.seeds) * plan.attempts))
        except _open_files.OpenFilesRefused as refused:
            raise Refusal(str(refused)) from None
    model = settings.model

    # a run its provider would refuse is refused as that, whether or not the key is set
    takes_none = config.tool_calls_refused(settings)
    # the key's presence, with no network, then what the provider says of the key and the model:
    # what a run refuses for, once its plan is shown
    unset: str | None = None
    turned_down: str | None = None
    if (takes_none is None and model.api_key_env and not args.offline
            and not providers.key_is_set(model.api_key_env)):
        unset = f"{providers.check_key(model).detail}; nothing was spent"

    from poisson_tasks import runs

    try:
        folder = runs.find_run(plan, Path(ctx.config_path).parent / settings.output.runs,
                               again=args.again, name=args.run)
        # a complete run sends nothing more, so it still reports itself
        if takes_none is not None and folder.status != "complete":
            raise takes_none
        # a folder on the user's own tools that an earlier version scored with its calls out of
        # order can never be carded, so it is not resumed: the episodes left would be paid for,
        # and it is refused before the endpoint is asked anything (a `ValueError`)
        if plan.own is not None and folder.status == "resume":
            from poisson_tasks import calibration

            calibration.refuse_scored_out_of_order(Path(folder.path))
    except ValueError as refused:
        raise Refusal(str(refused), refused_next(ctx, settings, refused)
                      if refused is takes_none else ()) from None

    _refuse_held(Path(folder.path))
    spent = _Spent.of(folder, settings)
    if folder.status == "complete":  # nothing is left to send, so no key is asked for
        kept, total = _kept_and_total(plan, folder)
        return _done(ctx, folder, kept, total, 0, spent)

    # the free key check
    key_words = "not checked (--offline)"
    if args.offline:
        key_words = ("not checked (--offline)" if model.api_key_env
                     else f"none needed for {model_words(model)}")
    elif unset is not None:
        key_words = "not set"
    else:
        try:
            check = providers.check_key(model)
        except config.ConfigError as refused:
            raise Refusal(str(refused)) from None
        if check.status in (providers.REFUSED, providers.MODEL_MISSING, providers.UNREACHABLE):
            turned_down = f"{check.detail}; nothing was spent"
        if check.status == providers.NOT_CHECKABLE:
            key_words = f"{providers.NOT_CHECKABLE} ({check.detail})"
        elif model.api_key_env or turned_down is not None:
            key_words = check.status
        else:
            key_words = f"none needed; {check.detail}"

    # the tasks and their contrast; on the user's own tools every task is
    # made, and a tool file that no longer has the plan's digest is refused here
    from poisson_tasks import arms, knobs, tasks

    uncompared: Any = None
    if plan.own is not None:
        from poisson_tasks import own_compared

        try:
            uncompared = own_compared.find_in_plan(plan)
        except ValueError as refused:
            raise Refusal(str(refused)) from None
    for seed in plan.seeds if plan.own is None else ():
        bundles = {spec: tasks.generate(spec, seed) for spec in plan.arms}
        for knob in dict.fromkeys(spec.knob for spec in plan.arms):
            group: dict[str, Any] = {knobs.arm_id(spec): bundle for spec, bundle in
                                     bundles.items() if spec.knob == knob}
            if len(group) < 2:
                continue
            report = knobs.check_pins(group)
            if report.refused:
                raise Refusal(arms.describe_pins(report))

    # a folder started with another generator or tool contract than this install's holds
    # other tasks, and one made on another verifiers asked its model another way, so neither is
    # resumed; a folder that owes nothing was answered above
    from poisson_tasks import provenance

    try:
        provenance.check_resume(Path(folder.path), provenance.produced_by(plan),
                                name=shown(folder.path))
        provenance.check_harness_version(Path(folder.path), name=shown(folder.path))
    except ValueError as refused:
        raise Refusal(str(refused)) from None

    # the plan
    kept, total = _kept_and_total(plan, folder)
    left = total - kept
    estimate = None
    try:
        estimate = runs.estimate(plan)
    except (OSError, ValueError) as reason:
        ui.note(f"no estimate: {reason}; the cap is what holds")
    share = left / total if total else 0.0
    expected_dollars = (estimate.dollars_expected * share
                        if estimate is not None and estimate.dollars_expected is not None
                        else None)
    expected_tokens = estimate.tokens_expected * share if estimate is not None else None
    cap_words = _cap_words(caps)
    about = ""
    if expected_dollars is not None:
        about = f"about {_format.about(expected_dollars)}"
    elif expected_tokens is not None:
        about = f"about {_format.count(expected_tokens)} tokens"
    if folder.status == "resume":
        sentence = (f"{_format.count(left)} of {_format.count(total)} episodes left against "
                    f"{model.name}: {about + ' more, ' if about else ''}and the run stops at "
                    f"{cap_words}")
    else:
        sentence = (f"{_format.count(total)} episodes against {model.name}: "
                    f"{about + ', ' if about else ''}and the run stops at {cap_words}")
    rows: list[Any] = [Row("tasks", plan_words(plan) + " · " + (
        "leaky" if any(spec.strictness == "leaky" for spec in plan.arms) else "strict"))]
    if plan.own is not None:
        rows.append(Row("your tools", own_plan_words(plan)))
        rows += not_compared_rows(ctx, uncompared, str(plan.own["file"]), None if (
            own_compared.read_of_each(plan) is None) else " (--dry-run --json lists them)")
    if folder.status == "resume":
        rows.append(Row("resume", f"{_format.count(kept)} of {_format.count(total)} episodes "
                                  f"kept, {spent.words}"))
    key_part = (f"key in {model.api_key_env}: {key_words}" if model.api_key_env
                else key_words)
    rows.append(Row("model", f"{model_words(model)} · {key_part}"))
    if estimate is not None:
        rows.append(Row("calls", f"{_format.count(estimate.calls_min * share)} if every task is "
                                 f"solved the shortest way · about "
                                 f"{_format.count(estimate.calls_expected * share)} expected · "
                                 f"at most {_format.count(estimate.calls_at_cap * share)} "
                                 f"({plan.max_model_calls} per episode)"))
        if expected_dollars is not None:
            rows.append(Row("cost", f"about {_format.about(expected_dollars)} expected · the "
                                    f"run stops at {cap_words}"))
        else:
            rows.append(Row("cost", f"no price, so no dollar figure: about "
                                    f"{_format.count(expected_tokens or 0)} tokens expected · "
                                    f"the run stops at {cap_words}"))
    else:
        rows.append(Row("cost", f"no estimate for this install; the run stops at {cap_words}"))
    if config.cache_writes_billed(model):
        rows.append(Row("cache", f"{model.name} bills cache writes at 1.25 times the input price, "
                                 "which is not in this figure or the cap: they can add a quarter "
                                 "of the input cost at most"))
    if estimate is not None:
        rows.append(Row("estimate", _estimate_words(estimate, own=plan.own is not None)))
    rows.append(Row("harness", HARNESS_LINE))
    rows.append(Row("folder", _folder_words(ctx, folder)))
    plan_result = Result(
        schema=SCHEMA, verdict="plan", tone="neutral", sentence=sentence, rows=rows,
        data={"episodes": total, "left": left, "model": model.name, "folder": folder.name,
              "estimate": None if estimate is None else {
                  "dollars": expected_dollars, "tokens": expected_tokens,
                  "source": estimate.source, "same_model": estimate.same_model},
              "cap": {"spend_usd": caps["spend_usd"], "tokens": caps["tokens"]},
              **({} if uncompared is None else uncompared.key())},
    )
    # the cap against the estimate, before the question (`docs/cli-look.md`, rule 7)
    over: str | None = None
    if caps["spend_usd"] is not None and expected_dollars is not None:
        if (spent.dollars or 0.0) + expected_dollars > float(caps["spend_usd"]):
            over = (f"this plan is expected to cost about "
                    f"{_format.about((spent.dollars or 0.0) + expected_dollars)} and the cap is "
                    f"{_format.dollars(float(caps['spend_usd']))}, so it would stop partway; "
                    "nothing was spent")
            suggestion = ctx.command("run", "--spend-cap", _suggested_cap(
                (spent.dollars or 0.0) + expected_dollars))
    elif caps["tokens"] is not None and expected_tokens is not None and caps["spend_usd"] is None:
        if spent.tokens + expected_tokens > int(caps["tokens"]):
            needed = int(math.ceil(2 * (spent.tokens + expected_tokens)))
            over = (f"this plan is expected to use about "
                    f"{_format.count(spent.tokens + expected_tokens)} tokens and the cap is "
                    f"{_format.count(int(caps['tokens']))} tokens, so it would stop partway; "
                    "nothing was spent")
            suggestion = ctx.command("run", "--token-cap", str(needed))
    if args.dry_run:
        if over is not None:
            ui.note(over)
        if unset is None and turned_down is None:
            return plan_result
    ctx.show(plan_result)
    if unset is not None:
        raise Refusal(unset)
    if turned_down is not None:
        raise Refusal(turned_down)
    if over is not None:
        raise Refusal(over, [suggestion])

    # the question
    if not args.yes:
        if not sys.stdin.isatty():
            raise Refusal("stdin is not a terminal; pass --yes to start")
        try:
            wanted = ui.confirm("Start?", False)
        except KeyboardInterrupt:
            raise Stopped(Result(schema=SCHEMA, verdict="stopped", tone="warn",
                                 sentence="not started; nothing was spent", exit=130)) from None
        if not wanted:
            raise Stopped(Result(schema=SCHEMA, verdict="stopped", tone="warn",
                                 sentence="not started; nothing was spent", exit=1))

    # the run
    path = Path(folder.path)
    path.mkdir(parents=True, exist_ok=True)
    if model.provider in ("ollama", "vllm") and not (path / "serving.json").exists():
        facts = providers.server_facts(model)
        (path / "serving.json").write_text(json.dumps(facts, indent=2, sort_keys=True) + "\n",
                                           encoding="utf-8")
    from poisson_tasks.cli import reclaim_logging

    reclaim_logging()
    arm_counts = []
    per_arm = len(plan.seeds) * plan.attempts
    for spec in plan.arms:
        kept_here = 0
        traces = path / arm_folder(spec) / "traces.jsonl"
        if traces.is_file():
            kept_here = sum(1 for line in traces.read_bytes().splitlines(keepends=True)
                            if line.endswith(b"\n") and b'"ok": true' in line)
        arm_counts.append((knobs.arm_id(spec), per_arm, min(kept_here, per_arm)))
    try:
        with _locked(path), _stdin_closed(), ui.progress(total=total, arms=arm_counts,
                                                         folder=str(path)) as progress:
            result = runs.run_plan(plan, folder, caps=caps, concurrency=concurrency,
                                   events=progress.advance)
    except KeyboardInterrupt:
        kept_now, _ = _kept_and_total(plan, folder)
        spent_now = _Spent.of(folder, settings)
        raise Stopped(Result(
            schema=SCHEMA, verdict="stopped", tone="warn",
            sentence=f"interrupted: {_format.count(kept_now)} of {_format.count(total)} episodes "
                     f"kept{spent_now.after}; nothing was lost",
            rows=[Row("folder", shown(folder.path)), *spent_now.rows],
            next=[_resume_command(ctx, folder)], exit=130,
            data={"folder": folder.name, "stop": "interrupted", "episodes_kept": kept_now,
                  "episodes_total": total, "episodes_owed": total - kept_now, **spent_now.data},
        )) from None
    return _ended(ctx, settings, plan, folder, result, total)


LOCK_FILE = "run.lock"


def _holder(path: Path) -> str:
    try:
        held = json.loads((path / LOCK_FILE).read_text(encoding="utf-8"))
        return f" (pid {int(held['pid'])}, since {held['since']})"
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def _refuse_held(path: Path) -> None:
    """A folder whose lock another process holds is refused before anything is sent (G9)."""
    import fcntl

    lock = path / LOCK_FILE
    if not lock.is_file():
        return
    with open(lock, "rb") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refusal(f"{shown(path)} is being run by another process{_holder(path)}; "
                          "nothing was spent") from None
        fcntl.flock(handle, fcntl.LOCK_UN)


def _same_file(handle: Any, lock: Path) -> bool:
    """Whether `lock` names the file `handle` has open: the same device and inode."""
    try:
        named = os.stat(lock)
    except OSError:
        return False
    held = os.fstat(handle.fileno())
    return (named.st_dev, named.st_ino) == (held.st_dev, held.st_ino)


@contextlib.contextmanager
def _locked(path: Path) -> Iterator[None]:
    """The run's length holding `<run folder>/run.lock`, with the pid and start time in it; the
    file is removed when the run ends, by the run that holds it and by no other.

    The hold is an advisory `flock`, so a process that dies loses it whatever it was doing, and a
    file left by one that was killed is only a file: the next run takes it and removes it in its
    turn.  Removing the file at the end opens one race, and the first lines below close it.  A
    run that opened the file just before the run holding it removed it would be given a `flock`
    on a file that has no name, while a third run made a new file and held that: two holders.  So
    after the `flock` the file is checked to be the one the path names now, and if it is not, the
    run opens the path again.  The holder removes the file while it still holds it, and only if
    the path still names the file it holds (someone may have removed it and another run made it
    again, and that run's file is not ours to remove)."""
    import fcntl
    import time

    lock = path / LOCK_FILE
    while True:
        handle = open(lock, "a+", encoding="utf-8")
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            handle.close()
            raise Refusal(f"{shown(path)} is being run by another process{_holder(path)}; "
                          "nothing was spent") from None
        except BaseException:
            handle.close()
            raise
        if _same_file(handle, lock):
            break
        handle.close()
    try:
        handle.seek(0)
        handle.truncate()
        handle.write(json.dumps({"pid": os.getpid(), "since": time.strftime(
            "%H:%MZ", time.gmtime())}) + "\n")
        handle.flush()
        yield
    finally:
        try:
            if _same_file(handle, lock):
                lock.unlink()
        except OSError:
            pass
        handle.close()


@contextlib.contextmanager
def _stdin_closed() -> Iterator[None]:
    """The run's length with standard input pointed at nothing.  The harness's programs inherit
    this process's descriptors, and one that finds a terminal on its input takes it over: the
    tool server never comes up (verifiers polls for it for 180 seconds), and the terminal is
    revoked for this process when that program exits.  Nothing reads stdin during a run; the
    question was asked before it, and Ctrl-C arrives as a signal."""
    try:
        if not os.isatty(0):
            yield
            return
    except (OSError, ValueError):
        yield
        return
    kept = os.dup(0)
    try:
        with open(os.devnull) as nothing:
            os.dup2(nothing.fileno(), 0)
        yield
    finally:
        os.dup2(kept, 0)
        os.close(kept)


def _resume_command(ctx: Context, folder: Any, *options: str) -> str:
    """`run` again, naming the folder when the user named one or asked for another."""
    if ctx.args.again or ctx.args.run is not None:
        options = ("--run", folder.name, *options)
    return ctx.command("run", *options)


def _same_options(ctx: Context) -> list[str]:
    """The caps and the concurrency this `run` was given on its command line, to give again."""
    args = ctx.args
    given = [("--spend-cap", args.spend_cap), ("--token-cap", args.token_cap),
             ("--concurrency", args.concurrency)]
    return [word for flag, value in given if value is not None for word in (flag, str(value))]


def _done(ctx: Context, folder: Any, kept: int, total: int, owed: int, spent: _Spent,
          produced_by: Any = None) -> Result:
    words = spent.after or f", {_format.count(spent.tokens)} tokens"
    if owed:
        owed_words = _format.plural(owed, "failed and is owed again",
                                    "failed and are owed again")
        sentence = (f"{_format.count(kept)} of {_format.count(total)} episodes kept; "
                    f"{owed_words}{words}")
        nexts = [_resume_command(ctx, folder), ctx.command("card")]
    else:
        sentence = f"{_format.count(kept)} of {_format.count(total)} episodes{words}"
        nexts = [ctx.command("card")]
    return Result(
        schema=SCHEMA, verdict="done", sentence=sentence,
        rows=[Row("folder", shown(folder.path)), *spent.rows], next=nexts,
        data={"folder": folder.name, "episodes_kept": kept, "episodes_total": total,
              "episodes_owed": owed, **spent.data, "produced_by": produced_by},
    )


def _effort_to_try(error: str, effort: str) -> str | None:
    """The reasoning effort to set when every episode ended in `error`, or `None` when the error is
    not about it: a 400 that names `reasoning_effort`.  `"none"` when the provider says so or the
    model's own default was refused, else the field left out of the request."""
    if not re.match(r"400\b", error) or "reasoning_effort" not in error:
        return None
    if effort != "none" and (effort == "not sent" or re.search(r"""['"`]none['"`]""", error)):
        return "none"
    return "not sent"


def _ended(ctx: Context, settings: Any, plan: Any, folder: Any, result: Any,
           total: int) -> Result:
    # what a stop left is owed whether or not this call reached it, so what it ran does not count
    kept = min(max(total - result.episodes_owed, 0), total)
    spent = _Spent(result.spend, result.tokens, result.answers_without_usage,
                   result.calls_broken_off)
    if result.verdict == "done":
        return _done(ctx, folder, kept, total, result.episodes_owed, spent, result.produced_by)
    reason = result.stop_reason
    data = {"folder": folder.name, "stop": reason, "episodes_kept": kept,
            "episodes_total": total, "episodes_owed": result.episodes_owed, **spent.data,
            "produced_by": result.produced_by}
    rows: list[Any] = [Row("folder", shown(folder.path)), *spent.rows]
    document = []
    nexts = []
    exit_code = 3
    if reason in ("spend_cap", "token_cap"):
        if reason == "spend_cap":
            cap = _format.dollars(float(ctx.args.spend_cap)) if ctx.args.spend_cap is not None \
                else "the cap"
            raised = max(1.0, float(math.ceil(2 * (spent.dollars or 0.0) + 1e-9)))
            nexts.append(ctx.command("run", "--spend-cap", f"{raised:.2f}"))
            # an amount can be "of" the cap, and "not known" cannot
            of_cap = f" of {cap}" if spent.tokens or not spent.not_counted else ""
            sentence = (f"the spend cap: {_format.count(kept)} of {_format.count(total)} "
                        f"episodes, {spent.words}{of_cap}; the rest are owed")
        else:
            raised_tokens = 2 * spent.tokens or 2_000_000
            nexts.append(ctx.command("run", "--token-cap", str(raised_tokens)))
            sentence = (f"the token cap: {_format.count(kept)} of {_format.count(total)} "
                        f"episodes, {spent.token_words}; the rest are owed")
    elif reason == "no_usage":
        sentence = (f"the endpoint reports no usage, so no spend cap can be held: "
                    f"{_format.count(kept)} of {_format.count(total)} episodes kept, "
                    f"{spent.words}; the rest are owed")
        rows.append(Row("to go on", "have the endpoint report usage; or, with nothing counting "
                                    "what it spends, take [model.price] out of "
                                    f"{Path(ctx.config_path).name} and set tokens under [limits] "
                                    "in place of spend_usd" + (
                                        "" if ctx.args.spend_cap is None
                                        else ", and leave out --spend-cap")))
        nexts.append(_resume_command(ctx, folder, *_same_options(ctx)))
    elif reason == "provider_exhausted":
        sentence = (f"the provider says the account is out of credit after "
                    f"{_format.count(kept)} episodes{spent.after}")
    elif reason == "failure_streak":
        first = result.first_error or "no error was recorded"
        sentence = (f"the first {_format.count(result.episodes_run)} episodes all failed before "
                    f"the model answered: {first}; nothing was scored")
        effort = _effort_to_try(first, settings.decoding.reasoning_effort)
        if effort is not None:
            nexts.append(effort_command(ctx, settings, effort))
    elif reason == "watchdog":
        sentence = ("nothing happened: no model call and no finished episode before the "
                    "start-up watchdog fired; the last lines of run.log follow")
        tail = [line for line in (result.log_tail or "").splitlines() if line.strip()]
        document = [Part_lines("the last lines of run.log", tail)]
        nexts.append(_resume_command(ctx, folder))
    elif reason == "interrupted":
        sentence = (f"interrupted: {_format.count(kept)} of {_format.count(total)} episodes "
                    f"kept{spent.after}; nothing was lost")
        nexts.append(_resume_command(ctx, folder))
        exit_code = 130
    else:
        sentence = (f"the run stopped ({reason}): {_format.count(kept)} of "
                    f"{_format.count(total)} episodes kept{spent.after}")
        nexts.append(_resume_command(ctx, folder))
    return Result(schema=SCHEMA, verdict="stopped", tone="warn", sentence=sentence, rows=rows,
                  document=document, next=nexts, exit=exit_code, data=data)


def Part_lines(title: str, lines: list[str]) -> Any:
    from poisson_tasks.cli._result import Part

    return Part(title, "lines", lines)
