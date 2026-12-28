"""Which arguments of your own tools a task's verdict does not compare, and the words for them.

A tool file often gives an id as a plain string.  The request then states the value the task wants,
and the verdict cannot hold the call to it, because nothing in the file says that the value is
anything but words.  An attempt that pays another invoice passes.  This module says which arguments
those are, and every command that shows a plan, a task or a result on your own tools prints what it
says: `init`, `doctor`, `generate`, `run`, `test` and `verify`.

**One rule.**  What is compared is asked of the judge and never worked out a second time.  For each
step a task needs, the call the task asks for is put to the simulator's own comparison
(`own.simulator._matches`) with one argument replaced by a value equal to no other.  Where the
simulator still takes the call as that step, no value of that argument is compared.  The steps a
task needs are its changes and what each waits for.  Of a read, only the arguments the task gives it
are asked about; of a change, all that its schema has, since your agent may send any of them.

**Two reasons** (`why`): `PLAIN`, the schema says no more than that it is text, or says nothing;
and `NO_VALUE`, no value can be made up that fits the schema, as with most patterns, so no request
ever states one.

**What makes it compared** is the smallest true thing to say of an id: that it is never empty,
`"minLength": 1`.  A longer length, or a format, would be a promise the tool may not make.  Beside
some patterns no value can then be made up, and there it takes the pattern's place.  Each piece of
advice is tried on the schema before it is printed (`_change`), by the rule the generator uses.

An id cannot be told from a note: both are a plain string, and a name is only a hint.  So every one
is named, required ones first, and at most `NAMED` of them; the JSON documents hold them all.

Nothing here is read by the generator, the simulator or the verdict, and it moves no task.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Iterator, Mapping, Sequence
from typing import Any

from poisson_tasks.own import generator, simulator
from poisson_tasks.own._schema import is_free_text

__all__ = ["MOST_READ", "NAMED", "NO_VALUE", "PLAIN", "Uncompared", "dial_sentence", "find",
           "find_in_plan", "read_of_each", "uncompared"]

PLAIN = "plain text"
NO_VALUE = "no value fits"
NAMED = 6
"""How many arguments a printed row names; the rest are counted."""
MOST_READ = 1000
"""How many of a plan's tasks `init` and `doctor` read, which make none otherwise: a settings file
may name a million seeds."""

_NEVER_EMPTY = '"minLength": 1'
_BESIDE = "beside"
_INSTEAD = "instead"
_SET_HAS_NONE = "This set has none."
_NEW_TASKS = "That makes new tasks, and earlier runs no longer compare with them"
_ANOTHER_VALUE = object()
"""A value the simulator finds equal to no other."""


@dataclasses.dataclass(frozen=True)
class _Argument:
    tool: str
    name: str
    why: str
    change: str | None
    """What would make it compared: `"minLength": 1` beside what its schema says, or instead of its
    pattern; `None` where neither does."""


@dataclasses.dataclass(frozen=True)
class Uncompared:
    """The arguments no verdict on some tasks compares, required ones first and then in the file's
    order; `tools` is the file's order of the tools, and `first` how many tasks of each level were
    read, where that is not every one."""

    arguments: tuple[_Argument, ...]
    tools: tuple[str, ...]
    first: int | None = None

    def __len__(self) -> int:
        return len(self.arguments)

    def held(self) -> list[dict[str, str]]:
        """The list as the JSON documents hold it."""
        return [{"tool": one.tool, "argument": one.name, "why": one.why}
                for one in self.arguments]

    def key(self) -> dict[str, Any]:
        """The documents' `not_compared`, and no key at all where there is nothing to name."""
        return {"not_compared": self.held()} if self.arguments else {}

    def count_words(self) -> str:
        """`, with 4 arguments not compared`, or nothing."""
        many = len(self.arguments)
        return f", with {many} argument{'' if many == 1 else 's'} not compared" if many else ""

    def names(self, why: str | None = None, rest: str = "") -> str:
        """`send_payout: invoice_id, memo · add_audit_note: note`: the first `NAMED` (of one
        reason, when it is given), by tool, and how many more there are, `rest` saying where."""
        asked = [one for one in self.arguments if why is None or one.why == why]
        shown = asked[:NAMED]
        by_tool = [(tool, [one.name for one in shown if one.tool == tool]) for tool in self.tools]
        words = " · ".join(f"{tool}: {', '.join(names)}" for tool, names in by_tool if names)
        more = len(asked) - len(shown)
        return f"{words}, and {more} more{rest}" if more else words

    def rows(self, where: str = "your tool file", rest: str = "") -> list[tuple[str, str]]:
        """What a command prints, each a label and its line: `not compared` for plain text and
        `not stated` for what no value can be made up for.  `where` is the tool file's name, and
        `rest` says where the ones past `NAMED` are listed."""
        plain = [one for one in self.arguments if one.why == PLAIN]
        never = [one for one in self.arguments if one.why == NO_VALUE]
        out = []
        if plain:
            these = "this" if len(plain) == 1 else "these"
            words = (f"{self.names(PLAIN, rest)}. The tool file gives {these} as plain text, so a "
                     "wrong value there still passes")
            changes = {one.change for one in plain}
            if None not in changes:
                place = ("" if _INSTEAD not in changes else ", in place of its pattern"
                         if len(plain) == 1 else ", in place of a pattern where it has one")
                words += (f". An id is never empty: say so with {_NEVER_EMPTY} on it in {where}"
                          f"{place}, and it is compared. {_NEW_TASKS}")
            out.append(("not compared", words))
        if never:
            words = (f"{self.names(NO_VALUE, rest)}. Tasks can make up no value that fits, so no "
                     "request states one, and any value your agent sends there passes")
            if all(one.change == _INSTEAD for one in never):
                one_is = "it is" if len(never) == 1 else "each is"
                words += (f". Without its pattern and with {_NEVER_EMPTY} in {where}, {one_is} "
                          f"stated and compared{'' if plain else f'. {_NEW_TASKS}'}")
            out.append(("not stated", words))
        if out and self.first is not None:
            label, words = out[-1]
            many = "task" if self.first == 1 else f"{self.first} tasks"
            out[-1] = (label, f"{words}. Read from the first {many} of each level; generate reads "
                              "every one")
        return out


