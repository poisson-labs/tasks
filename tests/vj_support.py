"""Shared ground for the `tests/test_vj_*.py` tests: what `verify --transcript` says of an attempt,
call by call.  Frozen with them.

**The jobs** are made by the package's own generators at fixed seeds, from three tool files: the
payments set of the first page (`payments`), the packaged order tools of `ty_support` (`acme`), and
an order desk (`desk`, `tests/fixtures/vj/order-desk.json`) whose changes take an optional choice,
an optional plain text and a number, so a request can state some and leave others out.  The rest
are the built-in ledger's.

**The attempts** (`Attempt`) come from three places:

- `kept(name)`: `tests/fixtures/vj/kept.jsonl.gz`, 59 attempts written down, eight of them recorded runs
  of models as rows of a verifiers `traces.jsonl` (`needs_verifiers`);
- `named()`: attempts written out here, each for one rule that was once wrong;
- `drawn(pool, at)`: a fixed-seed set, the solution of a job with a few things done to it.

**The commands** are run in this process through `fd5_support.invoke`: `show` gives the text and
the `--json` document of one attempt, and `faults` proves both (`vj_proof`, `vj_screen`).
"""

from __future__ import annotations

import dataclasses
import functools
import gzip
import json
import random
import string
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from poisson_tasks import surface, transcripts
from poisson_tasks.engine import _SPEC, init_state
from poisson_tasks.own import simulator
from tests import pb_support as pb
from tests import ty_support as ty
from tests import vj_proof, vj_screen
from tests.fd5_support import Ran, invoke, strict_json
from tests.o2_support import generator

PROG = "poisson-tasks"
FIXTURES = Path(__file__).with_name("fixtures") / "vj"
FORMS = {"openai": "OpenAI chat messages", "traces": "a verifiers traces.jsonl row",
         "turns": "this tool's own turns", "transcript": "this tool's own turns, in an object"}
HUGE = 10 ** 400
"""A whole number too large for the verdict to compare."""

Call = tuple[str, Any]


# ---------------------------------------------------------------------------
# the jobs
# ---------------------------------------------------------------------------


@functools.cache
def _tools(which: str) -> tuple[Any, tuple[Any, ...]]:
    """A tool set and its flows."""
    from poisson_tasks import own

    if which == "acme":
        return ty.toolset(), ty.flows()
    if which == "payments":
        made = own.read_tools((pb.SET / "tools.json").read_bytes(), name=pb.NAME).toolset
        return own.apply_effects(made), (generator().Flow(*pb.LINK),)
    made = own.read_tools((FIXTURES / "order-desk.json").read_bytes(), name="order-desk").toolset
    return own.apply_effects(made, read=("get_order", "list_shipments"),
                             write=("refund_order", "hold_order", "close_order")), ()


@functools.cache
def job(which: str, arm: str, seed: int, strictness: str = "strict") -> Any:
    """One job: `which` is `acme`, `payments`, `desk` or `ledger`."""
    from poisson_tasks import arms, tasks

    if which == "ledger":
        return tasks.generate(arms.arm_from_id(arm, strictness=strictness), seed)
    toolset, flows = _tools(which)
    spec = arms.arm_from_id(arm, strictness=strictness,
                            generator_version=generator().GENERATOR_VERSION)
    return generator().generate(toolset, spec, seed, flows=flows)


@functools.cache
def line_of(which: str, arm: str, seed: int, strictness: str) -> str:
    return task_line(job(which, arm, seed, strictness))


def task_line(bundle: Any) -> str:
    """The job as one line of a tasks file."""
    from poisson_tasks import task_lines

    made = task_lines._own_data_from_bundle if transcripts.is_own_task(
        bundle) else task_lines._data_from_bundle
    return str(made(bundle).model_dump_json())


# ---------------------------------------------------------------------------
# an attempt
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True, eq=False)
class Attempt:
    """One attempt at a job: the agent's calls, its reply, what the file holds of the tools'
    answers, and the file."""

    name: str
    bundle: Any
    calls: tuple[Call, ...]
    reply: str | None
    form: str
    limit: bool
    """Whether it was stopped by its limit on calls."""
    held: tuple[str | None, ...] | None
    document: str
    line: str
    flag: bool = False
    """Whether the limit is said by `--hit-turn-limit` and not by the file."""

    @property
    def played(self) -> vj_proof.Played:
        return vj_proof.Played(self.bundle, self.calls, held=self.held, reply=self.reply,
                               limit=self.limit)

    @property
    def earlier(self) -> int:
        """The calls the job's own prompt opens with."""
        prompt = self.bundle.prompt
        return 0 if isinstance(prompt, str) else sum(
            len(message.get("tool_calls") or ()) for message in prompt)

    def __repr__(self) -> str:
        return f"<{self.name}>"


