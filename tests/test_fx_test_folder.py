"""What `test`'s run folder holds while an agent runs, and what it holds after.

`tasks/<arm>.jsonl` holds each task as `generate` writes it, its reference calls included.  The
files are written once the last attempt has ended.

- **TF.1** while an agent runs, the folder holds each task's opening messages, the transcript and
  standard error of each attempt that has ended, and the running attempts' standard error, and
  nothing else: no task file and no report.  The agent here lists and reads the whole folder before
  it does anything and again after its reply.  The messages are the ones the agent is handed, and a
  transcript is the agent's own calls and its reply: nothing in it says how the attempt was judged,
  for one that passed and for one that did not.  With `--jobs` too.
- **TF.2** the finished folder holds the tasks as `generate` writes them, byte for byte, the
  messages, the transcripts, the standard error files and the report, and nothing else.
- **TF.3** every ending that writes a report writes the tasks: finished, Ctrl-C, an agent whose
  command does not run, and an unexpected failure.  `verify` gives each finished attempt the outcome
  the report has, and the `verify` line `test` prints runs.
- **TF.4** a run killed outright leaves no task file.
- **TF.5** a `tasks` folder made in the meantime is written over.  Where the tasks cannot be
  written, the report still is, and the command ends as on any unexpected failure, exit 3.
- **TF.6** `docs/commands.md` says when the files are written, and with whose rights the command
  runs.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import World, error_lines, next_commands, world
from tests.ty_support import call
from tests.ty_test_support import (
    PROG,
    REPO,
    RUNS,
    Done,
    Planned,
    Running,
    Script,
    broken,
    folder,
    gone,
    kill_all,
    messages_of,
    passes,
    plan,
    reference,
    report_of,
    run_test,
    safe_arm,
    the_run,
    wait_for,
    wrong,
)

__all__ = ["world"]

AGENT = Path(__file__).with_name("fx_folder_agent.py")


class Reader:
    """The agent that reads the folder: its command, and what it saw."""

    def __init__(self, world: World, script: Script) -> None:
        self.script = script
        self.seen = script.home / "seen.jsonl"

    def command(self, how: str = "", only: Planned | None = None) -> str:
        self.script.command()  # writes the script's file
        more = [how, only.name] if only is not None else []
        return shlex.join([sys.executable, str(AGENT), str(self.seen), str(self.script.path),
                           *more])

    def looks(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.seen.read_text(encoding="utf-8").splitlines()]


def transcript(calls: list[list[Any]], reply: str) -> dict[str, Any]:
    """An attempt's transcript: its calls, then its reply."""
    return {"schema": "poisson-tasks.transcript/1",
            "turns": [*({"content": "", "calls": [one], "finish_reason": "tool_calls"}
                        for one in calls),
                      {"content": reply, "calls": [], "finish_reason": "stop"}],
            "turn_limit_hit": False}


