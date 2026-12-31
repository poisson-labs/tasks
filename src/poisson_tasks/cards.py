"""The published cards: the calibration cards that ship with the package, by name.

A published card is named by its model's short name (`gpt-5-nano`, `qwen3-8b`), never by the
folder its records are kept in.  `recompute` rebuilds a card from its own records under the
provenance it recorded and says whether that gives the committed artifact byte for byte, and
whether the card is current for this install.  `tests/test_fd4_published.py` says what each name
does.

**Where the cards are.**  In an installed package, `poisson_tasks/cards/<folder>/`: the wheel
maps the repository's `calibration/` folder there (hatch's `force-include`), so the checkout's
layout and its tests are as they were.  In a checkout there is no `cards/` folder beside this
module, and the cards are read from the checkout's `calibration/` folder, beside the package's
source.  The estimate (`runs.estimate`) asks `published()` too.  An install with neither has no
published card: `published()` is empty, and nothing that reads the cards refuses on its account.

**This module and the data folder share a name, and cannot collide.**  `poisson_tasks/cards.py`
is a module and `poisson_tasks/cards/` is a folder of data.  Python gives the name to the module
as long as the folder holds no `__init__.py`: a folder without one is only a namespace, and a
module of the same name beside it takes the import.  So the data folder holds no Python file at
all, and `tests/test_fd6_wheel.py` holds that on the built wheel (no `.py` under `cards/`), runs
the import from the unpacked wheel, and shows on a toy package that an `__init__.py` in the
folder would take the name from the module.  A card's folder is named by its model and is never
imported.

**The archive and the bridge.**  From 0.5.0 the cards read from `<root>/<folder>/` are the
current ones, measured on the current generator.  The cards measured on generator 0 are kept in
`<root>/generator-0/<folder>/` (`archived()`), and gpt-5-nano's last run on the new design in
`<root>/bridge/<folder>/` (`bridge()`).  `published()` lists neither.

**A card's folder** holds `episodes.jsonl` (its records), `artifact.json` (the committed
artifact) and, when the run kept one, `tallies.json`: the instrument tally per arm id, which the
rebuild needs because a resume re-ran what failed and the records alone under-count.
"""

from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from poisson_tasks import _card_shape

if TYPE_CHECKING:
    from poisson_tasks.calibration import Artifact

__all__ = ["ARCHIVE", "BRIDGE", "PUBLISHED_GENERATOR_VERSION", "PublishedCard", "Recomputed",
           "TALLIES_FILE", "archived", "bridge", "published", "recompute"]

PUBLISHED_GENERATOR_VERSION = "0"
"""The generator version both published cards were measured at.  The cards' files carry no label
of their own, so this is the one place it is held: the export's note and the Prove example read
it here."""

TALLIES_FILE = "tallies.json"
"""A card folder's instrument tally, per arm id, when its run kept one."""
ARCHIVE = "generator-0"
"""The folder, beside the current cards' folders, that holds the archive: the cards measured on
generator 0, kept as they were measured and never the default for a comparison."""
BRIDGE = "bridge"
"""The folder that holds the bridge record: gpt-5-nano's last run, on the version 2 design.  It
is no published card, and neither `published` nor `archived` lists it."""

_DATED = re.compile(r"-\d{4}-\d{2}-\d{2}$")
"""A dated snapshot's suffix (`gpt-5-nano-2025-08-07`), which the short name drops."""


@dataclasses.dataclass(frozen=True)
class PublishedCard:
    """A published card: its short name and the folder that holds its records and artifact."""

    name: str
    folder: Path


@dataclasses.dataclass(frozen=True)
class Recomputed:
    """A published card recomputed: whether the rebuilt artifact is the committed one byte for
    byte, whether the card is current for this install, how many records it was rebuilt from,
    and the rebuilt artifact."""

    identical: bool
    current: bool
    records: int
    artifact: Artifact


def _root() -> Path:
    """Where the published cards are read from: `cards/` inside an installed package, else the
    checkout's `calibration/` folder beside the package's source."""
    package = Path(__file__).resolve().parent
    shipped = package / "cards"
    if shipped.is_dir():
        return shipped
    return package.parents[1] / "calibration"


def _short(model: str) -> str:
    """A model's short name: its id without a revision, an organisation prefix or a dated
    snapshot's suffix, in lower case.  `gpt-5-nano-2025-08-07` is `gpt-5-nano`; `Qwen/Qwen3-8B`
    is `qwen3-8b`."""
    name = model.split("@", 1)[0].rsplit("/", 1)[-1].lower()
    return _DATED.sub("", name) or name