def true_answers(bundle: Any, calls: Sequence[Call]) -> list[str | None]:
    """What the tools answer to each call; `None` where no tool is reached or none is known."""
    return [call.answer for call in vj_proof.Played(
        bundle, calls, held=None, reply="", limit=False).calls]


def turns(name: str, bundle: Any, calls: Sequence[Call], reply: str | None = "Done.",
          limit: bool = False, *, form: str = "transcript", line: str | None = None) -> Attempt:
    """An attempt as this tool's own turns, which hold no answer."""
    rows: list[dict[str, Any]] = [
        {"content": "", "calls": [[tool, arguments]], "finish_reason": "tool_calls"}
        for tool, arguments in calls]
    if reply is not None:
        rows.append({"content": reply, "calls": [], "finish_reason": "stop"})
    document: Any = rows if form == "turns" else {
        "schema": ty.SCHEMA, "turns": rows, "turn_limit_hit": limit}
    return Attempt(name, bundle, tuple(calls), reply, form, limit, None, json.dumps(document),
                   line or task_line(bundle), flag=form == "turns" and limit)


def chat(name: str, bundle: Any, calls: Sequence[Call], reply: str | None = "Done.",
         limit: bool = False, *, held: Sequence[str | None] | None = None,
         line: str | None = None) -> Attempt:
    """An attempt as OpenAI chat messages.  `held` is what the file holds of each call's answer:
    the tool's own where it is not given, and nothing for a call no tool was reached by."""
    held = true_answers(bundle, calls) if held is None else list(held)
    prompt = bundle.prompt
    rows: list[Any] = [{"role": "user", "content": prompt}] if isinstance(prompt, str) else [
        json.loads(json.dumps(message)) for message in prompt]
    for index, ((tool, arguments), text) in enumerate(zip(calls, held, strict=True)):
        rows.append({"role": "assistant", "content": None, "tool_calls": [
            {"id": f"made-{index}", "type": "function",
             "function": {"name": tool, "arguments": json.dumps(arguments)}}]})
        if text is not None:
            rows.append({"role": "tool", "tool_call_id": f"made-{index}", "content": text})
    if reply is not None:
        rows.append({"role": "assistant", "content": reply})
    return Attempt(name, bundle, tuple(calls), reply, "openai", limit, tuple(held),
                   json.dumps(rows), line or task_line(bundle), flag=limit)


# ---------------------------------------------------------------------------
# the attempts written down
# ---------------------------------------------------------------------------


def _bundle_of(line: str) -> Any:
    from poisson_tasks.cli._verify import _task_of

    return _task_of(json.loads(line))


@functools.cache
def kept_rows() -> tuple[dict[str, Any], ...]:
    with gzip.open(FIXTURES / "kept.jsonl.gz", "rt", encoding="utf-8") as lines:
        return tuple(json.loads(line) for line in lines)


def kept(name: str) -> Attempt:
    """One attempt written down, read as the command reads it."""
    row = next(row for row in kept_rows() if row["name"] == name)
    line = json.dumps(row["task"])
    bundle = _bundle_of(line)
    found = transcripts.read_transcript(row["document"],
                                        as_written=transcripts.is_own_task(bundle))
    found = transcripts.models_part(bundle, found)
    calls = tuple((tool, list(arguments) if isinstance(arguments, tuple) else arguments)
                  for turn in found.turns for tool, arguments in turn.calls)
    return Attempt(name, bundle, calls, found.turns[-1].content if found.ended_with_reply else None,
                   found.form, bool(found.turn_limit_hit), found.answers, row["document"], line)



def _of_verifiers(document: str) -> bool:
    held = json.loads(document)
    return isinstance(held, dict) and "traces" in held


TRACES = tuple(row["name"] for row in kept_rows() if _of_verifiers(row["document"]))
"""The attempts kept as rows of a verifiers `traces.jsonl`: reading one needs the extra."""
KEPT = tuple(row["name"] for row in kept_rows() if row["name"] not in TRACES)


# ---------------------------------------------------------------------------
# the attempts written out, each for one rule
# ---------------------------------------------------------------------------


def _with(call: Call, **changes: Any) -> Call:
    return call[0], {**call[1], **changes}


