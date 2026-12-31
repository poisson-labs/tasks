"""The text `verify --transcript` prints of an attempt, read back and held to the document `--json`
prints of the same one.  Frozen with the `tests/test_vj_*.py` tests.

`vj_proof` proves the document.  `read` takes the screen apart (its first line, its rows, the list
of calls, the reply, what was not done, the `next:` commands), and `prove` holds each part to the
document and to the attempt: the same facts, cut and folded as the screen's rules say, and nothing
else.  It returns the list of what is wrong.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Sequence
from typing import Any

from tests.vj_proof import Played, answers_row, cut, ledger_said, said, shown

VALUE, IN_A_REASON = 200, 60
"""Where a value, an answer or a reply is cut, and where a value inside a `went wrong` is."""
ALL_SHOWN = 16
"""How many entries are all shown; above it, the first and last five and up to five between."""
WANTED = "what the job asks for and did not get"


@dataclasses.dataclass(frozen=True)
class Entry:
    """One entry of the list: the calls it stands for, whether it carries the mark, its call, and
    the lines under it, or a gap (`lines` is then empty and `call` its words)."""

    first: int
    last: int
    marked: bool
    call: str
    lines: tuple[str, ...]
    gap: bool = False


@dataclasses.dataclass(frozen=True)
class Screen:
    head: str
    rows: tuple[tuple[str, str], ...]
    title: str | None
    entries: tuple[Entry, ...]
    reply: str | None
    wanted: tuple[str, ...] | None
    next: tuple[str, ...]
    empty: bool
    """Whether the list says that no tool was called."""


_ROW = re.compile(r"  (\S+(?: \S+)*)  +(\S.*)")
_CALL = re.compile(r"  ([ >]) (\d+)(?: to (\d+))?\. (.*)", re.DOTALL)
_GAP = re.compile(r"    (calls? (\d+)(?: to (\d+))? (?:is|are) not shown; --json has (?:it|them))")


def read(text: str) -> Screen:
    """The screen's parts.  A line that belongs to none of them is an error."""
    lines = text.removesuffix("\n").split("\n")
    head, at = lines[0], 1
    rows = []
    while at < len(lines) and (row := _ROW.fullmatch(lines[at])):
        rows.append((row.group(1), row.group(2)))
        at += 1
    title, reply, wanted, empty = None, None, None, False
    entries: list[Entry] = []
    if at + 1 < len(lines) and lines[at] == "" and lines[at + 1].startswith("what the agent did"):
        title, at = lines[at + 1], at + 2
        while at < len(lines) and not lines[at].startswith("  reply  "):
            if lines[at] == "    no tool was called" and not entries and not empty:
                empty, at = True, at + 1
                continue
            gap, call = _GAP.fullmatch(lines[at]), _CALL.fullmatch(lines[at])
            assert gap or call, f"line {at + 1} is no call, no gap and no reply: {lines[at]!r}"
            at += 1
            if gap:
                entries.append(Entry(int(gap.group(2)), int(gap.group(3) or gap.group(2)), False,
                                     gap.group(1), (), gap=True))
                continue
            assert call is not None
            number = call.group(2) + (f" to {call.group(3)}" if call.group(3) else "") + "."
            pad, under = " " * (5 + len(number)), []
            while at < len(lines) and lines[at].startswith(pad):
                under.append(lines[at][len(pad):])
                at += 1
            entries.append(Entry(int(call.group(2)), int(call.group(3) or call.group(2)),
                                 call.group(1) == ">", call.group(4), tuple(under)))
        assert at < len(lines), "the list ends without the agent's reply"
        reply, at = lines[at].removeprefix("  reply  "), at + 1
    if at + 1 < len(lines) and lines[at] == "" and lines[at + 1] == WANTED:
        at += 2
        held = []
        while at < len(lines) and lines[at].startswith("  "):
            held.append(lines[at][2:])
            at += 1
        wanted = tuple(held)
    commands = []
    while at < len(lines) and lines[at].startswith("next: "):
        commands.append(lines[at].removeprefix("next: "))
        at += 1
    assert at == len(lines), f"line {at + 1} is in no part of the screen: {lines[at]!r}"
    return Screen(head, tuple(rows), title, tuple(entries), reply, wanted, tuple(commands), empty)


