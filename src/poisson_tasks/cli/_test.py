"""`test`: your own agent run on every task made from your own tools, judged by code, held to a
bar and reported for a CI to read.

**The tasks** are the settings file's plan on your own tools (its `[own]` table), with `--arm`,
`--seeds` and `--tasks-per-level` changing it for this run as they do for `generate`.  A plan
on the built-in tasks is refused.

**An attempt.**  For each attempt `test` serves the task's simulated tools over MCP on
127.0.0.1, from this process, and starts the agent's command in the current folder, without a
shell, with your environment and six variables more: `POISSON_TASKS_MCP_URL` (the server's
address), `POISSON_TASKS_REQUEST` (the request, also written to standard input, which is then
closed), `POISSON_TASKS_SYSTEM` (the task's system text), `POISSON_TASKS_TASK` (the task's name),
`POISSON_TASKS_MESSAGES` (the path of a JSON file with the task's opening messages) and
`POISSON_TASKS_CONFIG` (the full path of the settings file, for the example agent).  The reply is
what the agent prints on standard output, read as UTF-8 with any other byte replaced and the
space around it removed; exit 0 with a reply that is not empty ends the attempt with a reply, and
anything else does not.  Standard error goes to a file in the run folder.  The attempt is judged
as a run judges one, from the calls the server answered and the reply.

**Time and Ctrl-C.**  The command runs in a process group of its own.  Past `--timeout`, or on
Ctrl-C, the whole group is asked to stop (SIGTERM) and killed five seconds later if any of it is
left; an attempt past its time is `wall_timeout`.  On Ctrl-C the finished attempts are kept and
the report written for them, exit 130.

**A broken agent.**  When each of the first attempts in plan order (five, or all of them when
there are fewer) exits non-zero having made no tool call, the run stops with exit 3.  A command
that cannot be started counts as a shell counts it, 127 when it or its interpreter is not found and
126 when it cannot be run, with the reason in the attempt's standard error file.  With
`--jobs`, no attempt past those starts until one of them has ended another way, so the outcome
does not depend on which attempt ends first.

**What is written.**  `<out>/<set>-<n>/`, `<n>` one more than the highest there: each task's opening
messages before the first attempt, each attempt's transcript (the object `verify --transcript`
reads) and standard error as it ends, and once the last attempt has ended the tasks as `generate`
writes them, which hold each task's reference calls, and `report.json` (`agent_report.SCHEMA`);
with `--junit FILE`, a JUnit file too.  Every ending that writes a report writes the tasks: they
are what `verify` judges an attempt with.  The command is written into the report as it was given.
Nothing of the environment is written anywhere, or printed.

**What the agent did.**  When an attempt ends, its calls are stepped through the simulator again and
read by the rule a model's card uses (`own_figures`).  Under each arm's row the result says in plain
sentences how many attempts met the arm's fault, what they did next, and which changes went through
that the job did not ask for; the report and the JUnit file hold the same sentences.  It moves no
verdict, no count and no gate, and an attempt that cannot be read back is counted as such.

**What is not compared.**  An argument your tool file gives as plain text is not compared, and a
wrong value in it still passes.  Where the tasks that ran have one, the result's line counts them, a
row names them and says what makes them compared (`own_compared`), and the report, the `--json`
document and the JUnit file hold them.  It moves no verdict, no gate and no exit code.

**The run before.**  When Poisson Prove is installed and an earlier run beside this one holds the
same jobs, the last `next:` line is the `export --to prove` that compares the two.

`test` calls no model and no backend of yours, and it cannot see or cap what the agent spends,
so it asks nothing before it starts: it prints its plan and goes.  Progress goes to standard
error, one line an attempt.
"""

from __future__ import annotations

import concurrent.futures
import contextlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Container, Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

from poisson_tasks.cli import _format
from poisson_tasks.cli._common import (
    Context,
    arm_folder,
    is_windows,
    load_settings,
    need_tokenizer,
    not_compared_rows,
    settings_root,
    shown,
    split_key,
    split_of,
    split_words,
)
from poisson_tasks.cli._result import Bullets, Refusal, Result, Row, Usage
from poisson_tasks.folder import TEST_RUNS