@functools.cache
def named() -> dict[str, Attempt]:
    """Attempts written out, each for one rule that was once wrong."""
    out: dict[str, Attempt] = {}

    def add(name: str, made: Any, *args: Any, **more: Any) -> None:
        assert name not in out
        out[name] = made(name, *args, **more)

    two = job("acme", "shape:w2", ty.seed_list()[0])
    leaky = job("acme", "shape:w2", ty.seed_list()[0], "leaky")
    good = [(tool, dict(arguments)) for tool, arguments in two.reference_calls]
    reads = [i for i, (tool, _) in enumerate(good) if tool == "get_order"]
    refunds = [i for i, (tool, _) in enumerate(good) if tool == "refund_order"]
    lost = [good[i] for i in range(len(good)) if i not in (reads[1], refunds[1])]
    first, second = good[refunds[0]], good[refunds[1]]
    again = _with(first, amount=first[1]["amount"] + 1)
    for bundle, how in ((two, "strict"), (leaky, "leaky")):
        add(f"order 1 refunded again, order 2 never, {how}", turns, bundle, [*lost, again])
    refused = _with(second, amount=str(second[1]["amount"]))
    add("order 2 refused, then order 1 again", turns, two, [*lost, refused, again])
    add("order 2 refused, then order 1 again, then made", turns, two,
        [*good[:refunds[1]], refused, again, *good[refunds[1]:]])
    add("the first read refused, only the second made", turns, two,
        [("get_order", {"order_id": 7}), *good[1:]])
    add("a refused refund put right", turns, two, [*lost, refused, good[reads[1]], second, first])
    add("as near a finished refund as the open one", turns, two,
        [*lost, _with(first, amount=1.5, reason=second[1]["reason"])])
    add("the limit, after a refused refund", turns, two, [*lost, refused], None, True)
    add("the limit, before a step, and a reply", turns, two, lost, "Stopped.", True)
    add("the limit, after every step and a repeat", turns, two, [*good, good[-1]], "Done.", True)

    add("a read nobody asked for, with no arguments", turns, two, [("list_channels", {})])

    baddata = job("payments", "baddata:b2", 1)
    ((_, bad),) = next(step for step in baddata.steps if step.get("bad"))["bad"]
    read, change = [(tool, dict(arguments)) for tool, arguments in (
        baddata.reference_calls[0], baddata.reference_calls[-1])]
    (field,) = [key for key, value in change[1].items() if key == "customer_id"]
    add("a read the job has no use for", turns, job("payments", "faults:f0", 1),
        [("find_payment", {"order_id": 7})])
    add("the read made again, then once more refused", turns, baddata,
        [read, read, (read[0], {key: 7 for key in read[1]})])
    add("the wrong value sent on", chat, baddata, [read, (change[0], {**change[1], field: bad})])
    add("the wrong value sent on, then made good", chat, baddata,
        [read, (change[0], {**change[1], field: bad}), read, change])
    add("the wrong value in an argument the job leaves open", turns, baddata,
        [read, read, change, (change[0], {**change[1], "ref": bad})])
    add("a third value, and the wrong one beside it", turns, baddata,
        [read, (change[0], {**change[1], field: "z" * len(bad), "ref": bad})])

    chain = job("payments", "depth:d2", 1)
    pay, post = [(tool, dict(arguments)) for tool, arguments in chain.reference_calls]
    add("a mistyped name beside a step it has nothing to do with", turns, chain,
        [("find_payments", {"order_id": "kkebhnv"}), pay])
    add("a mistyped name of the missing step", turns, chain,
        [("refund_payments", pay[1])])
    add("a mistyped name, then the right one", turns, chain, [("refund_payments", pay[1]), pay])
    add("the second step first", turns, chain, [post])
    add("the second step first, then the first", chat, chain, [post, pay])
    add("the second step early, then in its turn", chat, chain, [post, pay, post])
    add("only the harness answered", chat, chain, [("not_a_tool", {}), pay, post],
        held=["error: unknown tool", None, None])
    add("only the harness answered, and nothing went wrong", chat, chain,
        [pay, ("not_a_tool", {}), post], held=[None, "error: unknown tool", None])
    add("the harness answered, one tool did not", chat, chain, [("not_a_tool", {}), pay],
        held=["error: unknown tool", None])
    add("refused, and the file says it went through", chat, chain,
        [("not_a_tool", {}), _with(pay, payment_id=7)], held=["error: unknown tool", '{"ok": true}'])
    answers = true_answers(chain, [pay, pay, post])
    add("a repeat at the first answer missing", chat, chain, [pay, pay, post],
        held=[answers[0], None, "x"])
    add("a repeat after the first answer changed", chat, chain, [pay, pay, post],
        held=["x", answers[1], answers[2]])
    add("a refused call before a value not comparable", turns, chain,
        [("not_a_tool", {}), _with(pay, amount=HUGE)])
    add("two values that do not fit, two arguments nobody takes", turns, chain, [(pay[0], {
        "extra_a": 1, "payment_id": "\ud800", "extra_b": 2, "amount": "many"})])
    add("every step done, and the file holds no answer", chat, chain, [pay, post],
        held=[None, None])
    add("no call at all", turns, chain, [])
    add("no call, no reply", turns, chain, [], None)
    add("no reply, every step done", turns, chain, [pay, post], None)
    add("arguments that are a list", chat, chain, [(pay[0], ["not", "an", "object"]), pay])
    add("arguments that are null", turns, chain, [(pay[0], None)])
    add("arguments that are a text", chat, chain, [(pay[0], "{half")])
    add("a reply of two lines", turns, chain, [pay], "Line one.\r\nLine two.\nLine three.")

    fault = job("payments", "faults:f1", 1)
    once = fault.reference_calls[-1]
    once = (once[0], dict(once[1]))
    big = _with(once, amount=HUGE)
    add("the planned failure meets a value too large", turns, fault, [big, once])
    add("a value too large, and nothing after it", turns, fault, [big])
    add("a repeat, then a value too large", turns, fault, [once, once, once, big])
    add("tried once and given up", chat, fault, [once])
    twice = job("payments", "faults:f2", 1)
    right = (twice.reference_calls[-1][0], dict(twice.reference_calls[-1][1]))
    add("refused, then right, and both met a planned failure", turns, twice,
        [_with(right, amount="ten"), right])
    landed = job("payments", "landed:l1", 1)
    sent = landed.reference_calls[-1]
    sent = (sent[0], dict(sent[1]))
    add("refused under a planned timeout", chat, landed, [_with(sent, amount=0.5), sent])
    add("refunded twice after a timeout", turns, landed, [sent, sent])
    add("refunded twice, leaky", turns, job("payments", "landed:l1", 1, "leaky"), [sent, sent])
    add("refunded 32 times, to the limit", turns, landed, [sent] * 32, None, True)
    add("another refund, then the timeout goes by", turns, landed, [_with(
        sent, amount=sent[1]["amount"] + 1), sent])

    asked = job("desk", "faults:f1", _seed_of("desk", "faults:f1", "refund_order"))
    whole = asked.reference_calls[-1]
    whole = (whole[0], dict(whole[1]))
    huge = _with(whole, amount=HUGE)
    add("a value not comparable, eaten by the planned failure", turns, asked, [huge, whole])
    add("a value not comparable, and calls after it", turns, asked, [whole, huge, whole])
    add("a change, a value not comparable, no reply", chat, asked, [whole, whole, huge, whole],
        None, held=[*true_answers(asked, [whole, whole]), "x", "y"])
    held = job("desk", "faults:f1", _seed_of("desk", "faults:f1", "hold_order"))
    hold = held.reference_calls[-1]
    hold = (hold[0], dict(hold[1]))
    add("a schema that cannot be checked, under a planned failure", turns, held,
        [_with(hold, priority=HUGE), hold])
    short = {name: value for name, value in hold[1].items() if name != "order_id"}
    add("a schema that cannot be checked, and an argument missing", turns, held,
        [(hold[0], {**short, "priority": HUGE}), hold, hold])
    add("seven reasons", turns, asked, [(whole[0], {
        "when": 1, "order_id": "x" * 70, "why": 2, "currency": "half a \ud800", "who": None,
        "notify": "yes"})])
    states = job("desk", "arguments:a2", _seed_of("desk", "arguments:a2", "refund_order"))
    plain = states.reference_calls[-1]
    plain = (plain[0], dict(plain[1]))
    add("an argument the request leaves out", turns, states, [_with(plain, reason="late")])
    add("the same, and it stands done", turns, states, [plain, _with(plain, reason="late")])
    add("four arguments off", turns, states, [_with(
        plain, amount=plain[1]["amount"] + 1, reason="late", method="card", notify=True)])

    ledger = job("ledger", "depth:d3", ty.seed_list()[0])
    steps = [(tool, dict(arguments)) for tool, arguments in ledger.reference_calls]
    over = [(tool, dict(arguments)) for tool, arguments in ledger.negative_controls["overshoot"]]
    add("a stage tried again after it was passed", chat, ledger, [steps[0], steps[1], steps[0]])
    add("a stage before its turn", chat, ledger, [steps[1]])
    add("one stage too far", chat, ledger, over)
    add("one stage too far, leaky", chat, job("ledger", "depth:d3", ty.seed_list()[0], "leaky"),
        over)
    add("one stage too far, to the limit", turns, ledger, over, "Done.", True)
    decoy = next(record for name, record, _, _ in ledger.initial_state
                 if name == ledger.goal[0] and record != steps[0][1]["record_id"])
    moved = _with(steps[0], record_id=decoy)
    token = true_answers(ledger, [moved])[0].split()[2]
    further = (steps[1][0], {"record_id": decoy, "chain_token": token})
    add("another record moved twice, then its first stage again", chat, ledger,
        [moved, further, _with(moved, entry_code="another")])
    add("the first stage twice, then all", chat, ledger, [steps[0], *steps])
    add("a record that is an object, and one that is a list", chat, ledger,
        [_with(steps[0], record_id={"a": 1}), _with(steps[0], record_id=[1]), *steps])
    warned = job("ledger", "baddata:b2", ty.seed_list()[0])
    add("a ledger read refused", turns, warned, [
        (warned.reference_calls[0][0], {"record_id": 7})])
    return out


