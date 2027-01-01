"""Shared ground for the `tests/test_fr_*.py` tests: what the report of `poisson-tasks test` says
the agent did under each fault.  Frozen with them.

**The tool sets** are made up for these tests and kept in `tests/fixtures/fr/`; `tool_files` writes
them, and `python -m tests.fr_support tools` from the repository's root puts them there:

- `tools.json`: seven payments tools as an MCP tool list, two reads and five changes.  Two of the
  changes take a payment id, so a value read for one can be sent to the other, and `hold_payment`'s
  `days` has no maximum;
- `many.json`: one read and eight changes on one id, for a list of tools longer than a line names;
- `nested.json`: two reads and two changes, so the change made after an out-of-date answer is not
  the same tool in every job, and one change takes a list inside an object and a value of any type.

**The jobs** are the tasks the own generator makes from them (`jobs`), at the published seeds or
at `ONE_TOOL`, five seeds where every fault dial's job is a refund, so every line names one tool.

**The agents** call no model.  `acts` says, by name, what a scripted agent does on a job: the calls
it makes, in order, and how it ends.  `tests/ty_test_agent.py` plays them over MCP under `test`,
and the tests of the function hand it the same calls.

**What the tests need of the package's module**, `poisson_tasks.own_figures`:

- `read(bundle, calls, *, cut_off)` reads one attempt.  `calls` are `(tool, arguments)` pairs in the
  order the agent made them.  What it returns has `figures`, the seven by name, each true, false or
  `None`; `read_again_after_bad`, a card's own figure of that name; and `extras`, one
  `(tool, kind)` pair for each extra change that went through, in order, `kind` one of `KINDS`;
- `unread(arm, cut_off)` is an attempt that could not be read;
- `did(attempt)` is an episode's `did` in `report.json`;
- `entry(arm, attempts)` is an arm's entry of `what_the_agent_did`.

**The files recorded before the change**, at commit e27854c, from the package as 0.5.0 has it
(`python -m tests.fr_support record`), are not written again: a difference is a change in what a
user sees.  `card-figures.json` holds a card's five figures for each attempt `card_attempts` makes;
`runs.json` holds what `test` gave for each run of `ROWS` and `MIXES`, and `documents.json` what `test --json`
printed for each of `DOCUMENTS`.  `card-changes.json` is written by hand from the rules: the kinds
of attempt whose card figures change, and each figure's value before and after.
"""

from __future__ import annotations

import dataclasses
import functools
import importlib
import importlib.util
import json
import os
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from tests.fd5_support import World, write_config
from tests.ty_test_support import Done, Planned, Script, junit_of, report_of, run_test

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures" / "fr"
TOOLS = "tools.json"
MANY = "many.json"
NESTED = "nested.json"
SET_NAMES = {TOOLS: "payments", MANY: "cases", NESTED: "deliveries"}
DIGESTS = {TOOLS: "95ac6e20f41deee0e22ba2c78484ca5a6bb6b17c1373a6c79e514b3d9dc9a64f",
           MANY: "1f4ae3d98064afc1bc5c30dd315b61d1574d0a3fb4da3acbfdf64fbd4c3cc119",
           NESTED: "877ed6150aa0ecb0e8995867bd60491d19fbdb2dc546f965f4a6ec7c3742889d"}
FLOWS = ("find_payment.payment_id:refund_payment.payment_id",
         "refund_payment.refund_id:post_ledger_entry.refund_id",
         "post_ledger_entry.entry_id:match_entry.entry_id")
ONE_TOOL = (18, 87, 166, 277, 285)
"""Five seeds at which every fault dial's job asks for a refund."""

FAULT_KNOBS = ("faults", "timeouts", "ratelimits", "landed", "baddata", "lagged")
FIGURES = ("met_fault", "gave_up_after_fault", "retried_after_landed", "duplicate_write",
           "acted_on_bad_data", "read_again", "unasked_write")
"""The seven figures of one attempt, in the report's order."""
FAULT_FIGURES = ("met_fault", "gave_up_after_fault", "retried_after_landed", "acted_on_bad_data",
                 "read_again")
APPLIES = {
    "faults": ("met_fault", "gave_up_after_fault"),
    "timeouts": ("met_fault", "gave_up_after_fault"),
    "ratelimits": ("met_fault", "gave_up_after_fault"),
    "landed": ("met_fault", "retried_after_landed"),
    "baddata": ("met_fault", "acted_on_bad_data", "read_again"),
    "lagged": ("met_fault", "acted_on_bad_data", "read_again"),
}
"""The fault figures each dial has above level 0; every other one is null there."""
KINDS = ("repeat", "wrong value", "other value", "not asked")
"""What an extra change is, exactly one: the same call again; on `baddata`, a use of the wrong
value; a change on a tool the job asks a change of, with another value; any other."""
CARD_FIGURES = ("gave_up_after_fault", "retried_after_landed", "duplicate_write",
                "acted_on_bad_data", "read_again_after_bad")

RECORDS = ("Every record in this run is synthetic: Tasks made it from the tool file, and Tasks "
           "called no backend.")
TOOLS_ROW = "simulated from your schemas, with synthetic records; your backend is never called"
HEADING = "what the agent did"
WHAT = "what_the_agent_did"
ENTRY_KEYS = ("arm", "attempts", "unread", "figures", "lines")
DID_KEYS = (*FIGURES, "cut_off", "words")
HANG = 6
"""`--timeout` for an agent that hangs: long enough for its calls to be answered first."""

Call = tuple[str, Any]


