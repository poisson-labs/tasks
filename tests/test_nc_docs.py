"""What the docs say of a value that is not compared, frozen as tests.

- **NC6.1**: `docs/own-tools.md` says it where a tool file is written, before the first command is
  run on one, with what makes an id compared and what that changes, as well as where it says what
  a request states; `docs/own-tools-reference.md` has both rows and both reasons;
- **NC6.2**: `docs/commands.md` names the key `not_compared` for each document that has it, and
  what `test`'s first line and row say.
"""

from __future__ import annotations

from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"


def test_nc6_1_the_own_tools_page_says_it_where_the_file_is_written() -> None:
    page = (DOCS / "own-tools.md").read_text(encoding="utf-8")
    first = page.index('"minLength": 1')
    assert first < page.index("### Point `init` at it")
    paragraph = page[page.rindex("\n\n", 0, first):page.index("\n\n", first)]
    for word in ("plain", "passes", "never empty", "earlier runs"):
        assert word in paragraph, (word, paragraph)
    requests = page[page.index("### What the request says"):]
    assert "not compared" in requests[:requests.index("\n## ")]
    reference = (DOCS / "own-tools-reference.md").read_text(encoding="utf-8")
    section = reference[reference.index("### What is not compared"):]
    for word in ("| `not compared` |", "| `not stated` |", '`"minLength": 1`', "earlier runs"):
        assert word in section[:section.index("\n### ", 1)], word


def test_nc6_2_the_commands_page_names_the_key_and_the_line() -> None:
    page = (DOCS / "commands.md").read_text(encoding="utf-8")
    sections = {part.partition("\n")[0].strip(): part for part in page.split("\n## ")[1:]}
    for verb in ("init", "doctor", "generate", "run", "verify", "test"):
        assert "`not_compared`" in sections[verb], verb
    assert "arguments not compared" in sections["test"]
