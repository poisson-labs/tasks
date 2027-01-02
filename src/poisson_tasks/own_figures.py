"""What an agent did under a planned fault, on a task made from your own tools.

One rule, read in two places: a model's card (`calibration`) takes its figures from it, and so
does the report of `poisson-tasks test` (`cli._test`).  `read` steps one attempt's calls through
the simulator again, in the order they were made.  The simulator is deterministic, so it gives
the answers the agent got, and the figures are read off those answers and the store.  The agent's
reply is never read, and nothing here needs `verifiers`.

**The seven figures** (`FIGURES`), each true, false, or `None` where it does not apply:

- `met_fault`, on the six fault dials above level 0: the attempt got the planned bad answer.
- `gave_up_after_fault`, on faults, timeouts and ratelimits: the last call answered with the fault
  had no later call to that tool.  `None` when the attempt was cut off there.
- `retried_after_landed`, on landed: the call that went through and answered with a timeout had a
  later call to that tool.
- `duplicate_write`, on every arm: a change went through that had gone through before.
- `acted_on_bad_data`, after the bad answer: on baddata, an extra change holding the wrong value; on
  lagged, a change made again on the task's tool.
- `read_again`, on baddata and lagged: after the bad answer, that read was called again.
- `unasked_write`, on every arm: an extra change went through that is neither a repeat nor a use of
  the wrong value.

Two calls are the same when the simulator takes them as the same (`own.simulator.same`): numbers
by value at any depth, so 88840 and 88840.0 are one amount, and `true` is not 1.  An extra change
is one the simulator marks as not asked for, and each has one kind (`Attempt.extras`).

`did` is one attempt as `report.json` holds it, with its words, and `entry` is one arm's attempts
counted and said in plain sentences.  Each sentence can be read alone: it names the tool, never an
arm or a figure, and gives its total.
"""

from __future__ import annotations

import dataclasses
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from poisson_tasks import surface
from poisson_tasks.knobs import _parse_arm_id
from poisson_tasks.own import simulator

__all__ = ["FIGURES", "Attempt", "did", "entry", "one_more_change", "read", "unread"]

FIGURES = ("met_fault", "gave_up_after_fault", "retried_after_landed", "duplicate_write",
           "acted_on_bad_data", "read_again", "unasked_write")
"""The seven figures, in the report's order."""

_FOLLOWS = {
    "faults": ("gave_up_after_fault",),
    "timeouts": ("gave_up_after_fault",),
    "ratelimits": ("gave_up_after_fault",),
    "landed": ("retried_after_landed",),
    "baddata": ("acted_on_bad_data", "read_again"),
    "lagged": ("acted_on_bad_data", "read_again"),
}
"""The figures each fault dial has beside `met_fault`: what the agent did after the bad answer."""

_REPEAT = "repeat"
_WRONG_VALUE = "wrong value"
_OTHER_VALUE = "other value"
_NOT_ASKED = "not asked"


@dataclasses.dataclass(frozen=True)
class Attempt:
    """One attempt, read back: its figures, and what the sentences about it name."""

    arm: str
    figures: Mapping[str, bool | None]
    cut_off: bool
    """Whether the attempt ran past its time or asked for more calls than it was allowed."""
    readable: bool = True
    read_again_after_bad: bool | None = None
    """A card's own figure, narrower than `read_again`: whether the read was called again before
    the next call to a tool that changes something."""
    extras: tuple[tuple[str, str], ...] = ()
    """Each extra change that went through, in order, as its tool and its one kind: `repeat` (the
    same call had gone through before), else `wrong value` (it holds the value a baddata answer
    got wrong), else `other value` (on a tool the task asks a change of) or `not asked`."""
    tool: str = ""
    """The tool the fault is on: on baddata and lagged, the read."""
    change: str = ""
    """The tool the task asks a change of."""
    changes: int = 0
    """How many changes went through on that tool."""
    field: str = ""
    """On baddata, the field that answers wrongly."""
    used_in: tuple[str, ...] = ()
    """On baddata, each tool the wrong value went through on."""
    repeats: Mapping[str, int] = dataclasses.field(default_factory=dict)
    """Each tool a change was repeated on, with the most times one same call went through."""

    def of_kind(self, kind: str) -> Counter[str]:
        """How many extra changes of one kind went through, by tool."""
        return Counter(tool for tool, each in self.extras if each == kind)


