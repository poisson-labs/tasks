"""`generate`: make the plan's tasks with no model and no network, and look at one.

The tokenizer file is checked before anything that generates is imported.  The plan is the
settings file's, or the flags' (`--arm`, or `--knob` with `--levels`); in a folder whose settings
file has `[own]` the flags change the settings file's plan and its `[own]` table is kept, so an arm
named by a flag is the one `generate` writes, on your tools, and never the built-in table's.
On the built-in tasks `--arm` and `--knob` take the settings file's seeds or count, strictness,
split and generator version, and the files go in its tasks folder; an option wins over the file.
With no settings file they are ten strict tasks an arm, in `./tasks`.
With neither `--arm` nor `--knob`, `--seeds`, `--tasks-per-level`, `--split` and
`--generator-version` change the settings file's plan on either kind of tasks, and an option that is
read only beside one of the two is refused.  So is one that changes nothing beside them: `--levels`
and the controls beside `--arm`, and `--seeds` together with `--tasks-per-level`.  `--task` and
`--seed` name the task `--show` prints, and are refused without it.  `--show` and `--print` are
two ways to look, so the two together are refused, and `--out` and `--force`, which are about the
files written, are refused beside either.  The split is the settings
file's whatever other option is given, and `--split` wins over it.
Every task is made, the contrast is checked through the pin ledger seed by seed, and only then
are the files written, one per arm, each line the task in the wire form other runners read;
`--print` sends the same lines to stdout and `--show` prints one task in full and writes
nothing.  On the user's own tools (a settings file with `[own]`) the tasks are the own
generator's, written in the own export's wire form; there is no pin ledger there, the contrast
being the generator's own.
"""

from __future__ import annotations

import dataclasses
import difflib
import json
import sys
from pathlib import Path
from typing import Any

from poisson_tasks import arms, config
from poisson_tasks.cli import _format
from poisson_tasks.cli._common import (
    Context,
    arm_folder,
    arm_from_typed,
    load_settings,
    need_tokenizer,
    not_compared_rows,
    own_plan_words,
    plan_words,
    refuse_overwrite,
    refuse_seed_outside_plan,
    resolve,
    settings_exist,
    settings_root,
    shown,
    split_key,
    split_of,
)
from poisson_tasks.cli._result import Part, Refusal, Result, Row, Usage

SCHEMA = "poisson-tasks.generate/1"


def _plan_from_flags(ctx: Context, split: str, beside: Any | None = None) -> tuple[Any, Path]:
    """The flags' plan with its tasks on `split`, and where its files go by default.  With `beside`,
    a settings file on the built-in tasks, the arms of `--arm` are on that file's own tasks."""
    args = ctx.args
    flags: list[str] = []
    if args.knob is not None:
        flags += ["--recipe", "custom", "--knob", args.knob]
        if args.levels is not None:
            flags += ["--levels", args.levels]
        if args.controls is not None:
            flags.append("--controls" if args.controls else "--no-controls")
        if args.strictness is not None:
            flags += ["--strictness", args.strictness]
    if args.seeds is not None:
        flags += ["--seeds", args.seeds]
    elif args.tasks_per_level is not None:
        flags += ["--tasks-per-level", str(args.tasks_per_level)]
    if args.generator_version is not None:
        flags += ["--generator-version", args.generator_version]
    flags += ["--split", split]
    if args.arm:
        # the options first: one that is wrong is a command-line mistake, whatever the file says
        try:
            made = config.config_from_init_args(flags)
            decoding = config.resolve_plan(made).decoding
        except config.ConfigError as refused:
            raise Usage(str(refused)) from None
        # The file's own tasks, as `verify --arm` takes them: its seeds, strictness and generator
        # version, unless an option says another.
        held = None
        if beside is not None:
            if args.generator_version is not None:
                beside = dataclasses.replace(beside, tasks=dataclasses.replace(
                    beside.tasks, generator_version=args.generator_version))
            held = resolve(beside, settings_root(ctx))
        version = (args.generator_version or (beside.tasks.generator_version if beside else None)
                   or arms.DEFAULT_GENERATOR_VERSION)
        strictness = (args.strictness or (beside.measure.strictness if beside else None)
                      or "strict")
        # A repeated `--arm` names one arm: it is taken once, in the place it was first given.
        specs = tuple(dict.fromkeys(
            arm_from_typed(arm_id, strictness=strictness, split=split,
                           generator_version=version)
            for arm_id in args.arm
        ))
        if held is not None and args.seeds is None and args.tasks_per_level is None:
            seeds = held.seeds
        elif made.tasks.seeds is not None:
            seeds = made.tasks.seeds
        else:
            from poisson_tasks import calibration

            seeds = calibration.seed_list()[: made.tasks.per_level or 10]
        plan = config.Plan(
            preset="custom", arms=specs, seeds=tuple(seeds), attempts=made.tasks.attempts,
            model=made.model, decoding=decoding,
            max_model_calls=made.limits.max_model_calls,
        )
        return plan, Path("tasks")
    try:
        made = config.config_from_init_args(flags)
        plan = config.resolve_plan(made)
    except config.ConfigError as refused:
        raise Usage(str(refused)) from None
    return plan, Path("tasks")