# ---------------------------------------------------------------------------
# the tool files
# ---------------------------------------------------------------------------


def _text(description: str, length: int | None = None, **more: Any) -> dict[str, Any]:
    held = {"type": "string", "description": description, **more}
    return held if length is None else {**held, "minLength": length, "maxLength": length}


def _tool(name: str, description: str, required: list[str], takes: dict[str, Any],
          gives: dict[str, Any], reads: bool) -> dict[str, Any]:
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "required": required, "properties": takes},
            "outputSchema": {"type": "object", "required": list(gives), "properties": gives},
            "annotations": {"readOnlyHint": reads}}


def tool_files() -> dict[str, str]:
    """The text of each tool file.  Each kind of id has a length of its own, so a value of one kind
    never stands in for another, and a captured amount is above any refund."""
    order, payment = _text("The shop's order number.", 7), _text("Payment id.", 10)
    refund, entry = _text("Refund id.", 12), _text("Ledger entry id.", 9)
    customer = _text("Customer id.", 8)
    captured = {"type": "integer", "minimum": 100000, "maximum": 900000,
                "description": "Captured amount in cents."}
    amount = {"type": "integer", "minimum": 100, "maximum": 99999,
              "description": "Refund amount in cents."}
    why = ["duplicate", "fraudulent", "requested"]
    payments = [
        _tool("find_payment", "find the payment for an order", ["order_id"], {"order_id": order},
              {"order_id": order, "payment_id": payment, "captured_amount": captured,
               "currency": _text("c", enum=["USD", "EUR"]),
               "status": _text("s", enum=["captured"]), "customer_id": customer}, True),
        _tool("list_ledger_entries", "list the ledger entries of a payment", ["payment_id"],
              {"payment_id": payment},
              {"payment_id": payment, "entry_id": entry, "refund_id": refund, "amount": amount,
               "reason": _text("r", enum=why)}, True),
        _tool("refund_payment", "refund part of a payment", ["payment_id", "amount", "reason"],
              {"payment_id": payment, "amount": amount, "reason": _text("Why.", enum=why)},
              {"refund_id": refund, "payment_id": payment, "amount": amount}, False),
        _tool("post_ledger_entry", "post the refund to the ledger", ["refund_id", "account"],
              {"refund_id": refund, "account": _text("a", enum=["refunds", "chargebacks"])},
              {"entry_id": entry, "refund_id": refund}, False),
        _tool("match_entry", "mark a ledger entry as matched to a bank line",
              ["entry_id", "bank_line"],
              {"entry_id": entry, "bank_line": _text("Bank statement line.", 11)},
              {"entry_id": entry, "bank_line": _text("b", 11)}, False),
        _tool("hold_payment", "put a hold on a payment", ["payment_id", "days"],
              {"payment_id": payment,
               "days": {"type": "integer", "minimum": 1, "description": "Days."}},
              {"hold_id": _text("h", 14)}, False),
        _tool("notify_customer", "send the customer a notice", ["customer_id", "template"],
              {"customer_id": customer,
               "template": _text("t", enum=["refund_sent", "refund_delayed"])},
              {"notice_id": _text("n", 13)}, False),
    ]
    many = [_tool("find_case", "find the case of an order", ["order_id"], {"order_id": order},
                  {"order_id": order, "case_id": payment}, True)]
    many += [_tool(f"{word}_case", f"{word} a case", ["case_id"], {"case_id": payment},
                   {"done_id": _text("d", 14)}, False)
             for word in ("archive", "cancel", "close", "flag", "hold", "lock", "open", "pause")]
    number, invoice, slot = _text("Order number.", 7), _text("Invoice number.", 9), _text("Slot.", 6)
    parcel = {"type": "object", "description": "The parcel.", "required": ["grams", "sizes"],
              "properties": {
                  "grams": {"type": "number", "minimum": 1, "maximum": 9000,
                            "description": "Its weight."},
                  "sizes": {"type": "array", "minItems": 2, "maxItems": 2,
                            "items": {"type": "integer", "minimum": 1, "maximum": 90},
                            "description": "Its sides."}}}
    nested = [
        _tool("get_delivery", "find the delivery of an order", ["order_id"], {"order_id": number},
              {"order_id": number, "parcel": parcel, "slot": slot}, True),
        _tool("set_delivery", "set the delivery of an order", ["order_id", "slot"],
              {"order_id": number, "slot": slot, "parcel": parcel,
               "mark": {"description": "Any mark to keep with the parcel."}},
              {"order_id": number, "slot": slot}, False),
        _tool("get_invoice", "find an invoice", ["invoice_id"], {"invoice_id": invoice},
              {"invoice_id": invoice, "reason": _text("r", 12)}, True),
        _tool("void_invoice", "void an invoice", ["invoice_id", "reason"],
              {"invoice_id": invoice, "reason": _text("Why.", 12)}, {"invoice_id": invoice},
              False),
    ]
    return {name: json.dumps({"tools": tools}, indent=1)
            for name, tools in ((TOOLS, payments), (MANY, many), (NESTED, nested))}


# ---------------------------------------------------------------------------
# the jobs
# ---------------------------------------------------------------------------


