"""What the verbs share: the context of one call, the settings file, the tokenizer check, the
words for a plan, the next command, and small helpers over paths."""

from __future__ import annotations

import dataclasses
import difflib
import functools
import os
import platform
import re
import shlex
import sys
import urllib.parse
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from poisson_tasks import arms, config, providers
from poisson_tasks._extra_line import PIP_LINE, not_loading, refusal
from poisson_tasks.cli import _format
from poisson_tasks.cli._result import Refusal, Result, Row, Usage

DEFAULT_SETTINGS = "tasks.toml"
HARNESS_LINE = (
    "the first episode sets up uv with astral.sh's installer unless uv 0.6.10 or later is "
    "already on your PATH, and fetches four packages and their dependencies from PyPI"
)
EXTRA_INSTALL = PIP_LINE
"""The plain install line of the extra that runs a model, exports to verifiers and makes a card
from a run's traces: `pip install "poisson-tasks[verifiers]"`.  A refusal prints the line that
works in the environment it is printed in, which `poisson_tasks._extra_line` gives."""
WINDOWS_LINE = (
    "runs need macOS or Linux (the harness uses a POSIX shell); generate, card, verify and "
    "export work here"
)


@dataclasses.dataclass
class Context:
    """One call of the command: the prog, the parsed arguments, the renderer and the settings
    file's path, as given or by default."""

    prog: str
    args: Any
    ui: Any
    config_path: str
    config_given: bool
    json: bool
    shown: list[Any] = dataclasses.field(default_factory=list)
    typed: list[str] = dataclasses.field(default_factory=list)
    """The verb and its words as typed, without `--config` (rule N3: a refusal's `next:` is the
    command as typed, plus what was missing)."""
    outcome: Any = None
    refused: Any = None

    def show(self, result: Any) -> None:
        """Print an intermediate result (`run`'s plan): as text now, or remembered for the
        JSON document under `--json`."""
        if result.silent:
            return
        if self.json:
            self.shown[:] = [result]
        else:
            self.ui.show(result)

    def command(self, *words: str, settings: bool = True) -> str:
        """`<prog> <words>`, carrying `--config` as the user gave it when the command reads the
        settings file, so a `next:` command finds the user's file (`docs/cli-look.md`, rule 13)."""
        argv = [*shlex.split(self.prog), *words]
        if settings and self.config_given:
            argv += ["--config", self.config_path]
        return " ".join(shlex.quote(word) for word in argv)


# ---------------------------------------------------------------------------
# the platform and the tokenizer
# ---------------------------------------------------------------------------


def is_windows() -> bool:
    return sys.platform == "win32" or platform.system() == "Windows"


def tokenizer_present() -> bool:
    """Whether the tokenizer file is in this environment, read with no module that loads it."""
    return providers.environment_report().tokenizer == "present"


def have_verifiers() -> bool:
    """Whether verifiers is installed here (the `verifiers` extra).  Looked up, not imported."""
    import importlib.util

    try:
        return importlib.util.find_spec("verifiers") is not None
    except (ImportError, ValueError):
        return False


_LOAD = """\
import sys
try:
    from poisson_tasks import _wheel
    for name in _wheel._PLACES:
        getattr(_wheel, name)
    import mcp.server.fastmcp, verifiers.v1.clients.eval, verifiers.v1.dialects.base
except Exception as error:
    said = " ".join(str(error).split())
    sys.stdout.write("\\n" + (said or type(error).__name__))
    sys.exit(9)
"""
"""What a run loads of verifiers, which looks most of its names up only when they are asked for, and
of the server its tools are on.  None of it is Tasks' own: that needs the tokenizer file too."""


@functools.cache
def verifiers_fault() -> str | None:
    """Why the verifiers installed here does not load, in the error's own words, or `None` when it
    does.  Loaded in a process of its own, once: it takes a second or two, and verifiers reads its
    environment as it is imported.  A process that cannot be started says nothing of verifiers."""
    import subprocess

    try:
        done = subprocess.run([sys.executable, "-P", "-c", _LOAD], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=300, check=False)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if done.returncode != 9:
        return None
    # the file an import error ends with is a path in this install, and says nothing more
    return re.sub(r" \(/[^()]*\)$", "", done.stdout.rpartition("\n")[2])


