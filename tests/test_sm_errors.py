"""Where a tool file is broken, and which option is not one.

- **SM6.1**: a tool file that is broken JSON is refused with the line and the column it breaks at,
  and what is wrong there in plain words;
- **SM6.2**: so is one that is broken YAML;
- **SM6.3**: a file that is not UTF-8 text is refused with its line;
- **SM6.4**: a file that parses and is none of the shapes Tasks reads, and one the readers refuse a
  tool of, are refused in the words they were;
- **SM6.5**: every command that reads the file says the same;
- **SM6.6**: an option that is not one is named, with the closest there is, before a required one
  that is missing is asked for;
- **SM6.7**: a value is never taken for an option, and a command line that was right still is.
"""

from __future__ import annotations

import json

import pytest

from tests import nc_support as nc
from tests.fd5_support import Ran, World, invoke, world
from tests.ty_support import PROG

__all__ = ["world"]

BROKEN_JSON = {
    "a comma": ('[{"name": "a"}\n {"name": "b"}]', 2, 2, "a comma is missing before this"),
    "a colon": ('{"tools" []}', 1, 10, "a colon is missing before this"),
    "a name": ('{"tools": [],, "a": 1}', 1, 14, "a name in double quotes belongs here"),
    "a value": ('{"tools": [1, , 2]}', 1, 15, "a value belongs here"),
    "a closing quote": ('{"name": "a,\n "b": 1}', 1, 13, "a line break or a tab stands inside a "
                        "text, where a closing quote may be missing"),
    "an escape": (r'{"name": "\d"}', 1, 11, "this backslash starts no escape that JSON has"),
    "more": ('{"tools": []}\n{"tools": []}', 2, 1, "the JSON ends before this, and more follows"),
    "cut off": ('[{"name": "a"}, {"name": "b"', 1, 29, "the file ends with something left open"),
}
"""Files that are broken in one place, by what is wrong, with the line and column counted by hand."""

BROKEN_YAML = {
    "left open": ("openapi: 3.0.0\npaths:\n  /a: {get: x\n  /b: 1\n", 4, 5),
    "uneven": ("openapi: 3.0.0\npaths:\n  /a:\n    get: x\n   post: y\n", 5, 4),
}


def _init(world: World, monkeypatch: pytest.MonkeyPatch, name: str, data: bytes) -> Ran:
    (world.work / name).write_bytes(data)
    ran = invoke(["init", *nc.QUIET, "--force", "--own-file", name], prog=PROG,
                 monkeypatch=monkeypatch)
    assert ran.code == 1 and ran.out == "", ran
    assert not (world.work / "tasks.toml").exists()
    return ran


