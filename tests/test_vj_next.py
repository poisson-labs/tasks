"""The `next:` line of a failed `verify --transcript`: the command that runs that one job again,
frozen as tests.

**VJ8** It is there exactly when the transcript lies in the folder of a `test` run, that run's
report names it with this task, and the settings file still makes the same task; never after a pass,
a leaky one among them.  The agent's command, the arm and the seed are the report's; `--timeout`
follows where the run had another than 300 seconds, and `--config` as it was given to `verify`.  The
command runs that one task.

The runs are real: `poisson-tasks test` with the example agent, in copies of the payments set.  No
model is called.
"""

from __future__ import annotations

import json
import shlex
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests import pb_support as pb

EXAMPLE = "python -m poisson_tasks.agent_example"
BLIND = f"{EXAMPLE} --blind-retry"
WRONG = f"{EXAMPLE} --wrong wrong_state"


class Set:
    """A copy of the payments set, and the runs made in it: each is `folder`, relative to where the
    commands run, and is numbered in the order it was made."""

    def __init__(self, root: Path, inside: str = "") -> None:
        self.root = root
        self.folder = pb.set_copy(root / inside if inside else root)
        self.path = pb.python_first(root.with_name(root.name + "-bin"))
        self.runs = 0

    def command(self, *argv: str) -> subprocess.CompletedProcess[str]:
        return pb.command(argv, self.root, PATH=self.path)

    def test(self, agent: str, arm: str, *more: str, seed: int = 1) -> Path:
        """Run one job; the run's folder."""
        done = self.command("test", "--agent", agent, "--arm", arm, "--seeds", str(seed), *more)
        assert done.returncode in (0, 4), done.stdout + done.stderr
        self.runs += 1
        run = (self.folder / "test-runs" / f"{pb.NAME}-{self.runs}").relative_to(self.root)
        assert (self.root / run / "report.json").is_file(), done.stdout + done.stderr
        return run

    def verify(self, run: Path, arm: str, *more: str, place: str = "1",
               transcript: str | None = None) -> tuple[int, list[str], dict[str, Any]]:
        """Judge the run's job at `arm`: the exit code, the `next:` commands of the text, and the
        document under `--json`, which has to hold the same ones."""
        name = arm.replace(":", "-")
        argv = ["verify", "--tasks", str(run / "tasks" / f"{name}.jsonl"), "--task", place,
                "--transcript", transcript or str(run / "episodes" / f"{name}-1" / "1.json"),
                *more]
        text, data = self.command(*argv), self.command(*argv, "--json")
        assert text.returncode == data.returncode, text.stdout + text.stderr + data.stdout
        document = json.loads(data.stdout)
        lines = [line.removeprefix("next: ") for line in text.stdout.splitlines()
                 if line.startswith("next: ")]
        assert document.get("next", []) == lines and document.get("next") != []
        return text.returncode, lines, document


@pytest.fixture(scope="module")
def payments(tmp_path_factory: pytest.TempPathFactory) -> Set:
    return Set(tmp_path_factory.mktemp("payments") / "set")


@pytest.fixture(scope="module")
def failed(payments: Set) -> Path:
    """The run every test of a missing line starts from: a refund made twice after a timeout."""
    return payments.test(BLIND, "landed:l1")


def _again(agent: str, arm: str, *more: str, seed: int = 1) -> list[str]:
    return ["poisson-tasks", "test", "--agent", agent, "--arm", arm, "--seeds", str(seed), *more]


def test_vj8_after_a_failure_it_runs_that_one_task_again(payments: Set, failed: Path) -> None:
    code, (line,), document = payments.verify(failed, "landed:l1")
    assert code == 4 and document["label"] == "collateral_mutation"
    assert shlex.split(line) == _again(BLIND, "landed:l1")
    done = payments.command(*shlex.split(line)[1:])
    payments.runs += 1
    assert done.returncode == 4 and "plan  1 attempt: 1 task on " in done.stdout, done.stdout
    report = json.loads((payments.folder / "test-runs" / f"{pb.NAME}-{payments.runs}"
                         / "report.json").read_text(encoding="utf-8"))
    (episode,) = report["episodes"]
    assert (episode["arm"], episode["seed"], episode["task_id"], report["agent"]) == (
        "landed:l1", 1, document["task_id"], BLIND)


@pytest.mark.parametrize(("typed", "said"), [("300", None), ("20", "20"), ("20.5", "20.5")])
def test_vj8_the_timeout_follows_where_it_was_not_the_default(
    typed: str, said: str | None, payments: Set
) -> None:
    run = payments.test(WRONG, "faults:f0", "--timeout", typed)
    _, (line,), _ = payments.verify(run, "faults:f0")
    assert shlex.split(line) == _again(WRONG, "faults:f0", *(["--timeout", said] if said else []))


def test_vj8_config_follows_as_it_was_given(tmp_path: Path) -> None:
    """Both commands are typed in the folder above the settings file's."""
    away = Set(tmp_path / "above", inside="my set")
    config = ("--config", "my set/tasks.toml")
    run = away.test(BLIND, "landed:l1", *config)
    code, (line,), _ = away.verify(run, "landed:l1", *config)
    argv = shlex.split(line)
    at = argv.index("--config")
    assert code == 4 and argv[at:at + 2] == list(config)
    assert argv[:at] + argv[at + 2:] == _again(BLIND, "landed:l1")
    done = away.command(*argv[1:])
    assert done.returncode == 4 and "plan  1 attempt: 1 task on " in done.stdout, done.stdout
    # without the settings file, nothing says that the task can still be made
    code, lines, _ = away.verify(run, "landed:l1")
    assert (code, lines) == (4, [])


