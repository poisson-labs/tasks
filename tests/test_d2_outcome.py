"""D2.3 and D2.4: the measurement's outcome, rebuilt from the records with one command, and the
block it adds to `knob_status.json`.

* **D2.3** `python -m poisson_tasks.measurement analyze ROOT --into DIR` reads a `calibration/`
  folder (the current cards in `ROOT/<model>/`, the bridge in `ROOT/bridge/`, the archive in
  `ROOT/generator-0/`) and writes `outcome.json` and `outcome.md`.  The outcome comes from the
  records alone: run again it gives the same bytes, and `analyze ROOT --check DIR` says whether a
  filed outcome is what the records give (exit 0) or not (exit 4), writing nothing.
* **D2.4** The outcome's block for `knob_status.json`, `measured_0_5_0` (spec section 5.5): per
  dial and model, the status, the base and top arms with strict pass@1, every contrast with its
  Δ, interval and whether it met the rule, the reason for a "cannot tell", the generator hash and
  the run folder's name; the rule's text and its version; the bridge's statuses under a key of
  their own.  Added to the file, it leaves the probe's block, and every other byte before it, as
  they were: the probe's record is history and is never rewritten.

The folder is `tests/d2_tree.py`'s: made-up records for three current cards, the bridge and the
archive, with what each dial reads on each model chosen in advance (`d2_tree.SCENARIO`).
"""

from __future__ import annotations

import dataclasses
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from poisson_tasks import calibration as cal
from tests import d2_tree
from tests.d2_support import (
    BUILT_IN_HASH,
    CURRENT,
    FOLDER,
    LUNA,
    NANO,
    NINE,
    REPO,
    SHORT,
    STATUS_FILE,
    STATUSES,
    measurement,
)