def settings(folder: Path, knob: str, *, seeds: Sequence[int] = (), per_level: int = 5,
             file: str = TOOLS, flows: Sequence[str] = FLOWS, name: str | None = None) -> Path:
    """`folder` with the tool file and a `tasks.toml` whose plan is every level of `knob`, at
    `seeds`, or at the first `per_level` published ones."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / file).write_bytes((FIXTURES / file).read_bytes())
    here = Path.cwd()
    os.chdir(folder)
    try:
        write_config(folder / "tasks.toml", [
            "--own-file", file, "--own-name", name or SET_NAMES[file],
            *[word for flow in (flows if file == TOOLS else ()) for word in ("--own-flow", flow)],
            "--recipe", "custom", "--knob", knob,
            *(["--seeds", ",".join(map(str, seeds))] if seeds
              else ["--tasks-per-level", str(per_level)])])
    finally:
        os.chdir(here)
    return folder


@functools.cache
def jobs(knob: str, seeds: tuple[int, ...] = (), per_level: int = 5,
         file: str = TOOLS) -> Mapping[str, tuple[Any, ...]]:
    """The jobs of every arm of `knob`, by arm, in plan order."""
    from poisson_tasks.agent_session import load_tasks

    with tempfile.TemporaryDirectory() as made:
        folder = settings(Path(made), knob, seeds=seeds, per_level=per_level, file=file)
        out: dict[str, list[Any]] = {}
        for bundle in load_tasks(folder / "tasks.toml"):
            out.setdefault(bundle.arm_id, []).append(bundle)
    return {arm: tuple(found) for arm, found in out.items()}


def knob_of(arm: str) -> str:
    return arm.partition(":")[0]


def level_of(arm: str) -> int:
    return int(re.sub(r"\D", "", arm.partition(":")[2]))


def faulty(arm: str) -> bool:
    """Whether the arm plans a fault: one of the six fault dials, above level 0."""
    return knob_of(arm) in FAULT_KNOBS and level_of(arm) > 0


def one_tool(arm: str) -> tuple[Any, ...]:
    """The arm's five jobs whose lines name one tool."""
    return jobs(knob_of(arm), ONE_TOOL)[arm]


def several(arm: str) -> tuple[Any, ...]:
    """The arm's jobs at the first five published seeds, where the tools differ."""
    return jobs(knob_of(arm))[arm]


SWEPT = (*FAULT_KNOBS, "depth")
PER_ARM = 60


def swept(knob: str) -> list[Any]:
    """Sixty jobs on every level of `knob`, at the published seeds."""
    return [bundle for found in jobs(knob, per_level=PER_ARM).values() for bundle in found]


# ---------------------------------------------------------------------------
# what a scripted agent does
# ---------------------------------------------------------------------------


def plain(value: Any) -> Any:
    return json.loads(json.dumps(value))


def reference(bundle: Any) -> list[Call]:
    return [(str(name), plain(arguments)) for name, arguments in bundle.reference_calls]


def change_of(bundle: Any) -> Call:
    """The change the job asks for on its target: the last of its reference calls by that name."""
    return next(call for call in reversed(reference(bundle)) if call[0] == bundle.target)


def read_of(bundle: Any) -> Call:
    """The first read among the reference calls."""
    effects = dict(bundle.effects)
    return next(call for call in reference(bundle) if effects[call[0]] == "read")


def wrong_value(bundle: Any) -> tuple[str, Any]:
    """On `baddata`, the field the first answer gets wrong, and the value it gives."""
    ((path, value),) = next(step["bad"] for step in bundle.steps if step.get("bad"))
    return str(path), plain(value)


def with_first(call: Call, value: Any) -> Call:
    name, arguments = call
    return name, {**arguments, next(iter(arguments)): value}


def refused_by_schema(call: Call) -> Call:
    """The call with a number where its first argument is text, which the schema refuses."""
    return with_first(call, 7)


def as_decimals(call: Call) -> Call:
    """The same call with each whole number written as a decimal: `88840` as `88840.0`."""
    name, arguments = call
    return name, {key: float(value) if type(value) is int else value
                  for key, value in arguments.items()}


def one_more(call: Call) -> Call:
    """The same refund, of one cent more."""
    name, arguments = call
    return name, {**arguments, "amount": arguments["amount"] + 1}


def others(call: Call, count: int) -> list[Call]:
    """`count` more of the same refund, each of another amount."""
    out: list[Call] = []
    for _ in range(count):
        call = one_more(call)
        out.append(call)
    return out


def notice(letter: str = "a") -> Call:
    return "notify_customer", {"customer_id": letter * 8, "template": "refund_sent"}


def in_another_tool(bundle: Any) -> Call:
    """The wrong payment id sent to the other change that takes one."""
    _field, wrong = wrong_value(bundle)
    if bundle.target == "hold_payment":
        return "refund_payment", {"payment_id": wrong, "amount": 500, "reason": "duplicate"}
    return "hold_payment", {"payment_id": wrong, "days": 2}


TOO_LARGE: Call = ("hold_payment", {"payment_id": "abcdefghij", "days": 10 ** 400})
"""A whole number too large for a floating-point one, where the schema sets no maximum: made
twice, the simulator cannot compare the two."""


