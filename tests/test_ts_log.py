"""`poisson-tasks holdout --check FILE --log LOG`: every episode trained on is in a train list.

- The rule is a list of what is allowed.  An episode with `trained: true` passes when one train
  list of the file has its world, its split, its arm and its seed; any other fails the check, exit
  4, with its line and the first reason that holds.
- Reasons are counted by kind.  Five are printed, those met first, then how many more there are;
  `--json` has them all, and the counts add up.
- An episode with `trained: false` never fails.  One at a test list's seed is counted, on any arm,
  because the levels of a dial ask the same thing at one seed; one that names what the file does
  not have is counted in a row of its own.
- A line that cannot be read is refused, exit 1, with its number and never passed over, and so is
  a log with nothing trained on in it.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from tests import pb_support as pb
from tests import ts_support as ts
from tests.fd5_support import Ran, World, strict_json, world

__all__ = ["world"]

HELD: Mapping[str, dict[str, Any]] = {
    # two train lists on payments, whose arms and seeds are not each other's, one on lights
    "--train train.toml": {"dials": {"faults": (0, 1)}, "seeds": range(1, 21), "split": "train",
                           "tools": "payments"},
    "--train more.toml": {"dials": {"landed": (1,)}, "seeds": range(31, 36), "split": "train",
                          "tools": "payments"},
    "--train lights.toml": {"dials": {"baddata": (0,)}, "seeds": (50, 51), "split": "train",
                            "tools": "lights"},
    "--validation validation.toml": {"dials": {"faults": (0, 1)}, "seeds": range(301, 311),
                                     "split": "train", "tools": "payments"},
    "--test test.toml": {"dials": {"faults": (2,), "ratelimits": (1,)}, "seeds": range(1, 41),
                         "tools": "payments"},
    "--test far.toml": {"dials": {"faults": (1,)}, "seeds": range(1, 6), "tools": "acme"},
}
"""Two worlds with train lists, and a third that is held out whole."""


@pytest.fixture(scope="module")
def made(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("log") / "at"
    argv = []
    for words, given in HELD.items():
        options = dict(given)
        role, name = words.split()
        ts.settings(folder, name, options.pop("dials"), **options)
        argv += [role, name]
    done = pb.command(["holdout", *argv], folder)
    assert done.returncode == 0, done.stdout + done.stderr
    return folder


@pytest.fixture
def at(made: Path, world: World) -> Path:
    shutil.copytree(made, world.work, dirs_exist_ok=True)
    return world.work


def line(world: str = "payments", arm: str = "faults:f1", split: str = "train", seed: Any = 1,
         trained: Any = True, **more: Any) -> str:
    return json.dumps({"world": world, "arm": arm, "split": split, "seed": seed,
                       "trained": trained, **more})


GOOD = [line(seed=1), line(arm="faults:f0", seed=20), line(arm="landed:l1", seed=31),
        line("lights", "baddata:b0", seed=50)]
"""Four episodes trained on, one from each train list at least."""


def read(monkeypatch: pytest.MonkeyPatch, at: Path, log: Sequence[str] | bytes, *more: str) -> Ran:
    """The check of the file against its own hash and the log `log`, its lines or its bytes."""
    data = log if isinstance(log, bytes) else ("\n".join(log) + "\n").encode("utf-8")
    (at / "log.jsonl").write_bytes(data)
    return ts.run(["holdout", "--check", "holdout.json", "--hash", ts.sha(at / "holdout.json"),
                   "--log", "log.jsonl", *more], monkeypatch)


def outside(ran: Ran) -> list[str]:
    assert (ran.code, ran.err) == (4, ""), ran
    assert ran.first.startswith("failed  "), ran
    return ts.rows_named(ran.out, "outside")


# ---------------------------------------------------------------------------
# episodes trained on
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("end", ["\n", ""], ids=["a last line end", "no last line end"])
def test_ts_41_and_44_a_log_inside_the_train_lists_passes_with_its_three_counts(
    end: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lines = [*GOOD, line(arm="faults:f2", split="eval", seed=7, trained=False),
             line(seed=305, trained=False)]
    ran = read(monkeypatch, at, ("\n".join(lines) + end).encode("utf-8"))
    assert (ran.code, ran.err) == (0, ""), ran
    assert ran.first == ("ok  holdout.json is the file with that hash, and every one of 4 trained "
                         "episodes in log.jsonl is in its train lists")
    assert ts.rows_named(ran.out, "log") == [
        "6 episodes, 4 trained on, 1 at a test list's seeds and not trained on"]
    assert outside_rows(ran) == []


def outside_rows(ran: Ran) -> list[str]:
    return ts.rows_named(ran.out, "outside") + ts.rows_named(ran.out, "not known")


OUTSIDE: Mapping[str, tuple[str, str]] = {
    "a world the file does not have": (line("nowhere"), "world nowhere is not in the file"),
    "a world in the file with no train list": (line("acme"), "world acme is held out for test"),
    "a test task": (line(arm="faults:f2", split="eval", seed=7), "split eval is held out in payments"),
    "a trained arm and seed on the other split": (line(split="eval"),
                                                  "split eval is held out in payments"),
    "a held-out dial": (line(arm="ratelimits:r1"),
                        "dial ratelimits is not trained on in payments"),
    "a held-out level": (line(arm="faults:f2"), "arm faults:f2 is not trained on in payments"),
    "a validation seed": (line(seed=301), "seed 301 is in the validation list validation"),
    "a seed nobody named": (line(seed=999), "seed 999 is in no train list for faults:f1"),
    "a held-out test seed logged on the train split": (
        line(seed=40), "seed 40 is in no train list for faults:f1"),
    "one train list's arm at another's seed": (
        line(arm="landed:l1", seed=2), "seed 2 is in no train list for landed:l1"),
    "another world's arm and seed": (
        line(arm="baddata:b0", seed=50), "dial baddata is not trained on in payments"),
    "this arm and seed in the other world": (
        line("lights", "faults:f1", seed=1), "dial faults is not trained on in lights"),
}


@pytest.mark.parametrize("case", list(OUTSIDE))
def test_ts_42_one_trained_episode_outside_fails_with_its_line_and_its_reason(
    case: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    episode, words = OUTSIDE[case]
    ran = read(monkeypatch, at, [*GOOD, episode])
    assert outside(ran) == [f"line 5: {words}"]
    assert ran.first == "failed  1 of 5 trained episodes is outside the train lists"
    ran = read(monkeypatch, at, [episode, *GOOD, line(seed=2)])
    assert outside(ran) == [f"line 1: {words}"]


def test_ts_42_the_failure_is_said_the_same_whether_or_not_the_settings_files_are_given(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lists = [word for words in HELD for word in words.split()]
    ran = read(monkeypatch, at, [*GOOD, line(arm="faults:f2")], *lists)
    assert outside(ran) == ["line 5: arm faults:f2 is not trained on in payments"]
    assert ts.rows_named(ran.out, "rebuilt") == ["from 6 settings files, byte for byte the same"]


MANY = [line(seed=301), line(split="eval"), line(arm="faults:f2"), line(arm="ratelimits:r1"),
        line("acme"), line(seed=302), line("nowhere"), line(seed=999), line(seed=350),
        line(seed=998), line(arm="faults:f0", seed=998), line(seed=305)]
KINDS = [  # line, how many of its kind, the words of the first
    (5, 3, "seed 301 is in the validation list validation"),
    (6, 1, "split eval is held out in payments"),
    (7, 1, "arm faults:f2 is not trained on in payments"),
    (8, 1, "dial ratelimits is not trained on in payments"),
    (9, 1, "world acme is held out for test"),
    (11, 1, "world nowhere is not in the file"),
    (12, 3, "seed 999 is in no train list for faults:f1"),
    (15, 1, "seed 998 is in no train list for faults:f0"),
]


def test_ts_46_reasons_are_counted_by_kind_and_the_first_five_are_printed(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = read(monkeypatch, at, [*GOOD, *MANY])
    assert ran.first == "failed  12 of 16 trained episodes are outside the train lists"
    assert outside(ran) == [
        *(f"line {number}: {words}" + (f", and {count - 1} more like it" if count > 1 else "")
          for number, count, words in KINDS[:5]), "3 more reasons in --json"]
    data = strict_json(read(monkeypatch, at, [*GOOD, *MANY], "--json").out)["log"]
    assert data == {"episodes": 16, "trained": 16, "outside": 12, "at_test_seeds_not_trained": 0,
                    "not_trained_unknown": 0,
                    "reasons": [{"line": number, "count": count, "reason": words}
                                for number, count, words in KINDS]}
    assert sum(each["count"] for each in data["reasons"]) == data["outside"]


@pytest.mark.parametrize(("kinds", "last"), [
    (5, "line 9: world acme is held out for test"), (6, "1 more reason in --json")])
def test_ts_46_the_row_of_what_is_left_out_is_there_only_when_something_is(
    kinds: int, last: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = [*GOOD, *MANY[:5], *([line("nowhere")] if kinds == 6 else [])]
    rows = outside(read(monkeypatch, at, log))
    assert (len(rows), rows[-1]) == (kinds, last)


# ---------------------------------------------------------------------------
# episodes not trained on
# ---------------------------------------------------------------------------


def test_ts_43_an_episode_not_trained_on_never_fails(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each of the episodes that fail when they are trained on."""
    untrained = [json.dumps({**json.loads(episode), "trained": False})
                 for episode, _ in OUTSIDE.values()]
    for episode in untrained:
        ran = read(monkeypatch, at, [*GOOD, episode])
        assert ran.code == 0, (episode, ran)
        assert ts.rows_named(ran.out, "outside") == []
    ran = read(monkeypatch, at, [*GOOD, *untrained])
    assert ran.code == 0, ran