def need_verifiers(ctx: Context, what: str, schema: str) -> None:
    """Refuse `what` (the command as typed, from the verb on) when verifiers is not installed, or
    is and does not load, before a key is read, a folder made or a model called: one `error:`
    line, the extra's install line as the next step, and under `--json` the verb's document,
    verdict `refused`.  The line is the one that works here: beside `mcp` 2, or on a Python
    verifiers does not install on, it makes an environment of the extra's own."""
    if have_verifiers():
        why = verifiers_fault()
        if why is None:
            return
        sentence, line = not_loading(what, why)
    else:
        sentence, line = refusal(what)
    if ctx.json:
        ctx.shown[:] = [Result(schema=schema, verdict="refused", tone="warn", sentence=sentence,
                               next=[line], exit=1)]
    raise Refusal(sentence, [line])


def need_tokenizer(ctx: Context, schema: str) -> None:
    """Refuse, before anything that loads the tokenizer is imported, when the file is absent:
    one `error:` line, the command that fetches the file as the next step, and under `--json`
    the verb's document (`schema`), verdict `refused`, as `need_verifiers` prints.  The next step
    fetches without a question (`doctor --fix --yes`), so a program that follows it never meets
    a prompt."""
    report = providers.environment_report()
    if report.tokenizer == "present":
        return
    what = "is not in this environment" if report.tokenizer == "missing" else (
        "in this environment is not the file the tokenizer needs")
    sentence = f"the tokenizer file {what} ({report.tokenizer_path})"
    following = [ctx.command("doctor", "--fix", "--yes", settings=False)]
    if ctx.json:
        ctx.shown[:] = [Result(schema=schema, verdict="refused", tone="warn", sentence=sentence,
                               next=following, exit=1)]
    raise Refusal(sentence, following)


# ---------------------------------------------------------------------------
# the settings file and the plan
# ---------------------------------------------------------------------------


def settings_exist(ctx: Context) -> bool:
    return Path(ctx.config_path).is_file()


def load_settings(ctx: Context) -> Any:
    """The settings file's config, or a refusal in one line: the reader's own for a file it
    refuses, and one naming the file and `init` when there is none."""
    path = Path(ctx.config_path)
    if not path.is_file():
        raise Refusal(
            f"there is no settings file at {ctx.config_path}; "
            f"{ctx.command('init', settings=False)} writes one",
            [ctx.command("init")],
        )
    try:
        return config.load_config(path)
    except config.ConfigError as refused:
        raise Refusal(str(refused)) from None


def resolve(settings: Any, root: str | os.PathLike[str] | None = None) -> Any:
    """The settings file's plan; `root` is the settings file's folder, where a tool file named
    by `[own]` is read from."""
    try:
        return config.resolve_plan(settings, root=root)
    except config.ConfigError as refused:
        raise Refusal(str(refused)) from None


def effort_command(ctx: Context, settings: Any, effort: str) -> str:
    """The command that writes the settings file again with another reasoning effort and every other
    setting as it is.  For a file no `init` command writes it is `doctor`, which checks the file
    once it is edited."""
    decoding = dataclasses.replace(settings.decoding, reasoning_effort=effort)
    try:
        words = config.equivalent_init_command(
            dataclasses.replace(settings, decoding=decoding), prog="poisson-tasks")
    except config.ConfigError:
        return ctx.command("doctor")
    return ctx.command("init", "--force", *words[2:])


def refused_next(ctx: Context, settings: Any, refused: Any) -> list[str]:
    """The next command after `config.tool_calls_refused`: the file with the effort that works,
    or `init`'s questions again for a model that no effort helps."""
    if refused.key == "model.name":
        return [ctx.command("init", "--force")]
    return [effort_command(ctx, settings, "none")]


def settings_root(ctx: Context) -> Path:
    """The settings file's folder: where `[own] file`, the runs and the tasks are relative to."""
    return Path(ctx.config_path).parent


# ---------------------------------------------------------------------------
# words for a plan
# ---------------------------------------------------------------------------


def _knob_words(knob: str, levels: Sequence[int], controls: bool) -> str:
    note = " (experimental)" if knob in arms.EXPERIMENTAL_KNOBS else ""
    text = f"{knob}{note} at {_format.words(levels)}"
    if controls:
        text += ", with the control arms" if len(levels) > 2 else ", with the control arm"
    return text


