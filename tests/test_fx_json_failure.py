"""An unexpected failure under `--json` prints the command's document, verdict `stopped`.

Every other way a command ends under `--json` prints one JSON document on stdout; an unexpected
failure (exit 3, the traceback kept in a log file) printed nothing there.  It now prints the
verb's own document: its `schema`, the verdict `stopped` (the word every verb's closed list
already has), and as its `sentence` the words of the `error:` line, which names the log file.
The `error:` line on stderr stays as it was, and so does everything without `--json`.

- **JF.1** for each verb, a failure raised inside the verb under `--json` exits 3 and prints
  exactly one strict JSON document on stdout, first keys `schema`, `verdict`, `sentence`: the
  verb module's `SCHEMA`, `stopped`, and the text after `error: ` on stderr; no `next`, since the
  line has no `next:` lines.  Stderr is that one `error:` line, naming a log file that holds the
  traceback, and nothing else.
- **JF.2** without `--json` the same failure prints nothing on stdout, exits 3 and writes the same
  `error:` line, but for the log file's name, which is new on every call.
- **JF.3** `--debug` adds the traceback on stderr, never on stdout; stdout is still the one document.
- **JF.4** a failure raised deeper, inside the library a verb calls, prints the same document.
- **JF.5** a closed stdout is still quiet: a broken pipe under `--json` exits 0 and prints nothing.
- **JF.6** `docs/commands.md` says it: the `--json` paragraph names exit 3's document, and the
  sentence under the verdict table says `stopped` is also a stop after work started (exit 3).
"""

from __future__ import annotations

import errno
import importlib
import os
import re
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import (
    VERBS,
    World,
    config,
    error_lines,
    invoke,
    json_keys,
    patch_everywhere,
    prog,
    strict_json,
    world,
)

__all__ = ["prog", "world"]

REPO = Path(__file__).resolve().parents[1]
SENTINEL_TEXT = "an-unexpected-failure-for-the-json-test"

ARGV = {
    "init": ["init", "--yes", "--no-check-key", "--force"],
    "generate": ["generate", "--arm", "depth:d1", "--tasks-per-level", "1"],
    "run": ["run", "--dry-run", "--offline"],
    "card": ["card", "--published"],
    "verify": ["verify", "--arm", "depth:d1", "--task", "1", "--self-check"],
    "serve": ["serve", "--arm", "depth:d1", "--task", "1", "--http"],
    "test": ["test", "--agent", "true"],
    "export": ["export", "--to", "verifiers"],
    "holdout": ["holdout", "--test", "test.toml"],
    "doctor": ["doctor", "--offline"],
}
"""A command line for each verb; the verb's own function is replaced, so none of it runs."""

DEEP = {
    "init": ("poisson_tasks.config", "config_from_init_args"),
    "generate": ("poisson_tasks.tasks", "generate"),
    "card": ("poisson_tasks.cards", "recompute"),
    "verify": ("poisson_tasks.tasks", "verify"),
    "doctor": ("poisson_tasks.providers", "environment_report"),
}
"""A library function each verb reaches on its command line without the verifiers extra."""


def schema_of(verb: str) -> str:
    module = importlib.import_module(f"poisson_tasks.cli._{verb}")
    value: str = module.SCHEMA
    return value


def write_settings(world: World) -> None:
    made = config().config_from_init_args(["--tasks-per-level", "1"])
    (world.work / "tasks.toml").write_text(config().dump_config(made), encoding="utf-8")


def fail_inside(verb: str, monkeypatch: pytest.MonkeyPatch, error: BaseException) -> None:
    """The verb's own function raises `error` when the command calls it."""
    importlib.import_module("poisson_tasks.cli")
    module = importlib.import_module(f"poisson_tasks.cli._{verb}")

    def fails(*args: Any, **kwargs: Any) -> Any:
        raise error

    monkeypatch.setattr(module, verb, fails)


def logs_named(line: str) -> list[Path]:
    words = [word.rstrip(".;,)") for word in line.split()]
    return [Path(word) for word in words if os.path.isabs(word) and Path(word).is_file()]


def failure_line(ran: Any, prog: str) -> str:
    """The run's one `error:` line, checked for the unexpected failure's form; its text."""
    assert ran.code == 3, ran
    lines = error_lines(ran)
    assert len(lines) == 1, ran
    line = lines[0]
    assert line.startswith(f"error: an unexpected failure inside {prog} (RuntimeError); "), line
    logs = logs_named(line)
    assert len(logs) == 1, line
    held = logs[0].read_text(encoding="utf-8")
    assert "Traceback" in held and SENTINEL_TEXT in held, held
    return line