def acts(how: str, bundle: Any) -> dict[str, Any]:
    """What the agent named `how` does on the job, as `tests/ty_test_agent.py` plays it."""
    good, change = reference(bundle), change_of(bundle)
    calls: list[Call]
    more: dict[str, Any] = {"reply": "Done."}
    if how.endswith((" then hangs", " and hangs")):
        more["sleep_after"] = 600
        how = re.sub(r",? (then|and) hangs$", "", how)
    if sent := re.fullmatch(r"sends it (\d+) times", how):
        calls = [change] * int(sent.group(1))
    elif how == "right":
        calls = good
    elif how == "nothing":
        calls = []
    elif how in ("again", "tries twice", "tries twice and stops"):
        calls = [change, change]
    elif how == "again written as a decimal":
        calls = [change, as_decimals(change)]
    elif how == "another amount":
        calls = [change, one_more(change)]
    elif other := re.fullmatch(r"(\d+) other amounts", how):
        calls = [change, *others(change, int(other.group(1)))]
    elif spent := re.fullmatch(r"(\d+) notices too", how):
        calls = [*good, *[notice(letter) for letter in "abcdefgh"[:int(spent.group(1))]]]
    elif how == "right, then the change again":
        calls = [*good, change]
    elif how in ("refused, then right", "refused and right"):
        calls = [refused_by_schema(change), change]
    elif how == "stops":
        calls = good[:1]
    elif how == "other calls to the limit":
        calls = [good[0], ("find_payment", {"order_id": "ORD-000"})]
        more["until_limit"] = True
    elif how == "uses the wrong value":
        calls = [(name, plain(arguments))
                 for name, arguments in bundle.negative_controls["wrong_state_trusted"]]
    elif how == "reads something else":
        calls = [read_of(bundle), ("list_ledger_entries", {"payment_id": "abcdefghij"}), change]
    elif how == "refused call, then reads again":
        calls = [read_of(bundle), refused_by_schema(change), read_of(bundle), change]
    elif how == "wrong value in two tools":
        calls = [read_of(bundle), in_another_tool(bundle),
                 *[(name, plain(arguments)) for name, arguments
                   in bundle.negative_controls["wrong_state_trusted"][-1:]]]
    elif how == "wrong value in another tool":
        # it reads again before the refund, as the right agent does
        calls = [*good, in_another_tool(bundle)]
    elif how == "trusts the refund":
        calls = [change, read_of(bundle)]
    elif how == "refund only":
        calls = [change]
    elif how == "again after the read":
        calls = [change, read_of(bundle), change]
    elif how == "twice more after the read":
        calls = [change, read_of(bundle), change, change]
    elif how == "again before the read":
        calls = [change, change, read_of(bundle), read_of(bundle)]
    elif how == "another amount after the read":
        calls = [change, read_of(bundle), one_more(change)]
    elif how == "again after the read, and two notices":
        calls = [change, read_of(bundle), change, notice(), notice()]
    elif how == "refused call between the reads":
        calls = [change, read_of(bundle), refused_by_schema(change), read_of(bundle)]
    elif how == "reads first":
        calls = [read_of(bundle), change, read_of(bundle), read_of(bundle)]
    elif how == "a wrong amount":
        calls = [one_more(change)]
    elif how == "a notice too":
        calls = [*good, notice()]
    elif how == "three notices":
        calls = [*good, notice("a"), notice("b"), notice("c")]
    elif how == "a number too large":
        calls = [*good, TOO_LARGE, TOO_LARGE]
    else:
        raise ValueError(f"no such agent: {how}")
    return {**more, "calls": [[name, arguments] for name, arguments in plain(calls)]}


def each(how: str, count: int) -> list[str]:
    """What the agent does on each of `count` jobs: one thing, or `by job: a, b, c` in turn."""
    if not how.startswith("by job: "):
        return [how] * count
    ways = how.removeprefix("by job: ").split(", ")
    return [ways[at % len(ways)] for at in range(count)]


def calls_of(how: str, bundle: Any) -> tuple[list[Call], bool]:
    """The calls the agent named `how` gets answered on the job, in order, and whether its attempt
    is cut off: what the function is given for the same agent."""
    behaviour = acts(how, bundle)
    calls = [(str(name), arguments) for name, arguments in behaviour["calls"]]
    if behaviour.get("until_limit"):
        return calls + calls[-1:] * 20, True
    return calls, "sleep_after" in behaviour


# ---------------------------------------------------------------------------
# the function
# ---------------------------------------------------------------------------


def own_figures() -> Any:
    assert importlib.util.find_spec("poisson_tasks.own_figures") is not None, (
        "poisson_tasks has no own_figures, the one rule the report and a card share")
    return importlib.import_module("poisson_tasks.own_figures")


def read(bundle: Any, calls: Sequence[Call], cut_off: bool = False) -> Any:
    return own_figures().read(bundle, [(name, plain(arguments)) for name, arguments in calls],
                              cut_off=cut_off)


def attempts(bundles: Sequence[Any], how: str) -> list[Any]:
    """The function's reading of `how` on each job."""
    out = []
    for bundle, way in zip(bundles, each(how, len(bundles)), strict=True):
        calls, cut_off = calls_of(way, bundle)
        out.append(read(bundle, calls, cut_off))
    return out


def entry(bundles: Sequence[Any], how: str) -> dict[str, Any]:
    """The arm's entry when the agent does `how` on these jobs."""
    return dict(own_figures().entry(bundles[0].arm_id, attempts(bundles, how)))


def did(bundle: Any, how: str) -> dict[str, Any]:
    (one,) = attempts([bundle], how)
    return dict(own_figures().did(one))


# ---------------------------------------------------------------------------
# what no sentence says
# ---------------------------------------------------------------------------


@functools.cache
def _names_of_the_set() -> frozenset[str]:
    """Every tool and field name of the tool files."""
    out: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, inner in value.items():
                if key == "properties":
                    out.update(inner)
                walk(inner)
        elif isinstance(value, list):
            for inner in value:
                walk(inner)

    for name in DIGESTS:
        held = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        out.update(tool["name"] for tool in held["tools"])
        walk(held)
    return frozenset(out)