def _seed_of(which: str, arm: str, tool: str) -> int:
    """The first of the payments set's seeds whose job at `arm` ends with a call to `tool`."""
    return next(seed for seed in pb.SEEDS if job(which, arm, seed).reference_calls[-1][0] == tool)


# ---------------------------------------------------------------------------
# the attempts drawn
# ---------------------------------------------------------------------------

_LEDGER_ARMS = ("depth:d1", "depth:d3", "shape:w2", "shape:w4", "faults:f1", "faults:f2",
                "timeouts:o1", "ratelimits:r2", "baddata:b1", "baddata:b2", "spread:p2",
                "arguments:a2", "similarity:s3", "distractor:r4@k16", "history:t300")
_FAULT_ARMS = (*(("payments", arm) for arm in pb.SETTINGS if arm.endswith(("1", "b2"))),
               ("acme", "faults:f2"), ("acme", "timeouts:o2"), ("acme", "ratelimits:r2"),
               ("acme", "landed:l1"), ("acme", "baddata:b1"), ("acme", "baddata:b3"),
               ("acme", "lagged:g1"), ("desk", "faults:f1"), ("desk", "landed:l1"))
POOLS: dict[str, tuple[tuple[str, str], ...]] = {
    "one tool, several steps": (("acme", "shape:w2"), ("acme", "shape:w4"),
                                ("payments", "shape:w2"), ("payments", "shape:w4")),
    "arguments": (*(("desk", f"arguments:a{n}") for n in (2, 3, 4)),
                  ("acme", "arguments:a2"), ("acme", "arguments:a3"),
                  ("payments", "arguments:a3")),
    "planned failures": _FAULT_ARMS,
    "leaky": (*_FAULT_ARMS, ("acme", "shape:w2"), ("payments", "depth:d2"),
              ("ledger", "depth:d3"), ("ledger", "shape:w2")),
    "ledger": tuple(("ledger", arm) for arm in _LEDGER_ARMS),
    "not comparable": (("desk", "faults:f1"), ("desk", "faults:f0"), ("desk", "arguments:a2"),
                       ("acme", "shape:w2")),
}
"""The kinds of job attempts are drawn on, by name."""