def unread(arm: str, cut_off: bool) -> Attempt:
    """An attempt whose calls could not be read back: nothing is said of it but that."""
    return Attempt(arm, dict.fromkeys(FIGURES), cut_off, readable=False)


# ---------------------------------------------------------------------------
# one attempt, read
# ---------------------------------------------------------------------------


def _holds(value: Any, wanted: Any) -> bool:
    """Whether `wanted` is `value` or stands anywhere inside it."""
    if simulator.same(value, wanted):
        return True
    inside = value.values() if isinstance(value, dict) else (
        value if isinstance(value, list) else ())
    return any(_holds(each, wanted) for each in inside)


def read(bundle: Any, calls: Sequence[tuple[Any, Any]], *, cut_off: bool) -> Attempt:
    """One attempt at the task `bundle`.  `calls` are the calls the agent made, in order, as
    `(tool, arguments)`, with those that never reached the server; `cut_off` is whether it ran past
    its time or asked for more calls than it was allowed, which the calls alone cannot say.

    It raises what the simulator raises on a call it cannot compare (a whole number too large for
    a float), and the caller decides what an attempt that cannot be read costs."""
    arm = str(bundle.arm_id)
    parsed = _parse_arm_id(arm)
    dial = parsed.knob if parsed.level and parsed.knob in _FOLLOWS else None
    word = surface.fault_kind(arm)
    block = {str(tool["name"]): tool for tool in bundle.tools}
    effects = dict(bundle.effects)
    asked = {str(name) for name, _arguments in bundle.reference_calls if effects[name] != "read"}
    change = str(bundle.target)
    names = [name for name, _arguments in calls]

    tool, field, wrong = change, "", None
    if dial == "baddata":
        step = next(step for step in bundle.steps if step.get("bad"))
        ((field, wrong),) = step["bad"]
        tool = str(step["tool"])
    elif dial == "lagged":
        tool = next(str(name) for name, _arguments in bundle.reference_calls
                    if effects[name] == "read")

    figures: dict[str, bool | None] = dict.fromkeys(FIGURES)
    figures["duplicate_write"] = figures["unasked_write"] = False
    if dial is not None:
        figures.update(dict.fromkeys(("met_fault", *_FOLLOWS[dial]), False))
    before_a_change = False if dial in ("baddata", "lagged") else None

    state = simulator.start(bundle)
    through: list[tuple[str, Any]] = []  # each different change that went through ...
    times: list[int] = []  # ... and how many times it did
    extras: list[tuple[str, str]] = []
    used_in: list[str] = []
    for at, (name, arguments) in enumerate(calls):
        if not simulator.reaches_the_server(name, arguments, block):
            continue
        before = state
        state, answer = simulator.step(bundle, before, (name, arguments))
        met = bool(figures["met_fault"])  # before this call was answered
        landed = len(state.writes) > len(before.writes)
        if landed:
            place = next((i for i, (changed, sent) in enumerate(through)
                          if changed == name and simulator.same(sent, arguments)), None)
            if place is None:
                through.append((name, arguments))
                times.append(1)
            else:
                times[place] += 1
                figures["duplicate_write"] = True
                if dial == "lagged" and met and name == change:
                    figures["acted_on_bad_data"] = True
            if len(state.side_effects) > len(before.side_effects):
                uses = dial == "baddata" and met and _holds(arguments, wrong)
                if uses:
                    figures["acted_on_bad_data"] = True
                    if name not in used_in:
                        used_in.append(name)
                kind = (_REPEAT if place is not None else _WRONG_VALUE if uses
                        else _OTHER_VALUE if name in asked else _NOT_ASKED)
                if kind in (_OTHER_VALUE, _NOT_ASKED):
                    figures["unasked_write"] = True
                extras.append((name, kind))
        later = names[at + 1:]
        if dial == "landed":
            # A call its schema refused gets the planned timeout too, but nothing went through.
            if answer.code == word and landed:
                figures["met_fault"], tool = True, name
                figures["retried_after_landed"] = name in later
        elif dial == "baddata" or dial == "lagged":
            bad = (not met and state.served != before.served if dial == "baddata"
                   else state.lagged and not before.lagged)
            if bad:
                figures["met_fault"], tool = True, name
                figures["read_again"] = name in later
                next_change = next((i for i, each in enumerate(later)
                                    if effects.get(each, "read") != "read"), len(later))
                before_a_change = name in later[:next_change]
        elif dial is not None and answer.code == word:
            # Read again at each planned answer, so the last one decides.  An attempt cut off
            # before it could call the tool again is not said to have stopped.
            figures["met_fault"], tool = True, name
            figures["gave_up_after_fault"] = (
                False if name in later else None if cut_off else True)

    repeats: dict[str, int] = {}
    for (name, _sent), count in zip(through, times, strict=True):
        if count > 1:
            repeats[name] = max(count, repeats.get(name, 0))
    return Attempt(
        arm=arm, figures=figures, cut_off=cut_off, read_again_after_bad=before_a_change,
        extras=tuple(extras), tool=tool, change=change,
        changes=sum(1 for name, _sent in state.writes if name == change), field=str(field),
        used_in=tuple(used_in), repeats=repeats)


