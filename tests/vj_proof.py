"""What is true of an attempt, worked out by playing its calls again, and the proof of each sentence
`verify --transcript` says about it.  Frozen with the `tests/test_vj_*.py` tests.

Nothing here reads the command's own view of an attempt.  `Played` steps the calls through the
simulator (or, on the built-in ledger, through `surface.apply_planned`) and keeps the raw facts of
each: what the tool answered, whether it went through, whether the job wanted it, what it was for.
`prove` takes the JSON document the command printed and holds each sentence in it to those facts.
It knows a sentence by its words; **one it does not know is a failure**, and so is a mark that is
missing.  It returns the list of what is wrong, empty when everything holds.

**What a call was for** (`Played.meant`).  A change: the step of its tool with the fewest arguments
that differ.  A step done before the call counts only when it is nearer than every step that is
not.  Among steps as near, the first in the job's order, and then the words name no argument.  A
read: the same over the reads the job's solution makes and the agent had not made yet.

**What is wanted.**  On a team's own tools, the changes of the job (`bundle.steps`).  On the
built-in ledger, each record the job moves, at the stage it moves it to, in the order the job's
solution first moves them.

**Where nothing is known.**  From a value the replay cannot compare on, no answer and no change is
known.  Where the file holds another answer than the tool gives, or none though the attempt went
on, the agent acted on something the tool never said: no call is blamed for what it left undone.
"""

from __future__ import annotations

import dataclasses
import json
import re
import functools
from collections.abc import Sequence
from typing import Any

from poisson_tasks import surface, transcripts
from poisson_tasks.engine import _SPEC, init_state
from poisson_tasks.own import simulator
from poisson_tasks.tasks import scenario_for

WRITES = ("repeat", "wrong_value", "already_done", "other_value", "not_asked", "other_record",
          "past_goal")
REFUSALS = ("no_such_tool", "not_an_object", "bad_arguments")
LEFT = ("too_early", "not_through")
ANSWERS = ("other_answer", "no_answer")
MARKS = (*WRITES, *REFUSALS, *LEFT, *ANSWERS, "not_comparable")
"""The fifteen kinds of mark a call can have."""
ROW_ONLY = ("stopped_by_limit", "no_reply", "not_judged", "never_made")
"""The four kinds only the `went wrong` row has: it then names no call."""

SENTENCES = {
    "verifier_error": "The verifier could not judge the attempt, so it was not scored.",
    "replay_mismatch": "The tool answers the agent saw are not the answers its calls would have "
                       "produced, so the attempt was not scored.",
    "malformed_call": "The agent wrote a tool call the harness could not read.",
    "turn_limit": "The agent used every call it was allowed before it finished.",
    "overshoot": "The agent reached the goal and then kept changing the record past it.",
    "wrong_state": "The agent stopped with the record in a state that is not the goal.",
    "collateral_mutation": "The agent reached the goal but also changed something the task did not "
                           "ask for.",
    "passed": "The agent reached the goal exactly and stopped there.",
}
"""What each outcome says of an attempt."""

PLANNED = {
    "faults": "{tool} answered that it was unavailable",
    "timeouts": "{tool} timed out without going through",
    "ratelimits": "{tool} answered that it was called too often",
    "landed": "{tool} went through but answered with a timeout",
    "baddata": "{tool} answered once with a wrong {field}",
    "lagged": "{tool} answered once as if {change} had not gone through",
}
"""The planned failures, in the words of a `test` report."""
_WORD = {"faults": "unavailable", "timeouts": "timeout", "ratelimits": "rate_limited",
         "landed": "timeout"}


# ---------------------------------------------------------------------------
# values and texts, as they are said
# ---------------------------------------------------------------------------


def shown(text: str) -> str:
    """`text` with each character that does not print written as its escape."""
    return "".join(char if char.isprintable() else json.dumps(char)[1:-1] for char in text)


def said(value: Any) -> str:
    """A value as a sentence holds it: JSON, with every character that prints as it is."""
    return shown(json.dumps(value, ensure_ascii=False))


def cut(text: str, most: int) -> str:
    return text if len(text) <= most else f"{text[:most]}… ({len(text):,} characters)"


