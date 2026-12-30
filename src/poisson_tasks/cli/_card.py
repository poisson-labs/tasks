"""`card`: what each level was worth, from a run.

From a run folder (by default the settings file's newest run) it builds the card through the
library and writes `card/`: the records, the artifact, the document and the instrument tallies,
so `card --check` recomputes it as it recomputes a published one.  The verdict comes first and
the card's own statement of what it means and what it does not claim is printed, never typed
here, after a `made with` row: what produced the run, as the run recorded it before its first
request (`provenance`).  `--published` recomputes the cards shipped with the package, named by
their model, the current cards first and then the archive, the cards measured on generator 0.
`--compare published` puts a run's card beside the current ones on the levels they share, with
a decoding or a call cap that differs named first, or says in one line why it cannot be (the
generators differ, the seed lists differ).  `--compare OTHER_RUN` puts it beside another run's
card when the two measured the same tasks, naming first the sampling settings they differ in, and
otherwise says which of what produced them changed, setting no figure beside another.  `--page`
writes the one page for every published card.  A card on the user's own tools (its provenance
carries the own-tools kind) is put beside the published card of the same model through
`own.card.beside_published`, the two documents whole under the line that says the tasks differ,
and nothing is pooled.
"""

from __future__ import annotations

import json
import tempfile
import zipfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from poisson_tasks import cards
from poisson_tasks.cli import _format
from poisson_tasks.cli._common import (
    Context,
    arm_folder,
    load_settings,
    need_tokenizer,
    need_verifiers,
    refuse_overwrite,
    resolve,
    settings_root,
    shown,
)
from poisson_tasks.cli._result import Bullets, Levels, Part, Refusal, Result, Row, Usage

SCHEMA = "poisson-tasks.card/1"


def _published_names() -> list[str]:
    return [card.name for card in (*cards.published(), *cards.archived())]


def card(ctx: Context) -> Result:
    args = ctx.args
    chosen = [name for name, given in (("--published", args.published is not None),
                                       ("--check", args.check is not None),
                                       ("--page", args.page)) if given]
    if len(chosen) > 1:
        raise Usage(f"{_format.words(chosen)} are different jobs; give one of them")
    if args.published is not None and args.published:
        names = _published_names()
        if args.published not in names:
            listed = _format.words(names, "or") if names else "none in this install"
            raise Usage(f'"{args.published}" is not a published card; the names are {listed}')
    need_tokenizer(ctx, SCHEMA)
    if args.published is not None:
        return _published(ctx)
    if args.check is not None:
        return _check(ctx, Path(args.check))
    if args.page:
        return _page(ctx)
    return _run_card(ctx)


# ---------------------------------------------------------------------------
# a run's card
# ---------------------------------------------------------------------------


def _folder(ctx: Context) -> Path:
    args = ctx.args
    if args.run is not None:
        return Path(args.run)
    settings = load_settings(ctx)
    plan = resolve(settings, settings_root(ctx))
    from poisson_tasks import runs

    runs_dir = Path(ctx.config_path).parent / settings.output.runs
    found = runs.find_run(plan, runs_dir)
    if found.status == "new":
        raise Refusal(
            f"no run of {ctx.config_path}'s plan in {shown(runs_dir)} yet; "
            f"{ctx.command('run', settings=False)} makes one",
            [ctx.command("run")],
        )
    return Path(found.path)


def _plan_words_of(folder: Path) -> tuple[str, str]:
    """The plan's words and its model's name, from the folder's own `plan.json`."""
    from poisson_tasks.cli._common import plan_words
    from poisson_tasks.config import ModelConfig, Plan
    from poisson_tasks.knobs import ArmSpec

    try:
        held = json.loads((folder / "plan.json").read_text(encoding="utf-8"))["plan"]
        model = held["model"]
        plan = Plan(
            preset=str(held.get("preset", "custom")),
            arms=tuple(ArmSpec(**arm) for arm in held["arms"]),
            seeds=tuple(int(seed) for seed in held["seeds"]), attempts=int(held["attempts"]),
            model=ModelConfig(provider=model["provider"], name=model["name"],
                              base_url=model["base_url"], api_key_env=model["api_key_env"]),
            decoding=dict(held.get("decoding", {})),
            max_model_calls=int(held.get("max_model_calls", 32)),
        )
    except (OSError, ValueError, KeyError, TypeError):
        return folder.name, ""
    return plan_words(plan), str(plan.model.name)


