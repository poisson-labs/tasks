"""`doctor`: is this environment ready.

One line per check, each with its own status word: Python, the package and where it was
imported from, the tokenizer file, the settings file, the key, the harness and the platform.
Exit 0 when ready, 4 when not, each failing line ending with what to run.  `--fix` fetches the
tokenizer file when it is missing, the one thing `doctor` changes; `--offline` opens no socket;
`--show-command` prints the `init --yes` command that writes the settings file.  With `[own]`
in the settings file, the tool file is read again and its summary reported:
the counts, each refusal, the file's digest, and one line per knob the set reaches, the shipped
ones first, with the knob probe's status on each model, or, for a knob
that is experimental, the reason `arms.EXPERIMENTAL_KNOBS` gives; one line says why landed is not
offered on a set with a write to target and no read that can check it; when the newest run of the
same tool file carries another digest, one line says so, naming both.  The lines about the knobs
load the task generator, which needs the tokenizer file: without it they are left out, and one line
says that they come once it is there.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from poisson_tasks import arms, config, providers
from poisson_tasks._extra_line import extra_line
from poisson_tasks._fetch_words import why
from poisson_tasks.cli import _format
from poisson_tasks.cli._common import (
    HARNESS_LINE,
    WINDOWS_LINE,
    Context,
    config_words,
    have_verifiers,
    host_of,
    load_settings,
    never_asked_rows,
    not_compared_rows,
    own_summary,
    refused_next,
    settings_exist,
    settings_root,
    shown,
    verifiers_fault,
)
from poisson_tasks.cli._result import Command, Refusal, Result, Row

SCHEMA = "poisson-tasks.doctor/1"
DIGEST_SHOWN = 12
"""How many characters of a digest a line shows."""
ONLY_A_RUN_NEEDS = ("key", "harness")
"""The lines that say why a model cannot be run, and nothing of your own agent."""
KNOBS_LATER = ("not looked at yet: which knobs this set reaches, and whether the settings ask for "
               "one it does not, come once the tokenizer file is there")
"""The knobs line on your own tools when there is no tokenizer file to load the generator with."""


def _version() -> str:
    try:
        return importlib.metadata.version("poisson-tasks")
    except importlib.metadata.PackageNotFoundError:
        return "unknown version"


def _without_verifiers() -> str:
    """The harness row without verifiers: what is not available here, and the install line that
    works in this environment, with where it installs when that is not here."""
    found = extra_line()
    if found.reason.startswith("which does not install"):
        return (f"run and export --to verifiers need verifiers, {found.reason}; {found.line} adds "
                "them in an environment of its own")
    text = ("verifiers is not installed, so run and export --to verifiers are not available "
            f"here; {found.line} adds them")
    return f"{text} {found.where}" if found.where else text


def _ready_row(label: str, failing: Sequence[Row], words: str) -> Row:
    """The line for one of `test` and `run`: what it does here, or which lines say why not."""
    if not failing:
        return Row(label, words, "ok")
    named = list(dict.fromkeys(row.label for row in failing))
    say = "line says" if len(named) == 1 else "lines say"
    return Row(label, f"not yet: the {_format.words(named)} {say} why", "bad")


def _digest(path: str) -> str:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]
    except OSError:
        return "unreadable"


def doctor(ctx: Context) -> Result:
    args = ctx.args
    ui = ctx.ui
    report = providers.environment_report()
    settings: Any = None
    settings_problem: str | None = None
    if settings_exist(ctx) or ctx.config_given:
        try:
            settings = load_settings(ctx)
            # a label the package has left reads, and every command that makes tasks refuses it
            config.refuse_left_generator_version(settings)
        except Refusal as refused:
            if not settings_exist(ctx):
                raise
            settings_problem = refused.message
        except config.ConfigError as refused:
            settings, settings_problem = None, str(refused)
    if args.show_command:
        if settings is None:
            raise Refusal(settings_problem or
                          f"there is no settings file at {ctx.config_path}; "
                          f"{ctx.command('init', settings=False)} writes one")
        try:
            command = config.equivalent_init_command(settings, prog=ctx.prog)
        except config.ConfigError as refused:
            raise Refusal(str(refused)) from None
        return Result(
            schema=SCHEMA, verdict="ok",
            sentence=f"{ctx.config_path} is written by this command, with no questions:",
            rows=[Command("", command)], data={"command": command},
        )

    rows: list[Row] = []
    nexts: list[str] = []
    settings_next: list[str] = []
    refusal = config.tool_calls_refused(settings) if settings is not None else None
    if refusal is not None:
        # nothing is asked of the endpoint: a run of this file is refused before it starts
        settings_next = refused_next(ctx, settings, refusal)
        if settings.own is None:
            settings, settings_problem = None, str(refusal)

    rows.append(Row("python", f"{report.python} ({report.python_version})", "ok"))
    rows.append(Row("package", f"poisson-tasks {_version()} at {report.package}", "ok"))
    if report.package_outside_environment:
        ui.note(f"the package at {report.package} is outside this environment ({sys.prefix}): "
                "an editable install, or another project's copy on the path")

    # the tokenizer, fetched under --fix
    tokenizer = report.tokenizer
    tokenizer_path = report.tokenizer_path
    fetched = False
    fix_problem: str | None = None
    if tokenizer != "present" and args.fix:
        if not args.yes and not sys.stdin.isatty():
            raise Refusal("doctor --fix asks before fetching the tokenizer file, and stdin is "
                          "not a terminal; pass --yes")
        wanted = args.yes or ui.confirm(
            "Tasks needs a 3.6 MB tokenizer file, fetched once into this environment from "
            "openaipublic.blob.core.windows.net. Fetch it now?", True)
        if wanted:
            try:
                with ui.status("fetching the tokenizer file"):
                    tokenizer_path = str(providers.fetch_tokenizer())
            except PermissionError as reason:
                fix_problem = (f"cannot write {reason.filename or tokenizer_path} (permission "
                               "denied); give this user write access to that folder, or install "
                               "the package where it can write")
            except (OSError, RuntimeError) as reason:
                fix_problem = f"the fetch failed: {why(reason)}"
            else:
                tokenizer, fetched = "present", True
    if tokenizer == "present":
        text = (f"{'fetched' if fetched else 'present'} (o200k_base, sha256 "
                f"{_digest(tokenizer_path)}) at {tokenizer_path}")
        rows.append(Row("tokenizer", text, "ok"))
    else:
        fix = ctx.command("doctor", "--fix", "--yes", settings=False)
        if fix_problem is not None:
            text = f"{'missing' if tokenizer == 'missing' else 'wrong digest'}: {fix_problem}"
        elif tokenizer == "missing":
            text = f"missing: the file is not at {tokenizer_path}; fetch it with {fix}"
        else:
            text = (f"the file at {tokenizer_path} is not the one the tokenizer needs; fetch it "
                    f"again with {fix}")
        rows.append(Row("tokenizer", text, "bad"))
        if fix_problem is None:
            nexts.append(fix)

    # the settings file, against your tool file when it names one: a tool file that cannot be used
    # is said by its own lines, and what the settings ask of one that can is said here
    own_rows: list[Row] = []
    own_data: dict[str, Any] = {}
    unmet: config.ConfigError | None = None
    if settings is not None and settings.own is not None:
        has_tokenizer = tokenizer == "present"
        own_rows, own_data = _own_rows(ctx, settings, has_tokenizer=has_tokenizer)
        if has_tokenizer and not any(row.status == "bad" for row in own_rows):
            unmet = config.own_tools_unmet(settings, root=settings_root(ctx))
    if unmet is not None:
        rows.append(Row("config", str(unmet), "bad"))
    elif settings is not None and refusal is not None:
        rows.append(Row("config", str(refusal), "bad"))  # a run's alone: `test` asks no model
        nexts += settings_next
    elif settings is not None:
        rows.append(Row("config", f"{ctx.config_path}: {config_words(settings)}, against "
                                  f"{settings.model.name}", "ok"))
    elif settings_problem is not None:
        rows.append(Row("config", settings_problem, "bad"))
        nexts += settings_next
    else:
        rows.append(Row("config", f"no settings file at {ctx.config_path} yet; "
                                  f"{ctx.command('init', settings=False)} writes one", "ok"))
        nexts.append(ctx.command("init"))

    # the key
    key_status = "ok"
    key_data: dict[str, Any] = {}
    if settings is not None:
        model = settings.model
        if not model.api_key_env:
            key_text = f"none needed for {host_of(model.base_url)}"
        elif not providers.key_is_set(model.api_key_env):
            found = providers.check_key(model)
            key_text, key_status = found.detail, "bad"
            key_data = {"status": found.status}
        elif args.offline or refusal is not None:
            why_not = "--offline" if args.offline else "a run of this file is refused"
            key_text = f"{model.api_key_env} is set (not checked: {why_not})"
            key_data = {"status": "not checked"}
        else:
            try:
                found = providers.check_key(model)
            except config.ConfigError as refused:
                key_text, key_status = str(refused), "bad"
            else:
                key_text = found.detail
                key_data = {"status": found.status}
                if found.status in (providers.REFUSED, providers.MODEL_MISSING,
                                    providers.UNREACHABLE):
                    key_status = "bad"
        rows.append(Row("key", key_text, key_status))

    # your own tools: the file read again, its summary, the knobs, the last run's digest
    rows += own_rows

    # the harness and the platform.  Without verifiers a run cannot start, which is a failure
    # when there is a settings file for one and only a note when there is not.
    fault = verifiers_fault() if have_verifiers() else None
    if fault is not None:
        rows.append(Row("harness", f"verifiers is installed and does not load ({fault}), so run "
                        "and export --to verifiers are not available here; "
                        f"{extra_line().line} puts that right",
                        "bad" if settings is not None else "note"))
    elif have_verifiers():
        harness = HARNESS_LINE.replace("the first episode", "each run's first episode", 1)
        if report.uv:
            harness += "; uv is already at ~/.local/bin/uv"
        rows.append(Row("harness", harness, "ok"))
    else:
        harness = _without_verifiers()
        rows.append(Row("harness", harness, "bad" if settings is not None else "note"))
    if report.platform_supported:
        name = {"darwin": "macOS", "linux": "Linux"}.get(report.platform, report.platform)
        rows.append(Row("platform", f"{name} ({report.platform})", "ok"))
    else:
        rows.append(Row("platform", f"{report.platform}: {WINDOWS_LINE}", "bad"))

    failing = [row for row in rows if row.status == "bad"]
    ready = not failing
    target = ctx.config_path if settings is not None else "tasks"
    ready_to: dict[str, bool] = {}
    for_test: list[Row] = []
    if settings is not None and settings.own is not None:
        # on your own tools, `test` runs your agent and needs neither a key nor verifiers
        only_a_run = (*ONLY_A_RUN_NEEDS, *([] if refusal is None or unmet is not None
                                           else ["config"]))
        for_test = [row for row in failing if row.label not in only_a_run]
        ready_to = {"test": not for_test, "run": ready}
        rows.append(_ready_row("agent", for_test, "poisson-tasks test runs your own agent on "
                               "these tasks; it needs no key and no verifiers"))
        rows.append(_ready_row("model", failing, f"poisson-tasks run runs {settings.model.name} "
                                                  "on these tasks"))
    if not ready and ready_to.get("test"):
        ready = True
        sentence = (f"this environment is ready to test your own agent on {target}, and not yet "
                    f"to run a model on it: the {failing[0].label} line says why")
    elif ready:
        sentence = f"this environment is ready to run {target}"
        if settings is None:
            sentence += f"; there is no settings file at {ctx.config_path} yet"
    else:
        # what keeps a test back keeps a run back too, so it is the line to read first
        first = (for_test or failing)[0]
        sentence = f"this environment cannot run {target} yet: the {first.label} line says why"
        if settings is not None and all(row.label in ONLY_A_RUN_NEEDS for row in failing):
            sentence += "; generate, verify, serve and holdout work now"
    return Result(
        schema=SCHEMA, verdict="ok" if ready else "not ready", tone="good" if ready else "bad",
        sentence=sentence, rows=list(rows), next=nexts, exit=0 if ready else 4,
        data={
            "ready": ready,
            **({"ready_to": ready_to} if ready_to else {}),
            "checks": {row.label: {"status": row.status, "text": row.value} for row in rows},
            "key": key_data,
            **({"tools": own_data} if own_data else {}),
        },
    )


# ---------------------------------------------------------------------------
# your own tools
# ---------------------------------------------------------------------------


def _own_rows(ctx: Context, settings: Any, *,
              has_tokenizer: bool) -> tuple[list[Row], dict[str, Any]]:
    """The lines for a settings file with `[own]`: the tool file read again and its summary
    (the counts, each refusal, the digest), the knobs offered on this set with the probe's status
    on each model, and the last run's digest when it differs.  Without the tokenizer file, one
    line stands for those about the knobs."""
    from poisson_tasks import own

    rows: list[Row] = []
    path = config.own_file_path(settings.own, settings_root(ctx))
    where = shown(path)
    try:
        data = Path(path).read_bytes()
    except OSError as error:
        rows.append(Row("tools", f"the tool file {where} cannot be read ({error.strerror}); "
                                 f"[own] file names it in {ctx.config_path}", "bad"))
        return rows, {"file": path, "readable": False}
    name = settings.own.name if settings.own.name is not None else Path(settings.own.file).stem
    try:
        reading = config.read_own_tools(data, format=settings.own.format, name=name)
    except own.OwnToolsError as refused:
        rows.append(Row("tools", f"{where} is refused: {refused}", "bad"))
        return rows, {"file": path, "readable": True, "refused": str(refused)}
    try:
        toolset = own.apply_effects(reading.toolset, read=settings.own.read,
                                    write=settings.own.write)
    except own.OwnToolsError as refused:
        found = config.names_a_refused_tool(settings.own, reading)
        said = str(refused) if found is None else f"[own] {found[0].partition('.')[2]} {found[1]}"
        rows.append(Row("tools", f"{where}: {said}", "bad"))
        return rows, {"file": path, "readable": True, "refused": str(refused)}
    summary = own_summary(reading, toolset)
    rows.append(Row("tools", f"{summary[0]} in {where}", "ok"))
    for line in reading.refused:
        rows.append(Row("refused", line.line, "refused"))
    rows.append(Row("file", f"{summary[len(reading.refused) + 1]}", "ok"))
    held: dict[str, Any] = {"file": path, "readable": True, "digest": toolset.file_digest}
    if has_tokenizer:
        found = _uncompared(settings, settings_root(ctx))
        if found is not None:
            for row in not_compared_rows(ctx, found, path):
                rows.append(Row(row.label, row.value, "note"))
            held.update(found.key())
        unasked = _unasked(settings, toolset)
        if unasked is not None:
            for row in never_asked_rows(ctx, unasked, path):
                rows.append(Row(row.label, row.value, "note"))
            held.update(unasked.key())
        knob_rows, knob_data, refused_flow = _knob_rows(settings, toolset)
        rows += knob_rows
        held.update(knob_data)
        if refused_flow:
            return rows, held
    else:
        rows.append(Row("knobs", KNOBS_LATER, "note"))
    last = _last_run(settings_root(ctx) / settings.output.runs, path, name)
    if last is not None:
        folder, digest = last
        if digest != toolset.file_digest:
            rows.append(Row("run", f"{shown(folder)} ran on another version of this tool "
                                        f"file (sha256 {digest[:DIGEST_SHOWN]} then, "
                                        f"{toolset.file_digest[:DIGEST_SHOWN]} now): its tasks "
                                        "changed, so the next run starts a new folder", "ok"))
            held["last_run"] = {"folder": str(folder), "digest": digest, "changed": True}
        else:
            rows.append(Row("run", f"{shown(folder)}, the newest run on this tool file", "ok"))
            held["last_run"] = {"folder": str(folder), "digest": digest, "changed": False}
    return rows, held


def _uncompared(settings: Any, root: Path) -> Any:
    """The arguments no verdict on the plan's tasks compares, or `None` for a settings file that
    makes no plan on these tools, which the `config` or the `knobs` line says why."""
    from poisson_tasks import own_compared

    try:
        plan = config.resolve_plan(settings, root=root)
        return own_compared.find_in_plan(plan, own_compared.read_of_each(plan))
    except ValueError:
        return None


def _unasked(settings: Any, toolset: Any) -> Any:
    """The tools no task on this set asks for, or `None` where a flow is refused, which the `knobs`
    line says."""
    from poisson_tasks import own_compared
    from poisson_tasks.own.generator import Flow, check_flows

    flows = tuple(Flow(*flow) for flow in settings.own.flows)
    try:
        check_flows(toolset, flows)
    except ValueError:
        return None
    return own_compared.never_asked(toolset, flows)


def _knob_rows(settings: Any, toolset: Any) -> tuple[list[Row], dict[str, Any], bool]:
    """The lines about the knobs this set reaches, what `--json` holds of them, and whether a flow
    of the settings file was refused, which is then the only line.  Loads the task generator, so
    it needs the tokenizer file."""
    from poisson_tasks import own_compared
    from poisson_tasks.own import card as own_card
    from poisson_tasks.own import recipes as own_recipes
    from poisson_tasks.own.generator import LANDED_NEEDS_A_CHECK_READ, Flow

    rows: list[Row] = []
    flows = tuple(Flow(*flow) for flow in settings.own.flows)
    try:
        offered = own_recipes.offered_knobs(toolset, flows=flows)
        shipped = own_recipes.shipped_knobs(toolset, flows=flows)
    except ValueError as refused:
        return [Row("knobs", f"a flow is refused: {refused}", "bad")], {}, True
    ordered = [*shipped, *(knob for knob in offered if knob not in shipped)]
    statuses = own_card.probe_statuses(ordered)
    if ordered:
        rows.append(Row("knobs", f"{_format.words(ordered)} reach a level on this set"
                                 + (f"; {_format.words(shipped)} shipped and lead the recipes"
                                    if shipped else ""), "ok"))
    else:
        rows.append(Row("knobs", "no knob reaches a level on this set", "ok"))
    experimental = {knob: arms.EXPERIMENTAL_KNOBS[knob] for knob in ordered
                    if knob in arms.EXPERIMENTAL_KNOBS}
    for knob in ordered:
        if knob in statuses:
            said = "; ".join(f"{status} on {model}" for model, status in statuses[knob].items())
            words = f"the knob probe's status on the built-in tasks: {said}"
        elif knob in experimental:
            words = (f"experimental: {experimental[knob]}, not on the published cards and not by "
                     "the knob probe")
        else:
            words = "measured on the published cards, not by the knob probe"
        rows.append(Row(knob, words, "note"))
    if "faults" in offered and "landed" not in offered:
        rows.append(Row("check read", "landed is not offered on this set. "
                        + own_compared.dial_sentence(toolset, "landed", LANDED_NEEDS_A_CHECK_READ),
                        "note"))
    # What the set lacks for the two stale-data knobs, each a note row under its own label and
    # not a knob's name, as `check read` is: `carrier read`, `named key`, `showing read`.
    from poisson_tasks.cli._init import stale_data_notes

    for label, words in stale_data_notes(toolset, offered, flows):
        rows.append(Row(label, words, "note"))
    if not flows:
        from poisson_tasks.own.generator import UNAVAILABLE_WITHOUT_FLOWS

        rows.append(Row("flows", f"none declared, so depth and shape are unavailable: "
                                 f"{UNAVAILABLE_WITHOUT_FLOWS}", "note"))
    data = {"knobs": list(ordered), "statuses": statuses, "experimental": experimental}
    return rows, data, False


def _last_run(runs_dir: Path, path: str, name: str) -> tuple[Path, str] | None:
    """The newest run folder whose `plan.json` names the same tool file (its set's name and the
    file's name), and the digest it was made with."""
    import json

    if not runs_dir.is_dir():
        return None
    found: list[tuple[int, str, Path, str]] = []
    for child in sorted(runs_dir.iterdir()):
        plan_file = child / "plan.json"
        if not child.is_dir() or not plan_file.is_file():
            continue
        try:
            held = json.loads(plan_file.read_text(encoding="utf-8"))["plan"]
            own_held = held.get("own")
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if not isinstance(own_held, dict):
            continue
        same_name = str(own_held.get("name")) == name
        same_file = Path(str(own_held.get("file", ""))).name == Path(path).name
        if same_name and same_file and isinstance(own_held.get("file_digest"), str):
            found.append((plan_file.stat().st_mtime_ns, child.name, child, own_held["file_digest"]))
    if not found:
        return None
    _, _, folder, digest = max(found)
    return folder, digest