def _arms_words(specs: Sequence[Any]) -> str:
    """The arms of a plan, by knob: `depth at 1, 3 and 8`, with the control arms named."""
    parts = []
    seen: list[str] = []
    for spec in specs:
        if spec.knob not in seen:
            seen.append(spec.knob)
    for knob in seen:
        own = [spec for spec in specs if spec.knob == knob]
        levels = [spec.level for spec in own if spec.control is None]
        parts.append(_knob_words(knob, levels, any(spec.control is not None for spec in own)))
    return _format.words(parts)


def _dials_words(dials: Any) -> str:
    """The dials of a settings file's table, each at its levels low to high, in the words a
    resolved plan's arms get."""
    return _format.words([_knob_words(dial, sorted(levels), False) for dial, levels in dials])


def split_of(plan: Any) -> str:
    """The split a plan's tasks are from, which is one for all of its arms."""
    return str(plan.arms[0].split) if plan.arms else "eval"


def split_words(split: str) -> str:
    """What a line says after a number of tasks to train on: nothing for tasks to test on, so no
    mark means the eval split everywhere."""
    return "" if split == "eval" else f" on the {split} split"


def split_key(split: str) -> dict[str, Any]:
    """What a `--json` document holds first of its own: `split` for tasks to train on, and nothing
    for tasks to test on."""
    return {} if split == "eval" else {"split": split}


def plan_words(plan: Any) -> str:
    """`depth at 1, 3 and 8, 10 tasks each` for a resolved plan, with the split when it is not
    eval, the attempts when more than one and the strictness when leaky."""
    text = _arms_words(plan.arms)
    text += f", {_format.plural(len(plan.seeds), 'task')} each{split_words(split_of(plan))}"
    if plan.attempts != 1:
        text += f", {_format.plural(plan.attempts, 'attempt')} each"
    if any(spec.strictness == "leaky" for spec in plan.arms):
        text += ", leaky"
    return text


def own_words(settings: Any) -> str:
    """`your tools (acme-support)`, or `your tools (tools.json)` when the set is unnamed, from
    the settings file alone.  An unnamed set is called by its file's name, not the path the
    settings give: these words go on the lines a long path made run to two (the settings line,
    `init`'s closing line, the session's summary), and `doctor` names the whole path once."""
    own = settings.own
    name = own.name if own.name is not None else Path(own.file).name
    return f"your tools ({name})"


def config_words(settings: Any) -> str:
    """The same words from the settings file alone, with no tokenizer: the recipe's arms, or the
    custom knob or dials and their levels, the tasks and the attempts; on the user's own tools the
    recipe or the knob by name, since which arms the set reaches needs the tool file."""
    measure = settings.measure
    if settings.own is not None:
        if measure.dials is not None:
            text = _dials_words(measure.dials)
        elif measure.preset == "custom":
            levels = list(measure.levels or ())
            text = f"{measure.knob or 'depth'} at " + (
                _format.words(levels) if levels else "every level your tools reach")
        else:
            text = f"the {measure.preset} recipe"
        text += f" on {own_words(settings)}"
    elif measure.dials is not None:
        text = _dials_words(measure.dials)
    elif measure.preset == "custom":
        knob = measure.knob or "depth"
        levels = list(measure.levels or ())
        text = _knob_words(knob, levels, bool(measure.controls))
    else:
        recipe = arms.RECIPES[measure.preset]
        specs = [arms.arm_from_id(arm_id) for arm_id in recipe.arms]
        text = _arms_words(specs)
        if measure.preset == "card":
            text = "the published cards' design: " + text
    tasks = settings.tasks
    if tasks.seeds is not None:
        text += f", {_format.plural(len(tasks.seeds), 'chosen task')} each"
    elif tasks.per_level is not None:
        text += f", {_format.plural(tasks.per_level, 'task')} each"
    text += split_words(tasks.split)
    if tasks.attempts != 1:
        text += f", {_format.plural(tasks.attempts, 'attempt')} each"
    if measure.preset == "custom" and measure.strictness == "leaky":
        text += ", leaky"
    return text


def own_summary(reading: Any, toolset: Any) -> list[str]:
    """The lines of `own.summary` for a tool file read as `reading`, counted on `toolset`: the
    same tools with the effects you declared applied (`[own] read` and `write`, `--own-read`,
    `--own-write`, and the answers to `init`'s question about each tool), not the file's alone.
    `init` and `doctor` print these, and the set a run's plan makes counts the same."""
    from poisson_tasks import own

    return str(own.summary(dataclasses.replace(reading, toolset=toolset))).splitlines()


