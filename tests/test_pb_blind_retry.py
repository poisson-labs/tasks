"""`python -m poisson_tasks.agent_example --blind-retry`: the example agent plays each job's correct
calls, and a call that answered a timeout is made once more without checking whether it went
through, unless the job's next correct call is that same call.  Then it goes on with the calls that
are left, and replies `Done.`.

It goes by the answer, not by the setting's name, the tool or the settings file's name:

- on two other tool files (`tests/fixtures/pb/payments.json`, `cases.json`), whose settings file is
  named by `--config`, exactly the jobs whose call went through and answered a timeout get an extra
  call; a plain timeout, an unavailable answer and a job with no fault get none;
- against a stand-in MCP server that answers a timeout where the test says: no job of today has
  calls left after a timeout that went through, so this is where "goes on with the calls that are
  left" is seen, and where an agent that reads the job's name is caught.

With `--wrong` it is refused, and `--help` has it.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
from collections.abc import Collection, Iterator, Sequence
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from tests import pb_support as pb

AGENT = (sys.executable, "-m", "poisson_tasks.agent_example")
OTHER = "another-name.toml"
TIMED_OUT = " timed out; whether it went through is not known"


def settings_file(folder: Path, *flags: str) -> Path:
    """`another-name.toml` in `folder`, and no `tasks.toml`."""
    path = folder / OTHER
    path.write_text(pb.plain_text(folder, "--recipe", "custom", *flags), encoding="utf-8")
    (folder / "tasks.toml").unlink(missing_ok=True)
    return path


def jobs_of(path: Path) -> dict[str, tuple[Any, ...]]:
    """Every job of a settings file's plan, by setting."""
    from poisson_tasks import config, runs
    from poisson_tasks.knobs import arm_id

    plan = config.resolve_plan(config.load_config(path), root=path.parent)
    return {str(arm_id(spec)): tuple(runs.own_bundles(plan, spec, plan.seeds))
            for spec in plan.arms}


# ---------------------------------------------------------------------------
# on other tool files, through `poisson-tasks test`
# ---------------------------------------------------------------------------

DIALS = ("landed", "timeouts", "ratelimits", "faults")
"""Each run at 0, a job with no fault, and at 1."""


@pytest.mark.parametrize(("dial", "tools"), [
    *((dial, "payments.json") for dial in DIALS),
    # `cases.json` has no read that shows whether a write went through, so no `landed`
    *((dial, "cases.json") for dial in DIALS if dial != "landed")])
def test_pb_32_only_a_call_that_timed_out_and_was_not_due_again_is_repeated(
    dial: str, tools: str, tmp_path: Path
) -> None:
    shutil.copy(pb.FIXTURES / tools, tmp_path / "tools.json")
    path = settings_file(tmp_path, "--knob", dial, "--levels", "0,1", "--tasks-per-level", "4",
                         "--own-file", "tools.json", "--own-name", "others")
    jobs = jobs_of(path)
    done = pb.command(["test", "--config", OTHER, "--jobs", "4", "--agent", shlex.join(
        [*AGENT, "--blind-retry", "--config", OTHER])], tmp_path)
    assert done.returncode == (4 if dial == "landed" else 0), done.stdout + done.stderr
    (run,) = (tmp_path / "test-runs").iterdir()
    report = json.loads((run / "report.json").read_text(encoding="utf-8"))
    assert len(report["episodes"]) == 8
    repeated = set()
    for episode in report["episodes"]:
        (job,) = [job for job in jobs[episode["arm"]] if job.seed == episode["seed"]]
        due = [[tool, dict(arguments)] for tool, arguments in job.reference_calls]
        held = json.loads((run / episode["transcript"]).read_text(encoding="utf-8"))
        made = [call for turn in held["turns"] for call in turn.get("calls") or []]
        if episode["arm"] == "landed:l1":
            assert made == [*due, due[-1]], episode
            repeated.add(due[-1][0])
        else:
            assert made == due, episode
    assert bool(repeated) == (dial == "landed")
    assert "refund_payment" not in repeated or len(repeated) > 1, repeated


# ---------------------------------------------------------------------------
# against a stand-in server
# ---------------------------------------------------------------------------


