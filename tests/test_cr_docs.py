"""Three limits of this release, stated in the docs where a user reads about the thing they limit.

Each is a fact the docs hold, not a wording: the test finds a paragraph (lines between blank lines,
joined) that carries the fact's words, so the sentence can be written as the page reads best.

- On your own tools, on `shape`, the simulator judges jobs whose middle call repeats only when they
  are done in the listed order: `docs/own-tools-reference.md` says so, and that it holds for now.
- On your own tools, integers above 2**53 are compared as floats: `docs/own-tools-reference.md`
  says so, and that it holds for now.
- `ArmSpec`, from Python, does not check depth and distractor levels yet: the docs say so beside
  what it does check.

The two own-tools notes go in `docs/own-tools-reference.md`, the page on how the responses are made
and judged; `docs/own-tools.md` is held to a word limit by `tests/test_dt_docs.py`.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DOCS = REPO / "docs"
REFERENCE = DOCS / "own-tools-reference.md"

FOR_NOW = re.compile(r"\b(for now|yet|until|not yet|at present|in this release)\b", re.IGNORECASE)
BIG = re.compile(r"2\s*\*\*\s*53|2\s*\^\s*53|2<sup>53</sup>|9,?007,?199,?254,?740,?99[23]")


def paragraphs(path: Path) -> list[str]:
    """The page's paragraphs and list items, each on one line, fenced code left out."""
    out: list[str] = []
    current: list[str] = []
    fenced = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if fenced:
            continue
        starts_item = bool(re.match(r"^\s*([-*+]|\d+\.)\s", line))
        if not line.strip() or starts_item or line.startswith("#"):
            if current:
                out.append(" ".join(current))
            current = [line.strip()] if line.strip() else []
            continue
        current.append(line.strip())
    if current:
        out.append(" ".join(current))
    return [" ".join(text.split()) for text in out if text]


def test_the_reference_says_shape_jobs_with_a_repeated_middle_call_go_in_the_listed_order() -> None:
    """On `shape`, jobs whose middle call repeats are judged right only in the order listed; the
    page says so and that it is so for now."""
    found = [
        text for text in paragraphs(REFERENCE)
        if "shape" in text
        and re.search(r"\border\b", text, re.IGNORECASE)
        and re.search(r"\b(repeat|repeats|repeated|same)\b", text, re.IGNORECASE)
        and re.search(r"\b(middle|second)\b", text, re.IGNORECASE)
        and FOR_NOW.search(text)
    ]
    assert found, (f"{REFERENCE.name} has no paragraph saying that on shape, jobs whose middle "
                   "call repeats must be done in the listed order for now")


def test_the_reference_says_integers_above_two_to_the_53_are_compared_as_floats() -> None:
    """Integers above 2**53 are compared as floats; the page says so and that it is so for now."""
    found = [
        text for text in paragraphs(REFERENCE)
        if BIG.search(text)
        and re.search(r"\bfloat", text, re.IGNORECASE)
        and re.search(r"\binteger", text, re.IGNORECASE)
        and FOR_NOW.search(text)
    ]
    assert found, (f"{REFERENCE.name} has no paragraph saying that integers above 2**53 are "
                   "compared as floats for now")


def sections(path: Path) -> list[list[str]]:
    """The page's paragraphs grouped by heading: each group is a heading and what follows it."""
    out: list[list[str]] = [[]]
    for text in paragraphs(path):
        if text.startswith("#"):
            out.append([])
        out[-1].append(text)
    return [group for group in out if group]


def test_the_docs_say_armspec_does_not_check_depth_and_distractor_levels_yet() -> None:
    """`ArmSpec` refuses a level the knob has no task for on most knobs, and not yet on depth and
    distractor; a section that says what it refuses says that too."""
    found = [
        (page.name, text) for page in sorted(DOCS.glob("*.md")) for group in sections(page)
        if any("ArmSpec" in part for part in group)
        for text in group
        if "depth" in text.lower() and "distractor" in text.lower()
        and re.search(r"\b(not|no)\b", text, re.IGNORECASE)
        and FOR_NOW.search(text)
    ]
    assert found, ("no page under docs/ says that ArmSpec does not check depth and distractor "
                   "levels yet")