LOOKS: Mapping[str, tuple[Sequence[str], int, Sequence[str]]] = {
    # the lines, how many are looks at the test, the row of what the file does not have
    "at the test's own arm": ([line(arm="faults:f2", split="eval", seed=7, trained=False)], 1, []),
    "at another level of the test's dial": (
        [line(arm="faults:f0", split="eval", seed=1, trained=False)], 1, []),
    "at another dial": ([line(arm="landed:l1", split="eval", seed=40, trained=False)], 1, []),
    "at another test list's seed in its world": (
        [line("acme", "faults:f1", "eval", 5, trained=False)], 1, []),
    "at a seed of no test list": (
        [line(arm="faults:f2", split="eval", seed=41, trained=False)], 0, []),
    "at the test's seed on the train split": ([line(seed=1, trained=False)], 0, []),
    "at another world's test seed": (
        [line("lights", "baddata:b0", "eval", 7, trained=False)], 0, []),
    "at a misspelled arm": (
        [line(arm="faults-f2", split="eval", seed=101, trained=False)], 0,
        ["1 episode not trained on names what the file does not have; line 5: arm faults-f2 is in "
         "no list of payments"]),
    "at a misspelled arm and a test seed": (
        [line(arm="faults-f2", split="eval", seed=7, trained=False)], 1,
        ["1 episode not trained on names what the file does not have; line 5: arm faults-f2 is in "
         "no list of payments"]),
    "at two names the file does not have": (
        [line("payment", split="eval", seed=1, trained=False),
         line(arm="faults-f2", split="eval", seed=101, trained=False)], 0,
        ["2 episodes not trained on name what the file does not have; line 5: world payment is not "
         "in the file"]),
}


