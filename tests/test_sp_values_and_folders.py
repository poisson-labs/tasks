"""An argument whose value no request states, and the folder a tool file is looked for in.

- **SP13**: `init`, `doctor` and the page say of such an argument what the card says, that the value
  an attempt gives there is not compared, and not that any value passes: on an `arguments` level
  that asks for no optional argument, an attempt that sends one fails.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests import nc_support as nc
from tests import o2_support as o2
from tests.fd5_support import NoStdin, World, invoke, world

__all__ = ["world"]

PROG = "poisson-tasks"
REPO = Path(__file__).resolve().parents[1]
TEXT = {"type": "string", "minLength": 1}
CODE = {"type": "string", "pattern": "^[A-Z]{2}-[0-9]{4}$", "maxLength": 7}
SET = json.dumps({"tools": [
    o2.read_tool("get_order", {"order_id": TEXT}, ["order_id"]),
    o2.write_tool("send_refund", {"order_id": TEXT, "amount": {"type": "integer", "minimum": 1},
                                  "reason": {"type": "string", "enum": ["late", "broken"]},
                                  "code": CODE}, ["order_id"])]}).encode("utf-8")


def _outcomes(knob: str, level: int) -> set[str]:
    """How attempts are scored that do every task right and send `code` with a value that fits."""
    from poisson_tasks import own
    from poisson_tasks.agent_session import ToolSession

    made = own.read_tools(SET, name="desk").toolset
    toolset = own.apply_effects(made, read=["get_order"], write=["send_refund"])
    (arm,) = [arm for arm in o2.every_arm(toolset)
              if (arm.knob, arm.level, arm.control) == (knob, level, None)]
    out = set()
    for seed in range(1, 5):
        bundle = o2.generator().generate(toolset, arm, seed)
        session = ToolSession(bundle)
        for tool, arguments in bundle.reference_calls:
            more = {"code": "AB-1234"} if tool == "send_refund" else {}
            session.call(tool, {**arguments, **more})
        out.add(str(session.finish("Done.").strict_label))
    return out


def test_sp13_a_value_nobody_asked_for_fails_on_an_arguments_level() -> None:
    assert _outcomes("faults", 0) == {"passed"}
    assert _outcomes("arguments", 2) == {"wrong_state"}


def test_sp13_the_row_and_the_page_say_what_the_card_says(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "tools.json").write_bytes(SET)
    made = invoke(["init", *nc.QUIET, "--own-file", "tools.json", "--own-read", "get_order",
                   "--own-write", "send_refund", "--recipe", "custom", "--knob", "faults",
                   "--levels", "1", "--tasks-per-level", "1"], prog=PROG, monkeypatch=monkeypatch,
                  stdin=NoStdin())
    looked = invoke(["doctor", "--offline"], prog=PROG, monkeypatch=monkeypatch, stdin=NoStdin())
    page = (REPO / "docs" / "own-tools-reference.md").read_text(encoding="utf-8")
    (row,) = [line for line in page.splitlines() if line.startswith("| `not stated` |")]
    for text in (nc.row(made.out, "not stated"), nc.row(looked.out, "not stated"), row):
        assert text is not None and "the value an attempt gives there is not compared" in text, text
        assert "passes" not in text, text