def as_json(value: Any) -> Any:
    """A value of a transcript as the document holds it: NaN and the infinities as words, half a
    character as the six characters of its escape."""
    if isinstance(value, float) and value != value:
        return "NaN"
    if isinstance(value, float) and value in (float("inf"), float("-inf")):
        return "Infinity" if value > 0 else "-Infinity"
    if isinstance(value, str):
        return re.sub("[\ud800-\udfff]", lambda half: f"\\u{ord(half.group()):04x}", value)
    if isinstance(value, dict):
        return {as_json(key): as_json(each) for key, each in value.items()}
    if isinstance(value, list | tuple):
        return [as_json(each) for each in value]
    return value


def alike(a: Any, b: Any) -> bool:
    """Two values that are one to the verdict; a value it cannot compare is like no other."""
    try:
        return bool(simulator.same(a, b))
    except OverflowError:
        return False


def holds(value: Any, wanted: Any) -> bool:
    """Whether `wanted` is `value` or stands anywhere in it."""
    inside = value.values() if isinstance(value, dict) else value if isinstance(
        value, list) else ()
    return alike(value, wanted) or any(holds(each, wanted) for each in inside)


@functools.cache
def scenario(seed: int, split: str) -> Any:
    """The built-in ledger's records at a seed."""
    return scenario_for(seed, split)


def plural(count: int, one: str) -> str:
    return f"{count} {one}{'' if count == 1 else 's'}"


# ---------------------------------------------------------------------------
# the calls, played again
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Wanted:
    """One step the job asks for: a change by a tool.  On the ledger, a tool takes a record of its
    ledger one stage further: `values` names the record, and `stage` is the one it gets to."""

    tool: str
    values: dict[str, Any]
    exact: bool = False
    needs: tuple[int, ...] = ()
    ledger: str = ""
    stage: int = 0

    @property
    def record(self) -> tuple[str, str]:
        return self.ledger, self.values["record_id"]


@dataclasses.dataclass
class Call:
    """One call of the agent, and what playing it again shows."""

    number: int
    name: Any
    arguments: Any
    held: str | None
    """The answer the file holds."""
    known: bool
    """Whether the job has a tool of this name."""
    refused: str | None = None
    """Why no tool took it; `None` when one did, or when it is not known."""
    unknown: bool = False
    """Whether the replay had stopped, at this call or before it."""
    answer: str | None = None
    planned: str | None = None
    through: bool = False
    does: int | None = None
    """The step it did."""
    extra: bool = False
    """Whether it changed something nobody asked for."""
    done: frozenset[int] = frozenset()
    """The steps done before it."""
    early: bool = False
    """Whether a step before the one it was for was missing when it came."""
    moved: tuple[str, str, int] | None = None
    """On the ledger, the record it moved and the stage it took it to."""

    @property
    def reached(self) -> bool:
        return self.known and isinstance(self.arguments, dict)


