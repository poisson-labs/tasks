"""No promise that a later release measures the cards again, frozen as tests.

The package's printed lines and its docs said that a later release measures the published cards,
and some dials, again.  Nothing promises that any more: a card from your run cannot be read
beside the published cards because the generators differ, and that is all it says.  The two
printed sentences are main's, word for word.

- I6.1: no file under `src/`, nor `README.md` or `docs/`, says "later release measures" or
  "measures them again" (case aside, lines joined); the CHANGELOG keeps its history;
- I6.2: the line on a run's card that cannot be read beside the published cards, and `init`'s
  note on a model with a published card, are main's sentences exactly; a card made from the
  stored 0.4.2 run carries the first;
- I6.3: `card --check` on the stored 0.4.2 run's card still passes: its stored line is its own
  record;
- I6.4: the published cards rebuild to their bytes (`tests/test_cm_frozen.py`, G2.3);
- I6.5: the two dial tables, in `README.md` and `docs/knobs-and-arms.md`, are 0.4.4's row for
  row (`tests/fixtures/cm/dial-tables.json`, read at v0.4.4): the four dials the probe measured
  keep their figures and their label "Available · retested in v2".  The five it did not measure
  said "Not measured on any model yet" there; after 0.6.1 they say "Measured once, unpublished,
  on a model since shut down", in the fixture too.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from tests.fd5_support import World, invoke, world

__all__ = ["world"]

REPO = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).with_name("fixtures")
PROG = "poisson-tasks"

CARD_LINE = ("It cannot be read beside the published cards: the generators differ, so its tasks "
             "are not the tasks they measured.")
INIT_NOTE = ("This one has a published card. It was measured on an earlier build of the "
             "generator, so a card from your run cannot be read beside it.")
PROMISES = ("later release measures", "measures them again")


def _flat(text: str) -> str:
    return " ".join(text.split()).lower()


def _read_by_people() -> list[Path]:
    files = [REPO / "README.md", *sorted((REPO / "docs").rglob("*.md"))]
    files += [path for path in sorted((REPO / "src").rglob("*"))
              if path.is_file() and path.suffix in (".py", ".md", ".json", ".txt", ".toml")]
    return files


def test_cm_i6_1_nothing_a_user_reads_promises_a_later_release_measures_again() -> None:
    found = [f"{path.relative_to(REPO)}: {phrase!r}" for path in _read_by_people()
             for phrase in PROMISES if phrase in _flat(path.read_text(encoding="utf-8"))]
    assert found == [], found


def test_cm_i6_2_the_two_printed_sentences_are_mains() -> None:
    from poisson_tasks import calibration
    from poisson_tasks.cli import _init

    assert calibration._LINE_EARLIER_BUILD == CARD_LINE
    assert _init.PUBLISHED_NOTE == INIT_NOTE


def test_cm_i6_2_a_card_from_a_run_carries_the_new_line(
    world: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = world.work / "run"
    shutil.copytree(FIXTURES / "lr" / "run-0.4.2", run)
    ran = invoke(["card", "run", "--plain", "--force"], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    card = (run / "card" / "card.md").read_text(encoding="utf-8")
    for text in (ran.out, card):
        flat = " ".join(text.split())
        assert CARD_LINE in flat, flat[-2000:]
        assert "later release" not in flat


def test_cm_i6_3_card_check_on_the_stored_0_4_2_card_still_passes(
    world: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Holds today and guards it: the stored card is a record of what 0.4.2 printed."""
    run = world.work / "run"
    shutil.copytree(FIXTURES / "lr" / "run-0.4.2", run)
    stored = (run / "card" / "card.md").read_text(encoding="utf-8")
    assert "a later release measures them again" in " ".join(stored.split())
    ran = invoke(["card", "--check", "run/card", "--plain"], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    assert ran.first.startswith("ok  "), ran


@pytest.mark.parametrize("page", ["README.md", "docs/knobs-and-arms.md"])
def test_cm_i6_5_the_dial_table_is_the_released_one_row_for_row(page: str) -> None:
    released = json.loads((FIXTURES / "cm" / "dial-tables.json").read_text(encoding="utf-8"))[page]
    lines = (REPO / page).read_text(encoding="utf-8").splitlines()
    starts = [at for at, line in enumerate(lines) if line == released[0]]
    assert len(starts) == 1, f"{page}: the table's header is found {len(starts)} times"
    now = lines[starts[0]:starts[0] + len(released)]
    moved = [(old, new) for old, new in zip(released, now, strict=True) if old != new]
    assert moved == [], moved
    labels = [row for row in released if "Available · retested in v2" in row]
    unmeasured = [row for row in released if "Measured once, unpublished, on a model since shut down" in row]
    assert len(labels) == 4 and len(unmeasured) == 5, (len(labels), len(unmeasured))