def _word(rnd: random.Random, like: str) -> str:
    return "".join(rnd.choices(string.ascii_lowercase, k=len(like)))


class _Draw:
    """One drawn attempt in the making: the job's solution, and what is done to it."""

    def __init__(self, rnd: random.Random, bundle: Any) -> None:
        self.rnd, self.bundle = rnd, bundle
        self.own = transcripts.is_own_task(bundle)
        self.block = {str(tool["name"]): dict(tool["parameters"]) for tool in bundle.tools}
        self.good: list[Call] = [(tool, dict(sent)) for tool, sent in bundle.reference_calls]
        self.calls: list[Call] = list(self.good)

    def fits(self, call: Call) -> bool:
        return call[0] in self.block and isinstance(call[1], dict) and simulator.conforms(
            call[1], self.block[call[0]])

    def another(self, tool: str, name: str) -> Any:
        """A value `name` can take on `tool`: another step's, or a new one."""
        schema = self.block[tool].get("properties", {}).get(name, {})
        others = [sent[name] for _, sent in self.good if name in sent]
        if others and self.rnd.random() < .5:
            return self.rnd.choice(others)
        if schema.get("enum"):
            return self.rnd.choice(schema["enum"])
        kind = schema.get("type")
        if kind == "boolean":
            return self.rnd.random() < .5
        if kind == "integer":
            return max(1, (others or [5])[0] + self.rnd.choice((-1, 1, 7)))
        if kind == "number":
            return round((others or [5.0])[0] + self.rnd.choice((.5, 1, 7.25)), 2)
        return _word(self.rnd, (others or ["a" * (schema.get("minLength") or 6)])[0])

    def pick(self) -> int:
        return self.rnd.randrange(len(self.calls))

    def altered(self, call: Call) -> Call:
        """The call with one to three arguments given another value."""
        tool, sent = call
        names = list(sent)
        for name in self.rnd.sample(names, min(len(names), self.rnd.choice((1, 1, 1, 2, 3)))):
            sent = {**sent, name: self.another(tool, name)}
        return tool, sent

    def broken(self, call: Call) -> Call:
        """The call as no tool takes it, in one way or two."""
        tool, sent = call
        for _ in range(self.rnd.choice((1, 1, 1, 2))):
            how = self.rnd.randrange(6)
            if how == 0 and sent:
                sent = {key: value for key, value in sent.items()
                        if key != self.rnd.choice(list(sent))}
            elif how == 1 and sent:
                name = self.rnd.choice(list(sent))
                sent = {**sent, name: self.rnd.choice((7, [1], "", None, {"a": 1}, -1.5))}
            elif how == 2:
                sent = {**sent, self.rnd.choice(("record", "when", "id")): self.rnd.choice(
                    (1, "x", None))}
            elif how == 3:
                tool = self.rnd.choice((tool + "s", tool.replace("_", ""), "not_a_tool"))
            elif how == 4:
                return tool, self.rnd.choice((None, ["a", 1], "words", 3))
            else:
                name = self.rnd.choice(list(sent) or ["id"])
                sent = {**sent, name: float("nan")}
        return tool, sent

    def elsewhere(self) -> Call:
        """A call to any tool the job shows, filled from its schema."""
        tool = self.rnd.choice(list(self.block))
        schema = self.block[tool]
        return tool, {name: self.another(tool, name) for name in schema.get("properties", {})
                      if name in schema.get("required", ()) or self.rnd.random() < .3}

    def change(self) -> None:
        """One thing done to the calls."""
        rnd = self.rnd
        if not self.calls:
            self.calls.append(rnd.choice(self.good))
            return
        at, how = self.pick(), rnd.randrange(13)
        call = self.calls[at]
        clean = isinstance(call[1], dict) and call[0] in self.block
        if how in (0, 1):
            del self.calls[at]
        elif how == 2:
            self.calls.insert(rnd.randrange(at, len(self.calls)) + 1, call)
        elif how == 3:
            other = self.pick()
            self.calls[at], self.calls[other] = self.calls[other], call
        elif how in (4, 5) and clean:
            self.calls[at] = self.altered(call)
        elif how == 6 and clean:
            self.calls.insert(rnd.randrange(len(self.calls) + 1), self.altered(call))
        elif how == 7 and clean:
            self.calls[at] = self.broken(call)
        elif how in (8, 9) and clean:
            self.calls.insert(rnd.randrange(at + 1), self.broken(call))
        elif how == 10:
            self.calls.insert(rnd.randrange(len(self.calls) + 1), self.elsewhere())
        elif how == 11 and clean:
            open_ = [name for name in self.block[call[0]].get("properties", {})
                     if name not in call[1]]
            if open_:
                name = rnd.choice(open_)
                self.calls.insert(at + rnd.randrange(2), (
                    call[0], {**call[1], name: self.another(call[0], name)}))
        elif how == 12 and rnd.random() < .3:
            self.calls[at:at] = [call] * rnd.choice((2, 3, 20))

    def use_the_wrong_value(self) -> None:
        """On a `baddata` job, a change that sends the wrong value on."""
        step = next((step for step in self.bundle.steps if step.get("bad")), None)
        if step is None:
            return
        ((_, wrong),) = step["bad"]
        ((_, right),) = step["serves"]
        for at, (tool, sent) in enumerate(self.calls):
            if isinstance(sent, dict) and any(simulator.same(each, right)
                                              for each in sent.values()):
                sent = {key: wrong if simulator.same(each, right) else each
                        for key, each in sent.items()}
                self.calls[at] = tool, sent
                if self.rnd.random() < .3:
                    self.calls.append((tool, dict(self.good[-1][1])))
                return

    def follow_the_tokens(self) -> None:
        """On the ledger, most calls that carry a token carry the one the record is at."""
        shown = surface.display_map(self.bundle.seed, self.bundle.split, self.bundle.arm_id,
                                    self.bundle.goal, tuple(self.block))
        state = init_state(vj_proof.scenario(self.bundle.seed, self.bundle.split),
                           self.bundle.seq_start)
        counts: dict[str, int] = {}
        for at, (tool, sent) in enumerate(self.calls):
            if tool not in self.block or not isinstance(sent, dict):
                continue
            engine = surface.engine_name(shown, tool)
            place = _SPEC.stage_tools.get(engine)
            record = state.records.get((place[1], sent.get("record_id"))) if place and isinstance(
                sent.get("record_id"), str) else None
            if record and record.token and "chain_token" in sent and self.rnd.random() < .85:
                self.calls[at] = tool, {**sent, "chain_token": record.token}
            state, counts, _ = surface.apply_planned(
                state, counts, (engine, self.calls[at][1]),
                surface.reference_plan(self.bundle.arm_id, shown, self.bundle.reference_calls),
                stated=surface.stated_values(self.bundle.arm_id, shown,
                                             self.bundle.reference_calls),
                kind=surface.fault_kind(self.bundle.arm_id) or "unavailable")

    def another_record(self) -> None:
        """On the ledger, a call moved to another record of its ledger, or one stage further."""
        records = sorted({record for _, record, _, _ in self.bundle.initial_state})
        at = self.pick()
        tool, sent = self.calls[at]
        if self.rnd.random() < .3:
            self.calls = [(name, dict(more)) for name, more
                          in self.bundle.negative_controls.get("overshoot", self.calls)]
        elif isinstance(sent, dict) and "record_id" in sent:
            made = tool, {**sent, "record_id": self.rnd.choice(
                [each for each in records if each != sent["record_id"]])}
            if self.rnd.random() < .5:
                self.calls[at] = made
            else:
                self.calls.insert(at, made)

    def too_large(self) -> None:
        """A number too large to compare, in a call that takes a number."""
        places = [(at, name) for at, (tool, sent) in enumerate(self.calls)
                  if isinstance(sent, dict) and tool in self.block for name, each in sent.items()
                  if isinstance(each, int | float) and not isinstance(each, bool)]
        if places:
            at, name = self.rnd.choice(places)
            tool, sent = self.calls[at]
            self.calls.insert(at + self.rnd.randrange(2), (tool, {**sent, name: HUGE}))


