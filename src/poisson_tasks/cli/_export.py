"""`export`: write the configs another runner reads, or two finished runs for Poisson Prove.

Two targets, each with options of its own, and one that belongs to the other is refused by name.

`--to verifiers`, the default: one eval config per arm, each the one `run` uses for that arm,
written as JSON (TOML cannot carry a plain arm's missing control arm), and the command that
runs it, with verifiers' `eval` by absolute path.  Beside them, `produced_by.json`: what produces
the plan's tasks (`provenance.produced_by`), with no time in it, so two exports of one plan write
the same bytes.  The configs carry nothing of it, since they are what `run` sends.  It reads no
key and opens no socket: a config that would send a key over plain http to another machine is
refused before anything is written.

`--to prove BEFORE AFTER`: the two folders `test` wrote for two versions of an agent, as two runs in
a Prove store, and the `poisson-prove diff` that compares them (`poisson_tasks.prove_export`).  It
reads no settings file, and it says what was counted and never which run did better: Prove works
that out.
"""

from __future__ import annotations

import json
import shlex
import sysconfig
from pathlib import Path
from typing import Any

from poisson_tasks import config, providers
from poisson_tasks.arms import split_prefix
from poisson_tasks.cli import _format
from poisson_tasks.cli._common import (
    Context,
    arm_folder,
    load_settings,
    need_tokenizer,
    need_verifiers,
    plan_words,
    refuse_overwrite,
    resolve,
    settings_root,
    shown,
    split_of,
)
from poisson_tasks.cli._result import Part, Refusal, Result, Row, Stopped, Usage

SCHEMA = "poisson-tasks.export/1"
LEAVES_OUT = (
    "run that way, eval leaves out what run adds (the plan, the instrument tally, the "
    "out-of-credit stop, the failure-streak stop and the watchdog), and it exits 0 when every "
    "episode errored"
)
DISPLAY = (
    "eval marks [success ] on every episode that ended without an error, whatever it scored "
    "(reward= is the score), and its usage line counts each conversation once, so the dollars "
    "it implies are less than the run spent"
)
"""What verifiers 0.3.1's `eval` display means (#30).  Both words are verifiers': the label is
`"error" if t.has_error else "success"` and the usage line sums `num_input_tokens`, the input
counted once, where every model call sends the conversation again and is billed for it.  The
card and `run` price each call's own usage, and the page `docs/verifiers-export.md` says where
the real figure is.  `tests/test_fx_export_display_note.py` holds the note to the installed
verifiers."""
SPENDS = ("Each of these runs calls the model and spends money with no cap; {run} is the way "
          "with a cap.")
"""The warning printed right above the commands (pass two's N6), in plain English."""


def _eval_path() -> Path:
    scripts = Path(sysconfig.get_path("scripts"))
    program = scripts / "eval"
    if program.is_file():
        return program
    raise Refusal(
        f"verifiers' eval is not beside this Python ({program} is not there); install verifiers "
        "in this environment and run again"
    )


RUNNERS = ("verifiers", "prove")
STORE = "prove-runs"
"""The store `--to prove` writes to by default, which is where `poisson-prove` looks by default."""


def _refuse_options(ctx: Context) -> None:
    """Refuse an option of the other target, and any number of folders but two for `--to prove`:
    the first of them in the order here."""
    args = ctx.args
    if args.to == "prove":
        wrong = [
            (args.out is not None, "--out is for --to verifiers; --to prove writes to --store"),
            (args.force, "--force is for --to verifiers; --to prove never writes over a run"),
            (ctx.config_given, "--config is for --to verifiers; --to prove reads the two folders "
                               "and no settings file"),
            (len(args.folders) != 2, "--to prove takes two folders, the earlier run first"),
        ]
    else:
        wrong = [
            (args.folders, "folders are for --to prove; --to verifiers reads the settings file"),
            (args.store is not None, "--store is for --to prove; --to verifiers writes to --out"),
            (args.arm, "--arm is for --to prove; --to verifiers writes every setting of the "
                       "settings file"),
            (args.no_whole_set, "--no-whole-set is for --to prove"),
            (args.shared_jobs, "--shared-jobs is for --to prove"),
            (args.accept is not None, "--accept is for --to prove"),
        ]
    for given, sentence in wrong:
        if given:
            raise Usage(sentence)


def _to_prove(ctx: Context) -> Result:
    from poisson_tasks import prove_export

    args = ctx.args
    store = STORE if args.store is None else args.store
    before, after = args.folders
    # an option typed after a bare `--` would be read as a folder
    end = ctx.typed.index("--") if "--" in ctx.typed else len(ctx.typed)
    again = ctx.command(*ctx.typed[:end], "--shared-jobs", *ctx.typed[end:], settings=False)
    try:
        prove_export.need_prove()
        pair = prove_export.read_pair(before, after, settings=args.arm, shared=args.shared_jobs,
                                      again=again)
        comparison = prove_export.compare(pair, whole_set=not args.no_whole_set,
                                          accept=args.accept)
        states = prove_export.states(store, comparison.runs)
    except prove_export.Refused as refused:
        raise Refusal(refused.said, refused.next) from None
    try:
        for run, state in zip(comparison.runs, states, strict=True):
            prove_export.write(store, run, state)
    except KeyboardInterrupt:
        if not prove_export.changed(store, comparison.runs, states):
            raise
        raise Stopped(Result(
            schema=SCHEMA, verdict="stopped", tone="warn", exit=130,
            sentence="interrupted: the same command finishes it")) from None
    return _stored(store, comparison)


