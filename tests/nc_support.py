"""Shared ground for the `tests/test_nc_*.py` tests: the arguments of your own tools that a task's
verdict does not compare, and where each command names them.  Frozen with them.

**Two answers to one question.**  `by_judge` asks the judge: it sends a task's right answer with one
argument changed and sees whether the attempt still passes.  `listed` is what the package says of
the same task (`poisson_tasks.own_compared`).  The tests hold the second to the first.

**The tool file**, `tests/fixtures/nc/paydesk.json`: four tools of an accounts-payable desk, in
OpenAI's format, whose ids are plain strings, as many files' are.  `with_min_length` is the same
file with `"minLength": 1` on the arguments named.

**What is printed** is written here by hand, from the words the commands are to say (`plain_text`,
`never_stated`).

Every key in these tests is made up, and nothing here calls a model or leaves the machine.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from tests import o2_support as o2
from tests.fd5_support import World
from tests.ty_test_support import Planned, Script

PAYDESK = Path(__file__).with_name("fixtures") / "nc" / "paydesk.json"
QUIET = ("--yes", "--no-fetch", "--no-check-key", "--no-price")
READS = ("get_invoice", "list_vendor_invoices")
WRITES = ("send_payout", "add_audit_note")
FLOW = ("--own-flow", "get_invoice.id:send_payout.invoice_id")
IDS = (("get_invoice", "invoice_id"), ("list_vendor_invoices", "vendor_id"),
       ("send_payout", "invoice_id"), ("add_audit_note", "invoice_id"))
SOMEBODY_ELSES = "SOMEBODY-ELSES-INVOICE"
STRING: Mapping[str, Any] = {"type": "string"}
PLAIN = "plain text"
NO_VALUE = "no value fits"

KINDS: Mapping[str, tuple[Any, str | None]] = {
    "a string": ({"type": "string"}, PLAIN),
    "a string that may be null": ({"type": ["string", "null"]}, PLAIN),
    "no type": ({"description": "Anything."}, PLAIN),
    "a string with an example": ({"type": "string", "examples": ["INV-1042"]}, PLAIN),
    "a pattern a made-up value fits": ({"type": "string", "pattern": "^[a-z]+$"}, PLAIN),
    "a pattern no made-up value fits": ({"type": "string", "pattern": "^INV-[0-9]{4}$"}, NO_VALUE),
    "that pattern and a length": (
        {"type": "string", "pattern": "^INV-[0-9]{4}$", "minLength": 8}, NO_VALUE),
    "never empty": ({"type": "string", "minLength": 1}, None),
    "a longest length": ({"type": "string", "maxLength": 40}, None),
    "a format": ({"type": "string", "format": "uuid"}, None),
    "a list of values": ({"type": "string", "enum": ["USD", "EUR", "GBP"]}, None),
    "a whole number": ({"type": "integer"}, None),
    "true or false": ({"type": "boolean"}, None),
    "a list of strings": ({"type": "array", "items": {"type": "string"}}, None),
    "an object with a string": (
        {"type": "object", "properties": {"to": {"type": "string"}}, "required": ["to"]}, None),
}
"""One argument of each kind, and why a wrong value of it passes, or `None` where it fails."""


# ---------------------------------------------------------------------------
# the package's list, and the judge's
# ---------------------------------------------------------------------------


def own_compared() -> Any:
    assert importlib.util.find_spec("poisson_tasks.own_compared") is not None, (
        "poisson_tasks has no own_compared, the one list of the values a verdict does not compare")
    return importlib.import_module("poisson_tasks.own_compared")


def listed(bundles: Iterable[Any], toolset: Any = None) -> list[tuple[str, str, str]]:
    held = own_compared().uncompared(list(bundles), toolset)
    assert all(list(one) == ["tool", "argument", "why"] for one in held), held
    return [(one["tool"], one["argument"], one["why"]) for one in held]


def _needed(bundle: Any) -> list[Mapping[str, Any]]:
    """The steps a task cannot pass without: its changes, and what each waits for."""
    held = {at for at, step in enumerate(bundle.steps) if step["effect"] == "write"}
    while more := {need for at in held for need in bundle.steps[at]["needs"]} - held:
        held |= more
    return [bundle.steps[at] for at in sorted(held)]


def another(schema: Any, values: Sequence[Any]) -> Any:
    """A value of an argument that fits its schema and is none of `values`: one the generator
    draws, or, where it can draw none, one written here for the pattern these tests use."""
    generator, same = o2.generator(), o2.simulator().same
    for salt in range(20):
        drawn = generator._value(schema, b"another", str(salt))
        if drawn is not None and not any(same(drawn, value) for value in values):
            return drawn
    written = "INV-9999"
    return written if o2.simulator().conforms(written, schema) and written not in values else None


def by_judge(bundle: Any) -> set[tuple[str, str]]:
    """The arguments a wrong value of which passes: the right answer with that argument changed on
    each call to the tool, to a value none of them has, judged.  An argument of a read is asked about
    when the right answer gives it, and one of a change when its schema has it."""
    schemas = {str(tool["name"]): tool["parameters"] for tool in bundle.tools}
    asked: dict[str, dict[str, list[Any]]] = defaultdict(lambda: defaultdict(list))
    for tool, arguments in bundle.reference_calls:
        for name, value in dict(arguments).items():
            asked[tool][name].append(value)
    out = set()
    for tool, effect in {(step["tool"], step["effect"]) for step in _needed(bundle)}:
        for name, schema in schemas[tool].get("properties", {}).items():
            if effect == "read" and name not in asked[tool]:
                continue
            value = another(schema, asked[tool].get(name, []))
            if value is None:
                continue
            calls = [(called, {**arguments, name: value} if called == tool else dict(arguments))
                     for called, arguments in bundle.reference_calls]
            if o2.judge(bundle, calls).label == "passed":
                out.add((bundle.target_tool if tool == bundle.target else tool, name))
    return out


# ---------------------------------------------------------------------------
# tool files and folders
# ---------------------------------------------------------------------------


def with_min_length(*arguments: tuple[str, str]) -> bytes:
    """`paydesk.json` with `"minLength": 1` on each `(tool, argument)`."""
    held = json.loads(PAYDESK.read_bytes())
    for entry in held:
        function = entry["function"]
        for tool, name in arguments:
            if function["name"] == tool:
                function["parameters"]["properties"][name]["minLength"] = 1
    return json.dumps(held, indent=2).encode("utf-8")


def paydesk(data: bytes | None = None, tools: Sequence[str] = (*READS, *WRITES)) -> Any:
    from poisson_tasks import own

    held = [entry for entry in json.loads(data or PAYDESK.read_bytes())
            if entry["function"]["name"] in tools]
    made = own.read_tools(json.dumps(held).encode("utf-8"), name="paydesk").toolset
    return own.apply_effects(made, read=[name for name in READS if name in tools],
                             write=[name for name in WRITES if name in tools])


def forty() -> bytes:
    """One read with an id that is never empty, and five changes of eight plain strings each, two
    of them required, and a number."""
    names = ("ticket_id", "title", "customer_id", "body", "queue", "tag", "reporter", "reason")
    return json.dumps({"tools": [
        o2.read_tool("get_ticket", {"ticket_id": {"type": "string", "minLength": 1}},
                     ["ticket_id"]),
        *[o2.write_tool(f"{verb}_ticket", {**{name: dict(STRING) for name in names},
                                           "level": {"type": "integer"}},
                        ["ticket_id", "title", "level"])
          for verb in ("open", "move", "close", "merge", "split")]]}).encode("utf-8")


def one_argument(schema: Any, required: bool = False) -> bytes:
    """One change that takes an amount, always compared, and `value`, of the schema given, beside a
    read of a number: a set has two tools at least."""
    return json.dumps({"tools": [
        o2.write_tool("pay", {"amount": {"type": "number"}, "value": schema},
                      ["amount", *(["value"] if required else [])]),
        o2.read_tool("get_rate", {"day": {"type": "integer"}}, ["day"])]}).encode("utf-8")


def init_argv(*more: str, name: str = "paydesk", effects: bool = True,
              tasks: int = 2) -> list[str]:
    """`init` on the tool file with `tasks` a level: at two, not every change is asked for."""
    declared = [word for flag, tools in (("--own-read", READS), ("--own-write", WRITES))
                for tool in tools for word in (flag, tool)] if effects else []
    return ["init", *QUIET, "--own-file", "tools.json", "--own-name", name, *declared,
            "--tasks-per-level", str(tasks), *more]


# ---------------------------------------------------------------------------
# an agent that works on somebody else's invoice
# ---------------------------------------------------------------------------


def on_another_invoice(bundle: Any) -> dict[str, Any]:
    """The task done right but for one thing: every invoice id is somebody else's."""
    return {"calls": [[tool, {name: SOMEBODY_ELSES if name == "invoice_id" else value
                              for name, value in dict(arguments).items()}]
                      for tool, arguments in bundle.reference_calls], "reply": "Done."}


