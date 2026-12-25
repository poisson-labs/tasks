"""`poisson-tasks holdout` on files and logs nobody's trainer meant to write: values of the wrong
kind, keys given twice, names that would break a line, and settings files that can no longer make
their tasks.  Each ends in one line that says what is wrong, and never as an unexpected failure.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest

from tests import ts_support as ts
from tests.fd5_support import Ran, World, strict_json, world

__all__ = ["world"]

LISTS = ["--train", "train.toml", "--validation", "val.toml", "--test", "test.toml"]


@pytest.fixture
def at(world: World, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A folder with a held-out file of three lists on payments, and their settings files."""
    ts.settings(world.work, "train.toml", {"faults": (0,)}, seeds=(1, 2), split="train",
                tools="payments")
    ts.settings(world.work, "val.toml", {"faults": (0,)}, seeds=(8, 9), split="train",
                tools="payments")
    ts.settings(world.work, "test.toml", {"faults": (1,)}, seeds=(1, 2), tools="payments")
    ran = ts.run(["holdout", *LISTS], monkeypatch)
    assert ran.code == 0, ran
    return world.work


def check(monkeypatch: pytest.MonkeyPatch, path: Path, *argv: str) -> Ran:
    return ts.run(["holdout", "--check", path.name, "--hash", ts.sha(path), *argv], monkeypatch)


def edited(at: Path, edit: Callable[[dict[str, Any]], Any]) -> Path:
    held = json.loads((at / "holdout.json").read_text(encoding="utf-8"))
    edit(held)
    (at / "edited.json").write_text(json.dumps(held), encoding="utf-8")
    return at / "edited.json"


def logged(at: Path, monkeypatch: pytest.MonkeyPatch, *lines: Mapping[str, Any] | str,
           path: Path | None = None, more: tuple[str, ...] = ()) -> Ran:
    text = [one if isinstance(one, str) else json.dumps(one) for one in lines]
    (at / "log.jsonl").write_text("\n".join(text) + "\n", encoding="utf-8")
    return check(monkeypatch, path or at / "holdout.json", "--log", "log.jsonl", *more)


GOOD = {"world": "payments", "arm": "faults:f0", "split": "train", "seed": 1, "trained": True}
NOT_ONE = "{} is not a held-out file this Poisson Tasks reads (poisson-tasks.holdout-file/1)"

WRONG_KIND: dict[str, Callable[[dict[str, Any]], Any]] = {
    "worlds is a list": lambda held: held.update(worlds=["payments"]),
    "a world is text": lambda held: held["worlds"].update(payments="payments"),
    "a world's tools is text": lambda held: held["worlds"]["payments"].update(tools="refund"),
    "a role is an object": lambda held: held.update(train={}),
    "a role is null": lambda held: held.update(validation=None),
    "a list is text": lambda held: held.update(test=["test"]),
    "a list's world is a list": lambda held: held["test"][0].update(world=["payments"]),
    "arms is text": lambda held: held["train"][0].update(arms="faults:f0"),
    "an arm is an object": lambda held: held["train"][0].update(arms=[{}]),
    "seeds is a number": lambda held: held["train"][0].update(seeds=1),
    "a seed is text": lambda held: held["train"][0].update(seeds=["1", "2"]),
    "a seed is true": lambda held: held["train"][0].update(seeds=[True, 2]),
    "a seed is 1.0": lambda held: held["train"][0].update(seeds=[1.0, 2]),
}


