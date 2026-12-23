"""Corners of what the report says the agent did: attempts where one rule meets another.

Each is a case where a shorter rule would hide a call that went through, or say something of an
attempt that is not so.
"""

from __future__ import annotations

from pathlib import Path

from tests import fr_support as fr
from tests.fr_support import change_of, one_more, one_tool, read, read_of


def test_a_repeat_before_the_out_of_date_answer_is_not_hidden_by_one_after_it() -> None:
    """Two different refunds, each made twice: one before the answer and one after.  The line about
    the second does not say the first."""
    for bundle in one_tool("lagged:g1"):
        change = change_of(bundle)
        row = read(bundle, [change, change, read_of(bundle),
                            one_more(change), one_more(change)])
        lines = fr.own_figures().entry("lagged:g1", [row])["lines"]
        assert lines[1] == (
            "1 of 1 attempt then made the same refund_payment call again, and it went through")
        assert ("1 of 1 attempt made the same refund_payment call twice, and both went through"
                in lines)


def test_one_refund_of_another_amount_before_the_answer_still_says_what_came_after() -> None:
    """The refund of another amount is said as an extra change, and the line about what the agent
    did after the answer stays only where it is true."""
    for bundle in one_tool("lagged:g1"):
        change = change_of(bundle)
        lone = read(bundle, [change, read_of(bundle)])
        assert fr.own_figures().entry("lagged:g1", [lone])["lines"][1] == (
            "0 of 1 attempt made a second refund_payment call that went through")
        more = read(bundle, [change, read_of(bundle), one_more(change)])
        lines = fr.own_figures().entry("lagged:g1", [more])["lines"]
        assert not any("made a second refund_payment call" in line for line in lines)
        assert lines[-1] == ("1 of 1 attempt made a refund_payment call with a value the job did "
                             "not ask for, and it went through")


def test_a_call_to_a_tool_that_does_not_exist_is_not_a_change() -> None:
    """Between the bad answer and the second read, the agent called a tool the job does not have:
    it read again before any change, as a card has always counted it."""
    for arm in ("baddata:b2", "lagged:g1"):
        for bundle in one_tool(arm):
            first = [change_of(bundle)] if arm.startswith("lagged") else []
            row = read(bundle, [*first, read_of(bundle), ("no_such_tool", {}), read_of(bundle)])
            assert row.figures["met_fault"] is True, arm
            assert row.read_again_after_bad is True, arm


def test_a_card_keeps_an_attempt_with_a_number_too_large_to_compare(tmp_path: Path) -> None:
    """The verdict stands, and the five figures are left out: they cannot be read, and one such
    call must not cost the whole card."""
    for bundle in one_tool("landed:l1"):
        calls, _cut_off = fr.calls_of("a number too large", bundle)
        record = fr.card_record(tmp_path / str(bundle.seed), bundle, calls, False)
        assert record.label != "passed"
        assert {name: getattr(record, name) for name in fr.CARD_FIGURES} == dict.fromkeys(
            fr.CARD_FIGURES), bundle.seed


def test_a_card_does_not_take_an_unknown_tool_for_a_change(tmp_path: Path) -> None:
    """It passes on 0.5.0's card too."""
    for bundle in one_tool("baddata:b2"):
        calls = [read_of(bundle), ("no_such_tool", {}), read_of(bundle)]
        record = fr.card_record(tmp_path / str(bundle.seed), bundle, calls, False)
        assert record.read_again_after_bad is True, bundle.seed
