"""The verifiers taskset config for tasks on your own tools refuses what it cannot run.

`own.export.OwnTasksetConfig` carries the tool file's settings, the arm and the seeds.  Each of
these is a `ValueError` in one line when the config is made, naming the field and what it takes:

- **A repeated seed.**  One seed is one task, so two entries with one seed are two tasks with one
  key.
- **A misspelled strictness or split.**  A strictness that is not `strict` or `leaky` was judged
  as strict; a split is `eval` or `train`.
- **An arm with a field missing or a field too many**, which was a `TypeError` when the tasks
  were loaded.

The `task` config is derived from the arm when none is given, so a saved config shows the arm's
strictness and id.  Guards: a config that is right is made as before, a `task` given by the
caller is kept, and a config with no arm yet is still made and refused when its tasks are asked
for.
"""

from __future__ import annotations

import dataclasses
from typing import Any

import pytest

from tests.o2_support import arm, export


def config(**changes: Any) -> Any:
    given: dict[str, Any] = {"own": {"file": "x"}, "arm": dataclasses.asdict(arm("faults", 0)),
                             "seeds": [1, 2]}
    given.update(changes)
    return export().OwnTasksetConfig(**given)


def arm_with(**changes: Any) -> dict[str, Any]:
    return {**dataclasses.asdict(arm("faults", 0)), **changes}


def refusal(**changes: Any) -> str:
    with pytest.raises(ValueError) as refused:
        config(**changes)
    return str(refused.value)


def test_a_repeated_seed_is_refused_naming_the_seed() -> None:
    text = refusal(seeds=[404, 7, 404])
    assert "seed" in text and "404" in text, text


def test_a_misspelled_strictness_is_refused_naming_the_two_it_takes() -> None:
    text = refusal(arm=arm_with(strictness="leakey"))
    assert "strictness" in text and "leakey" in text, text
    assert "strict or leaky" in text, text


def test_a_misspelled_split_is_refused_naming_the_two_it_takes() -> None:
    text = refusal(arm=arm_with(split="dev"))
    assert "split" in text and "dev" in text, text
    assert "eval or train" in text, text


def test_an_arm_with_a_field_missing_is_refused_naming_it() -> None:
    text = refusal(arm={"knob": "faults"})
    assert "missing" in text and "level" in text and "strictness" in text, text


def test_an_arm_with_a_field_too_many_is_refused_naming_it() -> None:
    text = refusal(arm=arm_with(strictnes="leaky"))
    assert "strictnes" in text, text


def test_the_task_config_carries_the_arms_strictness_and_id() -> None:
    made = config(arm=dataclasses.asdict(arm("faults", 0, strictness="leaky")))
    assert (made.task.strictness, made.task.arm_id) == ("leaky", "faults:f0")


def test_a_task_config_the_caller_gives_is_kept() -> None:
    given = export().OwnTaskConfig(strictness="strict", arm_id="mine")
    assert config(task=given).task == given


def test_a_config_that_is_right_is_made_with_what_it_was_given() -> None:
    made = config()
    assert made.own == {"file": "x"} and made.seeds == [1, 2]
    assert made.arm == dataclasses.asdict(arm("faults", 0))
    assert made.arm_spec() == arm("faults", 0)


def test_a_config_with_no_arm_is_made_and_refused_when_its_arm_is_asked_for() -> None:
    made = export().OwnTasksetConfig(own={"file": "x"}, seeds=[1])
    with pytest.raises(ValueError):
        made.arm_spec()


def test_the_config_survives_a_trip_through_json() -> None:
    made = config(arm=dataclasses.asdict(arm("faults", 0, strictness="leaky")))
    again = export().OwnTasksetConfig.model_validate_json(made.model_dump_json())
    assert again == made