@contextmanager
def stand_in(timeouts: Collection[int]) -> Iterator[tuple[str, list[list[Any]]]]:
    """An MCP server on this machine that answers the calls numbered in `timeouts` (from 0) with a
    timeout and every other call with `{}`; its address, and the calls it was sent."""
    calls: list[list[Any]] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass

        def do_POST(self) -> None:
            message = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if "id" not in message:
                self.send_response(202)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            result: dict[str, Any] = {
                "protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                "serverInfo": {"name": "stand-in", "version": "1"}}
            if message["method"] == "tools/call":
                asked = message["params"]
                late = len(calls) in timeouts
                calls.append([asked["name"], asked["arguments"]])
                result = {"isError": late, "content": [{
                    "type": "text",
                    "text": f"error: {asked['name']}{TIMED_OUT}" if late else "{}"}]}
            body = json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}
                              ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/mcp", calls
    finally:
        server.shutdown()
        server.server_close()


def played(folder: Path, setting: str, timeouts: Collection[int],
           *extra: str) -> tuple[list[list[Any]], list[list[Any]]]:
    """The first job of `setting` on the set's tools, played by the example agent against the
    stand-in: the job's correct calls, and the calls the server was sent."""
    folder.mkdir(exist_ok=True)
    (folder / "tools.json").write_bytes(pb.tool_file())
    dial = setting.partition(":")[0]
    path = settings_file(folder, "--knob", dial, "--levels", setting[-1], "--seeds", "1",
                         *pb.OWN_FLAGS)
    ((job,),) = jobs_of(path).values()
    due = [[tool, dict(arguments)] for tool, arguments in job.reference_calls]
    with stand_in(timeouts) as (url, sent):
        done = subprocess.run(
            [*AGENT, *extra, "--config", OTHER], cwd=folder, capture_output=True, text=True,
            stdin=subprocess.DEVNULL, check=False, timeout=60,
            env={**os.environ, "POISSON_TASKS_MCP_URL": url,
                 "POISSON_TASKS_TASK": f"{setting} task 1 (seed 1)"})
    assert (done.returncode, done.stdout) == (0, "Done.\n"), done.stderr
    return due, sent


def in_order(due: Sequence[list[Any]], places: Sequence[int]) -> list[list[Any]]:
    return [due[place] for place in places]


@pytest.mark.parametrize(("timeouts", "places"), [
    ((0,), (0, 0, 1)), ((1,), (0, 1, 1)), ((0, 1), (0, 0, 1)), ((), (0, 1))],
    ids=["the first call", "the last call", "the first call and its repeat", "none"])
def test_pb_32_a_timed_out_call_is_made_once_more_and_the_rest_go_on(
    timeouts: tuple[int, ...], places: tuple[int, ...], tmp_path: Path
) -> None:
    due, sent = played(tmp_path, "depth:d2", timeouts, "--blind-retry")
    assert len(due) == 2 and due[0] != due[1]
    assert sent == in_order(due, places)


def test_pb_32_the_answer_decides_and_not_the_jobs_name(tmp_path: Path) -> None:
    """A job of a setting where the write goes through and answers a timeout, on a server that
    answers no timeout: nothing is repeated."""
    due, sent = played(tmp_path / "answered", "landed:l1", (), "--blind-retry")
    assert sent == due
    due, sent = played(tmp_path / "late", "landed:l1", (len(due) - 1,), "--blind-retry")
    assert sent == [*due, due[-1]]


def test_pb_32_a_call_that_was_due_again_is_not_made_a_third_time(tmp_path: Path) -> None:
    due, sent = played(tmp_path, "timeouts:o1", (0,), "--blind-retry")
    assert due[0] == due[1] and sent == due


# ---------------------------------------------------------------------------
# the option itself
# ---------------------------------------------------------------------------


def test_pb_32_without_the_option_the_agent_repeats_nothing(tmp_path: Path) -> None:
    """(guard) The example agent plays the correct calls alone, whatever they answer."""
    due, sent = played(tmp_path, "depth:d2", (0,))
    assert sent == due


def agent(*argv: str) -> subprocess.CompletedProcess[str]:
    env = {name: value for name, value in os.environ.items()
           if not name.startswith("POISSON_TASKS_")}
    return subprocess.run([*AGENT, *argv], capture_output=True, text=True, check=False, timeout=60,
                          stdin=subprocess.DEVNULL, env={**env, "COLUMNS": "100"})


def test_pb_32_it_is_refused_beside_wrong() -> None:
    done = agent("--blind-retry", "--wrong", "wrong_state")
    assert (done.returncode, done.stdout) == (2, ""), done
    assert ("error: --blind-retry and --wrong are two ways to go wrong; give one of them"
            in done.stderr), done.stderr


def test_pb_32_help_has_it_with_its_default() -> None:
    done = agent("--help")
    assert done.returncode == 0, done
    said = " ".join(done.stdout.partition("\n  --blind-retry")[2].split("\n  --")[0].split())
    assert "(default: " in said, done.stdout
