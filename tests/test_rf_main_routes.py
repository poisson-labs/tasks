"""A refusal under `--json` prints one document, on the routes 0.5.0's work adds to a refusal site.

`tests/test_rf_walk.py` walks every `raise Refusal` in `src/poisson_tasks/cli/` once, from one
start each.  0.5.0's work reaches three of those sites from starts the walk does not make:

- a settings file naming a built-in generator version the package has left (`"3"`, `"2"` or
  `"1"`), which `config.resolve` refuses and `_common.resolve` raises as the verb's refusal;
- the same on your own tools with `own-3`, the label 0.5.0's generator left;
- `card --page` over version 2 cards onto a page that is already there, where `_page_v2`
  refuses the overwrite through `_common.refuse_overwrite`.

Each is held to the walk's three checks: under `--json` the call exits 1 and prints the verb's
document with the verdict `refused`, the `error:` line's text as its `sentence` and the `next:`
lines' commands as its `next` (I14.1); without `--json` it exits the same and writes the same
stderr, and nothing on stdout (I14.3); and the two runs write the same files, which is none
(I14.7).
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from tests.fd4_support import fd4_runs
from tests.fd5_support import World, bare_package, json_keys, next_commands, strict_json, world
from tests.rf_support import (
    Row,
    RowWorld,
    expected_writes,
    offline_plan_file,
    own_file,
    run_row,
    schema_of,
    site_held,
    written,
)
from tests.test_rf_walk import echoed_json_out, the_error

__all__ = ["bare_package", "fd4_runs", "world"]


def _label(value: str) -> Any:
    """Set `[tasks] generator_version` in the row's settings file to `value`."""

    def put(path: Path) -> None:
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines(keepends=True)
        edited = [f'generator_version = "{value}"\n'
                  if line.lstrip("# ").startswith("generator_version =") else line
                  for line in lines]
        assert edited != lines, text
        path.write_text("".join(edited), encoding="utf-8")

    return put


def _built_in_label(value: str) -> Any:
    def prepare(rw: RowWorld) -> None:
        offline_plan_file(rw)
        _label(value)(rw.work / "tasks.toml")

    return prepare


def _own_label(value: str) -> Any:
    def prepare(rw: RowWorld) -> None:
        own_file(rw)
        _label(value)(rw.work / "tasks.toml")

    return prepare


ROWS = [
    Row("_common.py:resolve#1", "generate", ("generate",),
        'built-in generator_version "3", which 0.5.0 left', prepare=_built_in_label("3")),
    Row("_common.py:resolve#1", "run", ("run", "--dry-run"),
        'built-in generator_version "1"', prepare=_built_in_label("1")),
    Row("_common.py:resolve#1", "card", ("card",),
        'built-in generator_version "2"', prepare=_built_in_label("2")),
    Row("_common.py:resolve#1", "generate", ("generate",),
        'own tools at generator_version "own-3", which 0.5.0 left', prepare=_own_label("own-3")),
]
IDS = ["built-in-3-generate", "built-in-1-run", "built-in-2-card", "own-3-generate"]


@pytest.mark.parametrize("row", ROWS, ids=IDS)
def test_rf_main_a_retired_generator_label_is_one_document_under_json(
    row: Row, world: World, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest,
) -> None:
    pair = run_row(row, world, monkeypatch, request)
    text, data = pair.text, pair.json
    assert not site_held(row, data), (site_held(row, data), str(data))
    assert not site_held(row, text), (site_held(row, text), str(text))
    # I14.1
    assert data.code == 1, data
    document = strict_json(data.out)
    assert isinstance(document, dict), data.out
    assert json_keys(data.out)[:3] == ["schema", "verdict", "sentence"], data.out[:300]
    assert document["schema"] == schema_of(row.verb), document
    assert document["verdict"] == "refused", document
    sentence = the_error(data.err)
    assert document["sentence"] == sentence, (document, data.err)
    assert sentence.startswith("[tasks] generator_version is ") and "leave it unset" in sentence
    following = next_commands(data.err)
    if following:
        assert document.get("next") == following, (document, data.err)
    else:
        assert "next" not in document, document
    # I14.3
    assert text.code == data.code, (str(text), str(data))
    assert text.err == echoed_json_out(data.err), (text.err, data.err)
    assert text.out == "", text
    # I14.7
    assert pair.json.work == pair.text.work, written(pair.text.work, pair.json.work)
    assert pair.json.home == pair.text.home, written(pair.text.home, pair.json.home)
    assert written(pair.start_work, pair.json.work) == expected_writes(
        dataclasses.replace(row, writes=()), world.work, pair)
    assert written(pair.start_home, pair.json.home) == []


# ---------------------------------------------------------------------------
# card --page over version 2 cards
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def v2_package(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy of the package whose published cards are version 2 cards, made up (the layout the
    0.5.0 filing gives), so `card --page` takes `_page_v2`."""
    from tests import d2_tree
    from tests.d2_support import package_copy

    where = tmp_path_factory.mktemp("rf-main-v2")
    return package_copy(where, cards=d2_tree.build(where / "calibration"))


def test_rf_main_card_page_over_version_2_cards_onto_a_page_that_is_there(
    v2_package: Path, tmp_path: Path,
) -> None:
    from tests.d2_support import cli_in

    calls = {}
    for form in ("text", "json"):
        work = tmp_path / form
        work.mkdir()
        (work / "calibration.md").write_text("a page already here\n", encoding="utf-8")
        argv = ["card", "--page", *(["--json"] if form == "json" else [])]
        done = cli_in(v2_package, argv, cwd=work)
        assert (work / "calibration.md").read_text(encoding="utf-8") == "a page already here\n"
        assert sorted(p.name for p in work.iterdir()) == ["calibration.md"]
        calls[form] = done
    text, data = calls["text"], calls["json"]
    # I14.1
    assert data.returncode == 1, (data.stdout, data.stderr)
    document = json.loads(data.stdout)
    assert json_keys(data.stdout)[:3] == ["schema", "verdict", "sentence"], data.stdout
    assert document["schema"] == schema_of("card"), document
    assert document["verdict"] == "refused", document
    assert document["sentence"] == the_error(data.stderr), (document, data.stderr)
    assert "calibration.md" in document["sentence"], document
    assert document.get("next") == next_commands(data.stderr), (document, data.stderr)
    assert document["next"], document
    # I14.3
    assert text.returncode == 1, text.stderr
    assert text.stdout == "", text.stdout
    assert text.stderr == echoed_json_out(data.stderr), (text.stderr, data.stderr)
    # the control: from the same package with no page there, the page written is the version 2
    # page, so the refusal above is `_page_v2`'s
    clean = tmp_path / "clean"
    clean.mkdir()
    made = cli_in(v2_package, ["card", "--page"], cwd=clean)
    assert made.returncode == 0, made.stderr
    from poisson_tasks.cli._card import PAGE_TITLE

    first = (clean / "calibration.md").read_text(encoding="utf-8").splitlines()[0]
    assert first == f"# {PAGE_TITLE}", first
