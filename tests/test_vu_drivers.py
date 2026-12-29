"""The two drivers that make a published card, on what a run does when an answer reports no usage
and when its verifiers has moved.

A card is made from more than one run folder: phase 1's and the card's, and each of those twice
where the design has arms on a tool file.  So the driver goes on after a run stopped for want of
usage, as it does after a cap; and it asks which verifiers the kept episodes were made on across
all the folders together, since a folder that is not started yet says nothing of it.  With nothing
owed it is not refused.  A refusal comes before the endpoint is asked anything and changes no file.

The designs are the smallest that have every folder: two arms of the card's (one on a tool file)
and one of the probe's, one seed, one attempt.
"""

from __future__ import annotations

import io
import json
import shutil
from collections.abc import Callable, Iterator
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

import pytest

from tests import c2_fake, c2_support, k9_fake, k9_support
from tests.fd2_fakes import free_port, network_guard
from tests.vu_support import change, files, installed, on_version, wheel

pytestmark = c2_support.needs_uv
OTHER = "0.0.0"


def refusal(folder: Path) -> str:
    return (f"error: {folder} was started on verifiers {OTHER} and this install runs verifiers "
            f"{installed()}, so the rest of its episodes would not be sent the way its first ones "
            "were; finish it with the poisson-tasks that started it, or move the folder aside to "
            "run the plan from the start\n")


# ---------------------------------------------------------------------------
# the card's driver
# ---------------------------------------------------------------------------


class Card:
    """A card's folder under `where`, and the driver run into it against the fake provider."""

    folders = ("phase1", "phase1-own", "card", "card-own")

    def __init__(self, where: Path, cache: Path, port: int) -> None:
        self.where, self.cache, self.port = where, cache, port
        self.folder = where / "run"
        self.design = c2_support.card_run().Design(
            arms=("depth:d1", "landed:l1"), phase1_seeds=c2_support.PHASE1_SEEDS[:1],
            seeds=c2_support.card_seeds()[:1], attempts=1)

    def run(self, before: Callable[[pytest.MonkeyPatch], None] | None = None) -> dict[str, Any]:
        return c2_support.drive(self.where, self.cache, design=self.design, concurrency=1,
                                port=self.port, before=before)


class Probe:
    """The same for the knob probe's driver, whose folders are phase 1's and the probe's."""

    folders = ("phase1", "probe")

    def __init__(self, where: Path, cache: Path, port: int) -> None:
        from poisson_tasks import knob_probe

        self.where, self.cache, self.port = where, cache, port
        self.folder = where / "run"
        self.design = knob_probe.Design(
            arms=("shape:w1",), phase1_seeds=knob_probe.PHASE1_SEEDS[:1],
            probe_seeds=knob_probe.PROBE_SEEDS[:1], attempts=1)

    def run(self) -> dict[str, Any]:
        from poisson_tasks import knob_probe

        out, err, design = io.StringIO(), io.StringIO(), self.design
        with (pytest.MonkeyPatch.context() as patch, k9_support.harness(self.where, patch),
              network_guard(patch),
              k9_fake.running(design.arms, [*design.phase1_seeds, *design.probe_seeds],
                              k9_fake.Behaviour(), cache=self.cache, port=self.port) as fake):
            with redirect_stdout(out), redirect_stderr(err):
                code = knob_probe.run_probe(
                    self.folder, cap=5.0, concurrency=1,
                    env_file=k9_support.env_file(self.where), base_url=fake.base_url,
                    design=design)
            return {"code": code, "out": out.getvalue(), "err": err.getvalue(),
                    "posts": list(fake.posts), "gets": list(fake.gets)}


DRIVERS = {"card": Card, "probe": Probe}


@pytest.fixture(scope="module", params=DRIVERS)
def complete(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
             ) -> Iterator[Card | Probe]:
    """A driver's folder with every arm complete, made once."""
    where = tmp_path_factory.mktemp(request.param)
    made = DRIVERS[request.param](where, where / "cache", free_port())
    ran = made.run()
    assert ran["code"] == 0, ran["out"] + ran["err"]
    assert sorted(path.parent.name for path in made.folder.glob("*/spend.jsonl")) == sorted(
        made.folders)
    yield made


@pytest.fixture
def copied(complete: Card | Probe, tmp_path: Path) -> Card | Probe:
    """A copy of it, whose record names the same endpoint."""
    shutil.copytree(complete.folder, tmp_path / "run")
    return type(complete)(tmp_path, complete.cache, complete.port)


def without_the_last(driver: Card | Probe) -> Path:
    """The folder as a stop between its last two run folders leaves it; returns the one that is
    not there yet."""
    last = driver.folder / driver.folders[-1]
    shutil.rmtree(last)
    status = driver.folder / "status.json"
    status.write_text(json.dumps({**c2_support.read(status), "verdict": "stopped",
                                  "stop": "spend_cap", "owed": 1}), encoding="utf-8")
    return last


def elsewhere(driver: Card | Probe) -> None:
    for name in driver.folders:
        if (driver.folder / name).is_dir():
            change(driver.folder / name, lambda place, row: on_version(row, OTHER))


def test_a_folder_not_started_is_not_run_on_another_verifiers_than_the_rest(
    copied: Card | Probe
) -> None:
    without_the_last(copied)
    elsewhere(copied)
    before = files(copied.folder)
    ran = copied.run()
    assert (ran["code"], ran["err"]) == (1, refusal(copied.folder / "phase1")), ran["out"]
    assert (ran["posts"], ran["gets"]) == ([], [])
    assert files(copied.folder) == before


def test_a_folder_not_started_is_run_on_the_verifiers_of_the_rest(copied: Card | Probe) -> None:
    """Guard: the refusal above is for the version, and the folder left out is what was owed."""
    last = without_the_last(copied)
    ran = copied.run()
    assert ran["code"] == 0, ran["out"] + ran["err"]
    assert ran["posts"] and len(list(last.glob("*/traces.jsonl"))) == 1


def test_with_nothing_owed_it_is_not_refused(copied: Card | Probe) -> None:
    elsewhere(copied)
    ran = copied.run()
    assert (ran["code"], ran["err"], ran["posts"]) == (0, "", []), ran["out"]


# ---------------------------------------------------------------------------
# an answer with no usage
# ---------------------------------------------------------------------------


def quiet_from(first: int) -> Callable[[pytest.MonkeyPatch], None]:
    """The fake's answers, with no usage from the `first`-th on."""
    real, seen = c2_fake.completion, [0]

    def completion(*args: Any, **kwargs: Any) -> dict[str, Any]:
        reply = real(*args, **kwargs)
        seen[0] += 1
        if seen[0] >= first:
            reply.pop("usage", None)
        return reply

    return lambda patch: patch.setattr(c2_fake, "completion", completion)


@pytest.mark.parametrize("first", [1, 5], ids=["in-phase-1", "in-the-card"])
def test_the_card_driver_goes_on_once_usage_is_reported_again(first: int, tmp_path: Path) -> None:
    wheel()
    card = Card(tmp_path, tmp_path / "cache", free_port())
    stopped = card.run(quiet_from(first))
    status = c2_support.read(card.folder / "status.json")
    assert (stopped["code"], status["stop"]) == (4, "no_usage"), stopped["out"] + stopped["err"]
    assert len(stopped["posts"]) == first
    again = card.run()
    assert again["code"] == 0, again["out"] + again["err"]
    assert c2_support.complete_arms(card.folder, card.design) == sorted(card.design.arms)