def _stored(store: str, comparison: Any) -> Result:
    """What is said of the two runs once they are in the store."""
    pair = comparison.pair
    jobs, compared, settings = len(pair.jobs), len(pair.compared), list(pair.sizes)
    sides = [{"run": run.id, "folders": [folder.given], **comparison.figures(side)}
             for side, (run, folder) in enumerate(zip(comparison.runs, pair.folders, strict=True))]
    rows = [Row(label, _side_words(side, compared))
            for label, side in zip(("before", "after"), sides, strict=True)]
    if jobs != compared:
        first, second = (_format.count(side["could_not_be_judged"]) for side in sides)
        which = "it" if jobs - compared == 1 else "each"
        rows.append(Row("left out", f"{_format.plural(jobs - compared, 'job')}, from both runs: an "
                                    f"attempt at {which} could not be judged ({first} in the first "
                                    f"run, {second} in the second)"))
    rows.append(Row("settings", f"{_format.count(len(settings))}, "
                                f"{'each ' if len(settings) > 1 else ''}compared on its own; a job "
                                "passes when every attempt compared passed"))
    if comparison.requests is not None:
        rows.append(Row("whole set", f"one row more: the {_format.plural(compared, 'job')} ask for "
                                     f"{_format.plural(comparison.requests, 'different thing')}, "
                                     "and one of those passes when every job asking for it passed"))
    rows += [Row("note", note) for note in pair.notes]
    diff = ["poisson-prove", "diff", *(run.id for run in comparison.runs)]
    if store != STORE:
        diff += ["--store", store]
    return Result(
        schema=SCHEMA, verdict="ok", rows=rows, next=[shlex.join(diff)],
        sentence=f"both runs are in {store}: the same {_format.plural(jobs, 'job')} in each, "
                 f"{_format.plural(pair.attempts, 'attempt')} at a job",
        data={"to": "prove", "store": store, "before": sides[0], "after": sides[1], "jobs": jobs,
              "jobs_compared": compared, "attempts": pair.attempts, "settings": settings,
              "whole_set": comparison.requests is not None, "requests": comparison.requests,
              "notes": list(pair.notes)})


def _side_words(side: dict[str, Any], compared: int) -> str:
    """`payments-2-cd2d80  100 of 110 jobs passed`, and the attempts that count as failed though
    their check never ran."""
    text = (f"{side['run']}  {_format.count(side['passed'])} of "
            f"{_format.plural(compared, 'job')} passed")
    for key, words in (("ran_out_of_time", "ran out of time"),
                       ("ended_without_reply", "ended with an error or no reply")):
        if side[key]:
            text += f" · {_format.plural(side[key], 'attempt')} {words}, counted as failed"
    return text


def export(ctx: Context) -> Result:
    args = ctx.args
    if args.to not in RUNNERS:
        raise Usage(f'"{args.to}" is not a runner export writes for; it is one of '
                    f"{_format.words(RUNNERS, 'or')}")
    _refuse_options(ctx)
    if args.to == "prove":
        return _to_prove(ctx)
    need_verifiers(ctx, f"export --to {args.to}", SCHEMA)
    need_tokenizer(ctx, SCHEMA)
    settings = load_settings(ctx)
    try:
        providers.refuse_plain_http_key(settings.model)
    except config.ConfigError as refused:
        raise Refusal(str(refused)) from None
    plan = resolve(settings, settings_root(ctx))
    folder = Path(args.out) if args.out is not None else Path(ctx.config_path).parent / "export"
    from poisson_tasks import provenance, runs

    paths = [folder / f"{spec.split}-{arm_folder(spec)}.json" for spec in plan.arms]
    record_path = folder / f"{split_prefix(split_of(plan))}produced_by.json"
    refuse_overwrite([*paths, record_path], args.force, ctx, "export", "--to", "verifiers")
    program = _eval_path()
    try:
        record = provenance.produced_by(plan)
    except ValueError as refused:
        raise Refusal(str(refused)) from None
    folder.mkdir(parents=True, exist_ok=True)
    commands = []
    for spec, path in zip(plan.arms, paths, strict=True):
        mapping = runs.verifiers_config(plan, spec)
        mapping["output_dir"] = str(folder)
        path.write_text(json.dumps(mapping, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")
        # Quoted as a POSIX shell reads it, so a space in either path does not split it; a
        # path with nothing to quote prints as it is.
        commands.append(f"{shlex.quote(str(program))} @ {shlex.quote(shown(path))}")
    record_path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
    return Result(
        schema=SCHEMA, verdict="ok",
        sentence=f"wrote {_format.plural(len(paths), 'verifiers config')}, one per arm: "
                 f"{plan_words(plan)}",
        rows=[Row("note", LEAVES_OUT), Row("note", DISPLAY)],
        document=[Part(SPENDS.format(run=ctx.command('run')), "lines", commands)],
        data={"files": [str(path) for path in paths], "commands": commands,
              "notes": [LEAVES_OUT, DISPLAY], "produced_by": record},
    )
