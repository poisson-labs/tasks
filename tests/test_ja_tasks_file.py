"""`verify --tasks` and `serve --tasks` read a tasks file only when each line is whole.

A line of a tasks file carries its task's id, which is a digest of everything else the task is:
its request, its tools, its goal, its reference solution and its wrong answers.  Reading a line
makes the id again.  Frozen as tests:

- **JC1**: a file `generate` wrote is read, built-in and on your own tools, blank lines between
  its lines included, and so is one whose tools' descriptions hold a line separator that JSON
  leaves as it is (U+2028, U+0085): a line ends at a newline and nowhere else;
- **JC2**: a line changed in any field of its task is refused by its number in the file, exit 1, in
  one line, whichever task of the file is asked for, by `verify` (with `--self-check` and with
  `--transcript`, plain and `--json`) and by `serve`;
- **JC3**: the lines earlier releases wrote are read as they were, with no line about their age:
  `tests/fixtures/ja/task-lines-<release>.jsonl` holds lines written by the last release of each
  own-tools generator (0.2.2, 0.3.3, 0.4.8 and 0.5.0), six each, and this release makes the id of
  every one again.  Every release from 0.1.0 made its ids alike, so a change that breaks one here
  would refuse files people hold.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import World, world
from tests.ty_support import attempts, call, document, envelope, generated, judged, refused, task

__all__ = ["world"]

HELD = Path(__file__).with_name("fixtures") / "ja"
RELEASES = ("0.2.2", "0.3.3", "0.4.8", "0.5.0")

NOT_THE_TASKS = {"idx", "name", "description", "image", "workdir", "network_allow",
                 "network_block", "artifacts", "timeout", "resources"}
"""The keys of a line that are verifiers' own and say nothing of the task."""