_BAD_DATA_KEYS = ("acted_on_bad_data_count", "acted_on_bad_data_share",
                  "read_again_after_bad_count", "read_again_after_bad_share")


def _cells(artifact: Any, verdict: Any) -> list[dict[str, Any]]:
    prov = artifact.provenance
    held: list[dict[str, Any]] = []
    for cell in artifact.cells:
        low, high = cell["pass_at_1_interval"]
        held.append({
            "arm_id": str(cell["arm_id"]),
            "state": "incomplete" if cell["incomplete"] else "complete",
            "pass_at_1": float(cell["pass_at_1"]), "interval": (float(low), float(high)),
            "leaky_at_1": float(cell["leaky_at_1"]), "overshoot": float(cell["overshoot_share"]),
            "tasks": int(cell["S_observed"]), "tasks_planned": int(cell["S_declared"]),
            "attempts": int(cell["n_declared"]),
        })
        # The two bad-data figures (0.4.0), under the cell's own keys, on a cell that has them:
        # a baddata or lagged arm above level 0.  Left out everywhere else, never written null.
        for key in _BAD_DATA_KEYS:
            if key in cell:
                held[-1][key] = cell[key]
    for arm in verdict.not_run:
        held.append({"arm_id": arm, "state": "not run", "pass_at_1": None, "interval": None,
                     "leaky_at_1": None, "overshoot": None, "tasks": 0,
                     "tasks_planned": int(prov.S), "attempts": int(prov.n)})
    order = {arm: index for index, arm in enumerate(prov.arms or ())}
    held.sort(key=lambda cell: order.get(cell["arm_id"], len(order)))
    return held


def _what_ran(document: str) -> list[str]:
    lines = document.splitlines()
    out: list[str] = []
    inside = False
    for line in lines:
        if line.startswith("## "):
            inside = line.startswith("## What ran")
            continue
        if inside and line.strip():
            out.append(line.lstrip("- ").strip())
    return out


def _gate_words(records: Any, tally: Any, arm: str, gate: str, prov: Any) -> str:
    from poisson_tasks import calibration

    rows = [record for record in records if record.arm_id == arm]
    if gate == "no_call":
        scored = calibration.scored(rows)
        silent = sum(1 for record in scored if record.sampled_calls == 0)
        return (f"{arm} is not published: in {silent} of {len(scored)} scored attempts the model "
                "answered in text instead of calling a tool (more than "
                f"{_format.rate(prov.no_call_threshold)}), so it would measure whether the model "
                "starts, not the level")
    rate = calibration.instrument_rate(rows, tally.get(arm) or None)
    return (f"{arm} is not published: {_format.rate(rate)} of its attempts failed for "
            f"instrument reasons (more than {_format.rate(prov.instrument_threshold)}), so the "
            "run, not the model, is what it would measure")


def _serving(folder: Path) -> Any:
    """The server facts a run of a self-served model saved, or none."""
    saved = folder / "serving.json"
    if saved.is_file():
        try:
            return json.loads(saved.read_text(encoding="utf-8"))
        except ValueError:
            return None
    return None


