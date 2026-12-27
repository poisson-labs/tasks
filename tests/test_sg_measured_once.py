"""What is said of the five dials that were measured once, and of the price of a model that is gone.

- **SG.8** every place that said no model had been measured on `timeouts`, `ratelimits`, `landed`,
  `baddata` and `lagged` says that they were measured once, on a model since shut down, and that the
  result is not published: the two tables of dials, the page on cards, and the reason beside
  "experimental" that `init`, `doctor`, a card and the export's help print.  They stay experimental,
  and no figure of that run is given.
- **SG.9** the pages and the code say of `gpt-5-nano-2025-08-07` that OpenAI shut it down, where they
  said that it would.  Its row stays in the price table, at the price it had.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from poisson_tasks import arms, config
from tests import pb_support as pb
from tests.fd5_support import World, invoke, world

__all__ = ["world"]

REPO = Path(__file__).resolve().parents[1]
FIVE = ("timeouts", "ratelimits", "landed", "baddata", "lagged")
REASON = "it was measured once, unpublished, on a model since shut down"
OLD = re.compile(r"no model has been measured|not (yet )?(been )?measured on any model|"
                 r"unmeasured on any", re.IGNORECASE)


def flat(path: Path) -> str:
    return " ".join(path.read_text(encoding="utf-8").split())


def test_sg_8_the_five_say_they_were_measured_once_and_stay_experimental() -> None:
    assert {dial: arms.EXPERIMENTAL_KNOBS[dial] for dial in FIVE} == dict.fromkeys(FIVE, REASON)
    assert not set(FIVE) & set(arms.SHIPPED_KNOBS)


@pytest.mark.parametrize("page", ["README.md", "docs/knobs-and-arms.md"])
def test_sg_8_the_tables_say_so(page: str) -> None:
    lines = (REPO / page).read_text(encoding="utf-8").splitlines()
    for dial in FIVE:
        row = next(line for line in lines if line.startswith(f"| `{dial}` |"))
        added = "0.4.0" if dial in ("baddata", "lagged") else "0.3.0"
        assert row.endswith("| **Experimental.** Measured once, unpublished, on a model since "
                            f"shut down; added in {added} |"), row


def test_sg_8_nothing_a_user_reads_says_that_none_was_measured() -> None:
    read = [REPO / "README.md", *(REPO / "docs").rglob("*.md"), *(REPO / "sets").rglob("*.md"),
            *(REPO / "src").rglob("*.py")]
    found = [f"{path.relative_to(REPO)}: {hit.group(0)}" for path in read
             for hit in OLD.finditer(flat(path))]
    assert found == []


def test_sg_8_doctor_prints_it(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    pb.set_copy(world.work)
    monkeypatch.setenv(pb.KEY_VAR, pb.MADE_UP_KEY)
    ran = invoke(["doctor", "--offline"], prog=pb.PROG, monkeypatch=monkeypatch)
    said = " ".join(ran.out.split())
    for dial in ("timeouts", "landed"):
        assert (f"{dial} note experimental: {REASON}, not on the published cards and not by the "
                "knob probe") in said, ran


def test_sg_9_the_model_is_gone_and_its_price_stays() -> None:
    price = config.published_price("openai", "gpt-5-nano-2025-08-07")
    assert price is not None and (price.input, price.cached_input, price.output) == (
        0.05, 0.005, 0.40)
    page = flat(REPO / "docs" / "config.md")
    assert ("OpenAI shut `gpt-5-nano-2025-08-07` down on 2026-12-11; its row is the price it had."
            ) in page
    for text in (page, flat(REPO / "src" / "poisson_tasks" / "config.py")):
        assert "until OpenAI retires" not in text and "which it retires on" not in text
