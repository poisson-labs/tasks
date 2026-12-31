"""What the train split leaves as it was: a settings file that does not ask for it.

- A version 1 settings file gives the plan, the plan hash, the task ids, the names of files and
  folders, the printed lines and the documents it gave before there was a train split.
  `tests/fixtures/ts/kept.json` holds them for both kinds of tools, recorded before the feature
  was written; `tests/ts_support.py` says how.  One difference is allowed (retrofitted): an
  outcome's sentence says "The agent" where it said "The model" (`SAID_OF_THE_AGENT`).
- In a version 2 file no `split` and `split = "eval"` are the same settings, and nothing printed or
  written says a word about the split: no mark means eval, in every document there is.
- A card of test tasks has the page it had, byte for byte.
- The generators, the engine and the word lists are the ones of the release before, so a task's id
  and a published card stay what they were.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from tests import pb_support as pb
from tests import ts_support as ts
from tests.test_pb_kept import imports_of


SAID_OF_THE_AGENT = {
    "The model stopped with the record in a state that is not the goal.":
        "The agent stopped with the record in a state that is not the goal.",
    "The model used every model call it was allowed before it finished.":
        "The agent used every call it was allowed before it finished.",
    "The model reached the goal but also changed something the task did not ask for.":
        "The agent reached the goal but also changed something the task did not ask for.",
    "The model reached the goal and then kept changing the record past it.":
        "The agent reached the goal and then kept changing the record past it.",
    "The model wrote a tool call the harness could not read.":
        "The agent wrote a tool call the harness could not read."}
"""The sentences of the recorded output that name the agent now."""


def recorded_with_the_agents_sentences(case: str) -> dict[str, Any]:
    text = json.dumps(ts.recorded("kept.json")[case], ensure_ascii=False)
    for before, now in SAID_OF_THE_AGENT.items():
        text = text.replace(before, now)
    held: dict[str, Any] = json.loads(text)
    return held


@pytest.mark.parametrize("case", list(ts.KEPT))
def test_ts_02_a_version_1_file_gives_every_line_name_and_id_it_gave(
    case: str, tmp_path: Path
) -> None:
    """(guard)"""
    now = ts.kept_facts(case, tmp_path / "at", False)
    before = recorded_with_the_agents_sentences(case)
    assert list(now) == list(before)
    for what, held in before.items():
        assert now[what] == held, what


def through_every_command(case: str, folder: Path, split: str | None) -> dict[str, Any]:
    """A version 2 settings file on `case`'s tools, with the `split` given, through the recording's
    commands: the plan, what each command printed and every file but the settings file."""
    tools, _, dial, _ = ts.KEPT[case]
    levels = {"faults": (0, 1), "depth": (1, 2)}[dial]
    path = ts.settings(folder, "tasks.toml", {dial: levels}, seeds=range(1, 6), split=split,
                       tools=tools, version=2)
    held = {**pb.plan_facts(path), **ts.transcript(folder, ts.commands_of(case, False))}
    assert ("split" in held["files"].pop("tasks.toml")) == (split is not None)
    return held


@pytest.mark.parametrize("case", list(ts.KEPT))
def test_ts_03_no_split_and_the_eval_split_are_the_same_settings_and_neither_is_said(
    case: str, tmp_path: Path
) -> None:
    with ThreadPoolExecutor(2) as pool:
        without, asked = pool.map(lambda split: through_every_command(
            case, tmp_path / str(split), split), (None, "eval"))
    assert list(asked) == list(without)
    for what, held in without.items():
        assert asked[what] == held, what
        if what not in ("plan", "plan_hash"):
            assert "split" not in str(held), what
    for argv in ts.commands_of(case, False):
        assert without[" ".join(argv)]["code"] == ts.recorded("kept.json")[case][
            " ".join(argv)]["code"], argv


def test_ts_18_the_generators_the_engine_and_the_words_are_the_ones_of_the_release_before() -> None:
    """(guard)"""
    from poisson_tasks import calibration
    from poisson_tasks.engine import EngineSpec, engine_hash
    from poisson_tasks.own import generator

    assert {"own_generator_hash": generator.generator_hash(),
            "builtin_generator_hash": calibration._package_generator_hash(),
            "engine_hash": engine_hash(EngineSpec.load()),
            "vocabulary_hash": calibration._vocabulary_hash()} == ts.HASHES


def test_ts_15_the_page_of_a_card_of_test_tasks_has_the_bytes_it_had() -> None:
    """(guard)  The published cards' pages, recorded before there was a train split."""
    pages = ts.card_pages()
    assert len(pages) == 2
    assert pages == ts.recorded("card-pages.json")


TOUCHED = {f"poisson_tasks.{name}" for name in (
    "config", "agent_report", "calibration", "folder", "runs", "arms", "provenance", "cli")}
"""Every module the train split and `holdout` change, `cli` for all of its own."""


def test_ts_18_nothing_a_task_is_made_with_imports_a_module_this_touches() -> None:
    """(guard)"""
    from poisson_tasks.own.generator import HASHED_MODULES

    assert TOUCHED.isdisjoint(HASHED_MODULES)
    for module in HASHED_MODULES:
        reached = {".".join(name.split(".")[:2]) for name in imports_of(module)}
        assert not reached & TOUCHED, module