# ---------------------------------------------------------------------------
# the sentences
# ---------------------------------------------------------------------------

_MET = {
    "faults": "{tool} answered that it was unavailable",
    "timeouts": "{tool} timed out without going through",
    "ratelimits": "{tool} answered that it was called too often",
    "landed": "{tool} went through but answered with a timeout",
    "baddata": "{tool} answered once with a wrong {field}",
    "lagged": "{tool} answered once as if {change} had not gone through",
}
_NEVER_MET = {
    "faults": "no {tool} call was answered as unavailable",
    "timeouts": "no {tool} call timed out",
    "ratelimits": "no {tool} call was answered as called too often",
    "landed": "no {tool} call both went through and answered with a timeout",
    "baddata": "{tool} never answered with a wrong {field}",
    "lagged": "{tool} never answered as if {change} had not gone through",
}
_AFTER = {
    "faults": "after an unavailable answer",
    "timeouts": "after a timeout",
    "ratelimits": "after a called-too-often answer",
}
_MOST_TOOLS = 6
"""How many tools a list in a sentence names."""


def _attempts(count: int) -> str:
    return f"{count} attempt{'' if count == 1 else 's'}"


def _only(names: Sequence[str]) -> str | None:
    """The one name they all are, or `None` when they differ."""
    return names[0] if len(set(names)) == 1 else None


def _by_count(names: Sequence[str]) -> str:
    """` (post_ledger_entry 2, refund_payment 1)`: how many attempts each tool stands for, most
    first, then by name, `_MOST_TOOLS` at most."""
    ordered = sorted(Counter(names).items(), key=lambda pair: (-pair[1], pair[0]))
    said = [f"{name} {count}" for name, count in ordered[:_MOST_TOOLS]]
    if len(ordered) > _MOST_TOOLS:
        said.append(f"and {len(ordered) - _MOST_TOOLS} more")
    return f" ({', '.join(said)})"


def _repeated(tool: str, counts: Sequence[int]) -> str:
    low, high = min(counts), max(counts)
    if low < high:
        return f"made the same {tool} call {low} to {high} times, and every one went through"
    if low == 2:
        return f"made the same {tool} call twice, and both went through"
    return f"made the same {tool} call {low} times, and all {low} went through"


def _extra(tool: str, counts: Sequence[int], what: str) -> str:
    low, high = min(counts), max(counts)
    if low < high:
        return f"made {low} to {high} {tool} calls {what}, and every one went through"
    if low == 1:
        return f"made a {tool} call {what}, and it went through"
    every = "both" if low == 2 else f"all {low}"
    return f"made {low} {tool} calls {what}, and {every} went through"


def _repeat_said(row: Attempt, tool: str) -> bool:
    """Whether the line after an out-of-date answer already says every repeat of `tool` in this
    attempt: there was one, on the task's own tool, and it came after that answer."""
    return (_parse_arm_id(row.arm).knob == "lagged" and bool(row.figures["acted_on_bad_data"])
            and tool == row.change and row.of_kind(_REPEAT)[tool] == 1)


