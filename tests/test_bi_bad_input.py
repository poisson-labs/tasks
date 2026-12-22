"""Input the commands refuse, rather than fail on: each is answered in one line with its exit
code, never as an unexpected failure (exit 3 and a traceback file).

- **BI1** a turn of Tasks' own turns whose `calls` is not a list (`null`, `{}`, `""`, `0`,
  `false`, a word, an object) is refused, in the list form and the object form; `verify
  --transcript` exits 1 on such a turn, where it read it as a turn with no call and could pass;
- **BI2** OpenAI chat messages whose `tool_calls` is not a list, or holds a call that is not an
  object with a `function` object whose `name` is text, are refused; `tool_calls` of `null` or
  `[]`, or none at all, still reads as a message with no call;
- **BI3** `verify --tasks` and `serve --tasks` refuse a file that is not UTF-8 as a file `generate`
  did not write, exit 1;
- **BI4** `verify --arm` and `serve --arm` on an arm the generator makes no built-in task for, in a
  folder with no settings file, refuse in the generator's own line, the one `generate` prints;
- **BI5** `serve --http --port` refuses a port it may not open with the system's reason, exit 1;
- **BI6** `test --agent` with a command that cannot be started (an executable file with no `#!`
  line, an interpreter that is not there) records each attempt as a shell would, exit 126 or 127,
  with the reason in its standard error file, and stops as for any command that does not run,
  exit 3;
- **BI7** the example agent refuses a wrong answer whose arguments are not a JSON object, which MCP
  cannot carry, in one line, exit 2, before it connects;
- **BI8** `init` refuses a generator version the package has left, exit 2, and writes nothing;
  `doctor` says a settings file that names one is not ready, as `generate` refuses it;
- **BI9** the notebook driver's `--wall-clock-hours` and `--timeout` take a finite number, not
  below zero.
"""

from __future__ import annotations

import errno
import json
import os
import subprocess
import sys
from typing import Any

import pytest

from tests.fd5_support import World, base_env, world
from tests.ty_support import call, own_folder, refused
from tests.ty_test_support import folder, plan, report_of, run_test, the_run

__all__ = ["world"]

NOT_A_LIST = [None, {}, "", 0, False, "calls", {"name": "x"}]
IDS = ["null", "empty-object", "empty-text", "zero", "false", "word", "object"]


def _built_in() -> Any:
    from poisson_tasks import calibration, tasks
    from poisson_tasks.arms import arm_from_id

    return tasks.generate(arm_from_id("depth:d1"), calibration.seed_list()[0])


def _reference_turns(bundle: Any) -> list[dict[str, Any]]:
    """The reference calls, one turn each, as Tasks' own turns."""
    return [{"content": "", "calls": [json.loads(json.dumps([name, arguments]))],
             "finish_reason": "tool_calls"} for name, arguments in bundle.reference_calls]


# ---------------------------------------------------------------------------
# BI1, BI2: the transcript forms
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("calls", NOT_A_LIST, ids=IDS)
def test_bi1_a_turn_whose_calls_is_not_a_list_is_refused_in_both_forms(calls: Any) -> None:
    from poisson_tasks import transcripts

    turns = [*_reference_turns(_built_in()),
             {"content": "Done.", "calls": calls, "finish_reason": "stop"}]
    for text in (json.dumps(turns),
                 json.dumps({"schema": transcripts.SCHEMA, "turns": turns,
                             "turn_limit_hit": False})):
        with pytest.raises(ValueError) as refusal:
            transcripts.read_transcript(text)
        assert "calls are not a list of [name, arguments] pairs" in str(refusal.value)
        assert "\n" not in str(refusal.value)


def test_bi1_a_turn_with_an_empty_list_of_calls_still_ends_with_the_reply() -> None:
    from poisson_tasks import transcripts

    turns = [*_reference_turns(_built_in()),
             {"content": "Done.", "calls": [], "finish_reason": "stop"}]
    read = transcripts.read_transcript(json.dumps(turns))
    assert read.ended_with_reply
    assert read.turns[-1].content == "Done."


