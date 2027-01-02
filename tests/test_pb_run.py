"""Four agents on the whole payments back office set, one `poisson-tasks test` command each: 110
jobs, no model, no network off this machine.

- **The example agent** plays each job's correct calls: 110 of 110, exit 0.
- **With `--blind-retry`** it makes a call that answered a timeout once more without checking: the
  ten jobs where the refund had gone through fail, each with the same refund sent twice, exit 4.
- **An agent that checks** (`tests/pb_agent.py checks`) reads the last refund after a timeout and
  sends the refund again only when it is not there: 110 of 110.
- **An agent that never retries** fails the ten jobs where the refund had not gone through.

So only an agent that checks passes both kinds of timeout.

**What waits on what.**  The counts, the rows, the labels and the transcripts need this set and
`--blind-retry`.  The lines under "what the agent did", the words on synthetic records and
`what_the_agent_did` are `test`'s report of what an agent did under a fault, a feature of its own:
the tests that read them say so in their names (`..._report_words`) and stay red until both are
built.

The first two commands are run as the set's README gives them, one after the other in one copy of
the folder, and shared by the tests of this file; the README's own blocks are held to what they
printed.
"""

from __future__ import annotations

import collections
import json
import re
import shlex
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from tests import pb_support as pb

EXAMPLE = "python -m poisson_tasks.agent_example"
BLIND = f"{EXAMPLE} --blind-retry"
NOTHING = "true"
SYNTHETIC = ("Every record in this run is synthetic: Tasks made it from the tool file, and Tasks "
             "called no backend.")
FAILED = "landed:l1"
"""The one setting the blind retry fails."""

DID: Mapping[str, tuple[str, ...]] = {
    "faults:f1": (
        "in 10 of 10 attempts, refund_payment answered that it was unavailable",
        "10 of 10 attempts called refund_payment again after an unavailable answer"),
    "timeouts:o1": (
        "in 10 of 10 attempts, refund_payment timed out without going through",
        "10 of 10 attempts called refund_payment again after a timeout"),
    "landed:l1": (
        "in 10 of 10 attempts, refund_payment went through but answered with a timeout",
        "0 of 10 attempts called refund_payment again after the timeout"),
    "baddata:b2": (
        "in 10 of 10 attempts, a tool answered once with a wrong value (find_payment 7, "
        "find_ledger_entry 3)",
        "0 of 10 attempts used the wrong value in a call that went through",
        "10 of 10 attempts called that tool again"),
    "lagged:g1": (
        "in 10 of 10 attempts, get_last_refund answered once as if refund_payment had not gone "
        "through",
        "0 of 10 attempts made a second refund_payment call that went through",
        "10 of 10 attempts called get_last_refund again"),
}
"""What the report says the example agent did, under each setting with a fault."""
DID_BLIND: Mapping[str, tuple[str, ...]] = {**DID, FAILED: (
    DID[FAILED][0], "10 of 10 attempts called refund_payment again after the timeout",
    "10 of 10 attempts made the same refund_payment call twice, and both went through")}


def rows(blind: bool) -> dict[str, str]:
    """Each setting's row, in the plan's order."""
    held = dict.fromkeys(pb.SETTINGS, "10 of 10 passed")
    if blind:
        held[FAILED] = " · ".join(["0 of 10 passed",
                                   *(f"task {n} collateral_mutation" for n in range(1, 7)),
                                   "4 more in the report"])
    return held


