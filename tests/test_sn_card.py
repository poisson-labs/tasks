"""The card of a run on your own tools names the arguments its jobs left uncompared.

- **SN6.1**: a run's card holds them as `not_compared`, the list the commands print, worked out from
  the tasks in the run's folder: it is the same with the tool file gone;
- **SN6.2**: under "What it does not claim", `card.md` has a line for each reason, with the names;
- **SN6.3**: where every value is compared there is no key and no line;
- **SN6.4**: `card --json` has the list too, and the card rebuilds from its records byte for byte;
- **SN6.5**: two cards compare as they did, whether both hold the list, one does or neither, for
  `card --compare` and for the page that sets several models side by side;
- **SN6.6**: past six arguments of one reason the line says how many more and where they are.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from poisson_tasks import calibration as cal
from poisson_tasks import own_compared
from tests.fd5_support import World, invoke, strict_json, world
from tests.helpers import needs_uv
from tests.o2_support import reference_model, runs
from tests.test_o2_card import artifact, tools_block
from tests.test_o2_run import own_bundles, plan_for

__all__ = ["world"]

PLAIN = ("It says nothing about the values given for {}. The tool file gives these as plain text, "
         "so a wrong value there still passes.")
NO_VALUE = ("It says nothing about the values given for {}. Tasks could make up no value that fits, "
            "so no request states one, and the value an attempt gives there is not compared.")


def _tool(name: str, reads: bool, **properties: Any) -> dict[str, Any]:
    return {"name": name, "description": f"{name.replace('_', ' ')}.",
            "inputSchema": {"type": "object", "properties": properties,
                            "required": list(properties)},
            "outputSchema": {"type": "object", "properties": {"order_id": {"type": "string"}}},
            "annotations": {"readOnlyHint": reads}}


def _file(compared: bool) -> bytes:
    text: dict[str, Any] = {"type": "string", **({"minLength": 1} if compared else {})}
    whole = {"type": "string", "minLength": 1}
    return json.dumps({"tools": [
        _tool("search_orders", True, order_id=whole), _tool("get_order", True, order_id=whole),
        _tool("refund_order", False, order_id=whole, amount={"type": "integer"}, reason=text),
        _tool("notify", False, order_id=whole, amount={"type": "integer"}, words=text),
    ]}).encode("utf-8")


@dataclasses.dataclass(frozen=True)
class _Run:
    folder: Path
    held: list[dict[str, str]]


@pytest.fixture(scope="module", params=[False, True], ids=["plain-text", "every-value-compared"])
def ran(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> Iterator[_Run]:
    work = tmp_path_factory.mktemp("own-run")
    (work / "tools.json").write_bytes(_file(request.param))
    with pytest.MonkeyPatch.context() as patch, reference_model() as model:
        patch.setenv("O2_API_KEY", "EMPTY")
        patch.setattr("tests.test_o2_run.FLOWS", [])
        plan = plan_for(work, model.base_url, "--recipe", "custom", "--knob", "faults",
                        "--levels", "0,1", "--tasks-per-level", "2")
        bundles = own_bundles(plan)
        for bundle in bundles:
            model.register(bundle)
        folder = runs().find_run(plan, work / "runs")
        result = runs().run_plan(plan, folder, caps={"spend_usd": None, "tokens": 1_000_000},
                                 concurrency=1, watchdog_seconds=300)
        assert result.verdict == "done", result
    (work / "tools.json").unlink()  # the card is worked out from the run's folder alone
    yield _Run(Path(folder.path), own_compared.uncompared(bundles))


@needs_uv
def test_sn6_1_the_card_of_a_run_holds_the_list_and_says_it(ran: _Run) -> None:
    card = cal.card_from_run(ran.folder)
    assert card.artifact is not None and card.document is not None and card.claims is not None
    tools = dict(card.artifact.provenance.tools or {})
    lines = [line for line in card.document.splitlines() if "says nothing about the values" in line]
    if not ran.held:
        assert "not_compared" not in tools and lines == []
        return
    assert {one["argument"] for one in ran.held} <= {"reason", "words"}, ran.held
    assert tools["not_compared"] == ran.held
    names = own_compared._from_held(ran.held).names()
    assert lines == [f"- {PLAIN.format(names)}"]
    after = card.document[card.document.index("## What it does not claim"):]
    assert lines[0] in after


@needs_uv
def test_sn6_4_the_command_gives_it_and_the_card_rebuilds(
    ran: _Run, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    shutil.copytree(ran.folder, world.work / "run")
    done = invoke(["card", "run", "--json"], prog="poisson-tasks", monkeypatch=monkeypatch)
    assert done.code == 0, done
    document = strict_json(done.out)
    assert document.get("not_compared", []) == ran.held
    assert ("not_compared" in document) is bool(ran.held)
    checked = invoke(["card", "--check", "run/card"], prog="poisson-tasks", monkeypatch=monkeypatch)
    assert checked.code == 0 and "byte for byte" in checked.out, checked


def _held(*names: str, why: str = own_compared.PLAIN) -> list[dict[str, str]]:
    return [{"tool": name.split(".")[0], "argument": name.split(".")[1], "why": why}
            for name in names]


def test_sn6_2_each_reason_has_its_line() -> None:
    held = [*_held("pay.memo", "pay.note", "tell.words"),
            *_held("pay.code", why=own_compared.NO_VALUE)]
    claims = cal.card_claims(artifact(tools=tools_block(not_compared=held))).not_claimed
    assert PLAIN.format("pay: memo, note · tell: words") in claims
    assert NO_VALUE.format("pay: code") in claims


def test_sn6_3_with_nothing_to_name_there_is_no_line() -> None:
    claims = cal.card_claims(artifact()).not_claimed
    assert not [line for line in claims if "nothing about the values" in line]


def test_sn6_6_a_long_list_says_where_the_rest_is() -> None:
    held = _held(*(f"pay.a{place}" for place in range(own_compared.NAMED + 3)))
    claims = cal.card_claims(artifact(tools=tools_block(not_compared=held))).not_claimed
    (line,) = [line for line in claims if "nothing about the values" in line]
    first = ", ".join(f"a{place}" for place in range(own_compared.NAMED))
    assert line == PLAIN.format(f"pay: {first}, and 3 more (`artifact.json` lists them)")


@pytest.mark.parametrize(("mine", "yours"), [
    ({}, {}), ({"not_compared": _held("pay.memo")}, {}),
    ({"not_compared": _held("pay.memo")}, {"not_compared": _held("pay.note")}),
], ids=["neither", "one", "two-lists"])
def test_sn6_5_two_cards_compare_as_they_did(mine: Any, yours: Any) -> None:
    one, two = (artifact(tools=tools_block(**more)) for more in (mine, yours))
    assert cal.comparable(one, two).field is None
    assert "Cards side by side" in cal.render_side_by_side({"one": one, "two": two})
    other = artifact(tools=tools_block(file_digest="a" * 64, **mine))
    assert cal.comparable(one, other).field == "tools"


@pytest.mark.parametrize("held", [("first",), ("second",), ("first", "second")], ids="-".join)
def test_sn6_5_so_do_the_cards_of_several_models_on_one_page(held: tuple[str, ...]) -> None:
    def card(model: str, **more: Any) -> cal.Artifact:
        made = artifact(tools=tools_block(**more))
        return dataclasses.replace(made, cells=[{**cell, "model": model} for cell in made.cells],
                                   pairs=[{**pair, "model": model} for pair in made.pairs])

    listed = {"not_compared": _held("pay.memo")}
    cards = [card(model, **(listed if model in held else {})) for model in ("first", "second")]
    assert [one.provenance.tools for one in cal._comparable(cards)] == [
        one.provenance.tools for one in cards]
    cal.agreement_rows(cards)
    with pytest.raises(ValueError, match="tools differs"):
        cal._comparable([cards[0], card("third", file_digest="a" * 64)])
