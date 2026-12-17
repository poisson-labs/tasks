"""`verify`: judge an answer with the task's own verifier, with no model.

`--self-check` checks the task's own answers: the reference solution passes under both
strictnesses and each wrong answer the task ships with earns the outcome it is named for.
`--transcript FILE` judges an agent's attempt, in one of three forms.  A task is named by its
arm and its place in the plan (the settings file's seeds, or the published sixty), or by a seed
the user chose, or counted in a file `generate` wrote.  The verdict word is the outcome label,
its sentence the library's; exit 0 when the verdict is `passed`, 4 otherwise.  Tasks on the
user's own tools are not judged here in this release: a tasks file of them, and `--arm` in a
folder whose settings file has `[own]`, are each refused in one line (exit 1).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from poisson_tasks.cli import _format
from poisson_tasks.cli._common import (
    Context,
    arm_from_typed,
    load_settings,
    need_tokenizer,
    need_verifiers,
    refuse_seed_outside_plan,
    resolve,
    settings_exist,
)
from poisson_tasks.cli._generate import reference_verdict, task_name, wrong_answers
from poisson_tasks.cli._result import Refusal, Result, Row, Usage

SCHEMA = "poisson-tasks.verify/1"


def _bundle(ctx: Context) -> tuple[Any, str]:
    """The task to judge, and its name."""
    args = ctx.args
    from poisson_tasks import arms, calibration, tasks

    if args.tasks is not None:
        if args.arm is not None or args.seed is not None:
            raise Usage("--tasks counts tasks in a file; --arm and --seed name one without a "
                        "file; give one or the other")
        path = Path(args.tasks)
        if not path.is_file():
            raise Refusal(f"there is no file at {args.tasks}")
        from poisson_tasks.task_lines import TaskLine, bundle_from_data

        rows = [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        try:
            first_row = json.loads(rows[0]) if rows else {}
            if isinstance(first_row, dict) and {"set_name", "file_digest"} <= set(first_row):
                raise Refusal(
                    f"{args.tasks} holds tasks on your own tools, which verify does not judge "
                    "on its own yet: a run's card judges every episode on them, by replay"
                )
            bundles = [bundle_from_data(TaskLine.model_validate(json.loads(row)))
                       for row in rows]
        except ValueError as refused:
            first = str(refused).splitlines()[0]
            raise Refusal(f"{args.tasks} is not a file generate wrote ({first})") from None
        if not bundles:
            raise Refusal(f"{args.tasks} holds no task")
        place = 1 if args.task is None else args.task
        if place < 1 or place > len(bundles):
            raise Refusal(f"--task {place} is out of range: {args.tasks} holds "
                          f"{_format.plural(len(bundles), 'task')}, counted from 1")
        bundle = bundles[place - 1]
        return bundle, task_name(bundle.arm_id, place, bundle.seed)
    if args.arm is None:
        raise Refusal("name the task: --arm ID with --task N or --seed S, or --tasks FILE",
                      _complete(ctx))
    strictness = "strict"
    version = arms.DEFAULT_GENERATOR_VERSION
    seeds: tuple[int, ...] | None = None
    if settings_exist(ctx) or ctx.config_given:
        settings = load_settings(ctx)
        if settings.own is not None:
            raise Refusal(
                f"{ctx.config_path} puts the tasks on your own tools, which verify does not judge "
                "on its own yet: a run's card judges every episode on them, by replay",
                [_own_next(ctx, settings)],
            )
        plan = resolve(settings)
        seeds = plan.seeds
        strictness = settings.measure.strictness or "strict"
        if settings.tasks.generator_version is not None:
            version = settings.tasks.generator_version
    spec = arm_from_typed(args.arm, strictness=strictness, generator_version=version)
    from poisson_tasks import knobs

    arm_id = knobs.arm_id(spec)
    if seeds is None:
        seeds = calibration.seed_list()
    if args.seed is not None:
        if args.task is not None:
            raise Usage("--task counts in the plan and --seed names one of its seeds; give one")
        refuse_seed_outside_plan(args.seed, seeds)
        return tasks.generate(spec, args.seed), task_name(arm_id, None, args.seed)
    place = 1 if args.task is None else args.task
    if place < 1 or place > len(seeds):
        raise Refusal(f"--task {place} is out of range: the plan has "
                      f"{_format.plural(len(seeds), 'task')} per level, counted from 1")
    seed = seeds[place - 1]
    return tasks.generate(spec, seed), task_name(arm_id, place, seed)


def _own_next(ctx: Context, settings: Any) -> str:
    """On your own tools: `card` when a run of the plan exists, else `generate --show` (G13)."""
    runs_dir = Path(ctx.config_path).parent / settings.output.runs
    ran = runs_dir.is_dir() and any((child / "plan.json").is_file()
                                    for child in runs_dir.iterdir())
    return ctx.command("card") if ran else ctx.command("generate", "--show")


def _complete(ctx: Context) -> list[str]:
    """A complete command from the plan: the first arm's first task, self-checked (G13)."""
    if not (settings_exist(ctx) or ctx.config_given):
        return []
    settings = load_settings(ctx)
    if settings.own is not None:
        return [_own_next(ctx, settings)]
    from poisson_tasks import knobs

    plan = resolve(settings)
    return [ctx.command("verify", "--self-check", "--arm", knobs.arm_id(plan.arms[0]),
                        "--task", "1")]