def agent(world: World, planned: Sequence[Planned]) -> str:
    """The command that runs that agent on the tasks `planned`."""
    script = Script(world)
    for one in planned:
        script.on(one, on_another_invoice(one.bundle))
    return script.command()


# ---------------------------------------------------------------------------
# the words
# ---------------------------------------------------------------------------

NEW_TASKS = "That makes new tasks, and earlier runs no longer compare with them"
OTHER_LEVELS = (". It can also change which levels of arguments the set reaches: run init again "
                "to choose them")


def plain_text(names: str, where: str = "tools.json", one: bool = False) -> str:
    return (f"{names}. The tool file gives {'this' if one else 'these'} as plain text, so a wrong "
            "value there still passes. An id is never empty: say so with \"minLength\": 1 on it in "
            f"{where}, and it is compared. {NEW_TASKS}")


def never_stated(names: str, where: str = "tools.json") -> str:
    """Retrofitted 2026-12-31: the row said that any value passes there, and on an `arguments` level
    one that was not asked for fails.  It now says what the card says."""
    return (f"{names}. Tasks can make up no value that fits, so no request states one, and the "
            "value an attempt gives there is not compared. Without its pattern and with \"minLength\": 1 in "
            f"{where}, it is stated and compared")


ALL_FOUR = "send_payout: invoice_id, memo · add_audit_note: invoice_id, note"
WITH_THE_FLOW = "get_invoice: invoice_id · send_payout: invoice_id, memo"


def row(out: str, label: str) -> str | None:
    """The value of the printed line under `label`, without the word `doctor` puts before it, or
    `None`; it is there at most once."""
    found = [re.sub(r"^(ok|note|bad) {2,}", "", line.strip()[len(label):].strip())
             for line in out.splitlines()
             if line.startswith("  ") and line.strip().startswith(f"{label}  ")]
    assert len(found) <= 1, found
    return found[0] if found else None


def says_nothing(text: str) -> None:
    """Nothing about a value that is not compared: no line, no key, no word of the advice."""
    for word in ("not compared", "not_compared", "not stated", "minLength", "plain text"):
        assert word not in text, (word, text)
