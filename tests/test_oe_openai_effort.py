"""OpenAI models whose tool calls are taken at one reasoning effort, or at none at all.

A run sends every episode through Chat Completions with function tools.  OpenAI's pages, read on
2026-12-24, say from which models that interface takes them (`AT_NONE`, `NEVER`), and OpenAI
answers every other request with a 400.  `init` wrote `reasoning_effort = "low"` for all of them,
so the first run the README gives was refused on every call.

Held here:
- **what `init` writes**: `"none"` for each model of `AT_NONE`, by flags and by the questions, with
  a `decoding` row that says so; a flag still sets any value; every other model and provider keeps
  what it had; the one command that writes the file carries the effort;
- **a run OpenAI would refuse stops before it starts**: `doctor`, `run --dry-run` and `run` refuse
  it in one line that names the setting, the model and the page, with a command that fixes the
  file, and send nothing.  Only at OpenAI's own address, and not for a run that is complete;
- **a model no table names**: when the first episodes all end in a 400 that names
  `reasoning_effort`, the stop gives the command that changes it.

"Nothing is sent" is counted, not assumed: `HTTPS_PROXY` names a server on loopback, every request
to api.openai.com goes to it first, and `test_the_counter_counts` shows it counts one.

`tests/fixtures/oe/tasks-0.5.0.toml` is the file 0.5.0, from PyPI, wrote for
`init --yes --no-check-key --provider openai --recipe first-look`.
"""

from __future__ import annotations

import json
import re
import shlex
import socketserver
import threading
import tomllib
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from tests.fd3_support import KEY, KEY_VAR, harness_env, needs_uv
from tests.fd5_support import (
    Answers,
    World,
    config,
    error_lines,
    fixture_flags,
    invoke,
    next_commands,
    strict_json,
    strip_prog,
    verdict_lines,
    world,
    write_config,
)
from tests.fixtures.model_server import FixtureModel

__all__ = ["harness_env", "world"]

PROG = "poisson-tasks"
REPO = Path(__file__).resolve().parents[1]
OLD_FILE = Path(__file__).with_name("fixtures") / "oe" / "tasks-0.5.0.toml"
QUIET = ["--yes", "--no-fetch", "--no-check-key"]
NOT_SENT = "not sent"
OPENAI = "https://api.openai.com/v1"

AT_NONE: dict[str, str] = {
    "gpt-6-luna": "medium",
    "gpt-6-sol": "medium",
    "gpt-5.6": "medium",
    "gpt-5.6-sol": "medium",
    "gpt-5.6-terra": "medium",
    "gpt-5.6-luna": "medium",
    "gpt-5.5": "medium",
    "gpt-5.5-2026-04-23": "medium",
    "gpt-5.4": "none",
    "gpt-5.4-2026-03-05": "none",
    "gpt-5.4-mini": "none",
    "gpt-5.4-mini-2026-03-17": "none",
    "gpt-5.4-nano": "none",
    "gpt-5.4-nano-2026-03-17": "none",
}
"""The models whose tool calls Chat Completions takes at `none` and at no other effort, each with
the effort it runs at when none is sent."""
NEVER = (
    "gpt-6-astra", "gpt-6.1-sol", "gpt-6.1-terra", "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.3-astra",
    "gpt-6-cyber", "gpt-6.2-cyber", "gpt-5.6-cyber", "gpt-5.5-pro", "gpt-5.5-pro-2026-04-23",
    "gpt-5.4-pro", "gpt-5.4-pro-2026-03-05",
)
"""The models whose tool calls it takes at no effort."""
UNPLACED = ("gpt-5.2", "gpt-4.1", "gpt-6-luna-next", "o3")
"""OpenAI models no page read says either of, and a name that only starts like one."""

PAGE = re.compile(r"developers\.openai\.com/api/docs/\S+, read \d{4}-\d\d-\d\d")


def file_of(world: World) -> dict[str, Any]:
    return tomllib.loads((world.work / "tasks.toml").read_text(encoding="utf-8"))


def rows(out: str, label: str) -> list[str]:
    return [" ".join(line.split()) for line in out.splitlines()
            if line.strip().startswith(label + " ")]


def wrote(world: World, *flags: str) -> None:
    write_config(world.work / "tasks.toml", ["--recipe", "first-look", *flags])


