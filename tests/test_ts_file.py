"""The held-out file `poisson-tasks holdout` writes: what is in it, its bytes, its hash, what is
said beside each test list, and what `--check` finds.

- The file has a fixed set of keys in a fixed order, and what each holds is what the settings
  files' plans and a run's own record of its tasks hold.  The same settings give the same bytes,
  whatever the order they are typed or listed in, and there is no path, time or model in it.
- The hash is the sha256 of the bytes.  `--check` compares it before it reads the file as
  anything, then the hashes of this install's generators, then, given the settings files, makes the
  file and the tasks again.  A difference it finds is exit 4; a file it cannot read is exit 1.
- Beside a test list stands what training never sees, by dial and level, and never more than is
  true: a dial's plain level is no new kind of work, and the same tools under another name are no
  new world.
- A refused command writes nothing and changes nothing.  Nothing here opens a connection, reads a
  key or needs `verifiers`.

`tests/ts_support.py` says how the settings files and the expected bytes are made.
"""

from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from tests import pb_support as pb
from tests import ts_support as ts
from tests.fd5_support import (
    Ran,
    World,
    json_keys,
    next_commands,
    patch_everywhere,
    strict_json,
    world,
)
from tests.fd9_support import pretty_env, stripped
from tests.test_fd5_look import in_terminals

__all__ = ["world"]

NOT_COMPARED = ("not compared again; give the settings files too, with --train, --validation and "
                "--test, to make them and compare")
OWN_COMPARED = ("{} tasks on your own tools by request and right calls; no task is in two of train, "
                "validation and test")
INSTALL = ("builtin_generator_hash", "own_generator_hash", "engine_hash", "vocabulary_hash",
           "tokenizer")
TOP_KEYS = ("schema", "poisson_tasks_version", *INSTALL, "worlds", "train", "validation", "test")
OWN_WORLD = ("tools", "generator_version", "tool_format", "tool_file_sha256", "tool_spec_hash",
             "read", "write", "intents", "flows")
BUILT_IN_WORLD = ("tools", "generator_version")
LIST_KEYS = ("name", "world", "split", "strictness", "arms", "seeds", "seed_list_hash")
DOCUMENT = ("schema", "verdict", "sentence", "file", "sha256", "expected", "install_differs",
            "rebuilt", "notes", "log")

EXAMPLE: Mapping[str, dict[str, Any]] = {
    # role=file: the settings of each list
    "train=train.toml": {"dials": {"faults": (0, 1), "landed": (0, 1)}, "seeds": range(1, 9),
                         "split": "train", "tools": "payments"},
    "train=b-train.toml": {"dials": {"depth": (1, 2, 8)}, "controls": True, "strictness": "leaky",
                           "seeds": (7, 5, 6), "split": "train"},
    "validation=validation.toml": {"dials": {"faults": (0, 1), "landed": (0, 1)},
                                   "seeds": range(21, 25), "split": "train", "tools": "payments"},
    "test=test.toml": {"dials": {"lagged": (1,), "faults": (2,)}, "seeds": range(1, 7),
                       "tools": "payments"},
    "test=b-test.toml": {"dials": {"timeouts": (1,)}, "seeds": (5, 6)},
}
"""Three lists on payments and two on the built-in tasks."""


def arguments(example: Mapping[str, Any]) -> list[str]:
    return [word for text in example for word in (f"--{text.partition('=')[0]}",
                                                  text.partition("=")[2])]


ALL = arguments(EXAMPLE)


def write_settings(folder: Path, example: Mapping[str, dict[str, Any]] = EXAMPLE) -> None:
    for text, given in example.items():
        options = dict(given)
        ts.settings(folder, text.partition("=")[2], options.pop("dials"), **options)