def _without(argv: list[str], names: tuple[str, ...]) -> list[str]:
    """`init`'s argv without the flags `names` and their values."""
    switches = {flag.flag for flag in (*config.INIT_FLAGS, *config.OWN_INIT_FLAGS)
                if flag.type == "switch"}
    out: list[str] = []
    index = 0
    while index < len(argv):
        step = 1 if argv[index] in switches or argv[index] == "--yes" else 2
        if argv[index] not in names:
            out += argv[index:index + step]
        index += step
    return out


def _settings_beside(ctx: Context) -> Any | None:
    """The settings file's config, or `None` when there is no file and none was named."""
    if not settings_exist(ctx) and not ctx.config_given:
        return None
    return load_settings(ctx)


def _refuse_alone(args: Any) -> None:
    """With neither `--arm` nor `--knob`, refuse an option that is read only beside one of them:
    the settings file's plan has its own levels, control arms and strictness."""
    for option, given, needs in (
        ("--levels", args.levels is not None, "--knob"),
        ("--controls" if args.controls else "--no-controls", args.controls is not None, "--knob"),
        ("--strictness", args.strictness is not None, "--knob or --arm"),
    ):
        if given:
            raise Usage(f"{option} is read only with {needs}; alone it would change nothing, so "
                        "it is refused")


def _refuse_beside(args: Any) -> None:
    """Beside `--arm` or `--knob`, refuse an option that would change nothing: an arm id holds its
    own level and control, and a plan takes its tasks from a list of seeds or from a count."""
    for option, given in (
        ("--levels", args.levels is not None),
        ("--controls" if args.controls else "--no-controls", args.controls is not None),
    ):
        if args.arm and given:
            raise Usage(f"{option} is read only with --knob; beside --arm, which names each arm "
                        "whole, it would change nothing, so it is refused")
    if args.seeds is not None and args.tasks_per_level is not None:
        raise Usage("--seeds and --tasks-per-level are two ways to choose the tasks; give one of "
                    "them")


def _refuse_task(args: Any) -> None:
    """`--task` and `--seed` each name the one task `--show` prints: refuse either without `--show`,
    and the two together."""
    for option, given in (("--task", args.task is not None), ("--seed", args.seed is not None)):
        if given and not args.show:
            raise Usage(f"{option} is read only with --show; without it, it would change nothing, "
                        "so it is refused")
    if args.task is not None and args.seed is not None:
        raise Usage("--task counts in the plan and --seed names one of its seeds; give one")


def _refuse_two_looks(args: Any) -> None:
    """`--show` prints one task and `--print` every task: refuse the two together."""
    if args.show and args.print:
        raise Usage("--show prints one task in full and --print every task as a line; give one of "
                    "them")


def _refuse_unwritten(args: Any) -> None:
    """`--out` and `--force` are about the files written: refuse either beside `--show` or
    `--print`, which write none."""
    for option, given in (("--out", args.out is not None), ("--force", args.force)):
        if given and (args.show or args.print):
            raise Usage(f"{option} is read only when files are written; "
                        f"{'--show' if args.show else '--print'} writes none, so it is refused")