def the_document(ran: Any, verb: str, line: str) -> dict[str, Any]:
    """Stdout, whole, as the verb's one document carrying `line`."""
    assert ran.out.strip(), f"nothing on stdout\n{ran}"
    document = strict_json(ran.out)
    assert isinstance(document, dict), ran
    assert json_keys(ran.out)[:3] == ["schema", "verdict", "sentence"], ran
    assert document["schema"] == schema_of(verb), document
    assert document["verdict"] == "stopped", document
    assert document["sentence"] == line[len("error: "):], (document, line)
    assert "next" not in document, document
    return document


def without_log(line: str) -> str:
    return re.sub(r"\S*poisson-tasks-\S+\.log", "<log>", line)


@pytest.mark.parametrize("verb", VERBS)
def test_jf_1_under_json_an_unexpected_failure_prints_the_verbs_document_stopped(
    verb: str, prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_settings(world)
    fail_inside(verb, monkeypatch, RuntimeError(SENTINEL_TEXT))
    ran = invoke([*ARGV[verb], "--json"], prog=prog, monkeypatch=monkeypatch)
    line = failure_line(ran, prog)
    the_document(ran, verb, line)
    assert ran.err_lines == [line], ran
    assert "Traceback" not in ran.err + ran.out and SENTINEL_TEXT not in ran.err + ran.out, ran


@pytest.mark.parametrize("verb", VERBS)
def test_jf_2_without_json_stdout_stays_empty_and_the_error_line_is_the_same(
    verb: str, prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_settings(world)
    fail_inside(verb, monkeypatch, RuntimeError(SENTINEL_TEXT))
    plain = invoke(ARGV[verb], prog=prog, monkeypatch=monkeypatch)
    plain_line = failure_line(plain, prog)
    assert plain.out == "", plain
    assert plain.err_lines == [plain_line], plain
    under_json = invoke([*ARGV[verb], "--json"], prog=prog, monkeypatch=monkeypatch)
    json_line = failure_line(under_json, prog)
    assert without_log(json_line) == without_log(plain_line), (json_line, plain_line)


@pytest.mark.parametrize("verb", ["generate", "doctor"])
def test_jf_3_debug_prints_the_traceback_on_stderr_only(
    verb: str, prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_settings(world)
    fail_inside(verb, monkeypatch, RuntimeError(SENTINEL_TEXT))
    ran = invoke([*ARGV[verb], "--json", "--debug"], prog=prog, monkeypatch=monkeypatch)
    line = failure_line(ran, prog)
    the_document(ran, verb, line)
    assert "Traceback" in ran.err and SENTINEL_TEXT in ran.err, ran
    assert "Traceback" not in ran.out and SENTINEL_TEXT not in ran.out, ran


@pytest.mark.parametrize("verb", list(DEEP))
def test_jf_4_a_failure_inside_the_library_prints_the_same_document(
    verb: str, prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_settings(world)
    module, name = DEEP[verb]

    def fails(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError(SENTINEL_TEXT)

    importlib.import_module("poisson_tasks.cli")
    importlib.import_module(f"poisson_tasks.cli._{verb}")
    importlib.import_module(module)
    patch_everywhere(monkeypatch, module, name, fails)
    ran = invoke([*ARGV[verb], "--json"], prog=prog, monkeypatch=monkeypatch)
    line = failure_line(ran, prog)
    the_document(ran, verb, line)
    assert ran.err_lines == [line], ran


@pytest.mark.parametrize("error", [BrokenPipeError(errno.EPIPE, "Broken pipe"),
                                   OSError(errno.EPIPE, "Broken pipe")],
                         ids=["BrokenPipeError", "OSError-EPIPE"])
@pytest.mark.parametrize("verb", ["generate", "doctor"])
def test_jf_5_a_broken_pipe_under_json_still_exits_0_and_prints_nothing(
    verb: str, error: BaseException, prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_settings(world)
    fail_inside(verb, monkeypatch, error)
    ran = invoke([*ARGV[verb], "--json"], prog=prog, monkeypatch=monkeypatch, check=False)
    assert ran.code == 0, ran
    assert ran.out == "" and ran.err == "", ran


def _paragraph(text: str, start: str) -> str:
    for block in text.split("\n\n"):
        if block.startswith(start):
            return " ".join(block.split())
    raise AssertionError(f"no paragraph starting {start!r}")


def test_jf_6_the_commands_page_says_exit_3_prints_the_document_stopped() -> None:
    page = (REPO / "docs" / "commands.md").read_text(encoding="utf-8")
    under_json = _paragraph(page, "`--json` prints the result")
    assert "exit 3" in under_json and "`stopped`" in under_json, under_json
    assert "nothing on standard output" in under_json, under_json
    stopped = _paragraph(page, "`stopped` is")
    assert "exit 130" in stopped and "exit 3" in stopped, stopped