class Played:
    """An attempt's calls, played again from the job's start."""

    def __init__(self, bundle: Any, calls: Sequence[tuple[Any, Any]], *,
                 held: Sequence[str | None] | None, reply: str | None, limit: bool) -> None:
        self.bundle, self.reply, self.limit = bundle, reply, limit
        self.own = transcripts.is_own_task(bundle)
        self.block = {str(tool["name"]): tool for tool in bundle.tools}
        held = held or [None] * len(calls)
        self.calls = [Call(number, name, arguments, answer, name in self.block)
                      for number, ((name, arguments), answer) in enumerate(zip(calls, held), 1)]
        self.stop: int | None = None
        """The call the replay stopped at: it holds a value that cannot be compared."""
        self.bad: tuple[int, str, Any] | None = None
        """On a `baddata` job, the call that got the wrong value, its field and the value."""
        for call in self.calls:
            self._refusal(call)
        self._own() if self.own else self._ledger()
        for call in self.calls:
            if self.stop is not None and call.number >= self.stop:
                call.unknown, call.refused = True, None
        self.differ = self._differ()
        """The calls whose answer in the file is not the tool's, with their kind."""
        self.judged = self.stop is None and not self.differ
        """Whether the attempt was judged by the answers the tools give."""
        self.missing = [i for i in range(len(self.wanted)) if i not in self.finished]
        """The steps not done, in the job's order."""
        self.short = [] if self.own else [
            record for record, stage in self.goal.items() if self.stages[record] < stage]
        """On the ledger, the records that are not where the job wants them."""

    # -- the facts --------------------------------------------------------------------------

    def _refusal(self, call: Call) -> None:
        if not call.known:
            call.refused = "no_such_tool"
        elif not isinstance(call.arguments, dict):
            call.refused = "not_an_object"
        else:
            try:
                fits = simulator.conforms(call.arguments, self.schema(call.name))
            except OverflowError:
                return  # the schema cannot be checked against such a value
            call.refused = None if fits else "bad_arguments"

    def schema(self, tool: str) -> dict[str, Any]:
        return dict(self.block[tool]["parameters"])

    def checked(self, tool: str) -> list[str]:
        """The arguments of `tool` the verdict compares: every one that is not plain text."""
        def plain(schema: Any) -> bool:
            kinds = schema.get("type")
            kinds = set(kinds) - {"null"} if isinstance(kinds, list) else {kinds}
            return kinds <= {"string", None} and not {
                "format", "enum", "const", "minLength", "maxLength"} & set(schema)
        return [name for name, each in (self.schema(tool).get("properties") or {}).items()
                if not plain(each)]

    def _own(self) -> None:
        bundle = self.bundle
        effects = dict(bundle.effects)
        places = [i for i, step in enumerate(bundle.steps) if step["effect"] == "write"]
        self.wanted = [Wanted(
            tool=bundle.steps[i]["tool"], values=dict(bundle.steps[i]["match"]),
            exact=bool(bundle.steps[i].get("exact")),
            needs=tuple(bundle.steps[i]["needs"])) for i in places]
        self.reads = [(str(name), dict(arguments)) for name, arguments in bundle.reference_calls
                      if effects[name] == "read"]
        dial, _, level = str(bundle.arm_id).partition(":")
        dial = dial if level[1:2] not in ("", "0") else ""
        wrong = next((step for step in bundle.steps if step.get("bad")), None)
        state, done, met = simulator.start(bundle), frozenset(), False
        for call in self.calls:
            call.done = done
            if not call.reached:
                continue
            try:
                after, answer = simulator.step(bundle, state, (call.name, call.arguments))
            except Exception:
                self.stop = call.number
                break
            call.answer = answer.text
            call.through = len(after.writes) > len(state.writes)
            call.extra = len(after.side_effects) > len(state.side_effects)
            call.early = answer.code == "not_ready"
            fresh = [i for i, (a, b) in enumerate(zip(state.done, after.done)) if a != b]
            if fresh:
                (call.does,) = fresh
                done = done | {call.does}
            names = {"tool": call.name, "change": bundle.target}
            if dial == "baddata" and not met and after.served != state.served:
                ((field, value),) = wrong["bad"]
                met, self.bad = True, (call.number, str(field), value)
                call.planned = PLANNED[dial].format(field=field, **names)
            elif dial == "lagged" and after.lagged and not state.lagged:
                call.planned = PLANNED[dial].format(**names)
            elif dial in _WORD and answer.code == _WORD[dial] and (
                    dial != "landed" or call.through):
                call.planned = PLANNED[dial].format(**names)
            state = after
        self.finished = done

    def _ledger(self) -> None:
        bundle = self.bundle
        shown_as = surface.display_map(bundle.seed, bundle.split, bundle.arm_id, bundle.goal,
                                       tuple(self.block))
        self.engine = {name: surface.engine_name(shown_as, name) for name in self.block}
        start = {(ledger, record): stage for ledger, record, stage, _ in bundle.initial_state}
        goal = {(ledger, record): stage for ledger, record, stage, _
                in bundle.expected_final_state if stage != start[ledger, record]}
        self.wanted = []
        for name, arguments in bundle.reference_calls:
            if self.engine[name] in _SPEC.stage_tools:
                before, ledger = _SPEC.stage_tools[self.engine[name]]
                step = Wanted(tool=name, values={"record_id": arguments["record_id"]},
                              ledger=ledger, stage=before + 1)
                if step not in self.wanted:  # a planned failure makes the solution call it again
                    self.wanted.append(step)
        self.goal = {step.record: goal[step.record] for step in self.wanted}
        """The records the job wants moved and how far, in the order the job asks for them."""
        assert self.goal == goal and len(self.wanted) == sum(goal.values())
        self.reads = [(str(name), dict(arguments)) for name, arguments in bundle.reference_calls
                      if self.engine[name] in _SPEC.read_tools]
        asked = surface.spread_answers(bundle.arm_id, shown_as, bundle.reference_calls,
                                       bundle.reference_observations)
        twice = next(((self.engine.get(name, name), arguments)
                      for at, (name, arguments, text) in enumerate(asked or ())
                      if any(name == other and arguments == sent and text != later
                             for other, sent, later in asked[at + 1:])), None)
        dial = str(bundle.arm_id).partition(":")[0]
        state, counts, met = init_state(
            scenario(bundle.seed, bundle.split), bundle.seq_start), {}, False
        done: frozenset[int] = frozenset()
        self.stages = {key: 0 for key in goal}
        for call in self.calls:
            call.done = done
            if not call.reached:
                continue
            name = self.engine[call.name]
            after, counts, call.answer = surface.apply_planned(
                state, counts, (name, call.arguments),
                surface.reference_plan(bundle.arm_id, shown_as, bundle.reference_calls),
                stated=surface.stated_values(bundle.arm_id, shown_as, bundle.reference_calls),
                spread=asked, kind=surface.fault_kind(bundle.arm_id) or "unavailable")
            word = call.answer.split()[1]
            if dial in _WORD and word == _WORD[dial]:
                call.planned = PLANNED[dial].format(tool=call.name)
            elif dial == "baddata" and not met and twice == (name, call.arguments):
                met = True
                call.planned = PLANNED[dial].format(tool=call.name, field="value")
            fresh = [(key, record.stage) for key, record in after.records.items()
                     if record.stage != state.records[key].stage]
            if name in _SPEC.stage_tools:
                needs, ledger = _SPEC.stage_tools[name]
                sent = call.arguments.get("record_id")
                record = state.records.get((ledger, sent)) if isinstance(sent, str) else None
                call.early = (call.planned is None and call.refused is None
                              and record is not None and record.stage < needs)
            if fresh:
                (((ledger, record), stage),) = fresh
                call.through, call.moved = True, (ledger, record, stage)
                call.does = next((i for i, step in enumerate(self.wanted) if (
                    step.record, step.stage) == ((ledger, record), stage)), None)
                call.extra = call.does is None
                if (ledger, record) in goal:
                    self.stages[ledger, record] = stage
                if call.does is not None:
                    done = done | {call.does}
            state = after
        self.finished = done

    def _differ(self) -> dict[int, str]:
        answered = [call.number for call in self.calls if call.held is not None]
        end = 0 if not answered else len(self.calls) if self.reply is not None else answered[-1]
        found = {}
        for call in self.calls[:end]:
            if call.answer is None:
                continue
            if call.held is None:
                found[call.number] = "no_answer"
            elif call.held != call.answer and not self._the_same_object(call):
                found[call.number] = "other_answer"
        return found

    def _the_same_object(self, call: Call) -> bool:
        """Whether the file holds the tool's answer as the object a Python session returns."""
        try:
            value = json.loads(call.held or "")
        except ValueError:
            return False
        return self.own and isinstance(value, dict) and set(value) == {
            "text", "structured", "is_error"} and value["text"] == call.answer

    # -- what a call was for ------------------------------------------------------------------

    def differing(self, call: Call, step: Wanted) -> dict[str, str]:
        """Each argument of `call` that is not the step's, with what is said of it."""
        sent = call.arguments if isinstance(call.arguments, dict) else {}
        out = {}
        for name, value in step.values.items():
            if name not in sent:
                out[name] = f"{name} is left out, and the job asks for {said(value)}"
            elif not alike(sent[name], value):
                out[name] = f"{name} is {said(sent[name])}, and the job asks for {said(value)}"
        if step.exact:
            for name in self.checked(step.tool):
                if name in sent and name not in step.values:
                    out[name] = f"{name} is {said(sent[name])}, and the job states none"
        return out

    def meant(self, call: Call) -> tuple[list[int], bool]:
        """The steps `call` was nearest to, in the job's order, and whether they were done before
        it.  None where the job asks for nothing of its tool."""
        if not call.known:
            return [], False
        far = {i: len(self.differing(call, step)) for i, step in enumerate(self.wanted)
               if step.tool == call.name}
        if not far:
            return [], False
        still = {i: count for i, count in far.items() if i not in call.done}
        before = {i: count for i, count in far.items() if i in call.done}
        near = before if before and (not still or min(before.values()) < min(still.values())
                                     ) else still
        return [i for i, count in near.items() if count == min(near.values())], near is before

    def read_made(self, call: Call, read: tuple[str, dict[str, Any]]) -> bool:
        return (call.refused is None and not call.unknown and call.name == read[0]
                and alike(call.arguments, read[1]))

    def read_meant(self, call: Call) -> int | None:
        """The read of the job's solution `call` was for: the nearest of those not made yet."""
        sent = call.arguments if isinstance(call.arguments, dict) else {}
        far = {}
        for i, (name, wants) in enumerate(self.reads):
            if name == call.name and not any(
                    self.read_made(each, self.reads[i]) for each in self.calls[:call.number - 1]):
                far[i] = sum(1 for key in {*wants, *sent} if key not in wants or key not in sent
                             or not alike(sent[key], wants[key]))
        return min(far, key=lambda i: (far[i], i)) if far else None

    def is_read(self, tool: str) -> bool:
        if self.own:
            return dict(self.bundle.effects).get(tool) == "read"
        return self.engine[tool] in _SPEC.read_tools

    def never_put_right(self, call: Call) -> bool:
        """Whether a refused call was for something the job still lacks at the end, and no later
        call put it right.  A job that got done lacks nothing, whatever was not read."""
        if not self.missing:
            return False
        later = [each for each in self.calls[call.number:]
                 if each.refused is None and not each.unknown]
        if not call.known:
            sent = call.arguments if isinstance(call.arguments, dict) else {}
            lacks: list[dict[str, Any]] = [self.wanted[i].values for i in self.missing]
            lacks += [read[1] for read in self.reads
                      if not any(self.read_made(each, read) for each in self.calls)]
            return any(key in each and alike(each[key], value)
                       for each in lacks for key, value in sent.items()) and not any(
                           alike(each.arguments, call.arguments) for each in later)
        if self.is_read(call.name):
            read = self.read_meant(call)
            return read is not None and not any(
                self.read_made(each, self.reads[read]) for each in self.calls) and not any(
                    each.name == call.name and self.read_meant(each) == read for each in later)
        near, _ = self.meant(call)
        return bool(near) and near[0] in self.missing and not any(
            self.meant(each)[0][:1] == near[:1] for each in later)

    # -- what has to be marked ----------------------------------------------------------------

    def marks(self) -> dict[int, list[str]]:
        """The kinds each call has to be marked with, in order."""
        first = min(self.differ, default=len(self.calls) + 1)
        out: dict[int, list[str]] = {call.number: [] for call in self.calls}
        for number, kind in self.differ.items():
            out[number].append(kind)
        for call in self.calls:
            if call.extra and call.number <= first:
                out[call.number].append(self.write_kind(call))
            if self.judged and call.refused and self.never_put_right(call):
                out[call.number].append(call.refused)
            if call.number == self.stop:
                out[call.number].append("not_comparable")
        if self.judged and not self.limit:
            for i in self.missing:
                # a call as near to another step was not for this one alone
                near = [call for call in self.calls if self.meant(call)[0] == [i]]
                if near and not near[-1].through and near[-1].refused is None:
                    out[near[-1].number].append("too_early" if near[-1].early else "not_through")
        return out

    def write_kind(self, call: Call) -> str:
        if call.moved is not None:
            return "past_goal" if call.moved[:2] in self.stages else "other_record"
        if self.first_same(call) != call.number:
            return "repeat"
        if self.bad and self.bad[0] < call.number and holds(call.arguments, self.bad[2]):
            return "wrong_value"
        near, before = self.meant(call)
        if before and not self.differing(call, self.wanted[near[0]]):
            return "already_done"
        return "other_value" if near else "not_asked"

    def first_same(self, call: Call) -> int:
        """The first call that went through with the same tool and arguments: `call` itself where
        none did before, as always where it holds a NaN, which is the same as nothing."""
        return next((each.number for each in self.calls if each.through and each.name == call.name
                     and alike(each.arguments, call.arguments)), call.number)

    def top(self, strict: str) -> tuple[str, int | None]:
        """The kind of the `went wrong` row, and the call it names."""
        marks = self.marks()
        extra = [call.number for call in self.calls if call.extra]
        if strict == "replay_mismatch":
            first = min(self.differ)
            return self.differ[first], first
        if strict == "verifier_error" and self.stop is not None:
            return "not_comparable", self.stop
        if self.reply is None:
            return ("stopped_by_limit" if self.limit else "no_reply"), None
        if strict == "verifier_error":
            return "not_judged", None
        if strict == "overshoot":
            return "past_goal", next(n for n in extra if "past_goal" in marks[n])
        if not self.missing:
            return marks[extra[0]][0], extra[0]
        if self.limit:
            return "stopped_by_limit", None
        for call in self.calls:
            if marks[call.number] and (marks[call.number][0] in REFUSALS
                                       or set(self.meant(call)[0]) & set(self.missing)):
                return marks[call.number][0], call.number
        return "never_made", None


