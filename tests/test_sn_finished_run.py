"""`run` where the plan's run folder holds every episode, with the key's variable not set.

- **SN8.1**: it says that the run is done, as it does with the key set, byte for byte, as text, with
  `--json`, `--dry-run` and `--dry-run --offline`: exit 0, nothing on standard error;
- **SN8.2**: nothing connects and no file of the folder changes;
- **SN8.3**: a run with an episode left, and a second run of the plan (`--again`), are refused with
  no key as they were, once the plan is shown.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.fd3_support import KEY_VAR
from tests.fd5_support import NoStdin, Ran, World, invoke, strict_json, world
from tests.fd9_support import States, states

__all__ = ["states", "world"]

WAYS = [[], ["--yes"], ["--json"], ["--dry-run"], ["--dry-run", "--offline"],
        ["--yes", "--json"], ["--dry-run", "--json"]]


def _run(more: list[str], monkeypatch: pytest.MonkeyPatch) -> Ran:
    return invoke(["run", *more], prog="poisson-tasks", monkeypatch=monkeypatch, stdin=NoStdin())


def _files(root: Path) -> dict[str, bytes]:
    return {str(path.relative_to(root)): path.read_bytes()
            for path in sorted(root.rglob("*")) if path.is_file()}


@pytest.mark.parametrize("more", WAYS, ids=" ".join)
def test_sn8_1_a_finished_run_says_it_is_done(
    more: list[str], states: States, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    states.copy("D", world.work)
    monkeypatch.setenv(KEY_VAR, "EMPTY")
    keyed = _run(more, monkeypatch)
    monkeypatch.delenv(KEY_VAR)
    before = _files(world.work)
    ran = _run(more, monkeypatch)
    assert (ran.code, ran.err) == (0, ""), ran
    assert ran.out == keyed.out, ran
    assert ran.connections == [] and _files(world.work) == before, ran
    if "--json" in more:
        held = strict_json(ran.out)
        assert (held["verdict"], held["episodes_kept"], held["episodes_owed"]) == ("done", 2, 0)
    else:
        assert ran.out.startswith("done  2 of 2 episodes"), ran


@pytest.mark.parametrize(("state", "more"), [("C1", ["--yes"]), ("D", ["--again", "--yes"])],
                         ids=["an-episode-left", "a-second-run"])
def test_sn8_3_a_run_with_something_to_send_still_needs_its_key(
    state: str, more: list[str], states: States, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    states.copy(state, world.work)
    monkeypatch.delenv(KEY_VAR, raising=False)
    ran = _run(more, monkeypatch)
    assert ran.code == 1 and ran.connections == [], ran
    assert ran.word == "plan", ran
    assert ran.err_lines[-1].startswith(f"error: {KEY_VAR} is not set; "), ran
