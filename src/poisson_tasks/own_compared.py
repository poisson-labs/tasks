"""Which arguments of your own tools a task's verdict does not compare, and the words for them.

A tool file often gives an id as a plain string.  The request then states the value the task wants,
and the verdict cannot hold the call to it, because nothing in the file says that the value is
anything but words.  An attempt that pays another invoice passes.  This module says which arguments
those are, and every command that shows a plan, a task or a result on your own tools prints what it
says: `init`, `doctor`, `generate`, `run`, `test` and `verify`.  `card` names those of the tasks in
a run's folder.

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

**A tool no task asks for** (`never_asked`) is the same fault a step earlier: a task asks for a
change only where a value of it can be stated and compared, so one whose arguments are all plain
text, or that requires a value no one can make up, is in no task, and a pass says nothing of it.
The generator is asked which those are, and whether the advice makes it ask for one.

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

__all__ = ["MOST_READ", "NAMED", "NO_ARGUMENT", "NO_VALUE", "PLAIN", "Unasked", "Uncompared",
           "dial_sentence", "find", "find_in_plan", "never_asked", "read_of_each", "uncompared"]

PLAIN = "plain text"
NO_VALUE = "no value fits"
NO_ARGUMENT = "no argument"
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
_OTHER_LEVELS = (". It can also change which levels of arguments the set reaches: run init again "
                 "to choose them")
"""Said after it where a task is on that dial, whose levels are how many compared values a call
carries."""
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
    order; `tools` is the file's order of the tools, `first` how many tasks of each level were
    read, where that is not every one, and `levels` whether one of them is on the `arguments` dial.
    """

    arguments: tuple[_Argument, ...]
    tools: tuple[str, ...]
    first: int | None = None
    levels: bool = False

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
        new_tasks = _NEW_TASKS + (_OTHER_LEVELS if self.levels else "")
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
                          f"{place}, and it is compared. {new_tasks}")
            out.append(("not compared", words))
        if never:
            words = (f"{self.names(NO_VALUE, rest)}. Tasks can make up no value that fits, so no "
                     "request states one, and the value an attempt gives there is not compared")
            if all(one.change == _INSTEAD for one in never):
                one_is = "it is" if len(never) == 1 else "each is"
                words += (f". Without its pattern and with {_NEVER_EMPTY} in {where}, {one_is} "
                          f"stated and compared{'' if plain else f'. {new_tasks}'}")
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
    levels = False
    for bundle in bundles:
        levels = levels or str(bundle.arm_id).startswith("arguments:")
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
    ), tuple(tools), levels=levels)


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


def _from_held(held: Iterable[Mapping[str, Any]]) -> Uncompared:
    """`Uncompared` again from the list a document holds (`Uncompared.held`), for its `names`.  The
    list does not say what would make each compared, so there is no advice in it."""
    arguments = tuple(_Argument(str(one["tool"]), str(one["argument"]), str(one["why"]), None)
                      for one in held)
    return Uncompared(arguments, tuple(dict.fromkeys(one.tool for one in arguments)))


def uncompared(bundles: Iterable[Any], toolset: Any = None) -> list[dict[str, str]]:
    """`find`, as the JSON documents hold it: `tool`, `argument` and `why`."""
    return find(bundles, toolset).held()


# ---------------------------------------------------------------------------
# a tool that no task asks for
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class _Tool:
    name: str
    why: str
    arguments: tuple[str, ...]
    """The arguments that are the reason: all it has, or the required ones no value fits."""
    change: str | None
    """What makes a task ask for it: `"minLength": 1` on one of `arguments`, beside what its
    schema says or in place of the pattern of each; `None` where neither does."""