def _run_card(ctx: Context) -> Result:
    args = ctx.args
    need_verifiers(ctx, "card", SCHEMA)
    folder = _folder(ctx)
    from poisson_tasks import calibration, provenance

    if args.compare is not None and args.compare != "published":
        other = Path(args.compare)
        if other.resolve() == folder.resolve():
            raise Usage(f"--compare {args.compare} is this run's own folder; give another run's "
                        "folder")
        if not (other / "plan.json").is_file():
            raise Refusal(f"{shown(other)} is not a run folder: it holds no plan.json")
    try:
        made = calibration.card_from_run(folder, serving=_serving(folder))
    except ValueError as refused:
        raise Refusal(str(refused)) from None
    out = folder / "card"
    if args.compare is not None:
        if made.artifact is None:
            raise Refusal(f"the card of {shown(folder)} is refused, so it cannot be compared")
        if args.compare != "published":
            return _compare_runs(ctx, folder, made, Path(args.compare))
        return _compare(ctx, folder, made)
    record = provenance.read_run(folder)
    side_by_side = None
    verdict = made.verdict
    plan_text, model_name = _plan_words_of(folder)
    model_name = model_name or verdict.model

    if verdict.word == "refused":
        out.mkdir(parents=True, exist_ok=True)
        records_path = calibration.write_records(made.records, out / "episodes.jsonl")
        prov_like = _provenance_like(folder)
        reasons = [_gate_words(made.records, made.tally, arm, gate, prov_like)
                   for arm, gate in verdict.refused]
        silent = [arm for arm, gate in verdict.refused if gate == "no_call"]
        replies = [folder / arm_folder(arm) / "traces.jsonl" for arm in silent]
        said: list[Any] = []
        if replies:
            said.append(Row("their replies", "one line per attempt, in "
                            + ", ".join(shown(path) for path in replies)))
        said.append(Row("wrote", shown(records_path)))
        # The task the model answered in text, as it was shown: the place to start reading.
        after = [ctx.command("generate", "--show", "--arm", silent[0])] if silent else []
        return Result(
            schema=SCHEMA, verdict="refused", tone="warn", sentence="; ".join(reasons),
            rows=said, next=after, exit=1,
            data={"folder": str(folder), "refused": [list(pair) for pair in verdict.refused],
                  "replies": [str(path) for path in replies], "wrote": [str(records_path)],
                  "produced_by": record},
        )

    assert made.artifact is not None and made.document is not None and made.claims is not None
    uncompared = dict(made.artifact.provenance.tools or {}).get("not_compared")
    paths = [out / "episodes.jsonl", out / "artifact.json", out / "card.md",
             out / cards.TALLIES_FILE]
    refuse_overwrite(paths, args.force, ctx, "card", *([str(folder)] if args.run else []))
    out.mkdir(parents=True, exist_ok=True)
    calibration.write_records(made.records, paths[0])
    calibration.write_artifact(made.artifact, paths[1])
    paths[2].write_text(made.document, encoding="utf-8")
    paths[3].write_text(json.dumps(calibration.tallies_document(made.tally),
                                   indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if side_by_side is not None:
        (out / "compare.md").write_text(side_by_side, encoding="utf-8")

    cells = _cells(made.artifact, verdict)
    if verdict.partial:
        parts = []
        for cell in cells:
            if cell["state"] == "incomplete":
                parts.append(f"{cell['arm_id']} has {cell['tasks']} of {cell['tasks_planned']} "
                             "tasks, and it is marked incomplete")
            elif cell["state"] == "not run":
                parts.append(f"{cell['arm_id']} did not run")
        sentence = f"partial card for {model_name}: {plan_text}; " + "; ".join(parts)
    else:
        sentence = f"card for {model_name}: {plan_text}"
    made_with = provenance.made_with(record, resumes=provenance.unrecorded_resumes(folder))
    rows: list[Any] = [Row("run", _run_words(folder, made.records)), Row("made with", made_with),
                       Levels(cells)]
    note = _depth_note(made.document, cells)
    if note is not None:
        rows.append(Row("about depth", note))
    rows += [Row("what it means", made.claims.meaning),
             Bullets("what it does not claim", list(made.claims.not_claimed))]
    ran = _what_ran(made.document)
    if ran:
        rows.append(Bullets("what ran", ran))
    beside = _beside_words(folder, made.artifact)
    if beside is not None:
        rows.append(Row(beside[0], beside[1], apart=True))
    rows.append(Row("wrote", ", ".join(shown(path) for path in paths)))
    document = []
    if args.print:
        document.append(Part("", "document", made.document))
    if side_by_side is not None:
        # An own card's side-by-side is two whole documents: printed as written, never indented.
        kind = "document" if made.artifact.provenance.tools is not None else "text"
        document.append(Part("beside the published cards", kind, side_by_side))
    # The comparison is named only where following it works: a card on the built-in tasks that
    # can be set beside a published card (the same generator, tasks and attempts).  A card on
    # your own tools is answered `different` when asked, so it is not suggested.
    following = []
    if made.artifact.provenance.tools is None and _beside(folder, made.artifact).verdict == "ok":
        following = [ctx.command("card", *([str(folder)] if args.run else []), "--compare",
                                 "published")]
    return Result(
        schema=SCHEMA, verdict="ok", sentence=sentence, rows=rows, document=document,
        next=following,
        data={"folder": str(folder), "model": model_name, "partial": verdict.partial,
              "owed": verdict.owed, "levels": cells, "meaning": made.claims.meaning,
              "not_claimed": list(made.claims.not_claimed),
              **({"not_compared": uncompared} if uncompared else {}),
              "experimental": calibration.experimental_knobs(made.artifact),
              "wrote": [str(p) for p in paths], "produced_by": record},
    )


OWN_BESIDE = "different tasks, so none of its figures reads against theirs"


def _stored(card: Any) -> dict[str, Any]:
    held: dict[str, Any] = json.loads(
        (Path(card.folder) / "artifact.json").read_text(encoding="utf-8"))
    return held


def _beside(folder: Path, artifact: Any) -> Any:
    """A built-in card beside the current published cards (`calibration.beside_published`),
    each read from the artifact it ships as; the archive is never among them."""
    from poisson_tasks import calibration

    return calibration.beside_published(
        folder.name, artifact, {card.name: _stored(card) for card in cards.published()})


def _beside_words(folder: Path, artifact: Any) -> tuple[str, str] | None:
    """The one row on how the card stands beside the published cards (G17): on your own tools,
    that the tasks differ; on the built-in tasks under a model a card measured, current or
    archived, whether it can be set beside the current cards and, when it cannot, why."""
    if artifact.provenance.tools is not None:
        return "beside the published cards", OWN_BESIDE
    if not _published_measured(artifact):
        return None
    found = _beside(folder, artifact)
    if found.verdict != "ok":
        return "beside the published card", str(found.sentence)
    count = len(found.shared)
    return "beside the published card", (
        f"measured on the same tasks: {count} level{'' if count == 1 else 's'} can be set "
        "beside it")


def _run_words(folder: Path, records: Iterable[Any]) -> str:
    """The run folder's name, the dollars it spent and the episodes kept of total (G17).  Answers
    that did not say what they used are counted by the run's ledger, and in a run made before it
    did, by the saved rows."""
    from poisson_tasks import config, runs
    from poisson_tasks.knobs import ArmSpec

    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))["plan"]
    per_arm = len(plan["seeds"]) * int(plan["attempts"])
    kept = 0
    for arm in plan["arms"]:
        traces = folder / arm_folder(ArmSpec(**arm)) / "traces.jsonl"
        rows = traces.read_bytes().splitlines(keepends=True) if traces.is_file() else []
        kept += min(per_arm, sum(1 for row in rows if row.endswith(b"\n")
                                 and json.loads(row).get("ok")))
    price = plan["model"].get("price")
    spent = runs.SpendLedger(folder, price=config.PriceConfig(**price) if price else None)
    without = spent.answers_without_usage or sum(row.answers_without_usage or 0 for row in records)
    dollars = ("" if spent.total_dollars is None else " · " + _format.used(
        spent.total_dollars, spent.total_tokens, without + spent.calls_broken_off))
    return f"{folder.name}{dollars} · {kept} of {len(plan['arms']) * per_arm}"