# ---------------------------------------------------------------------------
# asking the judge
# ---------------------------------------------------------------------------


def _properties(parameters: Any) -> dict[str, Any]:
    found = parameters.get("properties") if isinstance(parameters, dict) else None
    return dict(found) if isinstance(found, dict) else {}


def _needed(steps: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The steps a task cannot pass without, in order: each change, and what it waits for."""
    held = {at for at, step in enumerate(steps) if step["effect"] == "write"}
    waiting = list(held)
    while waiting:
        for need in steps[waiting.pop()]["needs"]:
            if need not in held:
                held.add(need)
                waiting.append(need)
    return [steps[at] for at in sorted(held)]


def _of_task(bundle: Any) -> Iterator[tuple[str, str, Any]]:
    """Each argument one task's verdict does not compare, with its schema, under the name the task
    shows the tool by."""
    schemas = {str(tool["name"]): _properties(tool["parameters"]) for tool in bundle.tools}
    given: dict[str, dict[str, Any]] = {}
    for tool, arguments in bundle.reference_calls:
        given.setdefault(str(tool), {}).update(arguments)
    for step in _needed(bundle.steps):
        tool = str(step["tool"])
        call = {**given.get(tool, {}), **step["match"]}
        checkable = [name for name, schema in schemas[tool].items()
                     if not simulator._free_text(schema)]
        for name, schema in schemas[tool].items():
            if step["effect"] == "read" and name not in call:
                continue
            if simulator._matches(step, tool, {**call, name: _ANOTHER_VALUE}, checkable):
                yield tool, name, schema


def _can_be_compared(schema: Any) -> bool:
    return not is_free_text(schema) and generator._drawable(schema)


def _change(schema: Any) -> str | None:
    """What would make an argument of this schema compared (`_Argument.change`)."""
    said = dict(schema) if isinstance(schema, dict) else {}
    if _can_be_compared({**said, "minLength": 1}):
        return _BESIDE
    said.pop("pattern", None)
    return _INSTEAD if _can_be_compared({**said, "minLength": 1}) else None


def find(bundles: Iterable[Any], toolset: Any = None) -> Uncompared:
    """The arguments no verdict on these tasks compares, each once, under the tool's own name.
    `toolset` gives the file's order; without it, the order is the one the tasks show the tools
    in."""
    schemas: dict[tuple[str, str], Any] = {}
    shown: dict[str, tuple[dict[str, Any], list[str]]] = {}
    for bundle in bundles:
        own = {str(bundle.target): str(bundle.target_tool)}
        for tool in bundle.tools:
            name, parameters = str(tool["name"]), tool["parameters"]
            shown.setdefault(own.get(name, name), (
                _properties(parameters), list(parameters.get("required") or ())))
        for tool_name, name, schema in _of_task(bundle):
            schemas.setdefault((own.get(tool_name, tool_name), name), schema)
    tools = [str(tool.name) for tool in toolset.tools] if toolset is not None else list(shown)

    def place(key: tuple[str, str]) -> tuple[bool, int, int]:
        properties, required = shown[key[0]]
        return key[1] not in required, tools.index(key[0]), list(properties).index(key[1])

    return Uncompared(tuple(
        _Argument(tool, name, PLAIN if generator._drawable(schema) else NO_VALUE, _change(schema))
        for (tool, name), schema in sorted(schemas.items(), key=lambda held: place(held[0]))
    ), tuple(tools))


def read_of_each(plan: Any) -> int | None:
    """How many tasks of each level `init` and `doctor` read of a plan with more than `MOST_READ`
    tasks; `None` where they read every one."""
    if len(plan.arms) * len(plan.seeds) <= MOST_READ:
        return None
    return max(1, MOST_READ // len(plan.arms))


def find_in_plan(plan: Any, first: int | None = None) -> Uncompared:
    """The same for the tasks of a plan on your own tools, every one or the `first` of each level;
    nothing for a plan on the built-in ones, whose every value is compared.  A `ValueError` is the
    generator's refusal of an arm."""
    from poisson_tasks.config import plan_toolset
    from poisson_tasks.runs import own_bundles

    if plan.own is None:
        return Uncompared((), ())
    seeds = plan.seeds if first is None else plan.seeds[:first]
    found = find((bundle for spec in plan.arms for bundle in own_bundles(plan, spec, seeds)),
                 plan_toolset(plan))
    return dataclasses.replace(found, first=first)


def uncompared(bundles: Iterable[Any], toolset: Any = None) -> list[dict[str, str]]:
    """`find`, as the JSON documents hold it: `tool`, `argument` and `why`."""
    return find(bundles, toolset).held()


# ---------------------------------------------------------------------------
# a dial that is not offered because a read's argument is plain text
# ---------------------------------------------------------------------------


def _never_empty(tool: Any, name: str) -> Any:
    """The tool with `"minLength": 1` on one argument."""
    properties = _properties(tool.input_schema)
    said = properties[name] if isinstance(properties[name], dict) else {}
    return dataclasses.replace(tool, input_schema={
        **tool.input_schema, "properties": {**properties, name: {**said, "minLength": 1}}})


def dial_sentence(toolset: Any, dial: str, sentence: str) -> str:
    """The generator's sentence on what a dial needs, with its ending, that the set has none, put
    right where the set has a read that would do and that is passed over only because an argument of
    it is plain text.  The generator is asked: the ending changes where the dial is offered on that
    read, with the one argument never empty, and the set's changes.  Any other sentence is given
    back as it is."""
    if not sentence.endswith(_SET_HAS_NONE):
        return sentence
    changes = [tool for tool in toolset.tools if tool.effect != "read"]
    for read in toolset.tools:
        if read.effect != "read":
            continue
        for name, schema in _properties(read.input_schema).items():
            if is_free_text(schema) and generator.knob_levels(
                    dataclasses.replace(toolset, tools=(_never_empty(read, name), *changes)), dial):
                return (f"{sentence.removesuffix(_SET_HAS_NONE)}This set's {read.name} takes "
                        f"{name} as plain text, which is not compared, so it does not count: with "
                        f"{_NEVER_EMPTY} on it, {dial} is offered.")
    return sentence
