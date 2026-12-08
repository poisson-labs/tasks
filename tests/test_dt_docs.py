"""Three dense docs pages, tightened, with every promised name kept and every link resolving,
frozen as tests.

`docs/knobs-and-arms.md`, `docs/own-tools.md` and the README (whose user sections the site shows
as the Tasks overview) are made shorter: a lead that says what the page answers, repeated
explanations replaced by a link to the one page that holds them, and prose turned into lists and
runnable blocks where that helps.  Nothing promised is dropped: every option, name and schema a
page lists stays listed somewhere in the docs.

The invariants:
- **I2.1** each page has at least 10% fewer words than at 0.4.5 (`len(text.split())`: 5,795, 5,532
  and 2,462 then, so at most 5,215, 4,978 and 2,215).  Two guards, which hold at 0.4.5: no run of
  prose over 250 words, and no section with more than 400 words of prose between two headings
  (tables and fenced blocks aside), except the README's first screen, above its first `---`;
- **I2.3** every inline code name (`poisson_tasks.<module>.<name>`, `--option`,
  `poisson-tasks.<doc>/<n>`) that appears in `README.md` and `docs/` at 0.4.5 still appears
  somewhere in them (`tests/fixtures/dt/names-0.4.5.json`, read from 0.4.5's pages with
  `names_in` below);
- **I2.4** every relative link and heading anchor in `README.md` and `docs/` resolves;
- **I2.2** (the calibration page) `docs/calibration.md` is `card --page`'s output, the published cards
  as the renderer writes them, and it is not tightened in this release: it stays byte for byte
  0.4.5's and gets no docs-check block.  Its two pins, `tests/test_cal_combined_card.py` (the page
  equals the rendering) and `tests/test_fd4_pending_published_page.py` (its sha256), are rerun
  unedited.

Every docs-check block on the three pages runs and matches in the docs check from the wheel
(`scripts/docs_blocks.py`, in `ci.yml`); the tests that pin text on these pages are rerun, edited
only where they pinned a sentence the tightening removed.

**Words.**  A *prose line* is a line that is not blank and is none of: a heading, a list item
(`-`, `*`, `+` or `N.` after any indent), a table row, an indented line, a line of a fenced block,
an HTML comment.  A *run of prose* is consecutive prose lines, blank lines included, with nothing
else between them.  A section's *prose* is every word between two headings but those of tables,
fenced blocks and HTML comments.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PAGES = {
    "docs/knobs-and-arms.md": (5795, 5215),
    "docs/own-tools.md": (5532, 4978),
    "README.md": (2462, 2215),
}
"""Each page's words at 0.4.5, and the most it may have: at least 10% fewer."""
RUN_LIMIT = 250
SECTION_LIMIT = 400
NAMES_045 = Path(__file__).with_name("fixtures") / "dt" / "names-0.4.5.json"
CALIBRATION_045 = "12bd406be5d91e48aa38cb2e81a19e442b2fc8d0fbb9d9e8d857ef5e1060cbaa"
"""sha256 of `docs/calibration.md` at 0.4.5."""

LIST_ITEM = re.compile(r"^\s*([-*+]|\d+\.)\s")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})")


def read(name: str) -> str:
    return (REPO / name).read_text(encoding="utf-8")


def kinds(text: str) -> Iterator[tuple[str, str]]:
    """Each line of `text` with its kind: fence, comment, blank, heading, table, list, indented or
    prose."""
    fence: str | None = None
    comment = False
    for line in text.splitlines():
        stripped = line.strip()
        if fence is not None:
            yield "fence", line
            if stripped.startswith(fence):
                fence = None
            continue
        opened = FENCE.match(line)
        if opened:
            fence = opened.group(1)
            yield "fence", line
            continue
        if comment or stripped.startswith("<!--"):
            yield "comment", line
            comment = not stripped.endswith("-->")
            continue
        if not stripped:
            yield "blank", line
        elif stripped.startswith("#"):
            yield "heading", line
        elif stripped.startswith("|"):
            yield "table", line
        elif LIST_ITEM.match(line):
            yield "list", line
        elif line[:1].isspace():
            yield "indented", line
        else:
            yield "prose", line


def prose_runs(text: str) -> list[int]:
    runs, current = [], 0
    for kind, line in kinds(text):
        if kind == "prose":
            current += len(line.split())
        elif kind != "blank":
            runs.append(current)
            current = 0
    runs.append(current)
    return runs


def section_prose(text: str) -> list[tuple[int, str]]:
    found, current, title = [], 0, "(above the first heading)"
    for kind, line in kinds(text):
        if kind == "heading":
            found.append((current, title))
            current, title = 0, line.strip()
        elif kind in ("prose", "list", "indented"):
            current += len(line.split())
    found.append((current, title))
    return found


def first_screen(text: str) -> str:
    """The README's first screen: everything above its first `---` line."""
    lines = text.splitlines()
    end = next(i for i, line in enumerate(lines) if line.strip() == "---")
    return "\n".join(lines[:end])


# ---------------------------------------------------------------------------
# I2.1
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("page", list(PAGES))
def test_dt_i2_1_the_page_has_at_least_a_tenth_fewer_words_than_at_0_4_5(page: str) -> None:
    then, most = PAGES[page]
    assert most == then * 9 // 10
    words = len(read(page).split())
    assert words <= most, f"{page}: {words} words, at most {most} (0.4.5: {then})"