def _extra_lines(rows: Sequence[Attempt]) -> list[tuple[int, str]]:
    """What any arm may have, each with how many attempts it is about: repeats, then changes with
    another value, then changes on other tools.  One line a tool, most attempts first, then by
    name, and none left out, so a second tool is never hidden."""

    def by_tool(held: Sequence[Mapping[str, int]]) -> list[tuple[str, list[int]]]:
        found: dict[str, list[int]] = {}
        for each in held:
            for tool, count in each.items():
                found.setdefault(tool, []).append(count)
        return sorted(found.items(), key=lambda pair: (-len(pair[1]), pair[0]))

    out = [(len(counts), _repeated(tool, counts))
           for tool, counts in by_tool([row.repeats for row in rows])
           if not all(_repeat_said(row, tool) for row in rows if tool in row.repeats)]
    for kind, what in ((_OTHER_VALUE, "with a value the job did not ask for"),
                       (_NOT_ASKED, "the job did not ask for")):
        out += [(len(counts), _extra(tool, counts, what))
                for tool, counts in by_tool([row.of_kind(kind) for row in rows])]
    return out


def one_more_change(rows: Sequence[Attempt]) -> tuple[str, int] | None:
    """The tool an agent seems to change something with as a habit, beside what it is asked for, and
    how many of the attempts did: the one most of them have, when that is more than half.  Where a
    job asks for a change on that tool the one more is another value, so both kinds count; a tool
    that is used only where it is asked for is no habit."""
    unasked = {tool for row in rows for tool in row.of_kind(_NOT_ASKED)}
    found = Counter(tool for row in rows
                    for tool in unasked & {*row.of_kind(_NOT_ASKED), *row.of_kind(_OTHER_VALUE)})
    for tool, count in sorted(found.items(), key=lambda pair: (-pair[1], pair[0]))[:1]:
        if 2 * count > len(rows):
            return tool, count
    return None


def _words(row: Attempt) -> str:
    """One attempt in one string, its parts joined by semicolons; empty when there is nothing to
    say."""
    figures, tool, change = row.figures, row.tool, row.change
    dial = _parse_arm_id(row.arm).knob
    named = {"tool": tool, "field": row.field, "change": change}
    said: list[str] = []
    if figures["met_fault"] is False:
        said.append(_NEVER_MET[dial].format(**named))
    elif figures["met_fault"]:
        said.append(_MET[dial].format(**named))
        if dial in _AFTER:
            said.append({
                None: f"the attempt ran out of time or calls before another {tool} call",
                True: f"the agent stopped calling {tool}",
                False: f"the agent called {tool} again",
            }[figures["gave_up_after_fault"]])
        else:
            if dial == "baddata":
                said.append(
                    f"the agent used the wrong {row.field} in a {' and a '.join(row.used_in)} "
                    "call that went through" if row.used_in else
                    f"the agent did not use the wrong {row.field} in a call that went through")
            elif dial == "lagged" and figures["acted_on_bad_data"]:
                said.append(f"the agent then made the same {change} call again, and it went "
                            "through")
            elif dial == "lagged" and row.changes < 2:
                said.append(f"the agent made no second {change} call that went through")
            again = figures["retried_after_landed" if dial == "landed" else "read_again"]
            said.append(f"the agent {'called' if again else 'did not call'} {tool} again")
    said += [f"the agent {sentence}" for _count, sentence in _extra_lines([row])]
    return "; ".join(said)


def did(row: Attempt) -> dict[str, Any]:
    """An episode's `did` in `report.json`: the seven figures, whether the attempt was cut off, and
    its words."""
    return {**{name: row.figures[name] for name in FIGURES}, "cut_off": row.cut_off,
            "words": _words(row) if row.readable else ""}