@pytest.fixture(scope="module")
def made(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A folder with the example's settings files and the file the command wrote from them."""
    folder = tmp_path_factory.mktemp("held-out") / "at"
    write_settings(folder)
    done = pb.command(["holdout", *ALL], folder)
    assert done.returncode == 0, done.stdout + done.stderr
    return folder


@pytest.fixture
def at(made: Path, world: World) -> Path:
    """A copy of that folder as the working folder."""
    shutil.copytree(made, world.work, dirs_exist_ok=True)
    return world.work


def holdout(monkeypatch: pytest.MonkeyPatch, *argv: str) -> Ran:
    return ts.run(["holdout", *argv], monkeypatch)


def check(monkeypatch: pytest.MonkeyPatch, path: str | Path, *argv: str) -> Ran:
    """`--check` of the file at `path` against its own hash."""
    return holdout(monkeypatch, "--check", str(path), "--hash", ts.sha(Path(path)), *argv)


def edited(folder: Path, name: str, edit: Callable[[dict[str, Any]], Any]) -> str:
    """The example's file with `edit` made to it by hand, in the same layout, as `name`."""
    held = json.loads((folder / "holdout.json").read_text(encoding="utf-8"))
    edit(held)
    (folder / name).write_bytes(ts.file_bytes(held))
    return name


# ---------------------------------------------------------------------------
# what is in it
# ---------------------------------------------------------------------------


def arms_in_order(plan: Any) -> list[str]:
    from poisson_tasks import knobs

    ordered = sorted(plan.arms, key=lambda spec: (
        ts.DIAL_ORDER.index(spec.knob), spec.level, spec.control is not None))
    return [str(knobs.arm_id(spec)) for spec in ordered]


def expected(folder: Path, example: Mapping[str, Any]) -> dict[str, Any]:
    """The document the settings files make, from their plans and from the record a run of each
    plan would keep of what made its tasks."""
    from importlib import metadata

    from poisson_tasks import config
    from poisson_tasks.engine import EngineSpec
    from poisson_tasks.provenance import produced_by

    worlds: dict[str, Any] = {}
    lists: dict[str, list[dict[str, Any]]] = {role: [] for role in ts.ROLES}
    for text in example:
        role, _, name = text.partition("=")
        plan = ts.plan_of(folder / name)
        record, own = produced_by(plan), plan.own
        for key, value in ts.HASHES.items():
            assert record[key] in (value, None), key
        if own is None:
            called, tools = "built-in", [tool.name for tool in EngineSpec.load().tools]
            held = {"tools": tools, "generator_version": record["generator_version"]}
        else:
            called = own["name"]
            held = {"tools": [tool.name for tool in config.plan_toolset(plan).tools],
                    "generator_version": record["generator_version"],
                    **{key: record[key] for key in ("tool_format", "tool_file_sha256",
                                                    "tool_spec_hash")},
                    "read": sorted(own["read"]), "write": sorted(own["write"]),
                    "intents": dict(sorted(own["intents"].items())),
                    "flows": sorted((dict(flow) for flow in own["flows"]),
                                    key=lambda flow: json.dumps(flow, sort_keys=True))}
        assert worlds.setdefault(called, held) == held
        lists[role].append({
            "name": name.removesuffix(".toml"), "world": called, "split": plan.arms[0].split,
            "strictness": plan.arms[0].strictness, "arms": arms_in_order(plan),
            "seeds": list(plan.seeds), "seed_list_hash": record["seed_list_hash"]})
    return {"schema": ts.FILE_SCHEMA, "poisson_tasks_version": metadata.version("poisson-tasks"),
            **ts.HASHES, "tokenizer": ts.TOKENIZER, "worlds": dict(sorted(worlds.items())),
            **{role: sorted(held, key=lambda one: (one["name"], one["world"]))
               for role, held in lists.items()}}


def test_ts_29_the_file_holds_the_plans_and_what_makes_their_tasks(at: Path) -> None:
    held = json.loads((at / "holdout.json").read_text(encoding="utf-8"))
    assert tuple(held) == TOP_KEYS
    assert list(held["worlds"]) == ["built-in", "payments"]
    assert tuple(held["worlds"]["built-in"]) == BUILT_IN_WORLD
    assert tuple(held["worlds"]["payments"]) == OWN_WORLD
    for role in ts.ROLES:
        assert all(tuple(one) == LIST_KEYS for one in held[role]), role
    assert held == expected(at, EXAMPLE)


def test_ts_29_the_values_of_a_file_read_by_eye(at: Path) -> None:
    """The same, for what a reader looks at first, written out."""
    held = json.loads((at / "holdout.json").read_text(encoding="utf-8"))
    payments = held["worlds"]["payments"]
    assert (payments["generator_version"], payments["tool_format"]) == ("own-4", "mcp")
    assert payments["tool_file_sha256"] == pb.TOOLS_SHA256
    assert payments["flows"] == [dict(zip(("from", "field", "to", "param"), pb.LINK, strict=True))]
    assert (payments["read"], payments["write"]) == ([], [])
    assert held["worlds"]["built-in"]["generator_version"] == "4"
    train, built_in = held["train"][1], held["train"][0]
    assert (train["name"], train["split"], train["strictness"]) == ("train", "train", "strict")
    assert train["arms"] == ["faults:f0", "faults:f1", "landed:l0", "landed:l1"]
    assert train["seeds"] == [1, 2, 3, 4, 5, 6, 7, 8]
    assert train["seed_list_hash"] == ts.seed_list_hash(range(1, 9))
    assert (built_in["name"], built_in["world"], built_in["strictness"]) == (
        "b-train", "built-in", "leaky")
    assert built_in["seeds"] == [7, 5, 6]
    assert built_in["arms"][:2] == ["depth:d1", "depth:d1+h8"]
    assert [one["name"] for one in held["test"]] == ["b-test", "test"]
    assert held["test"][1]["arms"] == ["faults:f2", "lagged:g1"]
    assert (held["test"][1]["split"], held["validation"][0]["split"]) == ("eval", "train")


def test_ts_66_the_built_in_worlds_tools_are_the_engines_names_in_its_order(at: Path) -> None:
    from poisson_tasks.engine import EngineSpec

    worlds = json.loads((at / "holdout.json").read_text(encoding="utf-8"))["worlds"]
    names = [tool.name for tool in EngineSpec.load().tools]
    assert len(names) == 112
    assert worlds["built-in"]["tools"] == names
    assert worlds["payments"]["tools"] == list(pb.INTENTS)


def test_ts_29_a_role_with_no_list_is_an_empty_list(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = holdout(monkeypatch, "--test", "test.toml", "--out", "alone.json")
    assert ran.code == 0, ran
    held = json.loads((at / "alone.json").read_text(encoding="utf-8"))
    assert (tuple(held), held["train"], held["validation"]) == (TOP_KEYS, [], [])
    assert list(held["worlds"]) == ["payments"]


SPANISH = {"notify_customer": "avisa a la clienta de su devolución, señalando el año"}


def test_ts_62_the_bytes_are_the_layout_the_docs_give(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two spaces a level, a flat list on one line, one line end at the end, a letter outside
    ASCII as itself, and the arms in one order whatever the settings file's."""
    data = (at / "holdout.json").read_bytes()
    assert data == ts.file_bytes(json.loads(data))
    assert data.endswith(b"\n") and not data.endswith(b"\n\n") and b"\r" not in data
    flags = [word.replace(pb.INTENTS["notify_customer"], SPANISH["notify_customer"])
             for word in ts.PAYMENTS_FLAGS]
    example = {"test=spanish.toml": {
        "dials": {"lagged": (1, 0), "landed": (1,), "timeouts": (1, 0), "faults": (2, 0),
                  "depth": (2,)},
        "seeds": (3, 1, 2), "tools": "payments", "flags": flags}}
    write_settings(at, example)
    ran = holdout(monkeypatch, "--test", "spanish.toml", "--out", "spanish.json")
    assert ran.code == 0, ran
    data = (at / "spanish.json").read_bytes()
    assert SPANISH["notify_customer"].encode("utf-8") in data
    held = json.loads(data)
    assert held["test"][0]["arms"] == [
        "depth:d2", "faults:f0", "faults:f2", "timeouts:o0", "timeouts:o1", "landed:l1",
        "lagged:g0", "lagged:g1"]
    assert held["test"][0]["seeds"] == [3, 1, 2]
    assert data == ts.file_bytes(held) == ts.file_bytes(expected(at, example))


# ---------------------------------------------------------------------------
# the same settings, the same bytes
# ---------------------------------------------------------------------------


def test_ts_30_the_order_the_files_are_typed_in_the_folder_and_the_process_change_no_byte(
    at: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = (at / "holdout.json").read_bytes()
    pairs = [ALL[index:index + 2] for index in range(0, len(ALL), 2)]
    turned = [word for pair in reversed(pairs) for word in pair]
    ran = holdout(monkeypatch, *turned, "--out", "turned.json")
    assert ran.code == 0, ran
    assert (at / "turned.json").read_bytes() == data
    elsewhere = tmp_path / "another folder"
    write_settings(elsewhere)
    for seed in ("0", "7"):
        done = pb.command(["holdout", *ALL, "--force"], elsewhere, PYTHONHASHSEED=seed)
        assert done.returncode == 0, done.stdout + done.stderr
        assert (elsewhere / "holdout.json").read_bytes() == data


TWO_FLOWS = (*ts.PAYMENTS_FLAGS, "--own-flow",
             "find_payment.payment_id:refund_payment.payment_id")


def swapped(flags: Sequence[str], option: str) -> list[str]:
    """`flags` with the values of the repeated `option` in the reverse order."""
    out = list(flags)
    places = [index + 1 for index, word in enumerate(out) if word == option]
    values = [out[place] for place in places]
    assert len(values) > 1, option
    for place, value in zip(places, reversed(values), strict=True):
        out[place] = value
    return out


@pytest.mark.parametrize(("tools", "flags", "option"), [
    ("payments", ts.PAYMENTS_FLAGS, "--own-intent"), ("payments", TWO_FLOWS, "--own-flow"),
    ("lights", ts.LIGHTS_FLAGS, "--own-write"), ("payments", ts.PAYMENTS_FLAGS, "dials"),
    ("payments", ts.PAYMENTS_FLAGS, "levels")])
def test_ts_30_the_order_a_settings_file_lists_things_in_changes_no_byte(
    tools: str, flags: Sequence[str], option: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    dials = {"faults": (0, 1, 2), "landed": (0, 1)}
    others = {"dials": dict(reversed(dials.items())),
              "levels": {dial: levels[::-1] for dial, levels in dials.items()}}
    made = []
    for folder, given, listed in (
            ("one", dials, flags),
            ("two", others.get(option, dials),
             flags if option in others else swapped(flags, option))):
        path = ts.settings(world.work / folder, "test.toml", given, seeds=(1, 2), tools=tools,
                           flags=tuple(listed))
        ran = holdout(monkeypatch, "--test", str(path), "--out", f"{folder}.json")
        assert ran.code == 0, ran
        made.append((path.read_bytes(), (world.work / f"{folder}.json").read_bytes()))
    assert made[0][0] != made[1][0], "the two settings files are the same"
    assert made[0][1] == made[1][1]


def test_ts_30_another_order_of_seeds_is_another_list(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = (at / "test.toml").read_text(encoding="utf-8")
    assert "seeds = [1, 2, 3, 4, 5, 6]" in before
    (at / "test.toml").write_text(before.replace("[1, 2, 3, 4, 5, 6]", "[6, 5, 4, 3, 2, 1]"),
                                  encoding="utf-8")
    ran = holdout(monkeypatch, *ALL, "--out", "turned.json")
    assert ran.code == 0, ran
    old, new = (json.loads((at / name).read_text(encoding="utf-8"))
                for name in ("holdout.json", "turned.json"))
    assert new["test"][1]["seeds"] == [6, 5, 4, 3, 2, 1]
    assert new["test"][1]["seed_list_hash"] == ts.seed_list_hash([6, 5, 4, 3, 2, 1])
    assert new["test"][1]["seed_list_hash"] != old["test"][1]["seed_list_hash"]


def test_ts_30_the_file_holds_no_path_no_time_and_no_model(made: Path) -> None:
    import datetime

    text = (made / "holdout.json").read_text(encoding="utf-8")
    model = ts.plan_of(made / "train.toml").model
    for word in (str(made), str(made.resolve()), made.parent.name, str(Path.home()), ".toml",
                 "tools.json", model.name, model.base_url, model.provider, "OPENAI_API_KEY"):
        assert word not in text, word
    assert "/" not in text.replace("poisson-tasks.holdout-file/1", "")
    assert str(datetime.date.today().year) not in re.sub(r"[0-9a-f]{64}", "", text)


def test_ts_30_a_file_another_version_wrote_with_the_same_hashes_passes_and_says_so(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from importlib import metadata

    name = edited(at, "other.json", lambda held: held.update(poisson_tasks_version="9.8.7"))
    ran = check(monkeypatch, name, *ALL)
    assert ran.code == 0, ran
    assert ts.rows_named(ran.out, "rebuilt") == [
        "from 5 settings files, the same but for the version (the file says 9.8.7, this is "
        f"{metadata.version('poisson-tasks')})"], ran
    assert ts.rows_named(ran.out, "install") == []


@pytest.mark.parametrize("model", [
    ("--provider", "ollama", "--model", "some-local-model", "--no-price", "--token-cap", "1000"),
    ("--provider", "openai", "--model", "another-model", "--no-price", "--token-cap", "1000")],
    ids=["another provider", "another model"])
def test_ts_55_the_model_table_changes_no_byte_and_no_key_is_needed(
    model: Sequence[str], at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = (at / "test.toml").read_bytes()
    options = dict(EXAMPLE["test=test.toml"])
    ts.settings(at, "test.toml", options.pop("dials"), flags=(*ts.PAYMENTS_FLAGS, *model),
                **options)
    assert (at / "test.toml").read_bytes() != before
    ran = holdout(monkeypatch, *ALL, "--out", "again.json")
    assert ran.code == 0, ran
    assert (at / "again.json").read_bytes() == (at / "holdout.json").read_bytes()


# ---------------------------------------------------------------------------
# what it prints when it writes
# ---------------------------------------------------------------------------


def test_ts_31_the_printed_hash_is_the_sha256_of_the_whole_file(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = holdout(monkeypatch, *ALL, "--force")
    whole = ts.sha(at / "holdout.json")
    assert ran.first == "ok  wrote holdout.json: 2 train lists, 1 validation list, 2 test lists"
    assert ts.rows_named(ran.out, "sha256") == [whole]
    data = strict_json(holdout(monkeypatch, *ALL, "--force", "--json").out)
    assert (data["sha256"], data["file"], data["expected"]) == (whole, "holdout.json", None)


def test_ts_57_the_next_command_checks_the_file_with_every_settings_file(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv = [*ALL[:-4], "--test", "harder=test.toml", "--test", "b-test.toml"]
    ran = holdout(monkeypatch, *argv, "--out", "harder.json")
    (command,) = next_commands(ran.out)
    words = shlex.split(command)
    assert words[:2] == [ts.PROG, "holdout"], ran
    assert words[words.index("--check") + 1] == "harder.json"
    assert words[words.index("--hash") + 1] == ts.sha(at / "harder.json")
    pairs = {(words[index], words[index + 1]) for index in range(2, len(words), 2)}
    assert pairs >= {(argv[index], argv[index + 1]) for index in range(0, len(argv), 2)}, ran
    again = ts.run(words[1:], monkeypatch)
    assert again.code == 0, again
    assert again.first == "ok  harder.json is the file with that hash"
    assert ts.rows_named(again.out, "rebuilt") == ["from 5 settings files, byte for byte the same"]


def test_ts_31_each_list_has_its_row_and_the_comparison_its_own(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ts.settings(world.work, "train.toml", {"faults": (0, 1)}, seeds=range(1, 9), split="train",
                tools="payments")
    ts.settings(world.work, "validation.toml", {"faults": (0, 1)}, seeds=(9,), split="train",
                tools="payments")
    ts.settings(world.work, "test.toml", {"ratelimits": (1, 2)}, seeds=range(1, 7),
                tools="payments")
    ran = holdout(monkeypatch, "--train", "train.toml", "--validation", "validation.toml",
                  "--test", "test.toml")
    assert ran.code == 0, ran
    assert ts.rows_of(ran.out) == [
        ("sha256", ts.sha(world.work / "holdout.json")),
        ("train", "train on payments: 2 arms, 8 tasks each"),
        ("validation", "validation on payments: 2 arms, 1 task each"),
        ("test", "test on payments: 2 arms, 6 tasks each · ratelimits never trained on"),
        ("compared", OWN_COMPARED.format(30))]


# ---------------------------------------------------------------------------
# the hash, checked
# ---------------------------------------------------------------------------

POSITIONS: Mapping[str, Callable[[bytes], int]] = {
    "the first byte": lambda data: 0,
    "a byte of the schema's name": lambda data: data.index(b"holdout-file"),
    "a seed": lambda data: data.index(b'"seeds": [') + len(b'"seeds": ['),
    "the last byte": lambda data: len(data) - 1,
}


@pytest.mark.parametrize("position", list(POSITIONS))
def test_ts_32_one_changed_byte_is_found_before_the_file_is_read(
    position: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = bytearray((at / "holdout.json").read_bytes())
    given = ts.sha(bytes(data))
    data[POSITIONS[position](bytes(data))] ^= 1
    (at / "holdout.json").write_bytes(data)
    ran = holdout(monkeypatch, "--check", "holdout.json", "--hash", given, *ALL)
    assert (ran.code, ran.err) == (4, ""), ran
    assert ran.first == "changed  holdout.json is not the file with that hash"
    assert ts.rows_of(ran.out) == [("this file", ts.sha(bytes(data))), ("given", given)]


USAGE: Mapping[str, tuple[Sequence[str], str]] = {
    "--check with no hash": (
        ["--check", "holdout.json"],
        "--check needs --hash, the sha256 you wrote down when the file was made"),
    "a hash cut short": (["--check", "holdout.json", "--hash", "0a1b2c3d"],
                         "--hash takes the whole sha256, 64 characters of 0-9 and a-f"),
    "a hash with another letter": (["--check", "holdout.json", "--hash", "g" * 64],
                                   "--hash takes the whole sha256, 64 characters of 0-9 and a-f"),
    "--hash alone": ([*ALL, "--hash", "0" * 64], "--hash goes with --check FILE"),
    "--log alone": ([*ALL, "--log", "log.jsonl"], "--log goes with --check FILE"),
    "--out with --check": (
        ["--check", "holdout.json", "--hash", "0" * 64, "--out", "x.json"],
        "--out is for writing the file; --check writes nothing"),
    "--force with --check": (["--check", "holdout.json", "--hash", "0" * 64, "--force"],
                             "--force is for writing the file; --check writes nothing"),
}


@pytest.mark.parametrize("case", list(USAGE))
def test_ts_33_options_that_do_not_go_together_are_a_usage_error(
    case: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    argv, words = USAGE[case]
    before = snapshot(at)
    ran = holdout(monkeypatch, *argv)
    assert (ran.code, ran.out, ts.error_of(ran)) == (2, "", words), ran
    assert snapshot(at) == before


def snapshot(folder: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in folder.iterdir() if path.is_file()}


def test_ts_33_the_hash_in_capitals_is_the_same_hash(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = holdout(monkeypatch, "--check", "holdout.json", "--hash",
                  ts.sha(at / "holdout.json").upper())
    assert ran.code == 0, ran
    assert ran.first == "ok  holdout.json is the file with that hash"


def test_ts_52_writing_needs_a_test_list(at: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (at / "holdout.json").unlink()
    for argv in (ALL[:2], []):
        ran = holdout(monkeypatch, *argv)
        assert (ran.code, ran.out) == (2, ""), ran
        assert "--test" in ts.error_of(ran), ran
        assert not (at / "holdout.json").exists()


@pytest.mark.parametrize("key", INSTALL)
def test_ts_34_a_file_from_other_generators_fails_and_names_the_hash(
    key: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def other(held: dict[str, Any]) -> None:
        if key == "tokenizer":
            held[key]["sha256"] = "0" * 64
        else:
            held[key] = "0" * 64

    name = edited(at, "other.json", other)
    ran = check(monkeypatch, name)
    assert ran.code == 4, ran
    assert ran.first == "failed  this install makes other tasks than the file names"
    (row,) = ts.rows_named(ran.out, "install")
    assert {one for one in INSTALL if one in row} == {key}, ran
    data = strict_json(check(monkeypatch, name, "--json").out)
    assert (data["verdict"], data["install_differs"]) == ("failed", [key])


# ---------------------------------------------------------------------------
# the settings files, given to the check
# ---------------------------------------------------------------------------


def test_ts_35_the_same_settings_files_make_the_same_bytes(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = check(monkeypatch, "holdout.json", *ALL)
    assert ran.code == 0, ran
    assert ran.first == "ok  holdout.json is the file with that hash"
    assert ts.rows_named(ran.out, "rebuilt") == ["from 5 settings files, byte for byte the same"]
    assert strict_json(check(monkeypatch, "holdout.json", *ALL, "--json").out)["rebuilt"] is True


def changed_description(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count("the most recent refund") == 1
    path.write_text(text.replace("the most recent refund", "the most recent refunds"),
                    encoding="utf-8")


def not_rebuilt(ran: Ran) -> str:
    """The `rebuilt` row of a check that failed because the settings files no longer make it."""
    assert ran.code == 4, ran
    assert ran.first == "failed  the settings files given no longer make it", ran
    (row,) = ts.rows_named(ran.out, "rebuilt")
    assert ts.rows_named(ran.out, "compared") == [], ran
    return row


def test_ts_35_one_character_changed_in_a_tools_description_is_found(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    changed_description(at / "tools.json")
    ran = check(monkeypatch, "holdout.json", *ALL)
    assert not_rebuilt(ran) == ("from 5 settings files, not the same: tool_file_sha256 of the "
                                "world payments differs")
    data = strict_json(check(monkeypatch, "holdout.json", *ALL, "--json").out)
    assert (data["verdict"], data["rebuilt"]) == ("failed", False)


def test_ts_35_an_edit_after_which_the_files_no_longer_go_together_is_a_failed_check(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The refusal writing would give, in the check's own row, and never exit 1."""
    other = at / "other"
    other.mkdir()
    shutil.copy(at / "test.toml", other)
    (other / "tools.json").write_bytes(pb.tool_file())
    changed_description(other / "tools.json")
    argv = [word.replace("test.toml", "other/test.toml") if word == "test.toml" else word
            for word in ALL]
    row = not_rebuilt(check(monkeypatch, "holdout.json", *argv))
    assert row.startswith("from 5 settings files: train.toml and "), row
    assert "both call their tools payments, and their tool_file_sha256 differ" in row
    text = (at / "train.toml").read_text(encoding="utf-8")
    (at / "train.toml").write_text(text.replace('split = "train"\n', ""), encoding="utf-8")
    row = not_rebuilt(check(monkeypatch, "holdout.json", *ALL))
    assert "--train names train.toml, whose tasks are on the eval split" in row


@pytest.mark.parametrize("role", ["train", "test"])
def test_ts_35_an_edited_list_of_seeds_is_found_on_either_side(
    role: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = edited(at, "hand.json", lambda held: held[role][1]["seeds"].pop())
    row = not_rebuilt(check(monkeypatch, name, *ALL))
    assert row.startswith("from 5 settings files, not the same: "), row
    assert "seeds" in row and f"{role} list {role}" in row, row


FEW = {"train=train.toml": {"dials": {"faults": (0,)}, "seeds": range(1, 31), "split": "train",
                            "tools": "lights"},
       "test=test.toml": {"dials": {"faults": (2,)}, "seeds": range(1, 7), "tools": "lights"}}


def test_ts_35_an_edit_after_which_training_repeats_a_test_task_is_a_failed_check(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rooms were free text when the file was written, and are three names now."""
    write_settings(world.work, FEW)
    few = (world.work / "lights.json").read_text(encoding="utf-8")
    many = json.loads(few)
    for tool in many:
        del tool["function"]["parameters"]["properties"]["room"]["enum"]
    (world.work / "lights.json").write_text(json.dumps(many), encoding="utf-8")
    argv = arguments(FEW)
    ran = holdout(monkeypatch, *argv)
    assert ran.code == 0, ran
    (world.work / "lights.json").write_text(few, encoding="utf-8")
    assert holdout(monkeypatch, *argv, "--out", "no.json").code == 1
    assert "lights differs" in not_rebuilt(check(monkeypatch, "holdout.json", *argv))


def test_ts_35_a_file_written_by_hand_whose_lists_share_jobs_fails_though_it_rebuilds(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_settings(world.work, FEW)
    (world.work / "hand.json").write_bytes(ts.file_bytes(expected(world.work, FEW)))
    ran = check(monkeypatch, "hand.json", *arguments(FEW))
    assert ran.code == 4, ran
    assert ran.first == "failed  a task is in two of train, validation and test"
    assert ts.rows_named(ran.out, "rebuilt") == ["from 2 settings files, byte for byte the same"]
    (row,) = ts.rows_named(ran.out, "compared")
    pair = re.search(r"(\S+) seed (\d+) is the same job as (\S+) seed (\d+) in test\b", row)
    assert pair is not None, ran
    one, other = (ts.tasks_of("lights", arm, split, (int(seed),))[0]
                  for arm, split, seed in ((pair[1], "train", pair[2]), (pair[3], "eval", pair[4])))
    assert ts.job(one) == ts.job(other)


def test_ts_65_a_check_says_whether_the_tasks_were_compared_again(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On lights, where the file was written with both notes: they are not in the file, and a
    check with the settings files prints them again."""
    held = ts.all_tasks("lights", ["baddata:b2"], "eval", range(1, 31))
    mine = ts.all_tasks("lights", ["baddata:b0"], "train", range(1, 61))
    left = [seed for seed in range(1, 61) if seed not in ts.must_go(mine, held)]
    ts.settings(world.work, "left.toml", {"baddata": (0,)}, seeds=left, split="train",
                tools="lights")
    ts.settings(world.work, "bad.toml", {"baddata": (2,)}, seeds=range(1, 31), tools="lights")
    argv = ["--train", "left.toml", "--test", "bad.toml"]
    wrote = holdout(monkeypatch, *argv)
    notes = ts.rows_named(wrote.out, "note")
    assert (wrote.code, len(notes)) == (0, 2), wrote
    alone = check(monkeypatch, "holdout.json")
    assert alone.code == 0, alone
    assert ts.rows_named(alone.out, "tasks") == [NOT_COMPARED]
    assert ts.rows_named(alone.out, "note") + ts.rows_named(alone.out, "compared") == []
    again = check(monkeypatch, "holdout.json", *argv)
    assert again.code == 0, again
    assert ts.rows_named(again.out, "tasks") == []
    assert ts.rows_named(again.out, "note") == notes
    assert ts.rows_named(again.out, "compared") == ts.rows_named(wrote.out, "compared") == [
        OWN_COMPARED.format(len(left) + 30)]


def with_new_keys(held: dict[str, Any]) -> None:
    held["comment"] = "a later one"
    held["worlds"]["payments"]["owner"] = {"team": "refunds"}
    held["test"][1]["why"] = [1, 2]


def test_ts_61_keys_this_version_does_not_know_are_read_past_and_named(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    name = edited(at, "later.json", with_new_keys)
    log = {"world": "payments", "arm": "faults:f1", "split": "train", "seed": 1, "trained": True}
    (at / "log.jsonl").write_text(json.dumps(log) + "\n", encoding="utf-8")
    assert check(monkeypatch, name).code == 0
    assert check(monkeypatch, name, "--log", "log.jsonl").code == 0
    ran = check(monkeypatch, name, *ALL)
    assert ran.code == 0, ran
    (row,) = ts.rows_named(ran.out, "rebuilt")
    for key in ("comment", "worlds.owner", "test.why"):
        assert key in row, row
    assert "the version" not in row, row


# ---------------------------------------------------------------------------
# files that cannot be checked
# ---------------------------------------------------------------------------


def without(where: Callable[[dict[str, Any]], dict[str, Any]], key: str
            ) -> Callable[[dict[str, Any]], Any]:
    return lambda held: where(held).pop(key)


NO_KEY: Mapping[str, tuple[Callable[[dict[str, Any]], Any], str]] = {
    "seeds of a test list": (without(lambda held: held["test"][0], "seeds"), "seeds"),
    "a role": (without(lambda held: held, "validation"), "validation"),
    "a hash": (without(lambda held: held, "engine_hash"), "engine_hash"),
    "a world's tools": (without(lambda held: held["worlds"]["payments"], "tools"), "tools"),
}


@pytest.mark.parametrize("case", list(NO_KEY))
def test_ts_58_a_file_without_a_key_is_refused_by_the_keys_name(
    case: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    edit, key = NO_KEY[case]
    name = edited(at, "lacks.json", edit)
    ran = check(monkeypatch, name)
    assert (ran.code, ran.out) == (1, ""), ran
    said = ts.error_of(ran)
    assert said.startswith(f"lacks.json is a held-out file with no '{key}'"), ran
    assert said.endswith(", so it cannot be checked"), ran
    if case == "seeds of a test list":
        assert said == ("lacks.json is a held-out file with no 'seeds' in a test list, so it "
                        "cannot be checked")


@pytest.mark.parametrize("text", [
    "hello\n", '{"schema": "poisson-tasks.test-report/1"}\n', "[]\n", "file/2"],
    ids=["not JSON", "another schema", "a list", "format 2"])
def test_ts_58_a_file_of_another_kind_is_refused_by_the_schema_it_should_have(
    text: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if text == "file/2":
        edited(at, "other.json",
               lambda held: held.update(schema="poisson-tasks.holdout-file/2"))
    else:
        (at / "other.json").write_text(text, encoding="utf-8")
    ran = check(monkeypatch, "other.json")
    assert (ran.code, ran.out, ts.error_of(ran)) == (1, "", (
        "other.json is not a held-out file this Poisson Tasks reads "
        "(poisson-tasks.holdout-file/1)")), ran


def test_ts_58_a_file_that_is_not_there_is_refused(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = holdout(monkeypatch, "--check", "nothing.json", "--hash", "0" * 64)
    assert (ran.code, ran.out, ts.error_of(ran)) == (1, "", "there is no file at nothing.json")


# ---------------------------------------------------------------------------
# worlds
# ---------------------------------------------------------------------------


def one_test(folder: Path, name: str, **options: Any) -> None:
    ts.settings(folder, name, {"faults": (2,)}, **{"seeds": (1, 2), "tools": "payments",
                                                   **options})


def test_ts_36_one_name_for_two_worlds_is_refused_with_the_first_key_that_differs(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    flags = list(ts.PAYMENTS_FLAGS)
    one_test(at, "tools.toml", tools="acme", flags=("--own-file", "acme.json", "--own-name",
                                                    "payments"))
    one_test(at, "intents.toml", flags=tuple(word.replace("in the books", "in the ledger")
                                             for word in flags))
    (at / "changed.json").write_bytes(pb.tool_file())
    changed_description(at / "changed.json")
    one_test(at, "described.toml")
    text = (at / "described.toml").read_text(encoding="utf-8")
    (at / "described.toml").write_text(text.replace('"tools.json"', '"changed.json"'),
                                       encoding="utf-8")
    for name, key in (("tools", "tools"), ("intents", "intents"),
                      ("described", "tool_file_sha256")):
        ran = holdout(monkeypatch, "--train", "train.toml", "--test", f"{name}.toml", "--out",
                      "no.json")
        assert (ran.code, ran.out, ts.error_of(ran)) == (1, "", (
            f"train.toml and {name}.toml both call their tools payments, and their {key} differ, "
            "so they make different tasks; give one of them another [own] name")), ran


def test_ts_36_no_tools_of_a_teams_own_are_called_built_in(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    one_test(at, "named.toml", tools="acme", flags=("--own-file", "acme.json", "--own-name",
                                                    "built-in"))
    ran = holdout(monkeypatch, "--test", "named.toml", "--out", "no.json")
    assert (ran.code, ran.out) == (1, ""), ran
    assert ts.error_of(ran).startswith("named.toml ") and "built-in" in ts.error_of(ran), ran


# ---------------------------------------------------------------------------
# what stands beside a test list
# ---------------------------------------------------------------------------

TRAINED = {"dials": {"faults": (0, 1)}, "seeds": range(1, 5), "split": "train",
           "tools": "payments"}


def beside(world: World, monkeypatch: pytest.MonkeyPatch, held: Mapping[str, Any],
           *train: Mapping[str, Any]) -> str:
    """What is said of the test list `held` beside the train lists: what follows the ` · `."""
    argv = []
    for index, given in enumerate((*train, held)):
        options, last = dict(given), index == len(train)
        name = "test.toml" if last else f"train-{index}.toml"
        ts.settings(world.work, name, options.pop("dials"), **options)
        argv += ["--test" if last else "--train", name]
    ran = holdout(monkeypatch, *argv, "--force")
    assert ran.code == 0, ran
    (row,) = ts.rows_named(ran.out, "test")
    assert row.startswith("test on "), row
    return row.partition(" · ")[2]


WORDS: Mapping[str, tuple[ts.Dials, Sequence[int], str]] = {
    "a dial, and a level of a trained dial": (
        {"faults": (2,), "ratelimits": (1, 2), "baddata": (2,), "lagged": (1,)}, range(1, 5),
        "ratelimits, baddata and lagged never trained on; faults:f2 never trained on"),
    "two dials": ({"baddata": (1,), "lagged": (1,)}, (1,), "baddata and lagged never trained on"),
    "the plain level of another dial": (
        {"ratelimits": (0,)}, (1,),
        "ratelimits:r0 is the dial's plain level, so no new kind of work"),
    "the plain level of a dial that starts at 1": (
        {"depth": (1,)}, (1,), "depth:d1 is the dial's plain level, so no new kind of work"),
    "a trained arm at other seeds": ({"faults": (0, 1)}, range(5, 9),
                                     "faults:f0 and faults:f1 trained on, at other seeds"),
    "a trained arm at some of the same seeds": (
        {"faults": (0, 1)}, range(4, 9), "faults:f0 and faults:f1 trained on, with some of the "
                                         "same seed numbers on the other split"),
}


@pytest.mark.parametrize("case", list(WORDS))
def test_ts_38_the_row_of_a_test_list_says_what_training_never_sees(
    case: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    dials, seeds, words = WORDS[case]
    held = {"dials": dials, "seeds": seeds, "tools": "payments"}
    assert beside(world, monkeypatch, held, TRAINED) == words


def test_ts_38_with_no_train_list_it_says_so(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = {"dials": {"faults": (2,)}, "seeds": (1,), "tools": "payments"}
    assert beside(world, monkeypatch, held) == "no train list was given"


def test_ts_38_a_plain_level_beside_a_new_one_does_not_make_the_dial_twice_new(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`ratelimits` at 0 and 1: the dial is new for its level 1, and level 0 is said to repeat
    trained work."""
    held = {"dials": {"ratelimits": (0, 1)}, "seeds": (1,), "tools": "payments"}
    said = beside(world, monkeypatch, held, TRAINED)
    assert said == ("ratelimits never trained on; ratelimits:r0 is the dial's plain level, so no "
                    "new kind of work")
    assert not re.search(r"ratelimits:r0[^;]* never trained on", said)


def test_ts_38_a_dial_trained_on_in_another_world_is_still_new_in_this_one(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Training sees `ratelimits` on lights only."""
    held = {"dials": {"ratelimits": (2,)}, "seeds": (1,), "tools": "payments"}
    elsewhere = {"dials": {"ratelimits": (2,)}, "seeds": (1, 2), "split": "train",
                 "tools": "lights"}
    assert beside(world, monkeypatch, held, TRAINED, elsewhere) == "ratelimits never trained on"
    here = {"dials": {"ratelimits": (1,)}, "seeds": (1, 2), "split": "train", "tools": "payments"}
    assert beside(world, monkeypatch, held, TRAINED, here) == "ratelimits:r2 never trained on"


def test_ts_38_on_the_built_in_tasks_too(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    trained = {"dials": {"depth": (1, 3)}, "seeds": (1, 2), "split": "train"}
    held = {"dials": {"depth": (5,), "timeouts": (0, 1)}, "seeds": (1, 2)}
    assert beside(world, monkeypatch, held, trained) == (
        "timeouts never trained on; depth:d5 never trained on; timeouts:o0 is the dial's plain "
        "level, so no new kind of work")


def test_ts_37_a_world_training_never_sees_names_only_the_tools_it_shares(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = {"dials": {"faults": (1,)}, "seeds": (1,)}
    shared = {tool["name"] for tool in json.loads(ts.ACME.read_text(encoding="utf-8"))["tools"]
              } & set(pb.INTENTS)
    assert shared == {"notify_customer"}
    assert beside(world, monkeypatch, {**held, "tools": "acme"}, TRAINED) == (
        "a world never trained on; notify_customer also in a trained world")
    assert beside(world, monkeypatch, {**held, "tools": "lights"}, TRAINED) == (
        "a world never trained on")


@pytest.mark.parametrize("indent", [None, 4], ids=["on one line", "indented"])
def test_ts_37_the_trained_tools_under_another_name_are_no_new_world(
    indent: int | None, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reformatted copy of the tool file: other bytes, the same contract."""
    ts.put_tools(world.work)
    held = json.loads(pb.tool_file())
    (world.work / "copy.json").write_text(json.dumps(held, indent=indent), encoding="utf-8")
    ts.settings(world.work, "train.toml", {"faults": (0, 1)}, seeds=(1, 2), split="train",
                tools="payments")
    text = ts.settings_text({"ratelimits": (2,)}, seeds=(3,), tools="payments")
    text = text.replace('"tools.json"', '"copy.json"').replace('name = "payments"',
                                                               'name = "payments-two"')
    assert '"copy.json"' in text and '"payments-two"' in text
    (world.work / "test.toml").write_text(text, encoding="utf-8")
    ran = holdout(monkeypatch, "--train", "train.toml", "--test", "test.toml")
    assert ran.code == 0, ran
    (row,) = ts.rows_named(ran.out, "test")
    assert row == ("test on payments-two: 1 arm, 1 task each · the same tools as payments, which is "
                   "trained on, under another name")
    worlds = json.loads((world.work / "holdout.json").read_text(encoding="utf-8"))["worlds"]
    assert worlds["payments"]["tool_spec_hash"] == worlds["payments-two"]["tool_spec_hash"]
    assert worlds["payments"]["tool_file_sha256"] != worlds["payments-two"]["tool_file_sha256"]


# ---------------------------------------------------------------------------
# names, and where the file goes
# ---------------------------------------------------------------------------


def names_in(path: Path, role: str = "test") -> list[tuple[str, str]]:
    return [(one["name"], one["world"])
            for one in json.loads(path.read_text(encoding="utf-8"))[role]]


def test_ts_53_a_list_is_called_what_it_is_given_or_its_files_name(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copy(at / "test.toml", at / "a=b.toml")
    one_test(at, "far.toml", tools="acme")
    for argv, wanted in (
            (["--test", "test.toml"], [("test", "payments")]),
            (["--test", "harder=test.toml"], [("harder", "payments")]),
            (["--test", "cut=a=b.toml"], [("cut", "payments")]),
            (["--test", "both=test.toml", "--test", "both=far.toml"],
             [("both", "acme"), ("both", "payments")])):
        ran = holdout(monkeypatch, *argv, "--out", "named.json", "--force")
        assert ran.code == 0, ran
        assert names_in(at / "named.json") == wanted


def test_ts_53_two_lists_of_one_role_name_and_world_are_refused(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    one_test(at, "mixed.toml")
    ran = holdout(monkeypatch, "--test", "test.toml", "--test", "test=mixed.toml", "--out",
                  "no.json")
    assert (ran.code, ran.out, ts.error_of(ran)) == (1, "", (
        "test.toml and mixed.toml are both the test list test on payments, so nobody could tell "
        "them apart; give one another name, as --test NAME=mixed.toml")), ran
    # one name in two roles is two lists
    ran = holdout(monkeypatch, "--train", "same=train.toml", "--test", "same=test.toml", "--out",
                  "two.json")
    assert ran.code == 0, ran


@pytest.mark.parametrize("typed", ["=test.toml", "name="])
def test_ts_53_a_list_with_no_name_or_no_file_is_a_usage_error(
    typed: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = holdout(monkeypatch, "--test", typed, "--out", "no.json")
    assert (ran.code, ran.out) == (2, ""), ran
    assert "--test" in ts.error_of(ran) and "NAME=FILE" in ts.error_of(ran), ran
    assert not (at / "no.json").exists()


def test_ts_54_the_file_goes_to_the_current_folder_or_where_out_says(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = (at / "holdout.json").read_bytes()
    here = at / "somewhere"
    here.mkdir()
    ran = holdout(monkeypatch, *ALL, "--out", "somewhere/mine.json")
    assert (ran.code, (here / "mine.json").read_bytes()) == (0, held), ran
    assert ran.first.startswith("ok  wrote somewhere/mine.json: "), ran
    monkeypatch.chdir(here)
    ran = holdout(monkeypatch, *[word if word.startswith("--") else f"../{word}" for word in ALL])
    assert (ran.code, (here / "holdout.json").read_bytes()) == (0, held), ran


def test_ts_54_a_folder_that_is_not_there_is_refused_and_not_made(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = holdout(monkeypatch, *ALL, "--out", "nowhere/holdout.json")
    assert (ran.code, ran.out) == (1, ""), ran
    assert "there is no folder nowhere" in ts.error_of(ran), ran
    assert not (at / "nowhere").exists()


def test_ts_39_a_file_already_there_is_refused_with_the_whole_command(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (at / "holdout.json").write_bytes(b"mine\n")
    ran = holdout(monkeypatch, *ALL)
    assert (ran.code, ran.out) == (1, ""), ran
    assert ts.error_of(ran) == "holdout.json is already there; pass --force to write it again"
    (command,) = next_commands(ran.err)
    assert (at / "holdout.json").read_bytes() == b"mine\n"
    words = shlex.split(command)
    assert words == [ts.PROG, "holdout", *ALL, "--force"]
    assert ts.run(words[1:], monkeypatch).code == 0
    assert json.loads((at / "holdout.json").read_text(encoding="utf-8")) == expected(at, EXAMPLE)


REFUSED: Mapping[str, Sequence[str]] = {
    "a train list on the eval split": ("--train", "other.toml", "--test", "test.toml"),
    "a test list on the train split": ("--test", "train.toml"),
    "a settings file that is not there": ("--train", "train.toml", "--test", "nothing.toml"),
    "a settings file that cannot be read": ("--train", "train.toml", "--test", "broken.toml"),
    "seeds in two roles": ("--train", "train.toml", "--validation", "again=train.toml", "--test",
                           "test.toml"),
    "two worlds of one name": ("--train", "train.toml", "--test", "clash.toml"),
    "two lists of one name": ("--test", "test.toml", "--test", "test=other.toml"),
    "no test list": ("--train", "train.toml"),
}


@pytest.mark.parametrize("case", list(REFUSED))
def test_ts_39_a_refused_command_leaves_the_file_that_was_there_and_writes_no_other(
    case: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With `--force`, so that nothing but the refusal keeps the old file."""
    one_test(at, "other.toml")
    one_test(at, "clash.toml", tools="acme", flags=("--own-file", "acme.json", "--own-name",
                                                    "payments"))
    (at / "broken.toml").write_text("version = 1\n[measure\n", encoding="utf-8")
    before = snapshot(at)
    ran = holdout(monkeypatch, *REFUSED[case], "--force")
    assert (ran.code, ran.out) == (2 if case == "no test list" else 1, ""), ran
    assert ts.error_of(ran)
    assert snapshot(at) == before
    ran = holdout(monkeypatch, *REFUSED[case], "--out", "new.json")
    assert ran.code in (1, 2), ran
    assert snapshot(at) == before


# ---------------------------------------------------------------------------
# what it needs, and what it does not
# ---------------------------------------------------------------------------


def test_ts_40_it_makes_no_built_in_task_and_reads_no_key(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Built-in tasks are compared by split and seed.  A connection fails every test here."""
    held = (at / "holdout.json").read_bytes()

    def never(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("holdout made a built-in task or read a key")

    patch_everywhere(monkeypatch, "poisson_tasks.tasks", "generate", never)
    patch_everywhere(monkeypatch, "poisson_tasks.providers", "key_is_set", never)
    ran = holdout(monkeypatch, *ALL, "--force")
    assert ran.code == 0, ran
    assert (at / "holdout.json").read_bytes() == held
    assert ts.rows_named(ran.out, "compared") == [
        "built-in tasks by split and seed, which name the record a task is about; 60 tasks on your "
        "own tools by request and right calls; no task is in two of train, validation and test"]
    assert check(monkeypatch, "holdout.json", *ALL).code == 0


def test_ts_40_it_works_where_verifiers_cannot_be_imported(at: Path) -> None:
    code = ("import sys; sys.modules['verifiers'] = None\n"
            "from poisson_tasks.cli import main\n"
            "sys.exit(main(sys.argv[1:], prog='poisson-tasks'))")
    done = subprocess.run([sys.executable, "-c", code, "holdout", *ALL, "--out", "plain.json"],
                          cwd=at, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (at / "plain.json").read_bytes() == (at / "holdout.json").read_bytes()


@pytest.mark.parametrize("look", ["plain", "pretty"])
def test_ts_40_progress_is_shown_on_a_terminal_and_nowhere_else(look: str, world: World) -> None:
    ts.settings(world.work, "test.toml", {"faults": (0, 1, 2)}, seeds=range(1, 201),
                tools="payments")
    argv = ["holdout", "--test", "test.toml", "--force", *(["--plain"] if look == "plain" else [])]
    env = pretty_env(world)
    code, out, err = in_terminals(argv, env, world)
    assert code == 0, (out, err)
    assert re.search(r"\d", stripped(err)), "nothing was shown while the tasks were made"
    assert "error" not in err and "Traceback" not in err, err
    code, out, err = in_terminals(argv, env, world, stderr_tty=False)
    assert (code, err) == (0, ""), out


# ---------------------------------------------------------------------------
# --json
# ---------------------------------------------------------------------------


def test_ts_56_one_shape_of_document_for_a_written_file_and_every_check(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = {"world": "payments", "arm": "faults:f1", "split": "train", "seed": 1, "trained": True}
    (at / "log.jsonl").write_text(json.dumps(log) + "\n", encoding="utf-8")
    whole, zeros = ts.sha(at / "holdout.json"), "0" * 64
    settled = {"file": "holdout.json", "sha256": whole}
    cases: Mapping[str, tuple[Ran, int, dict[str, Any]]] = {
        "write": (holdout(monkeypatch, *ALL, "--force", "--json"), 0, {
            "verdict": "ok", "expected": None, "install_differs": None, "rebuilt": None,
            "notes": [], "log": None}),
        "check": (check(monkeypatch, "holdout.json", "--json"), 0, {
            "verdict": "ok", "expected": whole, "install_differs": [], "rebuilt": None,
            "notes": None, "log": None}),
        "with the settings files": (check(monkeypatch, "holdout.json", *ALL, "--json"), 0, {
            "verdict": "ok", "expected": whole, "install_differs": [], "rebuilt": True,
            "notes": [], "log": None}),
        "another hash": (holdout(monkeypatch, "--check", "holdout.json", "--hash", zeros,
                                 "--json"), 4, {
            "verdict": "changed", "expected": zeros, "install_differs": None, "rebuilt": None,
            "notes": None, "log": None}),
        "with a log": (check(monkeypatch, "holdout.json", "--log", "log.jsonl", "--json"), 0, {
            "verdict": "ok", "expected": whole, "install_differs": [], "rebuilt": None,
            "notes": None, "log": {"episodes": 1, "trained": 1, "outside": 0,
                                   "at_test_seeds_not_trained": 0, "not_trained_unknown": 0,
                                   "reasons": []}}),
    }
    for case, (ran, code, wanted) in cases.items():
        assert ran.code == code, (case, str(ran))
        keys = json_keys(ran.out)
        assert keys == [*DOCUMENT, *(["next"] if case == "write" else [])], case
        held = strict_json(ran.out)
        assert held["schema"] == ts.SCHEMA
        assert {key: held[key] for key in wanted} == wanted, case
        assert {key: held[key] for key in settled} == settled, case


def test_ts_56_a_refusals_document_has_only_its_words_and_what_to_do_next(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    there = holdout(monkeypatch, *ALL, "--json")
    assert there.code == 1, there
    assert json_keys(there.out) == ["schema", "verdict", "sentence", "next"], there
    ran = holdout(monkeypatch, "--test", "train.toml", "--out", "no.json", "--json")
    assert ran.code == 1, ran
    assert json_keys(ran.out) == ["schema", "verdict", "sentence"], ran
    held = strict_json(ran.out)
    assert (held["schema"], held["verdict"]) == (ts.SCHEMA, "refused")
    usage = holdout(monkeypatch, "--json")
    assert (usage.code, usage.out) == (2, ""), usage