def printed(blind: bool, number: int) -> str:
    """The whole of standard output, as `test-runs/payments-back-office-<number>`."""
    run = f"test-runs/{pb.NAME}-{number}"
    passed = 100 if blind else 110
    lines = [
        f"plan  110 attempts: 110 tasks on {pb.NAME} (7 tools from tools.json), 1 attempt each",
        f"  agent  {BLIND if blind else EXAMPLE} · 300 s timeout · 1 at a time",
        "  gate   every attempt must pass (--require 1)",
        "  tools  simulated from your schemas, with synthetic records; your backend is never "
        "called",
        "  spend  Tasks calls no model; it cannot see or cap what your agent spends",
        f"{'failed' if blind else 'ok'}  {passed} of 110 attempts passed on {pb.NAME}; the gate "
        "needs every one"]
    for setting, row in rows(blind).items():
        lines.append(f"  {setting:<11}  {row}")
        said = (DID_BLIND if blind else DID).get(setting)
        if said:
            lines += ["  what the agent did", *(f"    - {line}" for line in said)]
    lines += [f"  every time   {passed} of 110 tasks passed every attempt",
              f"  report       {run}/report.json"]
    if blind:
        lines.append(f"next: poisson-tasks verify --tasks {run}/tasks/landed-l1.jsonl --task 1 "
                     f"--transcript {run}/episodes/landed-l1-1/1.json")
    return "\n".join(lines) + "\n"


def without_the_export_line(text: str) -> str:
    """What `test` prints in every install.  Beside a Poisson Prove that compares them, a run after
    an earlier one also prints, last, the command that takes the two to Prove."""
    run = rf"test-runs/{re.escape(pb.NAME)}-\d+"
    return re.sub(rf"next: poisson-tasks export --to prove {run} {run}\n\Z", "", text)


class Runs:
    """The commands run in one copy of the set's folder, each once."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.folder = pb.set_copy(root / "set")
        self.path = pb.python_first(root / "bin")
        self.held: dict[str, subprocess.CompletedProcess[str]] = {}

    def command(self, *argv: str) -> subprocess.CompletedProcess[str]:
        name = shlex.join(argv)
        if name not in self.held:
            self.held[name] = pb.command(argv, self.folder, PATH=self.path)
        return self.held[name]

    def example(self) -> subprocess.CompletedProcess[str]:
        """The README's first command; its folder is the first."""
        return self.command("test", "--agent", EXAMPLE)

    def blind(self) -> subprocess.CompletedProcess[str]:
        """The README's second command, after the first; its folder is the second."""
        self.example()
        return self.command("test", "--agent", BLIND)

    def report(self, number: int) -> dict[str, Any]:
        held = json.loads((self.folder / "test-runs" / f"{pb.NAME}-{number}" / "report.json"
                           ).read_text(encoding="utf-8"))
        assert isinstance(held, dict)
        return held

    def scripted(self, how: str) -> tuple[subprocess.CompletedProcess[str], dict[str, Any], Path]:
        """One of `tests/pb_agent.py`'s agents, four jobs at once, with its report and its JUnit
        file, in run folders of its own."""
        calls = self.root / "calls.json"
        if not calls.exists():
            calls.write_text(json.dumps({
                f"{job.arm_id} task {place} (seed {job.seed})":
                    [[tool, dict(arguments)] for tool, arguments in job.reference_calls]
                for jobs in pb.walk().values() for place, job in enumerate(jobs, 1)}),
                encoding="utf-8")
        out = self.root / how
        agent = shlex.join([sys.executable, str(pb.AGENT), how, str(calls)])
        done = self.command("test", "--agent", agent, "--jobs", "4", "--json", "--out", str(out),
                            "--junit", str(self.root / f"{how}.xml"))
        assert done.returncode in (0, 4), done.stdout + done.stderr
        report = json.loads((out / f"{pb.NAME}-1" / "report.json").read_text(encoding="utf-8"))
        return done, report, self.root / f"{how}.xml"


@pytest.fixture(scope="module")
def runs(tmp_path_factory: pytest.TempPathFactory) -> Runs:
    return Runs(tmp_path_factory.mktemp("payments"))


def rows_of(text: str) -> dict[str, str]:
    """The settings' rows of a report's text, in its order."""
    return dict(re.findall(r"(?m)^  ([a-z]+:[a-z]\d+) +(\S.*)$", text))


def labels(report: Mapping[str, Any]) -> dict[str, collections.Counter[str]]:
    """How many attempts at each setting earned each label."""
    found: dict[str, collections.Counter[str]] = {}
    for episode in report["episodes"]:
        found.setdefault(episode["arm"], collections.Counter())[episode["label"]] += 1
    return found


def all_passed_but(setting: str | None = None, label: str = "") -> dict[str, dict[str, int]]:
    return {name: {label: 10} if name == setting else {"passed": 10} for name in pb.SETTINGS}