def _own_plan_from_flags(ctx: Context, settings: Any) -> Any:
    """The settings file's plan with what the flags change, its `[own]` table kept, read through
    the command `init` would write it with, so a flag is refused as `init` refuses it.  On your
    own tools it is the plan of every flag, and `--arm` names arms of that plan: a name it does
    not hold is refused with the names it holds.  On the built-in tasks it is the plan of every
    flag but `--arm`, whose names need not be the file's (`_plan_from_flags`)."""
    args = ctx.args
    if settings.model.price is not None and settings.limits.spend_usd is None:
        # No `init` command writes a price with no dollar cap, and `equivalent_init_command`
        # refuses nothing else.  The cap shapes no task and is not in the plan, so one is filled
        # in, and no option is refused over it.
        settings = dataclasses.replace(settings, limits=dataclasses.replace(
            settings.limits, spend_usd=config.default_spend_cap(None)))
    command = config.equivalent_init_command(settings, prog="poisson-tasks")
    argv = command[command.index("init") + 1:]
    if args.knob is not None:
        argv = _without(argv, ("--recipe", "--knob", "--levels", "--dial", "--controls",
                               "--no-controls"))
        argv += ["--recipe", "custom", "--knob", args.knob]
        if args.levels is not None:
            argv += ["--levels", args.levels]
        if args.controls is not None:
            argv.append("--controls" if args.controls else "--no-controls")
        if args.strictness is not None:
            argv = _without(argv, ("--strictness",))
            argv += ["--strictness", args.strictness]
    if args.seeds is not None or args.tasks_per_level is not None:
        argv = _without(argv, ("--seeds", "--tasks-per-level"))
        if args.seeds is not None:
            argv += ["--seeds", args.seeds]
        if args.tasks_per_level is not None:
            argv += ["--tasks-per-level", str(args.tasks_per_level)]
    if args.generator_version is not None:
        argv = _without(argv, ("--generator-version",))
        argv += ["--generator-version", args.generator_version]
    if args.split is not None:
        argv = _without(argv, ("--split",))
        argv += ["--split", args.split]
    try:
        made = config.config_from_init_args(argv)
    except config.ConfigError as refused:
        raise Usage(str(refused)) from None
    plan = resolve(made, settings_root(ctx))
    if not args.arm:
        return plan
    from poisson_tasks import knobs

    held = {knobs.arm_id(spec): spec for spec in plan.arms}
    for name in args.arm:
        if name not in held:
            near = difflib.get_close_matches(name, list(held), n=1)
            hint = f"; did you mean {near[0]}?" if near else "."
            raise Usage(f"{name} is not an arm of this plan on your tools{hint} Its arms are "
                        f"{_format.words(list(held), 'or')}")
    try:
        # A repeated `--arm` names one arm: it is taken once, in the place it was first given.
        specs = tuple(dict.fromkeys(
            held[name] if args.strictness is None else arms.arm_from_id(
                name, strictness=args.strictness, split=held[name].split,
                generator_version=held[name].generator_version)
            for name in args.arm
        ))
    except ValueError as refused:
        raise Usage(str(refused)) from None
    return dataclasses.replace(plan, arms=specs)


