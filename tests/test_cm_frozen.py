"""No task moves by accident: the files every task id is hashed from, the task lines `generate`
prints and the published cards are generator 4's (the package's default generator version),
frozen as tests.

Three hashes reach every task id, each computed over file bytes: the built-in generator hash over
`tasks.py`, `surface.py` and `knobs.py`; the own-tools generator hash over the fourteen modules
`own.generator.HASHED_MODULES` names; and the engine hash over the vocabulary table
`data/vocabulary-v2.json`, which every built-in bundle carries into its task id.  A patch on the
0.4 line keeps every one of those files byte for byte at 0.4.4's.  On this branch generator 4
changed five of them on purpose (`tasks.py`, `surface.py`, `knobs.py`, `own/generator.py`,
`own/simulator.py`), so the literals below are generator 4's: a change to any of the files, the
task lines or the published cards that is not made on purpose fails one of these tests, and one
made on purpose re-pins them in the same change.

- G2.1: the fourteen hashed modules and the vocabulary table hold generator 4's bytes (their
  SHA-256, written here as literals), and the engine hash is the one 0.4.4 and generator 4
  share;
- G2.2: `generate --arm depth:d1 --tasks-per-level 2 --print` on the built-in tasks, and
  `generate --print` on the acme-support MCP tool list with its two flows, print generator 4's
  lines byte for byte (`tests/fixtures/cm/`, each made with generator 4; they differ from 0.4.4's
  only in `task_id`, `generator_hash` and the pinned hash, N12);
- G2.3: `card --published` reads both published cards as at 0.4.4: the same verdicts, and the
  document with the archive of earlier generators' cards (empty until the new cards are filed);
  each card rebuilt from its records gives the committed artifact's bytes.

These hold today and guard the release: a change to a hashed file, or to anything that shapes a
task line or a published card, fails one of them.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from tests.fd5_support import World, invoke, world

__all__ = ["world"]

REPO = Path(__file__).resolve().parents[1]
PACKAGE = REPO / "src" / "poisson_tasks"
FIXTURES = Path(__file__).with_name("fixtures") / "cm"
PROG = "poisson-tasks"

RELEASED_BYTES = {
    "__init__.py": "aa9e3358ffcb7de3ddaf015def386921e961ddc0d35d71220d546cbc68b6c303",
    "engine.py": "5ae0ae984b960cf52fe9691141ff05f63a2df33bdcbcc767330c0f0177aaa725",
    "knobs.py": "48b83261df1e4a3d226d16fa96932f91b2fb44ea5d84173ed15d2b2e0baef910",
    "own/__init__.py": "09793180c0cbdb0ea7165e60ea3ea5fdbeb55bda6d2eb67412ac368a41faa1dd",
    "own/_readers.py": "412e7342bea94c6c9a2459606edeb8b3680258ed1ddfebc5db5373f69d3a7fd7",
    "own/_schema.py": "dac53fda488024e157773ddd327b54a120b23d767e780a4cc7e43f0b8a3f1683",
    "own/_server.py": "3eb5b30519a83b37b5ba8f1b7106203ff97cf08be6c27a9a125d548821b01884",
    "own/_types.py": "1936a7563e78da8a2a03e913c8a22b7af9890a3ad2bbbb2b5324bf179d0cf728",
    "own/generator.py": "8b6d898ff60431218281dac659df0cd67f3c1aa035048b4b7fcd63e3b7a59b51",
    "own/simulator.py": "5a4ed9d0efc4ae6838ad603b2bac98daa0112e9b12879ed8c89ff42ff1b55f82",
    "own/verdict.py": "eb543fc1b5d4c9db91f31ab700cd3971c73c4dab4298fc869b1f4e27a0646196",
    "surface.py": "cbbc9f6b526464e4610c855b6f18d76a199b1dd50f35be3526805fd94f84a15d",
    "tasks.py": "5b45ffc72da1d5183ec5760d4f89a7f995a87a493b85adeaa2000d9b11a09e51",
    "tokenizer.py": "48f251001885588962ca7e48837cb83d721c9b5fc2717b243abd1137361fce10",
    "data/vocabulary-v2.json": "9f3a8c4f4711574e947ec8b3396ff552c9b7aa730fbb5d565db4f10776653037",
}
"""Each file's SHA-256 with generator 4 (`shasum -a 256 src/poisson_tasks/<path>`).  At v0.4.4
five differ: the generator change to the spread dial's answers moved them."""

ENGINE_HASH = "03ade70a2fb8c7dbd9369fef45f1e3dac9b409b8965cdf79ad372a80a5ab640c"
"""`engine.engine_hash(engine.EngineSpec.load())`, as at v0.4.4."""

PUBLISHED = {
    "gpt-5-nano": ("gpt-5-nano-2025-08-07",
                   "40446353be3f9b4f349df674245e29029188ebee3b66936c1b5b9d4e31a7d6de"),
    "qwen3-8b": ("qwen3-8b-b968826d",
                 "a595d8b1bb4246162e94ec47cd81e026723f69337880fa30ab346e6800343361"),
}
"""Each published card's folder and its `artifact.json`'s SHA-256 at v0.4.4."""

