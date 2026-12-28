"""What `init` and `doctor` say of a dial that is not offered because a read's argument is plain
text, frozen as tests.

- **NC4.1**: `landed`, `lagged` and `baddata` no longer say "This set has none." of a set that has
  such a read: the line names the read and the argument, says why it does not count, and what makes
  it count.  The rest of each sentence is the generator's own, word for word;
- **NC4.2**: the line is true: with that one change the generator offers the dial;
- **NC4.3**: a set with no such read keeps the generator's sentence whole, and one that offers the
  dial has no line;
- **NC4.4**: the largest tool file a set may be is answered in seconds.
"""

from __future__ import annotations

import json
import time
from typing import Any

import pytest

from tests import nc_support as nc
from tests import o2_support as o2
from tests.fd5_support import World, invoke, world
from tests.ty_support import PROG

__all__ = ["world"]

NONE = "This set has none."
DIALS = {"landed": ("LANDED_NEEDS_A_CHECK_READ", "check read"),
         "lagged": ("LAGGED_NEEDS_A_SHOWING_READ", "showing read"),
         "baddata": ("BADDATA_NEEDS_A_CARRIER", "carrier read")}
TWO = ("get_invoice", "send_payout")


def _constant(dial: str) -> str:
    return str(getattr(o2.generator(), DIALS[dial][0]))


def _line(dial: str, read: str = "get_invoice", argument: str = "invoice_id") -> str:
    assert _constant(dial).endswith(f" {NONE}")
    return (f"{dial} is not offered on this set. {_constant(dial).removesuffix(NONE)}This set's "
            f"{read} takes {argument} as plain text, which is not compared, so it does not count: "
            f"with \"minLength\": 1 on it, {dial} is offered.")


def _two_tools(data: bytes) -> bytes:
    return json.dumps([entry for entry in json.loads(data)
                       if entry["function"]["name"] in TWO]).encode("utf-8")


def _printed(world: World, monkeypatch: pytest.MonkeyPatch, data: bytes,
             *flags: str) -> tuple[str, dict[str, str | None]]:
    (world.work / "tools.json").write_bytes(data)
    made = invoke(["init", *nc.QUIET, "--force", "--own-file", "tools.json", *flags], prog=PROG,
                  monkeypatch=monkeypatch)
    assert made.code == 0, made
    doctor = invoke(["doctor", "--offline"], prog=PROG, monkeypatch=monkeypatch)
    return made.err, {dial: nc.row(doctor.out, label) for dial, (_, label) in DIALS.items()}


EFFECTS = ("--own-read", "get_invoice", "--own-write", "send_payout")


def test_nc4_1_a_read_passed_over_for_its_plain_text_id_is_named(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    said, rows = _printed(world, monkeypatch, _two_tools(nc.PAYDESK.read_bytes()), *EFFECTS)
    for dial in DIALS:
        assert rows[dial] == _line(dial)
        assert _line(dial) in " ".join(said.split())
    assert NONE not in said


@pytest.mark.parametrize("dial", list(DIALS))
def test_nc4_2_with_that_one_change_the_generator_offers_the_dial(dial: str) -> None:
    levels = o2.generator().knob_levels
    assert levels(nc.paydesk(tools=TWO), dial) == ()
    changed = nc.paydesk(nc.with_min_length(("get_invoice", "invoice_id")), tools=TWO)
    assert levels(changed, dial) != ()


def test_nc4_3_a_set_with_no_such_read_keeps_the_sentence_whole(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    only = json.dumps({"tools": [
        o2.write_tool("set_flag", {"flag": {"type": "boolean"}}, ["flag"]),
        o2.read_tool("look", {"key": dict(nc.STRING)}, ["key"])]}).encode("utf-8")
    said, rows = _printed(world, monkeypatch, only)
    for dial in DIALS:
        whole = f"{dial} is not offered on this set. {_constant(dial)}"
        assert rows[dial] == whole and whole in " ".join(said.split())
    offered = _two_tools(nc.with_min_length(("get_invoice", "invoice_id")))
    said, rows = _printed(world, monkeypatch, offered, *EFFECTS)
    assert rows == dict.fromkeys(DIALS) and "is not offered on this set" not in said.replace(
        "depth and shape are not offered", "")


def test_nc4_4_the_largest_file_is_answered_in_seconds() -> None:
    """256 tools, half of them reads of two plain strings, none of which any change takes: every
    read is asked about and none is named."""
    from poisson_tasks import own

    tools: list[dict[str, Any]] = []
    for at in range(128):
        tools.append(o2.read_tool(f"get_{at}", {f"key_{at}": dict(nc.STRING),
                                                "words": dict(nc.STRING)}, [f"key_{at}"]))
        tools.append(o2.write_tool(f"set_{at}", {f"id_{at}": dict(nc.STRING),
                                                 "amount": {"type": "number"}}, ["amount"]))
    toolset = own.read_tools(json.dumps({"tools": tools}).encode("utf-8"), name="wide").toolset
    started = time.monotonic()
    for dial in ("landed", "lagged"):
        sentence = _constant(dial)
        assert nc.own_compared().dial_sentence(toolset, dial, sentence) == sentence
    assert time.monotonic() - started < 20