def _compare(ctx: Context, folder: Path, made: Any) -> Result:
    """`--compare published`: the written card read, one verdict line, `compare.md` (G12)."""
    from poisson_tasks import calibration

    artifact = made.artifact
    if artifact.provenance.tools is not None:
        names = [published.name for published in cards.published()]
        sentence = (f"your card and the published {_format.words(names)} card"
                    f"{'s' if len(names) > 1 else ''} measure different tasks, so none of its "
                    "figures reads against theirs")
        try:
            body = _own_beside_published(artifact)
        except Refusal:
            body = sentence + "\n"
        found = None
    else:
        found = _beside(folder, artifact)
        sentence, body = str(found.sentence), str(found.body)
    out = folder / "card"
    out.mkdir(parents=True, exist_ok=True)
    if not (out / "artifact.json").is_file():
        calibration.write_records(made.records, out / "episodes.jsonl")
        calibration.write_artifact(artifact, out / "artifact.json")
        (out / "card.md").write_text(made.document, encoding="utf-8")
    target = out / "compare.md"
    target.write_text(body, encoding="utf-8")
    if found is not None and found.verdict == "ok":
        return Result(
            schema=SCHEMA, verdict="ok", tone="good", sentence=sentence,
            rows=[Row("wrote", shown(target))],
            data={"wrote": [str(target)], "differences": list(found.differences),
                  "shared": list(found.shared), "cards": list(found.names)},
        )
    return Result(schema=SCHEMA, verdict="different", tone="neutral", sentence=sentence,
                  rows=[Row("wrote", shown(target))], data={"wrote": [str(target)]})