PUBLISHED_DOCUMENT = {
    "schema": "poisson-tasks.card/1",
    "verdict": "ok",
    "sentence": "every published card rebuilds from its records byte for byte",
    "cards": {
        "gpt-5-nano": {"identical": True, "current": False, "records": 4200},
        "qwen3-8b": {"identical": True, "current": False, "records": 4200},
    },
    "archive": {},
}
"""`card --published --json`: v0.4.4's document, and the archive, empty until the new cards are
filed."""

PUBLISHED_TEXT = [
    "ok  every published card rebuilds from its records byte for byte",
    "  gpt-5-nano  rebuilds byte for byte from 4,200 records · not current: this install's "
    "generator differs from the card's",
    "  qwen3-8b    rebuilds byte for byte from 4,200 records · not current: this install's "
    "generator differs from the card's",
]
"""`card --published` in the plain style at v0.4.4."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# G2.1
# ---------------------------------------------------------------------------


def test_cm_g2_1_the_hashed_files_are_the_released_bytes() -> None:
    """The fourteen modules the own-tools generator hashes (the built-in generator's three among
    them) and the vocabulary table the engine hash reads hold generator 4's bytes."""
    from poisson_tasks.own import generator

    paths = set()
    for name in generator.HASHED_MODULES:
        relative = name.removeprefix("poisson_tasks").lstrip(".").replace(".", "/")
        paths.add(f"{relative}/__init__.py".lstrip("/") if (PACKAGE / relative).is_dir()
                  else f"{relative}.py")
    assert paths | {"data/vocabulary-v2.json"} == set(RELEASED_BYTES), sorted(
        paths ^ set(RELEASED_BYTES))
    moved = {path: sha256((PACKAGE / path).read_bytes()) for path in RELEASED_BYTES
             if sha256((PACKAGE / path).read_bytes()) != RELEASED_BYTES[path]}
    assert moved == {}, f"changed: {sorted(moved)}"


def test_cm_g2_1_the_built_in_generator_hashes_three_of_them() -> None:
    from poisson_tasks import tasks

    assert set(tasks._GENERATOR_MODULES) == {"tasks.py", "surface.py", "knobs.py"}
    assert set(tasks._GENERATOR_MODULES) <= set(RELEASED_BYTES)


def test_cm_g2_1_the_engine_hash_is_the_released_one() -> None:
    from poisson_tasks import engine

    assert engine.engine_hash(engine.EngineSpec.load()) == ENGINE_HASH


# ---------------------------------------------------------------------------
# G2.2
# ---------------------------------------------------------------------------


def test_cm_g2_2_generate_print_on_the_built_in_tasks_is_the_released_lines(
    world: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran = invoke(["generate", "--arm", "depth:d1", "--tasks-per-level", "2", "--print"],
                 prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    expected = (FIXTURES / "built-in-depth-d1-2.jsonl").read_text(encoding="utf-8")
    assert ran.out == expected
    assert sorted(p.name for p in world.work.iterdir()) == []


def test_cm_g2_2_generate_print_on_your_own_tools_is_the_released_lines(
    world: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The settings file `init` wrote at 0.4.4 for the acme-support MCP tool list, with its two
    flows and two tasks a level, read as it is, gives generator 4's lines."""
    shutil.copy2(FIXTURES / "own" / "tasks.toml", world.work / "tasks.toml")
    shutil.copy2(Path(__file__).with_name("fixtures") / "o1" / "acme-mcp-tools-list.json",
                 world.work / "tools.json")
    ran = invoke(["generate", "--print"], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    expected = (FIXTURES / "own-acme-mcp.jsonl").read_text(encoding="utf-8")
    assert ran.out.count("\n") == expected.count("\n") == 6
    assert ran.out == expected


# ---------------------------------------------------------------------------
# G2.3
# ---------------------------------------------------------------------------


def test_cm_g2_3_each_published_card_rebuilds_to_the_released_bytes() -> None:
    from poisson_tasks import calibration, cards

    found = {card.name: card for card in cards.published()}
    assert sorted(found) == sorted(PUBLISHED)
    for name, (folder, digest) in PUBLISHED.items():
        card = found[name]
        assert card.folder.name == folder
        assert sha256((card.folder / "artifact.json").read_bytes()) == digest, name
        rebuilt = cards.recompute(card)
        assert rebuilt.identical and not rebuilt.current and rebuilt.records == 4200, name
        assert sha256(calibration._artifact_text(rebuilt.artifact).encode("utf-8")) == digest


def test_cm_g2_3_card_published_says_what_it_said(
    world: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ran = invoke(["card", "--published", "--json"], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    assert json.loads(ran.out) == PUBLISHED_DOCUMENT
    ran = invoke(["card", "--published", "--plain"], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    assert [line.rstrip() for line in ran.out.splitlines() if line.strip()] == PUBLISHED_TEXT
