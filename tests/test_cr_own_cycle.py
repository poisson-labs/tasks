"""A tool file that refers to itself is refused in one line, by every command and by the tool
file's contract hash.

A YAML file can hold itself (an alias inside its own anchor), and an OpenAPI document's
parameter or request body can be a `$ref` that leads back to itself.  Neither has an end to
read.

- **The contract hash.**  `provenance.tool_spec_hash` on a YAML file that holds itself is the
  one-line `ValueError` its docstring promises, naming the place.  Guard: an alias used twice
  that does not hold itself is not a cycle, and hashes as the same file written out.
- **`init`.**  `init --own-file` on such a file is refused in one `error:` line that names the
  file and says there is a cycle, exit 1, with nothing written; under `--json` the document's
  verdict is `refused` and its sentence says the same.
- **The commands that read a settings file.**  When the file `[own] file` names holds itself,
  `generate`, `export`, `run`, `verify`, `serve`, `test` and `card` each refuse in one line
  that names the file and the cycle, exit 1, and `doctor` says so on its tools row, exit 4;
  none ends in an unexpected failure.  `export`, `run` and `card` need the verifiers extra to
  get as far as the tool file.
- **Nesting too deep to read** is refused the same way, naming the file.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import World, error_lines, invoke, strict_json, world, write_config
from tests.o1_support import fixture

__all__ = ["world"]

PROG = "poisson-tasks"
QUIET = ["--yes", "--no-fetch", "--no-check-key"]
MODEL = ["--provider", "openai", "--model", "m", "--api-key-env", "OPENAI_API_KEY", "--no-price"]
FLOWS = ["--own-flow", "search_orders.orders[].order_id:get_order.order_id",
         "--own-flow", "get_order.order_id:refund_order.order_id"]
ID = {"type": "string", "maxLength": 8}

SELF_HOLDING_YAML = b"""tools:
  - name: set_flag
    description: Sets a flag.
    inputSchema: &s
      type: object
      properties:
        flag: {type: string, enum: [on, off]}
        child: *s
    annotations: {readOnlyHint: false}
  - name: get_thing
    description: Gets a thing.
    inputSchema: {type: object, properties: {id: {type: string, maxLength: 8}}, required: [id]}
    annotations: {readOnlyHint: true}
"""
SELF_HOLDING_PLACE = "/tools/0/inputSchema/properties/child"

SHARED_ALIAS_YAML = b"""tools:
  - name: set_flag
    description: Sets a flag.
    inputSchema:
      type: object
      properties:
        flag: &f {type: string, enum: [on, off]}
        other: *f
    annotations: {readOnlyHint: false}
"""
SHARED_ALIAS_WRITTEN_OUT = b"""tools:
  - name: set_flag
    description: Sets a flag.
    inputSchema:
      type: object
      properties:
        flag: {type: string, enum: [on, off]}
        other: {type: string, enum: [on, off]}
    annotations: {readOnlyHint: false}