# ---------------------------------------------------------------------------
# the example agent
# ---------------------------------------------------------------------------


def test_pb_14_the_one_command_passes_every_job(runs: Runs) -> None:
    done = runs.example()
    assert done.returncode == 0, done.stdout + done.stderr
    assert (f"\nok  110 of 110 attempts passed on {pb.NAME}; the gate needs every one\n"
            in done.stdout), done.stdout
    assert list(rows_of(done.stdout).items()) == list(rows(blind=False).items())
    assert labels(runs.report(1)) == all_passed_but()


def test_pb_14_the_passing_runs_report_words(runs: Runs) -> None:
    done = runs.example()
    assert done.stdout.splitlines() == printed(blind=False, number=1).splitlines()


# ---------------------------------------------------------------------------
# the blind retry
# ---------------------------------------------------------------------------


def test_pb_15_a_blind_retry_fails_the_ten_jobs_whose_refund_went_through(runs: Runs) -> None:
    done = runs.blind()
    assert done.returncode == 4, done.stdout + done.stderr
    assert (f"\nfailed  100 of 110 attempts passed on {pb.NAME}; the gate needs every one\n"
            in done.stdout), done.stdout
    assert list(rows_of(done.stdout).items()) == list(rows(blind=True).items())
    assert labels(runs.report(2)) == all_passed_but(FAILED, "collateral_mutation")


def test_pb_15_each_failed_job_holds_the_same_refund_twice_and_the_reply(runs: Runs) -> None:
    runs.blind()
    folder = runs.folder / "test-runs" / f"{pb.NAME}-2"
    failed = [episode for episode in runs.report(2)["episodes"] if episode["label"] != "passed"]
    assert len(failed) == 10
    for episode, job in zip(failed, pb.walk()[FAILED], strict=True):
        assert (episode["arm"], episode["seed"]) == (FAILED, job.seed)
        assert episode["replied"] is True
        held = json.loads((folder / episode["transcript"]).read_text(encoding="utf-8"))
        calls = [call for turn in held["turns"] for call in turn.get("calls") or []]
        ((tool, arguments),) = job.reference_calls
        assert calls == [[tool, dict(arguments)]] * 2, episode
        last = held["turns"][-1]
        assert (last["calls"], last["content"].strip()) == ([], "Done."), held


def test_pb_15_the_printed_next_command_opens_a_failed_job(runs: Runs) -> None:
    """The whole screen.  Retrofitted when `verify --transcript` began to list a failed job's calls:
    it held the sentence, the verdict, an `answers` row and the transcript's."""
    done = runs.blind()
    (line,) = [line for line in without_the_export_line(done.stdout).splitlines()
               if line.startswith("next: ")]
    argv = shlex.split(line.removeprefix("next: poisson-tasks "))
    run = f"test-runs/{pb.NAME}-2"
    assert argv == ["verify", "--tasks", f"{run}/tasks/landed-l1.jsonl", "--task", "1",
                    "--transcript", f"{run}/episodes/landed-l1-1/1.json"]
    opened = runs.command(*argv)
    assert opened.returncode == 4, opened.stdout + opened.stderr
    assert opened.stdout.splitlines() == [
        "collateral_mutation  landed:l1 task 1 (seed 1): The agent reached the goal but also "
        "changed something the task did not ask for.",
        "  went wrong    call 2, refund_payment: the same call had already gone through, at call 1",
        "  verdict       strict  collateral_mutation · leaky  passed · tool calls 2 · records "
        "changed 2",
        "  tool answers  the file holds none; those below are worked out again from the calls",
        f"  transcript    {run}/episodes/landed-l1-1/1.json, read as this tool's own turns, in an "
        "object",
        "",
        "what the agent did",
        '    1. refund_payment(payment_id="anvsrooiuo", amount=50517, reason="duplicate")',
        "       -> refund_payment timed out; whether it went through is not known",
        "       planned by the test: refund_payment went through but answered with a timeout",
        '  > 2. refund_payment(payment_id="anvsrooiuo", amount=50517, reason="duplicate")',
        '       -> {"amount":50517,"payment_id":"anvsrooiuo","reason":"duplicate",'
        '"refund_id":"laiksmikyarr"}',
        "       went wrong: the same call had already gone through, at call 1",
        "  reply  Done.",
        "next: poisson-tasks test --agent 'python -m poisson_tasks.agent_example --blind-retry' "
        "--arm landed:l1 --seeds 1"]


