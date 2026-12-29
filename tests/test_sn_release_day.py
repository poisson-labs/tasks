"""The days a release may upload on: the changelog's and the two after it, in UTC.

`tests/test_release_workflow.py` runs the two steps on the plain cases.  Here:

- **SN10.1**: the last day is counted over the end of a month and of a year, and over a leap day;
- **SN10.2**: a heading that is not the version's own, with one whole date, gives no day;
- **SN10.3**: the approval lets an upload start on every day `pypi-ready` takes and on none before
  or after;
- **SN10.4**: `docs/releasing.md` says the rule, in section 7 and under block two.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.test_release_workflow import DAY_STEP, RELEASING, run_step

STILL = "The UTC day is still one this release uploads on"


def _ready(folder: Path, heading: str, today: str) -> tuple[int, str]:
    folder.mkdir(exist_ok=True)
    (folder / "CHANGELOG.md").write_text(f"# Changelog\n\n{heading}\n", encoding="utf-8")
    done = run_step(folder, "pypi-ready", DAY_STEP, {"VERSION": "0.6.0"}, {"date": f"echo {today}"})
    return done.code, done.outputs


@pytest.mark.parametrize(("day", "last", "after"), [
    ("2026-12-30", "2027-01-01", "2027-01-02"), ("2027-02-27", "2027-03-01", "2027-03-02"),
    ("2028-02-28", "2028-03-01", "2028-03-02"), ("2027-04-29", "2027-05-01", "2027-05-02"),
], ids=["a-year", "february", "a-leap-year", "a-month"])
def test_sn10_1_the_days_are_the_calendars(day: str, last: str, after: str, tmp_path: Path) -> None:
    heading = f"## 0.6.0 ({day})"
    assert _ready(tmp_path / "last", heading, last) == (0, f"day={day}\nlast={last}\n")
    assert _ready(tmp_path / "after", heading, after) == (1, "")


@pytest.mark.parametrize("heading", [
    "## 0.6.0 ()", "## 0.6.0 (20261228)", "## 0.6.0 (2026-12-28) late", "## 0.6.0 (2026-W53-1)",
    "## 0.6.0 (2026-12-28 to 2026-12-30)", "## 0.6.1 (2026-12-28)", "## 0.6.0 (soon)",
    "## 0.6.0 2026-12-28", "## 0.6.0 ((2026-12-28))",
])
def test_sn10_2_any_other_heading_gives_no_day(heading: str, tmp_path: Path) -> None:
    assert _ready(tmp_path, heading, "2026-12-28") == (1, "")


@pytest.mark.parametrize(("today", "passes"), [
    ("2026-12-27", False), ("2026-12-28", True), ("2026-12-29", True), ("2026-12-30", True), ("2026-12-31", False),
    ("2027-01-01", False)])
def test_sn10_3_the_approval_reads_the_last_day(today: str, passes: bool, tmp_path: Path) -> None:
    code, outputs = _ready(tmp_path / "ready", "## 0.6.0 (2026-12-28)", "2026-12-28")
    assert code == 0
    (tmp_path / "publish").mkdir()
    done = run_step(tmp_path / "publish", "publish", STILL,
                    {name.upper(): value for name, value in
                     (line.split("=") for line in outputs.splitlines())}, {"date": f"echo {today}"})
    assert (done.code == 0) is passes, done.said


def test_sn10_4_the_page_says_the_rule() -> None:
    page = " ".join(RELEASING.read_text(encoding="utf-8").split())
    seven = page[page.index("## 7. The date"):page.index("## 8. The tag")]
    assert "one of the two days after it, in UTC" in seven, seven
    assert "TestPyPI takes no file name twice" in seven, seven
    two = page[page.index("**Block two, the upload.**"):page.index("**Block three")]
    assert "a UTC day before the changelog's, or more than two days after it" in two, two
    assert "after midnight uploads nothing" not in two, two
