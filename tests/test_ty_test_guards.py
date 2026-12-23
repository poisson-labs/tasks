"""`poisson-tasks test` against the rules every part of the release keeps (TY0.2 to TY0.4), and the
pages that document it.

- **TY0.2** The plain install runs `test`: with `verifiers` blocked from import, the command runs a
  made-up agent and the example agent to their verdicts, and nothing tries to import `verifiers`.
- **TY0.3** `poisson-tasks --help` lists ten verbs, `test` among them, and each of `test`'s
  options states its default, or that it has none; the defaults are the ones the options' table
  gives, read from the help and from the plan, never by waiting them out.
- **TY0.4** Without the tokenizer file, `test` exits 1 with the `doctor --fix --yes` next step and
  starts no agent.

**The pages.**  `docs/own-tools.md` has a section "Test your own agent" with a block the docs check
runs (the example agent through `test`), and names `serve` with an MCP client, the pytest route,
what simulated tools do not show, `--attempts 3 --require 0.9`, containers and keys;
`docs/commands.md` says ten verbs and names `test` in exit 4's row; the README says ten verbs and
"Test your own agent on them: `poisson-tasks test --agent CMD`".  The help blocks, the schemas and
the words on `docs/commands.md`, and `agent_example` in `docs/python.md`'s table of examples, are
held by the tests that already hold them for every verb and example (retrofitted for `test`).

TY0.1 (the three hashes, the task ids, the fourteen hashed modules and that none of them imports
`agent_report` or `agent_example`) is held by `tests/test_ty_guards.py`, frozen with the first pair.
"""

from __future__ import annotations

import re
import shlex
import sys
from pathlib import Path

import pytest

from tests.fd5_support import World, bare_package, error_lines, fresh, next_commands, world
from tests.ty_support import call
from tests.ty_test_support import (
    AGENT,
    PROG,
    REPO,
    SCHEMA,
    Script,
    folder,
    passes,
    plan,
    report_of,
    run_test,
    the_run,
)

__all__ = ["bare_package", "world"]

VERBS = ("init", "generate", "run", "card", "verify", "serve", "test", "export", "holdout",
         "doctor")
"""The ten verbs after `test` joins, in the order the help lists them."""

OPTIONS = ("--agent", "--attempts", "--require", "--timeout", "--jobs", "--arm",
           "--tasks-per-level", "--seeds", "--dry-run", "--out", "--junit", "--force", "--config",
           "--json", "--plain", "--debug")
"""`test`'s options: the table of the options, and the four every verb takes."""

DEFAULTS = {"--attempts": "1", "--require": "1", "--timeout": "300", "--jobs": "1"}
"""The options' table's numbers, as the help must state them."""


# ---------------------------------------------------------------------------
# TY0.2: the plain install is enough
# ---------------------------------------------------------------------------


def test_ty0_2_test_runs_an_agent_to_its_verdict_with_verifiers_blocked(world: World) -> None:
    folder(world, per_arm=1)
    script = Script(world)
    for planned in plan(world):
        script.on(planned, passes(planned.bundle))
    done = run_test(["--agent", script.command()], world, block_verifiers=True)
    assert done.code == 0, done
    assert [event for event in done.events if event[0] == "import verifiers"] == []
    assert [e["label"] for e in report_of(the_run(world))["episodes"]] == ["passed", "passed"]


def test_ty0_2_the_example_agent_runs_with_verifiers_blocked(world: World) -> None:
    folder(world, per_arm=1)
    log = world.tmp / "imports.jsonl"
    agent = shlex.join([sys.executable, str(AGENT), "--example-without-verifiers"])
    done = run_test(["--agent", agent], world, block_verifiers=True,
                    env={"TY_TEST_LOG": str(log)})
    assert done.code == 0, done
    assert not log.exists() or "import verifiers" not in log.read_text(encoding="utf-8")
    assert [e["label"] for e in report_of(the_run(world))["episodes"]] == ["passed", "passed"]


# ---------------------------------------------------------------------------
# TY0.3: the verbs, and test's help
# ---------------------------------------------------------------------------


def _listed_verbs(text: str) -> tuple[str, ...]:
    """The verbs the help's `commands:` section lists, in its order."""
    section = text.split("\ncommands:\n", 1)
    assert len(section) == 2, text
    return tuple(re.findall(r"^    ([a-z]+)\b", section[1], re.MULTILINE))