def _traces_row(path: Path) -> bool:
    """Whether the transcript at `path` is a row of a verifiers `traces.jsonl` (a JSON object
    with `traces`), the one form read through verifiers."""
    from poisson_tasks import transcripts

    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return transcripts.is_traces_row(document)


def verify(ctx: Context) -> Result:
    args = ctx.args
    if not args.self_check and args.transcript is None:
        raise Refusal("say what to judge: --self-check, or --transcript FILE", _complete(ctx))
    if args.self_check and args.transcript is not None:
        raise Usage("--self-check judges the task's own answers and --transcript an attempt; "
                    "give one")
    # Before the transcript's form is read: reading it imports `transcripts`, and that imports
    # the task module, which needs the tokenizer file.
    need_tokenizer(ctx, SCHEMA)
    if args.transcript is not None and _traces_row(Path(args.transcript)):
        need_verifiers(ctx, "verify --transcript", SCHEMA)
    bundle, name = _bundle(ctx)
    if args.self_check:
        return _self_check(ctx, bundle, name)
    return _transcript(ctx, bundle, name)


def _self_check(ctx: Context, bundle: Any, name: str) -> Result:
    from poisson_tasks import outcomes

    reference = reference_verdict(bundle)
    holds = reference.strict_label == "passed" and reference.leaky_pass
    answers = wrong_answers(bundle)
    calls = _format.plural(len(bundle.reference_calls), "tool call")
    rows: list[Any] = [Row("reference solution", (
        f"passed under both strictnesses ({calls})"
        if holds else f"{reference.strict_label} under strict"
        + (", passed" if reference.leaky_pass else ", not passed") + " under leaky"))]
    for answer_name, label, sentence, expected in answers:
        rows.append(Row(answer_name, label + ("" if label == expected else f", not {expected}")
                        + f" · {sentence}"))
    every = holds and all(label == expected for _, label, _, expected in answers)
    sentence = (f"{name}: the reference solution passes and each of the "
                f"{_format.plural(len(answers), 'wrong answer')} earns its outcome"
                if every else
                f"{name}: the self-check does not hold: " + "; ".join(
                    ([] if holds else [f"the reference solution is {reference.strict_label}"])
                    + [f"{answer_name} was judged {label}" for answer_name, label, _, expected
                       in answers if label != expected]))
    return Result(
        schema=SCHEMA, verdict="ok" if every else "failed", tone="good" if every else "bad",
        sentence=sentence, rows=rows, exit=0 if every else 4,
        data={"task": name, "task_id": bundle.task_id, "holds": every,
              "reference": reference.strict_label,
              "wrong_answers": {answer_name: label for answer_name, label, _, _ in answers},
              "meaning": {answer_name: outcomes.describe(label) for answer_name, label, _, _
                          in answers}},
    )


def _transcript(ctx: Context, bundle: Any, name: str) -> Result:
    args = ctx.args
    from poisson_tasks import outcomes, transcripts

    path = Path(args.transcript)
    if not path.is_file():
        raise Refusal(f"there is no transcript at {args.transcript}")
    try:
        transcript = transcripts.read_transcript(path.read_text(encoding="utf-8"))
    except ValueError as refused:
        raise Refusal(str(refused)) from None
    limit = True if args.hit_turn_limit else None
    verdict = transcripts.verdict_of(bundle, transcript, turn_limit_hit=limit)
    calls = sum(len(turn.calls) for turn in transcript.turns)
    detail = (f"strict  {verdict.strict_label} · leaky  "
              f"{'passed' if verdict.leaky_pass else 'not passed'} · tool calls {calls} · "
              f"records changed {len(verdict.mutations)}")
    passed = verdict.label == "passed"
    return Result(
        schema=SCHEMA, verdict=verdict.label, tone="good" if passed else "warn",
        sentence=f"{name}: {outcomes.describe(verdict)}",
        rows=[Row("verdict", detail), Row("transcript", f"{args.transcript}, read as "
                                                        f"{_form_words(transcript.form)}")],
        exit=0 if passed else 4,
        data={"task": name, "task_id": bundle.task_id, "label": verdict.label,
              "strict": verdict.strict_label, "leaky": verdict.leaky_pass,
              "tool_calls": calls, "records_changed": len(verdict.mutations),
              "form": transcript.form},
    )


def _form_words(form: str) -> str:
    return {"openai": "OpenAI chat messages", "traces": "a verifiers traces.jsonl row",
            "turns": "this tool's own turns"}.get(form, form)