def own_plan_words(plan: Any) -> str:
    """`acme-support, 5 tools from tools.json; ...` for a resolved plan on the user's own tools."""
    own = plan.own
    return (f"{own['name']}, {_format.plural(int(own['tools']), 'tool')} from "
            f"{shown(str(own['file']))}; the responses are simulated from your schemas, and your "
            "backend is never called")


def not_compared_rows(ctx: Context, found: Any, file: str, rest: str | None = None) -> list[Row]:
    """The rows on the arguments no verdict compares (`own_compared.Uncompared`), for a command
    that shows a plan on your own tools.  `rest` says where the ones a row does not name are
    listed: `doctor --json`, which reads the same plan, when it is not given."""
    if rest is None:
        rest = f" ({ctx.command('doctor', '--json')} lists them)"
    return [Row(label, words) for label, words in found.rows(shown(file), rest)]


def never_asked_rows(ctx: Context, found: Any, file: str) -> list[Row]:
    """The rows on the tools no task asks for (`own_compared.Unasked`), in the same way."""
    return [Row(label, words) for label, words in found.rows(
        shown(file), f" ({ctx.command('doctor', '--json')} lists them)")]


def model_words(model: Any) -> str:
    return f"{model.name} at {host_of(model.base_url)}"


def host_of(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    return parts.netloc or url


# ---------------------------------------------------------------------------
# files
# ---------------------------------------------------------------------------


def arm_folder(spec: Any) -> str:
    """An arm's folder-safe name (`depth:d1` to `depth-d1`), as a run folder names an arm's; the
    arm is a spec or its id."""
    from poisson_tasks.knobs import arm_id

    name = spec if isinstance(spec, str) else arm_id(spec)
    return str(name).replace("/", "-").replace(":", "-").replace("@", "-")


def shown(path: str | os.PathLike[str]) -> str:
    """A path as the user reads it: relative to the current folder when it is under it."""
    target = Path(path)
    try:
        return str(target.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(target)


def refuse_overwrite(paths: Sequence[Path], force: bool, ctx: Context, *argv: str) -> None:
    """A verb that writes files refuses to overwrite one without `--force` (`docs/cli-look.md`,
    rule 12)."""
    if force:
        return
    typed = list(ctx.typed) if ctx.typed else list(argv)
    for path in paths:
        if path.exists():
            raise Refusal(
                f"{shown(path)} is already there; pass --force to write it again",
                [ctx.command(*typed, "--force")],
            )


# ---------------------------------------------------------------------------
# arms typed on the command line
# ---------------------------------------------------------------------------


def arm_from_typed(typed: str, **fixed: Any) -> Any:
    """The arm a typed id names, for `arms.arm_from_id` with `fixed` as its other fields.  A text
    that is not an arm id is a `Usage` error in the library's own words (they carry the nearest arm
    and the knobs); a well-formed id deeper than the generator goes is a `Usage` error too, in one
    line that says how deep it goes, where it used to end as an unexpected failure."""
    from poisson_tasks import knobs

    try:
        spec = arms.arm_from_id(typed, **fixed)
    except ValueError as refused:
        raise Usage(str(refused)) from None
    if spec.knob == "depth":
        levels = knobs.levels("depth")
        if not 1 <= spec.level <= max(levels):
            close = difflib.get_close_matches(typed, [f"depth:d{level}" for level in levels], n=1)
            hint = f"; did you mean {close[0]}?" if close else ""
            raise Usage(f"{typed!r} is not an arm the generator builds: depth goes from 1 to "
                        f"{max(levels)} steps{hint}")
    return spec


def refuse_seed_outside_plan(seed: int, seeds: Sequence[int]) -> None:
    """`--seed S` names a task by its seed, and the task has its place in the plan: a seed the plan
    does not hold is refused in one line that says what the plan holds (its seeds when there are ten
    or fewer, else how many) and that `--task N` picks one by its place."""
    if seed in seeds:
        return
    count = len(seeds)
    if count <= 10:
        held = f"{_format.plural(count, 'seed')}: {_format.words(list(seeds))}"
    else:
        held = _format.plural(count, "seed")
    raise Refusal(f"--seed {seed} is not a seed of this plan, which has {held}; --task N picks "
                  f"one by its place, 1 to {count}")