def _plan(ctx: Context) -> tuple[Any, Path, int]:
    """The plan, where its files go, and the turn cap a run allows."""
    args = ctx.args
    if args.arm or args.knob is not None:
        if args.arm and args.knob is not None:
            raise Usage("--arm and --knob are two ways to name the arms; give one of them")
        _refuse_beside(args)
        beside = _settings_beside(ctx)
        if beside is not None:
            if beside.own is not None or args.knob is not None:
                plan = _own_plan_from_flags(ctx, beside)
            else:
                plan, _ = _plan_from_flags(ctx, args.split or beside.tasks.split, beside)
            folder = Path(ctx.config_path).parent / beside.output.tasks
            return plan, folder, beside.limits.max_model_calls
        plan, folder = _plan_from_flags(ctx, args.split or "eval")
        cap = config.INIT_FLAGS[[flag.flag for flag in config.INIT_FLAGS].index(
            "--max-model-calls")].default
        return plan, folder, int(cap)
    _refuse_alone(args)
    if not settings_exist(ctx) and not ctx.config_given:
        raise Refusal(
            f"there is no settings file at {ctx.config_path} and no --arm or --knob was given; "
            f"{ctx.command('init', settings=False)} writes one, or name the arms",
            [ctx.command("init")],
        )
    settings = load_settings(ctx)
    if (args.seeds, args.tasks_per_level, args.generator_version, args.split) == (None,) * 4:
        plan = resolve(settings, settings_root(ctx))
    else:
        plan = _own_plan_from_flags(ctx, settings)
    folder = Path(ctx.config_path).parent / settings.output.tasks
    return plan, folder, settings.limits.max_model_calls


def generate(ctx: Context) -> Result:
    args = ctx.args
    _refuse_two_looks(args)
    if args.print and ctx.json:
        # `--json` is one document on stdout and `--print` is one task line per task there, so
        # the two cannot both hold.  Refused as a command-line mistake, before anything is read.
        raise Usage("--print and --json cannot be used together: --print writes task lines to "
                    "stdout, and --json one document")
    _refuse_unwritten(args)
    _refuse_task(args)
    need_tokenizer(ctx, SCHEMA)
    plan, folder, turn_cap = _plan(ctx)
    if args.show:
        return _show(ctx, plan, turn_cap)
    if args.out is not None:
        folder = Path(args.out)

    from poisson_tasks import knobs, tasks

    made: dict[Any, list[Any]] = {spec: [] for spec in plan.arms}
    sentences: list[str] = []
    if plan.own is not None:
        from poisson_tasks import runs

        try:
            for spec in plan.arms:
                made[spec] = list(runs.own_bundles(plan, spec, plan.seeds))
        except ValueError as refused:
            raise Refusal(str(refused)) from None
        sentences.append(
            "none on your tools: each arm's tasks differ in the knob's level alone by the "
            "generator's own construction, and there is no built-in table to hold fixed"
        )
    for index, seed in enumerate(plan.seeds if plan.own is None else ()):
        try:
            bundles = {spec: tasks.generate(spec, seed) for spec in plan.arms}
        except ValueError as refused:
            # The generator's own refusal, in its one line: an arm it makes no built-in task
            # for (`landed` and `lagged` are on your own tools), or a level it cannot build.
            raise Refusal(str(refused)) from None
        for spec, bundle in bundles.items():
            made[spec].append(bundle)
        for knob in dict.fromkeys(spec.knob for spec in plan.arms):
            group: dict[str, Any] = {knobs.arm_id(spec): bundle for spec, bundle in
                                     bundles.items() if spec.knob == knob}
            if len(group) < 2:
                if index == 0:
                    sentences.append(f"one arm, {next(iter(group))}: there is no contrast to "
                                     "check")
                continue
            report = knobs.check_pins(group)
            sentence = arms.describe_pins(report)
            if report.refused:
                raise Refusal(sentence)
            if index == 0:
                sentences.append(sentence)

    from poisson_tasks import task_lines

    def line(bundle: Any) -> str:
        if plan.own is not None:
            return task_lines._own_data_from_bundle(bundle).model_dump_json()
        return task_lines._data_from_bundle(bundle).model_dump_json()

    if args.print:
        for spec in plan.arms:
            for bundle in made[spec]:
                sys.stdout.write(line(bundle) + "\n")
        sys.stdout.flush()
        return Result(schema=SCHEMA, verdict="ok", sentence="printed", silent=True)

    split = split_of(plan)
    paths = [folder / f"{arms.split_prefix(split)}{arm_folder(spec)}.jsonl" for spec in plan.arms]
    refuse_overwrite(paths, args.force, ctx, "generate")
    folder.mkdir(parents=True, exist_ok=True)
    wrote = []
    for spec, path in zip(plan.arms, paths, strict=True):
        path.write_text("".join(line(bundle) + "\n" for bundle in made[spec]), encoding="utf-8")
        wrote.append(f"{shown(path)} ({_format.plural(len(made[spec]), 'task')})")
    total = sum(len(bundles) for bundles in made.values())
    rows: list[Any] = [Row("pin ledger", " ".join(sentences))]
    held: dict[str, Any] = {}
    if plan.own is not None:
        from poisson_tasks import own_compared

        found = own_compared.find((bundle for spec in plan.arms for bundle in made[spec]),
                                  config.plan_toolset(plan))
        rows.append(Row("your tools", own_plan_words(plan)))
        # `doctor` reads the settings file's plan, which these flags change for this one command,
        # and of a large one not every task
        other = bool(args.arm) or own_compared.read_of_each(plan) is not None or any(
            flag is not None for flag in (args.knob, args.seeds, args.tasks_per_level, args.split,
                                          args.generator_version))
        rows += not_compared_rows(ctx, found, str(plan.own["file"]),
                                  " (--json lists them)" if other else None)
        held = found.key()
    rows.append(Row("wrote", ", ".join(wrote)))
    if split != "eval" and plan.own is not None:
        # The built-in tasks' two splits share no record; your own tools' draw from one pool.
        rows.append(Row("note", "on your own tools a train task can still repeat a test task; "
                                f"{ctx.command('holdout', settings=False)} compares them"))
    return Result(
        schema=SCHEMA, verdict="ok",
        sentence=f"generated {_format.plural(total, 'task')}: {plan_words(plan)}, no model and "
                 "no network",
        rows=rows,
        next=[ctx.command("run")],
        data={**split_key(split), "tasks": total, "files": [str(path) for path in paths],
              "pin_ledger": sentences, **held},
    )