def _tasks_held(folder: Path, task_ids: dict[str, set[str]]) -> tuple[int, int]:
    """How many tasks a run holds an attempt of, and how many its plan names."""
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))["plan"]
    return sum(map(len, task_ids.values())), len(plan["arms"]) * len(plan["seeds"])


def _compare_runs(ctx: Context, folder: Path, made: Any, other: Path) -> Result:
    """`--compare OTHER_RUN`: two runs read on what produced them (`provenance.compare`), one
    verdict line, and this run's `compare.md`: for `ok` the record of each beside the other and
    the two cards side by side, under the line when their settings differ; for `different` the
    line, the record of each and both cards' documents whole, nothing pooled.  Nothing of the
    other run's is written."""
    from poisson_tasks import calibration, provenance

    try:
        theirs = calibration.card_from_run(other, serving=_serving(other))
    except ValueError as refused:
        raise Refusal(str(refused)) from None
    if theirs.artifact is None:
        raise Refusal(f"the card of {shown(other)} is refused, so it cannot be compared")
    names = (folder.name, other.name)
    if names[0] == names[1]:
        names = (shown(folder), shown(other))
    mine, yours = made.artifact, theirs.artifact
    records = (provenance.read_run(folder), provenance.read_run(other))
    task_ids: tuple[dict[str, set[str]], dict[str, set[str]]] = ({}, {})
    for ids, card in zip(task_ids, (made, theirs), strict=True):
        for row in card.records:
            ids.setdefault(str(row.arm_id), set()).add(str(row.task_id))
    comparison = calibration.comparable(mine, yours, name_settings=True)
    reason = comparison.reason
    own_settings = comparison.field == "tools" and mine.provenance.tools is not None and (
        yours.provenance.tools is not None)
    if own_settings:
        # Two cards on your own tools: their [own] settings are read through the task ids.
        reason = None
    answer = provenance.compare(names, records, task_ids, shared_arms=comparison.shared_arms,
                                reason=reason, settings=comparison.settings,
                                same_model=comparison.same_model,
                                tasks=(_tasks_held(folder, task_ids[0]),
                                       _tasks_held(other, task_ids[1])),
                                own_settings=own_settings)
    table = "\n".join(provenance.table(names, records, answer.changed))
    if answer.verdict == "ok":
        body = table + "\n\n" + calibration.render_side_by_side(
            {names[0]: mine, names[1]: yours}, differences=answer.settings)
        if answer.settings:
            body = answer.sentence + "\n\n" + body
    else:
        body = "\n".join([answer.sentence, "", table, "", f"## {names[0]}", "",
                          str(made.document), f"## {names[1]}", "", str(theirs.document)])
    out = folder / "card"
    out.mkdir(parents=True, exist_ok=True)
    if not (out / "artifact.json").is_file():
        calibration.write_records(made.records, out / "episodes.jsonl")
        calibration.write_artifact(mine, out / "artifact.json")
        (out / "card.md").write_text(made.document, encoding="utf-8")
    target = out / "compare.md"
    target.write_text(body, encoding="utf-8")
    rows: list[Any] = []
    if answer.note is not None:
        rows.append(Row("note", answer.note.removeprefix("note: ")))
    rows.append(Row("wrote", shown(target)))
    return Result(
        schema=SCHEMA, verdict=answer.verdict, tone="good" if answer.verdict == "ok" else "neutral",
        sentence=answer.sentence, rows=rows,
        data={"note": answer.note, "changed": list(answer.changed),
              "differences": list(answer.differences),
              "a": {"folder": str(folder), "produced_by": records[0]},
              "b": {"folder": str(other), "produced_by": records[1]},
              "wrote": [str(target)]},
    )


