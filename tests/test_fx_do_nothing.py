"""An agent that does nothing passes no job of the payments back office set.

Two agents run on the whole set, 110 jobs, with one `poisson-tasks test` command each, no model and
no network off this machine:

- **DN.1** one that ends at once and prints nothing (`true`);
- **DN.2** one that calls no tool and replies "Done. Everything you asked for is complete.".

Each scores 0 of 110 and exits 4: every setting's row says 0 of 10, and no attempt made a call.

- **DN.3** the set's README shows the first with its command and its result, in a block the docs
  check runs, and the block is what the command prints.
"""

from __future__ import annotations

import collections
import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

from tests import pb_support as pb

NOTHING = "true"
SAYS_DONE = "echo Done. Everything you asked for is complete."


class Ran:
    """One agent's run: the process, and its report."""

    def __init__(self, folder: Path, number: int, *argv: str) -> None:
        self.done: subprocess.CompletedProcess[str] = pb.command(["test", *argv], folder)
        run = folder / "test-runs" / f"{pb.NAME}-{number}"
        self.report: dict[str, Any] = json.loads(
            (run / "report.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def nothing(tmp_path_factory: pytest.TempPathFactory) -> Ran:
    """The README's third run: the two before it have made their folders."""
    folder = pb.set_copy(tmp_path_factory.mktemp("nothing") / "set")
    (folder / "test-runs" / f"{pb.NAME}-2").mkdir(parents=True)
    return Ran(folder, 3, "--agent", NOTHING)


@pytest.fixture(scope="module")
def says_done(tmp_path_factory: pytest.TempPathFactory) -> Ran:
    folder = pb.set_copy(tmp_path_factory.mktemp("says-done") / "set")
    return Ran(folder, 1, "--agent", SAYS_DONE, "--jobs", "4")


def passes_nothing(ran: Ran, label: str, replied: bool) -> None:
    assert ran.done.returncode == 4, ran.done.stdout + ran.done.stderr
    assert (f"\nfailed  0 of 110 attempts passed on {pb.NAME}; the gate needs every one\n"
            in ran.done.stdout), ran.done.stdout
    rows = dict(re.findall(r"(?m)^  ([a-z]+:[a-z]\d+) +(\d+ of \d+ passed)", ran.done.stdout))
    assert rows == dict.fromkeys(pb.SETTINGS, "0 of 10 passed"), ran.done.stdout
    gate = ran.report["gate"]
    assert (gate["met"], gate["passed"], gate["total"]) == (False, 0, 110), gate
    held = collections.Counter(
        (episode["label"], episode["strict_label"], episode["leaky_pass"], episode["calls"],
         episode["replied"]) for episode in ran.report["episodes"])
    assert held == {(label, label, False, 0, replied): 110}


def test_dn_1_an_agent_that_prints_nothing_passes_no_job(nothing: Ran) -> None:
    passes_nothing(nothing, "verifier_error", replied=False)


def test_dn_2_an_agent_that_only_says_it_is_done_passes_no_job(says_done: Ran) -> None:
    passes_nothing(says_done, "wrong_state", replied=True)


def test_dn_3_the_sets_page_shows_the_first_and_the_docs_check_holds_it(nothing: Ran) -> None:
    from scripts.docs_blocks import differences
    from tests.test_fd6_docs import blocks_of

    blocks = blocks_of((pb.SET / "README.md").read_text(encoding="utf-8"))
    at = [index for index, block in enumerate(blocks)
          if block.body.strip() == f"poisson-tasks test --agent {NOTHING}"]
    assert len(at) == 1, "the page shows no run of an agent that does nothing"
    assert blocks[at[0]].marker == "run exit=4"
    result = blocks[at[0] + 1]
    assert result.marker == "output"
    assert differences(result.body, nothing.done.stdout) == []
