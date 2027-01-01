"""The README says what strict and leaky pass@1 are where it first names them."""

from __future__ import annotations

import re

from tests.sq_support import page


def test_sq6_the_readme_says_what_the_rates_are_where_it_first_names_them() -> None:
    lines = page("README.md").splitlines()
    first = next(line for line in lines if "pass@1" in line)
    assert "strict pass@1, the share of attempts ending exactly at the goal" in first
    assert "leaky pass@1, the share that reached it;" in first
    assert not any(re.search(r"\b(strict|leaky)\b", line) for line in lines[:lines.index(first)])