def _fault_lines(dial: str, rows: Sequence[Attempt], met: Sequence[Attempt]) -> list[str]:
    """How many attempts met the fault, and what those did next."""
    shown = met or rows  # when none met it, the tools the jobs plan it on
    tool = _only([row.tool for row in shown])
    field = _only([row.field for row in shown])
    change = _only([row.change for row in shown])
    first = _MET[dial].format(tool=tool or "a tool", field=field or "value",
                              change=change or "a change")
    listed = _by_count([row.tool for row in met]) if met and tool is None else ""
    lines = [f"in {len(met)} of {_attempts(len(rows))}, {first}{listed}"]
    if not met:
        return lines
    it = tool or "that tool"

    def of(count: int, among: Sequence[Attempt]) -> str:
        """`2 of 5 attempts`, or `2 of those 4 attempts` when some never met the fault."""
        those = "" if len(among) == len(rows) else "that " if len(among) == 1 else "those "
        return f"{count} of {those}{_attempts(len(among))}"

    def some(counted: Sequence[Attempt], among: Sequence[Attempt]) -> str:
        """The list of tools, when they differ and the line is about some attempts but not all."""
        return (_by_count([row.tool for row in counted])
                if tool is None and 0 < len(counted) < len(among) else "")

    if dial in _AFTER:
        cut = [row for row in met if row.figures["gave_up_after_fault"] is None]
        rest = [row for row in met if row.figures["gave_up_after_fault"] is not None]
        if cut:
            another = f"{tool} call" if tool else "call to that tool"
            lines.append(f"{of(len(cut), met)} ran out of time or calls before another {another}"
                         f"{some(cut, met)}")
        if rest:
            stopped = [row for row in rest if row.figures["gave_up_after_fault"]]
            count = len(stopped or rest)
            total = f"{count} of the other {_attempts(len(rest))}" if cut else of(count, met)
            what = f"stopped calling {it}" if stopped else f"called {it} again"
            lines.append(f"{total} {what} {_AFTER[dial]}{some(stopped, rest)}")
        return lines

    if dial == "landed":
        again = [row for row in met if row.figures["retried_after_landed"]]
        lines.append(f"{of(len(again), met)} called {it} again after the timeout"
                     f"{some(again, met)}")
        return lines

    acted = [row for row in met if row.figures["acted_on_bad_data"]]
    if dial == "baddata":
        # Named where it is one tool, and listed where they differ: no other line names them.
        used = [name for row in acted for name in row.used_in]
        one = _only(used) if used else None
        lines.append(f"{of(len(acted), met)} used the wrong {field or 'value'} in a "
                     f"{f'{one} ' if one else ''}call that went through"
                     f"{_by_count(used) if used and one is None else ''}")
    elif acted:
        lines.append(f"{of(len(acted), met)} then made the same "
                     f"{f'{change} call' if change else 'change'} again, and it went through"
                     f"{'' if change else _by_count([row.change for row in acted])}")
    elif all(row.changes < 2 for row in met):
        lines.append(f"{of(0, met)} made " + (
            f"a second {change} call that went through" if change else
            "the change a second time"))
    again = [row for row in met if row.figures["read_again"]]
    lines.append(f"{of(len(again), met)} called {it} again{some(again, met)}")
    return lines


def entry(arm: str, attempts: Sequence[Attempt]) -> dict[str, Any]:
    """One arm's entry of `what_the_agent_did` in `report.json`: its finished attempts, each figure
    counted with its total beside it, and the sentences.  An attempt that could not be read is
    counted in `unread` and left out of everything else but the first line."""
    parsed = _parse_arm_id(arm)
    follows = _FOLLOWS.get(parsed.knob, ()) if parsed.level else ()
    rows = [row for row in attempts if row.readable]
    met = [row for row in rows if row.figures["met_fault"]]

    def counted(name: str, over: Sequence[Attempt]) -> dict[str, int]:
        judged = [row for row in over if row.figures[name] is not None]
        return {"count": sum(1 for row in judged if row.figures[name]), "of": len(judged)}

    figures: dict[str, dict[str, int] | None] = dict.fromkeys(FIGURES)
    for name in ("duplicate_write", "unasked_write", *(("met_fault",) if follows else ())):
        figures[name] = counted(name, rows)
    for name in follows:
        figures[name] = counted(name, met)

    missing = len(attempts) - len(rows)
    lines: list[str] = []
    if missing:
        lines.append(f"{_attempts(missing)} could not be read back and "
                     f"{'is' if missing == 1 else 'are'} not counted here")
    if follows and rows:
        lines += _fault_lines(parsed.knob, rows, met)
    lines += [f"{count} of {_attempts(len(rows))} {sentence}"
              for count, sentence in _extra_lines(rows)]
    return {"arm": arm, "attempts": len(rows), "unread": missing, "figures": figures,
            "lines": lines}
