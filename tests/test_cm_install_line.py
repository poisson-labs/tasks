"""The verifiers extra's install line, as every place that offers it prints it, frozen as tests.

`pip install "poisson-tasks[verifiers]"` cannot work where another package requires an `mcp` other
than 2.2.0 or an `openai` of 3 or later (the lab's environment): verifiers needs `mcp` 2.2.0 and
`openai` below 3, so pip either fails to resolve or puts another version under the other package.
And on Python 3.14 the extra brings no verifiers, so it installs nothing and the command refuses
again with the same line.  One function gives the line every place prints, from a module of its own
outside `cli` that imports only the standard library: the plain `pip` line where it works;
otherwise `uv tool install "poisson-tasks[verifiers]"`, with the sentence saying it goes in an
environment of its own; on Python 3.14 and later, first, the sentence that verifiers does not
install on this Python and `uv tool install --python 3.13 "poisson-tasks[verifiers]"`.

The places: `run` and `export --to verifiers` (and every verb's refusal of that kind), the
document `--json` prints for that refusal, `doctor`'s harness row, the calibration driver and the
knob probe, the three modules that need verifiers (`tests/test_cm_task_lines.py`, I3.1), and the
guided session's `replies` view.

- I8.1: beside `mcp` 2.3 and a distribution that requires `mcp>=2.3`, without verifiers, each place
  prints the own-environment line and never the `pip` line; exit codes as before (1, 1, 0 or 4,
  1; `replies` stays in the session);
- I8.2: in a plain environment, where only Tasks requires `mcp`, each prints the `pip` line, as
  at 0.4.4; so does an environment where another distribution asks for `mcp` only under an extra
  of its own (`anthropic`'s `mcp` extra), since nothing there requires it;
- I8.3: under `--json` the refusal document's `next` holds the same line as the text;
- I7.4u (refusal half): on Python 3.14 (faked), each place says verifiers does not install on
  Python 3.14 and gives the Python 3.13 line, never the `pip` line, beside `mcp` 2 or not;
- I8.6: `docs/python.md` and `docs/own-tools.md` each name
  `poisson_tasks.mcp_list.list_mcp_tools` as the route on either `mcp` major, and say
  `poisson_tasks.own.list_mcp_tools` works on `mcp` 1 only;
- I8.7: in the guided session, without verifiers, in a folder holding a finished run with its
  traces, `replies` typed, and chosen as a step (the replies a refused card was refused for),
  prints the two refusal lines, imports no `verifiers`, ends no session, and the prompt reads the
  next line; leaving then exits 0.  With verifiers the view is as it was (the existing session
  tests, rerun);
- I8.8: the line is written in one module outside `cli`, which imports only the standard library
  and which a fresh interpreter does not load for the own-tools generator, simulator and verdict;
  the `pip` line is written nowhere else but `cli/_common.py`'s `EXTRA_INSTALL`.

I8.4 (the MCP lister on both majors) is held by `tests/test_lr_mcp.py`'s `test_lr_13_` cases and
I8.5 by `tests/test_cm_frozen.py` (G2.1), rerun.  The environments are made in this process
(`tests/cm_support.py`), so these run on both installs.
"""

from __future__ import annotations

import ast
import contextlib
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.cm_support import (
    DOCS,
    EXTRA_ONLY,
    LAB,
    NOT_HERE,
    OWN_ENVIRONMENT_LINE,
    OWN_ENVIRONMENT_WORDS,
    PIP_LINE,
    PYTHON_313_LINE,
    REPO,
    distributions_view,
    does_not_install,
    no_verifiers,
    python_314,
    sentences,
)
from tests.fd5_support import (
    World,
    config,
    invoke,
    joined_lines,
    next_commands,
    strict_json,
    world,
)
from tests.fd9_support import Keys, home_blocks, in_session, steps_of

__all__ = ["world"]

PROG = "poisson-tasks"
FIXTURES = Path(__file__).with_name("fixtures")
ENVIRONMENTS = ("plain", "extra-only", "lab", "python-3.14", "python-3.14-beside-mcp-2")