@pytest.mark.parametrize("calls", [None, {}], ids=["null", "empty-object"])
def test_bi1_verify_refuses_such_a_transcript_where_it_passed_it(
    calls: Any, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    turns = [*_reference_turns(_built_in()),
             {"content": "Done.", "calls": calls, "finish_reason": "stop"}]
    (world.work / "t.json").write_text(json.dumps(turns), encoding="utf-8")
    good = [*turns[:-1], {"content": "Done.", "calls": [], "finish_reason": "stop"}]
    (world.work / "good.json").write_text(json.dumps(good), encoding="utf-8")
    ran = call(["verify", "--arm", "depth:d1", "--task", "1", "--transcript", "good.json"],
               monkeypatch)
    assert ran.code == 0, ran  # the control: the same attempt, well formed, passes
    ran = call(["verify", "--arm", "depth:d1", "--task", "1", "--transcript", "t.json"],
               monkeypatch)
    refused(ran, "calls are not a list of [name, arguments] pairs")


BAD_TOOL_CALLS = [1, "x", ["x"], [{"function": "x"}], [{"id": "a"}],
                  [{"id": "a", "function": {"name": 5, "arguments": "{}"}}],
                  [{"id": "a", "function": {"arguments": "{}"}}]]
BAD_IDS = ["number", "word", "list-of-word", "function-a-word", "no-function", "name-a-number",
           "no-name"]


@pytest.mark.parametrize("made", BAD_TOOL_CALLS, ids=BAD_IDS)
def test_bi2_tool_calls_that_are_not_openai_tool_calls_are_refused(made: Any) -> None:
    from poisson_tasks import transcripts

    messages = [{"role": "user", "content": "go"},
                {"role": "assistant", "content": None, "tool_calls": made},
                {"role": "assistant", "content": "Done."}]
    for as_written in (False, True):
        with pytest.raises(ValueError) as refusal:
            transcripts.read_transcript(json.dumps(messages), as_written=as_written)
        assert "tool_calls" in str(refusal.value)
        assert "\n" not in str(refusal.value)


@pytest.mark.parametrize("held", ["null", "empty", "absent"])
def test_bi2_a_message_with_no_tool_call_still_reads(held: str) -> None:
    from poisson_tasks import transcripts

    reply: dict[str, Any] = {"role": "assistant", "content": "Done."}
    if held != "absent":
        reply["tool_calls"] = None if held == "null" else []
    messages = [{"role": "user", "content": "go"},
                {"role": "assistant", "content": None, "tool_calls": [
                    {"id": "a", "type": "function",
                     "function": {"name": "lookup", "arguments": "{}"}}]},
                {"role": "tool", "tool_call_id": "a", "content": "ok"}, reply]
    read = transcripts.read_transcript(json.dumps(messages))
    assert read.ended_with_reply
    assert [turn.calls for turn in read.turns] == [(("lookup", {}),), ()]


# ---------------------------------------------------------------------------
# BI3, BI4, BI5: verify and serve
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("verb", ["verify", "serve"])
def test_bi3_a_tasks_file_that_is_not_utf8_is_refused(
    verb: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "x.jsonl").write_bytes(b"\xff\xfe{\x00}\x00\n")
    argv = (["verify", "--tasks", "x.jsonl", "--self-check"] if verb == "verify"
            else ["serve", "--tasks", "x.jsonl", "--task", "1", "--http"])
    refused(call(argv, monkeypatch), "x.jsonl is not a file generate wrote", "utf-8")


@pytest.mark.parametrize("verb", ["verify", "serve"])
@pytest.mark.parametrize("arm", ["landed:l1", "lagged:g1"])
def test_bi4_an_arm_with_no_built_in_task_is_refused_in_the_generators_line(
    verb: str, arm: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    generated = call(["generate", "--arm", arm, "--print"], monkeypatch)
    line = refused(generated)
    argv = (["verify", "--arm", arm, "--self-check"] if verb == "verify"
            else ["serve", "--arm", arm, "--task", "1", "--http"])
    assert refused(call(argv, monkeypatch)) == line
    assert sorted(path.name for path in world.work.iterdir()) == []


@pytest.mark.parametrize(("code", "words"), [(errno.EACCES, "Permission denied"),
                                             (errno.EADDRNOTAVAIL, "not available")])
def test_bi5_a_port_serve_may_not_open_is_refused_with_its_reason(
    code: int, words: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import agent_server

    own_folder(world.work)

    def refuse(port: int) -> Any:
        raise OSError(code, os.strerror(code))

    monkeypatch.setattr(agent_server, "bind", refuse)
    line = refused(call(["serve", "--arm", "depth:d2", "--task", "1", "--http", "--port", "80"],
                        monkeypatch), "port 80")
    assert os.strerror(code) in line
    assert "in use" not in line


# ---------------------------------------------------------------------------
# BI6: test --agent with a command that cannot be started
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("first_line", "exit_code", "reason"), [
    ("", 126, os.strerror(errno.ENOEXEC)),
    ("#!/no/such/interpreter-for-poisson-tasks\n", 127, os.strerror(errno.ENOENT)),
], ids=["no-shebang", "no-interpreter"])
def test_bi6_a_command_that_cannot_be_started_stops_the_run_as_a_broken_agent(
    first_line: str, exit_code: int, reason: str, world: World
) -> None:
    folder(world)
    agent = world.work / "agent.py"
    agent.write_text(first_line + 'print("Done.")\n', encoding="utf-8")
    agent.chmod(0o755)
    done = run_test(["--agent", "./agent.py"], world)
    assert done.code == 3, done
    assert "unexpected failure" not in done.err, done
    assert "does not run as given" in done.out, done
    run = the_run(world)
    report = report_of(run)
    assert report["stopped"] == "broken_agent", report
    episodes = report["episodes"]
    assert len(episodes) == min(5, len(plan(world))), episodes
    for episode in episodes:
        assert episode["exit_code"] == exit_code, episode
        assert episode["calls"] == 0 and not episode["replied"], episode
        errors = (run / episode["transcript"]).with_suffix(".stderr")
        assert reason in errors.read_text(encoding="utf-8"), errors
    assert not list(run.rglob("*.log")), list(run.rglob("*"))


# ---------------------------------------------------------------------------
# BI7: the example agent
# ---------------------------------------------------------------------------


def test_bi7_the_example_agent_refuses_a_wrong_answer_mcp_cannot_carry(world: World) -> None:
    folder(world)
    first = plan(world)[0]
    controls = first.bundle.negative_controls
    assert any(not isinstance(arguments, dict) for _, arguments in
               controls["malformed_call_clause_2"]), controls["malformed_call_clause_2"]
    env = base_env(world, {"POISSON_TASKS_MCP_URL": "http://127.0.0.1:9/mcp",
                           "POISSON_TASKS_TASK": first.name})
    done = subprocess.run(
        [sys.executable, "-m", "poisson_tasks.agent_example", "--wrong",
         "malformed_call_clause_2"], cwd=world.work, env=env, capture_output=True, text=True,
        timeout=120)
    assert done.returncode == 2, done
    assert done.stdout == "", done
    lines = done.stderr.splitlines()
    assert len(lines) == 1 and lines[0].startswith("error: "), done.stderr
    assert "malformed_call_clause_2" in lines[0] and "JSON object" in lines[0], lines
    for name in ("wrong_state", "collateral_mutation"):  # the control: others still go on
        assert all(isinstance(arguments, dict) for _, arguments in controls[name]), name


# ---------------------------------------------------------------------------
# BI8: init and doctor on a generator version the package has left
# ---------------------------------------------------------------------------

QUIET = ("--yes", "--no-fetch", "--no-check-key")


@pytest.mark.parametrize("label", ["3", "2", "1"])
def test_bi8_init_refuses_a_built_in_label_the_package_has_left(
    label: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = call(["init", *QUIET, "--generator-version", label], monkeypatch, check=False)
    assert ran.code == 2, ran
    assert f'generator_version is "{label}"' in ran.err and '"4"' in ran.err, ran
    assert not (world.work / "tasks.toml").exists()


def test_bi8_init_refuses_an_own_label_the_package_has_left(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    own_folder(world.work)
    (world.work / "tasks.toml").unlink()
    ran = call(["init", *QUIET, "--own-file", "tools.json", "--generator-version", "own-3"],
               monkeypatch, check=False)
    assert ran.code == 2, ran
    assert 'generator_version is "own-3"' in ran.err and '"own-4"' in ran.err, ran
    assert not (world.work / "tasks.toml").exists()


def test_bi8_init_still_writes_the_current_label(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = call(["init", *QUIET, "--generator-version", "4"], monkeypatch, check=False)
    assert ran.code == 0, ran
    assert 'generator_version = "4"' in (world.work / "tasks.toml").read_text(encoding="utf-8")


@pytest.mark.parametrize("label", ["3", "own-3"])
def test_bi8_doctor_says_a_settings_file_with_a_left_label_is_not_ready(
    label: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    if label.startswith("own-"):
        own_folder(world.work)
    else:
        assert call(["init", *QUIET], monkeypatch, check=False).code == 0
    path = world.work / "tasks.toml"
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    at = next(i for i, line in enumerate(lines) if line.strip() == "[tasks]") + 1
    lines.insert(at, f'generator_version = "{label}"\n')
    lines = [line for line in lines if not line.startswith("# generator_version")]
    before = call(["doctor", "--offline", "--json"], monkeypatch, check=False)
    assert json.loads(before.out)["checks"]["config"]["status"] == "ok", before  # the control
    path.write_text("".join(lines), encoding="utf-8")
    generated = refused(call(["generate", "--print"], monkeypatch))
    ran = call(["doctor", "--offline", "--json"], monkeypatch, check=False)
    document = json.loads(ran.out)
    held = document["checks"]["config"]
    assert held["status"] == "bad", document
    assert generated.removeprefix("error: ") == held["text"], (generated, held)
    assert document["ready"] is False, document


# ---------------------------------------------------------------------------
# BI9: the notebook driver's time limits
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", ["nan", "inf", "-inf", "-1", "NaN"])
@pytest.mark.parametrize("step", ["phase3", "serve"])
def test_bi9_the_drivers_time_limits_take_a_finite_number_not_below_zero(
    value: str, step: str, capsys: pytest.CaptureFixture[str]
) -> None:
    from poisson_tasks import _driver_args

    option = "--wall-clock-hours" if step == "phase3" else "--timeout"
    with pytest.raises(SystemExit) as stopped:
        _driver_args.build_parser().parse_args(
            [step, "--local", "l", "--durable", "d", option, value])
    assert stopped.value.code == 2
    assert option in capsys.readouterr().err


@pytest.mark.parametrize("value", ["0", "0.5", "9.5"])
def test_bi9_zero_and_a_number_above_it_are_still_taken(value: str) -> None:
    from poisson_tasks import _driver_args

    parsed = _driver_args.build_parser().parse_args(
        ["phase3", "--local", "l", "--durable", "d", "--wall-clock-hours", value])
    assert parsed.wall_clock_hours == float(value)
