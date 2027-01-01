"""What `init` and `doctor` say to a person who sets up, and what each leads to.

- **SP4**: when the provider says it has no model of the name, `init` asks for the name again at its
  questions, and with `--yes` writes the file, says that `run` refuses it and what to do, and does
  not name `run` as the next step;
- **SP5**: on your own tools `init` ends on both ways on, `test` first, and `doctor` has a line for
  `test` and one for `run`, each ready or not by itself; what only a run needs does not make it say
  "not ready", and what a test needs does;
- **SP6**: on the built-in tasks, which `test` does not run on, `doctor` keeps its verdict and its
  exit code, and names the commands that work with no key and no extra;
- **SP7**: where the `verifiers` extra is not there, `doctor` says that `run` and
  `export --to verifiers` need it, and not every export;
- **SP8**: with no key set `init` says that setup goes on, and where the key is needed; `run`'s own
  words stay;
- **SP9**: a tool that Tasks refused, named as one that reads or writes, is said to be refused, and
  why, by `init`, `doctor`, `run` and `generate`.  A name that the file gives twice is in the set,
  by its first tool, and only the second is refused, so naming it is taken.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from tests import nc_support as nc
from tests import o2_support as o2
from tests.fd2_fakes import FakeServer
from tests.fd5_support import (
    Answers,
    NoStdin,
    Ran,
    World,
    invoke,
    next_commands,
    strict_json,
    world,
)

__all__ = ["world"]

PROG = "poisson-tasks"
VARIABLE = "STANDIN_API_KEY"
MADE_UP = "not-a-key"
LIST = "/v1/models"
AGENT = "poisson-tasks test --agent 'python my_agent.py'"


@pytest.fixture
def server() -> Iterator[FakeServer]:
    made = FakeServer().route(LIST, 200, {"data": [{"id": "desk-1"}]})
    yield made
    made.close()


def _call(argv: Sequence[str], monkeypatch: pytest.MonkeyPatch, stdin: Any = None) -> Ran:
    return invoke(list(argv), prog=PROG, monkeypatch=monkeypatch, stdin=stdin or NoStdin())


def _init(server: FakeServer, *more: str, model: str = "desk-1") -> list[str]:
    return ["init", "--provider", "openai-compatible", "--base-url", f"{server.url}/v1",
            "--api-key-env", VARIABLE, "--model", model, *more]


SMALL = ("--recipe", "custom", "--knob", "depth", "--levels", "1", "--tasks-per-level", "1",
         "--no-price")


def _row(out: str, label: str) -> str:
    """The printed line under `label`, without the mark in front of it."""
    found = nc.row(out, label)
    assert found is not None, out
    return found


# ---------------------------------------------------------------------------
# a model the provider does not have
# ---------------------------------------------------------------------------


def test_sp4_yes_writes_the_file_and_does_not_lead_to_a_run(
    server: FakeServer, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(VARIABLE, MADE_UP)
    ran = _call(_init(server, "--yes", *SMALL, model="dekk-1"), monkeypatch)
    assert ran.code == 0 and (world.work / "tasks.toml").is_file(), ran
    said = _row(ran.out, "key")
    assert "has no model named dekk-1" in said and "[model]" not in said, ran
    assert ("so poisson-tasks run refuses this file; run init again with --force and the name it "
            "has") in " ".join(ran.out.split()), ran
    assert next_commands(ran.out) == [], ran


def test_sp4_a_name_the_provider_has_leads_to_a_run(
    server: FakeServer, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(VARIABLE, MADE_UP)
    ran = _call(_init(server, "--yes", *SMALL), monkeypatch)
    assert ran.code == 0 and next_commands(ran.out) == ["poisson-tasks run"], ran


@pytest.mark.parametrize(("typed", "kept", "asked"), [
    (["desk-1"], "desk-1", 1), (["dsk-1", "desk-1"], "desk-1", 2), ([""], "dekk-1", 1)],
    ids=["the right name", "wrong again", "Enter keeps it"])
def test_sp4_the_questions_ask_for_the_name_again(
    typed: list[str], kept: str, asked: int, server: FakeServer, world: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(VARIABLE, MADE_UP)

    class Typed(Answers):
        """Enter at every question, and `typed` at the one for the name again."""

        def readline(self, size: int | None = -1) -> str:  # type: ignore[override]
            import sys
            frame = sys._getframe(1)
            while frame is not None and frame.f_code.co_name != "ask":
                frame = frame.f_back  # type: ignore[assignment]
            question = "" if frame is None else str(frame.f_locals["question"])
            if question.startswith("The model's name again"):
                self.reads += 1
                return typed[self.reads - 1] + "\n"
            return "\n"

    stdin = Typed()
    ran = _call(_init(server, *SMALL, model="dekk-1"), monkeypatch, stdin)
    assert ran.code == 0, ran
    assert stdin.reads == asked, ran
    assert f'name = "{kept}"' in (world.work / "tasks.toml").read_text(encoding="utf-8"), ran


# ---------------------------------------------------------------------------
# your own agent, or a model
# ---------------------------------------------------------------------------


@pytest.fixture
def own(world: World, monkeypatch: pytest.MonkeyPatch) -> Ran:
    """The accounts-payable tools set up for a model whose key is not set."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    (world.work / "tools.json").write_bytes(nc.PAYDESK.read_bytes())
    made = _call(nc.init_argv("--recipe", "custom", "--knob", "faults", "--levels", "1", tasks=1),
                 monkeypatch)
    assert made.code == 0, made
    return made