SCHEMA = "poisson-tasks.test/1"
GRACE_SECONDS = 5.0
"""How long an agent's process group has to stop once it is asked to, before it is killed."""
BROKEN_AFTER = 5
"""How many first attempts, each exiting non-zero with no call made, stop the run."""
ARM_ROW_TASKS = 6
"""How many tasks that did not pass an arm's row names; the report lists every attempt."""
HISTORY_NOTE = (
    "the history tasks open with earlier tool calls already made, which are in the file "
    "POISSON_TASKS_MESSAGES names: an agent that does not read that file ran them as plain tasks"
)
VARIABLES = ("POISSON_TASKS_MCP_URL", "POISSON_TASKS_REQUEST", "POISSON_TASKS_SYSTEM",
             "POISSON_TASKS_TASK", "POISSON_TASKS_MESSAGES", "POISSON_TASKS_CONFIG")
"""What the agent is handed beside your environment, in this order: the server's address, the
request, the system text, the task's name, the opening messages' file and the settings file."""


def test(ctx: Context) -> Result:
    args = ctx.args
    try:
        command = shlex.split(args.agent)
    except ValueError:
        raise Usage(f"--agent has a quote that is never closed ({args.agent}); quote the "
                    "command as a shell would") from None
    if not command:
        raise Usage("--agent is blank; it takes the command that runs your agent, as "
                    "--agent 'python my_agent.py'")
    if args.tasks_per_level is not None and args.seeds is not None:
        raise Usage("--seeds and --tasks-per-level are two ways to choose the tasks; give one of "
                    "them")
    if is_windows():
        raise Refusal("test needs macOS or Linux: it starts your agent in a process group of "
                      "its own, which Windows does not have; generate, verify and export work "
                      "here")
    need_tokenizer(ctx, SCHEMA)
    settings = load_settings(ctx)
    tasks, refused = None, None
    if settings.own is None:
        refused = (f"{ctx.config_path} has no [own] table, so its tasks are the built-in ones; "
                   "test runs your agent on tasks made from your own tools")
    else:
        try:
            tasks = _Tasks(ctx, settings)
        except ValueError as cannot:
            # the generator's own line for an arm or a level it cannot make on these tools
            refused = str(cannot)
    if tasks is None:
        raise Refusal(str(refused))
    if shutil.which(command[0]) is None:
        raise Refusal(f"the agent's command, {command[0]}, is not found; --agent takes a program "
                      "on your PATH, or the path of one, and what it is given")
    out = Path(args.out) if args.out is not None else settings_root(ctx) / TEST_RUNS
    if out.exists() and not out.is_dir():
        raise Refusal(f"{shown(out)} is a file; --out names the folder the run folders go in")
    junit = None if args.junit is None else Path(args.junit)
    if junit is not None and (not junit.parent.is_dir() or junit.is_dir()):
        raise Refusal(f"{args.junit} is a folder; --junit names the file to write"
                      if junit.is_dir() else
                      f"there is no folder {junit.parent} for the JUnit file {args.junit}")
    if junit is not None and junit.exists() and not args.force:
        raise Refusal(f"{args.junit} is already there; --force writes over it",
                      [ctx.command(*ctx.typed, "--force")])
    running = _Run(ctx, tasks, command, out, junit)
    plan = running.plan()
    if args.dry_run:
        # a run names them at its end
        plan.rows.extend(not_compared_rows(ctx, tasks.uncompared(), tasks.file,
                                           " (--json lists them)"))
        return plan
    ctx.show(plan)
    return running.go()


# ---------------------------------------------------------------------------
# the tasks
# ---------------------------------------------------------------------------


class _Task:
    """One task of the plan as `test` numbers it: its arm, its place in the arm from 1, the
    task, and the messages an attempt at it opens with."""

    def __init__(self, arm: str, place: int, bundle: Any) -> None:
        from poisson_tasks.agent_session import ToolSession
        from poisson_tasks.cli._generate import task_name

        self.arm = arm
        self.place = place
        self.bundle = bundle
        self.name = task_name(arm, place, int(bundle.seed))
        self.folder = f"{arm_folder(arm)}-{place}"
        self.messages: list[dict[str, Any]] = ToolSession(bundle).messages


