"""LR.19, LR.25 and LR.26: the docs say what this release changes, and hold to the code.

The invariants.
- **LR.19** `docs/commands.md`'s "Machine outputs" section lists every machine document's schema
  and each command's verdict words, and equals the code: every `--json` document's `SCHEMA`,
  `produced_by.json`'s, `poisson-tasks.artifact/1` and `poisson-tasks.tallies/1`; and per command
  the verdict words its result can carry (the literals of its module, `tasks.OUTCOMES` for
  `verify`, the answers of `card --compare`, `doctor`'s, `stopped` for an interrupt, and `refused`
  for every command, since each refusal under `--json` prints the command's document with that
  verdict).  It says a document only gains fields within `/1`.
- **LR.25** (the docs half; the blocks from the wheel are `tests/test_lr_lanes.py`'s) the README's
  first run installs `pip install "poisson-tasks[verifiers]"` and says the plain install makes and
  checks tasks and reads cards; the README's first line, the PyPI summary and `--help`'s
  description are the one sentence the release gives them.
- **LR.26** the CHANGELOG's 0.4.3 section holds the release's facts; CONTRIBUTING's two count
  sentences, one per install, each add up and name the same release, and, when this session
  collected the whole suite, give this install's total (on the plain install a test file that
  cannot be imported without the extra counts once, as the one skip pytest reports for it).

Shapes decided here
-------------------

**1. The section is found by its heading**, a Markdown heading whose text is "Machine outputs",
and ends at the next heading of the same or a higher level.  Its tables are Markdown pipe tables.
The schema table is the one whose header row has a cell holding "schema": every backticked
`poisson-tasks.<name>/<n>` in that column is a listed schema.  The verdict table is the one whose
header row has a cell holding "verdict": its first column names a command (backticks allowed) and
every backticked word in the verdict column is one of its words.

**2. The code's words are read from the source**, not from a run: each `verdict=` keyword in the
command's module (`src/poisson_tasks/cli/_<command>.py`), its string constants and both branches of
a conditional; the first argument of each `Compared(...)` in `provenance.py` for `card`; and
`tasks.OUTCOMES` for `verify`.

**3. The count sentence** is `At X.Y.Z the suite is N tests: A pass and B skip`, as CONTRIBUTING
has said it since 0.3.0; the one for the extra's install is on a line naming
`.[dev,verifiers]`, the one for the plain install on a line naming the plain install.
"""

from __future__ import annotations

import ast
import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

from tests.lr_support import (
    ARTIFACT_SCHEMA,
    INSTALL_LINE,
    PACKAGE,
    REPO,
    TALLIES_SCHEMA,
    verifiers_installed,
)

VERBS = ("init", "generate", "run", "card", "verify", "serve", "test", "export", "holdout", "doctor")
FIRST_LINE = ("Generates seeded tasks and simulated tools from your OpenAI tools file, MCP tool "
              "list or OpenAPI spec.")
SCHEMA_NAME = re.compile(r"poisson-tasks\.[a-z][a-z-]*/\d+")
COUNT = re.compile(r"At (\d+\.\d+\.\d+) the suite is ([\d,]+) tests: ([\d,]+) pass and "
                   r"([\d,]+) skip")


def read(name: str) -> str:
    return (REPO / name).read_text(encoding="utf-8")


def section(text: str, title: str) -> str:
    lines = text.splitlines()
    for at, line in enumerate(lines):
        match = re.match(r"^(#+)\s+(.*?)\s*$", line)
        if match and match.group(2).strip() == title:
            level = len(match.group(1))
            body = []
            for later in lines[at + 1:]:
                heading = re.match(r"^(#+)\s", later)
                if heading and len(heading.group(1)) <= level:
                    break
                body.append(later)
            return "\n".join(body)
    raise AssertionError(f"no heading {title!r}")


def tables(text: str) -> list[list[list[str]]]:
    """Every pipe table in `text`, as rows of cells, the separator row left out."""
    found: list[list[list[str]]] = []
    current: list[list[str]] = []
    for line in [*text.splitlines(), ""]:
        if line.strip().startswith("|"):
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if not all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells if cell):
                current.append(cells)
        elif current:
            found.append(current)
            current = []
    return found


def table_with(text: str, word: str) -> tuple[list[str], list[list[str]], int]:
    for rows in tables(text):
        header = [cell.lower() for cell in rows[0]]
        for at, cell in enumerate(header):
            if word in cell:
                return rows[0], rows[1:], at
    raise AssertionError(f"no table whose header names {word!r}")


def ticked(cell: str) -> list[str]:
    return re.findall(r"`([^`]+)`", cell)


# ---------------------------------------------------------------------------
# what the code says
# ---------------------------------------------------------------------------


def schema_constant(path: Path) -> str:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "SCHEMA" for t in node.targets):
            assert isinstance(node.value, ast.Constant), path
            return str(node.value.value)
    raise AssertionError(f"{path} has no SCHEMA")


