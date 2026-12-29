"""`verify`: judge an answer with the task's own verifier, with no model.

`--self-check` checks the task's own answers: the reference solution passes under both
strictnesses and each wrong answer the task ships with earns the outcome it is named for.
`--transcript FILE` judges an agent's attempt, in one of four forms, and `--reply TEXT` gives the
final reply of one that holds none.  The tool answers an attempt holds are compared with the ones
its calls get, and one that differs makes it `replay_mismatch` (`transcripts.compare_answers`).  A
task is named by its arm and its place in the plan (the settings file's seeds, or the published
sixty), or by a seed of that plan, or counted in a file `generate` wrote, whose every line must
still be the task its id names.  The verdict word is the outcome label, its sentence the
library's; exit 0 when the verdict is `passed`, 4 otherwise.  A task on the user's own tools, from
a tasks file or by `--arm` in a folder whose settings file has `[own]`, is judged as a run judges
it: the calls are replayed through the simulator (`own.verdict.verify`).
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
    settings_root,
)
from poisson_tasks.cli._generate import pick_task, reference_verdict, task_name, wrong_answers
from poisson_tasks.cli._result import Refusal, Result, Row, Usage

SCHEMA = "poisson-tasks.verify/1"


def _task_of(row: Any) -> Any:
    """The task one line of a tasks file holds: a built-in one, or one on the user's own tools."""
    from poisson_tasks import task_lines

    if isinstance(row, dict) and {"set_name", "file_digest"} <= set(row):
        return task_lines.own_bundle_from_data(task_lines.OwnTaskLine.model_validate(row))
    return task_lines.bundle_from_data(task_lines.TaskLine.model_validate(row))


def _tasks_in(text: str) -> list[Any]:
    """The tasks a tasks file holds, one a line.  A line whose task id is not the one the rest of
    the line makes is refused by its number.  Every release from 0.1.0 made its ids alike."""
    from poisson_tasks import task_lines

    bundles = []
    # a line ends at a newline only: JSON leaves the other separators in a description as they are
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        bundle = _task_of(json.loads(line))
        if task_lines.task_id_of(bundle) != bundle.task_id:
            raise ValueError(f"line {number} does not fit its own task_id: the line was changed, "
                             "or a later poisson-tasks wrote it")
        bundles.append(bundle)
    return bundles


def _own_task(args: Any, plan: Any) -> tuple[Any, str]:
    """The task `--arm` names on the user's own tools, at the plan's strictness, split and
    generator version, and its name."""
    held = plan.arms[0]
    spec = arm_from_typed(args.arm, strictness=held.strictness, split=held.split,
                          generator_version=held.generator_version)
    return pick_task(plan, spec, args.task, args.seed)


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
        try:
            # a file that is not UTF-8 is not one generate wrote either
            bundles = _tasks_in(path.read_text(encoding="utf-8"))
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
    if args.task is not None and args.seed is not None:
        raise Usage("--task counts in the plan and --seed names one of its seeds; give one")
    strictness, split = "strict", "eval"
    version = arms.DEFAULT_GENERATOR_VERSION
    seeds: tuple[int, ...] | None = None
    if settings_exist(ctx) or ctx.config_given:
        settings = load_settings(ctx)
        plan = resolve(settings, settings_root(ctx))
        if plan.own is not None:
            return _own_task(args, plan)
        seeds = plan.seeds
        strictness = settings.measure.strictness or "strict"
        split = settings.tasks.split
        if settings.tasks.generator_version is not None:
            version = settings.tasks.generator_version
    spec = arm_from_typed(args.arm, strictness=strictness, split=split,
                          generator_version=version)
    from poisson_tasks import knobs

    arm_id = knobs.arm_id(spec)
    if seeds is None:
        seeds = calibration.seed_list()
    named: int | None = None
    if args.seed is not None:
        refuse_seed_outside_plan(args.seed, seeds)
        seed = args.seed
    else:
        named = 1 if args.task is None else args.task
        if named < 1 or named > len(seeds):
            raise Refusal(f"--task {named} is out of range: the plan has "
                          f"{_format.plural(len(seeds), 'task')} per level, counted from 1")
        seed = seeds[named - 1]
    try:
        bundle = tasks.generate(spec, seed)
    except ValueError as refused:
        # the generator's own line, as generate prints it: an arm it makes no built-in task for
        # (landed and lagged are on your own tools), or a level it cannot build
        raise Refusal(str(refused)) from None
    return bundle, task_name(arm_id, named, seed)


