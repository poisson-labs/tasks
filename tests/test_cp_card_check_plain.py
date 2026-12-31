"""`card --check` of a version 2 card on the plain install, and what it imports.

**The crash.**  On the plain install (`pip install poisson-tasks`, no verifiers), `poisson-tasks
card --check` of a version 2 card ends in an unexpected failure (exit 3, ModuleNotFoundError):
`cards.recompute` builds the card through `card_v2.build`, which reads the void arms through
`measurement.void_arms`, which imports `card_run`, the card's run driver, whose top imports
`calibration_run`, then `taskset`, then `verifiers`.  Recomputing a card from its records needs
none of that: no model is called and nothing is exported.

**The card checked.**  `tests/fixtures/card_v2/gpt-6-luna/` is a small version 2 card, made by
`tests/d2_support.py`'s helpers (two arms with set pass counts, every other arm at a default, three
seeds, one attempt).  The helpers need the extra to make one, so the card is stored, and a test on
the install with the extra holds that it is still exactly what they make.  `check.txt` and
`check.json` are what `card --check` prints for it there.

What each test holds:

- C1: on either install, `card --check` of the stored card exits 0, prints exactly the stored
  output in the plain style and as JSON, writes nothing to stderr and leaves the card's files as
  they were.  On the install with the extra this is the output as it is today (C4);
- C2: with `verifiers` made unimportable, `cards.recompute` of the card, which runs
  `card_v2.build`, finds it identical and tries to import nothing from `verifiers`, and loads none
  of the modules only the extra's commands may load (LR.7's extra-only list);
- C4: the stored card is what the helpers make today, byte for byte but for its
  `package_version` and its `verifiers_version`, which are the installed ones (main's version moves
  at each release it takes in, and the verifiers pin with some), and the generator hashes the card
  driver expects are the frozen ones (the hashes themselves are recomputed by
  `tests/test_frozen_generator.py` and `tests/test_g4_hash.py`).

C3, the tests taken off `tests/needs_verifiers.txt`, is held by that list's own hook
(`tests/lr_lanes.py`): on the plain install a listed test that passes fails the run.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "tests" / "fixtures" / "card_v2"
CARD = "gpt-6-luna"
CARD_FILES = ("artifact.json", "episodes.jsonl", "tallies.json")

EXTRA_ONLY = (
    "poisson_tasks.export", "poisson_tasks.own.export", "poisson_tasks.taskset",
    "poisson_tasks.calibration_run", "poisson_tasks.knob_probe", "poisson_tasks_own",
    "poisson_tasks.card_run",
)
"""The modules only the extra's commands import (`tests/test_lr_install.py`, `EXTRA_ONLY`)."""

BUILT_IN_HASH = "98cbd21dc912bed4dbde5398748b832aae4711c2096f0092c296eab77b52eac3"
OWN_TOOLS_HASH = "f01bcf327965f6c8c5351cc7c985b9e1bf6cf5caacbeb8fbba2cc06215886032"


def _env() -> dict[str, str]:
    env = {name: value for name, value in os.environ.items()
           if not name.startswith(("POISSON_TASKS_", "FORCE_COLOR"))}
    env.update({"NO_COLOR": "1", "COLUMNS": "100", "PYTHONDONTWRITEBYTECODE": "1"})
    env.pop("CI", None)
    return env


def _card_copy(where: Path) -> Path:
    """The stored card, copied under `where/card/`, so the check reads a copy and the test can
    see what it writes."""
    target = where / "card" / CARD
    shutil.copytree(FIXTURE / CARD, target)
    return target


def _files(folder: Path) -> dict[str, bytes]:
    return {str(path.relative_to(folder)): path.read_bytes()
            for path in sorted(folder.rglob("*")) if path.is_file()}


# ---------------------------------------------------------------------------
# C1: the command, on either install
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("style", ["plain", "json"])
def test_cp_c1_card_check_of_a_version_2_card_exits_0_and_prints_the_stored_output(
    style: str, tmp_path: Path,
) -> None:
    """Red before the change on the plain install: exit 3, and an unexpected-failure line naming
    ModuleNotFoundError on stderr.  On the install with the extra it holds today and guards the
    change (C4: the output does not move)."""
    card = _card_copy(tmp_path)
    before = _files(card)
    flag = "--plain" if style == "plain" else "--json"
    done = subprocess.run(
        [sys.executable, "-m", "poisson_tasks", "card", flag, "--check", f"card/{CARD}"],
        cwd=tmp_path, env=_env(), capture_output=True, text=True, check=False, timeout=600,
    )
    assert (done.returncode, done.stderr) == (0, ""), (done.returncode, done.stderr[-2000:])
    stored = (FIXTURE / ("check.txt" if style == "plain" else "check.json")).read_text(
        encoding="utf-8")
    assert done.stdout == stored
    assert _files(card) == before
    assert sorted(path.name for path in tmp_path.iterdir()) == ["card"]