@pytest.mark.parametrize("case", list(LOOKS))
def test_ts_64_a_look_at_the_test_is_counted_by_world_split_and_seed_on_any_arm(
    case: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lines, looks, unknown = LOOKS[case]
    log = [*GOOD, *lines]
    ran = read(monkeypatch, at, log)
    assert ran.code == 0, ran
    assert ts.rows_named(ran.out, "log") == [
        f"{len(log)} episodes, 4 trained on, {looks} at a test list's seeds and not trained on"]
    assert ts.rows_named(ran.out, "not known") == list(unknown)
    data = strict_json(read(monkeypatch, at, log, "--json").out)["log"]
    assert data == {"episodes": len(log), "trained": 4, "outside": 0,
                    "at_test_seeds_not_trained": looks,
                    "not_trained_unknown": len(lines) if unknown else 0, "reasons": []}


# ---------------------------------------------------------------------------
# lines that cannot be read
# ---------------------------------------------------------------------------

WHOLE = "a whole number from 0 to 4294967295"
NEEDS = "each line needs world, arm, split, seed and trained"


def lacking(key: str, **more: Any) -> bytes:
    held = {**json.loads(line()), **more}
    del held[key]
    return json.dumps(held).encode("utf-8")


UNREAD: Mapping[str, tuple[bytes, str]] = {
    "cut short": (b'{"world": "pay', " is not a JSON object, so what it ran is not known"),
    "not JSON": (b"hello", " is not a JSON object, so what it ran is not known"),
    "a list": (b"[1, 2]", " is not a JSON object, so what it ran is not known"),
    "not UTF-8": (b'{"world": "pay\xff\xfe"}',
                  " is not a JSON object, so what it ran is not known"),
    "blank": (b"", " is blank, so what it ran is not known"),
    "a key given twice": (
        line().encode("utf-8")[:-1] + b', "trained": false}',
        " gives 'trained' twice, so what it ran is not known"),
    "another key given twice": (
        line(step=1).encode("utf-8")[:-1] + b', "step": 2}',
        " gives 'step' twice, so what it ran is not known"),
    **{f"no {key}": (lacking(key), f" has no '{key}'; {NEEDS}")
       for key in ("world", "arm", "split", "seed", "trained")},
    "arm under generate's name": (
        lacking("arm", arm_id="faults:f1"),
        f" has no 'arm'; {NEEDS}; generate calls it arm_id, and here it is arm"),
    **{f"a seed of {json.dumps(value)}": (
        line(seed=value).encode("utf-8"), f" has {json.dumps(value)} for 'seed'; it takes {WHOLE}")
       for value in (True, 1.0, "1", -1, 4294967296)},
    "trained is a word": (line(trained="no").encode("utf-8"), " has \"no\" for 'trained'; it takes "),
    "trained is a number": (line(trained=1).encode("utf-8"), " has 1 for 'trained'; it takes "),
    "an empty world": (line("").encode("utf-8"), " has \"\" for 'world'; it takes "),
    "a split that is no split": (line(split="test").encode("utf-8"),
                                 " has \"test\" for 'split'; it takes "),
    "an arm that is no text": (line(arm=None).encode("utf-8"),  # type: ignore[arg-type]
                               " has null for 'arm'; it takes "),
}


@pytest.mark.parametrize("case", list(UNREAD))
def test_ts_44_a_line_that_cannot_be_read_is_refused_by_its_number(
    case: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In the middle of a log that would pass, and of one that would fail for another line."""
    data, words = UNREAD[case]
    good = [text.encode("utf-8") for text in GOOD]
    ran = read(monkeypatch, at, b"\n".join([*good, data, *good]) + b"\n")
    assert (ran.code, ran.out) == (1, ""), ran
    said = ts.error_of(ran)
    assert said == f"log.jsonl line 5{words}" if not words.endswith("takes ") else (
        said.startswith(f"log.jsonl line 5{words}")), ran
    ran = read(monkeypatch, at, b"\n".join([line(seed=999).encode("utf-8"), data]) + b"\n")
    assert ran.code == 1 and ts.error_of(ran).startswith("log.jsonl line 2 "), ran


@pytest.mark.parametrize("case", ["cut short", "trained is a word", "a seed of true", "no arm"])
def test_ts_44_a_line_not_trained_on_is_refused_the_same(
    case: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = UNREAD[case][0].replace(b'"trained": true', b'"trained": false')
    ran = read(monkeypatch, at, "\n".join(GOOD).encode("utf-8") + b"\n" + data)
    assert ran.code == 1 and ts.error_of(ran).startswith("log.jsonl line 5 "), ran


@pytest.mark.parametrize("seed", [0, 4294967295])
def test_ts_44_the_first_and_the_last_seed_there_is_are_read(
    seed: int, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert outside(read(monkeypatch, at, [*GOOD, line(seed=seed)])) == [
        f"line 5: seed {seed} is in no train list for faults:f1"]


def test_ts_45_other_keys_on_a_line_are_ignored(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    more = {"step": 3, "reward": 0.5, "arm_id": "faults:f2", "note": {"seed": 999}}
    ran = read(monkeypatch, at, [*GOOD, line(seed=2, **more)])
    assert ran.code == 0, ran
    assert ts.rows_named(ran.out, "log") == [
        "5 episodes, 5 trained on, 0 at a test list's seeds and not trained on"]


NOTHING = "there is nothing to check; before training, check the file without --log"


@pytest.mark.parametrize(("log", "words"), [
    (b"", f"log.jsonl is empty, so {NOTHING}"),
    ((line(arm="faults:f2", split="eval", seed=7, trained=False) + "\n").encode("utf-8"),
     f"log.jsonl says no episode was trained on, so {NOTHING}")], ids=["empty", "none trained on"])
def test_ts_59_a_log_with_nothing_trained_on_is_refused(
    log: bytes, words: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = read(monkeypatch, at, log)
    assert (ran.code, ran.out, ts.error_of(ran)) == (1, "", words), ran


def test_ts_44_a_log_that_is_not_there_is_refused(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = ts.run(["holdout", "--check", "holdout.json", "--hash", ts.sha(at / "holdout.json"),
                  "--log", "nothing.jsonl"], monkeypatch)
    assert (ran.code, ran.out, ts.error_of(ran)) == (1, "", "there is no log at nothing.jsonl")