def published(root: Path | None = None) -> tuple[PublishedCard, ...]:
    """Every published card, by its model's short name, from `root` or where the cards are
    read from by default.  Two cards whose models share a short name are refused in one line,
    since a name must say which card it is."""
    base = Path(root) if root is not None else _root()
    out: list[PublishedCard] = []
    for artifact in sorted(base.glob("*/artifact.json")):
        stored = json.loads(artifact.read_text(encoding="utf-8"))
        out.append(PublishedCard(name=_short(str(stored["provenance"]["models"][0]["id"])),
                                 folder=artifact.parent))
    names = [card.name for card in out]
    for name in sorted(set(names)):
        if names.count(name) > 1:
            folders = ", ".join(card.folder.name for card in out if card.name == name)
            raise ValueError(f"two published cards share the name {name!r}: {folders}")
    return tuple(out)


def archived(root: Path | None = None) -> tuple[PublishedCard, ...]:
    """The archive's cards, by their models' short names: those in `<root>/generator-0/`, from
    `root` or where the cards are read from by default.  Empty where there is no archive."""
    base = (Path(root) if root is not None else _root()) / ARCHIVE
    return published(base) if base.is_dir() else ()


def bridge(root: Path | None = None) -> tuple[PublishedCard, ...]:
    """The bridge record, by its model's short name: what is in `<root>/bridge/`.  It is
    listed here and nowhere else, since it is no published card."""
    base = (Path(root) if root is not None else _root()) / BRIDGE
    return published(base) if base.is_dir() else ()


def recompute(card: PublishedCard) -> Recomputed:
    """`card` rebuilt by `_recomputed`.  An artifact or a tally damaged by hand, so that a key holds
    another kind of value than a card's, is a `ValueError` that names the key."""
    try:
        return _recomputed(card)
    except (ArithmeticError, AttributeError, LookupError, TypeError, ValueError):
        damaged = _card_shape.damaged(Path(card.folder))
        if damaged is None:
            raise
        raise ValueError(damaged) from None


def _recomputed(card: PublishedCard) -> Recomputed:
    """`card` rebuilt from its records, under the provenance its `artifact.json` recorded and
    with its tally, and compared byte for byte with that file as it was written.  A card of the
    first design is rebuilt by `calibration.build_artifact` and a version 2 card by
    `card_v2.build`.  `current` is the card's stale line read the other way: the generator its
    run recorded, else its block's, against this install's.  A card whose files no longer give
    the same artifact is not identical; a cell its records now refuse (over a gate, or two
    models in one) is the rebuild's own `ValueError`."""
    # Imported here, not at the top: `calibration` loads the tokenizer file when it is imported,
    # and `published()` must list the cards' names without it (`card --help`).
    from poisson_tasks import calibration

    folder = Path(card.folder)
    committed = (folder / "artifact.json").read_text(encoding="utf-8")
    stored = json.loads(committed)
    schema = calibration.stored_schema(stored)
    records = calibration.read_records(folder / calibration.RECORDS_FILE)
    if stored.get("card_version") == 2:
        from poisson_tasks import card_v2

        held = folder / TALLIES_FILE
        rebuilt = card_v2.build(
            stored["provenance"], records,
            json.loads(held.read_text(encoding="utf-8")) if held.exists() else {},
        )
        return Recomputed(
            identical=card_v2.text(rebuilt) == committed,
            current=str(stored["provenance"]["generator_hash"])
            == calibration._package_generator_hash(),
            records=len(records),
            artifact=card_v2.Card(rebuilt),
        )
    cells: dict[tuple[str, str], list[calibration.EpisodeRecord]] = {}
    for record in records:
        cells.setdefault((record.arm_id, record.model), []).append(record)
    tallies_path = folder / TALLIES_FILE
    tallies = json.loads(tallies_path.read_text(encoding="utf-8")) if tallies_path.exists() else {}
    tallies.pop("schema", None)
    artifact = calibration.build_artifact(
        cells, calibration.Provenance(**stored["provenance"]),
        tally={key: dict(tallies.get(key[0], {})) for key in cells}, schema=schema,
    )
    return Recomputed(
        identical=calibration._artifact_text(artifact) == committed,
        current="stale" not in calibration.card_claims(artifact).flags,
        records=len(records),
        artifact=artifact,
    )