"""


def openapi(parameters: Any = None, body: Any = None, components: Any = None) -> bytes:
    post: dict[str, Any] = {"operationId": "set_flag", "summary": "Sets a flag.",
                            "responses": {"200": {"description": "ok"}}}
    if parameters is not None:
        post["parameters"] = parameters
    if body is not None:
        post["requestBody"] = body
    get = {"operationId": "get_thing", "summary": "Gets a thing.",
           "parameters": [{"name": "id", "in": "path", "required": True, "schema": ID}],
           "responses": {"200": {"description": "ok"}}}
    return json.dumps({"openapi": "3.1.0", "info": {"title": "t", "version": "1"},
                       "paths": {"/flag": {"post": post}, "/thing/{id}": {"get": get}},
                       "components": components or {}}).encode()


# Each file that refers to itself: the name it is saved under, its bytes, and the place the
# refusal names.
CYCLES: dict[str, tuple[str, bytes, str]] = {
    "yaml-alias": ("tools.yaml", SELF_HOLDING_YAML, SELF_HOLDING_PLACE),
    "parameter": (
        "openapi.json",
        openapi(parameters=[{"$ref": "#/components/parameters/A"}],
                components={"parameters": {"A": {"$ref": "#/components/parameters/A"}}}),
        "#/components/parameters/A",
    ),
    "parameter-pair": (
        "openapi.json",
        openapi(parameters=[{"$ref": "#/components/parameters/A"}],
                components={"parameters": {"A": {"$ref": "#/components/parameters/B"},
                                           "B": {"$ref": "#/components/parameters/A"}}}),
        "#/components/parameters/A",
    ),
    "request-body": (
        "openapi.json",
        openapi(body={"$ref": "#/components/requestBodies/A"},
                components={"requestBodies": {"A": {"$ref": "#/components/requestBodies/A"}}}),
        "#/components/requestBodies/A",
    ),
}


def provenance() -> Any:
    import importlib

    return importlib.import_module("poisson_tasks.provenance")


# ---------------------------------------------------------------------------
# the contract hash
# ---------------------------------------------------------------------------


def test_the_contract_hash_of_a_yaml_file_that_holds_itself_is_a_one_line_value_error() -> None:
    with pytest.raises(ValueError) as refused:
        provenance().tool_spec_hash(SELF_HOLDING_YAML)
    text = str(refused.value)
    assert "\n" not in text
    assert SELF_HOLDING_PLACE in text and "itself" in text, text


def test_an_alias_used_twice_that_does_not_hold_itself_hashes_as_the_file_written_out() -> None:
    assert provenance().tool_spec_hash(SHARED_ALIAS_YAML) == provenance().tool_spec_hash(
        SHARED_ALIAS_WRITTEN_OUT)


# ---------------------------------------------------------------------------
# init
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
@pytest.mark.parametrize("which", list(CYCLES))
def test_init_refuses_a_tool_file_that_refers_to_itself_naming_the_file_and_the_cycle(
    which: str, as_json: bool, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    name, data, place = CYCLES[which]
    (world.work / name).write_bytes(data)
    argv = ["init", *QUIET, *MODEL, "--own-file", name, *(["--json"] if as_json else [])]
    ran = invoke(argv, prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 1, ran
    errors = error_lines(ran)
    assert len(errors) == 1, ran
    assert name in errors[0] and "cycle" in errors[0] and place in errors[0], ran
    assert "unexpected failure" not in ran.out + ran.err, ran
    assert sorted(p.name for p in world.work.iterdir()) == [name]
    if as_json:
        document = strict_json(ran.out)
        assert document["verdict"] == "refused", ran
        assert name in document["sentence"] and "cycle" in document["sentence"], ran


def test_init_refuses_a_tool_file_nested_too_deeply_to_read_naming_the_file(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    depth = 5000
    (world.work / "deep.json").write_bytes(
        b'{"tools": ' + b"[" * depth + b"]" * depth + b"}")
    ran = invoke(["init", *QUIET, *MODEL, "--own-file", "deep.json"], prog=PROG,
                 monkeypatch=monkeypatch)
    assert ran.code == 1, ran
    errors = error_lines(ran)
    assert len(errors) == 1 and "deep.json" in errors[0] and "deep" in errors[0], ran
    assert "unexpected failure" not in ran.out + ran.err, ran


# ---------------------------------------------------------------------------
# the commands that read a settings file
# ---------------------------------------------------------------------------

COMMANDS: dict[str, list[str]] = {
    "doctor": ["doctor", "--offline"],
    "generate": ["generate"],
    "export": ["export", "--to", "verifiers"],
    "run": ["run", "--yes"],
    "verify": ["verify", "--self-check"],
    "serve": ["serve", "--arm", "depth:d1", "--seed", "1"],
    "test": ["test", "--agent", "true"],
    "card": ["card"],
}


def settings_on_a_file_that_now_holds_itself(work: Path) -> None:
    """A settings file written for a good tool file, whose tool file then holds itself."""
    (work / "tools.yaml").write_bytes(fixture("acme-mcp-tools-list.json"))
    write_config(work / "tasks.toml", [*MODEL, "--own-file", "tools.yaml", *FLOWS])
    (work / "tools.yaml").write_bytes(SELF_HOLDING_YAML)


@pytest.mark.parametrize("command", list(COMMANDS))
def test_a_command_on_a_settings_file_whose_tool_file_holds_itself_names_the_file_and_the_cycle(
    command: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings_on_a_file_that_now_holds_itself(world.work)
    ran = invoke(COMMANDS[command], prog=PROG, monkeypatch=monkeypatch, check=False)
    said = ran.out + ran.err
    assert ran.code == (4 if command == "doctor" else 1), ran
    assert "unexpected failure" not in said and "RecursionError" not in said, ran
    assert "tools.yaml" in said and "cycle" in said and SELF_HOLDING_PLACE in said, ran
