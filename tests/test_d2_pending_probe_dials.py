"""Pending a decision (A2b yes/no 4): the four dials the knob probe did not ship are labelled
"experimental" once version 2 has measured them and they do not lose the word.

Spec section 1 calls the nine dials of #26 "experimental": similarity, block, arguments and spread
(which did not ship from the probe and are labelled today with each model's probe status, not as
experimental) and the five not yet measured.  Section 5.5 says a dial of the nine that does not
move "stays experimental, and its reason in words is replaced by what was measured".  The code's
`EXPERIMENTAL_KNOBS` holds six today and not those four.  Read here: once `measured_0_5_0` holds one
of the four and it does not lose "experimental", it is in `EXPERIMENTAL_KNOBS` with what was
measured as its reason; until then (today's file) the four are labelled as 0.4.2 labels them.
A no keeps the four out of `EXPERIMENTAL_KNOBS` whatever version 2 shows, labelled by their
statuses alone, and this file changes.
"""

from __future__ import annotations

import pytest

from poisson_tasks import arms
from tests.d2_support import CURRENT, DOES_NOT_MOVE, HAIKU, LUNA, MOVES, QWEN, SHORT, TOP_EASIER, measured_status

PROBE_DIALS = ("similarity", "block", "arguments", "spread")


@pytest.mark.parametrize("dial", PROBE_DIALS)
def test_a_probe_dial_that_does_not_lose_the_word_is_experimental_with_what_was_measured(
    dial: str,
) -> None:
    found = arms.labels(measured_status({dial: {LUNA: DOES_NOT_MOVE, HAIKU: TOP_EASIER,
                                                QWEN: DOES_NOT_MOVE}}))
    assert dial in found.experimental and dial not in found.shipped
    for model in CURRENT:
        assert SHORT[model] in found.experimental[dial] or model in found.experimental[dial]


@pytest.mark.parametrize("dial", PROBE_DIALS)
def test_a_probe_dial_that_moves_is_not_experimental(dial: str) -> None:
    found = arms.labels(measured_status({dial: {LUNA: MOVES, HAIKU: DOES_NOT_MOVE,
                                                QWEN: DOES_NOT_MOVE}}))
    assert dial in found.shipped and dial not in found.experimental


def test_unmeasured_the_four_are_labelled_as_0_4_2_labels_them() -> None:
    table = {k: v for k, v in arms.knob_status().items() if k != "measured_0_5_0"}
    found = arms.labels(table)
    assert not set(PROBE_DIALS) & set(found.experimental)