class _Tasks:
    """The plan `test` runs: the settings file's, as the flags change it, and its tasks in plan
    order (arm by arm, each arm's seeds in order).  A `ValueError` is the generator's refusal of
    an arm these tools do not reach."""

    def __init__(self, ctx: Context, settings: Any) -> None:
        from poisson_tasks import config, knobs
        from poisson_tasks.cli._generate import _own_plan_from_flags
        from poisson_tasks.runs import own_bundles

        plan = _own_plan_from_flags(ctx, settings)
        own = plan.own
        self.set: dict[str, Any] = {"name": own["name"], "source_format": own["source_format"],
                                    "file_digest": own["file_digest"]}
        self.tools = int(own["tools"])
        self.file = str(own["file"])
        self.max_calls = int(plan.max_model_calls)
        self.arms = [knobs.arm_id(spec) for spec in plan.arms]
        self.split = split_of(plan)
        self.tasks = [_Task(knobs.arm_id(spec), place, bundle) for spec in plan.arms
                      for place, bundle in enumerate(own_bundles(plan, spec, plan.seeds), 1)]
        self.toolset = config.plan_toolset(plan)

    def uncompared(self, asked: Container[tuple[str, int]] | None = None,
                   arm: str | None = None) -> Any:
        """The arguments no verdict compares (`own_compared.Uncompared`) on the plan's tasks, or on
        those `asked` holds by arm and place, or on one arm's of them."""
        from poisson_tasks import own_compared

        return own_compared.find(
            (task.bundle for task in self.tasks if arm in (None, task.arm)
             and (asked is None or (task.arm, task.place) in asked)), self.toolset)


# ---------------------------------------------------------------------------
# the agent's process
# ---------------------------------------------------------------------------


def _group_gone(process: subprocess.Popen[bytes]) -> bool:
    """Whether nothing of the process group `process` leads is left.  The leader is reaped here
    when it has ended, so a group that is gone stays gone: its id is not signalled again."""
    process.poll()
    try:
        os.killpg(process.pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        # only what is left of the leader, ended and not yet reaped by another thread
        return process.returncode is not None
    return False


def _signal_group(process: subprocess.Popen[bytes], signum: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signum)


def _end_groups(processes: list[subprocess.Popen[bytes]]) -> None:
    """Ask each process's whole group to stop, and kill what is left of any `GRACE_SECONDS`
    later."""
    left = [process for process in processes if not _group_gone(process)]
    for process in left:
        _signal_group(process, signal.SIGTERM)
    deadline = time.monotonic() + GRACE_SECONDS
    while left and time.monotonic() < deadline:
        time.sleep(0.05)
        left = [process for process in left if not _group_gone(process)]
    for process in left:
        _signal_group(process, signal.SIGKILL)
    for process in left:
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(timeout=GRACE_SECONDS)


@contextlib.contextmanager
def _no_second_interrupt() -> Iterator[None]:
    """Ctrl-C is ignored inside the block: the ending is under way, and the report is written
    whole.  Outside the main thread, where no handler can be set, nothing changes."""
    try:
        previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
    except ValueError:
        yield
        return
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, previous)


def _not_started(cannot: OSError, program: str, errors: Any) -> int:
    """An agent's command that could not be started, as a shell reports one: the reason in the
    attempt's standard error file, and 127 when the program or its interpreter is not found, 126
    when it cannot be run (no `#!` line, no permission)."""
    reason = cannot.strerror or type(cannot).__name__
    with contextlib.suppress(OSError, ValueError):
        errors.write(f"poisson-tasks: the agent's command {program} could not be started: "
                     f"{reason}\n".encode("utf-8", "replace"))
        errors.flush()
    return 127 if isinstance(cannot, FileNotFoundError) else 126