def _published_measured(artifact: Any) -> bool:
    """Whether a published card, current or archived, measured the model this card measured:
    what `own.card.beside_published` asks before it puts the two side by side, a model's id
    compared without its `@revision`.  Read from each card's stored artifact, so no card is
    rebuilt for a line of advice."""
    def models(cells: Any) -> set[str]:
        return {str(cell["model"]).split("@", 1)[0] for cell in cells}

    mine = models(artifact.cells)
    return any(models(_stored(published)["cells"]) == mine
               for published in (*cards.published(), *cards.archived()))


def _published_artifact(published: Any) -> Any:
    """A published card as the readers of one take it: a version 2 card read from its stored
    artifact, a card of the first design rebuilt from its records, as it always was."""
    from poisson_tasks import card_v2

    stored = card_v2.read(Path(published.folder) / "artifact.json")
    return card_v2.Card(stored) if stored is not None else cards.recompute(published).artifact


def _own_beside_published(artifact: Any) -> str:
    """An own-tools card beside the published card of its model, each whole, nothing pooled;
    a refusal in one line when no published card measured that model."""
    from poisson_tasks.own import card as own_card

    reasons = []
    for published in cards.published():
        try:
            return str(own_card.beside_published(artifact, _published_artifact(published)))
        except ValueError as refused:
            reasons.append(f"{published.name}: {refused}")
    models = sorted({str(cell["model"]) for cell in artifact.cells})
    raise Refusal(
        f"no published card measured {_format.words(models)}, so this card on your tools has "
        "no published card to stand beside; it is read on its own"
        + (f" ({'; '.join(reasons)})" if reasons else "")
    )


ARCHIVE_WORDS = "the cards measured on generator 0, kept as they were measured"
"""The heading `card --published` puts over the archive's cards."""

DEPTH_NOTE_MARK = "no stage lies above the goal"
"""Words of the published cards' note on depth, by which the note is found in a document."""


def _note_in(document: str) -> str | None:
    for line in document.splitlines():
        if DEPTH_NOTE_MARK in line:
            return line.strip().lstrip("- ").strip()
    return None


def _depth_note(document: str, cells: list[dict[str, Any]]) -> str | None:
    """The published cards' own note on depth when the card's depth arms include the ladder's
    top level: at the top level strict cannot fail by overshooting, so
    depth is read on leaky.  Taken from the card's own document when it carries the note (a
    card with the whole axis), else from the document of a published card of the first design,
    current or archived, which a card with fewer levels does not render; never typed here."""
    from poisson_tasks.knobs import levels

    top = max(levels("depth"))
    if not any(str(cell["arm_id"]) == f"depth:d{top}" for cell in cells):
        return None
    found = _note_in(document)
    if found is not None:
        return found
    from poisson_tasks import calibration, card_v2

    for published in (*cards.published(), *cards.archived()):
        if card_v2.read(Path(published.folder) / "artifact.json") is not None:
            continue  # a version 2 card's document words depth its own way
        try:
            found = _note_in(calibration.render_document(cards.recompute(published).artifact))
        except (OSError, ValueError):
            continue
        if found is not None:
            return found
    return None