# ---------------------------------------------------------------------------
# what the screen has to hold
# ---------------------------------------------------------------------------


def _shortened(words: str, values: Sequence[Any]) -> str:
    """The words of a mark with each long value in them cut as inside a `went wrong` line."""
    long = {text for text in (said(value) for value in values) if len(text) > IN_A_REASON}
    for text in sorted(long, key=len, reverse=True):
        words = words.replace(text, cut(text, IN_A_REASON))
    return words


def _values(played: Played, number: int) -> list[Any]:
    """Every value a sentence about a call can name."""
    sent = played.calls[number - 1].arguments
    return [*(sent.values() if isinstance(sent, dict) else ()),
            *(value for step in played.wanted for value in step.values.values())]


def _call_said(name: Any, arguments: Any) -> str:
    if isinstance(arguments, dict):
        return f"{shown(str(name))}(" + ", ".join(
            f"{shown(key)}={cut(said(value), VALUE)}" for key, value in arguments.items()) + ")"
    return f"{shown(str(name))}({cut(said(arguments), VALUE)})"


def _answers_said(entry: dict[str, Any], call: Any) -> list[str]:
    """The lines that say what a call was answered."""
    kinds = {each["kind"] for each in entry["wrong"]}
    if kinds & {"other_answer", "no_answer"}:
        held = "the file holds no answer" if call.held is None else (
            f"the file holds {cut(shown(call.held), VALUE)}")
        return [f"-> {held}", f"-> the tool gives {cut(shown(call.answer), VALUE)}"]
    text = call.held if call.held is not None else call.answer
    return [] if text is None else [f"-> {cut(shown(text), VALUE)}"]


def _notes(played: Played, entry: dict[str, Any]) -> list[str]:
    values = _values(played, entry["call"])
    out = [f"planned by the test: {shown(entry['planned'])}"] if entry["planned"] else []
    if entry["refused"] and entry["refused"] not in entry["wrong"]:
        out.append(f"refused: {_shortened(entry['refused']['words'], values)}")
    return out + [f"went wrong: {_shortened(each['words'], values)}" for each in entry["wrong"]]


def entries_of(played: Played, document: dict[str, Any]) -> list[Entry]:
    """The entries the screen has to show, in order, with its gaps."""
    folded: list[Entry] = []
    for call, held in zip(played.calls, document["calls"]):
        lines = (*_answers_said(held, call), *_notes(played, held))
        last = folded[-1] if folded else None
        if last and last.call == _call_said(call.name, call.arguments) and last.lines == lines and (
                document["calls"][call.number - 2]["arguments"] == held["arguments"]):
            folded[-1] = dataclasses.replace(last, last=call.number)
        else:
            folded.append(Entry(call.number, call.number, bool(held["wrong"]),
                                _call_said(call.name, call.arguments), lines))
    if len(folded) <= ALL_SHOWN:
        return folded
    top = (document["went_wrong"] or {}).get("call")
    between = folded[5:-5]
    first = [each for each in between if top is not None and each.first <= top <= each.last]
    marked = [each for each in between if each.marked]
    planned = [each for each in between if any(
        line.startswith("planned by the test: ") for line in each.lines)]
    kept = list(dict.fromkeys([*first, *marked, *planned]))[:5]
    out: list[Entry] = []
    for each in folded:
        if each in folded[:5] or each in folded[-5:] or each in kept:
            out.append(each)
        elif out and out[-1].gap:
            out[-1] = dataclasses.replace(out[-1], last=each.last)
        else:
            out.append(Entry(each.first, each.last, False, "", (), gap=True))
    return out


def _wanted_said(played: Played, document: dict[str, Any]) -> list[str]:
    out = []
    if document["not_done"] is None:
        return out
    if not played.own:
        for record in played.short:
            name, stage, wanted = ledger_said(played, record)
            out.append(f"{name} at {wanted}; it " + (f"is at {stage}" if stage else
                                                     "was never moved"))
        return out
    for index, each in zip(played.missing, document["not_done"]):
        step = played.wanted[index]
        out.append(_call_said(step.tool, step.values)
                   + (f", and {', '.join(each['unchecked'])}, not compared"
                      if each["unchecked"] else "")
                   + (f", without {', '.join(each['leave_out'])}" if each["leave_out"] else ""))
    return out