def _say(text: str) -> None:
    """One line of progress on standard error."""
    with contextlib.suppress(OSError, ValueError):
        sys.stderr.write(text + "\n")
        sys.stderr.flush()


def _seconds(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


# ---------------------------------------------------------------------------
# the run
# ---------------------------------------------------------------------------


class _Run:
    """One `test` run: the plan, the attempts and the report."""

    def __init__(self, ctx: Context, tasks: _Tasks, command: list[str], out: Path,
                 junit: Path | None) -> None:
        args = ctx.args
        self.ctx = ctx
        self.planned = tasks
        self.tasks = tasks.tasks
        self.command = command
        self.agent = str(args.agent)
        # no link is followed: a settings file finds its tool file beside itself, and the agent has
        # to look where this command does
        self.settings = str(Path(ctx.config_path).absolute())
        self.out = out
        self.junit = junit
        self.attempts = int(args.attempts)
        self.timeout = float(args.timeout)
        self.jobs = int(args.jobs)
        self.require = str(args.require)
        self.notes = [HISTORY_NOTE] if any(len(task.messages) > 1 for task in self.tasks) else []
        self.folder = out
        self.lock = threading.Lock()
        self.running: dict[int, subprocess.Popen[bytes]] = {}
        self.reads: dict[int, Any] = {}  # what each attempt did (`own_figures`), by its place
        self.unreached: dict[int, str] = {}  # why the example agent lost its server, by its place
        self.stopping = False

    # -- the plan --------------------------------------------------------------------------

    def gate_words(self) -> str:
        share = Decimal(self.require)
        if share == 1:
            return f"every attempt must pass (--require {self.require})"
        if share == 0:
            return f"no attempt has to pass (--require {self.require})"
        return f"at least {self.require} of the attempts must pass (--require {self.require})"

    def data(self, report: dict[str, Any] | None, junit: bool) -> dict[str, Any]:
        """What the `--json` document holds after `schema`, `verdict` and `sentence`.  `junit` is
        the file as it was named: on the plan, the one that would be written."""
        from poisson_tasks import agent_report

        return {**split_key(self.planned.split), "set": dict(self.planned.set),
                "agent": self.agent, "attempts": self.attempts,
                "require": agent_report.number(self.require),
                "gate": None if report is None else report["gate"],
                "counts": None if report is None else report["counts"],
                **(self.planned.uncompared().key() if report is None else
                   {key: report[key] for key in ("not_compared",) if key in report}),
                "report": None if report is None else shown(self.folder / "report.json"),
                "junit": self.ctx.args.junit if junit else None,
                "records": agent_report.RECORDS}

    def plan(self) -> Result:
        tasks = len(self.tasks)
        total = tasks * self.attempts
        sentence = (f"{_format.plural(total, 'attempt')}: {_format.plural(tasks, 'task')} on "
                    f"{self.planned.set['name']} ({_format.plural(self.planned.tools, 'tool')} "
                    f"from {shown(self.planned.file)}){split_words(self.planned.split)}, "
                    f"{_format.plural(self.attempts, 'attempt')} each")
        rows: list[Any] = [
            Row("agent", f"{self.agent} · {_seconds(self.timeout)} s timeout · {self.jobs} at a "
                         "time"),
            Row("gate", self.gate_words()),
            Row("tools", "simulated from your schemas, with synthetic records; your backend is "
                         "never called"),
            Row("spend", "Tasks calls no model; it cannot see or cap what your agent spends"),
        ]
        rows += [Row("note", note) for note in self.notes]
        return Result(schema=SCHEMA, verdict="plan", tone="neutral", sentence=sentence, rows=rows,
                      data=self.data(None, self.junit is not None))

    # -- the folder ------------------------------------------------------------------------

    def make_folder(self) -> None:
        """`<out>/<set>-<n>/`: the set's name with every character but letters, digits, `.`,
        `_` and `-` made `-`, and `<n>` one more than the highest there; `train-` stands before it
        for tasks to train on."""
        from poisson_tasks.arms import split_prefix

        safe = split_prefix(self.planned.split) + re.sub(
            r"[^A-Za-z0-9._-]", "-", str(self.planned.set["name"]))
        self.out.mkdir(parents=True, exist_ok=True)
        numbered = re.compile(re.escape(safe) + r"-(\d+)")
        while True:
            taken = [int(found.group(1)) for path in self.out.iterdir()
                     if (found := numbered.fullmatch(path.name))]
            folder = self.out / f"{safe}-{max(taken, default=0) + 1}"
            try:
                folder.mkdir()
            except FileExistsError:  # another run took the number between the look and now
                continue
            self.folder = folder
            return

    def write_messages(self) -> None:
        """Each task's opening messages, which an attempt at it is handed: all the run folder holds
        of a task while an agent runs."""
        for task in self.tasks:
            episode = self.folder / "episodes" / task.folder
            episode.mkdir(parents=True)
            (episode / "messages.json").write_text(
                json.dumps(task.messages, ensure_ascii=False) + "\n", encoding="utf-8")

    def write_tasks(self) -> None:
        """The tasks as `generate` writes them, with their reference calls: written once no agent
        is running."""
        from poisson_tasks import task_lines

        folder = self.folder / "tasks"
        folder.mkdir(exist_ok=True)
        for arm in self.planned.arms:
            lines = [task_lines._own_data_from_bundle(task.bundle).model_dump_json() + "\n"
                     for task in self.tasks if task.arm == arm]
            (folder / f"{arm_folder(arm)}.jsonl").write_text("".join(lines), encoding="utf-8")

    # -- one attempt -----------------------------------------------------------------------

    def attempt(self, at: int, task: _Task, number: int) -> tuple[Any, bool] | None:
        """Run attempt `number` at `task` and judge it: its episode, and whether it is what a
        broken agent does (a non-zero exit with no call made).  `None` when the run was stopped
        before the attempt ended: it is not a finished attempt, and nothing is kept of it but
        its standard error."""
        from poisson_tasks import agent_report, agent_server, own_figures
        from poisson_tasks.agent_session import ToolSession
        from poisson_tasks.replies import reply_of

        folder = self.folder / "episodes" / task.folder
        session = ToolSession(task.bundle, max_calls=self.planned.max_calls, task_name=task.name)
        request = str(task.bundle.request)
        output = b""
        exit_code: int | None = None
        with agent_server.serving(session, stopping=lambda: self.stopping) as url, \
                open(folder / f"{number}.stderr", "wb") as errors:
            handed = dict(zip(VARIABLES, (url, request, str(task.bundle.system_prompt), task.name,
                                          str((folder / "messages.json").resolve()),
                                          self.settings),
                              strict=True))
            with self.lock:
                if self.stopping:
                    return None
                started = time.monotonic()
                process: subprocess.Popen[bytes] | None = None
                try:
                    begun = subprocess.Popen(
                        self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                        stderr=errors, env={**os.environ, **handed}, start_new_session=True)
                except OSError as cannot:
                    exit_code = _not_started(cannot, self.command[0], errors)
                else:
                    process = self.running[at] = begun
            try:
                if process is not None:
                    try:
                        output, _ = process.communicate(request.encode("utf-8"),
                                                        timeout=self.timeout)
                        exit_code = process.returncode
                    except subprocess.TimeoutExpired:
                        # past its time, or stopped: the agent goes, with whatever it started
                        _end_groups([process])
                        for stream in (process.stdin, process.stdout):
                            if stream is not None:
                                with contextlib.suppress(OSError):
                                    stream.close()
            finally:
                with self.lock:
                    self.running.pop(at, None)
                    stopped = self.stopping
            seconds = round(time.monotonic() - started, 3)
        if stopped:
            return None
        if exit_code:
            self.read_unreached(at, folder / f"{number}.stderr", url)
        reply = reply_of(output.decode("utf-8", "replace").strip()) if exit_code == 0 else None
        if exit_code is None:
            label = strict = "wall_timeout"
            leaky = False
        else:
            verdict = session.finish(reply)
            label, strict, leaky = verdict.label, verdict.strict_label, bool(verdict.leaky_pass)
        document = session.transcript()
        calls = sum(len(turn["calls"]) for turn in document["turns"])
        (folder / f"{number}.json").write_text(json.dumps(document, ensure_ascii=False) + "\n",
                                               encoding="utf-8")
        cut_off = exit_code is None or bool(document["turn_limit_hit"])
        try:
            row = own_figures.read(
                task.bundle, [(name, arguments) for turn in document["turns"]
                              for name, arguments in turn["calls"]], cut_off=cut_off)
            did = own_figures.did(row)
        except Exception:  # what cannot be read back costs no attempt, and the report counts it
            row = own_figures.unread(task.arm, cut_off)
            did = own_figures.did(row)
        self.reads[at] = row
        episode = agent_report.Episode(
            arm=task.arm, task=task.place, seed=int(task.bundle.seed),
            task_id=str(task.bundle.task_id), attempt=number, label=label, strict_label=strict,
            leaky_pass=leaky, calls=calls, replied=reply is not None, exit_code=exit_code,
            seconds=seconds, transcript=f"episodes/{task.folder}/{number}.json", did=did)
        why = episode.why_unscored()
        _say(f"  {task.name}, attempt {number} of {self.attempts}: {label}"
             + ("" if why is None else f", {why}"))
        return episode, exit_code not in (None, 0) and calls == 0

    def read_unreached(self, at: int, errors: Path, url: str) -> None:
        """Keep why the attempt ended, when it is the example agent's and says that it could not
        reach the server at `url`, which is this process's own."""
        from poisson_tasks import agent_example

        with contextlib.suppress(OSError):
            why = agent_example.unreached(errors.read_text(encoding="utf-8", errors="replace"), url)
            if why is not None:
                self.unreached[at] = why

    def unreached_note(self, finished: dict[int, Any]) -> list[str]:
        """The sentence on the attempts that ended so, with the reason most of them gave."""
        why = [reason for at, reason in self.unreached.items() if at in finished]
        if not why:
            return []
        reason = max(why, key=why.count)
        more = "" if why.count(reason) == len(why) else f" in {why.count(reason)} of them"
        return [f"{len(why)} of {_format.plural(len(finished), 'attempt')} ended because the "
                f"example agent could not reach its server on this machine ({reason}{more}), so "
                "they say nothing of the tasks"]

    def habit_note(self, finished: dict[int, Any]) -> list[str]:
        """When no attempt passed and most of them ended `collateral_mutation` by a change on one
        and the same tool that no job asked for, as where a ticket is always written: the option
        that leaves the tool out of the judging."""
        from poisson_tasks import own_figures

        if any(episode.label == "passed" for episode in finished.values()):
            return []
        rows = [self.reads[at] for at, episode in finished.items()
                if episode.label == "collateral_mutation"]
        found = own_figures.one_more_change(rows)
        if found is None or 2 * found[1] <= len(finished):
            return []
        tool, count = found
        return [f"{count} of {_format.plural(len(finished), 'attempt')} ended collateral_mutation "
                f"with a {tool} call the job did not ask for; if your agent always makes that "
                f"call, init with --own-read {tool} leaves it out of the judging"]

    def stop_agents(self) -> None:
        """No attempt starts from here on, and every agent running is ended with its group."""
        with self.lock:
            self.stopping = True
            processes = list(self.running.values())
        _end_groups(processes)

    # -- every attempt ---------------------------------------------------------------------

    def go(self) -> Result:
        self.make_folder()
        finished: dict[int, Any] = {}
        try:
            self.write_messages()
            stopped = self.run_attempts(finished)
        except KeyboardInterrupt:
            stopped = "interrupted"
        except BaseException:
            # an unexpected failure: what finished is kept and reported, and the failure goes on
            # to the one line the command prints for it
            with _no_second_interrupt(), contextlib.suppress(Exception):
                self.stop_agents()
                self.write_ending(finished, "failure")
            raise
        with _no_second_interrupt():
            return self.result(finished, stopped)

    def run_attempts(self, finished: dict[int, Any]) -> str | None:
        """Run the attempts in plan order, `--jobs` at once, into `finished` by their place in
        that order; why the run stopped early (`"broken_agent"`, `"interrupted"`), or `None`."""
        order = [(task, number) for task in self.tasks
                 for number in range(1, self.attempts + 1)]
        first = min(BROKEN_AFTER, len(order))
        cleared = False  # one of the first attempts ended some way a broken agent's does not
        following = 0
        pending: dict[concurrent.futures.Future[Any], int] = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.jobs) as pool:
            try:
                while True:
                    while (following < len(order) and len(pending) < self.jobs
                           and (following < first or cleared)):
                        task, number = order[following]
                        pending[pool.submit(self.attempt, following, task, number)] = following
                        following += 1
                    if not pending:
                        return None if cleared else "broken_agent"
                    done, _ = concurrent.futures.wait(
                        pending, timeout=0.2, return_when=concurrent.futures.FIRST_COMPLETED)
                    for future in done:
                        at = pending.pop(future)
                        episode, broken = future.result()
                        finished[at] = episode
                        if at < first and not broken:
                            cleared = True
            except BaseException as stop:
                # Before the pool waits for its threads: each is waiting on an agent.
                with _no_second_interrupt():
                    self.stop_agents()
                    for future, at in pending.items():
                        with contextlib.suppress(Exception):
                            ended = future.result()
                            if ended is not None:
                                finished[at] = ended[0]
                if isinstance(stop, KeyboardInterrupt):
                    return "interrupted"
                raise

    # -- the end ---------------------------------------------------------------------------

    def write_ending(self, finished: dict[int, Any], stopped: str | None) -> dict[str, Any]:
        """Write the tasks and the report, once every attempt has ended; the report.  It is written
        also when the tasks cannot be, and that failure goes on."""
        try:
            self.write_tasks()
        finally:
            report = self.write_report(finished, stopped)
        return report

    def write_report(self, finished: dict[int, Any], stopped: str | None) -> dict[str, Any]:
        """Write `report.json` for the finished attempts, and the JUnit file when one was asked
        for; the report."""
        import importlib.metadata

        from poisson_tasks import agent_report, own_figures, tasks
        from poisson_tasks.arms import arm_from_id
        from poisson_tasks.own import generator

        built_in = tasks.generate(arm_from_id("depth:d1"), 404).generator_hash
        by_arm: dict[str, list[Any]] = {}
        for at in sorted(finished):
            by_arm.setdefault(finished[at].arm, []).append(self.reads[at])
        report = agent_report.report(
            package_version=importlib.metadata.version("poisson-tasks"), set_=self.planned.set,
            generator_hashes={"own_tools": generator.generator_hash(), "built_in": built_in},
            agent=self.agent, attempts=self.attempts, timeout_seconds=self.timeout,
            require=self.require, stopped=stopped,
            notes=[*self.notes, *self.unreached_note(finished)],
            what=[own_figures.entry(arm, by_arm[arm]) for arm in self.planned.arms
                  if arm in by_arm],
            episodes=[finished[at] for at in sorted(finished)], split=self.planned.split,
            not_compared=self.planned.uncompared(self.attempted(finished)).held())
        (self.folder / "report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8")
        if self.junit is not None:
            names = {(task.arm, task.place): task.name for task in self.tasks}
            attempted = self.attempted(finished)
            words = ". ".join(row.value for row in self.uncompared_rows(finished))
            each = {arm: self.planned.uncompared(attempted, arm).names(rest=" in the report")
                    for arm in by_arm}
            self.junit.write_text(agent_report.junit(report, names, not_compared=words,
                                                     not_compared_by_arm=each), encoding="utf-8")
        return report

    @staticmethod
    def attempted(finished: dict[int, Any]) -> set[tuple[str, int]]:
        """The tasks with a finished attempt, by arm and place."""
        return {(episode.arm, episode.task) for episode in finished.values()}

    def uncompared_rows(self, finished: dict[int, Any]) -> list[Row]:
        """The rows on the arguments no verdict of this run compared."""
        return not_compared_rows(self.ctx, self.planned.uncompared(self.attempted(finished)),
                                 self.planned.file, " in the report")

    def result(self, finished: dict[int, Any], stopped: str | None) -> Result:
        from poisson_tasks import agent_report, prove_export

        report = self.write_ending(finished, stopped)
        episodes = [finished[at] for at in sorted(finished)]
        by_task = agent_report.by_task(episodes)
        lines = {held["arm"]: held["lines"] for held in report["what_the_agent_did"]}
        rows: list[Any] = []
        for arm in self.planned.arms:
            mine = [episode for episode in episodes if episode.arm == arm]
            if not mine:
                continue
            passed = sum(1 for episode in mine if episode.label == "passed")
            missed = list(dict.fromkeys(f"task {episode.task} {episode.label}"
                                        for episode in mine if episode.label != "passed"))
            more = len(missed) - ARM_ROW_TASKS
            if more > 0:
                missed = [*missed[:ARM_ROW_TASKS], f"{more} more in the report"]
            rows.append(Row(arm, " · ".join([f"{passed} of {len(mine)} passed", *missed])))
            if lines[arm]:
                rows.append(Bullets("what the agent did", lines[arm]))
        every = sum(1 for found in by_task.values()
                    if all(episode.label == "passed" for episode in found))
        rows.append(Row("every time", f"{every} of {_format.plural(len(by_task), 'task')} passed "
                                      "every attempt"))
        rows += self.uncompared_rows(finished)
        rows += [Row("note", note) for note in self.unreached_note(finished)]
        rows += [Row("note", note) for note in self.habit_note(finished)]
        rows.append(Row("report", shown(self.folder / "report.json")))
        if self.junit is not None:
            rows.append(Row("junit", str(self.ctx.args.junit)))
        # the first attempt that did not pass and that verify can judge again: one past its
        # time has no verdict to give again
        following = next(
            ([self.ctx.command(
                "verify", "--tasks",
                f"{shown(self.folder)}/tasks/{arm_folder(episode.arm)}.jsonl",
                "--task", str(episode.task), "--transcript",
                f"{shown(self.folder)}/{episode.transcript}", settings=False)]
             for episode in episodes if episode.label not in ("passed", "wall_timeout")), [])
        data = self.data(report, self.junit is not None)
        kept = f"{_format.plural(len(episodes), 'finished attempt')} and the report"
        if stopped == "interrupted":
            return Result(schema=SCHEMA, verdict="stopped", tone="warn", rows=rows, data=data,
                          sentence=f"interrupted: {kept} were kept", next=following, exit=130)
        if stopped is not None:
            return Result(
                schema=SCHEMA, verdict="stopped", tone="warn", rows=rows, data=data, exit=3,
                sentence=f"the first {_format.plural(len(episodes), 'attempt')} each exited "
                         "non-zero having made no tool call, so the agent's command does not "
                         f"run as given; what each printed on standard error is in "
                         f"{shown(self.folder / 'episodes')}")
        gate = report["gate"]
        share = Decimal(self.require)
        needs = ("every one" if share == 1 else "none" if share == 0
                 else f"at least {self.require} of them")
        sentence = (f"{gate['passed']} of {_format.plural(gate['total'], 'attempt')} passed on "
                    f"{self.planned.set['name']}{split_words(self.planned.split)}"
                    f"{self.planned.uncompared(self.attempted(finished)).count_words()}; the gate "
                    f"needs {needs}")
        # also after a gate that was not met: a version that got worse is the one to compare
        earlier = prove_export.earlier_run(self.folder)
        if earlier is not None:
            following.append(self.ctx.command("export", "--to", "prove", str(earlier),
                                              str(self.folder), settings=False))
        if gate["met"]:
            return Result(schema=SCHEMA, verdict="ok", sentence=sentence, rows=rows, data=data,
                          next=following)
        return Result(schema=SCHEMA, verdict="failed", tone="bad", sentence=sentence, rows=rows,
                      data=data, next=following, exit=4)