@contextlib.contextmanager
def environment(name: str, site: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    """The named environment, without verifiers, for as long as the block runs."""
    stubs = {"plain": [], "extra-only": [EXTRA_ONLY], "lab": [LAB], "python-3.14": [],
             "python-3.14-beside-mcp-2": [LAB]}[name]
    with distributions_view(site, monkeypatch, stubs=stubs), no_verifiers() as blocked:
        if name.startswith("python-3.14"):
            with python_314(monkeypatch):
                yield blocked
        else:
            yield blocked


def expected(name: str, what: str) -> tuple[str | None, str, list[str], str]:
    """For `what` refused in environment `name`: the whole error sentence where it is fixed (else
    None), the words it starts with, words it must hold, and the install line."""
    start = f"{what} needs verifiers"
    if name.startswith("python-3.14"):
        return f"{start}, {does_not_install('3.14')}", start, [], PYTHON_313_LINE
    if name == "lab":
        return None, start, [OWN_ENVIRONMENT_WORDS], OWN_ENVIRONMENT_LINE
    return f"{start}, {NOT_HERE}", start, [], PIP_LINE


def _flat(text: str) -> str:
    return " ".join(text.split())


def error_sentences(err: str) -> list[str]:
    """Each `error:` line's sentence, with the lines a narrow terminal wrapped it onto joined,
    up to its `next:` line."""
    found: list[str] = []
    gathering: list[str] | None = None
    for line in joined_lines(err) + [""]:
        if line.startswith("error: "):
            if gathering is not None:
                found.append(" ".join(gathering))
            gathering = [line.removeprefix("error: ").strip()]
        elif gathering is not None and line.strip() and not line.strip().startswith("next:"):
            gathering.append(line.strip())
        elif gathering is not None:
            found.append(" ".join(gathering))
            gathering = None
    return found


def held_to(name: str, what: str, err: str, out: str = "") -> None:
    whole, start, holds, line = expected(name, what)
    errors = error_sentences(err)
    assert len(errors) == 1, err
    sentence = errors[0]
    assert sentence.startswith(start), sentence
    if whole is not None:
        assert sentence == whole, sentence
    for words in holds:
        assert words in _flat(sentence), sentence
    assert next_commands(err) == [line], err
    if line != PIP_LINE:
        assert PIP_LINE not in err + out, err + out


def _warm(argv: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    """The same call once on this Python, so every module it loads is loaded before
    `sys.version_info` is faked."""
    with monkeypatch.context() as patch, no_verifiers():
        invoke(argv, prog=PROG, monkeypatch=patch, check=False)


# ---------------------------------------------------------------------------
# run, export, and their --json document
# ---------------------------------------------------------------------------

VERBS = {"run": ["run", "--dry-run", "--offline"], "export --to verifiers": ["export", "--to",
                                                                              "verifiers"]}


@pytest.mark.parametrize("name", ENVIRONMENTS)
@pytest.mark.parametrize("what", list(VERBS))
def test_cm_i8_1_a_verb_that_needs_the_extra_names_the_line_that_works_here(
    what: str, name: str, world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _warm(VERBS[what], monkeypatch)
    with environment(name, tmp_path / "site", monkeypatch) as blocked:
        ran = invoke(VERBS[what], prog=PROG, monkeypatch=monkeypatch, check=False)
    assert ran.code == 1, ran
    assert ran.out == "", ran
    held_to(name, what, ran.err)
    assert blocked.attempts == [], blocked.attempts


@pytest.mark.parametrize("name", ENVIRONMENTS)
def test_cm_i8_3_the_json_refusal_carries_the_same_line(
    name: str, world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    argv = ["run", "--dry-run", "--offline", "--json"]
    _warm(argv, monkeypatch)
    with environment(name, tmp_path / "site", monkeypatch):
        ran = invoke(argv, prog=PROG, monkeypatch=monkeypatch, check=False)
    assert ran.code == 1, ran
    document = strict_json(ran.out)
    assert document["schema"] == "poisson-tasks.run/1" and document["verdict"] == "refused"
    whole, start, holds, line = expected(name, "run")
    assert document["next"] == [line], document
    assert document["sentence"] == error_sentences(ran.err)[0], (document, ran)
    held_to(name, "run", ran.err, ran.out)


# ---------------------------------------------------------------------------
# doctor's harness row
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", ENVIRONMENTS)
def test_cm_i8_1_doctors_harness_row_names_the_line_that_works_here(
    name: str, world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    made = config().config_from_init_args(["--tasks-per-level", "1"])
    (world.work / "tasks.toml").write_text(config().dump_config(made), encoding="utf-8")
    _warm(["doctor", "--offline"], monkeypatch)
    with environment(name, tmp_path / "site", monkeypatch):
        ran = invoke(["doctor", "--offline"], prog=PROG, monkeypatch=monkeypatch, check=False)
    assert ran.code in (0, 4), ran
    rows = [line for line in joined_lines(ran.out) if line.strip().startswith("harness")]
    assert len(rows) == 1, ran.out
    row = _flat(rows[0])
    _, _, holds, line = expected(name, "run")
    assert line in row, row
    if line != PIP_LINE:
        assert PIP_LINE not in ran.out + ran.err, ran
    if name.startswith("python-3.14"):
        assert does_not_install("3.14") in row, row
    for words in holds:
        assert words in row, row


# ---------------------------------------------------------------------------
# the calibration driver and the knob probe
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", ENVIRONMENTS)
def test_cm_i8_1_the_calibration_driver_names_the_line_that_works_here(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    from poisson_tasks import _driver_args

    program = "python -m poisson_tasks.calibration_run"
    with environment(name, tmp_path / "site", monkeypatch):
        with pytest.raises(SystemExit) as stopped:
            _driver_args.refuse_without_verifiers(program)
    assert stopped.value.code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    held_to(name, program, captured.err)


# ---------------------------------------------------------------------------
# the guided session's replies
# ---------------------------------------------------------------------------


def _folder_with_a_run(work: Path, *, refused: bool) -> Path:
    """Settings for depth at 1 and 3, and the stored 0.4.2 run beside them: finished, with its
    traces; with `refused`, its card is a refused card's (records and no artifact)."""
    made = config().config_from_init_args([
        "--recipe", "custom", "--knob", "depth", "--levels", "1,3", "--seeds",
        "13553586,27616517", "--model", "fixture-reference", "--base-url",
        "http://127.0.0.1:49914/v1", "--api-key-env", "FIXTURE_API_KEY"])
    (work / "tasks.toml").write_text(config().dump_config(made), encoding="utf-8")
    run = work / "runs" / "run-0.4.2"
    shutil.copytree(FIXTURES / "lr" / "run-0.4.2", run)
    assert (run / "depth-d1" / "traces.jsonl").is_file()
    if refused:
        (run / "card" / "artifact.json").unlink()
        (run / "card" / "card.md").unlink()
    return run


def _replies_refused(session: Any, name: str) -> None:
    assert session.code == 0, session
    assert session.keys.prompts == 2, session
    assert "an unexpected failure" not in session.text, session
    held_to(name, "replies", session.err, session.out)
    assert "Left the session." in session.out, session


@pytest.mark.parametrize("name", ["plain", "lab", "python-3.14"])
def test_cm_i8_7_replies_typed_without_verifiers_refuses_and_the_session_stays(
    name: str, world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _folder_with_a_run(world.work, refused=False)
    with monkeypatch.context() as patch, no_verifiers():
        in_session(Keys(["replies", "quit"]), patch)
    with environment(name, tmp_path / "site", monkeypatch) as blocked:
        session = in_session(Keys(["replies", "quit"]), monkeypatch)
    assert blocked.attempts == [], blocked.attempts
    _replies_refused(session, name)


@pytest.mark.parametrize("name", ["plain", "lab"])
def test_cm_i8_7_replies_chosen_as_a_step_without_verifiers_refuses_and_the_session_stays(
    name: str, world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _folder_with_a_run(world.work, refused=True)
    with environment(name, tmp_path / "site", monkeypatch) as blocked:
        session = in_session(Keys(["1", "quit"]), monkeypatch)
    steps = steps_of(home_blocks(session.out)[0])
    assert steps[0] == "replies", steps
    assert blocked.attempts == [], blocked.attempts
    _replies_refused(session, name)


# ---------------------------------------------------------------------------
# I8.6: the docs name the MCP lister for either major
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("page", ["python.md", "own-tools.md"])
def test_cm_i8_6_the_docs_name_the_lister_for_either_mcp_major(page: str) -> None:
    said = sentences((DOCS / page).read_text(encoding="utf-8"))
    route = [s for s in said if "poisson_tasks.mcp_list.list_mcp_tools" in s
             and ("either" in s or "both" in s)]
    assert route, f"{page} does not name poisson_tasks.mcp_list.list_mcp_tools for either major"
    old = [s for s in said if "poisson_tasks.own.list_mcp_tools" in s and "mcp 1" in s
           and "only" in s]
    assert old, f"{page} does not say poisson_tasks.own.list_mcp_tools works on mcp 1 only"


# ---------------------------------------------------------------------------
# I8.8: the line's own module
# ---------------------------------------------------------------------------

PACKAGE = REPO / "src" / "poisson_tasks"


def _modules_writing(text: str) -> list[Path]:
    return [path for path in sorted(PACKAGE.rglob("*.py"))
            if text in path.read_text(encoding="utf-8")]


def test_cm_i8_8_the_line_is_written_in_one_module_outside_cli_of_the_standard_library() -> None:
    writing = _modules_writing("uv tool install")
    assert len(writing) == 1, [str(p.relative_to(REPO)) for p in writing]
    (module,) = writing
    assert module.parent == PACKAGE, module
    assert "--python" in module.read_text(encoding="utf-8"), module
    tree = ast.parse(module.read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                imported.add("poisson_tasks")
            elif node.module:
                imported.add(node.module.split(".")[0])
    outside = sorted(name for name in imported
                     if name not in sys.stdlib_module_names and name != "__future__")
    assert outside == [], outside
    elsewhere = [str(p.relative_to(REPO)) for p in _modules_writing(PIP_LINE)
                 if p not in (module, PACKAGE / "cli" / "_common.py")]
    assert elsewhere == [], elsewhere


def test_cm_i8_8_the_generator_simulator_and_verdict_do_not_load_it() -> None:
    writing = _modules_writing("uv tool install")
    assert len(writing) == 1, [str(p.relative_to(REPO)) for p in writing]
    name = "poisson_tasks." + writing[0].stem
    code = ("import sys\n"
            "import poisson_tasks.own.generator, poisson_tasks.own.simulator, "
            "poisson_tasks.own.verdict\n"
            f"print({name!r} in sys.modules)\n")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          cwd=REPO, timeout=300, check=False)
    assert done.returncode == 0, done.stderr[-2000:]
    assert done.stdout.strip() == "False", done.stdout