@pytest.mark.parametrize("case", list(WRONG_KIND))
def test_a_file_whose_value_is_of_the_wrong_kind_is_not_a_held_out_file(
    case: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = edited(at, WRONG_KIND[case])
    ran = logged(at, monkeypatch, GOOD, path=path)
    assert (ran.code, ran.out, ts.error_of(ran)) == (1, "", NOT_ONE.format("edited.json")), ran


@pytest.mark.parametrize("old", ['"train": [', '"seeds": [1, 2]'], ids=["a role", "a list's seeds"])
def test_a_file_that_gives_a_key_twice_is_not_a_held_out_file(
    old: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reader would see one of the two and the check would go by the other."""
    text = (at / "holdout.json").read_text(encoding="utf-8")
    twice = f'"seeds": [77], {old}' if "seeds" in old else f'"train": [], {old}'
    (at / "twice.json").write_text(text.replace(old, twice, 1), encoding="utf-8")
    ran = check(monkeypatch, at / "twice.json", *LISTS)
    assert (ran.code, ts.error_of(ran)) == (1, NOT_ONE.format("twice.json")), ran


def test_a_file_in_another_encoding_is_not_a_held_out_file(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = (at / "holdout.json").read_text(encoding="utf-8")
    (at / "wide.json").write_bytes(text.encode("utf-16"))
    ran = check(monkeypatch, at / "wide.json")
    assert (ran.code, ts.error_of(ran)) == (1, NOT_ONE.format("wide.json")), ran


def test_a_folder_in_place_of_the_file_or_the_log_is_refused(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (at / "folder").mkdir()
    ran = ts.run(["holdout", "--check", "folder", "--hash", "0" * 64], monkeypatch)
    assert (ran.code, ts.error_of(ran)) == (1, "folder cannot be read"), ran
    ran = check(monkeypatch, at / "holdout.json", "--log", "folder")
    assert (ran.code, ts.error_of(ran)) == (1, "folder cannot be read"), ran


def test_a_key_given_twice_inside_a_value_the_check_ignores_is_ignored_with_it(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    line = json.dumps(GOOD)[:-1] + ', "metrics": {"loss": 1, "loss": 2}}'
    ran = logged(at, monkeypatch, line)
    assert ran.code == 0, ran


@pytest.mark.parametrize("name", ["pay\nments", "pay\u001b[31mments", "pay\ud800ments"],
                         ids=["a line end", "a colour code", "half a pair"])
def test_a_name_that_would_break_a_line_is_printed_as_json_writes_it(
    name: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    words = f"line 1: world {json.dumps(name)} is not in the file"
    ran = logged(at, monkeypatch, {**GOOD, "world": name})
    assert ran.code == 4, ran
    assert ts.rows_named(ran.out, "outside") == [words]
    held = strict_json(logged(at, monkeypatch, {**GOOD, "world": name}, more=("--json",)).out)
    assert f"line 1: {held['log']['reasons'][0]['reason']}" == words


def test_a_world_of_the_file_that_no_list_names_is_said_so(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = edited(at, lambda held: held["worlds"].update(spare=held["worlds"]["payments"]))
    ran = logged(at, monkeypatch, {**GOOD, "world": "spare"}, path=path)
    assert ran.code == 4, ran
    assert ts.rows_named(ran.out, "outside") == ["line 1: world spare is in no list"]


def test_validation_lists_of_one_name_on_two_worlds_are_two_kinds_of_reason(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def second_world(held: dict[str, Any]) -> None:
        held["worlds"]["spare"] = held["worlds"]["payments"]
        for role in ("train", "validation"):
            held[role].append({**held[role][0], "world": "spare"})

    path = edited(at, second_world)
    ran = logged(at, monkeypatch, {**GOOD, "seed": 8}, {**GOOD, "seed": 8, "world": "spare"},
                 path=path)
    assert ts.rows_named(ran.out, "outside") == [
        f"line {number}: seed 8 is in the validation list val" for number in (1, 2)], ran


def test_settings_files_that_can_no_longer_make_their_tasks_fail_the_check(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exit 4 and not 1: the check was made, and it does not hold."""
    from poisson_tasks import runs

    def refuses(*args: Any, **kwargs: Any) -> Any:
        raise ValueError("no task can be made at faults:f0")

    monkeypatch.setattr(runs, "own_bundles", refuses)
    ran = check(monkeypatch, at / "holdout.json", *LISTS)
    assert ran.code == 4, ran
    assert ran.first == "failed  the settings files given no longer make it"
    assert ts.rows_named(ran.out, "rebuilt") == [
        "from 3 settings files: train.toml: no task can be made at faults:f0"]
    held = strict_json(check(monkeypatch, at / "holdout.json", *LISTS, "--json").out)
    assert (held["rebuilt"], held["notes"]) == (False, None)


def test_the_refusal_on_the_docs_page_is_the_one_printed(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ts.settings(world.work, "train.toml", {"faults": (0, 1)}, seeds=range(1, 61), split="train",
                tools="lights")
    ts.settings(world.work, "test.toml", {"faults": (2,)}, seeds=range(1, 11), tools="lights")
    ran = ts.run(["holdout", "--train", "train.toml", "--test", "test.toml"], monkeypatch)
    assert ran.code == 1, ran
    page = (ts.REPO / "docs" / "training.md").read_text(encoding="utf-8")
    assert f"\nerror: {ts.error_of(ran)}\n" in page


def test_every_command_keeps_its_name_whole_at_a_line_break() -> None:
    from poisson_tasks.cli import _parser, _wrap

    assert _wrap.VERBS == set(_parser.VERBS)


# ---------------------------------------------------------------------------
# tools nobody said the effect of
# ---------------------------------------------------------------------------


def test_a_tool_whose_effect_is_not_known_counts_as_one_that_writes(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`init` says such a tool is "treated as write", and the note on the same change goes by it."""
    said = []
    for flags in (("--own-read", "get_light", "--own-write", "set_light", "--own-write",
                   "set_heat"), ("--own-read", "get_light")):
        flags = ("--own-file", "lights.json", "--own-name", "lights", *flags)
        ts.settings(world.work, "train.toml", {"faults": (0,)}, seeds=range(1, 61), split="train",
                    flags=flags, tools="lights")
        ts.settings(world.work, "test.toml", {"lagged": (1,)}, seeds=range(1, 11), flags=flags,
                    tools="lights")
        ran = ts.run(["holdout", "--train", "train.toml", "--test", "test.toml", "--force"],
                     monkeypatch)
        assert ran.code == 0, ran
        said.append(ts.rows_named(ran.out, "note"))
    assert said[0] == said[1] and len(said[0]) == 1 and said[0][0].startswith("10 of 10 tasks"), said


# ---------------------------------------------------------------------------
# a file no `holdout` wrote, checked without its settings files
# ---------------------------------------------------------------------------


def seeds_too(entry: dict[str, Any], seeds: list[int]) -> None:
    entry.update(seeds=seeds, seed_list_hash=ts.seed_list_hash(seeds))


NOT_WRITTEN: dict[str, tuple[Callable[[dict[str, Any]], Any], str]] = {
    "a train list on the eval split": (
        lambda held: held["train"][0].update(split="eval"),
        "the train list train on payments is on split eval"),
    "a test list on the train split": (
        lambda held: held["test"][0].update(split="train"),
        "the test list test on payments is on split train"),
    "a validation list on no split there is": (
        lambda held: held["validation"][0].update(split="dev"),
        "the validation list val on payments is on split dev"),
    "seeds that are not the ones its hash is of": (
        lambda held: held["train"][0]["seeds"].append(7),
        "the train list train on payments has a seed_list_hash that is not its seeds'"),
    "a seed twice": (
        lambda held: seeds_too(held["test"][0], [1, 2, 2]),
        "the test list test on payments has a seed twice"),
    "a seed below 0": (
        lambda held: seeds_too(held["test"][0], [-1, 2]),
        "the test list test on payments has seed -1, which no task has"),
    "a seed past the last": (
        lambda held: seeds_too(held["test"][0], [2**32]),
        "the test list test on payments has seed 4294967296, which no task has"),
    "a seed in two roles on one split": (
        lambda held: seeds_too(held["train"][0], [1, 9]),
        "seed 9 is in the train list train and in the validation list val on payments, on the "
        "same split"),
}


@pytest.mark.parametrize("log", [False, True], ids=["alone", "with a log"])
@pytest.mark.parametrize("case", list(NOT_WRITTEN))
def test_a_file_no_holdout_wrote_fails_the_check_without_its_settings_files(
    case: str, log: bool, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    edit, words = NOT_WRITTEN[case]
    path = edited(at, edit)
    ran = logged(at, monkeypatch, GOOD, path=path) if log else check(monkeypatch, path)
    assert ran.code == 4, ran
    assert ran.first.startswith("failed  its lists are not ones holdout writes"), ran
    assert ts.rows_named(ran.out, "lists") == [words], ran
    held = strict_json(check(monkeypatch, path, "--json").out)
    assert (held["schema"], held["verdict"]) == (ts.SCHEMA, "failed")


def test_an_episode_trained_on_at_a_test_seed_does_not_pass_by_an_edited_train_list(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = edited(at, lambda held: held["train"][0].update(split="eval"))
    ran = logged(at, monkeypatch, {**GOOD, "split": "eval"}, path=path)
    assert ran.code == 4, ran


def test_lists_that_hold_together_have_no_row_of_their_own(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for more in ((), tuple(LISTS)):
        ran = check(monkeypatch, at / "holdout.json", *more)
        assert ran.code == 0 and ts.rows_named(ran.out, "lists") == [], ran


# ---------------------------------------------------------------------------
# the same file laid out otherwise, or with a key a later version adds
# ---------------------------------------------------------------------------


def test_a_file_whose_keys_are_in_another_order_is_the_same_file(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = json.loads((at / "holdout.json").read_text(encoding="utf-8"))
    (at / "sorted.json").write_text(json.dumps(held, sort_keys=True, indent=4), encoding="utf-8")
    ran = check(monkeypatch, at / "sorted.json", *LISTS)
    assert ran.code == 0, ran
    assert ts.rows_named(ran.out, "rebuilt") == [
        "from 3 settings files, the same but for how it is laid out"]


def test_lists_in_another_order_are_said_to_be(at: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ts.settings(at, "also.toml", {"faults": (0,)}, seeds=(4, 5), split="train", tools="payments")
    lists = [*LISTS, "--train", "also.toml"]
    assert ts.run(["holdout", *lists, "--force"], monkeypatch).code == 0
    ran = check(monkeypatch, edited(at, lambda held: held["train"].reverse()), *lists)
    assert ran.code == 4, ran
    assert ts.rows_named(ran.out, "rebuilt") == [
        "from 4 settings files, not the same: the order of its lists differs"]


@pytest.mark.parametrize("settings", [False, True], ids=["alone", "with the settings files"])
def test_a_key_a_later_version_adds_to_the_tokenizer_is_read_past(
    settings: bool, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = edited(at, lambda held: held["tokenizer"].update(size=1))
    ran = check(monkeypatch, path, *(LISTS if settings else ()))
    assert ran.code == 0, ran
    assert ts.rows_named(ran.out, "install") == []
    if settings:
        assert ts.rows_named(ran.out, "rebuilt") == [
            "from 3 settings files, the same but for what this version does not know "
            "(tokenizer.size)"]


def test_another_tokenizer_is_still_another_install(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for value in ({"encoding": "o200k_base", "sha256": "0" * 64}, {"encoding": "o200k_base"}, "x"):
        path = edited(at, lambda held, value=value: held.update(tokenizer=value))
        ran = check(monkeypatch, path)
        assert ran.code == 4, ran
        assert ts.rows_named(ran.out, "install")[0].startswith("tokenizer differs"), ran


def test_a_key_the_built_in_world_does_not_have_is_read_past(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, seeds, split in (("train", (1, 2), "train"), ("test", (1, 2), None)):
        ts.settings(world.work, f"{name}.toml", {"depth": (1,)}, seeds=seeds, split=split)
    lists = ["--train", "train.toml", "--test", "test.toml"]
    assert ts.run(["holdout", *lists], monkeypatch).code == 0
    path = edited(world.work, lambda held: held["worlds"]["built-in"].update(read=["later"]))
    ran = check(monkeypatch, path, *lists)
    assert ran.code == 0, ran
    assert ts.rows_named(ran.out, "rebuilt") == [
        "from 2 settings files, the same but for what this version does not know (worlds.read)"]


# ---------------------------------------------------------------------------
# one tool file under two names
# ---------------------------------------------------------------------------


def renamed(folder: Path, name: str, own_name: str) -> None:
    text = (folder / name).read_text(encoding="utf-8")
    assert text.count('name = "payments"') == 1
    (folder / name).write_text(text.replace('name = "payments"', f'name = "{own_name}"'),
                               encoding="utf-8")


def test_two_names_for_one_tool_file_share_no_seed_on_one_split(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A task is drawn from the tool file, the split and the seed, and never from the name."""
    ts.settings(world.work, "train.toml", {"faults": (1,)}, seeds=range(1, 11), split="train",
                tools="payments")
    ts.settings(world.work, "val.toml", {"lagged": (1,)}, seeds=range(9, 16), split="train",
                tools="payments")
    ts.settings(world.work, "test.toml", {"faults": (2,)}, seeds=range(1, 11), tools="payments")
    renamed(world.work, "val.toml", "other")
    ran = ts.run(["holdout", *LISTS], monkeypatch)
    assert (ran.code, ran.out) == (1, ""), ran
    said = ts.error_of(ran)
    assert ("train.toml: 2 of its 10 seeds cannot be used, as seed 9 is also in val, on the same "
            "split of the same tool file") in said, ran
    assert "Use --seeds 1-8 for train.toml." in said, ran
    ts.settings(world.work, "train.toml", {"faults": (1,)}, seeds=range(1, 9), split="train",
                tools="payments")
    ran = ts.run(["holdout", *LISTS], monkeypatch)
    assert ran.code == 0, ran
    path = edited(world.work, lambda held: seeds_too(held["train"][0], [1, 9]))
    ran = check(monkeypatch, path)
    assert ran.code == 4, ran
    assert ts.rows_named(ran.out, "lists") == [
        "seed 9 is in the train list train and in the validation list val on other, on the same "
        "split"], ran


def test_two_tool_files_may_share_seeds_on_one_split(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ts.settings(world.work, "train.toml", {"faults": (1,)}, seeds=range(1, 6), split="train",
                tools="payments")
    ts.settings(world.work, "val.toml", {"faults": (1,)}, seeds=range(1, 6), split="train",
                tools="acme")
    ts.settings(world.work, "test.toml", {"faults": (2,)}, seeds=range(1, 6), tools="payments")
    ran = ts.run(["holdout", *LISTS], monkeypatch)
    assert ran.code == 0, ran
    ran = check(monkeypatch, world.work / "holdout.json")
    assert ran.code == 0, ran


def test_a_tool_file_hash_of_the_wrong_kind_is_no_unexpected_failure(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = edited(at, lambda held: held["worlds"]["payments"].update(tool_file_sha256=["x"]))
    assert check(monkeypatch, path).code in (0, 1, 4)
    assert check(monkeypatch, path, *LISTS).code == 4