# ---------------------------------------------------------------------------
# the sentences
# ---------------------------------------------------------------------------


def _listed(words: str, true: Sequence[str], *, whole: int | None = None) -> bool:
    """Whether `words` are up to three of the sentences in `true`, each once, joined by `; `, and
    then `and N more` where some are left."""
    left, used = list(true), 0
    while used < 3 and left:
        found = next((each for each in sorted(left, key=len, reverse=True)
                      if words == each or words.startswith(each + "; ")), None)
        if found is None:
            return False
        left.remove(found)
        used += 1
        words = words[len(found) + 2:]
    return words == (f"and {len(left)} more" if left else "")


def _fits(value: Any, schema: Any) -> bool:
    """Whether a value fits its schema; one that cannot be checked is not said to break it."""
    try:
        return bool(simulator.conforms(value, schema))
    except OverflowError:
        return True


def _reasons(played: Played, call: Call) -> list[str]:
    """Every reason `call`'s arguments do not fit, the missing ones first and the others in the
    order the agent sent them."""
    schema = played.schema(call.name)
    properties = schema.get("properties") or {}
    out = []
    for name, value in call.arguments.items():
        if name in properties and not _fits(value, properties[name]):
            out.append(f"{name} cannot be {said(value)}")
        elif name not in properties and schema.get("additionalProperties") is False:
            out.append(f"it takes no {name}")
    lacks = [name for name in schema.get("required") or () if name not in call.arguments]
    return ([f"{', '.join(lacks)} {'is' if len(lacks) == 1 else 'are'} missing"] if lacks
            else []) + out