def test_sp5_init_ends_on_both_ways_on(own: Ran) -> None:
    assert next_commands(own.out) == [AGENT, "poisson-tasks run"], own


def test_sp5_doctor_is_ready_for_a_test_and_not_for_a_run(
    own: Ran, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = _call(["doctor", "--offline"], monkeypatch)
    assert (ran.code, ran.word) == (0, "ok"), ran
    assert ran.first == ("ok  this environment is ready to test your own agent on tasks.toml, and "
                         "not yet to run a model on it: the key line says why"), ran
    assert _row(ran.out, "agent").startswith("poisson-tasks test runs your own agent"), ran
    assert "not yet: the key" in ran.out, ran
    held = strict_json(_call(["doctor", "--offline", "--json"], monkeypatch).out)
    assert held["ready_to"] == {"test": True, "run": False}
    assert held["ready"] is True and held["verdict"] == "ok"


def test_sp5_what_a_test_needs_still_makes_it_not_ready(
    own: Ran, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "tools.json").write_text("{", encoding="utf-8")
    ran = _call(["doctor", "--offline"], monkeypatch)
    assert (ran.code, ran.word) == (4, "not ready"), ran


def test_sp5_a_setting_only_a_model_run_refuses_does_not_hold_back_a_test(
    own: Ran, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """OpenAI takes this model's tool calls at no reasoning effort alone.  `test` calls no model."""
    path = world.work / "tasks.toml"
    text = re.sub(r'(?m)^name = "gpt[^"]*"', 'name = "gpt-6-luna"', path.read_text("utf-8"))
    text = re.sub(r'(?m)^reasoning_effort = .*$', 'reasoning_effort = "low"', text)
    path.write_text(text, encoding="utf-8")
    for key in (None, MADE_UP):
        if key is not None:
            monkeypatch.setenv("OPENAI_API_KEY", key)
        ran = _call(["doctor"], monkeypatch)  # the endpoint is not asked: such a run is refused
        assert (ran.code, ran.word) == (0, "ok"), ran
        assert ran.first.endswith("not yet to run a model on it: the config line says why"), ran
        assert "gpt-6-luna" in _row(ran.out, "config"), ran
        held = strict_json(_call(["doctor", "--json"], monkeypatch).out)
        assert held["ready_to"] == {"test": True, "run": False}, held
        assert held["tools"], held


def test_sp6_on_the_built_in_tasks_it_names_what_works(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    made = _call(["init", *nc.QUIET], monkeypatch)
    assert made.code == 0 and next_commands(made.out) == ["poisson-tasks run"], made
    ran = _call(["doctor", "--offline"], monkeypatch)
    assert (ran.code, ran.word) == (4, "not ready"), ran
    assert ran.first == ("not ready  this environment cannot run tasks.toml yet: the key line says "
                         "why; generate, verify, serve and holdout work now"), ran
    assert "runs your own agent" not in ran.out, ran
    monkeypatch.setenv("OPENAI_API_KEY", MADE_UP)
    ready = _call(["doctor", "--offline"], monkeypatch)
    assert ("work now" in ready.out) is (ready.code == 4), ready
    monkeypatch.delenv("OPENAI_API_KEY")
    held = strict_json(_call(["doctor", "--offline", "--json"], monkeypatch).out)
    assert held["ready"] is False and "ready_to" not in held


# ---------------------------------------------------------------------------
# what the extra is for
# ---------------------------------------------------------------------------


def test_sp7_only_one_export_needs_verifiers(monkeypatch: pytest.MonkeyPatch) -> None:
    from poisson_tasks.cli import _doctor

    said = _doctor._without_verifiers()
    assert "run and export --to verifiers" in said and "run and export " + "need" not in said, said
    assert said.count("export") == 1, said


# ---------------------------------------------------------------------------
# no key yet
# ---------------------------------------------------------------------------


def test_sp8_init_says_that_setup_goes_on(
    server: FakeServer, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(VARIABLE, raising=False)
    for argv, stdin in ((_init(server, "--yes", *SMALL), None),
                        (_init(server, "--force", *SMALL), Answers())):
        ran = _call(argv, monkeypatch, stdin)
        said = " ".join((ran.out + ran.err).split())
        assert ran.code == 0 and "run again" not in said, ran
        assert f"{VARIABLE} is not set" in said, ran
        assert f"set it before poisson-tasks run (export {VARIABLE}=…)" in said, ran
        assert ("Setup goes on without it" in said) is (stdin is not None), ran


def test_sp8_a_run_keeps_its_own_words(
    server: FakeServer, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(VARIABLE, raising=False)
    assert _call(_init(server, "--yes", *SMALL), monkeypatch).code == 0
    ran = _call(["run"], monkeypatch)
    assert ran.err_lines[-1] == (f"error: {VARIABLE} is not set; set it in this shell (export "
                                 f"{VARIABLE}=…) and run again; nothing was spent"), ran


# ---------------------------------------------------------------------------
# a tool that was refused
# ---------------------------------------------------------------------------

READ = o2.read_tool("get_order", {"order_id": {"type": "string", "minLength": 1}}, ["order_id"])
WRITE = o2.write_tool("send_refund", {"order_id": {"type": "string", "minLength": 1},
                                      "amount": {"type": "integer"}}, ["order_id", "amount"])
LEDGER = o2.read_tool("get_ledger", {"day": {"type": "string"}}, ["day"])
ACME = Path(__file__).with_name("fixtures") / "o1" / "acme-mcp-tools-list.json"
WHY = "a tool Tasks refused: its argument schema uses oneOf"


def _with_a_refused_tool(world: World) -> None:
    ledger = json.loads(json.dumps(LEDGER))
    schema = next(value for value in ledger.values() if isinstance(value, dict)
                  and "properties" in value)
    schema["oneOf"] = [{"required": ["day"]}]
    (world.work / "tools.json").write_text(json.dumps({"tools": [READ, WRITE, ledger]}),
                                           encoding="utf-8")


OWN = ["init", *nc.QUIET, "--own-file", "tools.json", "--own-read", "get_order", "--own-write",
       "send_refund", "--recipe", "custom", "--knob", "faults", "--levels", "1",
       "--tasks-per-level", "1"]


@pytest.mark.parametrize("flag", ["--own-read", "--own-write"])
def test_sp9_init_says_it_was_refused_and_why(
    flag: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _with_a_refused_tool(world)
    ran = _call([*OWN, flag, "get_ledger"], monkeypatch)
    assert ran.code == 1 and not (world.work / "tasks.toml").exists(), ran
    assert f"tools.json: {flag} names get_ledger, {WHY}" in " ".join(ran.err.split()), ran
    assert "is not a tool of" not in ran.err


def _settings_that_name_it(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    _with_a_refused_tool(world)
    assert _call(OWN, monkeypatch).code == 0
    path = world.work / "tasks.toml"
    text = path.read_text(encoding="utf-8")
    assert 'read = ["get_order"]' in text, text
    path.write_text(text.replace('read = ["get_order"]', 'read = ["get_order", "get_ledger"]'),
                    encoding="utf-8")


def _says_it_was_refused(ran: Ran, code: int) -> None:
    said = " ".join((ran.out + ran.err).split())
    assert ran.code == code and f"[own] read names get_ledger, {WHY}" in said, ran
    assert "is not a tool of" not in said, ran


@pytest.mark.parametrize(("argv", "code"), [(["generate"], 1), (["doctor", "--offline"], 4)],
                         ids=["generate", "doctor"])
def test_sp9_so_does_what_reads_the_settings(
    argv: list[str], code: int, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _settings_that_name_it(world, monkeypatch)
    _says_it_was_refused(_call(argv, monkeypatch), code)


def test_sp9_so_does_a_run(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    _settings_that_name_it(world, monkeypatch)
    _says_it_was_refused(_call(["run", "--dry-run", "--offline"], monkeypatch), 1)


def test_sp9_a_name_the_file_does_not_have_keeps_its_words(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    _with_a_refused_tool(world)
    ran = _call([*OWN, "--own-read", "get_nothing"], monkeypatch)
    assert ran.code == 1 and "'get_nothing' is not a tool of the set" in ran.err, ran


FLOW = "get_order.order_id:refund_order.order_id"
NAMED = {
    "read": ("get_order", ["--own-read", "get_order"]),
    "write": ("refund_order", ["--own-write", "refund_order"]),
    "intents": ("refund_order", ["--own-intent", "refund_order=refund a customer's order"]),
    "flow": ("get_order", ["--own-flow", FLOW]),
    "flow, into it": ("refund_order", ["--own-flow", FLOW]),
}
"""Each setting of `[own]` that names a tool: the tool, and the flag that names it."""
ACME_INIT = ["init", *nc.QUIET, "--own-file", "tools.json", "--recipe", "custom", "--knob",
             "faults", "--levels", "1", "--tasks-per-level", "1"]


def _acme(world: World, change: Any) -> None:
    held = json.loads(ACME.read_text(encoding="utf-8"))
    change(held["tools"])
    (world.work / "tools.json").write_text(json.dumps(held), encoding="utf-8")


def _named(tools: list[dict[str, Any]], name: str) -> dict[str, Any]:
    return next(tool for tool in tools if tool["name"] == name)


@pytest.mark.parametrize("setting", list(NAMED))
def test_sp9_a_name_given_twice_is_taken_by_its_first_tool(
    setting: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    name, flags = NAMED[setting]
    _acme(world, lambda tools: tools.append(dict(_named(tools, name))))
    ran = _call([*ACME_INIT, *flags], monkeypatch)
    assert ran.code == 0, ran
    assert f"{name}: refused, its name repeats an earlier tool's" in " ".join(ran.err.split()), ran
    assert name in (world.work / "tasks.toml").read_text(encoding="utf-8")
    for argv in (["doctor", "--offline"], ["generate"]):
        ran = _call(argv, monkeypatch)
        assert ran.code == 0 and "a tool Tasks refused" not in ran.out + ran.err, ran


@pytest.mark.parametrize("setting", list(NAMED))
def test_sp9_a_refused_name_that_is_not_in_the_set_is_refused_under_every_setting(
    setting: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    name, flags = NAMED[setting]
    _acme(world, lambda tools: _named(tools, name)["inputSchema"].update(
        oneOf=[{"required": ["order_id"]}]))
    ran = _call([*ACME_INIT, *flags], monkeypatch)
    assert ran.code == 1 and not (world.work / "tasks.toml").exists(), ran
    assert f"tools.json: {flags[0]} names {name}, {WHY}" in " ".join(ran.err.split()), ran
