"""D2.6: the generator-0 cards as an archive, `card --published`, and the wheel (spec section 3.5,
ruling 11).

* The two generator-0 cards move from `calibration/<model>/` to `calibration/generator-0/<model>/`
  in the filing session's commit, the one that lands the version 2 cards.  Moved, every file is
  byte for byte what it was and each card still rebuilds from its records byte for byte.
* `cards.published()` lists the current cards (`calibration/<model>/`) and `cards.archived()` the
  archive; the bridge (`calibration/bridge/`) is in neither.  `card --published` lists the current
  cards first and the archive after them, under its own heading; `--json` carries the two as
  `cards` and `archive`.
* A version 2 card rebuilds from its own records byte for byte too, and a filed run's card is the
  run path's artifact (`card_run.build_artifact`), which is the reading's (`card_v2.build`).
* The wheel carries the current cards and the archive, and an install lists both.
* The archive renders through the same renderer as before, and `card --page` writes the page of
  the current cards, with nothing of the archive on it.

The move itself is the filing session's.  Here it is made in a copy (`d2_support.archive_layout`):
a folder laid out as `calibration/` will be, read by the package directly or as its `cards/`
data in a copy of the package (`d2_support.package_copy`).
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from poisson_tasks import calibration as cal
from poisson_tasks import cards
from tests.d2_support import (
    ARCHIVE,
    ARCHIVE_NAMES,
    ARCHIVE_SHA256,
    FOLDER,
    LUNA,
    NANO,
    REPO,
    archive_layout,
    card_folder,
    card_seeds,
    card_v2,
    cli_in,
    contains_multiset,
    design_records,
    facts,
    package_copy,
    v2_block,
)

SEEDS = card_seeds(10)


def small_card(where: Path, model: str = LUNA, role: str = "card") -> Path:
    records = design_records({"depth:d1": 8, "depth:d8": 3}, model=model, seeds=SEEDS,
                             attempts=1, default=5)
    return card_folder(where, records, v2_block(model=model, seeds=SEEDS, attempts=1, role=role))


@pytest.fixture(scope="module")
def layout(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """`calibration/` as the filing leaves it, with one current card: gpt-6-luna's."""
    root = archive_layout(tmp_path_factory.mktemp("d2-archive") / "calibration")
    small_card(root / FOLDER[LUNA])
    small_card(root / "bridge" / FOLDER[NANO], model=NANO, role="bridge")
    return root


def files(folder: Path) -> dict[str, bytes]:
    return {str(path.relative_to(folder)): path.read_bytes()
            for path in sorted(folder.rglob("*")) if path.is_file()}


# ---------------------------------------------------------------------------
# the listing
# ---------------------------------------------------------------------------


def test_published_lists_the_current_cards_and_archived_the_archives(layout: Path) -> None:
    """Bugs caught: the archive listed among the current cards, so `card --compare published`
    would default to it; the bridge listed as a published card; the archive not found at its
    new path."""
    current = cards.published(layout)
    assert [card.name for card in current] == ["gpt-6-luna"]
    assert [Path(card.folder) for card in current] == [layout / FOLDER[LUNA]]
    archived = cards.archived(layout)
    assert {card.name for card in archived} == ARCHIVE_NAMES
    assert {Path(card.folder) for card in archived} == {layout / "generator-0" / name
                                                        for name in ARCHIVE}
    every = [*current, *archived]
    assert not [card for card in every if "bridge" in Path(card.folder).parts]


def test_the_two_functions_read_the_checkout_as_it_stands() -> None:
    """Before the filing the two generator-0 cards are still at `calibration/<model>/` and there is
    no archive; after it they are the archive.  Either way no card is listed twice."""
    archive = REPO / "calibration" / "generator-0"
    current = {card.name for card in cards.published()}
    archived = {card.name for card in cards.archived()}
    if archive.is_dir():
        assert archived == ARCHIVE_NAMES
        assert not current & archived
    else:
        assert current == ARCHIVE_NAMES and archived == set()


# ---------------------------------------------------------------------------
# moved, byte for byte
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", ARCHIVE)
def test_a_moved_card_is_byte_for_byte_what_it_was_and_still_rebuilds(layout: Path, name: str
                                                                     ) -> None:
    moved = layout / "generator-0" / name
    original = REPO / "calibration" / name
    if not original.is_dir():
        original = REPO / "calibration" / "generator-0" / name
    assert files(moved) == files(original)
    assert hashlib.sha256((moved / "artifact.json").read_bytes()).hexdigest() in ARCHIVE_SHA256
    (card,) = [card for card in cards.archived(layout) if Path(card.folder) == moved]
    answer = cards.recompute(card)
    assert answer.identical is True
    assert answer.current is False
    assert answer.records == len((moved / "episodes.jsonl").read_text().splitlines())


# ---------------------------------------------------------------------------
# a version 2 card rebuilds
# ---------------------------------------------------------------------------