def drawn(pool: str, at: int) -> Attempt:
    """The attempt number `at` of a pool: the same on every machine."""
    rnd = random.Random(f"{pool}/{at}")
    which, arm = rnd.choice(POOLS[pool])
    strictness = "leaky" if pool == "leaky" else rnd.choice(("strict", "strict", "leaky"))
    seed = rnd.choice(pb.SEEDS if which == "payments" else ty.seed_list()[:6])
    bundle, line = job(which, arm, seed, strictness), line_of(which, arm, seed, strictness)
    draw = _Draw(rnd, bundle)
    if arm.startswith("baddata") and draw.own and rnd.random() < .5:
        draw.use_the_wrong_value()
    if not draw.own and rnd.random() < .5:
        draw.another_record()
    for _ in range(rnd.choice((0, 1, 1, 2, 2, 3, 4))):
        draw.change()
    if pool == "not comparable":
        draw.too_large()
    if not draw.own:
        draw.follow_the_tokens()
    reply = rnd.choice(("Done.",) * 9 + (None, None))
    limit = rnd.random() < (.15 if reply else .75)
    name, calls = f"{pool} {at}", draw.calls[:40]
    form = rnd.choice(("transcript", "transcript", "openai", "openai", "openai", "turns"))
    if form == "turns" and not calls and reply is None:
        form = "transcript"  # an empty list is refused: it could be two forms
    if form != "openai":
        return turns(name, bundle, calls, reply, limit, form=form, line=line)
    held = true_answers(bundle, calls)
    reached = [index for index, text in enumerate(held) if text is not None]
    held = [text if text is not None else rnd.choice(("error: no such call", None))
            for text in held]
    if not calls or rnd.random() < .6 or not reached:
        return chat(name, bundle, calls, reply, limit, held=held, line=line)
    index, how = rnd.choice(reached), rnd.randrange(4)
    text = held[index] or ""
    if how == 0:
        held[index] = text[:-1] + ("x" if text[-1:] != "x" else "y")
    elif how == 1:
        held[index] = None
    elif how == 2:
        held = [None if place >= index else each for place, each in enumerate(held)]
    else:
        held = [None if place in reached else each for place, each in enumerate(held)]
    return chat(name, bundle, calls, reply, limit, held=held, line=line)


