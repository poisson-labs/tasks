"""`docs/cli-look.md` is the shared command-line rules page, byte for byte.

The Poisson Labs tools keep one page of command-line rules, each as its own `docs/cli-look.md`,
with the same bytes in every tool; what is this tool's own goes in `docs/cli-look-notes.md`.
This pins the copy's SHA-256, its line count and its size, so an edit to the copy fails here and
a change to the rules arrives as a new copy of the whole page.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

COPY = Path(__file__).resolve().parents[1] / "docs" / "cli-look.md"
SHA256 = "fed12546b9c36d5dafaa7c75f33f81b025594a6aebd24a1a4d85e6533ecd358e"
LINES = 337
SIZE = 18883


def test_the_copy_is_the_shared_page_byte_for_byte() -> None:
    data = COPY.read_bytes()
    assert (hashlib.sha256(data).hexdigest(), data.count(b"\n"), len(data)) == (SHA256, LINES, SIZE)


def test_the_copy_starts_and_ends_as_the_shared_page_does() -> None:
    lines = COPY.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "# The command-line look", lines[0]
    assert lines[-1] == ("- The script only sorts and filters tables. A page works with the script "
                         "off."), lines[-1]
