"""Numbers and words as `docs/cli-look.md`'s rule 10 writes them, the same in both styles."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from math import floor, log10
from typing import Any


def rate(value: float) -> str:
    """A rate or a share: three decimals."""
    return f"{value:.3f}"


def interval(low: float, high: float) -> str:
    return f"[{rate(low)}, {rate(high)}]"


def count(value: int | float) -> str:
    """A count: thousands separators."""
    return f"{int(round(value)):,}"


def _significant(value: float, digits: int) -> float:
    return round(value, digits - 1 - floor(log10(abs(value))))


def dollars(value: float) -> str:
    """A measured amount: `$1.00`, or two significant digits below $0.10 (`$0.021`, `$0.0052`),
    the same in every verb."""
    if value <= 0:
        return "$0.00"
    if value >= 0.0995:
        return f"${value:.2f}"
    kept = _significant(value, 2)
    return f"${kept:.{max(2, 1 - floor(log10(kept)))}f}"


def used(spent: float | None, tokens: int, without: int = 0) -> str:
    """What a run spent, as every sentence that says it words it: `$0.24 spent`, or with no price
    `8,800 tokens used`.  `without` is how many of its calls never said what they used: then it is
    `at least` that much, or not known when no call said."""
    if without and not tokens:
        return "the tokens used are not known" if spent is None else "what was spent is not known"
    words = f"{count(tokens)} tokens used" if spent is None else f"{dollars(spent)} spent"
    return f"at least {words}" if without else words


def used_so_far(event: Mapping[str, Any]) -> str:
    """What the progress line says a run has spent, from one of the run's events: nothing without
    a price."""
    spend = event.get("spend")
    if spend is None:
        return ""
    return " · " + used(float(spend), int(event.get("tokens") or 0),
                        int(event.get("calls_not_counted") or 0))


def about(value: float) -> str:
    """An estimate: `$2.50`, or one significant digit below $0.10 (`$0.02`)."""
    if value <= 0:
        return "$0.00"
    if value >= 0.0995:
        return f"${_significant(value, 2):.2f}"
    kept = _significant(value, 1)
    return f"${kept:.{max(2, -floor(log10(kept)))}f}"


def duration(seconds: float) -> str:
    """`40 s`, `1 min 40 s`, `1 h 36 min`."""
    whole = int(round(seconds))
    if whole < 60:
        return f"{whole} s"
    if whole < 3600:
        return f"{whole // 60} min {whole % 60} s"
    return f"{whole // 3600} h {whole % 3600 // 60} min"


def words(items: Sequence[object], last: str = "and") -> str:
    """`1, 3 and 8`."""
    texts = [str(item) for item in items]
    if len(texts) <= 1:
        return "".join(texts)
    return ", ".join(texts[:-1]) + f" {last} " + texts[-1]


def plural(number: int, one: str, many: str | None = None) -> str:
    """`1 task`, `10 tasks`."""
    return f"{count(number)} {one if number == 1 else (many or one + 's')}"