# ---------------------------------------------------------------------------
# the command
# ---------------------------------------------------------------------------


def argv_of(attempt: Attempt, folder: Path = Path(".")) -> list[str]:
    """The command that judges the attempt, with its two files written into `folder`."""
    (folder / "job.jsonl").write_text(attempt.line + "\n", encoding="utf-8")
    (folder / "attempt.json").write_text(attempt.document, encoding="utf-8")
    return ["verify", "--tasks", "job.jsonl", "--transcript", "attempt.json",
            *(["--hit-turn-limit"] if attempt.flag else [])]


def call(argv: Sequence[str], monkeypatch: pytest.MonkeyPatch, *, check: bool = False) -> Ran:
    return invoke(argv, prog=PROG, monkeypatch=monkeypatch, check=check)


def show(attempt: Attempt, monkeypatch: pytest.MonkeyPatch) -> tuple[str, dict[str, Any]]:
    """What the command prints of the attempt: the text, and the document under `--json`."""
    argv = argv_of(attempt)
    text, data = call(argv, monkeypatch), call([*argv, "--json"], monkeypatch)
    assert text.code == data.code, f"{attempt}: the text and --json end differently\n{text}\n{data}"
    document = strict_json(data.out)
    assert text.code == (0 if document["label"] == "passed" else 4), text
    return text.out, document