@pytest.fixture(scope="module")
def tree(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return d2_tree.build(tmp_path_factory.mktemp("d2-tree") / "calibration")


@pytest.fixture(scope="module")
def outcome(tree: Path) -> dict[str, Any]:
    found = measurement().analyze(tree)
    assert isinstance(found, dict)
    return dict(found)


def command(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-m", "poisson_tasks.measurement", *args], cwd=REPO,
                          capture_output=True, text=True, timeout=1800)


# ---------------------------------------------------------------------------
# D2.3: the outcome
# ---------------------------------------------------------------------------


def test_the_outcome_names_the_rule_the_generator_and_the_three_current_cards(
    outcome: dict[str, Any]
) -> None:
    assert outcome["rule_version"] == "0.5.0"
    assert isinstance(outcome["rule"], str) and "0.15" in outcome["rule"]
    assert outcome["generator"] == BUILT_IN_HASH
    assert [entry["id"] for entry in outcome["models"]] == list(CURRENT)
    for entry in outcome["models"]:
        assert entry["name"] == SHORT[entry["id"]]
        assert entry["role"] == "card"
        assert entry["run"] == FOLDER[entry["id"]]
    assert NANO not in [entry["id"] for entry in outcome["models"]]


def test_every_dial_is_read_on_every_current_model_by_the_rule(outcome: dict[str, Any]) -> None:
    """Each entry is `read_dial` on that card's own records.  Bugs caught: a model's records read
    under another model's dial; the bridge's records counted among the current cards'; a dial
    left out."""
    assert set(NINE) <= set(outcome["knobs"])
    for model in CURRENT:
        records = d2_tree.records_of(model)
        for dial in NINE:
            found = outcome["knobs"][dial]["models"][model]
            expected = measurement().read_dial(dial, records, model=model, seeds=d2_tree.SEEDS,
                                               attempts=d2_tree.ATTEMPTS)
            assert found == json.loads(json.dumps(expected)), (dial, model)
            assert found["status"] in STATUSES


def test_each_dial_reads_as_the_scenario_has_it(outcome: dict[str, Any]) -> None:
    for dial, per_model in d2_tree.SCENARIO.items():
        for model, (status, reason) in per_model.items():
            found = outcome["knobs"][dial]["models"][model]
            assert (found["status"], found["reason"]) == (status, reason), (dial, model)


def test_a_dial_loses_experimental_only_by_section_5_5s_rule(outcome: dict[str, Any]) -> None:
    """Ruling 18: it moves on at least one of the three current models and is easier at its top on
    none.  Similarity moves on one; block moves on one and is easier at its top on another;
    arguments moves on the bridge alone; spread moves nowhere; timeouts is not run on one."""
    for dial, shipped in d2_tree.SHIPPED.items():
        assert outcome["knobs"][dial]["shipped"] is shipped, dial


def test_a_model_with_no_card_filed_is_not_run_on_every_dial(tmp_path: Path) -> None:
    """Spec section 5.4: a dial left without its pair on a model is "cannot tell (not run)" on that
    model.  A model whose card was never filed has no pair on any dial."""
    root = d2_tree.build(tmp_path / "calibration", models=(LUNA,), bridge=False)
    found = measurement().analyze(root)
    for dial in NINE:
        for model in CURRENT[1:]:
            entry = found["knobs"][dial]["models"][model]
            assert (entry["status"], entry["reason"]) == ("cannot tell", "not run"), (dial, model)
    assert found["bridge"] is None and found["replication"] is None


def test_one_command_writes_the_outcome_and_its_page(tree: Path, outcome: dict[str, Any],
                                                     tmp_path: Path) -> None:
    into = tmp_path / "out"
    done = command("analyze", str(tree), "--into", str(into))
    assert done.returncode == 0, done.stderr
    assert sorted(path.name for path in into.iterdir()) == ["outcome.json", "outcome.md"]
    assert json.loads((into / "outcome.json").read_text(encoding="utf-8")) == json.loads(
        json.dumps(outcome))
    assert (into / "outcome.md").read_text(encoding="utf-8") == measurement().render_outcome(
        outcome)


def test_run_again_the_command_gives_the_same_bytes(tree: Path, tmp_path: Path) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    for into in (first, second):
        assert command("analyze", str(tree), "--into", str(into)).returncode == 0
    for name in ("outcome.json", "outcome.md"):
        assert (first / name).read_bytes() == (second / name).read_bytes(), name


def test_check_says_whether_a_filed_outcome_is_what_the_records_give(tree: Path, tmp_path: Path
                                                                     ) -> None:
    """Bugs caught: a check that rebuilds nothing and passes; one that compares only the JSON; one
    that writes over the filed outcome; one blind to a record changed under it."""
    filed = tmp_path / "filed"
    assert command("analyze", str(tree), "--into", str(filed)).returncode == 0
    before = {path.name: path.read_bytes() for path in filed.iterdir()}
    assert command("analyze", str(tree), "--check", str(filed)).returncode == 0
    page = filed / "outcome.md"
    page.write_text(page.read_text(encoding="utf-8") + "\nedited by hand\n", encoding="utf-8")
    assert command("analyze", str(tree), "--check", str(filed)).returncode == 4
    assert page.read_text(encoding="utf-8").endswith("edited by hand\n")
    page.write_bytes(before["outcome.md"])
    changed = tmp_path / "changed"
    shutil.copytree(tree, changed)
    path = changed / FOLDER[LUNA] / "episodes.jsonl"
    rows = cal.read_records(path)
    flipped = next(i for i, row in enumerate(rows) if row.arm_id == "similarity:s3"
                   and not row.strict)
    rows[flipped] = dataclasses.replace(rows[flipped], strict=True, leaky=True, label="passed")
    cal.write_records(rows, path)
    assert command("analyze", str(changed), "--check", str(filed)).returncode == 4
    assert {path.name: path.read_bytes() for path in filed.iterdir()} == before


# ---------------------------------------------------------------------------
# D2.4: the block for knob_status.json
# ---------------------------------------------------------------------------


def test_the_measured_block_has_section_5_5s_shape(outcome: dict[str, Any]) -> None:
    block = measurement().status_block(outcome)
    assert block["rule_version"] == "0.5.0"
    assert block["rule"] == outcome["rule"]
    assert block["generator"] == BUILT_IN_HASH
    assert list(block["models"]) == list(CURRENT)
    for model, entry in block["models"].items():
        assert (entry["name"], entry["role"], entry["run"]) == (SHORT[model], "card",
                                                                FOLDER[model])
    assert set(NINE) <= set(block["knobs"])
    for dial in NINE:
        row = block["knobs"][dial]
        assert row["shipped"] is outcome["knobs"][dial]["shipped"], dial
        assert list(row["models"]) == list(CURRENT), dial
        for model, cell in row["models"].items():
            read = outcome["knobs"][dial]["models"][model]
            assert cell["status"] == read["status"] and cell["reason"] == read["reason"]
            assert cell["base"] == read["base"] and cell["top"] == read["top"]
            assert cell["generator"] == BUILT_IN_HASH
            assert cell["run"] == FOLDER[model]
            decided = [c for c in read["contrasts"] if c["role"] in ("decision", "control")]
            assert [(c["a"], c["b"], c["role"]) for c in cell["contrasts"]] == [
                (c["a"], c["b"], c["role"]) for c in decided]
            for mine, theirs in zip(cell["contrasts"], decided, strict=True):
                assert mine["delta"] == theirs["delta"]
                assert mine["interval"] == [theirs["low"], theirs["high"]]
                assert mine["meets"] is theirs["meets"]


def test_the_bridge_is_under_its_own_key_and_nowhere_else(outcome: dict[str, Any]) -> None:
    block = measurement().status_block(outcome)
    assert list(block["bridge"]["models"]) == [NANO]
    assert block["bridge"]["models"][NANO]["role"] == "bridge"
    found = block["bridge"]["knobs"]["arguments"]["models"][NANO]
    assert found["status"] == "moves"
    for row in block["knobs"].values():
        assert NANO not in row["models"]
    assert block["knobs"]["arguments"]["shipped"] is False


def test_written_into_the_status_file_the_block_leaves_every_byte_before_it(
    outcome: dict[str, Any], tmp_path: Path
) -> None:
    """Bugs caught: the probe's block rewritten (its keys re-ordered, its floats re-formatted, a
    status brought up to date); the file's other keys moved; the block added twice when written
    again; the package's own file touched."""
    package_bytes = STATUS_FILE.read_bytes()
    held = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    held.pop("measured_0_5_0", None)  # the file as the probe left it, before any filing
    copy = tmp_path / "knob_status.json"
    copy.write_text(json.dumps(held, indent=2) + "\n", encoding="utf-8")
    old_text = copy.read_text(encoding="utf-8")
    old = json.loads(old_text)
    measurement().write_status(outcome, copy)
    new_text = copy.read_text(encoding="utf-8")
    new = json.loads(new_text)
    assert old_text.endswith("\n}\n")
    assert new_text.startswith(old_text[: -len("\n}\n")]), "a byte before the new block moved"
    assert new == {**old, "measured_0_5_0": json.loads(json.dumps(
        measurement().status_block(outcome)))}
    assert new["probe"] == old["probe"] and new["knobs"] == old["knobs"]
    measurement().write_status(outcome, copy)
    assert copy.read_text(encoding="utf-8") == new_text
    assert STATUS_FILE.read_bytes() == package_bytes