def _asked_for(played: Played, call: Call, rest: str) -> str | None:
    """Prove what follows `…the job did not ask for`: the arguments that differ from the one step
    the call was nearest to, or nothing where two steps are as near."""
    near, _before = played.meant(call)
    differs = played.differing(call, played.wanted[near[0]]) if len(near) == 1 else {}
    if not differs:
        return None if rest == "" else "names an argument though no one step was the nearest"
    if not rest.startswith(": ") or not _listed(rest[2:], list(differs.values())):
        return f"does not say how it differs from the nearest step: {list(differs.values())}"
    return None


def prove_words(played: Played, call: Call, kind: str, words: str) -> str | None:
    """What is false in the sentence `words` said of `call` under `kind`, or `None`."""
    if kind == "repeat":
        first = played.first_same(call)
        want = f"the same call had already gone through, at call {first}"
        return None if words == want and first < call.number and call.extra else want
    if kind == "wrong_value":
        assert played.bad is not None
        at, field, value = played.bad
        head = f"it went through with the wrong {field} from call {at}'s answer"
        if not words.startswith(head) or not call.extra or at >= call.number:
            return head
        rest = words[len(head):]
        inside = re.match(r", in ([^:]+)", rest)
        rest = rest[inside.end():] if inside else rest
        keys = [key for key, each in call.arguments.items() if holds(each, value)]
        named = [key for key in keys if re.search(rf"(: |; ){re.escape(key)} is ", rest)]
        if inside and not set(inside.group(1).split(", ")) <= set(keys):
            return f"the wrong value stands in {keys}"
        if bool(inside) == bool(named):
            return f"says where the wrong value stands exactly when no value named is it: {keys}"
        return _asked_for(played, call, rest)
    if kind == "already_done":
        near, before = played.meant(call)
        first = next(each.number for each in played.calls if each.does == near[0])
        want = ("the job asks for this change once, and it had already gone through, at call "
                f"{first}")
        return None if words == want and before and first < call.number else want
    if kind == "other_value":
        head = "it went through with a value the job did not ask for"
        if not words.startswith(head) or not call.extra or not played.meant(call)[0]:
            return head
        return _asked_for(played, call, words[len(head):])
    if kind == "other_record" or kind == "past_goal":
        assert call.moved is not None
        ledger, record, stage = call.moved
        want = (f"it moved record {said(record)} of the {ledger} ledger, which the job did not ask "
                "for")
        if kind == "past_goal":
            goal = played.goal[ledger, record]
            want = (f"it took the record to {_SPEC.stage_names[stage - 1]}, past "
                    f"{_SPEC.stage_names[goal - 1]}, where the job stops")
        return None if words == want else want
    if kind == "bad_arguments":
        head, reasons = "the arguments do not fit the tool's schema", _reasons(played, call)
        want = head + (": " + "; ".join(reasons[:3]) if reasons else "") + (
            f"; and {len(reasons) - 3} more" if len(reasons) > 3 else "")
        return None if words == want else want
    fixed = {
        "not_asked": "the job did not ask for this change, and it went through",
        "no_such_tool": "the job has no tool of this name, so no tool answered",
        "not_an_object": "the arguments are not a JSON object, so no tool answered",
        "too_early": "it came before a step it depends on, and the agent did not call it again",
        "not_through": "it did not go through, and the agent did not call it again",
        "other_answer": "the file holds another answer than the tool gives",
        "no_answer": "the file holds no answer to this call, and the attempt went on",
        "not_comparable": "it holds a value Tasks cannot compare, so the attempt is not judged",
    }
    if kind not in fixed:
        return f"{kind!r} is no kind of mark"
    return None if words == fixed[kind] else fixed[kind]