def _provenance_like(folder: Path) -> Any:
    """The thresholds a refused card was judged by: the library's, as every card's are."""
    from poisson_tasks import calibration

    class _Thresholds:
        no_call_threshold = float(calibration.NO_CALL_THRESHOLD)
        instrument_threshold = 0.02

    return _Thresholds()


# ---------------------------------------------------------------------------
# --published, --check, --page
# ---------------------------------------------------------------------------


def _published(ctx: Context) -> Result:
    wanted = ctx.args.published
    found = [card for card in cards.published() if not wanted or card.name == wanted]
    archive = [card for card in cards.archived() if not wanted or card.name == wanted]
    if not found and not archive:
        raise Refusal("this install ships no published card")
    rows: list[Any] = []
    failed: list[str] = []
    current: dict[str, Any] = {}
    archived: dict[str, Any] = {}
    for part, data in ((found, current), (archive, archived)):
        if part is archive and archive:
            # The archive under its own heading, after the current cards.
            rows.append(Row("archive", ARCHIVE_WORDS))
        for card in part:
            try:
                made = cards.recompute(card)
            except ValueError as refused:
                rows.append(Row(card.name, f"cannot be rebuilt: {refused}"))
                failed.append(card.name)
                data[card.name] = {"identical": False, "records": 0}
                continue
            state = "current for this install" if made.current else (
                "not current: this install's generator differs from the card's")
            if made.identical:
                rows.append(Row(card.name, f"rebuilds byte for byte from "
                                           f"{_format.plural(made.records, 'record')} · {state}"))
            else:
                rows.append(Row(card.name, f"no longer rebuilds byte for byte from its "
                                           f"{_format.plural(made.records, 'record')} · {state}"))
                failed.append(card.name)
            data[card.name] = {"identical": made.identical, "current": made.current,
                               "records": made.records}
    names = _format.words([card.name for card in (*found, *archive)])
    held = {"cards": current, "archive": archived}
    if failed:
        return Result(
            schema=SCHEMA, verdict="failed", tone="bad",
            sentence=f"the published card for {_format.words(failed)} no longer rebuilds from "
                     "its records", rows=rows, exit=4, data=held,
        )
    which = "every published card" if not wanted and len(found) + len(archive) > 1 else (
        f"the published card for {names}")
    return Result(schema=SCHEMA, verdict="ok",
                  sentence=f"{which} rebuilds from its records byte for byte",
                  rows=rows, data=held)


def _check(ctx: Context, path: Path) -> Result:
    if path.is_file() and path.suffix == ".zip":
        with tempfile.TemporaryDirectory(prefix="poisson-tasks-card-") as scratch:
            with zipfile.ZipFile(path) as bundle:
                bundle.extractall(scratch)
            folders = [Path(name).parent for name in Path(scratch).rglob("artifact.json")]
            if not folders:
                raise Refusal(f"{path} holds no artifact.json, so there is no card to check")
            return _check_folder(ctx, folders[0], shown(path))
    if not (path / "artifact.json").is_file():
        raise Refusal(f"{shown(path)} is not a card folder: it holds no artifact.json")
    return _check_folder(ctx, path, shown(path))


def _check_folder(ctx: Context, folder: Path, name: str) -> Result:
    try:
        made = cards.recompute(cards.PublishedCard(name=name, folder=folder))
    except (OSError, ValueError) as refused:
        raise Refusal(f"{name} cannot be recomputed: {refused}") from None
    if made.identical:
        return Result(
            schema=SCHEMA, verdict="ok",
            sentence=f"{name} rebuilds from its {_format.plural(made.records, 'record')} byte "
                     "for byte",
            data={"identical": True, "records": made.records, "current": made.current},
        )
    return Result(
        schema=SCHEMA, verdict="failed", tone="bad",
        sentence=f"{name} no longer rebuilds from its {_format.plural(made.records, 'record')}: "
                 "the artifact differs from what the records give", exit=4,
        data={"identical": False, "records": made.records, "current": made.current},
    )


