"""`init` on a set whose tools all read says so, and the docs say what a task targets.

A task on your own tools asks for one call to a tool that writes, so a set with no such tool
has nothing to target.  The readers accept the set (each read takes a value a call can be
checked on), and `init` then found no recipe for it and said it needed a flow and a level of
the shipped knobs, which no flow or level would have given it.

- **`init --yes`** on such a set is refused in one `error:` line, exit 1, that names the set
  and its file, says no tool writes, and names `--own-write`, the option that declares one;
  it does not ask for a flow.  Nothing is written, and under `--json` the document's verdict
  is `refused` with the same sentence.
- **The guided setup** says the same sentence where it said no recipe applies.
- **Guard:** a set with a write and no flow, where no recipe applies for want of a flow, is
  still told it needs a flow.
- **The docs** (`docs/own-tools-reference.md`) say a set with no tool that writes has nothing
  to target, next to the readers' own rule.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from poisson_tasks import arms
from tests.fd5_support import (
    REPO,
    Answers,
    World,
    error_lines,
    invoke,
    strict_json,
    world,
)
from tests.o1_support import fixture
from tests.o2_support import read_tool

__all__ = ["world"]

PROG = "poisson-tasks"
QUIET = ["--yes", "--no-fetch", "--no-check-key"]
MODEL = ["--provider", "openai", "--model", "m", "--api-key-env", "OPENAI_API_KEY", "--no-price"]
ID = {"type": "string", "maxLength": 8}
ALL_READ = json.dumps({"tools": [
    read_tool("get_order", {"order_id": ID}, ["order_id"]),
    read_tool("get_customer", {"customer_id": ID,
                               "region": {"type": "string", "enum": ["eu", "us"]}},
              ["customer_id"]),
]}).encode()


@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
def test_init_on_a_set_whose_tools_all_read_says_no_tool_writes(
    as_json: bool, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "reads.json").write_bytes(ALL_READ)
    argv = ["init", *QUIET, *MODEL, "--own-file", "reads.json", *(["--json"] if as_json else [])]
    ran = invoke(argv, prog=PROG, monkeypatch=monkeypatch, check=not as_json)
    assert ran.code == 1, ran
    errors = error_lines(ran)
    assert len(errors) == 1, ran
    line = errors[0]
    assert "reads.json" in line and "no tool" in line and "writes" in line, ran
    assert "--own-write" in line, ran
    assert "flow" not in line and "level of" not in line, ran
    assert sorted(p.name for p in world.work.iterdir()) == ["reads.json"]
    if as_json:
        document = strict_json(ran.out[ran.out.index("{"):])
        assert document["verdict"] == "refused", ran
        assert document["sentence"] == line.removeprefix("error: "), ran


def test_the_guided_setup_says_no_tool_writes_where_it_said_no_recipe_applies(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "reads.json").write_bytes(ALL_READ)
    ran = invoke(["init", "--no-fetch", "--no-check-key", *MODEL, "--own-file", "reads.json"],
                 prog=PROG, monkeypatch=monkeypatch, stdin=Answers(), check=False)
    said = ran.out + ran.err
    assert "no tool" in said and "writes" in said and "--own-write" in said, ran
    assert "no recipe applies" not in said, ran


def test_a_set_with_a_write_and_no_recipe_is_still_told_what_it_needs(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(arms, "SHIPPED_KNOBS", ())
    (world.work / "tools.json").write_bytes(fixture("acme-mcp-tools-list.json"))
    ran = invoke(["init", *QUIET, *MODEL, "--own-file", "tools.json"], prog=PROG,
                 monkeypatch=monkeypatch)
    assert ran.code == 1, ran
    errors = error_lines(ran)
    assert len(errors) == 1 and "no recipe applies" in errors[0] and "a flow" in errors[0], ran
    assert "writes" not in errors[0], ran


def test_the_reference_says_a_set_with_no_tool_that_writes_has_nothing_to_target() -> None:
    page = (Path(REPO) / "docs" / "own-tools-reference.md").read_text(encoding="utf-8")
    line = next(line for line in page.splitlines()
                if line.startswith("A set is refused as a whole"))
    assert "no usable tool can be a target" in line, line
    assert "no tool that writes" in line and "`init`" in line and "`--own-write`" in line, line