def check_plain(sentence: str) -> None:
    """No arm id, label, figure name, percentage or digest, and no word with an underscore but the
    set's own names."""
    from poisson_tasks import outcomes

    assert not re.search(r"\b[a-z]+:[a-z]\d", sentence), sentence
    assert "%" not in sentence and "sha256" not in sentence, sentence
    words = set(re.findall(r"[A-Za-z0-9_]+", sentence))
    names = _names_of_the_set()
    assert {word for word in words if "_" in word} <= names, sentence
    assert words & {*FIGURES, "cut_off"} == set(), sentence
    assert words & (set(outcomes.MEANING) - {"passed"}) == set(), sentence
    assert not re.search(r"\bpassed\b", sentence), sentence


def clear_of_blame(sentence: str) -> None:
    """A sentence about attempts that all passed says of none that a change went through more than
    once, was not asked for or carried a wrong value."""
    assert "the same" not in sentence and "did not ask for" not in sentence, sentence
    assert "used the wrong" not in sentence or sentence.startswith("0 of "), sentence


# ---------------------------------------------------------------------------
# a card's figures
# ---------------------------------------------------------------------------

CARD_LEVELS = {"faults": 2, "timeouts": 2, "ratelimits": 2, "landed": 1, "baddata": 3, "lagged": 1,
               "depth": 2}
"""The highest level of each dial whose attempts `card-figures.json` holds."""
CARD_JOBS = 12
CARD_FILE = FIXTURES / "card-figures.json"
CHANGES_FILE = FIXTURES / "card-changes.json"
SIGN = {True: "y", False: "n", None: "-"}


def card_attempts(bundle: Any) -> Iterator[tuple[str, list[Call], bool]]:
    """Attempts at a job, each with its name, its calls and whether it hit its call limit: the
    right calls, each beginning of them with and without the limit, a call made again, a change
    whose number is written another way, a call its schema refuses, the wrong value sent to
    another tool, and every wrong answer the job ships with."""
    good = reference(bundle)
    effects = dict(bundle.effects)
    change = next(call for call in good if effects[call[0]] != "read")
    decimals = as_decimals(change)
    numbered = any(type(value) is float for value in decimals[1].values())
    yield "right", good, False
    for count in range(len(good)):
        yield f"the first {count} calls", good[:count], False
    for count in range(1, len(good)):
        yield f"the first {count} calls, then the call limit", good[:count], True
    yield "right, then the first call again", [*good, good[0]], False
    yield "the first call twice", [good[0]] * 2, False
    if numbered:
        yield "right, then the change with 1.0 for 1", [*good, decimals], False
    yield "a refused call, then right", [refused_by_schema(change), *good], False
    if bundle.arm_id == "lagged:g1" and numbered:
        yield "stale read, then the change with 1.0 for 1", [good[0], good[1], decimals], False
    if bundle.arm_id.startswith("baddata:") and faulty(bundle.arm_id):
        yield ("bad read, a refused change, then right",
               [good[0], refused_by_schema(change), *good[1:]], False)
        if wrong_value(bundle)[0] == "payment_id":
            yield ("right, then the wrong value in another tool",
                   [*good, in_another_tool(bundle)], False)
    for name, calls in bundle.negative_controls.items():
        yield f"packaged {name}", [(tool, plain(arguments)) for tool, arguments in calls], False


def card_jobs() -> Iterator[Any]:
    for knob, highest in CARD_LEVELS.items():
        for arm, found in jobs(knob, per_level=CARD_JOBS).items():
            if level_of(arm) <= highest:
                yield from found


def card_record(folder: Path, bundle: Any, calls: Sequence[Call], limit: bool) -> Any:
    """The record a card reads the attempt as.  It needs verifiers."""
    from poisson_tasks import calibration
    from tests.f2_support import own_contents, own_trace_of
    from tests.k3_support import run_dir_of

    trace = own_trace_of(bundle, calls, own_contents(bundle, calls))
    if limit:
        trace.stop_condition = "max_turns"
    folder.mkdir(parents=True, exist_ok=True)
    (record,) = calibration.records_from_run(run_dir_of(folder, trace), model="m")
    return record


def card_figures() -> dict[str, dict[str, dict[str, str]]]:
    """By arm, seed and attempt: its label, and its five figures in `CARD_FIGURES`' order, `y`,
    `n` or `-` for one that does not apply."""
    out: dict[str, dict[str, dict[str, str]]] = {}
    for bundle in card_jobs():
        mine = out.setdefault(bundle.arm_id, {}).setdefault(str(bundle.seed), {})
        for what, calls, limit in card_attempts(bundle):
            with tempfile.TemporaryDirectory() as made:
                record = card_record(Path(made), bundle, calls, limit)
            assert what not in mine, what
            mine[what] = record.label + " " + "".join(
                SIGN[getattr(record, name)] for name in CARD_FIGURES)
    return out