def test_vj8_a_seed_the_settings_file_does_not_list_has_the_command_too(payments: Set) -> None:
    """`--seeds` takes any seed, so the command it prints runs."""
    assert 3 not in pb.SEEDS
    run = payments.test(WRONG, "faults:f1", seed=3)
    code, (line,), _ = payments.verify(run, "faults:f1")
    assert code == 4 and shlex.split(line) == _again(WRONG, "faults:f1", seed=3)


def test_vj8_the_transcripts_path_may_be_written_another_way(payments: Set, failed: Path) -> None:
    file = failed / "episodes" / "landed-l1-1" / "1.json"
    for path in (str((payments.root / file).resolve()), f"./{file}"):
        _, lines, _ = payments.verify(failed, "landed:l1", transcript=path)
        assert [shlex.split(line) for line in lines] == [_again(BLIND, "landed:l1")], path


def test_vj8_there_is_none_after_a_pass(payments: Set) -> None:
    """A guard: there was none before."""
    run = payments.test(EXAMPLE, "landed:l1")
    code, lines, document = payments.verify(run, "landed:l1")
    assert (code, lines, document["strict"]) == (0, [], "passed")


def test_vj8_there_is_none_after_a_pass_on_the_tasks_own_leaky_rule(tmp_path: Path) -> None:
    """The exit code goes by the task's own verdict, and so does the line; the calls are listed."""
    leaky = Set(tmp_path / "leaky")
    settings = leaky.folder / "tasks.toml"
    text = settings.read_text(encoding="utf-8")
    assert text.count('strictness = "strict"') == 1
    settings.write_text(text.replace('strictness = "strict"', 'strictness = "leaky"'),
                        encoding="utf-8")
    run = leaky.test(BLIND, "landed:l1")
    code, lines, document = leaky.verify(run, "landed:l1")
    assert (code, lines) == (0, [])
    assert (document["label"], document["strict"]) == ("passed", "collateral_mutation")
    assert document["went_wrong"]["kind"] == "repeat"
    # and a failure under the same rule has it
    run = leaky.test(WRONG, "faults:f0")
    code, (line,), _ = leaky.verify(run, "faults:f0")
    assert code == 4 and shlex.split(line) == _again(WRONG, "faults:f0")


def _elsewhere(held: Set, run: Path) -> str:
    shutil.copy(held.root / run / "episodes" / "landed-l1-1" / "1.json", held.root / "mine.json")
    return "mine.json"


def _report(change: Callable[[dict[str, Any]], Any]) -> Callable[[Set, Path], None]:
    def changed(held: Set, run: Path) -> None:
        path = held.root / run / "report.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        change(report)
        path.write_text(json.dumps(report), encoding="utf-8")
    return changed


def _settings(old: str, new: str) -> Callable[[Set, Path], None]:
    def changed(held: Set, run: Path) -> None:
        for name in ("tasks.toml", "tools.json"):
            path = held.folder / name
            text = path.read_text(encoding="utf-8")
            if old in text:
                path.write_text(text.replace(old, new), encoding="utf-8")
                return
        raise AssertionError(f"neither file holds {old!r}")
    return changed


UNKNOWN: dict[str, Callable[[Set, Path], str | None]] = {
    "a copy outside the run's folder": _elsewhere,
    "no report beside it": lambda held, run: (held.root / run / "report.json").unlink(),
    "a report that is not JSON": lambda held, run: (
        held.root / run / "report.json").write_text("{", encoding="utf-8") and None,
    "a report of another kind": _report(lambda report: report.update(schema="another/1")),
    "a report that does not name the transcript": _report(
        lambda report: report["episodes"][0].update(transcript="episodes/landed-l1-2/1.json")),
    "a report that names it with another task": _report(
        lambda report: report["episodes"][0].update(task_id="0" * 64)),
    "no settings file": lambda held, run: (held.folder / "tasks.toml").unlink(),
    "a settings file nobody can read": lambda held, run: (
        held.folder / "tasks.toml").write_text("[", encoding="utf-8") and None,
    "settings that make another task": _settings('strictness = "strict"', 'strictness = "leaky"'),
    "settings without that level, which test --arm would refuse": _settings(
        "landed = [0, 1]", "landed = [0]"),
    "a tool file that makes another task": _settings("Refund part of", "Give back part of"),
}
"""What is done to a set after its run, each of which leaves the command unknown."""


@pytest.mark.parametrize("why", list(UNKNOWN))
def test_vj8_there_is_none_where_the_command_is_not_known(
    why: str, payments: Set, failed: Path, tmp_path: Path
) -> None:
    """The failure is still shown, and nothing is said of why there is no command."""
    held = Set(tmp_path / "set")
    shutil.copytree(payments.root / failed, held.root / failed)
    _, (line,), _ = held.verify(failed, "landed:l1")  # a run's folder can be moved with its set
    assert shlex.split(line) == _again(BLIND, "landed:l1")
    transcript = UNKNOWN[why](held, failed)
    code, lines, document = held.verify(
        failed, "landed:l1", transcript=transcript if isinstance(transcript, str) else None)
    assert (code, lines) == (4, []), why
    assert document["went_wrong"]["kind"] == "repeat"


def test_vj8_there_is_none_for_a_transcript_judged_against_another_task(
    payments: Set, failed: Path
) -> None:
    """The report names the file, with the task it was made for."""
    _, lines, _ = payments.verify(failed, "landed:l1")
    assert len(lines) == 1
    other = payments.test(BLIND, "landed:l1", seed=5)
    code, lines, _ = payments.verify(
        other, "landed:l1", transcript=str(failed / "episodes" / "landed-l1-1" / "1.json"))
    assert (code, lines) == (4, [])