@dataclasses.dataclass(frozen=True)
class Unasked:
    """The tools of a set that change something, or may, and that no task on it asks for, in the
    file's order."""

    tools: tuple[_Tool, ...]

    def __len__(self) -> int:
        return len(self.tools)

    def key(self) -> dict[str, Any]:
        """The documents' `never_asked`, and no key at all where there is nothing to name."""
        return {"never_asked": [
            {"tool": one.name, "why": one.why, "arguments": list(one.arguments)}
            for one in self.tools]} if self.tools else {}

    def rows(self, where: str = "your tool file", rest: str = "") -> list[tuple[str, str]]:
        """What a command prints, a `never asked` line for each reason.  `where` and `rest` are
        `Uncompared.rows`'s."""
        out: list[tuple[str, str]] = []
        advised = False
        for why in (PLAIN, NO_VALUE, NO_ARGUMENT):
            mine = [one for one in self.tools if one.why == why]
            if not mine:
                continue
            it, these = ("it" if len(mine) == 1 else "them",
                         "this" if sum(len(one.arguments) for one in mine) == 1 else "these")
            reason = {
                PLAIN: f"The tool file gives {these} as plain text, with nothing to compare",
                NO_VALUE: "Tasks can make up no value that fits",
                NO_ARGUMENT: f"{'It takes' if len(mine) == 1 else 'They take'} no argument",
            }[why]
            names = " · ".join(one.name + (f": {', '.join(one.arguments[:NAMED])}"
                                           if one.arguments else "") for one in mine[:NAMED])
            if len(mine) > NAMED:
                names += f", and {len(mine) - NAMED} more{rest}"
            words = f"{names}. {reason}, so no task asks for {it} and a pass says nothing of {it}"
            changes = {one.change for one in mine}
            if None not in changes:
                place = "" if _INSTEAD not in changes else (
                    " in place of its pattern" if len(changes) == 1 else
                    " in place of a pattern where it has one")
                words += (f". An id is never empty: say so with {_NEVER_EMPTY} on it in {where}"
                          f"{place and ',' + place}, and tasks ask for {it}"
                          f"{'' if advised else f'. {_NEW_TASKS}'}")
                advised = True
            out.append(("never asked", words))
        return out


def _with(tool: Any, schemas: Mapping[str, Any]) -> Any:
    """The tool with some of its arguments' schemas replaced."""
    return dataclasses.replace(tool, input_schema={
        **tool.input_schema, "properties": {**_properties(tool.input_schema), **schemas}})


def _asked_for(toolset: Any, tool: Any, change: str, names: Sequence[str]) -> bool:
    """Whether a task would ask for the tool with `"minLength": 1` on these arguments."""
    schemas = {}
    for name in names:
        held = _properties(tool.input_schema)[name]
        said = dict(held) if isinstance(held, dict) else {}
        if change == _INSTEAD:
            said.pop("pattern", None)
        schemas[name] = {**said, "minLength": 1}
    return bool(generator._targets(dataclasses.replace(toolset, tools=(_with(tool, schemas),))))


def _along_the_flows(toolset: Any, flows: Sequence[Any]) -> set[str]:
    """The tools a task calls on the way along your flows: on `depth`, as many of the end of the
    longest chain as its deepest level has calls, and on `shape` the whole of a chain; on a dial the
    set does not reach, none."""
    out: set[str] = set()
    for dial, keyed_first in (("depth", False), ("shape", True)):
        levels = generator.knob_levels(toolset, dial, flows=flows)
        if levels:
            chain = generator._longest_chain(toolset, flows, keyed_first=keyed_first)
            tools = generator._chain_tools(toolset, chain)
            out |= {tool.name for tool in (tools[-max(levels):] if dial == "depth" else tools)}
    return out


def never_asked(toolset: Any, flows: Sequence[Any] = ()) -> Unasked:
    """The tools of the set that a task cannot ask for.  One a task calls on the way along your
    flows is asked for there, whatever its arguments are."""
    asked = {tool.name for tool in generator._targets(toolset)} | _along_the_flows(toolset, flows)
    out = []
    for tool in toolset.tools:
        if tool.effect == "read" or tool.name in asked:
            continue
        properties = _properties(tool.input_schema)
        required = generator._required(tool)
        never = tuple(name for name in dict.fromkeys((*required, *properties))
                      if (name in required or not is_free_text(properties[name]))
                      and not (name in properties and generator._drawable(properties[name])))
        if not never and not any(generator._drawable(schema) for schema in properties.values()):
            never = tuple(properties)
        if never:
            change = (_INSTEAD if all(name in properties for name in never)
                      and _asked_for(toolset, tool, _INSTEAD, never) else None)
            out.append(_Tool(tool.name, NO_VALUE, never, change))
        elif properties:
            change = next((how for how in (_BESIDE, _INSTEAD) for name in properties
                           if _asked_for(toolset, tool, how, (name,))), None)
            out.append(_Tool(tool.name, PLAIN, tuple(properties), change))
        else:
            out.append(_Tool(tool.name, NO_ARGUMENT, (), None))
    return Unasked(tuple(out))


# ---------------------------------------------------------------------------
# a dial that is not offered because a read's argument is plain text
# ---------------------------------------------------------------------------


def _never_empty(tool: Any, name: str) -> Any:
    """The tool with `"minLength": 1` on one argument."""
    said = _properties(tool.input_schema)[name]
    return _with(tool, {name: {**(said if isinstance(said, dict) else {}), "minLength": 1}})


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
