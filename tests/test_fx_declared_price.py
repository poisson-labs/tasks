"""A price you declare in `tasks.toml` is printed as you wrote it.

The shared command-line rules (rule 10 of `docs/cli-look.md`) print a rate a person declared as
they wrote it.  The guided session's `settings` view printed the model's price from the number
it was read into: `0.050` came back as `$0.05`, `2` as `$2.0` and `0.00001` as `$1e-05`.  It now
prints each of the three figures as the settings file writes it.

- **DP.1** for each way of writing the three figures (trailing zeros, a whole number, a small
  rate written out, an exponent), the `settings` view's `price` row prints them as written, with
  the same words around them as before: their names, per million tokens, and the date they were
  read.
"""

from __future__ import annotations

import re

import pytest

from tests.fd5_support import World, config, world
from tests.fd9_support import Keys, in_session

__all__ = ["world"]

WRITTEN = {
    "trailing zeros": ("0.050", "0.0050", "0.40"),
    "whole numbers": ("2", "1", "8"),
    "small rates": ("0.00001", "0.000005", "0.00004"),
    "an exponent": ("1.25e-1", "1.25e-2", "1e0"),
}


def settings_file(world: World, figures: tuple[str, str, str]) -> None:
    made = config().config_from_init_args(
        ["--tasks-per-level", "1", "--provider", "openai", "--model", "gpt-made-up",
         "--price", "0.1,0.01,0.5", "--price-read-on", "2026-12-01"])
    text = config().dump_config(made)
    for key, value in zip(("input", "cached_input", "output"), figures):
        text, done = re.subn(rf"(?m)^{key} = \S+", f"{key} = {value}", text, count=1)
        assert done == 1, (key, text)
    (world.work / "tasks.toml").write_text(text, encoding="utf-8")
    price = config().load_config(world.work / "tasks.toml").model.price
    assert price is not None
    assert (price.input, price.cached_input, price.output) == tuple(float(f) for f in figures)


def price_row(monkeypatch: pytest.MonkeyPatch) -> str:
    """The `settings` view's `price` row, its wrapped lines joined."""
    session = in_session(Keys(["settings", "quit"]), monkeypatch)
    lines = session.out.splitlines()
    starts = [i for i, line in enumerate(lines) if line.strip().startswith("price ")]
    assert len(starts) == 1, session
    row = [lines[starts[0]]]
    column = row[0].index("$")
    for line in lines[starts[0] + 1:]:
        if not line.strip() or len(line) - len(line.lstrip()) < column:
            break
        row.append(line)
    return " ".join(" ".join(row).split())


@pytest.mark.parametrize("way", list(WRITTEN))
def test_dp_1_the_settings_view_prints_a_declared_price_as_written(
    way: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    figures = WRITTEN[way]
    settings_file(world, figures)
    row = price_row(monkeypatch)
    expected = (f"price ${figures[0]} input, ${figures[1]} cached input, ${figures[2]} output "
                "per million tokens, read 2026-12-01")
    assert row == expected, (row, expected)