def test_a_version_2_card_rebuilds_byte_for_byte_and_is_current(layout: Path) -> None:
    (card,) = cards.published(layout)
    answer = cards.recompute(card)
    assert answer.identical is True
    assert answer.current is True
    stored = json.loads((layout / FOLDER[LUNA] / "artifact.json").read_text(encoding="utf-8"))
    assert json.loads(json.dumps(answer.artifact.as_dict())) == stored
    assert answer.records == len((layout / FOLDER[LUNA] / "episodes.jsonl").read_text()
                                 .splitlines())


@pytest.mark.parametrize("change", ["figure", "tally", "record"])
def test_a_version_2_card_that_no_longer_rebuilds_is_found(layout: Path, tmp_path: Path,
                                                           change: str) -> None:
    (card,) = cards.published(layout)
    copy = tmp_path / FOLDER[LUNA]
    shutil.copytree(card.folder, copy)
    assert cards.recompute(dataclasses.replace(card, folder=copy)).identical is True
    if change == "figure":
        text = (copy / "artifact.json").read_text(encoding="utf-8")
        stored = json.loads(text)
        row = stored["dials"]["depth"]["levels"][0]
        row["strict"] = round(row["strict"] + 0.001, 6)
        card_v2().write(stored, copy / "artifact.json")
    elif change == "tally":
        (copy / "tallies.json").write_text(json.dumps({"depth:d1": {"api_error": 1}}),
                                           encoding="utf-8")
    else:
        lines = (copy / "episodes.jsonl").read_text(encoding="utf-8").splitlines(keepends=True)
        (copy / "episodes.jsonl").write_text("".join(lines[1:]), encoding="utf-8")
    assert cards.recompute(dataclasses.replace(card, folder=copy)).identical is False


@pytest.mark.skipif(shutil.which("uv") is None, reason="the `null` harness launches through uv")
def test_a_filed_run_is_the_run_paths_artifact_and_rebuilds(
    tmp_path_factory: pytest.TempPathFactory, tmp_path: Path
) -> None:
    """A finished run of the smaller design on the fake (A2a's `c2_support.clean_run`): its
    artifact is the reading of its own block, records and tallies; filed, it is a published card
    that rebuilds byte for byte.  Bugs caught: the run folder's artifact built by other code than
    the published card's rebuild, or written in another format."""
    from tests.c2_support import card_run, clean_run

    folder = Path(clean_run(LUNA, tmp_path_factory)["folder"])
    artifact = card_run().build_artifact(folder)
    records = cal.read_records(folder / "records" / "episodes.jsonl")
    tallies = json.loads((folder / "records" / "tallies.json").read_text(encoding="utf-8"))
    assert artifact == card_v2().build(artifact["provenance"], records, tallies)
    assert artifact["card_version"] == 2 and "dials" in artifact
    card_run().write_artifact(folder)
    into = tmp_path / "calibration"
    filed = card_run().file_run(folder, into)
    (card,) = cards.published(into)
    assert Path(card.folder) == filed
    assert cards.recompute(card).identical is True


# ---------------------------------------------------------------------------
# card --published
# ---------------------------------------------------------------------------


def test_card_published_lists_the_current_cards_then_the_archive(layout: Path, tmp_path: Path
                                                                 ) -> None:
    pkg = package_copy(tmp_path, cards=layout)
    done = cli_in(pkg, ["card", "--published", "--json"], cwd=tmp_path)
    assert done.returncode == 0, done.stderr
    document = json.loads(done.stdout)
    assert set(document) == {"schema", "verdict", "sentence", "cards", "archive"}
    assert document["verdict"] == "ok"
    assert list(document["cards"]) == ["gpt-6-luna"]
    assert set(document["archive"]) == ARCHIVE_NAMES
    for entry in (*document["cards"].values(), *document["archive"].values()):
        assert set(entry) == {"identical", "current", "records"}
        assert entry["identical"] is True
    assert document["cards"]["gpt-6-luna"]["current"] is True
    assert not any(entry["current"] for entry in document["archive"].values())
    text = cli_in(pkg, ["card", "--published"], cwd=tmp_path)
    assert text.returncode == 0, text.stderr
    lines = text.stdout.splitlines()
    first = [i for i, line in enumerate(lines) if "gpt-6-luna" in line]
    later = [i for i, line in enumerate(lines) for name in ARCHIVE_NAMES
             if line.lstrip().startswith(name)]
    assert first and later and max(first) < min(later), text.stdout
    between = lines[max(first) + 1:min(later)]
    assert [line for line in between if line.strip()], "no heading between the two"
    one = cli_in(pkg, ["card", "--published", "qwen3-8b", "--json"], cwd=tmp_path)
    assert one.returncode == 0, one.stderr
    assert set(json.loads(one.stdout)["archive"]) == {"qwen3-8b"}