def _complete(ctx: Context) -> list[str]:
    """A complete command from the plan: the first arm's first task, self-checked (G13)."""
    if not (settings_exist(ctx) or ctx.config_given):
        return []
    from poisson_tasks import knobs

    plan = resolve(load_settings(ctx), settings_root(ctx))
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
    from poisson_tasks.replies import reply_of

    args = ctx.args
    if args.reply is not None and args.transcript is None:
        raise Usage("--reply is the final reply of the attempt --transcript names; give both")
    if args.reply is not None and reply_of(args.reply) is None:
        raise Usage("--reply is the agent's final reply, and the text given is blank")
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
        transcript = transcripts.read_transcript(
            path.read_text(encoding="utf-8"), as_written=transcripts.is_own_task(bundle))
    except ValueError as refused:
        raise Refusal(str(refused)) from None
    if args.reply is not None:
        try:
            transcript = transcripts.with_reply(transcript, args.reply)
        except ValueError:
            raise Refusal(f"{args.transcript} already ends with a reply, so --reply has nothing "
                          "to add; judge it without --reply") from None
    limit = True if args.hit_turn_limit else None
    if not transcript.ended_with_reply and not transcript.turn_limit_hit and limit is None:
        if transcript.ended_without_text:
            ctx.ui.note(f"the last message in {args.transcript} holds no text, which is no reply, "
                        "so the attempt is judged as one that did not reply; --reply TEXT gives "
                        "the agent's reply")
        elif transcript.form == transcripts.OBJECT_FORM:
            ctx.ui.note(f"{args.transcript} records no final reply and no turn limit, so the "
                        "attempt is not scored: an agent that printed nothing, or whose command "
                        "ended with an error, leaves it so; --reply TEXT gives a reply the file "
                        "does not hold")
    verdict = transcripts.verdict_of(bundle, transcript, turn_limit_hit=limit)
    answers = transcripts.compare_answers(bundle, transcript)
    differs = answers.difference
    calls = sum(len(turn.calls) for turn in transcripts.models_part(bundle, transcript).turns)
    changed = _records_changed(bundle, verdict)
    detail = (f"strict  {verdict.strict_label} · leaky  "
              f"{'passed' if verdict.leaky_pass else 'not passed'} · tool calls {calls} · "
              f"records changed {changed}")
    passed = verdict.label == "passed"
    rows = [Row("verdict", detail), Row("answers", _answers_words(answers))]
    held: dict[str, Any] = {}
    if transcripts.is_own_task(bundle):
        from poisson_tasks import own_compared

        found = own_compared.find([bundle])
        # under a label of its own: `answers` has another "not compared"
        rows += [Row("values", f"{label}: {words}")
                 for label, words in found.rows(rest=" (--json lists them)")]
        held = found.key()
    rows.append(Row("transcript",
                    f"{args.transcript}, read as {_form_words(transcript.form)}"))
    return Result(
        schema=SCHEMA, verdict=verdict.label, tone="good" if passed else "warn",
        sentence=f"{name}: {outcomes.describe(verdict)}",
        rows=rows,
        exit=0 if passed else 4,
        data={"task": name, "task_id": bundle.task_id, "label": verdict.label,
              "strict": verdict.strict_label, "leaky": verdict.leaky_pass,
              "tool_calls": calls, "records_changed": changed,
              "form": transcript.form,
              "answers": {"calls": answers.calls, "compared": answers.compared,
                          "difference": None if differs is None else {
                              "call": differs.call, "name": differs.name,
                              "transcript": differs.held, "tool": differs.given}},
              **held},
    )


def _records_changed(bundle: Any, verdict: Any) -> int:
    """How many records the attempt changed.  On the built-in tasks the verdict lists each field
    that changed, under its ledger and its record; on your own tools, each write the simulator
    took, which makes one record."""
    from poisson_tasks import transcripts

    if transcripts.is_own_task(bundle):
        return len(verdict.mutations)
    return len({(ledger, record) for ledger, record, _field in verdict.mutations})


def _answers_words(answers: Any) -> str:
    """What comparing the transcript's tool answers with the tools' own found, in one line."""
    if answers.difference is not None:
        return str(answers.difference.said("the transcript"))
    if not answers.calls:
        return "none to compare: no call reached the tools"
    if answers.ended_at is not None:
        call, name = answers.ended_at
        each = ", each the one the tool gives" if answers.compared else ""
        return (f"{answers.compared} of {answers.calls} compared{each}; call {call}, {name}, holds "
                "a value Tasks cannot compare, so the rest are not")
    if not answers.compared:
        return "not compared: the transcript holds none, so the calls alone are judged"
    if answers.compared < answers.calls:
        return (f"{answers.compared} of {answers.calls} compared, each the one the tool gives; "
                "the attempt ended before the rest")
    return f"{answers.compared} compared, each the one the tool gives"


def _form_words(form: str) -> str:
    return {"openai": "OpenAI chat messages", "traces": "a verifiers traces.jsonl row",
            "turns": "this tool's own turns",
            "transcript": "this tool's own turns, in an object"}.get(form, form)