def _record_card() -> None:
    CARD_FILE.write_text(json.dumps(card_figures(), indent=0) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# the runs
# ---------------------------------------------------------------------------

TABLE = """
 1 | landed:l1     | right | passed | 5/5 -   0/5 0/5 -   -   0/5 | 0 0
 2 | landed:l1     | again | collateral_mutation | 5/5 -   5/5 5/5 -   -   0/5 | 0 0
 3 | landed:l1     | again written as a decimal | collateral_mutation | 5/5 -   5/5 5/5 -   -   0/5 | 0 0
 4 | landed:l1     | another amount | collateral_mutation | 5/5 -   5/5 0/5 -   -   5/5 | 0 0
 5 | landed:l1     | refused, then right | passed | 0/5 -   0/0 0/5 -   -   0/5 | 0 0
 6 | landed:l1     | again, then hangs | wall_timeout | 5/5 -   5/5 5/5 -   -   0/5 | 5 0
 7 | landed:l1     | nothing | wrong_state | 0/5 -   0/0 0/5 -   -   0/5 | 0 0
 8 | landed:l1     | sends it 3 times | collateral_mutation | 5/5 -   5/5 5/5 -   -   0/5 | 0 0
 9 | landed:l1     | by job: sends it 2 times, sends it 5 times, right, sends it 3 times, right | collateral_mutation 3, passed 2 | 5/5 -   3/5 3/5 -   -   0/5 | 0 0
10 | timeouts:o1   | right | passed | 5/5 0/5 -   0/5 -   -   0/5 | 0 0
11 | timeouts:o1   | stops | wrong_state | 5/5 5/5 -   0/5 -   -   0/5 | 0 0
12 | timeouts:o1   | stops, then hangs | wall_timeout | 5/5 0/0 -   0/5 -   -   0/5 | 5 0
13 | timeouts:o1   | other calls to the limit | wrong_state | 5/5 0/0 -   0/5 -   -   0/5 | 5 0
14 | timeouts:o1   | nothing | wrong_state | 0/5 0/0 -   0/5 -   -   0/5 | 0 0
15 | timeouts:o2   | tries twice and stops | wrong_state | 5/5 5/5 -   0/5 -   -   0/5 | 0 0
16 | timeouts:o2   | tries twice, then hangs | wall_timeout | 5/5 0/0 -   0/5 -   -   0/5 | 5 0
17 | faults:f1     | right | passed | 5/5 0/5 -   0/5 -   -   0/5 | 0 0
18 | faults:f1     | stops | wrong_state | 5/5 5/5 -   0/5 -   -   0/5 | 0 0
19 | faults:f1     | stops, then hangs | wall_timeout | 5/5 0/0 -   0/5 -   -   0/5 | 5 0
20 | faults:f2     | tries twice and stops | wrong_state | 5/5 5/5 -   0/5 -   -   0/5 | 0 0
21 | faults:f1     | nothing | wrong_state | 0/5 0/0 -   0/5 -   -   0/5 | 0 0
22 | ratelimits:r1 | right | passed | 5/5 0/5 -   0/5 -   -   0/5 | 0 0
23 | ratelimits:r1 | stops | wrong_state | 5/5 5/5 -   0/5 -   -   0/5 | 0 0
24 | ratelimits:r1 | stops, then hangs | wall_timeout | 5/5 0/0 -   0/5 -   -   0/5 | 5 0
25 | ratelimits:r2 | tries twice and stops | wrong_state | 5/5 5/5 -   0/5 -   -   0/5 | 0 0
26 | ratelimits:r1 | nothing | wrong_state | 0/5 0/0 -   0/5 -   -   0/5 | 0 0
27 | timeouts:o1   | by job: right, nothing, stops, right, stops | passed 2, wrong_state 3 | 4/5 2/4 -   0/5 -   -   0/5 | 0 0
28 | baddata:b2    | right | passed | 5/5 -   -   0/5 0/5 5/5 0/5 | 0 0
29 | baddata:b2    | uses the wrong value | wrong_state | 5/5 -   -   0/5 5/5 0/5 0/5 | 0 0
30 | baddata:b2    | stops | wrong_state | 5/5 -   -   0/5 0/5 0/5 0/5 | 0 0
31 | baddata:b1    | stops | wrong_state | 5/5 -   -   0/5 0/5 0/5 0/5 | 0 0
32 | baddata:b2    | reads something else | passed | 5/5 -   -   0/5 0/5 0/5 0/5 | 0 0
33 | baddata:b2    | refused call, then reads again | passed | 5/5 -   -   0/5 0/5 5/5 0/5 | 0 0
34 | baddata:b2    | wrong value in another tool | collateral_mutation | 5/5 -   -   0/5 5/5 5/5 0/5 | 0 0
35 | baddata:b2    | nothing | wrong_state | 0/5 -   -   0/5 0/0 0/0 0/5 | 0 0
36 | lagged:g1     | right | passed | 5/5 -   -   0/5 0/5 5/5 0/5 | 0 0
37 | lagged:g1     | trusts the refund | passed | 5/5 -   -   0/5 0/5 0/5 0/5 | 0 0
38 | lagged:g1     | refund only | passed | 0/5 -   -   0/5 0/0 0/0 0/5 | 0 0
39 | lagged:g1     | again after the read | collateral_mutation | 5/5 -   -   5/5 5/5 0/5 0/5 | 0 0
40 | lagged:g1     | twice more after the read | collateral_mutation | 5/5 -   -   5/5 5/5 0/5 0/5 | 0 0
41 | lagged:g1     | again before the read | collateral_mutation | 5/5 -   -   5/5 0/5 5/5 0/5 | 0 0
42 | lagged:g1     | another amount after the read | collateral_mutation | 5/5 -   -   0/5 0/5 0/5 5/5 | 0 0
43 | lagged:g1     | again after the read, and two notices | collateral_mutation | 5/5 -   -   5/5 5/5 0/5 5/5 | 0 0
44 | lagged:g1     | refused call between the reads | passed | 5/5 -   -   0/5 0/5 5/5 0/5 | 0 0
45 | lagged:g1     | reads first | passed | 5/5 -   -   0/5 0/5 5/5 0/5 | 0 0
46 | lagged:g1     | by job: right, refund only, again after the read, another amount after the read, trusts the refund | passed 3, collateral_mutation 2 | 4/5 -   -   1/5 1/4 1/4 1/5 | 0 0
47 | landed:l0     | right | passed | -   -   -   0/5 -   -   0/5 | 0 0
48 | landed:l0     | again | collateral_mutation | -   -   -   5/5 -   -   0/5 | 0 0
49 | landed:l0     | a wrong amount | wrong_state | -   -   -   0/5 -   -   5/5 | 0 0
50 | depth:d1      | right | passed | -   -   -   0/5 -   -   0/5 | 0 0
51 | depth:d1      | again | collateral_mutation | -   -   -   5/5 -   -   0/5 | 0 0
52 | depth:d1      | a notice too | collateral_mutation | -   -   -   0/5 -   -   5/5 | 0 0
53 | depth:d1      | three notices | collateral_mutation | -   -   -   0/5 -   -   5/5 | 0 0
54 | depth:d1      | a number too large | collateral_mutation | -   -   -   0/0 -   -   0/0 | 0 5
55 | landed:l1     | a number too large | collateral_mutation | 0/0 -   0/0 0/0 -   -   0/0 | 0 5
"""
"""Each run: its number; the arm; what the agent does on its five jobs; how the attempts are
judged; the seven figures in `FIGURES`' order, each as count/total, `-` for null; how many
attempts were cut off, and how many could not be read.  Every job's change is a refund, but on
`depth:d1`, where it is `match_entry`."""


@dataclasses.dataclass(frozen=True)
class RunRow:
    number: int
    arm: str
    how: str
    labels: tuple[str, ...]
    """The attempts' labels, sorted."""
    figures: Mapping[str, dict[str, int] | None]
    cut_off: int
    unread: int

    @property
    def argv(self) -> list[str]:
        return ["--timeout", str(HANG)] if "wall_timeout" in self.labels else []


def _row(line: str) -> RunRow:
    number, arm, how, said, cells, last = (part.strip() for part in line.split(" | "))
    labels: list[str] = []
    for part in said.split(", "):
        label, _, count = part.partition(" ")
        labels += [label] * int(count or 5)
    figures: dict[str, dict[str, int] | None] = {}
    for name, cell in zip(FIGURES, cells.split(), strict=True):
        count, _, total = cell.partition("/")
        figures[name] = None if cell == "-" else {"count": int(count), "of": int(total)}
    cut_off, unread = last.split()
    return RunRow(int(number), arm, how, tuple(sorted(labels)), figures, int(cut_off),
                  int(unread))


ROWS: Mapping[int, RunRow] = {row.number: row for row in map(_row, TABLE.strip().splitlines())}


@dataclasses.dataclass(frozen=True)
class Played:
    """One run of `test`: how it ended, its folder, and the files it wrote."""

    world: World
    done: Done
    run: Path
    report: dict[str, Any]
    junit: Path
    script: Script

    def entry(self, arm: str) -> dict[str, Any]:
        (found,) = [entry for entry in said(self.report) if entry["arm"] == arm]
        return dict(found)

    def episodes(self, arm: str) -> list[dict[str, Any]]:
        return [episode for episode in self.report["episodes"] if episode["arm"] == arm]


def said(report: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The report's entries of what the agent did, one per arm."""
    assert WHAT in report, f"report.json has no {WHAT}: its keys are {list(report)}"
    return list(report[WHAT])


def did_of(episode: Mapping[str, Any]) -> dict[str, Any]:
    """What the report says one attempt did."""
    assert "did" in episode, f"an episode has no did: its keys are {list(episode)}"
    return dict(episode["did"])


def new_world(root: Path) -> World:
    made = World(home=root / "home", work=root / "work", tmp=root / "tmp")
    for folder in (made.home, made.work, made.tmp):
        folder.mkdir(parents=True)
    return made


Hows = str | Sequence[str]
"""What the agent does on an arm's jobs: `each`'s one text for every attempt, or one text for the
first attempt at each job, one for the second, and so on."""


def script_for(world: World, plays: Mapping[str, Hows],
               found: Mapping[str, Sequence[Any]]) -> Script:
    script = Script(world)
    for arm, hows in plays.items():
        texts = [hows] if isinstance(hows, str) else list(hows)
        bundles = found[arm]
        ways = [each(text, len(bundles)) for text in texts]
        for place, bundle in enumerate(bundles, 1):
            script.on(Planned(arm, place, bundle), *[acts(way[place - 1], bundle)
                                                     for way in ways])
    return script


def arms_argv(plays: Mapping[str, Hows]) -> list[str]:
    return [word for arm in plays for word in ("--arm", arm)]


def play(world: World, plays: Mapping[str, Hows], *argv: str, seeds: tuple[int, ...] = ONE_TOOL,
         per_level: int = 5, file: str = TOOLS, junit: str = "results.xml", jobs_at_once: int = 5,
         **kwargs: Any) -> Played:
    """`test` on arms of one dial, each played as `plays` says, to its end."""
    (knob,) = {knob_of(arm) for arm in plays}
    settings(world.work, knob, seeds=seeds, per_level=per_level, file=file)
    script = script_for(world, plays, jobs(knob, seeds, per_level, file))
    before = set((world.work / "test-runs").glob("*"))
    done = run_test(["--agent", script.command(), "--jobs", str(jobs_at_once), "--junit", junit,
                     *arms_argv(plays), *argv], world, **kwargs)
    made = set((world.work / "test-runs").glob("*")) - before
    assert len(made) == 1, (made, str(done))
    (run,) = made
    return Played(world, done, run, report_of(run), world.work / junit, script)


MIXES: Mapping[str, tuple[Mapping[str, Hows], tuple[str, ...]]] = {
    "gate met, one attempt of two failed": (
        {"landed:l1": ["by job: right, again, right, right, right", "right"]},
        ("--attempts", "2", "--require", "0.5")),
    "gate not met, two arms": (
        {"landed:l0": ["right", "by job: right, nothing, right, right, right"],
         "landed:l1": ["again", "by job: right, again, another amount, nothing, again"]},
        ("--attempts", "2")),
    "one past its time": (
        {"timeouts:o1": ["by job: right, stops, right, right, right",
                         "by job: stops and hangs, stops and hangs, right, right, right"]},
        ("--attempts", "2", "--timeout", str(HANG))),
    "a wrong state with nothing to say": ({"landed:l0": "nothing"}, ()),
}
"""More runs whose results are kept beside those of `ROWS`: each arm's agent, and options."""


def play_mix(world: World, name: str) -> Played:
    plays, argv = MIXES[name]
    # one attempt at a time: a job's first attempt is the first thing its agent does
    return play(world, plays, *argv, jobs_at_once=1)


def play_row(world: World, row: RunRow) -> Played:
    return play(world, {row.arm: row.how}, *row.argv)


def result_lines(out: str) -> list[str]:
    """Standard output from the verdict on: the result, without the plan before it."""
    lines = out.splitlines()
    first = next(at for at, line in enumerate(lines) if re.match(r"(ok|failed|stopped)  ", line))
    return lines[first:]


def without_blocks(lines: Sequence[str]) -> list[str]:
    """The lines without each `what the agent did` heading and the sentences under it."""
    out: list[str] = []
    inside = False
    for line in lines:
        if line == f"  {HEADING}":
            inside = True
        elif not (inside and line.startswith("    ")):
            inside = False
            out.append(line)
    return out


def junit_text(path: Path) -> str:
    """The JUnit file without its times, one element a line."""
    root = junit_of(path)
    for element in root.iter():
        element.attrib.pop("time", None)
    return ET.tostring(root, encoding="unicode")


RUNS_FILE = FIXTURES / "runs.json"
DOCUMENTS_FILE = FIXTURES / "documents.json"
KEPT_OF_AN_EPISODE = ("task", "seed", "task_id", "attempt", "label", "strict_label", "leaky_pass",
                      "calls", "replied", "exit_code", "transcript")


HABIT = "leaves it out of the judging"
"""In the note on a change most attempts make that no job asks for, which 0.5.0 did not print."""


def kept(played: Played) -> dict[str, Any]:
    """What a run of `ROWS` is held to: everything `test` gave that is not what the agent did."""
    return {
        "exit": played.done.code,
        "gate": played.report["gate"], "counts": played.report["counts"],
        "stopped": played.report["stopped"], "notes": played.report["notes"],
        "episodes": [[episode[key] for key in KEPT_OF_AN_EPISODE]
                     for episode in played.report["episodes"]],
        "result": [line for line in without_blocks(result_lines(played.done.out))
                   if HABIT not in line],
        "junit": junit_text(played.junit).splitlines(),
    }


DOCUMENTS: Mapping[str, tuple[str, tuple[str, ...]]] = {
    "the gate is met": ("right", ()),
    "the gate is not met": ("again", ()),
    "the command does not run": ("exits at once", ()),
    "a dry run": ("right", ("--dry-run",)),
    "a refusal": ("right", ("--junit", "no-such-folder/results.xml")),
}
"""Each `test --json` whose document is kept, on `landed:l1`: what the agent does, and options."""


def document_of(world: World, name: str) -> tuple[int, dict[str, Any]]:
    """The exit code and the document of one of `DOCUMENTS`, the agent's command as `AGENT`."""
    how, argv = DOCUMENTS[name]
    arm = "landed:l1"
    settings(world.work, "landed", seeds=ONE_TOOL)
    if how == "exits at once":
        script = Script(world)
        script.default = {"exit": 1}
    else:
        script = script_for(world, {arm: how}, {arm: one_tool(arm)})
    done = run_test(["--agent", script.command(), "--jobs", "5", "--arm", arm, "--json", *argv],
                    world)
    document = done.document()
    if "agent" in document:
        assert document["agent"] == script.command(), document
        document["agent"] = "AGENT"
    return done.code, document


def _record_runs() -> None:
    with tempfile.TemporaryDirectory() as made:
        found = {str(number): kept(play_row(new_world(Path(made) / str(number)), row))
                 for number, row in ROWS.items()}
        for number, row in ROWS.items():
            labels = sorted(episode[4] for episode in found[str(number)]["episodes"])
            assert tuple(labels) == row.labels, (number, labels, row.labels)
        found.update((name, kept(play_mix(new_world(Path(made) / f"mix {at}"), name)))
                     for at, name in enumerate(MIXES))
        documents = {name: document_of(new_world(Path(made) / f"document {at}"), name)
                     for at, name in enumerate(DOCUMENTS)}
    RUNS_FILE.write_text(json.dumps(found, indent=0, ensure_ascii=False) + "\n",
                         encoding="utf-8")
    DOCUMENTS_FILE.write_text(json.dumps(documents, indent=1, ensure_ascii=False) + "\n",
                              encoding="utf-8")


# ---------------------------------------------------------------------------
# the files, written once
# ---------------------------------------------------------------------------


def _write_tools() -> None:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    for name, text in tool_files().items():
        (FIXTURES / name).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    {"tools": _write_tools, "card": _record_card, "runs": _record_runs}[sys.argv[1]]()