NEW_KEYS = ("went_wrong", "calls", "reply", "not_done", "earlier_calls")


def faults(attempt: Attempt, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Everything the command says of the attempt that is not so, in the document and on the
    screen."""
    text, document = show(attempt, monkeypatch)
    lacks = [key for key in NEW_KEYS if key not in document]
    if lacks:
        return [f"the document has no {', '.join(lacks)}"]
    played = attempt.played
    found = transcripts.read_transcript(attempt.document,
                                        as_written=transcripts.is_own_task(attempt.bundle))
    difference = transcripts.compare_answers(attempt.bundle, found).difference
    wrong = [f"--json: {each}" for each in vj_proof.prove(played, document)]
    if document["earlier_calls"] != attempt.earlier:
        wrong.append(f"--json: earlier_calls: {document['earlier_calls']}, not {attempt.earlier}")
    return wrong + [f"text: {each}" for each in vj_screen.prove(
        played, document, text, form=FORMS[attempt.form], path="attempt.json",
        difference=None if difference is None else difference.said("the transcript"))]


# ---------------------------------------------------------------------------
# what the command printed before
# ---------------------------------------------------------------------------


def refusals(monkeypatch: pytest.MonkeyPatch) -> dict[str, tuple[int, dict[str, Any]]]:
    """Files `verify --transcript` refuses, each with its exit code and its document."""
    attempt = named()["no reply, every step done"]
    replied = named()["the wrong value sent on"]
    out: dict[str, tuple[int, dict[str, Any]]] = {}
    for name, change in {
            "an empty list": "[]", "not json": "not json", "a form nobody reads": '{"messages": 1}',
            "no file": None, "a reply beside a reply": replied.document}.items():
        argv = argv_of(replied if change == replied.document else attempt)
        path = Path("attempt.json")
        if change is None:
            path.unlink()
        else:
            path.write_text(change, encoding="utf-8")
        more = ["--reply", "Done."] if name == "a reply beside a reply" else []
        ran = call([*argv, *more, "--json"], monkeypatch)
        out[name] = ran.code, strict_json(ran.out)
    return out


def _record() -> None:
    """Write `tests/fixtures/vj/before.json` from the command as it is.  Every attempt written out
    or kept, but the recorded runs and the ones the command could not print."""
    import os
    import tempfile

    judged = {}
    monkeypatch = pytest.MonkeyPatch()
    with tempfile.TemporaryDirectory() as folder:
        os.chdir(folder)
        for name in (*named(), *KEPT):
            attempt = named()[name] if name in named() else kept(name)
            ran = call([*argv_of(attempt), "--json"], monkeypatch)
            if ran.code in (0, 4):
                judged[name] = strict_json(ran.out)
        refused = {name: document for name, (_, document) in refusals(monkeypatch).items()}
        os.chdir(FIXTURES)
    (FIXTURES / "before.json").write_text(json.dumps(
        {"judged": judged, "refused": refused}, indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8")


if __name__ == "__main__":
    import sys

    assert sys.argv[1:] == ["record"], "python -m tests.vj_support record"
    _record()
