"""An unexpected failure under `--json` prints the verb's document, on the routes 0.5.0 adds.

`tests/test_fx_json_failure.py` raises a failure in each of the seven verbs and inside one library
function for five of them.  0.5.0's work adds no verb; what it adds is code `card` alone reaches,
past the function that file replaces:

- `card --page` when the published cards are version 2 cards (`_page_v2`, through `card_v2.render`);
- `card --published` on a version 2 card (`cards.recompute`, through `card_v2.build`);
- `card --published` on the archive's cards, listed after the current ones;
- `card --check` on a version 2 card's folder (through `card_v2.build`);
- a run's own card, and `card --compare published`, both of which ask
  `calibration.beside_published` how the run stands beside the published cards;
- `card --compare published` on a run of your own tools beside a version 2 card
  (`_published_artifact`, through `card_v2.read`).

On each, a failure raised at that depth is held to the same checks as JF.1, JF.2 and JF.4: exit 3;
under `--json` one strict document on stdout with the verdict `stopped` and the `error:` line's
text as its `sentence`; without `--json` nothing on stdout and the same `error:` line.  The
traceback in the log names the route's own function, so a row that stopped reaching its route
fails.

The published cards are a folder made up for the test: the stored version 2 card of
`tests/fixtures/card_v2/` as the one current card, and the two shipped cards as the archive.  The
rows that start from a run need the verifiers extra (`tests/needs_verifiers.txt`).
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest

from tests.d2_support import ARCHIVE, REPO
from tests.fd4_support import RunFolders, fd4_runs
from tests.fd5_support import World, invoke, patch_everywhere, prog, world
from tests.pv_support import copy_run
from tests.test_fx_json_failure import (
    SENTINEL_TEXT,
    failure_line,
    logs_named,
    the_document,
    without_log,
)
from tests.test_o2_run import own_run

__all__ = ["fd4_runs", "own_run", "prog", "world"]

CURRENT = "gpt-6-luna"
V2_CARD = REPO / "tests" / "fixtures" / "card_v2" / CURRENT


@pytest.fixture
def published(world: World, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The published cards' folder for the test: one version 2 card and the archive."""
    from poisson_tasks import cards

    root = world.tmp / "published"
    shutil.copytree(V2_CARD, root / CURRENT)
    for name in ARCHIVE:
        shutil.copytree(REPO / "calibration" / name, root / cards.ARCHIVE / name)
    monkeypatch.setattr(cards, "_root", lambda: root)
    assert [card.name for card in cards.published()] == [CURRENT]
    assert len(cards.archived()) == len(ARCHIVE)
    return root


def fails(*args: Any, **kwargs: Any) -> Any:
    raise RuntimeError(SENTINEL_TEXT)


def held(argv: list[str], route: str, prog: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """`argv` fails inside `route`: the document under `--json`, the `error:` line without it."""
    ran = invoke([*argv, "--json"], prog=prog, monkeypatch=monkeypatch)
    line = failure_line(ran, prog)
    the_document(ran, "card", line)
    assert ran.err_lines == [line], ran
    (log,) = logs_named(line)
    trace = log.read_text(encoding="utf-8")
    assert f"in {route}\n" in trace, f"the failure was not raised inside {route}\n{trace}"
    plain = invoke(argv, prog=prog, monkeypatch=monkeypatch)
    plain_line = failure_line(plain, prog)
    assert plain.out == "", plain
    assert plain.err_lines == [plain_line], plain
    assert without_log(plain_line) == without_log(line), (plain_line, line)


# ---------------------------------------------------------------------------
# the published cards
# ---------------------------------------------------------------------------


def test_card_page_over_version_2_cards(
    published: Path, prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_everywhere(monkeypatch, "poisson_tasks.card_v2", "render", fails)
    held(["card", "--page"], "_page_v2", prog, monkeypatch)
    assert list(world.work.iterdir()) == [], "no page is written"


def test_card_published_on_a_version_2_card(
    published: Path, prog: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_everywhere(monkeypatch, "poisson_tasks.card_v2", "build", fails)
    held(["card", "--published"], "_published", prog, monkeypatch)


def test_card_published_on_the_archive(
    published: Path, prog: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import cards

    rebuild = cards.recompute
    rebuilt: list[str] = []

    def fails_on_the_archive(card: Any) -> Any:
        if Path(card.folder).parent.name == cards.ARCHIVE:
            raise RuntimeError(SENTINEL_TEXT)
        rebuilt.append(card.name)
        return rebuild(card)

    patch_everywhere(monkeypatch, "poisson_tasks.cards", "recompute", fails_on_the_archive)
    held(["card", "--published"], "_published", prog, monkeypatch)
    assert rebuilt == [CURRENT, CURRENT], "the current card was rebuilt first, in each call"


def test_card_check_on_a_version_2_card(
    prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copytree(V2_CARD, world.work / CURRENT)
    patch_everywhere(monkeypatch, "poisson_tasks.card_v2", "build", fails)
    held(["card", "--check", CURRENT], "_check_folder", prog, monkeypatch)


# ---------------------------------------------------------------------------
# a run's card beside the published cards
# ---------------------------------------------------------------------------


def test_a_runs_card_asks_how_it_stands_beside_the_published_cards(
    fd4_runs: RunFolders, prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = copy_run(fd4_runs["strict"].folder, world.tmp / "run")
    monkeypatch.setattr("poisson_tasks.cli._card._published_measured", lambda artifact: True)
    patch_everywhere(monkeypatch, "poisson_tasks.calibration", "beside_published", fails)
    held(["card", str(run), "--force"], "_beside_words", prog, monkeypatch)


def test_card_compare_published_on_a_run(
    fd4_runs: RunFolders, prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = copy_run(fd4_runs["strict"].folder, world.tmp / "run")
    patch_everywhere(monkeypatch, "poisson_tasks.calibration", "beside_published", fails)
    held(["card", str(run), "--compare", "published"], "_compare", prog, monkeypatch)
    assert not (run / "card" / "compare.md").exists(), "no comparison is written"


def test_card_compare_published_on_an_own_tools_run_beside_a_version_2_card(
    own_run: Any, published: Path, prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = copy_run(own_run.folder, world.tmp / "own-run")
    patch_everywhere(monkeypatch, "poisson_tasks.card_v2", "read", fails)
    held(["card", str(run), "--compare", "published"], "_published_artifact", prog, monkeypatch)
    assert not (run / "card" / "compare.md").exists(), "no comparison is written"