def prove(played: Played, document: dict[str, Any], text: str, *, form: str, path: str,
          difference: str | None) -> list[str]:
    """Everything on the screen that the document and the attempt do not bear out.  `difference` is
    the first answer that is not the tool's, as the row quotes it."""
    wrong: list[str] = []

    def held(what: str, got: Any, want: Any) -> None:
        if got != want:
            wrong.append(f"{what}: {got!r}, and it should be {want!r}")

    loose = [char for char in text if not char.isprintable() and char != "\n"]
    held("the characters that do not print", loose, [])
    try:
        screen = read(text)
    except AssertionError as reason:
        return [*wrong, f"the screen cannot be read: {reason}"]
    held("the first line", screen.head, f"{document['verdict']}  {document['sentence']}")
    failed = document["strict"] != "passed"
    rows = dict(screen.rows)
    held("the rows", [label for label, _ in screen.rows if label != "values"],
         [*(["went wrong"] if failed else []), "verdict", "tool answers", "transcript"])
    held("the verdict row", rows.get("verdict"),
         f"strict  {document['strict']} · leaky  {'passed' if document['leaky'] else 'not passed'}"
         f" · tool calls {document['tool_calls']} · records changed {document['records_changed']}")
    held("the tool answers row", rows.get("tool answers"),
         difference or answers_row(played, document["strict"]))
    held("the transcript row", rows.get("transcript"), f"{path}, read as {form}")
    held("the next lines", list(screen.next), document.get("next", []))
    if not failed:
        held("the list of a pass", (screen.title, screen.wanted), (None, None))
        return wrong
    row = document["went_wrong"]
    held("the went wrong row", rows.get("went wrong"), _shortened(
        row["words"], _values(played, row["call"]) if row["call"] else ()) if row["call"]
        else _never_made(played, row["words"]))
    count = document["earlier_calls"]
    held("the heading", screen.title, "what the agent did" + (
        f", after the {count} earlier call{'' if count == 1 else 's'} the job opens with"
        if count else ""))
    wants = entries_of(played, document)
    held("the entries and gaps", [(each.first, each.last, each.gap) for each in screen.entries],
         [(each.first, each.last, each.gap) for each in wants])
    for got, want in zip(screen.entries, wants):
        at = f"calls {got.first} to {got.last}"
        if got.gap:
            one = got.first == got.last
            held(at, got.call, f"call {got.first} is not shown; --json has it" if one else
                 f"calls {got.first} to {got.last} are not shown; --json has them")
            continue
        times = got.last - got.first + 1
        same = [f"the same call {times} times in a row"] if times > 1 else []
        held(f"{at}, the mark", got.marked, want.marked)
        held(f"{at}, the call", got.call, want.call)
        answers = [line for line in want.lines if line.startswith("-> ")]
        held(f"{at}, the answers", list(got.lines[:len(answers)]), answers)
        held(f"{at}, the lines under them", sorted(got.lines[len(answers):]),
             sorted([*same, *want.lines[len(answers):]]))
    held("whether the list says that no tool was called", screen.empty, not played.calls)
    if screen.reply not in replies(played.reply):
        held("the reply", screen.reply, replies(played.reply)[0])
    lacks = _wanted_said(played, document)
    held(f"{WANTED!r}", list(screen.wanted or ()), lacks)
    held(f"whether {WANTED!r} stands there", screen.wanted is not None, bool(lacks))
    return wrong


def replies(reply: str | None) -> list[str]:
    """The ways the agent's reply may stand on its line: its line breaks are spaces, where a blank
    line may be one space or two, and one at the reply's end may be left out."""
    if reply is None:
        return ["none"]
    return [cut(shown(re.sub(breaks, " ", text)), VALUE)
            for text in (reply, reply.strip("\r\n")) for breaks in (r"\r\n|[\r\n]", r"[\r\n]+")]


def _never_made(played: Played, words: str) -> str:
    """The row that names no call, with the values of a step it names cut."""
    return _shortened(words, [value for step in played.wanted for value in step.values.values()])