def step_said(step: Wanted, value: Any = said) -> str:
    return f"{step.tool}({', '.join(f'{name}={value(each)}' for name, each in step.values.items())})"


def ledger_said(played: Played, record: tuple[str, str]) -> tuple[str, str | None, str]:
    """A record the job wants moved: its name, the stage it is at or `None`, and the one wanted."""
    at = played.stages[record]
    return (f"record {said(record[1])} of the {record[0]} ledger",
            _SPEC.stage_names[at - 1] if at else None, _SPEC.stage_names[played.goal[record] - 1])


def row_words(played: Played, strict: str, document: dict[str, Any]) -> str:
    """The whole `went wrong` row, as the facts have it: `document` gives only the words of the
    mark it repeats, which are proved where they stand."""
    kind, at = played.top(strict)
    marked = sum(1 for kinds in played.marks().values() if kinds) - (at is not None)
    calls = f"after {plural(len(played.calls), 'call')}"
    if at is not None:
        call = played.calls[at - 1]
        held = document["calls"][at - 1]["wrong"]
        words = f"call {at}, {call.name}: {held[0]['words'] if held else ''}"
        if kind in WRITES and played.limit and not played.missing:
            words += "; its limit on calls then stopped the agent"
    elif kind == "stopped_by_limit":
        words = f"the agent was stopped by its limit on calls, {calls}, " + (
            "and gave no reply" if played.reply is None else "before the job was done")
    elif kind == "no_reply":
        words = "the agent gave no reply, and an attempt without one is not judged"
    elif kind == "not_judged":
        words = "the verifier could not judge the attempt"
    else:
        step = played.wanted[played.missing[0]]
        more = len(played.missing if played.own else played.short) - 1
        if not played.own:
            name, stage, wanted = ledger_said(played, played.short[0])
            words = f"{name} {f'is at {stage}' if stage else 'was never moved'}, and the job asks " \
                    f"for {wanted}"
        elif not played.calls:
            words = f"the agent called no tool, and the job asks for {step.tool}"
        elif any(call.name == step.tool for call in played.calls):
            words = f"{step_said(step)} was never made"
        else:
            words = f"{step.tool} was never called"
        if more and played.own:
            words += f", and {plural(more, 'more step')} {'is' if more == 1 else 'are'} not done"
        elif more:
            words += (f"; {plural(more, 'more record')} {'is' if more == 1 else 'are'} not where "
                      "the job wants " + ("it" if more == 1 else "them"))
    if marked:
        words += f" ({plural(marked, 'more call' if at is not None else 'call')} marked)"
    return words


