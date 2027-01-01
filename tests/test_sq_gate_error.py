"""The error the page's workflow leaves on a pull request, "Gate a pull request on GitHub".

The step's own lines are run under bash, on a part of the payments set:

- **SQ7.1**: it says, for each setting that failed and for no other, how many passed and what the
  agent did there, in the report's own sentences;
- **SQ7.2**: a sentence about none of the attempts is left out, and where no sentence is left the
  error gives how the attempts ended;
- **SQ7.3**: a gate that is met has no error, and a `test` that never starts has the one it had;
- **SQ7.4**: a file of the repository named as one of Python's own modules does not stop it.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.test_dw_gate_workflow import ANNOTATION, EXAMPLE, annotations, gate, script

ARMS = ("faults:f0", "landed:l1", "depth:d2")


def _on(*arms: str) -> str:
    run = script("Test the agent")
    assert run.count(" --jobs 4 ") == 1
    named = " ".join(f"--arm {arm}" for arm in arms)
    return run.replace(" --jobs 4 ", f" --jobs 4 --tasks-per-level 2 {named} ")


def _error(folder: Path, agent: str, *arms: str) -> str:
    done, _ = gate(folder, agent, _on(*(arms or ARMS)))
    assert done.returncode == 4, done.stdout + done.stderr
    (one,) = annotations(done)
    assert one.startswith(ANNOTATION)
    return one[len(ANNOTATION):]


def test_sq7_1_it_says_what_the_agent_did_in_each_setting_that_failed(tmp_path: Path) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    # no call at all on the chain, and the refund sent twice after a timeout
    (folder / "agent.sh").write_text(
        'case "$POISSON_TASKS_TASK" in depth*) echo Done. ;; '
        f"*) exec {EXAMPLE} --blind-retry ;; esac\n", encoding="utf-8")
    said = _error(folder, "sh agent.sh")
    (report,) = (folder / "test-runs").glob("*/report.json")
    did = {held["arm"]: held["lines"] for held in json.loads(
        report.read_text(encoding="utf-8"))["what_the_agent_did"]}
    assert len(did["landed:l1"]) == 3 and did["depth:d2"] == []
    assert said == (
        "2 of 6 attempts passed on payments-back-office; the gate needs every one; "
        f"landed:l1 0 of 2 passed ({'; '.join(did['landed:l1'])}); "
        "depth:d2 0 of 2 passed (2 wrong_state)")
    assert "made the same refund_payment call twice, and both went through" in said


@pytest.mark.parametrize(("agent", "label"), [("true", "verifier_error"),
                                              ("echo Done.", "wrong_state")])
def test_sq7_2_an_agent_that_makes_no_call_is_said_to_have_ended_so(
    agent: str, label: str, tmp_path: Path
) -> None:
    said = _error(tmp_path / "work", agent)
    assert said == "0 of 6 attempts passed on payments-back-office; the gate needs every one; " + (
        "; ".join(f"{arm} 0 of 2 passed (2 {label})" for arm in ARMS))


def test_sq7_3_a_gate_that_is_met_has_no_error(tmp_path: Path) -> None:
    done, _ = gate(tmp_path / "work", EXAMPLE, _on(*ARMS))
    assert done.returncode == 0 and annotations(done) == [], done.stdout + done.stderr


def test_sq7_3_a_test_that_never_starts_has_the_error_it_had(tmp_path: Path) -> None:
    folder = tmp_path / "work"
    with pytest.raises(AssertionError):
        # `gate` holds that the JUnit file was written, and here nothing was
        gate(folder, "no-such-agent-anywhere", _on(*ARMS))
    assert (folder / "errors.txt").read_text(encoding="utf-8").startswith("error: ")
    assert not (folder / "test-runs").exists()


def test_sq7_4_a_file_named_as_a_module_of_python_does_not_stop_it(tmp_path: Path) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    for name in ("json.py", "re.py", "collections.py"):
        (folder / name).write_text("raise SystemExit('the wrong module')\n", encoding="utf-8")
    assert "the gate needs every one; faults:f0 0 of 2 passed" in _error(
        folder, "sh -c 'echo Done.'", "faults:f0")
