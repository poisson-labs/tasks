"""`poisson-tasks test --agent CMD`: the user's agent run on every task, judged by code, held to a
bar, and reported for a CI to read.

What the command must do, each test naming the rule it holds (TY4.1 to TY4.15):

- **TY4.1** With the example agent every attempt is `passed`, the gate is met, exit 0.  The only
  sockets the command opens to listen are on 127.0.0.1, and nothing it does reaches another
  machine.
- **TY4.2** With the example agent's `--wrong NAME`, each attempt carries that wrong answer's
  outcome and the exit is 4, for every wrong answer but arguments that are not an object.
- **TY4.3** The agent is started in the current folder with the user's environment and five
  variables (the server's address, the request, the system text, the task's name and the path of
  its opening messages); the request is on its standard input, which is then closed.  The
  environment is never written down.
- **TY4.4** An agent past `--timeout` is ended with its child processes and is `wall_timeout`: an
  error in the counts, not a failure.  One that ignores the request to stop is killed five
  seconds later.
- **TY4.5** If each of the first N attempts in plan order (N the smaller of five and the number of
  attempts) exits non-zero having made no call, the run stops, exit 3, with the report written;
  with `--jobs`, no attempt past the first N starts until one of them ends another way.
- **TY4.6** `report.json` has exactly its keys; two runs of a fixed agent write the same report
  but for `seconds`, and the same JUnit but for `time`, in different folders; JUnit's counts are
  the report's.  The run folder holds the tasks, the opening messages and each attempt's
  transcript and standard error.
- **TY4.7** The gate: passed attempts over all attempts is at least `--require`, computed on the
  decimal as typed; `pass_k` is reported, not gated on.
- **TY4.8** `--dry-run` prints the plan, starts no agent and writes nothing; without it, and off a
  terminal, `test` starts and asks nothing; `--yes` is not an option.
- **TY4.9** Ctrl-C ends the agent and its children, keeps the finished attempts, writes the report
  and exits 130.
- **TY4.10** `--json` prints one document on every exit but 2, which prints nothing, with the
  words `plan`, `ok`, `failed`, `refused` and `stopped`.  Without it, the plan, the verdict, a
  row per arm and the `next:` command follow the shared look.
- **TY4.11** The task counts (`tests`, `failures`, `flaky`, `errors`) follow their table over
  swept mixes of passes, failures and errors, and the JUnit file agrees with them: no `<failure>`
  or `<error>` when the gate is met.
- **TY4.12** Each bound and pairing of the options exits as stated; a command that is not found is
  refused before any folder is made.
- **TY4.13** Output that is not UTF-8, on either stream, does not stop the run.
- **TY4.14** A `history` task's messages file is the session's opening messages, and the plan and
  the report carry a note that an agent which does not read it ran a plain task.
- **TY4.15** `python -m poisson_tasks.agent_example --help` exits 0 and states its defaults;
  without the two variables it exits 2 with one line.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import World, next_commands, strict_json, tree, world
from tests.ty_support import call, named_for
from tests.ty_test_support import (
    COUNT_KEYS,
    DOCUMENT_KEYS,
    EPISODE_KEYS,
    ERRORS,
    GATE_KEYS,
    HASH_KEYS,
    LABEL,
    MARK,
    PROG,
    REFUSAL_KEYS,
    REPORT_KEYS,
    REPORT_SCHEMA,
    RUNS,
    SCHEMA,
    SET_KEYS,
    SET_NAME,
    TRANSCRIPT,
    URL,
    WORDS,
    Planned,
    Script,
    Running,
    broken,
    example,
    expected,
    folder,
    gone,
    junit_counts,
    junit_of,
    junit_without_time,
    kill_all,
    labels_by_task,
    messages_of,
    passes,
    plan,
    reference,
    report_of,
    run_folders,
    run_test,
    sleeps,
    the_run,
    wait_for,
    without,
    wrong,
)

__all__ = ["world"]

CONTROLS = ("wrong_state", "turn_limit", "collateral_mutation", "malformed_call_clause_3",
            "malformed_call_clause_4")
"""Every wrong answer acme's tasks ship with but `malformed_call_clause_2`, whose arguments are not
an object: an MCP client refuses to send those, so they are judged through the session only."""


def _counted(found: dict[str, Any]) -> dict[str, Any]:
    """The gate as `expected` gives it, its fractions as the numbers a report holds."""
    return {"met": found["met"], "passed": found["passed"], "total": found["total"],
            "share_passed": float(found["share_passed"]), "pass_k": float(found["pass_k"])}


def _gate_of(report: dict[str, Any]) -> dict[str, Any]:
    gate = dict(report["gate"])
    for key in ("share_passed", "pass_k"):
        gate[key] = float(gate[key])
    return gate


def _by_place(report: dict[str, Any], tasks: list[Planned]) -> dict[str, list[str]]:
    found = labels_by_task(report)
    return {planned.name: found[(planned.arm, planned.place)] for planned in tasks}


def _verify(world: World, monkeypatch: pytest.MonkeyPatch, run: Path,
            episode: dict[str, Any]) -> tuple[int, str]:
    """`verify` on an attempt's transcript, as the `next:` line would run it."""
    argv = ["verify", "--tasks", str(run / "tasks" / f"{_safe(episode['arm'])}.jsonl"),
            "--task", str(episode["task"]), "--transcript", str(run / episode["transcript"]),
            "--json"]
    ran = call(argv, monkeypatch)
    return ran.code, str(strict_json(ran.out)["verdict"])


def _safe(arm: str) -> str:
    return re.sub(r"[:/@]", "-", arm)


def _verdict(done: Any) -> tuple[str, str]:
    """The first line on standard output that is a verdict line after the plan: its word and
    sentence."""
    for line in done.out_lines:
        match = re.match(r"^(ok|failed|stopped)  (\S.*)$", line)
        if match:
            return match.group(1), match.group(2)
    raise AssertionError(f"no verdict line\n{done}")


# ---------------------------------------------------------------------------
# TY4.1: the example agent passes every task
# ---------------------------------------------------------------------------


