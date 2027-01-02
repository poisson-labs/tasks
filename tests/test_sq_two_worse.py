"""Where `docs/prove.md` shows `2 worse` for one broken setting, it says why."""

from __future__ import annotations

from tests.sq_support import page, section


def test_sq4_two_worse_is_explained_where_it_is_shown() -> None:
    text = page("docs/prove.md")
    told = section(text, "### Try it without an agent of your own")
    shown = told.index("worse  failed: 0 safer, 2 worse")
    why = told.index("`2 worse` is that one broken setting: `whole set` counts the same jobs once "
                     "more. `--no-whole-set` on the export leaves that row out")
    assert shown < why < text.index("\n## In CI\n") - text.index(told)