def lines_of(kind: str, world: World, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Three lines `generate` wrote: a built-in arm's, or one on your own tools."""
    if kind == "own":
        path = generated(world, monkeypatch, "depth", per_arm=3)["depth:d2"]
    else:
        ran = call(["generate", "--arm", "depth:d1+h8", "--tasks-per-level", "3"], monkeypatch)
        assert ran.code == 0, ran
        (path,) = [str(p) for p in Path("tasks").glob("*.jsonl")]
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 3
    return rows


def write(rows: list[dict[str, Any]], between: str = "\n") -> None:
    Path("held.jsonl").write_text(between.join(json.dumps(row) for row in rows) + "\n",
                                  encoding="utf-8")


def another(value: Any) -> Any:
    """A value of the same type that is not `value`."""
    if isinstance(value, bool):
        return not value
    if isinstance(value, int):
        return value + 1
    if isinstance(value, str):
        return value + "x"
    if isinstance(value, dict):
        return {**value, "added": 1} if not value else dict(list(value.items())[:-1])
    return value[:-1]


@pytest.mark.parametrize("kind", ["built-in", "own"])
def test_jc1_a_file_as_generate_wrote_it_is_read(
    kind: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = lines_of(kind, world, monkeypatch)
    for between in ("\n", "\n\n"):
        write(rows, between)
        for place in (1, 2, 3):
            code, found = document(
                ["verify", "--tasks", "held.jsonl", "--task", str(place), "--self-check"],
                monkeypatch)
            assert (code, found["task_id"]) == (0, rows[place - 1]["task_id"]), found


def test_jc1_a_line_ends_at_a_newline_and_nowhere_else(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks.arms import arm_from_id
    from poisson_tasks.own import apply_effects, read_tools
    from poisson_tasks.own.generator import GENERATOR_VERSION, generate
    from poisson_tasks.task_lines import _own_data_from_bundle

    takes = {"type": "object", "required": ["order_id"],
             "properties": {"order_id": {"type": "string", "minLength": 6, "maxLength": 6}}}
    tools = [{"type": "function", "function": {"name": name, "description": says,
                                               "parameters": takes}}
             for name, says in (("get_order", "Look up\u2028an order\x85 by id."),
                                ("refund_order", "Refund an order."))]
    orders = apply_effects(read_tools(json.dumps(tools).encode(), name="orders").toolset,
                           read=["get_order"], write=["refund_order"])
    arm = arm_from_id("faults:f0", generator_version=GENERATOR_VERSION)
    lines = [_own_data_from_bundle(generate(orders, arm, seed)).model_dump_json()
             for seed in (404, 405)]
    assert all("\u2028" in line and "\x85" in line for line in lines)
    Path("held.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for place, line in enumerate(lines, start=1):
        code, found = document(["verify", "--tasks", "held.jsonl", "--task", str(place),
                                "--self-check"], monkeypatch)
        assert (code, found["task_id"]) == (0, json.loads(line)["task_id"]), found
    row = json.loads(lines[1])
    row["request"] += "x"
    Path("held.jsonl").write_text(lines[0] + "\n" + json.dumps(row, ensure_ascii=False) + "\n",
                                  encoding="utf-8")
    refused(call(["verify", "--tasks", "held.jsonl", "--self-check"], monkeypatch), "line 2")


@pytest.mark.parametrize("kind", ["built-in", "own"])
def test_jc2_a_line_changed_in_any_field_of_its_task_is_refused_by_its_number(
    kind: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = lines_of(kind, world, monkeypatch)
    fields = [name for name, value in rows[1].items()
              if name not in NOT_THE_TASKS and value not in ([], {}, None)]
    assert len(fields) >= 18, fields
    for name in fields:
        changed = [rows[0], {**rows[1], name: another(rows[1][name])}, rows[2]]
        write(changed)
        for place in ("1", "2"):
            line = refused(call(["verify", "--tasks", "held.jsonl", "--task", place,
                                 "--self-check"], monkeypatch), "held.jsonl", "line 2")
            assert "line 1" not in line and "line 3" not in line, (name, line)


@pytest.mark.parametrize("kind", ["built-in", "own"])
def test_jc2_the_number_is_the_lines_place_in_the_file_and_each_way_of_asking_refuses(
    kind: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = lines_of(kind, world, monkeypatch)
    rows[2]["reference_calls"] = rows[2]["reference_calls"][:-1]
    write(rows, "\n\n")  # the third task is on the fifth line
    Path("attempt.json").write_text(json.dumps(envelope((), "Done.")), encoding="utf-8")
    for more in (["--self-check"], ["--transcript", "attempt.json"]):
        refused(call(["verify", "--tasks", "held.jsonl", *more], monkeypatch), "line 5")
    ran = call(["verify", "--tasks", "held.jsonl", "--self-check", "--json"], monkeypatch)
    assert ran.code == 1 and json.loads(ran.out)["verdict"] == "refused", ran
    assert "line 5" in json.loads(ran.out)["sentence"], ran


def test_jc2_serve_refuses_a_changed_line_and_serves_nothing(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.ty_serve_support import serve_once

    rows = lines_of("own", world, monkeypatch)
    rows[1]["request"] += " And one more thing."
    write(rows)
    for more in ([], ["--http"]):
        ended = serve_once(["--tasks", "held.jsonl", "--task", "1", *more], world)
        assert ended.code == 1 and ended.out == "", ended
        (line,) = [line for line in ended.err.splitlines() if line.startswith("error: ")]
        assert "line 2" in line and "held.jsonl" in line, ended


@pytest.mark.parametrize("release", RELEASES)
def test_jc3_the_lines_an_earlier_release_wrote_are_read_as_they_were(
    release: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = (HELD / f"task-lines-{release}.jsonl").read_text(encoding="utf-8")
    rows = [json.loads(line) for line in text.splitlines()]
    assert len(rows) == 6 and sum("set_name" in row for row in rows) == 3
    Path("held.jsonl").write_text(text, encoding="utf-8")
    for place, row in enumerate(rows, start=1):
        argv = ["verify", "--tasks", "held.jsonl", "--task", str(place), "--self-check"]
        ran = call(argv, monkeypatch)
        assert (ran.code, ran.word, ran.err) == (0, "ok", ""), (release, place, str(ran))
        _code, found = document(argv, monkeypatch)
        assert found["task_id"] == row["task_id"], (release, place)


def test_jc3_an_attempt_at_a_whole_file_is_judged_as_its_calls_are(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = generated(world, monkeypatch, "depth", per_arm=2)["depth:d2"]
    for place in (1, 2):
        bundle = task("depth:d2", place=place)
        for name, (calls, reply, limit) in attempts(bundle).items():
            want = judged(bundle, calls, reply=reply, limit=limit)
            Path("attempt.json").write_text(
                json.dumps(envelope(calls, "Done." if reply else None, limit)), encoding="utf-8")
            _code, found = document(["verify", "--tasks", path, "--task", str(place),
                                     "--transcript", "attempt.json"], monkeypatch)
            assert found["label"] == want.label, name