def test_ty4_1_with_the_example_agent_every_attempt_passes_and_the_gate_is_met(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder(world)
    tasks = plan(world)
    done = run_test(["--agent", example(), "--jobs", "2", "--junit", "results.xml"], world)
    assert done.code == 0, done
    assert _verdict(done)[0] == "ok", done
    run = the_run(world)
    assert run.name == f"{SET_NAME}-1", run
    report = report_of(run)
    assert _by_place(report, tasks) == {planned.name: ["passed"] for planned in tasks}, report
    assert report["gate"]["met"] is True and report["stopped"] is None, report
    assert report["counts"] == {"tests": len(tasks), "failures": 0, "flaky": 0, "errors": 0}
    assert junit_counts(junit_of(world.work / "results.xml")) == report["counts"]
    for episode in report["episodes"]:
        assert _verify(world, monkeypatch, run, episode) == (0, "passed"), episode


def test_ty4_1_test_listens_only_on_127_0_0_1_and_reaches_nothing_off_the_machine(
    world: World,
) -> None:
    folder(world, per_arm=1)
    script = Script(world)
    for planned in plan(world):
        script.on(planned, passes(planned.bundle))
    done = run_test(["--agent", script.command()], world)
    assert done.code == 0, done
    binds = [event for event in done.events if event[0] == "bind"]
    internet = [event for event in binds if event[1] in ("AF_INET", "AF_INET6")]
    assert internet, done.events
    assert all(event[2][0] == "127.0.0.1" for event in internet), internet
    for event in done.events:
        if event[0] == "getaddrinfo":
            assert event[1] in ("127.0.0.1", "localhost", "None"), event
        if event[0] == "connect" and event[1] in ("AF_INET", "AF_INET6"):
            assert event[2][0] in ("127.0.0.1", "::1"), event
    urls = [start["env"]["POISSON_TASKS_MCP_URL"] for start in script.starts()]
    assert len(urls) == 2 and all(URL.match(url) for url in urls), urls


# ---------------------------------------------------------------------------
# TY4.2: each wrong answer earns its outcome
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("control", CONTROLS)
def test_ty4_2_with_wrong_each_attempt_carries_that_outcome_and_the_exit_is_4(
    control: str, world: World
) -> None:
    folder(world, per_arm=2)
    done = run_test(["--agent", example("--wrong", control), "--arm", "depth:d1"], world)
    assert done.code == 4, done
    assert _verdict(done)[0] == "failed", done
    report = report_of(the_run(world))
    assert [episode["label"] for episode in report["episodes"]] == [named_for(control)] * 2, (
        report)
    assert report["gate"]["met"] is False, report


# ---------------------------------------------------------------------------
# TY4.3: what the agent is handed
# ---------------------------------------------------------------------------


def test_ty4_3_the_agent_gets_the_five_variables_and_the_request_on_closed_standard_input(
    world: World,
) -> None:
    folder(world, per_arm=2)
    tasks = plan(world)
    script = Script(world)
    for planned in tasks:
        script.on(planned, passes(planned.bundle))
    done = run_test(["--agent", script.command(), "--timeout", "120"], world)
    assert done.code == 0, done
    run = the_run(world)
    starts = {start["task"]: start for start in script.starts()}
    assert sorted(starts) == sorted(planned.name for planned in tasks), starts
    for planned in tasks:
        start = starts[planned.name]
        env = start["env"]
        assert URL.match(env["POISSON_TASKS_MCP_URL"]), env
        assert env["POISSON_TASKS_REQUEST"] == planned.bundle.request, env
        assert env["POISSON_TASKS_SYSTEM"] == planned.bundle.system_prompt, env
        assert env["POISSON_TASKS_TASK"] == planned.name, env
        messages = Path(env["POISSON_TASKS_MESSAGES"])
        if not messages.is_absolute():
            messages = Path(start["cwd"]) / messages
        assert messages.resolve() == (run / "episodes" / planned.folder / "messages.json").resolve()
        assert start["messages"] == messages_of(planned.bundle), planned.name
        assert env["TY_TEST_MARK"] == MARK, env
        assert Path(start["cwd"]).resolve() == world.work.resolve(), start["cwd"]
        assert bytes.fromhex(start["stdin_hex"]) == planned.bundle.request.encode("utf-8")
    assert [episode["label"] for episode in report_of(run)["episodes"]] == ["passed"] * len(tasks)


def test_ty4_3_the_agent_runs_in_a_process_group_of_its_own(world: World) -> None:
    folder(world, per_arm=1)
    script = Script(world)
    for planned in plan(world):
        script.on(planned, passes(planned.bundle))
    testing = Running(["--agent", script.command()], world)
    done = testing.wait()
    assert done.code == 0, done
    for start in script.starts():
        assert start["pgid"] == start["pid"], start
        assert start["pgid"] != testing.proc.pid, start


def test_ty4_3_the_environment_is_never_written_down(world: World) -> None:
    """The agent is started with the user's environment, which reaches it (the test above), and
    no file the run writes, nor either stream, holds a value of it."""
    folder(world, per_arm=1)
    script = Script(world)
    for planned in plan(world):
        script.on(planned, passes(planned.bundle))
    done = run_test(["--agent", script.command(), "--junit", "results.xml"], world)
    assert done.code == 0, done
    assert [start["env"]["TY_TEST_MARK"] for start in script.starts()] == [MARK, MARK]
    written = [path for path in the_run(world).rglob("*") if path.is_file()]
    written.append(world.work / "results.xml")
    holding = [str(path) for path in written if MARK.encode() in path.read_bytes()]
    assert holding == [], holding
    assert MARK not in done.out + done.err, done


# ---------------------------------------------------------------------------
# TY4.4: the timeout
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("stubborn", [False, True], ids=["stops", "ignores SIGTERM"])
def test_ty4_4_an_agent_past_the_timeout_is_ended_with_its_child_and_is_wall_timeout(
    stubborn: bool, world: World
) -> None:
    folder(world, per_arm=1)
    (task, *_) = plan(world, ["depth:d1"])
    script = Script(world).on(task, {"child": True, "child_ignores_term": stubborn,
                                     "ignore_term": stubborn, "sleep_before": 600,
                                     "reply": "Done."})
    try:
        done = run_test(["--agent", script.command(), "--arm", "depth:d1", "--timeout", "1"],
                        world)
        assert done.code == 4, done
        (start,) = script.starts()
        (child,) = script.children()
        assert gone(start["pid"]) and gone(child["child"]), (start, child)
        (episode,) = report_of(the_run(world))["episodes"]
        assert episode["label"] == "wall_timeout" and episode["exit_code"] is None, episode
        if stubborn:
            assert episode["seconds"] >= 5, episode
        assert episode["seconds"] < 60, episode
        assert report_of(the_run(world))["counts"] == {"tests": 1, "failures": 0, "flaky": 0,
                                                       "errors": 1}
    finally:
        kill_all([entry["pid"] for entry in script.starts()]
                 + [entry["child"] for entry in script.children()])


def test_ty4_4_a_timed_out_attempt_beside_a_failure_makes_the_task_a_failure(
    world: World,
) -> None:
    folder(world, per_arm=2)
    first, second = plan(world, ["depth:d1"])
    script = Script(world).letters(first, "TF").letters(second, "TP")
    done = run_test(["--agent", script.command(), "--arm", "depth:d1", "--attempts", "2",
                     "--timeout", "3", "--jobs", "4"], world)
    assert done.code == 4, done
    report = report_of(the_run(world))
    # two attempts at a task run at once, so which of them times out is the agent's race
    assert {name: sorted(found) for name, found in _by_place(report, [first, second]).items()} == {
        first.name: ["wall_timeout", "wrong_state"], second.name: ["passed", "wall_timeout"]}
    assert report["counts"] == {"tests": 2, "failures": 1, "flaky": 0, "errors": 1}, report


# ---------------------------------------------------------------------------
# TY4.5: a broken agent
# ---------------------------------------------------------------------------

BROKEN_RUNS = [  # tasks, attempts each, jobs: the attempts the run has
    pytest.param(1, 1, 1, id="1 attempt"),
    pytest.param(2, 2, 1, id="4 attempts"),
    pytest.param(5, 1, 1, id="5 attempts"),
    pytest.param(10, 2, 1, id="20 attempts"),
    pytest.param(10, 2, 4, id="20 attempts, --jobs 4"),
]


@pytest.mark.parametrize(("tasks", "attempts", "jobs"), BROKEN_RUNS)
def test_ty4_5_the_first_attempts_exiting_non_zero_with_no_call_stop_the_run(
    tasks: int, attempts: int, jobs: int, world: World
) -> None:
    folder(world, per_arm=tasks)
    script = Script(world)
    script.default = broken()
    done = run_test(["--agent", script.command(), "--arm", "depth:d1", "--attempts",
                     str(attempts), "--jobs", str(jobs), "--json"], world)
    first = min(5, tasks * attempts)
    assert done.code == 3, done
    document = done.document()
    assert (document["schema"], document["verdict"]) == (SCHEMA, "stopped"), document
    assert len(script.starts()) == first, script.starts()
    report = report_of(the_run(world))
    assert report["stopped"] == "broken_agent", report
    assert report["gate"]["met"] is None, report
    assert len(report["episodes"]) == first, report
    assert all(episode["calls"] == 0 and episode["exit_code"] == 1
               for episode in report["episodes"]), report


def test_ty4_5_a_fifth_attempt_that_makes_a_call_lets_the_run_go_on(world: World) -> None:
    folder(world, per_arm=6)
    tasks = plan(world, ["depth:d1"])
    script = Script(world)
    script.default = broken()
    script.on(tasks[4], {"calls": reference(tasks[4].bundle), "exit": 1})
    done = run_test(["--agent", script.command(), "--arm", "depth:d1"], world)
    assert done.code == 4, done
    report = report_of(the_run(world))
    assert report["stopped"] is None and len(report["episodes"]) == 6, report
    assert len(script.starts()) == 6


@pytest.mark.parametrize("how", ["exits 0", "times out"])
def test_ty4_5_an_attempt_that_exits_0_or_times_out_is_not_a_broken_agent(
    how: str, world: World
) -> None:
    folder(world, per_arm=2)
    first, second = plan(world, ["depth:d1"])
    script = Script(world)
    script.on(first, {} if how == "exits 0" else sleeps())
    script.on(second, broken())
    done = run_test(["--agent", script.command(), "--arm", "depth:d1", "--timeout", "1"], world)
    try:
        assert done.code == 4, done
        report = report_of(the_run(world))
        assert report["stopped"] is None and len(report["episodes"]) == 2, report
    finally:
        kill_all([entry["pid"] for entry in script.starts()])


def test_ty4_5_with_jobs_no_attempt_past_the_first_five_starts_until_one_ends_another_way(
    world: World,
) -> None:
    folder(world, per_arm=8)
    tasks = plan(world, ["depth:d1"])
    script = Script(world)
    for planned in tasks[:4]:
        script.on(planned, broken())
    script.on(tasks[4], {"sleep_before": 2, "calls": reference(tasks[4].bundle), "exit": 1})
    for planned in tasks[5:]:
        script.on(planned, passes(planned.bundle))
    done = run_test(["--agent", script.command(), "--arm", "depth:d1", "--jobs", "4"], world)
    assert done.code == 4, done
    report = report_of(the_run(world))
    assert report["stopped"] is None and len(report["episodes"]) == 8, report
    ended = {entry["task"]: entry["time"] for entry in script.ends()}
    started = {entry["task"]: entry["time"] for entry in script.starts()}
    fifth_ended = ended[tasks[4].name]
    for planned in tasks[5:]:
        assert started[planned.name] >= fifth_ended, (planned.name, started, fifth_ended)


# ---------------------------------------------------------------------------
# TY4.6: the report, JUnit and the run folder
# ---------------------------------------------------------------------------


def _mixed(world: World) -> tuple[Script, list[Planned]]:
    """Two arms of two tasks, two attempts each: passes, a failure, errors, a flaky task."""
    folder(world, per_arm=2)
    tasks = plan(world)
    script = Script(world)
    for planned, letters in zip(tasks, ["PP", "PF", "EE", "FE"], strict=True):
        script.letters(planned, letters)
    return script, tasks


def test_ty4_6_report_json_has_exactly_its_keys(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    script, tasks = _mixed(world)
    done = run_test(["--agent", script.command(), "--attempts", "2"], world)
    assert done.code == 4, done
    run = the_run(world)
    report = report_of(run)
    assert tuple(report) == REPORT_KEYS, list(report)
    assert report["schema"] == REPORT_SCHEMA
    import importlib.metadata

    assert report["package_version"] == importlib.metadata.version("poisson-tasks")
    assert tuple(report["set"]) == SET_KEYS and report["set"]["name"] == SET_NAME, report["set"]
    assert report["set"]["source_format"] == "openai", report["set"]
    assert tuple(report["generator_hashes"]) == HASH_KEYS, report["generator_hashes"]
    from poisson_tasks.own import generator

    assert report["generator_hashes"]["own_tools"] == generator.generator_hash()
    assert report["agent"] == script.command()
    assert (report["attempts"], report["timeout_seconds"], report["require"]) == (2, 300, 1)
    assert tuple(report["gate"]) == GATE_KEYS and tuple(report["counts"]) == COUNT_KEYS
    assert report["notes"] == [] and report["stopped"] is None
    assert len(report["episodes"]) == 8
    for episode in report["episodes"]:
        assert tuple(episode) == EPISODE_KEYS, list(episode)
        assert isinstance(episode["seconds"], (int, float)) and episode["seconds"] >= 0
        assert isinstance(episode["exit_code"], int), episode
        transcript = json.loads((run / episode["transcript"]).read_text(encoding="utf-8"))
        assert transcript["schema"] == TRANSCRIPT, transcript
        assert episode["calls"] == sum(len(turn["calls"]) for turn in transcript["turns"])
        assert episode["replied"] is (episode["label"] in ("passed", "wrong_state")), episode
        assert _verify(world, monkeypatch, run, episode)[1] == episode["label"], episode
    expected_order = [(planned.arm, planned.place, attempt) for planned in tasks
                      for attempt in (1, 2)]
    assert [(e["arm"], e["task"], e["attempt"]) for e in report["episodes"]] == expected_order
    text = (run / "report.json").read_text(encoding="utf-8")
    assert not re.search(r"\d{4}-\d\d-\d\d|\d\d:\d\d:\d\d", text), "a time of day in the report"


def test_ty4_6_two_runs_of_a_fixed_agent_write_the_same_report_and_junit(world: World) -> None:
    script, _ = _mixed(world)
    command = script.command()
    for name in ("a.xml", "b.xml"):
        script.again()
        done = run_test(["--agent", command, "--attempts", "2", "--junit", name], world)
        assert done.code == 4, done
    first, second = run_folders(world.work / RUNS)
    assert (first.name, second.name) == (f"{SET_NAME}-1", f"{SET_NAME}-2")
    assert without(report_of(first), "seconds") == without(report_of(second), "seconds")
    assert junit_without_time(world.work / "a.xml") == junit_without_time(world.work / "b.xml")
    assert junit_counts(junit_of(world.work / "a.xml")) == report_of(first)["counts"]


def test_ty4_6_the_run_folder_holds_the_tasks_the_messages_and_each_attempt(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder(world, per_arm=2)
    tasks = plan(world)
    script = Script(world)
    for planned in tasks:
        script.on(planned, {**passes(planned.bundle), "stderr_hex": b"said on stderr\n".hex()})
    (world.work / RUNS / f"{SET_NAME}-7").mkdir(parents=True)
    done = run_test(["--agent", script.command()], world)
    assert done.code == 0, done
    run = world.work / RUNS / f"{SET_NAME}-8"
    assert run.is_dir(), sorted(p.name for p in (world.work / RUNS).iterdir())
    elsewhere = world.tmp / "generated"
    elsewhere.mkdir()
    shutil.copy(world.work / "tools.json", elsewhere / "tools.json")
    shutil.copy(world.work / "tasks.toml", elsewhere / "tasks.toml")
    monkeypatch.chdir(elsewhere)
    assert call(["generate"], monkeypatch).code == 0
    monkeypatch.chdir(world.work)
    for arm in ("depth-d1", "depth-d2"):
        assert (run / "tasks" / f"{arm}.jsonl").read_bytes() == (
            elsewhere / "tasks" / f"{arm}.jsonl").read_bytes(), arm
    for planned in tasks:
        episode = run / "episodes" / planned.folder
        assert json.loads((episode / "messages.json").read_text(encoding="utf-8")) == (
            messages_of(planned.bundle))
        assert json.loads((episode / "1.json").read_text(encoding="utf-8"))["schema"] == (
            TRANSCRIPT)
        assert (episode / "1.stderr").read_bytes() == b"said on stderr\n"


def test_ty4_6_the_set_name_is_made_safe_for_a_folder_and_out_puts_the_runs_there(
    world: World,
) -> None:
    folder(world, per_arm=1)
    settings = world.work / "tasks.toml"
    text = settings.read_text(encoding="utf-8")
    settings.write_text(text.replace(f'name = "{SET_NAME}"', 'name = "acme support/v2+"'),
                        encoding="utf-8")
    script = Script(world)
    for planned in plan(world):
        script.on(planned, passes(planned.bundle))
    done = run_test(["--agent", script.command(), "--out", "elsewhere"], world)
    assert done.code == 0, done
    assert not (world.work / RUNS).exists()
    assert [path.name for path in run_folders(world.work / "elsewhere")] == ["acme-support-v2--1"]


def test_ty4_6_the_runs_go_beside_the_settings_file_and_junit_is_relative_to_the_folder(
    world: World,
) -> None:
    project = world.work / "project"
    project.mkdir()
    own_world = World(home=world.home, work=project, tmp=world.tmp)
    folder(own_world, per_arm=1)
    script = Script(world)
    for planned in plan(own_world):
        script.on(planned, passes(planned.bundle))
    done = run_test(["--agent", script.command(), "--config", "project/tasks.toml",
                     "--junit", "results.xml"], world)
    assert done.code == 0, done
    assert run_folders(project / RUNS) and not (world.work / RUNS).exists()
    assert (world.work / "results.xml").is_file() and not (project / "results.xml").exists()


# ---------------------------------------------------------------------------
# TY4.7: the gate
# ---------------------------------------------------------------------------

GATES = [  # passed, attempts, --require as typed
    pytest.param(9, 10, "0.9", id="9 of 10 at 0.9"),
    pytest.param(8, 10, "0.9", id="8 of 10 at 0.9"),
    pytest.param(7, 25, "0.28", id="7 of 25 at 0.28"),
    pytest.param(6, 25, "0.28", id="6 of 25 at 0.28"),
    pytest.param(10, 10, "1", id="10 of 10 at 1"),
    pytest.param(9, 10, "1", id="9 of 10 at 1"),
    pytest.param(0, 10, "0", id="0 of 10 at 0"),
    pytest.param(2, 3, "0.6666666666666666", id="2 of 3 at 0.6666666666666666"),
    pytest.param(2, 3, "0.66666666666666667", id="2 of 3 at 0.66666666666666667"),
    pytest.param(1, 3, "0.333", id="1 of 3 at 0.333"),
]


@pytest.mark.parametrize(("passed", "attempts", "require"), GATES)
def test_ty4_7_the_gate_is_passed_over_all_at_least_require_on_the_decimal_as_typed(
    passed: int, attempts: int, require: str, world: World
) -> None:
    folder(world, per_arm=1)
    (task,) = plan(world, ["depth:d1"])
    letters = "P" * passed + "F" * (attempts - passed)
    script = Script(world).letters(task, letters)
    done = run_test(["--agent", script.command(), "--arm", "depth:d1", "--attempts",
                     str(attempts), "--require", require, "--jobs", "4"], world)
    want = expected({task.name: [LABEL[letter] for letter in letters]}, require)
    assert done.code == (0 if want["met"] else 4), done
    report = report_of(the_run(world))
    assert sorted(episode["label"] for episode in report["episodes"]) == sorted(
        LABEL[letter] for letter in letters)
    assert _gate_of(report) == _counted(want), report["gate"]
    assert report["require"] == float(Decimal(require)), report["require"]
    assert report["counts"] == want["counts"], report["counts"]


def test_ty4_7_pass_k_is_the_share_of_tasks_whose_every_attempt_passed_and_is_not_gated(
    world: World,
) -> None:
    folder(world, per_arm=3)
    tasks = plan(world, ["depth:d1"])
    script = Script(world)
    for planned, letters in zip(tasks, ["PP", "PF", "FF"], strict=True):
        script.letters(planned, letters)
    done = run_test(["--agent", script.command(), "--arm", "depth:d1", "--attempts", "2",
                     "--require", "0.5"], world)
    assert done.code == 0, done
    gate = report_of(the_run(world))["gate"]
    assert (gate["met"], gate["passed"], gate["total"]) == (True, 3, 6), gate
    assert gate["share_passed"] == 0.5 and gate["pass_k"] == pytest.approx(1 / 3), gate


def test_ty4_7_the_cases_are_where_a_float_compare_goes_wrong() -> None:
    """A control of the gate cases, not of the command: the two `--require` values either side of
    two thirds read as one float, which is two thirds' own, so only the decimal as typed tells
    them apart; and 0.28 of 25 attempts, multiplied out in floats, is above the 7 that are
    exactly 0.28 of them."""
    assert float("0.6666666666666666") == float("0.66666666666666667") == 2 / 3
    assert Fraction(2, 3) >= Fraction(Decimal("0.6666666666666666"))
    assert Fraction(2, 3) < Fraction(Decimal("0.66666666666666667"))
    assert Fraction(7, 25) == Fraction(Decimal("0.28"))
    assert not 7 >= 0.28 * 25


# ---------------------------------------------------------------------------
# TY4.8: --dry-run, and no question
# ---------------------------------------------------------------------------


def test_ty4_8_dry_run_prints_the_plan_starts_no_agent_and_writes_nothing(world: World) -> None:
    folder(world)
    tasks = plan(world)
    script = Script(world)
    command = script.command()
    before = tree(world.work)
    done = run_test(["--agent", command, "--dry-run", "--junit", "results.xml"], world)
    assert done.code == 0, done
    assert script.starts() == [] and tree(world.work) == before
    assert done.out_lines[0].startswith(
        f"plan  {len(tasks)} attempts: {len(tasks)} tasks on {SET_NAME}"), done
    flat = " ".join(done.out.split())
    assert command in flat, done.out
    assert "300 s timeout" in flat and "1 at a time" in flat, done.out
    assert "(--require 1)" in flat, done.out
    assert not any(re.match(r"^(ok|failed|stopped)  ", line) for line in done.out_lines), done


def test_ty4_8_dry_run_json_prints_the_plan_document_with_gate_and_counts_null(
    world: World,
) -> None:
    folder(world)
    script = Script(world)
    done = run_test(["--agent", script.command(), "--dry-run", "--json", "--attempts", "3",
                     "--require", "0.9"], world)
    assert done.code == 0, done
    document = done.document()
    assert (document["schema"], document["verdict"]) == (SCHEMA, "plan"), document
    assert [key for key in document if key != "next"] == [
        key for key in DOCUMENT_KEYS if key != "next"], list(document)
    assert document["gate"] is None and document["counts"] is None, document
    assert (document["attempts"], document["require"]) == (3, 0.9), document
    assert document["agent"] == script.command()
    assert script.starts() == [] and not (world.work / RUNS).exists()


def test_ty4_8_off_a_terminal_test_starts_and_asks_nothing(world: World) -> None:
    folder(world, per_arm=1)
    script = Script(world)
    for planned in plan(world):
        script.on(planned, passes(planned.bundle))
    done = run_test(["--agent", script.command()], world)
    assert done.code == 0, done
    assert len(script.starts()) == 2, script.starts()
    assert "?" not in done.err and "--yes" not in done.err + done.out, done


def test_ty4_8_yes_is_not_an_option(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    folder(world)
    ran = call(["test", "--agent", "true", "--yes"], monkeypatch, check=False)
    wrong_line(ran, "--yes")
    help_text = call(["test", "--help"], monkeypatch).out
    assert "--yes" not in help_text, help_text


# ---------------------------------------------------------------------------
# TY4.9: Ctrl-C
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("form", ["text", "json"])
def test_ty4_9_ctrl_c_ends_the_agent_and_its_children_keeps_the_finished_and_exits_130(
    form: str, world: World
) -> None:
    folder(world, per_arm=3)
    first, second, third = plan(world, ["depth:d1"])
    script = Script(world).on(first, passes(first.bundle))
    script.on(second, {"child": True, "sleep_before": 600, "reply": "Done."})
    argv = ["--agent", script.command(), "--arm", "depth:d1", *(["--json"] if form == "json"
                                                                 else [])]
    testing = Running(argv, world)
    try:
        wait_for(lambda: len(script.children()) == 1, "the second attempt's child",
                 testing=testing)
        testing.signal("SIGINT")
        done = testing.wait()
        assert done.code == 130, done
        (start,) = [entry for entry in script.starts() if entry["task"] == second.name]
        assert gone(start["pid"]) and gone(script.children()[0]["child"]), script.entries()
        if form == "json":
            document = done.document()
            assert (document["schema"], document["verdict"]) == (SCHEMA, "stopped"), document
        else:
            assert _verdict(done)[0] == "stopped", done
        report = report_of(the_run(world))
        assert report["stopped"] == "interrupted" and report["gate"]["met"] is None, report
        assert [(e["task"], e["label"]) for e in report["episodes"]] == [(1, "passed")], report
        assert report["counts"] == {"tests": 1, "failures": 0, "flaky": 0, "errors": 0}
        assert [e for e in script.starts() if e["task"] == third.name] == []
    finally:
        kill_all([entry["pid"] for entry in script.starts()]
                 + [entry["child"] for entry in script.children()])
        if testing.proc.poll() is None:
            testing.proc.kill()


# ---------------------------------------------------------------------------
# TY4.10: one document under --json, and the text lines
# ---------------------------------------------------------------------------


def _document_holds(document: dict[str, Any], run: Path | None, world: World) -> None:
    assert document["schema"] == SCHEMA and document["verdict"] in WORDS, document
    assert [key for key in document if key != "next"] == [
        key for key in DOCUMENT_KEYS if key != "next"], list(document)
    if run is not None:
        report = report_of(run)
        for key in ("set", "agent", "attempts", "require", "gate", "counts"):
            assert document[key] == report[key], (key, document[key], report[key])
        assert (world.work / document["report"]).resolve() == (run / "report.json").resolve()


@pytest.mark.parametrize("ending", ["ok", "failed", "broken"])
def test_ty4_10_json_prints_one_document_on_a_finished_or_stopped_run(
    ending: str, world: World
) -> None:
    folder(world, per_arm=1)
    tasks = plan(world)
    script = Script(world)
    for planned in tasks:
        script.letters(planned, {"ok": "P", "failed": "F", "broken": "X"}[ending])
    done = run_test(["--agent", script.command(), "--json", "--junit", "results.xml"], world)
    assert done.code == {"ok": 0, "failed": 4, "broken": 3}[ending], done
    document = done.document()
    assert document["verdict"] == {"ok": "ok", "failed": "failed", "broken": "stopped"}[ending]
    _document_holds(document, the_run(world), world)
    if ending != "broken":
        assert document["junit"] == "results.xml", document


@pytest.mark.parametrize("why", ["no [own]", "command not found", "junit there"])
def test_ty4_10_json_prints_only_the_refused_document_on_a_refusal(
    why: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    agent = "true"
    if why == "no [own]":
        from tests.fd5_support import write_config

        write_config(world.work / "tasks.toml", ["--tasks-per-level", "1"])
    else:
        folder(world)
    if why == "command not found":
        agent = "a-command-that-is-not-on-any-path --flag"
    argv = ["test", "--agent", agent, "--json"]
    if why == "junit there":
        (world.work / "results.xml").write_text("<testsuites/>\n", encoding="utf-8")
        argv += ["--junit", "results.xml"]
    ran = call(argv, monkeypatch, check=False)
    assert ran.code == 1, ran
    document = strict_json(ran.out)
    assert (document["schema"], document["verdict"]) == (SCHEMA, "refused"), document
    assert [key for key in document if key in REFUSAL_KEYS] == list(document), list(document)
    assert list(document)[:3] == ["schema", "verdict", "sentence"], list(document)
    assert not (world.work / RUNS).exists()


@pytest.mark.parametrize("argv", [["--agent", ""], ["--attempts", "0"], ["--yes"]],
                         ids=["blank agent", "no attempts", "--yes"])
def test_ty4_10_json_prints_nothing_on_a_wrong_command_line(
    argv: list[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder(world)
    full = ["test", *(["--agent", "true"] if argv[0] != "--agent" else []), *argv, "--json"]
    ran = call(full, monkeypatch, check=False)
    wrong_line(ran, argv[0])


def test_ty4_10_the_text_has_the_plan_the_verdict_a_row_per_arm_and_the_next_command(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder(world, per_arm=3)
    tasks = plan(world)
    script = Script(world)
    letters = {tasks[0].name: "T", tasks[1].name: "F", tasks[4].name: "E"}
    for planned in tasks:
        script.letters(planned, letters.get(planned.name, "P"))
    done = run_test(["--agent", script.command(), "--timeout", "3", "--jobs", "3"], world)
    assert done.code == 4, done
    run = the_run(world)
    assert done.out_lines[0].startswith(f"plan  6 attempts: 6 tasks on {SET_NAME}"), done
    rows = {line.split()[0]: line for line in done.out_lines if line.startswith("  ")}
    for row in ("agent", "gate", "tools", "spend", "report"):
        assert row in rows, (row, done.out)
    assert "never called" in rows["tools"] and "no model" in rows["spend"], done.out
    word, sentence = _verdict(done)
    assert word == "failed" and sentence.startswith("3 of 6 attempts passed"), sentence
    assert "1 of 3 passed" in rows["depth:d1"] and "2 of 3 passed" in rows["depth:d2"], rows
    assert "task 1 wall_timeout" in rows["depth:d1"] and "task 2 wrong_state" in rows["depth:d1"]
    assert "task 2 verifier_error" in rows["depth:d2"], rows
    assert "3 of 6 tasks passed every attempt" in rows["every"], rows
    assert (world.work / rows["report"].split()[-1]).resolve() == (run / "report.json").resolve()
    (following,) = next_commands(done.out)
    second = tasks[1]
    assert following == (
        f"{PROG} verify --tasks {RUNS}/{SET_NAME}-1/tasks/depth-d1.jsonl --task 2 "
        f"--transcript {RUNS}/{SET_NAME}-1/episodes/{second.folder}/1.json"), following
    ran = call(following.split()[1:] + ["--json"], monkeypatch)
    assert (ran.code, strict_json(ran.out)["verdict"]) == (4, "wrong_state"), ran


def test_ty4_10_next_never_names_a_timed_out_attempt(world: World) -> None:
    folder(world, per_arm=1)
    (task,) = plan(world, ["depth:d1"])
    script = Script(world).letters(task, "T")
    done = run_test(["--agent", script.command(), "--arm", "depth:d1", "--timeout", "1"], world)
    assert done.code == 4, done
    assert [command for command in next_commands(done.out) if " verify " in command] == [], done


def test_ty4_10_progress_goes_to_standard_error_and_stdout_is_the_plan_and_the_result(
    world: World,
) -> None:
    folder(world, per_arm=1)
    script = Script(world)
    for planned in plan(world):
        script.on(planned, passes(planned.bundle))
    done = run_test(["--agent", script.command(), "--json"], world)
    assert done.code == 0, done
    strict_json(done.out)
    assert "Traceback" not in done.err, done


# ---------------------------------------------------------------------------
# TY4.11: the task counts, and JUnit
# ---------------------------------------------------------------------------

MIXES = [  # each task's attempts by letter (P passes, F fails, E errs, T times out), --require
    pytest.param(["PP", "PF", "FF", "EE", "PE", "EF"], "1", id="every kind, gate not met"),
    pytest.param(["PP", "PF", "FF", "EE", "PE", "EF"], "0", id="every kind, gate met"),
    pytest.param(["PP", "PF", "PE", "PP", "EP", "FP"], "0.5", id="flaky, gate met"),
    pytest.param(["TF", "TP", "PP"], "1", id="timeouts, gate not met"),
    pytest.param(["PP", "PP", "PP"], "1", id="every attempt passes"),
]


def _junit_cases(root: Any) -> dict[str, Any]:
    cases: dict[str, Any] = {}
    for suite in root.iter("testsuite"):
        for case in suite.iter("testcase"):
            cases[f"{suite.get('name')}|{case.get('name')}"] = case
    return cases


@pytest.mark.parametrize(("mix", "require"), MIXES)
def test_ty4_11_the_counts_follow_their_table_and_junit_agrees(
    mix: list[str], require: str, world: World
) -> None:
    from poisson_tasks import outcomes

    folder(world, per_arm=3)
    tasks = plan(world)[: len(mix)]
    arms = list(dict.fromkeys(planned.arm for planned in tasks))
    script = Script(world)
    for planned, letters in zip(tasks, mix, strict=True):
        script.letters(planned, letters)
    timeout = "3" if any("T" in letters for letters in mix) else "120"
    done = run_test(["--agent", script.command(), "--attempts", "2", "--require", require,
                     "--timeout", timeout, "--jobs", "6", "--junit", "results.xml",
                     *[w for arm in arms for w in ("--arm", arm)]], world)
    labels = {planned.name: [LABEL[letter] for letter in letters]
              for planned, letters in zip(tasks, mix, strict=True)}
    want = expected(labels, require)
    assert done.code == (0 if want["met"] else 4), done
    report = report_of(the_run(world))
    assert {name: sorted(found) for name, found in _by_place(report, tasks).items()} == {
        name: sorted(found) for name, found in labels.items()}
    assert report["counts"] == want["counts"], (report["counts"], want["counts"])
    root = junit_of(world.work / "results.xml")
    assert junit_counts(root) == report["counts"]
    suites = list(root.iter("testsuite"))
    assert [suite.get("name") for suite in suites] == arms, [s.get("name") for s in suites]
    cases = list(root.iter("testcase"))
    assert len(cases) == len(tasks)
    for planned, case in zip(tasks, cases, strict=True):
        assert f"task {planned.place}" in str(case.get("name")), case.get("name")
        not_passed = [label for label in labels[planned.name] if label != "passed"]
        failures, errors = case.findall("failure"), case.findall("error")
        flaky = case.findall("flakyFailure")
        if want["met"]:
            assert (len(failures), len(errors)) == (0, 0), planned.name
            assert sorted(str(f.get("type")) for f in flaky) == sorted(not_passed), planned.name
        elif not not_passed:
            assert (failures, errors, flaky) == ([], [], []), planned.name
        else:
            assert flaky == [], planned.name
            all_errors = all(label in ERRORS for label in not_passed)
            (element,) = errors if all_errors else failures
            assert (failures if all_errors else errors) == [], planned.name
            assert element.get("type") in not_passed, element.attrib
            message = str(element.get("message"))
            for label in not_passed:
                assert label in message and outcomes.describe(label) in message, message


# ---------------------------------------------------------------------------
# TY4.12: bounds, pairings and refusals
# ---------------------------------------------------------------------------

WRONG_LINES = [
    pytest.param([], "--agent", id="no --agent"),
    pytest.param(["--agent", ""], "--agent", id="blank --agent"),
    pytest.param(["--agent", "   "], "--agent", id="spaces for --agent"),
    pytest.param(["--agent", "python 'my agent.py"], "--agent", id="an open quote"),
    pytest.param(["--agent", "true", "--attempts", "0"], "--attempts", id="--attempts 0"),
    pytest.param(["--agent", "true", "--attempts", "-1"], "--attempts", id="--attempts -1"),
    pytest.param(["--agent", "true", "--attempts", "two"], "--attempts", id="--attempts two"),
    pytest.param(["--agent", "true", "--require", "-0.1"], "--require", id="--require -0.1"),
    pytest.param(["--agent", "true", "--require", "1.1"], "--require", id="--require 1.1"),
    pytest.param(["--agent", "true", "--require", "most"], "--require", id="--require most"),
    pytest.param(["--agent", "true", "--require", "nan"], "--require", id="--require nan"),
    pytest.param(["--agent", "true", "--timeout", "0"], "--timeout", id="--timeout 0"),
    pytest.param(["--agent", "true", "--timeout", "-5"], "--timeout", id="--timeout -5"),
    pytest.param(["--agent", "true", "--jobs", "0"], "--jobs", id="--jobs 0"),
    pytest.param(["--agent", "true", "--tasks-per-level", "2", "--seeds", "404,55"], "--seeds",
                 id="--tasks-per-level with --seeds"),
    pytest.param(["--agent", "true", "--tasks", "tasks/depth-d1.jsonl"], "--tasks", id="--tasks"),
]


def wrong_line(ran: Any, option: str) -> None:
    """Hold `ran` to `test`'s own exit 2: nothing on standard output, one `error:` line, and that
    line names `option`, the one at fault (not that `test` is no command)."""
    lines = [line for line in ran.err_lines if line.startswith("error: ")]
    assert ran.code == 2 and ran.out == "", ran
    assert len(lines) == 1 and "is not a command" not in lines[0], ran
    assert option in lines[0], (option, str(ran))


@pytest.mark.parametrize(("argv", "option"), WRONG_LINES)
def test_ty4_12_each_wrong_command_line_exits_2_and_starts_nothing(
    argv: list[str], option: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder(world)
    before = tree(world.work)
    ran = call(["test", *argv], monkeypatch, check=False)
    wrong_line(ran, option)
    assert tree(world.work) == before


ACCEPTED = [
    pytest.param(["--attempts", "1"], id="--attempts 1"),
    pytest.param(["--require", "0"], id="--require 0"),
    pytest.param(["--require", "1"], id="--require 1"),
    pytest.param(["--require", "0.95"], id="--require 0.95"),
    pytest.param(["--timeout", "0.5"], id="--timeout 0.5"),
    pytest.param(["--jobs", "1"], id="--jobs 1"),
    pytest.param(["--tasks-per-level", "2"], id="--tasks-per-level 2"),
    pytest.param(["--seeds", "404,55"], id="--seeds 404,55"),
    pytest.param(["--arm", "depth:d2", "--arm", "depth:d1"], id="--arm twice"),
]


@pytest.mark.parametrize("argv", ACCEPTED)
def test_ty4_12_each_bound_is_taken(
    argv: list[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder(world)
    ran = call(["test", "--agent", "true", "--dry-run", *argv], monkeypatch)
    assert ran.code == 0, ran


def test_ty4_12_arm_seeds_and_tasks_per_level_choose_the_tasks(world: World) -> None:
    from poisson_tasks import calibration

    folder(world)
    script = Script(world)
    script.default = wrong()
    done = run_test(["--agent", script.command(), "--arm", "depth:d2", "--seeds", "404,55",
                     "--require", "0"], world)
    assert done.code == 0, done
    report = report_of(the_run(world))
    assert [(e["arm"], e["task"], e["seed"]) for e in report["episodes"]] == [
        ("depth:d2", 1, 404), ("depth:d2", 2, 55)], report["episodes"]
    shutil.rmtree(world.work / RUNS)
    done = run_test(["--agent", script.command(), "--tasks-per-level", "1", "--require", "0"],
                    world)
    assert done.code == 0, done
    seeds = calibration.seed_list()
    assert [(e["arm"], e["seed"]) for e in report_of(the_run(world))["episodes"]] == [
        ("depth:d1", seeds[0]), ("depth:d2", seeds[0])]


def test_ty4_12_jobs_runs_that_many_attempts_at_once_and_no_more(world: World) -> None:
    folder(world, per_arm=3)
    script = Script(world)
    script.default = {"sleep_before": 1.5, "reply": "Done."}
    done = run_test(["--agent", script.command(), "--arm", "depth:d1", "--jobs", "2",
                     "--require", "0"], world)
    assert done.code == 0, done
    spans = {e["task"]: [e["time"], 0.0] for e in script.starts()}
    for entry in script.ends():
        spans[entry["task"]][1] = entry["time"]
    most = max(sum(1 for a, b in spans.values() if a <= at < b) for at, _ in spans.values())
    assert most == 2, spans


def test_ty4_12_a_command_that_is_not_found_is_refused_and_leaves_no_folder(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder(world)
    before = tree(world.work)
    ran = call(["test", "--agent", "a-command-that-is-not-on-any-path --flag"], monkeypatch,
               check=False)
    assert ran.code == 1 and ran.out == "", ran
    (line,) = [line for line in ran.err_lines if line.startswith("error: ")]
    assert "a-command-that-is-not-on-any-path" in line, line
    assert tree(world.work) == before


def test_ty4_12_a_folder_without_own_tools_is_refused_in_one_line(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.fd5_support import write_config

    write_config(world.work / "tasks.toml", ["--tasks-per-level", "1"])
    ran = call(["test", "--agent", "true"], monkeypatch, check=False)
    assert ran.code == 1 and ran.out == "", ran
    (line,) = [line for line in ran.err_lines if line.startswith("error: ")]
    assert "own" in line and "tools" in line, line
    assert not (world.work / RUNS).exists()


def test_ty4_12_an_existing_junit_file_is_refused_without_force_and_written_with_it(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder(world, per_arm=1)
    (world.work / "results.xml").write_text("<testsuites/>\n", encoding="utf-8")
    script = Script(world)
    for planned in plan(world):
        script.on(planned, passes(planned.bundle))
    ran = call(["test", "--agent", script.command(), "--junit", "results.xml"], monkeypatch,
               check=False)
    assert ran.code == 1 and ran.out == "", ran
    assert any("--force" in command for command in next_commands(ran.err)), ran
    assert script.starts() == [] and not (world.work / RUNS).exists()
    done = run_test(["--agent", script.command(), "--junit", "results.xml", "--force"], world)
    assert done.code == 0, done
    assert junit_counts(junit_of(world.work / "results.xml"))["tests"] == 2


@pytest.mark.parametrize("where", ["no folder for the junit file", "out is a file"])
def test_ty4_12_a_file_in_the_way_is_refused_before_any_attempt(
    where: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder(world, per_arm=1)
    script = Script(world)
    argv = ["test", "--agent", script.command()]
    if where == "out is a file":
        (world.work / "runs-file").write_text("", encoding="utf-8")
        argv += ["--out", "runs-file"]
    else:
        argv += ["--junit", "missing/results.xml"]
    ran = call(argv, monkeypatch, check=False)
    assert ran.code == 1 and ran.out == "", ran
    assert script.starts() == [] and not (world.work / RUNS).exists(), ran


def test_ty4_12_windows_is_refused_as_run_refuses_it(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    import platform

    folder(world)
    monkeypatch.setattr("sys.platform", "win32")
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    ran = call(["test", "--agent", "true"], monkeypatch, check=False)
    assert ran.code == 1 and ran.out == "", ran
    assert "Windows" in ran.err or "macOS or Linux" in ran.err, ran


# ---------------------------------------------------------------------------
# TY4.13: bytes that are not UTF-8
# ---------------------------------------------------------------------------


def test_ty4_13_output_that_is_not_utf_8_on_either_stream_does_not_stop_the_run(
    world: World,
) -> None:
    folder(world, per_arm=1)
    (task,) = plan(world, ["depth:d1"])
    junk = b"\xff\xfe not utf-8 \x80\xc3("
    script = Script(world).on(task, {**passes(task.bundle), "stdout_hex": junk.hex(),
                                     "stderr_hex": junk.hex()})
    done = run_test(["--agent", script.command(), "--arm", "depth:d1"], world)
    assert done.code == 0, done
    run = the_run(world)
    (episode,) = report_of(run)["episodes"]
    assert episode["label"] == "passed" and episode["replied"] is True, episode
    transcript = json.loads((run / episode["transcript"]).read_text(encoding="utf-8"))
    reply = transcript["turns"][-1]["content"]
    assert reply == (junk + b"Done.").decode("utf-8", "replace").strip(), reply
    assert (run / "episodes" / task.folder / "1.stderr").is_file()


# ---------------------------------------------------------------------------
# TY4.14: history tasks
# ---------------------------------------------------------------------------


def test_ty4_14_a_history_tasks_messages_file_is_its_opening_and_the_note_is_carried(
    world: World,
) -> None:
    folder(world, knob="history", per_arm=1)
    tasks = plan(world, ["history:t300"])
    script = Script(world)
    for planned in tasks:
        script.on(planned, passes(planned.bundle))
    done = run_test(["--agent", script.command(), "--arm", "history:t300"], world)
    assert done.code == 0, done
    (start,) = script.starts()
    assert start["messages"] == messages_of(tasks[0].bundle)
    assert len(start["messages"]) > 1, start["messages"]
    notes = report_of(the_run(world))["notes"]
    assert len(notes) == 1 and "POISSON_TASKS_MESSAGES" in notes[0], notes
    assert " ".join(notes[0].split()) in " ".join(done.out.split()), done.out


@pytest.mark.parametrize("arm", ["history:t0", "depth:d1"])
def test_ty4_14_a_plain_task_carries_no_note(arm: str, world: World) -> None:
    folder(world, knob=arm.split(":")[0], per_arm=1)
    script = Script(world)
    for planned in plan(world, [arm]):
        script.on(planned, passes(planned.bundle))
    done = run_test(["--agent", script.command(), "--arm", arm], world)
    assert done.code == 0, done
    assert report_of(the_run(world))["notes"] == []
    assert "POISSON_TASKS_MESSAGES" not in done.out, done.out


# ---------------------------------------------------------------------------
# TY4.15: the example agent's own command line
# ---------------------------------------------------------------------------


def test_ty4_15_the_example_agents_help_exits_0_and_states_its_defaults(tmp_path: Path) -> None:
    done = subprocess.run([sys.executable, "-m", "poisson_tasks.agent_example", "--help"],
                          cwd=tmp_path, capture_output=True, text=True, timeout=120, check=False)
    assert (done.returncode, done.stderr) == (0, ""), done.stderr
    flat = " ".join(done.stdout.split())
    for option in ("--config", "--wrong"):
        found = re.search(rf"{option}\b.*?\(default: [^)]*\)", flat)
        assert found is not None, (option, done.stdout)
    assert "tasks.toml" in flat, done.stdout
    assert not any(tmp_path.iterdir())


@pytest.mark.parametrize("missing", ["both", "POISSON_TASKS_MCP_URL", "POISSON_TASKS_TASK"])
def test_ty4_15_without_the_two_variables_the_example_agent_exits_2_with_one_line(
    missing: str, world: World
) -> None:
    from tests.fd5_support import base_env

    folder(world, per_arm=1)
    env = base_env(world)
    given = {"POISSON_TASKS_MCP_URL": "http://127.0.0.1:9/mcp",
             "POISSON_TASKS_TASK": f"depth:d1 task 1 (seed {plan(world)[0].bundle.seed})"}
    for name, value in given.items():
        env.pop(name, None)
        if missing not in ("both", name):
            env[name] = value
    done = subprocess.run([sys.executable, "-m", "poisson_tasks.agent_example"],
                          cwd=world.work, env=env, capture_output=True, text=True, timeout=120,
                          check=False)
    assert done.returncode == 2, (done.stdout, done.stderr)
    assert done.stdout == "" and len(done.stderr.splitlines()) == 1, done.stderr


def test_ty4_15_the_example_agent_plays_the_task_test_names_not_the_settings_plan(
    world: World,
) -> None:
    from poisson_tasks import calibration

    folder(world, per_arm=1)
    seed = calibration.seed_list()[3]
    assert seed not in {planned.bundle.seed for planned in plan(world)}
    done = run_test(["--agent", example(), "--seeds", str(seed)], world)
    assert done.code == 0, done
    assert [e["label"] for e in report_of(the_run(world))["episodes"]] == ["passed", "passed"]


def test_ty4_15_the_example_agent_reads_the_settings_file_it_is_given(world: World) -> None:
    project = world.work / "project"
    project.mkdir()
    folder(World(home=world.home, work=project, tmp=world.tmp), per_arm=1)
    command = example("--config", "project/tasks.toml")
    done = run_test(["--agent", command, "--config", "project/tasks.toml"], world)
    assert done.code == 0, done
    labels = [e["label"] for e in report_of(the_run(world, project / RUNS))["episodes"]]
    assert labels == ["passed", "passed"], labels