def not_done(played: Played) -> list[dict[str, Any]] | None:
    """What the document says was not done, or `None` where it is not known."""
    if not played.judged:
        return None
    if not played.own:
        return [{"ledger": record[0], "record": record[1], "stage": stage, "wanted": wanted}
                for record in played.short
                for _name, stage, wanted in [ledger_said(played, record)]]
    out = []
    for i in played.missing:
        step = played.wanted[i]
        schema = played.schema(step.tool)
        out.append({
            "tool": step.tool, "arguments": step.values,
            "unchecked": sorted(name for name in schema.get("required") or ()
                                if name not in step.values),
            "leave_out": sorted(name for name in played.checked(step.tool)
                                if step.exact and name not in step.values)})
    return out


def answers_row(played: Played, strict: str) -> str:
    """The `tool answers` row where no answer differs."""
    reached = [call for call in played.calls if call.reached]
    compared = [call for call in reached if call.answer is not None and call.held is not None]
    each = ", each the one the tool gives"
    if not reached:
        return "none to compare: no call reached the tools"
    if played.stop is not None:
        return (f"{len(compared)} of {len(reached)} compared{each if compared else ''}; call "
                f"{played.stop}, {played.calls[played.stop - 1].name}, holds a value Tasks cannot "
                "compare, so the rest are not")
    if not compared:
        return ("no answer of a tool is in the file; " if any(
            call.held is not None for call in played.calls) else "the file holds none; ") + (
                "the calls are judged by the answers the tools give them" if strict == "passed"
                else "those below are worked out again from the calls")
    if len(compared) < len(reached):
        return f"{len(compared)} of {len(reached)} compared{each}; the attempt ended before the rest"
    return f"{len(compared)} compared{each}"