@pytest.mark.parametrize("page", list(PAGES))
def test_dt_i2_1_no_run_of_prose_is_over_250_words(page: str) -> None:
    """A guard: it holds at 0.4.5 (the longest runs are 133, 131 and 174 words)."""
    assert max(prose_runs(read(page))) <= RUN_LIMIT


@pytest.mark.parametrize("page", list(PAGES))
def test_dt_i2_1_no_section_has_over_400_words_of_prose(page: str) -> None:
    """A guard: it holds at 0.4.5, the README's first screen aside."""
    text = read(page)
    if page == "README.md":
        screen = first_screen(text)
        text = text[len(screen):]
    over = [(words, title) for words, title in section_prose(text) if words > SECTION_LIMIT]
    assert over == [], over


def test_dt_the_measures_read_what_they_say() -> None:
    """The control: a run of prose over the limit, a section over the limit and the first screen
    are each found."""
    long_run = "\n".join(["word " * 60] * 5)
    assert max(prose_runs(long_run)) == 300
    assert max(prose_runs("word " * 200 + "\n\n- a list item\n\n" + "word " * 200)) == 200
    sections = section_prose("# a\n\n" + "word " * 401 + "\n\n| table | " + "w " * 500 + "|\n")
    assert max(words for words, _ in sections) == 401
    assert first_screen("one\n\n---\n\ntwo") == "one\n"


# ---------------------------------------------------------------------------
# I2.3
# ---------------------------------------------------------------------------

SPAN = re.compile(r"(?<!`)`([^`\n]+)`(?!`)")
NAME_PATTERNS = (
    re.compile(r"\bpoisson_tasks(?:\.[A-Za-z_][A-Za-z0-9_]*)+"),
    re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*"),
    re.compile(r"\bpoisson-tasks\.[a-z][a-z-]*/\d+"),
)


def names_in(text: str) -> set[str]:
    """The code names in `text`'s inline code spans (fenced blocks aside)."""
    found: set[str] = set()
    for kind, line in kinds(text):
        if kind == "fence":
            continue
        for span in SPAN.findall(line):
            for pattern in NAME_PATTERNS:
                found |= set(pattern.findall(span))
    return found


def docs_pages() -> list[Path]:
    return [REPO / "README.md", *sorted((REPO / "docs").rglob("*.md"))]


def test_dt_i2_3_every_code_name_the_docs_held_at_0_4_5_is_still_held() -> None:
    then = set(json.loads(NAMES_045.read_text(encoding="utf-8")))
    assert {"poisson_tasks.mcp_list.list_mcp_tools", "--yes"} <= then
    now: set[str] = set()
    for page in docs_pages():
        now |= names_in(page.read_text(encoding="utf-8"))
    assert sorted(then - now) == []


# ---------------------------------------------------------------------------
# I2.4
# ---------------------------------------------------------------------------

LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def slug(heading: str) -> str:
    """A heading's anchor as GitHub writes it: lower case, punctuation but `-` and `_` dropped,
    spaces as `-`."""
    text = heading.replace("`", "").strip().lower()
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def anchors(path: Path) -> set[str]:
    found: set[str] = set()
    seen: dict[str, int] = {}
    for kind, line in kinds(path.read_text(encoding="utf-8")):
        if kind == "heading":
            match = re.match(r"^\s*#{1,6}\s+(.*?)\s*#*\s*$", line)
            if match:
                name = slug(match.group(1))
                count = seen.get(name, 0)
                seen[name] = count + 1
                found.add(name if count == 0 else f"{name}-{count}")
        found |= set(re.findall(r'<a (?:name|id)="([^"]+)"', line))
    return found


def test_dt_i2_4_every_relative_link_and_anchor_in_the_docs_resolves() -> None:
    checked, broken = 0, []
    for page in docs_pages():
        for kind, line in kinds(page.read_text(encoding="utf-8")):
            if kind == "fence":
                continue
            for target in LINK.findall(re.sub(r"`[^`]*`", "", line)):
                if re.match(r"^[a-z][a-z0-9+.-]*:", target):
                    continue
                checked += 1
                path, _, fragment = target.partition("#")
                dest = (page.parent / path).resolve() if path else page
                where = f"{page.relative_to(REPO)}: {target}"
                if not dest.exists():
                    broken.append(f"{where} (no such file)")
                elif fragment and dest.suffix == ".md" and fragment not in anchors(dest):
                    broken.append(f"{where} (no such heading)")
    assert checked > 50, checked
    assert broken == [], broken


# ---------------------------------------------------------------------------
# I2.2: the calibration page stays as it is
# ---------------------------------------------------------------------------


def test_dt_i2_2_the_calibration_page_is_0_4_5s_byte_for_byte() -> None:
    import hashlib

    data = (REPO / "docs" / "calibration.md").read_bytes()
    assert hashlib.sha256(data).hexdigest() == CALIBRATION_045


def test_dt_i2_2_the_calibration_page_has_no_docs_check_block() -> None:
    from tests.test_fd6_docs import blocks_of

    text = read("docs/calibration.md")
    assert "docs-check" not in text
    assert [block for block in blocks_of(text) if block.marker is not None] == []