def test_card_published_on_the_checkout_says_where_each_card_is(monkeypatch: pytest.MonkeyPatch
                                                                ) -> None:
    from tests.pv_support import invoke_json

    ran, document = invoke_json(["card", "--published"], monkeypatch)
    assert ran.code == 0 and set(document) == {"schema", "verdict", "sentence", "cards",
                                               "archive"}, ran
    if (REPO / "calibration" / "generator-0").is_dir():
        assert set(document["archive"]) == ARCHIVE_NAMES
    else:
        assert set(document["cards"]) == ARCHIVE_NAMES and document["archive"] == {}


# ---------------------------------------------------------------------------
# the wheel
# ---------------------------------------------------------------------------


def wheel_of(checkout: Path, into: Path) -> Path:
    done = subprocess.run(
        [sys.executable, "-c",
         "import sys; from hatchling.build import build_wheel; print(build_wheel(sys.argv[1]))",
         str(into)],
        cwd=checkout, capture_output=True, text=True, timeout=600, check=False)
    assert done.returncode == 0, done.stderr[-3000:]
    return into / done.stdout.strip().splitlines()[-1]


def test_the_wheel_carries_the_current_cards_and_the_archive(layout: Path, tmp_path: Path
                                                             ) -> None:
    """Built from a copy of the checkout whose `calibration/` is the filing's layout.  Bugs
    caught: the archive left out of the wheel or flattened into `cards/`; a file of it changed on
    the way; an install that lists the archive as current, or misses it."""
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    for name in ("pyproject.toml", "README.md", "LICENSE", "NOTICE", ".gitignore"):
        shutil.copy2(REPO / name, checkout / name)
    shutil.copytree(REPO / "src", checkout / "src",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.tiktoken"))
    shutil.copytree(layout, checkout / "calibration")
    wheel = wheel_of(checkout, tmp_path / "dist")
    with zipfile.ZipFile(wheel) as archive:
        carried = {name: archive.read(name) for name in archive.namelist()
                   if name.startswith("poisson_tasks/cards/")}
    wanted = {f"poisson_tasks/cards/{name}": data for name, data in files(layout).items()}
    assert carried == wanted
    assert any(name.startswith("poisson_tasks/cards/generator-0/") for name in carried)
    unpacked = tmp_path / "unpacked"
    with zipfile.ZipFile(wheel) as archive:
        archive.extractall(unpacked)
    encoding = REPO / "src" / "poisson_tasks" / "data" / "o200k_base.tiktoken"
    shutil.copy2(encoding, unpacked / "poisson_tasks" / "data" / encoding.name)
    listed = subprocess.run(
        [sys.executable, "-c",
         "import json; from poisson_tasks import cards; print(json.dumps("
         "[[c.name for c in cards.published()], sorted(c.name for c in cards.archived())]))"],
        cwd=tmp_path, env={**{k: v for k, v in os.environ.items() if not k.startswith(
            ("PYTHON", "POISSON_"))}, "PYTHONPATH": str(unpacked)},
        capture_output=True, text=True, timeout=300)
    assert listed.returncode == 0, listed.stderr
    current, archived = json.loads(listed.stdout.strip().splitlines()[-1])
    assert current == ["gpt-6-luna"] and set(archived) == ARCHIVE_NAMES


# ---------------------------------------------------------------------------
# the pages
# ---------------------------------------------------------------------------


def test_the_archive_renders_through_the_same_renderer(layout: Path) -> None:
    """The archive's page is `calibration.render_combined_document` over its cards: today the
    page the docs carry for them, `docs/calibration.md`, and after the filing
    `docs/calibration-generator-0.md`."""
    artifacts = [cards.recompute(card).artifact for card in cards.archived(layout)]
    page = cal.render_combined_document(artifacts)
    archived_page = REPO / "docs" / "calibration-generator-0.md"
    held = archived_page if archived_page.is_file() else REPO / "docs" / "calibration.md"
    assert page == held.read_text(encoding="utf-8")


def test_card_page_writes_the_current_cards_page_with_nothing_of_the_archive(
    layout: Path, tmp_path: Path
) -> None:
    pkg = package_copy(tmp_path, cards=layout)
    target = tmp_path / "page.md"
    done = cli_in(pkg, ["card", "--page", "--out", str(target)], cwd=tmp_path)
    assert done.returncode == 0, done.stderr
    page = target.read_text(encoding="utf-8")
    (card,) = cards.published(layout)
    document = card_v2().render(json.loads((Path(card.folder) / "artifact.json").read_text()))
    assert contains_multiset(facts(page), facts(document)) == []
    # The archive's own: its open model, and the distractor dial, which only it measured.  (The
    # bridge's section may name the archive's gpt-5-nano card, which its check reads.)
    assert "Qwen3-8B" not in page and "qwen3-8b" not in page
    assert "distractor:" not in page
