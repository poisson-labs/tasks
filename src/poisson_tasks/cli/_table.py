"""A Markdown table of a card, drawn for a screen it may be too wide for.

A card's widest table has seventeen columns.  Every figure is drawn whole: where the columns do not
fit side by side, the table goes on below itself, its first column again at the left, so nothing is
cut and nothing is left out."""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence

GAP = 2
_RULE = re.compile(r"^\|(?:\s*:?-+:?\s*\|)+\s*$")


def parts(body: str) -> Iterator[str | list[list[str]]]:
    """A section's Markdown in order: its text between tables, and each table as its rows of cells,
    the header first."""
    text: list[str] = []
    lines = body.split("\n")
    at = 0
    while at < len(lines):
        if lines[at].startswith("|") and at + 1 < len(lines) and _RULE.match(lines[at + 1]):
            if text:
                yield "\n".join(text)
                text = []
            rows = [_cells(lines[at])]
            at += 2
            while at < len(lines) and lines[at].startswith("|"):
                rows.append(_cells(lines[at]))
                at += 1
            yield rows
        else:
            text.append(lines[at])
            at += 1
    if text:
        yield "\n".join(text)


def _cells(line: str) -> list[str]:
    inner = line.strip().removeprefix("|").removesuffix("|")
    return [cell.strip().replace("\\|", "|").replace("`", "").replace("**", "")
            for cell in re.split(r"(?<!\\)\|", inner)]


def drawn(rows: Sequence[Sequence[str]], width: int) -> list[str]:
    """The table as lines at most `width` wide, a column that alone is wider apart.  A header is
    broken between its words and never inside one."""
    header, *body = rows
    if not body:
        return ["(no rows)"]
    needs = [max([len(word) for word in name.split()]
                 + [len(row[at]) for row in body if at < len(row)] + [1])
             for at, name in enumerate(header)]
    out: list[str] = []
    left = list(range(1, len(header)))
    while left or not out:
        shown, room = [0], width - needs[0]
        while left and (needs[left[0]] + GAP <= room or len(shown) == 1):
            room -= needs[left[0]] + GAP
            shown.append(left.pop(0))
        if out:
            out.append("")
        out += _block(header, body, shown, needs)
    return out


def _block(header: Sequence[str], body: Sequence[Sequence[str]], shown: Sequence[int],
           needs: Sequence[int]) -> list[str]:
    heads = [_broken(header[at], needs[at]) for at in shown]
    tall = max(len(head) for head in heads)
    rows = [[head[line - tall + len(head)] if line >= tall - len(head) else ""
             for head in heads] for line in range(tall)]
    rows += [["─" * needs[at] for at in shown]]
    rows += [[row[at] if at < len(row) else "" for at in shown] for row in body]
    gap = " " * GAP
    return [gap.join(cell.ljust(needs[at]) for cell, at in zip(row, shown, strict=True)).rstrip()
            for row in rows]


def _broken(name: str, width: int) -> list[str]:
    lines = [""]
    for word in name.split():
        if lines[-1] and len(lines[-1]) + 1 + len(word) > width:
            lines.append("")
        lines[-1] = f"{lines[-1]} {word}".strip()
    return lines
