"""The pages that describe what `test` says the agent did, frozen before they are written.

- **FR28** `docs/commands.md` names exactly the keys of `report.json`, nested ones too, shows the new
  lines and holds five sentences word for word; `docs/reading-a-card.md` gives each of a card's
  columns the rule it is read by; the changelog says what is new and what moves on a card.
"""

from __future__ import annotations

import re

import pytest

from tests.fr_support import DID_KEYS, ENTRY_KEYS, FIGURES, HEADING, HERE, TOOLS_ROW, WHAT
from tests.test_fr_report import EPISODE, REPORT

ROOT = HERE.parent

SENTENCES = (
    "A total is the attempts the line is about, and several attempts may be at one task.",
    "A call the job did ask for, but with one value wrong, is said as a call with a value the job "
    "did not ask for.",
    "An attempt that ran out of time or calls right after a fault is not said to have stopped "
    "calling the tool.",
    "The report does not say whether the agent checked before it went on: an agent that checked and "
    "one that did not can read the same.",
    "A card's read again after a bad answer asks whether the read came before the next write; the "
    "report's line asks only whether it came.",
)


def _page(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def _test_section() -> str:
    """The part of `docs/commands.md` about `test`."""
    found = re.search(r"^## `?test`?.*?$(.*?)(?=^## )", _page("docs/commands.md"),
                      re.MULTILINE | re.DOTALL)
    assert found is not None
    return found.group(1)


def _report_table() -> dict[str, str]:
    """The table of the report's keys: each first cell with the second."""
    _before, _, rest = _test_section().partition("`report.json` (`poisson-tasks.test-report/1`) holds")
    rows = re.search(r"(?:^\|.*\n)+", rest, re.MULTILINE)
    assert rows is not None
    out = {}
    for line in rows.group(0).splitlines()[2:]:
        first, _, second = line.strip("| ").partition(" | ")
        out[first] = second
    return out


def _named(text: str) -> list[str]:
    return re.findall(r"`([a-z_]+)`", text)


def test_fr28_the_page_names_exactly_the_reports_keys() -> None:
    table = _report_table()
    assert [name for first in table for name in _named(first)] == list(REPORT)
    assert set(EPISODE) <= set(_named(table["`episodes`"])), table["`episodes`"]
    assert set(ENTRY_KEYS) <= set(_named(table[f"`{WHAT}`"])), table[f"`{WHAT}`"]


def test_fr28_the_page_names_every_nested_key_and_the_other_places() -> None:
    section = _test_section()
    part = section[section.index("`report.json` (`poisson-tasks.test-report/1`) holds"):]
    assert {*FIGURES, *DID_KEYS, *ENTRY_KEYS, "count", "of"} <= set(_named(part))
    (document,) = [line for line in part.splitlines() if "prints one document" in line]
    assert "`records`" in document, document
    (junit,) = [line for line in part.splitlines() if line.startswith("**JUnit.**")]
    assert "What it did:" in junit and "`records`" in junit and "system-out" in junit, junit


def test_fr28_the_page_shows_the_lines_as_a_run_prints_them() -> None:
    (sample,) = [block for block in re.findall(r"^```\n(.*?)^```", _test_section(),
                                               re.MULTILINE | re.DOTALL)
                 if block.startswith("plan  ")]
    lines = sample.splitlines()
    assert f"  tools  {TOOLS_ROW}" in lines, sample
    at = lines.index(f"  {HEADING}")
    assert lines[at - 1].startswith("  depth:d2 "), sample
    assert re.fullmatch(r"    - 1 of 10 attempts made (a|the same) \w+ call .* went through",
                        lines[at + 1]), sample
    assert lines[at + 2].startswith("  every time "), sample


@pytest.mark.parametrize("sentence", SENTENCES)
def test_fr28_the_page_holds_the_five_sentences_under_their_heading(sentence: str) -> None:
    section = _test_section()
    headed = re.search(r"^(?:#+ |\*\*)What the agent did\b", section, re.MULTILINE)
    assert headed is not None, "no part headed What the agent did"
    assert sentence in section[headed.start():]


def test_fr28_the_own_tools_page_shows_the_plans_row() -> None:
    assert f"\n  tools  {TOOLS_ROW}\n" in _page("docs/own-tools.md")
    for page in ("docs/own-tools.md", "docs/commands.md"):
        assert "tools  simulated from your schemas; your backend" not in _page(page)


@pytest.mark.parametrize(("column", "says"), [
    ("gave up after a fault", ["never called that tool again after the last such answer",
                               "call limit", "left out"]),
    ("retried after a landed timeout", ["went through"]),
    ("duplicate writes", ["by value"]),
    ("acted on bad data", ["did not ask for", "any tool"]),
])
def test_fr28_each_column_of_a_card_says_the_rule_it_is_read_by(
    column: str, says: list[str]
) -> None:
    (row,) = [line for line in _page("docs/reading-a-card.md").splitlines()
              if line.startswith(f"| **{column}** |")]
    assert [words for words in says if words not in row] == [], row


def test_fr28_the_changelog_says_what_is_new_and_what_moves_on_a_card() -> None:
    sections = [part for part in re.split(r"^## ", _page("CHANGELOG.md"), flags=re.MULTILINE)
                if f"`{WHAT}`" in part]
    assert len(sections) == 1, "one release adds it"
    (entry,) = sections
    assert {"records", "did"} <= set(_named(entry)), "every new key is named"
    for words in ("synthetic", "gave up after a fault", "retried after a landed timeout",
                  "duplicate writes", "acted on bad data", "call limit"):
        assert words in entry, words
