"""LR.16, LR.17, LR.18 and LR.20: a card's two machine files say what they are, and nothing
published moves.

The invariants.
- **LR.16** a card `card` makes from a run holds `artifact.json` with
  `"schema": "poisson-tasks.artifact/1"` and `tallies.json` with
  `"schema": "poisson-tasks.tallies/1"`, every other key as 0.4.2 wrote it; `card --check` on it
  passes.
- **LR.17** the published cards' files are `v0.4.2`'s byte for byte; `card --published` rebuilds
  each byte for byte; a stored `artifact.json` with no schema rebuilds with none, and one with a
  schema rebuilds with the same.
- **LR.18** a card folder 0.4.2 wrote (no schema) reads and passes `card --check`; one whose
  schema is another name, or `poisson-tasks.artifact/2`, is refused, naming
  `poisson-tasks.artifact/1`, the schema this release reads.
- **LR.20** `export`'s `eval-*.json` are unchanged (they are verifiers' own input) and the
  `produced_by.json` beside them carries `poisson-tasks.produced-by/1`.

The 0.4.2 card is `tests/fixtures/lr/run-0.4.2/card/`, which 0.4.2 built from the run folder beside
it (a run of two tasks at depth 1 and 3 against the fixture model).  0.4.2's export of one plan
is `tests/fixtures/lr/export-0.4.2.json`, its output folder written `<out>`.  No model is called.

Retrofitted on main for generator 4, which moves the generator's hash and label on purpose: LR.16
compares the card's provenance without its generator hash, as it already did without the package
version, and LR.20 compares the export with `tests/fixtures/lr/export-g4.json`, the same plan's
export written by main before 0.4.3 was merged into it (its arms name generator `"4"`).

Shapes decided here
-------------------

**1. A schema'd file is written as the writer writes every artifact**: keys sorted, two spaces of
indent, one newline at the end, so `schema` sits among the other top-level keys by name.  A test
that needs a card with a schema makes it from the 0.4.2 card that way.

**2. A refused schema is exit 1 (refused, nothing written)**, its `error:` line naming
`poisson-tasks.artifact/1`.

**3. A rebuilt card's version is not compared**: `provenance.package_version` names the release
that built it, which moves at every release.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import World, cards, config, error_lines, invoke, prog, world
from tests.lr_support import ARTIFACT_SCHEMA, FIXTURES, REPO, TALLIES_SCHEMA, sha256

__all__ = ["prog", "world"]

RUN_042 = FIXTURES / "run-0.4.2"

PUBLISHED_AT_0_4_2 = {
    "calibration/gpt-5-nano-2025-08-07/artifact.json":
        "40446353be3f9b4f349df674245e29029188ebee3b66936c1b5b9d4e31a7d6de",
    "calibration/gpt-5-nano-2025-08-07/episodes.jsonl":
        "0f884a2929c015b26889c1be146093bae05fae1bf5ff860a2fe0c29b9fbddf39",
    "calibration/qwen3-8b-b968826d/artifact.json":
        "a595d8b1bb4246162e94ec47cd81e026723f69337880fa30ab346e6800343361",
    "calibration/qwen3-8b-b968826d/episodes.jsonl":
        "6fe757a079bb46b0a6c61a2c84cba2798fcddf2135d480a414647642d10d6b8d",
    "calibration/qwen3-8b-b968826d/tallies.json":
        "ccfcee0b91f82646bf45fecf21578a7e3972dff295302b7786ef4bf888f13440",
}
"""sha256 of every file of the published cards at `v0.4.2`."""


def written_as_the_writer_writes(document: dict[str, Any]) -> str:
    return json.dumps(document, indent=2, sort_keys=True) + "\n"


def card_042(into: Path) -> Path:
    """0.4.2's card folder, copied into `into`."""
    shutil.copytree(RUN_042 / "card", into)
    return into


def with_schema(folder: Path, schema: str) -> Path:
    path = folder / "artifact.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["schema"] = schema
    path.write_text(written_as_the_writer_writes(document), encoding="utf-8")
    return folder


def without_version(document: dict[str, Any]) -> dict[str, Any]:
    out = dict(document)
    out["provenance"] = {k: v for k, v in out["provenance"].items()
                         if k not in ("package_version", "generator_hash")}
    return out


# ---------------------------------------------------------------------------
# LR.16 (needs the extra: the card is built from a run's traces)
# ---------------------------------------------------------------------------