# ---------------------------------------------------------------------------
# what `init` writes
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("model", list(AT_NONE))
def test_init_writes_none_for_each_model_and_says_so(
    model: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = invoke(["init", *QUIET, "--provider", "openai", "--model", model], prog=PROG,
                 monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    decoding = file_of(world)["decoding"]
    assert decoding == {"temperature": 1.0, "top_p": 1.0, "reasoning_effort": "none",
                        "max_tokens": 2048}
    said = rows(ran.out, "decoding")
    assert len(said) == 1, ran
    assert model in said[0] and '"none"' in said[0] and "no reasoning" in said[0], said
    assert NOT_SENT not in ran.out + ran.err
    assert next_commands(ran.out) == [f"{PROG} run"]


def test_init_with_no_flags_writes_none(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    ran = invoke(["init", *QUIET], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    made = file_of(world)
    assert (made["model"]["name"], made["decoding"]["reasoning_effort"]) == ("gpt-6-luna", "none")


@pytest.mark.parametrize("model", ["", "gpt-6-sol"], ids=["the default", "gpt-6-sol"])
def test_the_questions_write_the_same_file_as_the_flags(
    model: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Enter at every question but the third, the model's name."""
    asked = invoke(["init", "--no-check-key"], prog=PROG, monkeypatch=monkeypatch,
                   stdin=Answers(["", "", model]))
    assert asked.code == 0, asked
    by_questions = (world.work / "tasks.toml").read_bytes()
    assert file_of(world)["decoding"]["reasoning_effort"] == "none"
    assert len(rows(asked.out, "decoding")) == 1, asked
    named = ["--model", model] if model else []
    given = invoke(["init", *QUIET, "--force", *named], prog=PROG, monkeypatch=monkeypatch)
    assert given.code == 0, given
    assert (world.work / "tasks.toml").read_bytes() == by_questions


@pytest.mark.parametrize("effort", ["low", "high", NOT_SENT])
def test_a_flag_sets_any_effort_and_init_says_a_run_would_be_refused(
    effort: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = invoke(["init", *QUIET, "--reasoning-effort", effort], prog=PROG,
                 monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    assert file_of(world)["decoding"]["reasoning_effort"] == effort
    said = " ".join(rows(ran.out, "decoding"))
    assert "refused" in said and "gpt-6-luna" in said and '"none"' in said, ran
    assert "no reasoning" not in said, said
    assert f"{PROG} run" not in next_commands(ran.out), ran
    fix = strip_prog(shlex.split(next_commands(ran.out)[0]), PROG)
    assert invoke(fix, prog=PROG, monkeypatch=monkeypatch).code == 0
    assert file_of(world)["decoding"]["reasoning_effort"] == "none"


def test_a_model_whose_default_effort_is_none_may_leave_it_unsent(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    for model, unsent in AT_NONE.items():
        wrote(world, "--model", model, "--no-price", "--reasoning-effort", NOT_SENT)
        ran = invoke(["doctor", "--offline"], prog=PROG, monkeypatch=monkeypatch)
        refused = [row for row in rows(ran.out, "config") if "reasoning_effort" in row]
        assert bool(refused) == (unsent != "none"), (model, ran)


@pytest.mark.parametrize("model", NEVER)
def test_init_keeps_the_effort_of_a_model_that_takes_no_tool_calls_and_says_so(
    model: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = invoke(["init", *QUIET, "--model", model], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    assert file_of(world)["decoding"]["reasoning_effort"] == "low"
    said = " ".join(rows(ran.out, "model"))
    assert "refused" in said and model in said and "no tool calls" in said, ran
    assert next_commands(ran.out) == [f"{PROG} init --force"], ran


@pytest.mark.parametrize("flags", [
    *(["--provider", "openai", "--model", name] for name in UNPLACED),
    ["--provider", "ollama"],
    ["--provider", "ollama", "--model", "gpt-6-luna"],
    ["--provider", "vllm", "--model", "gpt-6-luna"],
    ["--provider", "openai-compatible", "--model", "gpt-6-luna", "--base-url",
     "https://x.example/v1", "--api-key-env", "X_API_KEY", "--no-price"],
], ids=lambda flags: " ".join(flags[1:4:2]))
def test_every_other_model_and_provider_keeps_low_and_says_nothing(
    flags: list[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = invoke(["init", *QUIET, *flags], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    assert file_of(world)["decoding"] == {"temperature": 1.0, "top_p": 1.0,
                                          "reasoning_effort": "low", "max_tokens": 2048}
    assert rows(ran.out, "decoding") == [], ran
    assert next_commands(ran.out) == [f"{PROG} run"]


def test_anthropic_is_as_it_was(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    ran = invoke(["init", *QUIET, "--provider", "anthropic", "--model", "claude-haiku-5-5"],
                 prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    decoding = file_of(world)["decoding"]
    assert (decoding["top_p"], decoding["reasoning_effort"]) == (NOT_SENT, NOT_SENT)
    assert rows(ran.out, "decoding") == [
        "decoding top_p and the reasoning effort are not sent with a model call, so the model runs "
        "at its own default for each; [decoding] in the file sets them"]


def test_openai_named_by_its_address_is_openai(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = invoke(["init", *QUIET, "--provider", "openai-compatible", "--model", "gpt-6-luna",
                  "--base-url", OPENAI, "--api-key-env", "OPENAI_API_KEY", "--no-price"],
                 prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    assert file_of(world)["decoding"]["reasoning_effort"] == "none"


def test_the_one_command_that_writes_the_file_carries_the_effort(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert invoke(["init", *QUIET], prog=PROG, monkeypatch=monkeypatch).code == 0
    first = (world.work / "tasks.toml").read_bytes()
    shown = strict_json(invoke(["doctor", "--show-command", "--json"], prog=PROG,
                               monkeypatch=monkeypatch).out)["command"]
    assert shown[shown.index("--reasoning-effort") + 1] == "none"
    (world.work / "tasks.toml").unlink()
    again = invoke([*strip_prog(shown, PROG), "--no-check-key"], prog=PROG,
                   monkeypatch=monkeypatch)
    assert again.code == 0, again
    assert (world.work / "tasks.toml").read_bytes() == first


def test_the_one_command_is_still_shown_for_a_file_a_run_refuses(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "tasks.toml").write_bytes(OLD_FILE.read_bytes())
    ran = invoke(["doctor", "--show-command", "--json"], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    command = strict_json(ran.out)["command"]
    assert command[command.index("--reasoning-effort") + 1] == "low"


def test_the_payments_set_names_the_effort_init_writes(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    held = tomllib.loads((REPO / "sets/payments-back-office/tasks.toml").read_text("utf-8"))
    assert held["model"]["name"] == "gpt-6-luna"
    assert invoke(["init", *QUIET], prog=PROG, monkeypatch=monkeypatch).code == 0
    assert held["decoding"] == file_of(world)["decoding"]


# ---------------------------------------------------------------------------
# a run OpenAI would refuse stops before it starts
# ---------------------------------------------------------------------------


class Counter:
    """A proxy on loopback that counts the connections made to it and answers each with a 502."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        asked = self.asked

        class Handler(socketserver.StreamRequestHandler):
            def handle(self) -> None:
                asked.append(self.rfile.readline().decode("latin-1").strip())
                self.wfile.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")

        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def sent(world: World, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """The requests that left for OpenAI, with a key set, so nothing but the refusal stops one."""
    counter = Counter()
    for name in ("HTTPS_PROXY", "https_proxy"):
        monkeypatch.setenv(name, counter.url)
    monkeypatch.setenv("OPENAI_API_KEY", KEY)
    try:
        yield counter.asked
    finally:
        counter.close()


REFUSED = [
    ("gpt-6-luna", "low"), ("gpt-6-luna", "max"), ("gpt-6-luna", NOT_SENT), ("gpt-6-sol", "high"),
    ("gpt-5.6-terra", NOT_SENT), ("gpt-5.5", "medium"), ("gpt-5.4-mini", "low"),
]
RUNS = {
    "a dry run": ["run", "--dry-run"],
    "an offline dry run": ["run", "--dry-run", "--offline"],
    "a run": ["run", "--yes"],
}


def held_effort(line: str, nexts: Sequence[str], model: str, effort: str) -> None:
    """The refusal's line is enough by itself: the setting, its value, the model, what to set, the
    page and its date; and the next command writes the effort that works."""
    assert "reasoning_effort" in line and f'"{effort}"' in line and f'"{NONE}"' in line, line
    assert re.search(rf"(?<![\w.-]){re.escape(model)}(?![\w-])", line), line
    assert "[decoding]" in line and "Chat Completions" in line and PAGE.search(line), line
    assert len(nexts) == 1, nexts
    words = shlex.split(nexts[0])
    assert words[1] == "init" and "--force" in words and "--yes" in words, words
    assert words[words.index("--reasoning-effort") + 1] == NONE, words


NONE = "none"


@pytest.mark.parametrize(("model", "effort"), REFUSED)
def test_doctor_is_not_ready_and_sends_nothing(
    model: str, effort: str, sent: list[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    wrote(world, "--model", model, "--no-price", "--reasoning-effort", effort)
    ran = invoke(["doctor"], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 4, ran
    assert verdict_lines(ran.out, "doctor")[0][0] == "not ready", ran
    row, = rows(ran.out, "config")
    held_effort(row, next_commands(ran.out), model, effort)
    assert sent == []


@pytest.mark.parametrize("how", list(RUNS))
@pytest.mark.parametrize(("model", "effort"), REFUSED)
def test_a_run_is_refused_and_sends_nothing(
    model: str, effort: str, how: str, sent: list[str], world: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wrote(world, "--model", model, "--no-price", "--reasoning-effort", effort)
    ran = invoke(RUNS[how], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 1 and ran.out == "", ran
    line, = error_lines(ran)
    held_effort(line, next_commands(ran.err), model, effort)
    assert sent == []
    assert not (world.work / "runs").exists()


@pytest.mark.parametrize("effort", ["low", NONE, NOT_SENT])
@pytest.mark.parametrize("model", NEVER)
def test_doctor_says_a_model_takes_no_tool_calls_at_any_effort(
    model: str, effort: str, sent: list[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    wrote(world, "--model", model, "--no-price", "--reasoning-effort", effort)
    ran = invoke(["doctor"], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 4, ran
    row, = rows(ran.out, "config")
    assert model in row and "no tool calls" in row and PAGE.search(row), row
    assert next_commands(ran.out) == [f"{PROG} init --force"], ran
    assert sent == []


@pytest.mark.parametrize("how", list(RUNS))
def test_a_run_of_a_model_that_takes_no_tool_calls_is_refused(
    how: str, sent: list[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    wrote(world, "--model", "gpt-6.3-astra", "--no-price")
    ran = invoke(RUNS[how], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 1 and ran.out == "", ran
    line, = error_lines(ran)
    assert "gpt-6.3-astra" in line and "no tool calls" in line and PAGE.search(line), line
    assert next_commands(ran.err) == [f"{PROG} init --force"], ran
    assert sent == []


def test_the_counter_counts(
    sent: list[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same file at the effort that works: `doctor` asks OpenAI about the key."""
    wrote(world)
    ran = invoke(["doctor"], prog=PROG, monkeypatch=monkeypatch)
    assert sent == ["CONNECT api.openai.com:443 HTTP/1.1"] or sent == [
        "CONNECT api.openai.com:443 HTTP/1.0"], (sent, ran)


def test_the_counter_counts_a_run(
    sent: list[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    wrote(world)
    ran = invoke(["run", "--dry-run"], prog=PROG, monkeypatch=monkeypatch)
    assert len(sent) == 1, (sent, ran)


def test_the_refusal_comes_before_a_key_that_is_not_set(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "tasks.toml").write_bytes(OLD_FILE.read_bytes())
    ran = invoke(["run", "--yes"], prog=PROG, monkeypatch=monkeypatch)
    line, = error_lines(ran)
    held_effort(line, next_commands(ran.err), "gpt-6-luna", "low")


def test_the_file_0_5_0_wrote_is_refused_by_doctor_and_the_next_command_fixes_it(
    sent: list[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = world.work / "tasks.toml"
    path.write_bytes(OLD_FILE.read_bytes())
    ran = invoke(["doctor", "--json"], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 4, ran
    said = strict_json(ran.out)
    assert said["checks"]["config"]["status"] == "bad"
    held_effort(said["checks"]["config"]["text"], said["next"], "gpt-6-luna", "low")
    assert sent == []
    fixed = invoke([*strip_prog(shlex.split(said["next"][0]), PROG), "--no-check-key"], prog=PROG,
                   monkeypatch=monkeypatch)
    assert fixed.code == 0, fixed
    before = OLD_FILE.read_text(encoding="utf-8").splitlines()
    after = path.read_text(encoding="utf-8").splitlines()
    assert [(a, b) for a, b in zip(before, after, strict=True) if a != b] == [
        ('reasoning_effort = "low"', 'reasoning_effort = "none"')]
    assert (world.work / "tasks.toml.bak").read_bytes() == OLD_FILE.read_bytes()


@pytest.mark.parametrize("how", list(RUNS))
def test_the_file_0_5_0_wrote_is_refused_by_run(
    how: str, sent: list[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "tasks.toml").write_bytes(OLD_FILE.read_bytes())
    ran = invoke([*RUNS[how], "--json"], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 1, ran
    said = strict_json(ran.out)
    assert said["verdict"] == "refused"
    held_effort(said["sentence"], said["next"], "gpt-6-luna", "low")
    assert sent == []


def test_the_next_command_names_the_file_that_was_given(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    (world.work / "old.toml").write_bytes(OLD_FILE.read_bytes())
    ran = invoke(["doctor", "--offline", "--config", "old.toml"], prog=PROG,
                 monkeypatch=monkeypatch)
    words = shlex.split(next_commands(ran.out)[0])
    assert words[-2:] == ["--config", "old.toml"], words


def test_a_file_no_init_command_writes_is_refused_with_a_next_command(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A price and a cap in tokens alone: no `init` command writes that, so the line says what to
    set and the command checks the file again."""
    text = OLD_FILE.read_text(encoding="utf-8")
    text, count = re.subn(r"(?m)^spend_usd = .*\n# tokens = ", "tokens = ", text)
    assert count == 1
    (world.work / "tasks.toml").write_text(text, encoding="utf-8")
    ran = invoke(["doctor", "--offline"], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 4, ran
    row, = rows(ran.out, "config")
    assert "[decoding] reasoning_effort" in row and '"none"' in row, row
    assert next_commands(ran.out) == [f"{PROG} doctor"], ran


ELSEWHERE = {
    "loopback": "http://127.0.0.1:9/v1",
    "another provider": "https://models.example/v1",
    "a name that ends like it": "https://api.openai.com.example/v1",
    "a name that starts like it": "https://notapi.openai.com/v1",
    "the address in the path": "https://models.example/api.openai.com/v1",
}


@pytest.mark.parametrize("where", list(ELSEWHERE))
@pytest.mark.parametrize("model", ["gpt-6-luna", "gpt-6.3-astra"])
def test_the_same_name_at_another_address_is_not_refused(
    model: str, where: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    wrote(world, "--provider", "openai-compatible", "--model", model, "--base-url",
          ELSEWHERE[where], "--api-key-env", KEY_VAR, "--no-price", "--reasoning-effort", "low")
    ran = invoke(["doctor", "--offline"], prog=PROG, monkeypatch=monkeypatch)
    row, = rows(ran.out, "config")
    assert f"against {model}" in row and "Chat Completions" not in ran.out, ran


@pytest.mark.parametrize("model", ["gpt-6-luna", "gpt-6.3-astra"])
def test_a_dry_run_at_another_address_shows_its_plan(
    model: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    wrote(world, "--model", model, "--base-url", ELSEWHERE["loopback"], "--no-price",
          "--reasoning-effort", "low")
    ran = invoke(["run", "--dry-run", "--offline"], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    assert verdict_lines(ran.out, "run")[0][0] == "plan"


@pytest.mark.parametrize("address", [
    "https://us.api.openai.com/v1", "https://eu.api.openai.com/v1", "https://API.OpenAI.com/v1",
    "https://api.openai.com:443/v1/"])
def test_openais_regional_addresses_and_other_spellings_are_openai(
    address: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    wrote(world, "--base-url", address, "--reasoning-effort", "low")
    ran = invoke(["doctor", "--offline"], prog=PROG, monkeypatch=monkeypatch)
    row, = rows(ran.out, "config")
    assert ran.code == 4 and "[decoding] reasoning_effort" in row, ran


def test_a_model_no_page_places_is_not_refused(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    for model in UNPLACED:
        wrote(world, "--model", model, "--no-price", "--reasoning-effort", "low")
        ran = invoke(["doctor", "--offline"], prog=PROG, monkeypatch=monkeypatch)
        row, = rows(ran.out, "config")
        assert f"against {model}" in row, (model, ran)


def test_a_complete_run_still_reports_itself(
    sent: list[str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing is left to send, so there is nothing to refuse."""
    from poisson_tasks import runs

    wrote(world, "--reasoning-effort", "low")
    plan = config().resolve_plan(config().load_config(world.work / "tasks.toml"))
    folder = runs.find_run(plan, world.work / "runs")
    monkeypatch.setattr(runs, "find_run", lambda *a, **k: runs.RunFolder(
        path=folder.path, name=folder.name, status="complete"))
    ran = invoke(["run", "--yes"], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    assert verdict_lines(ran.out, "run")[-1][0] == "done"
    assert sent == []


# ---------------------------------------------------------------------------
# a model no table names
# ---------------------------------------------------------------------------

CONFLICT = (
    "On this model, function tools conflict with the requested 'reasoning_effort' in Chat "
    "Completions. To disable reasoning in Chat, set 'reasoning_effort' to 'none'."
)
"""What OpenAI answered gpt-6-luna at `low` on 2026-12-24, its first two sentences."""
UNSUPPORTED = (
    "Unsupported value: 'reasoning_effort' does not support 'none' with this model. Supported "
    "values are: 'low', 'medium', and 'high'."
)
UNKNOWN = "Unrecognized request argument supplied: reasoning_effort"


class Refusing(FixtureModel):
    """The fixture model, answering every completion with one error."""

    answer: tuple[int, str] = (400, CONFLICT)

    def _answer(self, body: Mapping[str, Any], key: str) -> tuple[int, dict[str, Any]]:
        status, message = self.answer
        return status, {"error": {"message": message, "type": "invalid_request_error",
                                  "param": None, "code": None}}


STOPS: dict[str, tuple[int, str, str, str | None]] = {
    "low, told to set none": (400, CONFLICT, "low", "none"),
    "unsent, told to set none": (400, CONFLICT, NOT_SENT, "none"),
    "none, not taken": (400, UNSUPPORTED, "none", NOT_SENT),
    "low, not a field it knows": (400, UNKNOWN, "low", NOT_SENT),
    "another 400": (400, "The request is not valid.", "low", None),
    "a 500 that names it": (500, CONFLICT, "low", None),
    "a 500 that names it and a 400": (500, "Upstream said 400: " + CONFLICT, "low", None),
}


@needs_uv
@pytest.mark.parametrize("case", list(STOPS))
def test_the_stop_names_the_command_that_changes_the_effort(
    case: str, harness_env: Path, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    status, message, effort, to = STOPS[case]
    model = Refusing(slow_seconds=1.0)
    model.answer = (status, message)
    model.start()
    try:
        write_config(world.work / "tasks.toml", fixture_flags(
            model.base_url, tasks_per_level=5, concurrency=1,
            extra=["--reasoning-effort", effort]))
        ran = invoke(["run", "--yes"], prog=PROG, monkeypatch=monkeypatch)
    finally:
        model.close()
    assert ran.code == 3, ran
    word, sentence = verdict_lines(ran.out, "run")[-1]
    assert word == "stopped" and message.split(".")[0] in sentence, ran
    nexts = next_commands(ran.out)
    if to is None:
        assert nexts == [], ran
        return
    words = shlex.split(nexts[0])
    assert len(nexts) == 1 and words[1] == "init" and "--force" in words, ran
    assert words[words.index("--reasoning-effort") + 1] == to, ran
    fixed = invoke([*strip_prog(words, PROG), "--no-check-key"], prog=PROG,
                   monkeypatch=monkeypatch)
    assert fixed.code == 0, fixed
    assert file_of(world)["decoding"]["reasoning_effort"] == to


# ---------------------------------------------------------------------------
# the docs
# ---------------------------------------------------------------------------


def paragraphs(name: str) -> list[str]:
    text = (REPO / name).read_text(encoding="utf-8")
    return [" ".join(block.split()) for block in text.split("\n\n")]


def test_the_settings_page_gives_the_default_the_reason_and_the_refusal() -> None:
    held = [block for block in paragraphs("docs/config.md")
            if "gpt-6-luna" in block and "Chat Completions" in block and "```" not in block]
    assert len(held) == 1, held
    for words in ('reasoning_effort = "none"', "no reasoning", "`doctor`", "`run`", "refuse"):
        assert words in held[0], words


def test_the_page_before_a_run_says_the_default_run_has_no_reasoning() -> None:
    assert any("gpt-6-luna" in block and "no reasoning" in block
               for block in paragraphs("docs/before-a-run.md"))


def test_no_page_shows_the_effort_init_no_longer_writes() -> None:
    """A block of settings that names `gpt-6-luna` holds the effort `init` writes for it."""
    for page in [REPO / "README.md", *sorted((REPO / "docs").glob("*.md"))]:
        for block in re.findall(r"```toml\n(.*?)```", page.read_text(encoding="utf-8"), re.S):
            if "gpt-6-luna" in block and "reasoning_effort" in block:
                assert 'reasoning_effort = "none"' in block, page.name


def test_the_changelog_says_it() -> None:
    text = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
    entry = text[text.index("## 0.6.0"):text.index("## 0.5.0")]
    assert "reasoning_effort" in entry and "gpt-6-luna" in entry
    assert json.dumps("none") in entry