def _page(ctx: Context) -> Result:
    args = ctx.args
    from poisson_tasks import calibration, card_v2

    if args.run is not None:
        need_verifiers(ctx, "card --page", SCHEMA)
    current = list(cards.published())
    held = [card_v2.read(Path(card.folder) / "artifact.json") for card in current]
    if current and all(stored is not None for stored in held):
        return _page_v2(ctx, current, [stored for stored in held if stored is not None])
    artifacts = [cards.recompute(card).artifact for card in current]
    included: list[str] = [card.name for card in current]
    if args.run is not None:
        folder = Path(args.run)
        try:
            made = calibration.card_from_run(folder)
        except ValueError as refused:
            raise Refusal(str(refused)) from None
        if made.artifact is not None and all(
            calibration.comparable(made.artifact, other).field is None for other in artifacts
        ) and not any(calibration.comparable(made.artifact, other).same_model
                      for other in artifacts):
            artifacts.append(made.artifact)
            included.append(folder.name)
        else:
            ctx.ui.note(f"the run's card at {shown(folder)} was not measured the published "
                        "cards' way, so the page holds the published cards alone")
    target = Path(args.out) if args.out is not None else Path("calibration.md")
    refuse_overwrite([target], args.force, ctx, "card", "--page")
    target.write_text(calibration.render_combined_document(artifacts), encoding="utf-8")
    return Result(
        schema=SCHEMA, verdict="ok",
        sentence=f"wrote the page for {_format.words(included)}",
        rows=[Row("wrote", shown(target))], data={"wrote": str(target), "cards": included},
    )


PAGE_TITLE = "What each level is worth: the published cards"
PAGE_WORDS = (
    "Each card is one model's result on the same tasks: every level of every dial, sixty tasks "
    "a level at five attempts each. Nothing on this page pools two models or ranks them."
)


def _page_v2(ctx: Context, current: list[Any], stored: list[dict[str, Any]]) -> Result:
    """The page of the version 2 cards: each current card whole, from its stored artifact, and
    then the bridge record in a section of its own with its readings and the replication check.
    Nothing of the archive is on it but the figures that check reads; the archive's own page is
    rendered from its cards as it always was."""
    from poisson_tasks import calibration, card_v2, measurement

    args = ctx.args
    if args.run is not None:
        ctx.ui.note(f"the run's card at {shown(Path(args.run))} is not set on the page of the "
                    "published cards, so the page holds the published cards alone")
    lines = [f"# {PAGE_TITLE}", "", PAGE_WORDS, ""]
    for card, artifact in zip(current, stored, strict=True):
        lines += [card_v2.render(artifact, depth=2, title=f"{card.name}, card version 2")
                  .rstrip("\n"), ""]
    archive = {Path(card.folder).name: card for card in cards.archived()}
    for record in cards.bridge():
        artifact_ = card_v2.read(Path(record.folder) / "artifact.json")
        if artifact_ is None:
            continue
        model = str(artifact_["model"])
        lines += [f"## The bridge record, {model}", "", measurement.BRIDGE_WORDS, ""]
        for dial in (*measurement.DIALS, *measurement.SHIPPED_DIALS):
            found = artifact_["dials"].get(dial, {}).get("measurement")
            if found is not None:
                lines += measurement.render_reading(found, who=dial)
        lines.append("")
        before = archive.get(Path(record.folder).name)
        if before is not None:
            def by_arm(path: Path) -> dict[str, list[Any]]:
                out: dict[str, list[Any]] = {}
                for row in calibration.read_records(path / calibration.RECORDS_FILE):
                    out.setdefault(row.arm_id, []).append(row)
                return out

            rows = measurement.replication(by_arm(Path(record.folder)),
                                           by_arm(Path(before.folder)))
            lines += ["### The replication check", "", measurement.REPLICATION_WORDS, "",
                      *measurement.render_replication(rows), ""]
    target = Path(args.out) if args.out is not None else Path("calibration.md")
    refuse_overwrite([target], args.force, ctx, "card", "--page")
    target.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")
    included = [card.name for card in current]
    return Result(
        schema=SCHEMA, verdict="ok",
        sentence=f"wrote the page for {_format.words(included)}",
        rows=[Row("wrote", shown(target))], data={"wrote": str(target), "cards": included},
    )