# ---------------------------------------------------------------------------
# --show
# ---------------------------------------------------------------------------


def task_name(arm_id: str, place: int | None, seed: int) -> str:
    """How a task is named everywhere: by its arm and its place, and its seed; by the arm and
    the seed alone for a seed the user chose."""
    if place is None:
        return f"{arm_id} seed {seed}"
    return f"{arm_id} task {place} (seed {seed})"


def _one_task(plan: Any, spec: Any, seed: int) -> Any:
    """One task of the plan: the built-in generator's, or the own generator's on own tools."""
    from poisson_tasks import tasks

    if plan.own is not None:
        from poisson_tasks import runs

        try:
            return runs.own_bundles(plan, spec, [seed])[0]
        except ValueError as refused:
            raise Refusal(str(refused)) from None
    try:
        return tasks.generate(spec, seed)
    except ValueError as refused:
        raise Refusal(str(refused)) from None


def pick_task(plan: Any, spec: Any, place: int | None, seed: int | None) -> tuple[Any, str]:
    """The bundle `--task N` or `--seed S` names in the plan, and its name."""
    from poisson_tasks import knobs

    arm_id = knobs.arm_id(spec)
    if seed is not None:
        refuse_seed_outside_plan(seed, plan.seeds)
        return _one_task(plan, spec, seed), task_name(arm_id, None, seed)
    place = 1 if place is None else place
    if place < 1 or place > len(plan.seeds):
        raise Refusal(
            f"--task {place} is out of range: the plan has "
            f"{_format.plural(len(plan.seeds), 'task')} per level, counted from 1"
        )
    chosen = plan.seeds[place - 1]
    return _one_task(plan, spec, chosen), task_name(arm_id, place, chosen)


def _verify_fn(bundle: Any) -> Any:
    """The verifier the task was generated with: the own verdict for a task on own tools."""
    from poisson_tasks import tasks, transcripts

    if transcripts.is_own_task(bundle):
        from poisson_tasks.own import verdict as own_verdict

        return own_verdict.verify
    return tasks.verify


def outcome_named(name: str) -> str:
    """The outcome a wrong answer is named for: the longest outcome label its name is, or starts
    with before a `_` (`malformed_call_clause_2`, `collateral_mutation_lookalike`,
    `wrong_state_trusted`); a name that holds none is returned as it is."""
    from poisson_tasks import outcomes

    held = [label for label in outcomes.MEANING if name == label or name.startswith(f"{label}_")]
    return max(held, key=len, default=name)


