"""`poisson-tasks serve` against the rules every part of the release keeps (TY0.2 to TY0.4).

- **TY0.2** The plain install runs `serve`: with `verifiers` blocked from import, it serves a task
  and its record is judged as on any install, and nothing tries to import `verifiers`.
- **TY0.3** `poisson-tasks --help` lists ten verbs, `serve` among them, and each of `serve`'s
  options states its default, or that it has none.
- **TY0.4** Without the tokenizer file, `serve` exits 1 with the `doctor --fix --yes` next step,
  however the task is named, and serves nothing.

TY0.1 (the three hashes, the task ids, the fourteen hashed modules and that none of them imports
`poisson_tasks.agent_server`) is held by `tests/test_ty_guards.py`, frozen with the first pair.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.fd5_support import World, bare_package, error_lines, fresh, next_commands, world
from tests.ty_serve_support import (
    PROG,
    Serving,
    call_of,
    client_http,
    folder,
    judged,
    plan_task,
    recorded_calls,
    reference,
)
from tests.ty_support import call

__all__ = ["bare_package", "world"]

VERBS = ("init", "generate", "run", "card", "verify", "serve", "test", "export", "holdout",
         "doctor")
"""The ten verbs once `test` joins after `serve`, in the order the help lists them."""

OPTIONS = ("--arm", "--task", "--seed", "--tasks", "--http", "--port", "--record", "--force",
           "--show-request", "--config", "--json", "--plain", "--debug")
"""`serve`'s options: the table of the options, and the four every verb takes."""


# ---------------------------------------------------------------------------
# TY0.2: the plain install is enough
# ---------------------------------------------------------------------------


def test_ty0_2_serve_answers_and_records_with_verifiers_blocked(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder(world)
    bundle = plan_task(world, "depth:d2", 1)
    record = world.work / "attempt.json"
    serving = Serving(["--arm", "depth:d2", "--task", "1", "--http", "--record", str(record)],
                      world, record=record, block_verifiers=True)

    async def body(session: object) -> list[dict[str, object]]:
        return [await call_of(session, name, arguments) for name, arguments in reference(bundle)]

    answers = client_http(serving.url(), body)
    ended = serving.end("SIGTERM")
    assert ended.code == 0, ended
    assert [answer["text"] for answer in answers] == list(bundle.reference_observations)
    assert recorded_calls(ended.record) == reference(bundle)
    assert [event for event in ended.events if event[0] == "import verifiers"] == []
    assert judged(world, monkeypatch, record, ["--arm", "depth:d2", "--task", "1"], "Done.") == (
        0, "passed")


# ---------------------------------------------------------------------------
# TY0.3: the verbs, and serve's help
# ---------------------------------------------------------------------------


def _listed_verbs(text: str) -> tuple[str, ...]:
    """The verbs the help's `commands:` section lists, in its order."""
    section = text.split("\ncommands:\n", 1)
    assert len(section) == 2, text
    return tuple(re.findall(r"^    ([a-z]+)\b", section[1], re.MULTILINE))


def test_ty0_3_the_help_lists_ten_verbs_with_serve(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = call(["--help"], monkeypatch)
    assert ran.code == 0, ran
    assert _listed_verbs(ran.out) == VERBS, ran.out


def _option_help(text: str, option: str) -> str:
    found = re.search(rf"^  {re.escape(option)}\b(.*?)(?=^  -|^\S|\Z)", text,
                      re.MULTILINE | re.DOTALL)
    assert found is not None, (option, text)
    return " ".join(found.group(0).split())


@pytest.mark.parametrize("option", OPTIONS)
def test_ty0_3_each_of_serves_options_states_its_default(
    option: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = call(["serve", "--help"], monkeypatch)
    assert ran.code == 0, ran
    assert "(default: " in _option_help(ran.out, option), _option_help(ran.out, option)


def test_ty0_3_serves_help_gives_an_example_that_starts_with_the_command(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = call(["serve", "--help"], monkeypatch)
    assert ran.code == 0, ran
    assert re.search(rf"^\s+{PROG} serve ", ran.out, re.MULTILINE), ran.out


# ---------------------------------------------------------------------------
# TY0.4: without the tokenizer file
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("how", ["--arm", "--tasks", "--arm --http"])
def test_ty0_4_serve_without_the_tokenizer_file_names_the_command_that_fetches_it(
    how: str, world: World, monkeypatch: pytest.MonkeyPatch, bare_package: Path
) -> None:
    folder(world)
    ran = call(["generate"], monkeypatch)
    assert ran.code == 0, ran
    named = (["--tasks", "tasks/depth-d1.jsonl", "--task", "1"] if how == "--tasks"
             else ["--arm", "depth:d1", "--task", "1"])
    extra = ["--http"] if how.endswith("--http") else []
    done = fresh(["serve", *named, *extra], prog=PROG, world=world, package_root=bare_package,
                 job={"package_must_be": str(bare_package)}, timeout=120)
    assert done.code == 1, done
    assert done.out == "", done
    assert len(error_lines(done)) == 1 and "tokenizer file" in error_lines(done)[0], done
    assert next_commands(done.err) == [f"{PROG} doctor --fix --yes"], done