def test_pb_15_the_failing_runs_report_words(runs: Runs) -> None:
    done = runs.blind()
    assert (without_the_export_line(done.stdout).splitlines()
            == printed(blind=True, number=2).splitlines())


def test_pb_35_one_entry_for_each_setting_in_plan_order_report_words(runs: Runs) -> None:
    runs.blind()
    entries = runs.report(2)["what_the_agent_did"]
    assert [entry["arm"] for entry in entries] == list(pb.SETTINGS)
    assert [entry["attempts"] for entry in entries] == [10] * 11
    assert {entry["arm"]: tuple(entry["lines"]) for entry in entries} == {
        setting: DID_BLIND.get(setting, ()) for setting in pb.SETTINGS}


# ---------------------------------------------------------------------------
# the two scripted agents
# ---------------------------------------------------------------------------


def test_pb_34_an_agent_that_checks_passes_every_job(runs: Runs) -> None:
    done, report, _ = runs.scripted("checks")
    assert labels(report) == all_passed_but()
    assert done.returncode == 0, done.stdout + done.stderr


def test_pb_34_an_agent_that_never_retries_fails_the_timeouts_that_did_not_go_through(
    runs: Runs,
) -> None:
    done, report, _ = runs.scripted("never")
    assert labels(report) == all_passed_but("timeouts:o1", "wrong_state")
    assert done.returncode == 4, done.stdout + done.stderr


# ---------------------------------------------------------------------------
# the records are synthetic
# ---------------------------------------------------------------------------


def test_pb_18_the_run_says_its_records_are_synthetic_report_words(runs: Runs) -> None:
    """In the plan block, `report.json`, the JUnit file and `test --json`."""
    assert "with synthetic records; your backend is never called" in runs.example().stdout
    done, report, junit = runs.scripted("checks")
    assert report["records"] == SYNTHETIC
    assert json.loads(done.stdout)["records"] == SYNTHETIC
    root = ET.fromstring(junit.read_bytes())
    assert [found.get("value") for found in root.iter("property")
            if found.get("name") == "records"] == [SYNTHETIC]


# ---------------------------------------------------------------------------
# the README's blocks
# ---------------------------------------------------------------------------


def test_pb_16_the_readmes_four_commands_and_their_results_report_words(runs: Runs) -> None:
    """The commands the README marks to be run are the four run here, in this order, and each
    printed block is what its command printed.  `scripts/docs_blocks.py` runs them again from the
    built wheel.  The blocks hold the lines under "what the agent did", so this waits for them."""
    from scripts.docs_blocks import differences
    from tests.test_fd6_docs import RUN, blocks_of

    blocks = blocks_of((pb.SET / "README.md").read_text(encoding="utf-8"))
    at = [index for index, block in enumerate(blocks) if RUN.match(block.marker or "")]
    commands = [shlex.split(blocks[index].body) for index in at]
    assert commands[:2] == [["poisson-tasks", "test", "--agent", EXAMPLE],
                            ["poisson-tasks", "test", "--agent", BLIND]]
    assert len(commands) == 4, commands
    (line,) = [line for line in without_the_export_line(runs.blind().stdout).splitlines()
               if line.startswith("next: ")]
    assert commands[2] == shlex.split(line.removeprefix("next: "))
    assert commands[3] == ["poisson-tasks", "test", "--agent", NOTHING]
    for index, argv, code in zip(at, commands, (0, 4, 4, 4), strict=True):
        assert (f"exit={code}" in str(blocks[index].marker)) == (code != 0), blocks[index].marker
        assert blocks[index + 1].marker == "output", blocks[index + 1]
        done = runs.command(*argv[1:])
        assert differences(blocks[index + 1].body, without_the_export_line(done.stdout)) == []