def wrong_answers(bundle: Any) -> list[tuple[str, str, str, str]]:
    """Each wrong answer the task ships with: its name, the strict label it earns, the sentence
    for it, and the outcome it is named for.  The strict label is what the attempt did: a leaky
    task's own label is `passed` for an attempt that reached the goal and changed more."""
    from poisson_tasks import outcomes, tasks

    fmt = tasks.FormatSpec(name="direct", markers=())
    verify = _verify_fn(bundle)
    out = []
    for name, calls in bundle.negative_controls.items():
        limit = name == "turn_limit"
        turns = tuple(tasks.Turn(content="", calls=(call,), finish_reason="tool_calls")
                      for call in calls)
        if not limit:
            turns += (tasks.Turn(content="Done.", calls=(), finish_reason="stop"),)
        verdict = verify(bundle, turns, not limit, limit, fmt)
        out.append((name, verdict.strict_label, outcomes.describe(verdict), outcome_named(name)))
    return out


def reference_verdict(bundle: Any) -> Any:
    from poisson_tasks import tasks

    fmt = tasks.FormatSpec(name="direct", markers=())
    turns = tuple(tasks.Turn(content="", calls=(call,), finish_reason="tool_calls")
                  for call in bundle.reference_calls)
    turns += (tasks.Turn(content="Done.", calls=(), finish_reason="stop"),)
    return _verify_fn(bundle)(bundle, turns, True, False, fmt)


def _show(ctx: Context, plan: Any, turn_cap: int) -> Result:
    args = ctx.args
    from poisson_tasks import knobs

    others = [knobs.arm_id(spec) for spec in plan.arms[1:]]
    spec = plan.arms[0]
    bundle, name = pick_task(plan, spec, args.task, args.seed)
    calls = len(bundle.reference_calls)
    header = (f"needs {_format.plural(calls, 'tool call')} and a reply ({calls + 1} model "
              f"calls); a run allows {turn_cap} model calls")
    prompt = bundle.prompt if isinstance(bundle.prompt, str) else json.dumps(
        list(bundle.prompt), indent=2, ensure_ascii=False)
    needed = {call_name for call_name, _ in bundle.reference_calls}
    tools = []
    for tool in bundle.tools:
        function = tool.get("function", tool) if isinstance(tool, dict) else {}
        tool_name = str(function.get("name", ""))
        params = ", ".join((function.get("parameters") or {}).get("properties", {}).keys())
        tools.append((tool_name, params, tool_name in needed))
    steps = []
    for (call_name, arguments), observation in zip(
        bundle.reference_calls, bundle.reference_observations, strict=False
    ):
        shown_args = ", ".join(f"{key}={json.dumps(value, ensure_ascii=False)}"
                               for key, value in dict(arguments).items())
        steps.append((call_name, shown_args, observation))
    answers = [(name_, label, sentence) for name_, label, sentence, _ in wrong_answers(bundle)]
    held: dict[str, Any] = {}
    uncompared: list[Any] = []
    if plan.own is not None:
        from poisson_tasks import own_compared

        found = own_compared.find([bundle])
        uncompared = not_compared_rows(ctx, found, str(plan.own["file"]), " (--json lists them)")
        held = found.key()
    return Result(
        schema=SCHEMA, verdict="ok", sentence=f"{name}: {header}",
        rows=[Row("task id", bundle.task_id)] + (
            [Row("the plan's other arms", f"{_format.words(others)} (--arm names one)")]
            if others else []) + uncompared,
        document=[
            Part("what the model is shown", "quote", f"{bundle.system_prompt}\n\n{prompt}"),
            Part("the tools it may call", "tools", tools),
            Part("the reference solution", "steps", steps),
            Part("the wrong answers it ships with, and their verdicts", "answers", answers),
        ],
        data={"task": name, "task_id": bundle.task_id, "seed": bundle.seed,
              "arm": bundle.arm_id, **split_key(str(spec.split)), "reference_calls": calls,
              **held},
    )
