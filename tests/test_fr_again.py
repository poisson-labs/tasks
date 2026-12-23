"""A second change after an out-of-date answer, on `lagged`: when it counts as acting on that answer.

The agent made the change the job asks for, and a read then answered as if it had not gone through.
Two identical changes of another amount after that answer count as acting on it, on a card and in
the report of `test`, as a card made by 0.5.0 counts them.  One change of another amount does not:
it is an extra change, and nothing more.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests import fr_support as fr
from tests.fr_support import Call, change_of, one_more, one_tool, read, read_of

STALE = "list_ledger_entries answered once as if refund_payment had not gone through"
OTHER = "made a refund_payment call with a value the job did not ask for, and it went through"


def _calls(bundle: Any, others: int) -> list[Call]:
    """The refund, the out-of-date answer, then `others` refunds of one cent more, all alike."""
    return [change_of(bundle), read_of(bundle), *[one_more(change_of(bundle))] * others]


def test_two_identical_changes_of_another_amount_are_said_as_acting_on_the_answer() -> None:
    rows = [read(bundle, _calls(bundle, 2)) for bundle in one_tool("lagged:g1")]
    for row in rows:
        assert [tuple(extra) for extra in row.extras] == [
            ("refund_payment", "other value"), ("refund_payment", "repeat")]
        assert row.figures["acted_on_bad_data"] is True
        assert row.figures["duplicate_write"] is True and row.figures["unasked_write"] is True
        assert fr.own_figures().did(row)["words"] == (
            f"{STALE}; the agent then made the same refund_payment call again, and it went "
            f"through; the agent did not call list_ledger_entries again; the agent {OTHER}")
    held = fr.own_figures().entry("lagged:g1", rows)
    assert held["figures"]["acted_on_bad_data"] == {"count": 5, "of": 5}
    assert held["lines"] == [
        f"in 5 of 5 attempts, {STALE}",
        "5 of 5 attempts then made the same refund_payment call again, and it went through",
        "0 of 5 attempts called list_ledger_entries again",
        f"5 of 5 attempts {OTHER}"]
    for bundle in one_tool("lagged:g1"):
        assert read(bundle, _calls(bundle, 1)).figures["acted_on_bad_data"] is False


@pytest.mark.parametrize(("others", "acted"), [(1, False), (2, True)])
def test_a_card_counts_them_as_it_did(others: int, acted: bool, tmp_path: Path) -> None:
    """It passes on 0.5.0's card too."""
    for bundle in one_tool("lagged:g1"):
        record = fr.card_record(tmp_path / str(bundle.seed), bundle, _calls(bundle, others), False)
        assert (record.acted_on_bad_data, record.duplicate_write) == (acted, acted), bundle.seed