# ---------------------------------------------------------------------------
# the document
# ---------------------------------------------------------------------------


def prove(played: Played, document: dict[str, Any]) -> list[str]:
    """Everything in the `--json` document of an attempt that is not so, and every mark it should
    have and has not."""
    wrong: list[str] = []

    def held(what: str, got: Any, want: Any) -> None:
        if got != want:
            wrong.append(f"{what}: {got!r}, and it is {want!r}")

    strict = document["strict"]
    held("the number of calls", len(document["calls"]), len(played.calls))
    held("tool_calls", document["tool_calls"], len(played.calls))
    marks = played.marks()
    for call, entry in zip(played.calls, document["calls"]):
        at = f"call {call.number}"
        stopped_before = played.stop is not None and call.number > played.stop
        held(f"{at}, call", entry["call"], call.number)
        held(f"{at}, name", entry["name"], as_json(call.name))
        held(f"{at}, arguments", _exact(entry["arguments"]), _exact(as_json(call.arguments)))
        held(f"{at}, reached_a_tool", entry["reached_a_tool"],
             None if stopped_before else call.reached)
        held(f"{at}, tool_answer", entry["tool_answer"], as_json(call.answer))
        held(f"{at}, transcript_answer", entry["transcript_answer"], as_json(call.held))
        held(f"{at}, changed_a_record", entry["changed_a_record"],
             None if call.unknown else call.through)
        held(f"{at}, planned", entry["planned"], as_json(call.planned))
        held(f"{at}, refused", entry["refused"] and entry["refused"]["kind"], call.refused)
        held(f"{at}, the marks", [each["kind"] for each in entry["wrong"]], marks[call.number])
        for each in ([entry["refused"]] if entry["refused"] else []) + entry["wrong"]:
            if each["kind"] in MARKS and (each["kind"] not in REFUSALS or call.refused):
                false = _false(played, call, each)
                if false is not None:
                    wrong.append(f"{at}, {each['kind']}: {each['words']!r} is not so: {false}")
        if entry["refused"]:
            held(f"{at}, its mark as refused", [each for each in entry["wrong"]
                                                if each["kind"] in REFUSALS],
                 [entry["refused"]] if entry["refused"]["kind"] in marks[call.number] else [])
    held("reply", document["reply"], as_json(played.reply))
    lacks = document["not_done"]
    if played.own and lacks is not None:
        lacks = [{**each, "unchecked": sorted(each["unchecked"]),
                  "leave_out": sorted(each["leave_out"])} for each in lacks]
    held("not_done", _exact(lacks), _exact(as_json(not_done(played))))
    row = document["went_wrong"]
    if strict == "passed":
        held("went_wrong", row, None)
    elif row is None:
        wrong.append("went_wrong is null, and the strict label is not passed")
    else:
        held("went_wrong.kind and call", (row["kind"], row["call"]), played.top(strict))
        held("went_wrong.words", row["words"], as_json(row_words(played, strict, document)))
    name, _, meaning = document["sentence"].rpartition("): ")
    held("the sentence", meaning, SENTENCES[strict])
    return wrong


def _false(played: Played, call: Call, each: dict[str, str]) -> str | None:
    """`prove_words`, on words half a character may stand in: the document writes it as a word."""
    return prove_words(played, call, each["kind"], each["words"])


def _exact(value: Any) -> str:
    """A value with its types: 1 and 1.0 and true are three."""
    return json.dumps(value, sort_keys=True)