@pytest.mark.parametrize("what", list(BROKEN_JSON))
def test_sm6_1_broken_json_is_refused_with_its_place(
    what: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    text, line, column, words = BROKEN_JSON[what]
    with pytest.raises(json.JSONDecodeError):
        json.loads(text)
    ran = _init(world, monkeypatch, "tools.json", text.encode("utf-8"))
    assert ran.err_lines == [
        f"error: tools.json: not JSON at line {line}, column {column}: {words}"], ran


def test_sm6_1_the_byte_order_mark_does_not_move_the_place(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    text, line, column, words = BROKEN_JSON["a colon"]
    ran = _init(world, monkeypatch, "tools.json", b"\xef\xbb\xbf" + text.encode("utf-8"))
    assert ran.err_lines == [
        f"error: tools.json: not JSON at line {line}, column {column}: {words}"], ran


@pytest.mark.parametrize("what", list(BROKEN_YAML))
def test_sm6_2_broken_yaml_is_refused_with_its_place(
    what: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    text, line, column = BROKEN_YAML[what]
    ran = _init(world, monkeypatch, "openapi.yaml", text.encode("utf-8"))
    assert ran.err_lines == [
        f"error: openapi.yaml: not YAML at line {line}, column {column}: the lines up to here "
        "leave something open, or are indented unevenly"], ran


def test_sm6_2_a_tab_in_yaml_is_said_to_be_one(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = _init(world, monkeypatch, "openapi.yaml", b"openapi: 3.0.0\npaths:\n\t/a: 1\n")
    assert ran.err_lines == ["error: openapi.yaml: not YAML at line 3, column 1: a tab stands "
                             "where YAML takes spaces"], ran


def test_sm6_3_a_byte_that_is_not_utf_8_is_refused_with_its_line(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = _init(world, monkeypatch, "tools.json", '{"a": 1,\n"b": "é"}'.encode("latin-1"))
    assert ran.err_lines == [
        "error: tools.json: line 2 holds a byte that is not UTF-8 text"], ran


@pytest.mark.parametrize("data", [b'{"name": "a"}', b"just some words\n", b"[1, 2]"])
def test_sm6_4_a_file_that_parses_and_is_no_tool_file_is_refused_as_it_was(
    data: bytes, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = _init(world, monkeypatch, "tools.json", data)
    assert ran.err.startswith("error: tools.json: the file matches none of the three shapes "
                              "Tasks reads: an OpenAI tools list"), ran


def test_sm6_5_every_command_that_reads_the_file_says_so(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools = world.work / "tools.json"
    tools.write_bytes(nc.PAYDESK.read_bytes())
    assert invoke(nc.init_argv(), prog=PROG, monkeypatch=monkeypatch).code == 0
    broken = nc.PAYDESK.read_text(encoding="utf-8").replace(",", "", 1)
    with pytest.raises(json.JSONDecodeError) as found:
        json.loads(broken)
    tools.write_text(broken, encoding="utf-8")
    said = f"not JSON at line {found.value.lineno}, column {found.value.colno}: a comma is missing"
    for argv in (["generate"], ["test", "--agent", "true"], ["doctor", "--offline"]):
        ran = invoke(argv, prog=PROG, monkeypatch=monkeypatch)
        assert ran.code != 0 and said in ran.out + ran.err, ran


# ---------------------------------------------------------------------------
# an option there is none of
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("argv", "said"), [
    (["test", "--agnt", "python agent.py"],
     "--agnt is not an option of poisson-tasks test; did you mean --agent?"),
    (["init", "--ys"], "--ys is not an option of poisson-tasks init; did you mean --yes?"),
    (["run", "--dry-rn", "--ofline"],
     "--dry-rn is not an option of poisson-tasks run; did you mean --dry-run?"),
    (["card", "--publishd=1"],
     "--publishd is not an option of poisson-tasks card; did you mean --published?"),
    (["init", "--zzzz"],
     "--zzzz is not an option of poisson-tasks init; poisson-tasks init --help lists them"),
    (["--vrsion"], "--vrsion is not an option of poisson-tasks; did you mean --version?"),
])
def test_sm6_6_an_option_that_is_not_one_is_named_with_the_closest(
    argv: list[str], said: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = invoke(argv, prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 2 and ran.out == "", ran
    assert ran.err_lines == [f"error: {said}"], ran


def test_sm6_7_a_value_is_not_an_option(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    missing = "error: there is no settings file at tasks.toml; "
    for argv in (["test", "--agent", "python agent.py --agnt x"], ["test", "--agent=python --x"],
                 ["test", "--agent", "true", "--attempts=2"], ["test", "--agent", "--x y"]):
        ran = invoke(argv, prog=PROG, monkeypatch=monkeypatch)
        assert ran.code == 1 and ran.err.startswith(missing), ran
    required = invoke(["test"], prog=PROG, monkeypatch=monkeypatch)
    assert required.code == 2, required
    assert required.err_lines == ["error: the following arguments are required: --agent"], required
    stray = invoke(["run", "-q"], prog=PROG, monkeypatch=monkeypatch)
    assert stray.code == 2 and stray.err_lines == ["error: unrecognized arguments: -q"], stray