def test_lr_16_a_card_card_makes_names_its_two_machine_files_schemas(
    prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    import verifiers  # noqa: F401  (a card built from a run's traces needs the extra)

    folder = world.work / "runs" / "custom-fixture-reference"
    shutil.copytree(RUN_042, folder)
    shutil.rmtree(folder / "card")
    ran = invoke(["card", str(folder)], prog=prog, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    artifact = json.loads((folder / "card" / "artifact.json").read_text(encoding="utf-8"))
    tallies = json.loads((folder / "card" / "tallies.json").read_text(encoding="utf-8"))
    assert artifact["schema"] == ARTIFACT_SCHEMA
    assert tallies["schema"] == TALLIES_SCHEMA
    before = json.loads((RUN_042 / "card" / "artifact.json").read_text(encoding="utf-8"))
    assert without_version({k: v for k, v in artifact.items() if k != "schema"}) == (
        without_version(before))
    old_tallies = json.loads((RUN_042 / "card" / "tallies.json").read_text(encoding="utf-8"))
    assert {k: v for k, v in tallies.items() if k != "schema"} == old_tallies
    text = (folder / "card" / "artifact.json").read_text(encoding="utf-8")
    assert text == written_as_the_writer_writes(artifact)
    check = invoke(["card", "--check", str(folder / "card")], prog=prog, monkeypatch=monkeypatch)
    assert check.code == 0 and check.word == "ok", check


def test_lr_16_the_library_and_the_command_write_the_same_artifact(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    import verifiers  # noqa: F401

    from poisson_tasks import calibration

    folder = world.work / "run"
    shutil.copytree(RUN_042, folder)
    shutil.rmtree(folder / "card")
    made = calibration.card_from_run(folder)
    assert made.artifact is not None
    library = calibration.write_artifact(made.artifact, world.tmp / "artifact.json")
    assert json.loads(library.read_text(encoding="utf-8"))["schema"] == ARTIFACT_SCHEMA
    ran = invoke(["card", str(folder)], prog="poisson-tasks", monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    assert (folder / "card" / "artifact.json").read_bytes() == library.read_bytes()


# ---------------------------------------------------------------------------
# LR.17
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", sorted(PUBLISHED_AT_0_4_2))
def test_lr_17_the_published_cards_files_are_0_4_2s(path: str) -> None:
    assert sha256(REPO / path) == PUBLISHED_AT_0_4_2[path]


def test_lr_17_the_published_cards_are_the_whole_calibration_folder() -> None:
    found = sorted(str(p.relative_to(REPO)) for p in (REPO / "calibration").rglob("*")
                   if p.is_file())
    assert found == sorted(PUBLISHED_AT_0_4_2)


def test_lr_17_card_published_rebuilds_each_byte_for_byte(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = invoke(["card", "--published", "--json"], prog="poisson-tasks", monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    document = json.loads(ran.out)
    assert document["verdict"] == "ok", document
    rebuilt = document["cards"]
    assert sorted(rebuilt) == sorted(card.name for card in cards().published())
    assert all(entry["identical"] for entry in rebuilt.values()), rebuilt


def test_lr_17_a_published_card_rebuilt_has_no_schema() -> None:
    for card in cards().published():
        made = cards().recompute(card)
        assert made.identical, card.name
        rebuilt = json.loads(_text_of(made.artifact))
        assert "schema" not in rebuilt, card.name


def _text_of(artifact: Any) -> str:
    from poisson_tasks import calibration

    return str(calibration._artifact_text(artifact))


def test_lr_17_a_stored_artifact_rebuilds_with_the_schema_it_has_or_none(tmp_path: Path) -> None:
    plain = card_042(tmp_path / "plain")
    made = cards().recompute(cards().PublishedCard(name="plain", folder=plain))
    assert made.identical and "schema" not in json.loads(_text_of(made.artifact))
    named = with_schema(card_042(tmp_path / "named"), ARTIFACT_SCHEMA)
    made = cards().recompute(cards().PublishedCard(name="named", folder=named))
    assert made.identical, "a card with a schema does not rebuild byte for byte"
    assert json.loads(_text_of(made.artifact))["schema"] == ARTIFACT_SCHEMA


# ---------------------------------------------------------------------------
# LR.18
# ---------------------------------------------------------------------------


def test_lr_18_a_card_0_4_2_wrote_passes_card_check(
    prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = card_042(world.work / "card")
    assert "schema" not in json.loads((folder / "artifact.json").read_text(encoding="utf-8"))
    ran = invoke(["card", "--check", str(folder)], prog=prog, monkeypatch=monkeypatch)
    assert ran.code == 0 and ran.word == "ok", ran


def test_lr_18_a_card_with_this_releases_schemas_passes_card_check(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = with_schema(card_042(world.work / "card"), ARTIFACT_SCHEMA)
    tallies = json.loads((folder / "tallies.json").read_text(encoding="utf-8"))
    (folder / "tallies.json").write_text(
        written_as_the_writer_writes({"schema": TALLIES_SCHEMA, **tallies}), encoding="utf-8")
    ran = invoke(["card", "--check", str(folder)], prog="poisson-tasks", monkeypatch=monkeypatch)
    assert ran.code == 0 and ran.word == "ok", ran


@pytest.mark.parametrize("schema", ["poisson-tasks.artifact/2", "poisson-tasks.card/1",
                                    "poisson-prove.artifact/1", "artifact"])
def test_lr_18_a_card_of_another_schema_is_refused_naming_the_one_this_release_reads(
    schema: str, prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = with_schema(card_042(world.work / "card"), schema)
    listed = sorted(p.name for p in folder.iterdir())
    ran = invoke(["card", "--check", str(folder)], prog=prog, monkeypatch=monkeypatch)
    assert ran.code == 1, ran
    (line,) = error_lines(ran)
    assert ARTIFACT_SCHEMA in line, line
    assert sorted(p.name for p in folder.iterdir()) == listed


# ---------------------------------------------------------------------------
# LR.20 (needs the extra: export hands tasks to verifiers)
# ---------------------------------------------------------------------------


def test_lr_20_exports_files_are_unchanged_and_its_record_names_its_schema(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    import verifiers  # noqa: F401

    expected = json.loads((FIXTURES / "export-g4.json").read_text(encoding="utf-8"))
    made = config().config_from_init_args(list(expected["init_flags"]))
    (world.work / "tasks.toml").write_text(config().dump_config(made), encoding="utf-8")
    out = world.work / "out"
    ran = invoke(["export", "--to", "verifiers", "--out", str(out)], prog="poisson-tasks",
                 monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    got = {p.name: p.read_text(encoding="utf-8").replace(str(out), "<out>")
           for p in sorted(out.iterdir()) if p.name != "produced_by.json"}
    assert got == expected["files"]
    record = json.loads((out / "produced_by.json").read_text(encoding="utf-8"))
    assert record["schema"] == expected["produced_by_schema"] == "poisson-tasks.produced-by/1"