def test_ty0_3_the_help_lists_ten_verbs_with_test(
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
def test_ty0_3_each_of_tests_options_states_its_default(
    option: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = call(["test", "--help"], monkeypatch)
    assert ran.code == 0, ran
    shown = _option_help(ran.out, option)
    assert "(default: " in shown, shown
    if option in DEFAULTS:
        assert re.search(rf"\(default: {DEFAULTS[option]}\b", shown), shown
    if option == "--out":
        assert "test-runs" in shown, shown


def test_ty0_3_tests_help_gives_an_example_that_starts_with_the_command(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = call(["test", "--help"], monkeypatch)
    assert ran.code == 0, ran
    assert re.search(rf"^\s+{PROG} test --agent ", ran.out, re.MULTILINE), ran.out


def test_ty0_3_the_plan_shows_the_default_timeout_jobs_and_gate(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder(world)
    ran = call(["test", "--agent", "python my_agent.py", "--dry-run"], monkeypatch)
    assert ran.code == 0, ran
    flat = " ".join(ran.out.split())
    assert "python my_agent.py · 300 s timeout · 1 at a time" in flat, ran.out
    assert "every attempt must pass (--require 1)" in flat, ran.out


# ---------------------------------------------------------------------------
# TY0.4: without the tokenizer file
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("form", ["text", "--json", "--dry-run"])
def test_ty0_4_test_without_the_tokenizer_file_names_the_command_that_fetches_it(
    form: str, world: World, bare_package: Path
) -> None:
    folder(world, per_arm=1)
    script = Script(world)
    extra = [] if form == "text" else [form]
    done = fresh(["test", "--agent", script.command(), *extra], prog=PROG, world=world,
                 package_root=bare_package, job={"package_must_be": str(bare_package)},
                 timeout=120)
    assert done.code == 1, done
    assert len(error_lines(done)) == 1 and "tokenizer file" in error_lines(done)[0], done
    assert next_commands(done.err) == [f"{PROG} doctor --fix --yes"], done
    if form == "--json":
        assert f'"schema": "{SCHEMA}"' in done.out and '"refused"' in done.out, done.out
    else:
        assert done.out == "", done
    assert script.starts() == [] and not (world.work / "test-runs").exists()


# ---------------------------------------------------------------------------
# the pages
# ---------------------------------------------------------------------------


def _section(path: Path, title: str) -> str:
    lines = path.read_text(encoding="utf-8").splitlines()
    starts = [i for i, line in enumerate(lines)
              if line.startswith("#") and line.lstrip("#").strip() == title]
    assert len(starts) == 1, f"{path.name} has {len(starts)} sections named {title!r}"
    start = starts[0]
    level = len(lines[start]) - len(lines[start].lstrip("#"))
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("#")
                and len(lines[i]) - len(lines[i].lstrip("#")) <= level), len(lines))
    return "\n".join(lines[start + 1:end])


def test_ty_docs_own_tools_has_a_test_your_own_agent_section_that_the_docs_check_runs() -> None:
    text = _section(REPO / "docs" / "own-tools.md", "Test your own agent")
    blocks = re.findall(r"^<!-- docs-check: run -->\n```[a-z]*\n(.*?)^```", text,
                        re.DOTALL | re.MULTILINE)
    runs = [block for block in blocks if "test --agent" in block
            and "poisson_tasks.agent_example" in block]
    assert runs, "no block the docs check runs holds test --agent with the example agent"
    flat = " ".join(text.split())
    for words in ("--attempts 3 --require 0.9", "serve", "ToolSession", "pytest", "--junit",
                  "POISSON_TASKS_MCP_URL", "container", "environment"):
        assert words in flat, words


def test_ty_docs_the_readme_says_ten_verbs_and_shows_test() -> None:
    text = (REPO / "README.md").read_text(encoding="utf-8")
    assert "ten verbs" in text and "nine verbs" not in text
    assert "Test your own agent on them: `poisson-tasks test --agent CMD`" in " ".join(text.split())


def test_ty_docs_commands_md_names_ten_verbs_and_tests_exit_4() -> None:
    text = (REPO / "docs" / "commands.md").read_text(encoding="utf-8")
    assert "ten verbs" in text and "nine verbs" not in text
    exit_rows = [line for line in text.splitlines() if line.startswith("| 4 ")]
    assert exit_rows and all("`test`" in row for row in exit_rows), exit_rows