# ---------------------------------------------------------------------------
# C2: the import graph of recomputing a card
# ---------------------------------------------------------------------------

_RECOMPUTE = r'''
import importlib.abc, json, sys
from pathlib import Path

tried = []

class NoVerifiers(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name == "verifiers" or name.startswith("verifiers."):
            tried.append(name)
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
        return None

sys.meta_path.insert(0, NoVerifiers())
for name in [n for n in sys.modules if n == "verifiers" or n.startswith("verifiers.")]:
    del sys.modules[name]

from poisson_tasks import cards

folder = Path(sys.argv[1])
try:
    made = cards.recompute(cards.PublishedCard(name=folder.name, folder=folder))
    identical, records, failed = made.identical, made.records, None
except Exception as error:
    identical, records, failed = None, None, f"{type(error).__name__}: {error}"
print(json.dumps({
    "identical": identical,
    "records": records,
    "failed": failed,
    "tried": tried,
    "loaded": sorted(n for n in sys.modules if n.startswith(("poisson_tasks", "verifiers"))),
}))
'''


def test_cp_c2_recomputing_a_version_2_card_imports_nothing_from_verifiers(
    tmp_path: Path,
) -> None:
    """Red before the change on both installs: `card_v2.build` reaches `card_run`, and through
    it `calibration_run`, `taskset` and `verifiers`, which this test makes unimportable (on the
    plain install it is not there; with the extra it is refused).  Every import attempt is
    recorded, a caught one too."""
    card = _card_copy(tmp_path)
    done = subprocess.run([sys.executable, "-c", _RECOMPUTE, str(card)], cwd=tmp_path,
                          env=_env(), capture_output=True, text=True, check=False, timeout=600)
    assert done.returncode == 0, done.stderr[-3000:]
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    assert seen["tried"] == [], (seen["tried"], seen["failed"])
    assert seen["failed"] is None, seen["failed"]
    assert seen["identical"] is True and seen["records"] > 0, seen
    assert "poisson_tasks.card_v2" in seen["loaded"], seen["loaded"]
    assert "poisson_tasks.measurement" in seen["loaded"], seen["loaded"]
    reached = [name for name in EXTRA_ONLY if name in seen["loaded"]]
    assert reached == [], reached


# ---------------------------------------------------------------------------
# C4: the stored card, and the generator, do not move (needs the extra)
# ---------------------------------------------------------------------------


def _make_card(where: Path) -> Path:
    """The stored card as `tests/d2_support.py` makes it."""
    from tests.d2_support import FOLDER, LUNA, card_folder, card_seeds, design_records, v2_block

    seeds = card_seeds(3)
    records = design_records({"depth:d1": 3, "depth:d8": 1}, model=LUNA, seeds=seeds,
                             attempts=1, default=2)
    return card_folder(where / FOLDER[LUNA], records,
                       v2_block(model=LUNA, seeds=seeds, attempts=1, role="card"))


def _stored_at_this_version() -> dict[str, bytes]:
    """The stored card's files, with its one `package_version` and its one `verifiers_version` the
    installed ones.

    A card records the release that made it and the verifiers its runs went through, and both move
    with this tree, so the two are read from the install and every other byte is held."""
    from importlib.metadata import version

    files = _files(FIXTURE / CARD)
    for name, package in ((b"package_version", "poisson-tasks"),
                          (b"verifiers_version", "verifiers")):
        field = re.compile(rb'"' + name + rb'": "[^"]*"')
        assert len(field.findall(files["artifact.json"])) == 1
        assert not any(field.search(files[other]) for other in files if other != "artifact.json")
        files["artifact.json"] = field.sub(
            b'"' + name + b'": "' + version(package).encode() + b'"', files["artifact.json"])
    return files


def test_cp_c4_the_stored_card_is_what_the_helpers_make(tmp_path: Path) -> None:
    """Needs the extra (the helpers build the card's block through `card_run`).  Holds before
    the change and guards it: the card's bytes do not move, but for the two releases it names."""
    made = _make_card(tmp_path)
    assert _files(made) == _stored_at_this_version()


def test_cp_c4_the_generator_hashes_the_card_driver_expects_are_the_frozen_ones() -> None:
    """Needs the extra.  Holds before the change and guards it."""
    from poisson_tasks import card_run

    assert card_run.FROZEN_GENERATOR_HASH == BUILT_IN_HASH
    assert card_run.FROZEN_OWN_GENERATOR_HASH == OWN_TOOLS_HASH