def code_schemas() -> set[str]:
    found = {schema_constant(PACKAGE / "cli" / f"_{verb}.py") for verb in VERBS}
    found.add(schema_constant(PACKAGE / "provenance.py"))
    # Retrofitted for 0.6.0: an attempt's transcript names its schema too.
    found.add(schema_constant(PACKAGE / "transcripts.py"))
    # Retrofitted for test --agent: the report it writes beside the run names its schema too.
    found.add(schema_constant(PACKAGE / "agent_report.py"))
    # `holdout` prints one document and writes another, the held-out file.
    from poisson_tasks.cli import _holdout

    found.add(_holdout.FILE_SCHEMA)
    return found | {ARTIFACT_SCHEMA, TALLIES_SCHEMA}


def _strings(node: ast.AST) -> set[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, ast.IfExp):
        return _strings(node.body) | _strings(node.orelse)
    return set()


def verdict_literals(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.keyword) and node.arg == "verdict":
            found |= _strings(node.value)
    return found


def compare_answers() -> set[str]:
    found: set[str] = set()
    tree = ast.parse((PACKAGE / "provenance.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "Compared" and node.args):
            found |= _strings(node.args[0])
    return found


def code_verdicts() -> dict[str, set[str]]:
    from poisson_tasks.tasks import OUTCOMES

    words = {verb: verdict_literals(PACKAGE / "cli" / f"_{verb}.py") | {"stopped"}
             for verb in VERBS}
    words["verify"] |= set(OUTCOMES)
    words["card"] |= compare_answers()
    # Every command refuses (exit 1), and under `--json` a refusal prints the command's document
    # with the verdict `refused`.
    for verb in VERBS:
        words[verb].add("refused")
    return words


# ---------------------------------------------------------------------------
# LR.19
# ---------------------------------------------------------------------------


def machine_outputs() -> str:
    return section(read("docs/commands.md"), "Machine outputs")


def test_lr_19_the_code_reads_as_the_docs_table_expects() -> None:
    """The scan itself: what it finds in the code today, so a scan that finds nothing fails."""
    assert len(code_schemas()) == 16, code_schemas()
    words = code_verdicts()
    assert words["doctor"] >= {"ok", "not ready"} and words["run"] >= {"plan", "done"}
    assert words["serve"] >= {"serving", "refused", "stopped"}
    assert words["test"] >= {"plan", "ok", "failed", "refused", "stopped"}
    assert words["card"] >= {"ok", "different", "refused"}
    assert words["holdout"] >= {"ok", "changed", "failed", "refused", "stopped"}
    assert words["generate"] >= {"ok", "refused", "stopped"}


def test_lr_19_the_schema_table_lists_exactly_the_codes_schemas() -> None:
    _, rows, column = table_with(machine_outputs(), "schema")
    listed = [name for row in rows for name in ticked(row[column]) if SCHEMA_NAME.fullmatch(name)]
    assert len(listed) == len(set(listed)), listed
    assert set(listed) == code_schemas()


def test_lr_19_each_schema_row_says_what_writes_it() -> None:
    header, rows, column = table_with(machine_outputs(), "schema")
    assert len(header) >= 3, header
    for row in rows:
        others = [cell for at, cell in enumerate(row) if at != column]
        assert all(cell.strip() for cell in others), row


def test_lr_19_the_verdict_table_gives_each_commands_words_as_the_code_does() -> None:
    _, rows, column = table_with(machine_outputs(), "verdict")
    listed: dict[str, set[str]] = {}
    for row in rows:
        command = row[0].strip().strip("`").split()[-1]
        assert command not in listed, f"{command} is listed twice"
        listed[command] = set(ticked(row[column]))
    assert sorted(listed) == sorted(VERBS)
    expected = code_verdicts()
    for verb in VERBS:
        assert listed[verb] == expected[verb], (
            verb, sorted(expected[verb] - listed[verb]), sorted(listed[verb] - expected[verb]))


def test_lr_19_the_section_says_a_document_only_gains_fields_within_1() -> None:
    text = " ".join(machine_outputs().split())
    assert re.search(r"\bgains?\b[^.]*\bfields?\b", text), text[:2000]
    assert "/1" in text


# ---------------------------------------------------------------------------
# LR.25 (the docs half)
# ---------------------------------------------------------------------------


def first_prose_line(text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "[![", "![", "<")):
            continue
        return stripped
    raise AssertionError("no prose line")


def test_lr_25_the_readmes_first_line_is_the_releases_sentence() -> None:
    assert first_prose_line(read("README.md")) == FIRST_LINE


def test_lr_25_the_pypi_summary_is_the_same_sentence() -> None:
    project = tomllib.loads(read("pyproject.toml"))["project"]
    assert project["description"] == FIRST_LINE


def test_lr_25_helps_description_is_the_same_sentence() -> None:
    from poisson_tasks import cli

    assert cli.build_parser("poisson-tasks").description == FIRST_LINE


def test_lr_25_the_readmes_first_run_installs_the_extra_and_names_the_plain_install() -> None:
    text = read("README.md")
    first_run = text.find("poisson-tasks run")
    assert first_run > 0
    at = text.find(INSTALL_LINE)
    assert 0 <= at < first_run, "the first run's install line is not the extra's"
    plain = [line for line in text.splitlines()
             if "pip install poisson-tasks" in line.replace('"', "")
             and INSTALL_LINE not in line]
    assert plain, "the README does not name the plain install"


# ---------------------------------------------------------------------------
# LR.26
# ---------------------------------------------------------------------------


def changelog_section(version: str) -> str:
    text = read("CHANGELOG.md")
    match = re.search(rf"^## {re.escape(version)} \(", text, re.MULTILINE)
    assert match is not None, f"no {version} section"
    end = text.find("\n## ", match.end())
    return text[match.start(): end if end > 0 else len(text)]


def test_lr_26_the_changelogs_0_6_0_section_is_first_and_above_0_5_0s() -> None:
    # Retrofitted for 0.4.4: the newest section is 0.4.4, with 0.4.3 and 0.4.2 below it.
    # Retrofitted for 0.4.5: the newest section is 0.4.5, with 0.4.4 and 0.4.3 below it.
    # Retrofitted for 0.4.6: the newest section is 0.4.6, with 0.4.5 and 0.4.4 below it.
    # Retrofitted for 0.4.7: the newest section is 0.4.7, with 0.4.6 and 0.4.5 below it.
    # Retrofitted for 0.4.8: the newest section is 0.4.8, with 0.4.7 and 0.4.6 below it.
    # Retrofitted for 0.5.0: the newest section is 0.5.0, with 0.4.8 and 0.4.7 below it.
    # Retrofitted for 0.6.0: the newest section is 0.6.0, with 0.5.0 and 0.4.8 below it.
    # Retrofitted for 0.6.1: the newest section is 0.6.1, in 0.6.0's place, which PyPI never had.
    # Retrofitted for 0.7.0: the newest section is 0.7.0, with 0.6.1 and 0.5.0 below it.
    # Retrofitted for 0.7.1: the newest section is 0.7.1, with 0.7.0 and 0.6.1 below it.
    # Retrofitted for 0.7.2: the newest section is 0.7.2, with 0.7.1 and 0.7.0 below it.
    text = read("CHANGELOG.md")
    headings = re.findall(r"^## (\d+\.\d+\.\d+) \(", text, re.MULTILINE)
    assert headings[:3] == ["0.7.2", "0.7.1", "0.7.0"], headings[:4]


@pytest.mark.parametrize("fact", [
    INSTALL_LINE, "pip install poisson-tasks", "mcp", "pydantic", "anyio", "--mcp-command",
    "gpt-6-luna", "claude-haiku-5-5", "top_p", ARTIFACT_SCHEMA, TALLIES_SCHEMA, "Machine outputs",
])
def test_lr_26_the_0_4_3_section_holds_the_releases_facts(fact: str) -> None:
    assert fact in changelog_section("0.4.3").replace('pip install "poisson-tasks"',
                                                      "pip install poisson-tasks")


def test_lr_26_the_0_4_3_section_names_no_moved_task() -> None:
    words = " ".join(changelog_section("0.4.3").split()).lower()
    assert "every task id moved" not in words and "task ids moved" not in words


def count_sentences() -> dict[str, tuple[str, int, int, int]]:
    found: dict[str, tuple[str, int, int, int]] = {}
    for line in read("CONTRIBUTING.md").splitlines():
        for match in COUNT.finditer(line):
            version, total, passed, skipped = match.groups()
            numbers = tuple(int(x.replace(",", "")) for x in (total, passed, skipped))
            kind = "V" if ".[dev,verifiers]" in line else ("P" if "plain" in line.lower() else "?")
            assert kind not in found, f"two count sentences for the {kind} install"
            found[kind] = (version, *numbers)  # type: ignore[assignment]
    return found


def test_lr_26_contributing_gives_one_count_per_install_and_each_adds_up() -> None:
    found = count_sentences()
    assert sorted(found) == ["P", "V"], found
    for kind, (_, total, passed, skipped) in found.items():
        assert passed + skipped == total, (kind, total, passed, skipped)
    # the plain install's count may be an earlier release's, where the sentence says it was not
    # measured again; it is never newer than the extra's
    version = {kind: tuple(int(part) for part in found[kind][0].split(".")) for kind in found}
    assert version["P"] <= version["V"], found


def test_lr_26_the_count_is_this_install_s_when_the_whole_suite_is_collected(
    request: pytest.FixtureRequest,
) -> None:
    items: list[Any] = list(request.session.items)
    on_disk = {str(p.relative_to(REPO)) for p in (REPO / "tests").glob("test_*.py")}
    collected = {item.nodeid.split("::", 1)[0] for item in items}
    if not on_disk <= collected:
        pytest.skip("this session did not collect the whole suite, so it cannot count it")
    from tests import lr_lanes

    # A test file that cannot be imported without the extra is one skipped file on the plain
    # install, not its tests.
    counted = len(items) + len(lr_lanes._SKIPPED_FILES)
    total = count_sentences()["V" if verifiers_installed() else "P"][1]
    assert total == counted, (total, counted)