def generated(world: World, monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    """The files `generate` writes for the plan, by name."""
    out = world.tmp / "generated"
    monkeypatch.chdir(world.work)
    assert call(["generate", "--out", str(out)], monkeypatch).code == 0
    return {path.name: path.read_bytes() for path in out.iterdir()}


def tasks_of(run: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in (run / "tasks").iterdir()}


# ---------------------------------------------------------------------------
# TF.1 and TF.2: what the folder holds
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("knob", ["depth", "landed", "history"])
def test_tf_1_while_an_agent_runs_the_folder_holds_no_task_and_no_verdict(
    knob: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One attempt at a time, two at each task: the first passes and the second does not."""
    folder(world, knob=knob, per_arm=2)
    planned = plan(world)
    script = Script(world)
    for task in planned:
        script.on(task, passes(task.bundle), wrong())
    reader = Reader(world, script)
    done = run_test(["--agent", reader.command(), "--attempts", "2"], world)
    assert done.code == 4, done
    report = report_of(the_run(world))
    assert {(e["attempt"], e["label"]) for e in report["episodes"]} == {
        (1, "passed"), (2, "wrong_state")}, report["episodes"]
    held: dict[str, Any] = {f"episodes/{task.folder}/messages.json": messages_of(task.bundle)
                            for task in planned}
    looks = iter(reader.looks())
    for task in planned:
        for attempt, calls in ((1, reference(task.bundle)), (2, [])):
            held[f"episodes/{task.folder}/{attempt}.stderr"] = ""
            for when in ("start", "end"):
                look = next(looks)
                assert (look["task"], look["when"]) == (task.name, when)
                now = {name: json.loads(text) if name.endswith(".json") else text
                       for name, text in look["files"].items()}
                assert sorted(now) == sorted(held), (task.name, attempt, when)
                assert now == held, (task.name, attempt, when)
            held[f"episodes/{task.folder}/{attempt}.json"] = transcript(calls, "Done.")
    assert next(looks, None) is None
    # TF.2
    run = the_run(world)
    tasks = generated(world, monkeypatch)
    assert tasks_of(run) == tasks
    assert sorted(str(path.relative_to(run)) for path in run.rglob("*") if path.is_file()) == (
        sorted([*held, *(f"tasks/{name}" for name in tasks), "report.json"]))


def test_tf_1_with_jobs_no_attempt_sees_a_task_or_the_report(world: World) -> None:
    folder(world, per_arm=3)
    planned = plan(world)
    script = Script(world)
    for task in planned:
        script.on(task, {**passes(task.bundle), "sleep_after": 0.2})
    reader = Reader(world, script)
    junit = world.work / "results.xml"
    done = run_test(["--agent", reader.command(), "--jobs", "3", "--junit", junit.name], world)
    assert done.code == 0 and junit.is_file(), done
    looks = reader.looks()
    assert len(looks) == 2 * len(planned)
    allowed = re.compile(r"episodes/[^/]+/(messages\.json|1\.json|1\.stderr)")
    for look in looks:
        assert [name for name in look["files"] if not allowed.fullmatch(name)] == [], look["task"]


# ---------------------------------------------------------------------------
# TF.3: every ending
# ---------------------------------------------------------------------------


def _finished(world: World, reader: Reader, planned: list[Planned]) -> Done:
    for task in planned:
        reader.script.on(task, passes(task.bundle))
    reader.script.on(planned[1], wrong())
    return run_test(["--agent", reader.command()], world)


def _interrupted(world: World, reader: Reader, planned: list[Planned]) -> Done:
    script = reader.script.on(planned[0], wrong())
    script.on(planned[1], {"sleep_before": 600, "reply": "Done."})
    testing = Running(["--agent", reader.command()], world)
    try:
        wait_for(lambda: len(script.starts()) == 2, "the second attempt", testing=testing)
        testing.signal("SIGINT")
        return testing.wait()
    finally:
        kill_all([entry["pid"] for entry in script.starts()])
        if testing.proc.poll() is None:
            testing.proc.kill()


def _broken(world: World, reader: Reader, planned: list[Planned]) -> Done:
    reader.script.default = broken()
    return run_test(["--agent", reader.command()], world)


def _failure(world: World, reader: Reader, planned: list[Planned]) -> Done:
    reader.script.on(planned[0], wrong())
    reader.script.default = wrong()
    return run_test(["--agent", reader.command("lose-my-folder", planned[1])], world)


ENDINGS = {
    "finished": (_finished, 4, None),
    "interrupted": (_interrupted, 130, "interrupted"),
    "broken agent": (_broken, 3, "broken_agent"),
    "unexpected failure": (_failure, 3, "failure"),
}


@pytest.mark.parametrize("ending", list(ENDINGS))
def test_tf_3_every_ending_writes_the_tasks_and_verify_reads_them(
    ending: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder(world, per_arm=3)
    planned = plan(world)
    how, code, stopped = ENDINGS[ending]
    reader = Reader(world, Script(world))
    done = how(world, reader, planned)
    assert done.code == code, done
    run = the_run(world)
    report = report_of(run)
    assert report["stopped"] == stopped, report
    assert tasks_of(run) == generated(world, monkeypatch)
    assert report["episodes"], report
    for episode in report["episodes"]:
        ran = call(["verify", "--tasks", str(run / "tasks" / f"{safe_arm(episode['arm'])}.jsonl"),
                    "--task", str(episode["task"]), "--transcript",
                    str(run / episode["transcript"])], monkeypatch, check=False)
        assert ran.code == (0 if episode["label"] == "passed" else 4), (episode, str(ran))
        assert ran.out.startswith(f"{episode['label']}  "), (episode, str(ran))
    printed = next_commands(done.out)
    assert len(printed) == (1 if ending in ("finished", "interrupted") else 0), done
    for line in printed:
        argv = shlex.split(line)
        assert argv[:2] == [PROG, "verify"], line
        ran = call(argv[1:], monkeypatch, check=False)
        assert (ran.code, ran.out.split("  ")[0]) == (4, "wrong_state"), ran


def test_tf_4_a_run_killed_outright_leaves_no_task_file(world: World) -> None:
    folder(world, per_arm=2)
    first, second, *_ = plan(world)
    script = Script(world).on(first, passes(first.bundle)).on(
        second, {"sleep_before": 600, "reply": "Done."})
    testing = Running(["--agent", script.command()], world)
    try:
        wait_for(lambda: len(script.starts()) == 2, "the second attempt", testing=testing)
        testing.signal("SIGKILL")
        testing.proc.wait(timeout=30)
    finally:
        kill_all([entry["pid"] for entry in script.starts()])
        if testing.proc.poll() is None:
            testing.proc.kill()
    assert all(gone(entry["pid"]) for entry in script.starts())
    run = the_run(world)
    assert (run / "episodes" / first.folder / "1.json").is_file()
    assert sorted(path.name for path in run.iterdir()) == ["episodes"]


# ---------------------------------------------------------------------------
# TF.5: something in the way
# ---------------------------------------------------------------------------


def test_tf_5_a_tasks_folder_made_in_the_meantime_is_written_over(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder(world, per_arm=1)
    planned = plan(world)
    script = Script(world)
    for task in planned:
        script.on(task, passes(task.bundle))
    done = run_test(["--agent", Reader(world, script).command("make-tasks-folder", planned[0])],
                    world)
    assert done.code == 0, done
    assert tasks_of(the_run(world)) == generated(world, monkeypatch)


def test_tf_5_where_the_tasks_cannot_be_written_the_report_still_is(world: World) -> None:
    folder(world, per_arm=1)
    planned = plan(world)
    script = Script(world)
    for task in planned:
        script.on(task, passes(task.bundle))
    done = run_test(["--agent", Reader(world, script).command("make-tasks-file", planned[0])],
                    world)
    assert done.code == 3, done
    assert len(error_lines(done)) == 1 and "FileExistsError" in done.err, done
    report = report_of(the_run(world))
    assert [episode["label"] for episode in report["episodes"]] == ["passed"] * len(planned)
    assert (world.work / RUNS).is_dir()


# ---------------------------------------------------------------------------
# TF.6: the docs
# ---------------------------------------------------------------------------


def test_tf_6_commands_md_says_when_the_tasks_are_written_and_whose_rights_the_command_has(
) -> None:
    page = (REPO / "docs" / "commands.md").read_text(encoding="utf-8")
    section = page[page.index("\n## test\n"):]
    section = section[:section.index("\n## ", 5)]
    (row,) = [line for line in section.splitlines() if line.startswith("| `tasks/<arm>.jsonl` |")]
    assert "reference calls" in row and "once the last attempt has ended" in row, row
    told = [part for part in re.split(r"\n\s*\n", section) if "your own rights" in part]
    assert len(told) == 1, told
    for words in ("on your machine", "not kept apart", "as the agent is honest",
                  "an environment of its own"):
        assert words in told[0], words
