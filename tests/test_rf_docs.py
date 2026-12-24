"""What the docs and `--help` say about a refusal under `--json`, and about what an exit 1 writes,
frozen as tests.

The invariants:
- **I14.8** `docs/commands.md`'s paragraph on `--json` (under the exit-code table) says both facts:
  a refusal (exit 1) prints the command's document with the verdict `refused`, and a wrong command
  line (exit 2) prints nothing on standard output.  The verdict table giving every command
  `refused` and `stopped` is LR.19's (`tests/test_lr_docs.py`);
- **I14.10** the docs and `--help` say what an exit 1 writes: nothing is spent, and nothing is
  written but a refused card's records and what `init` fetched or listed first.
  - `docs/commands.md`'s exit-code row 1 names `card/episodes.jsonl`, `tools.mcp.json` and the
    tokenizer file, and says "nothing was spent"; the `refused` definition in "Machine outputs"
    says the command spent nothing and points at what it wrote (it names `card/episodes.jsonl`
    or the exit-code table);
  - the card section's paragraph on a refused card names `card/episodes.jsonl`;
  - `poisson-tasks --help`'s exit-code row 1 says "nothing was spent", "card's records" and
    "init", and `docs/commands.md`'s copy of the help equals it (`tests/test_fd6_docs.py`);
  - the phrases "nothing was spent or written" and "spent or wrote anything" are nowhere in
    `README.md`, `docs/` (but `docs/cli-look.md`, the shared rules' copy), any `--help` or
    `src/poisson_tasks/cli/`;
  - the two sentences on Ctrl-C in `init` (the guided session's "inside a step", and the `init`
    section's) name `tasks.toml` and the tokenizer file;
  - held to the code: the files row 1 names are exactly the files an exit 1 writes in the code,
    which the refusal walk's rows find (`card/episodes.jsonl` for a refused card) and which
    `init --mcp-command` refused after its listing writes (`tools.mcp.json`), plus the tokenizer
    file `init` fetches before it refuses.

Facts are found, not sentences: each check reads a paragraph or a help row with its whitespace
joined, and looks for the words that carry the fact.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

from tests.fd5_support import World, invoke, world
from tests.fd3_support import KEY_VAR
from tests.fd5_support import tree
from tests.rf_support import MCP_SERVER, PLAIN_HTTP, WALK, written

__all__ = ["world"]

REPO = Path(__file__).resolve().parents[1]
COMMANDS = REPO / "docs" / "commands.md"
FALSE_WORDS = ("nothing was spent or written", "spent or wrote anything")
SHARED_RULES = REPO / "docs" / "cli-look.md"
VERBS = ("init", "generate", "run", "card", "verify", "serve", "test", "export", "holdout",
         "doctor")


def flat(text: str) -> str:
    return " ".join(text.split())


def paragraphs(text: str) -> list[str]:
    return [flat(block) for block in re.split(r"\n\s*\n", text) if block.strip()]


def section(text: str, title: str) -> str:
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines)
                 if re.match(r"^#+\s+", line) and line.lstrip("#").strip() == title)
    level = len(lines[start]) - len(lines[start].lstrip("#"))
    end = next((i for i in range(start + 1, len(lines))
                if re.match(r"^#+\s+", lines[i])
                and len(lines[i]) - len(lines[i].lstrip("#")) <= level), len(lines))
    return "\n".join(lines[start + 1:end])


def commands_md() -> str:
    return COMMANDS.read_text(encoding="utf-8")


def exit_row(code: str) -> str:
    """The exit-code table's row for `code`, its meaning cell."""
    for line in commands_md().splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 2 and cells[0] == code:
            return flat(cells[1])
    raise AssertionError(f"no exit-code row {code}")


def top_help(monkeypatch: pytest.MonkeyPatch) -> str:
    ran = invoke(["--help"], prog="poisson-tasks", monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    return ran.out


def help_row(text: str, code: str) -> str:
    """The help's exit-code row for `code`, with its continuation lines, joined."""
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "exit codes:")
    row: list[str] = []
    for line in lines[start + 1:]:
        match = re.match(r"^\s+(\d+)\s{2,}(.*)$", line)
        if match:
            if row:
                break
            if match.group(1) == code:
                row.append(match.group(2))
            continue
        if row and line.strip():
            row.append(line.strip())
        elif row:
            break
    assert row, f"no help row {code}"
    return flat(" ".join(row))


# ---------------------------------------------------------------------------
# I14.8
# ---------------------------------------------------------------------------


def json_paragraph() -> str:
    found = [p for p in paragraphs(commands_md()) if p.startswith("`--json` prints")]
    assert len(found) == 1, found
    return found[0]


def test_rf_i14_8_the_json_paragraph_says_a_refusal_prints_the_document_with_refused() -> None:
    sentences = re.split(r"(?<=[.;])\s+", json_paragraph())
    assert any(("exit 1" in s and "`refused`" in s and "document" in s) for s in sentences), \
        json_paragraph()


def test_rf_i14_8_the_json_paragraph_says_a_wrong_command_line_prints_nothing_on_stdout() -> None:
    sentences = re.split(r"(?<=[.;])\s+", json_paragraph())
    assert any(("exit 2" in s and "nothing on standard output" in s) for s in sentences), \
        json_paragraph()


# ---------------------------------------------------------------------------
# I14.10
# ---------------------------------------------------------------------------


def test_rf_i14_10_exit_code_row_1_names_what_an_exit_1_writes_and_that_nothing_is_spent() -> None:
    row = exit_row("1")
    for words in ("nothing was spent", "`card/episodes.jsonl`", "`tools.mcp.json`",
                  "tokenizer file"):
        assert words in row, (words, row)


def test_rf_i14_10_the_refused_definition_says_nothing_spent_and_points_at_what_it_wrote() -> None:
    machine = section(commands_md(), "Machine outputs")
    found = [p for p in paragraphs(machine) if "`refused` is a command" in p]
    assert len(found) == 1, found
    definition = found[0]
    assert re.search(r"spen[dt] anything|nothing was spent", definition), definition
    assert "`card/episodes.jsonl`" in definition or "exit-code table" in definition, definition


def test_rf_i14_10_the_card_sections_refused_card_paragraph_names_its_records() -> None:
    card = section(commands_md(), "card")
    found = [p for p in paragraphs(card) if "refusal exits 1" in p]
    assert len(found) == 1, found
    assert "`card/episodes.jsonl`" in found[0], found[0]


def test_rf_i14_10_the_help_exit_code_row_1_says_what_an_exit_1_writes(
    world: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    row = help_row(top_help(monkeypatch), "1")
    for words in ("nothing was spent", "card's records", "init"):
        assert words in row, (words, row)


def test_rf_i14_10_no_text_says_an_exit_1_wrote_nothing(
    world: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    found: list[str] = []
    pages = [REPO / "README.md", *sorted((REPO / "docs").rglob("*.md"))]
    for page in pages:
        if page == SHARED_RULES:
            continue
        text = flat(page.read_text(encoding="utf-8")).lower()
        found += [f"{page.relative_to(REPO)}: {w!r}" for w in FALSE_WORDS if w in text]
    helps = [top_help(monkeypatch)]
    for verb in VERBS:
        ran = invoke([verb, "--help"], prog="poisson-tasks", monkeypatch=monkeypatch)
        helps.append(ran.out)
    for text in helps:
        found += [f"--help: {w!r}" for w in FALSE_WORDS if w in flat(text).lower()]
    for path in sorted((REPO / "src" / "poisson_tasks" / "cli").glob("*.py")):
        source = path.read_text(encoding="utf-8")
        texts = [flat(source)]
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                texts.append(flat(node.value))
        joined = flat(" ".join(texts)).lower()
        found += [f"{path.relative_to(REPO)}: {w!r}" for w in FALSE_WORDS if w in joined]
    assert found == [], found


def test_rf_i14_10_the_two_ctrl_c_sentences_name_tasks_toml_and_the_tokenizer_file() -> None:
    text = commands_md()
    session = [p for p in paragraphs(text) if "Ctrl-C" in p and "inside a step" in p]
    init = [p for p in paragraphs(section(text, "init")) if "Ctrl-C" in p]
    assert len(session) == 1 and len(init) == 1, (session, init)
    for paragraph in (session[0], init[0]):
        assert "`tasks.toml`" in paragraph and "tokenizer file" in paragraph, paragraph


def test_rf_i14_10_the_files_row_1_names_are_the_files_an_exit_1_writes(
    world: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The code side: the files an exit 1 leaves are the refused card's records (the walk's one
    raise-free refusal that writes) and the server list `init --mcp-command` saved before it
    refused; the docs' row names exactly those, beside the tokenizer file `init` fetches."""
    import shlex

    walk_writes = {name.split("/", 1)[1] for row in WALK if row.ending == "refused"
                   for name in row.writes if "." in name}
    assert walk_writes == {"card/episodes.jsonl"}, walk_writes
    server = shlex.join([sys.executable, str(MCP_SERVER), "pages", str(world.tmp / "server.log"),
                         str(world.tmp / "server.marker")])
    before = tree(world.work)
    monkeypatch.setenv(KEY_VAR, "sk-not-sent")
    ran = invoke(["init", "--yes", "--no-fetch", "--mcp-command", server, "--base-url",
                  PLAIN_HTTP, "--api-key-env", KEY_VAR, "--provider", "openai-compatible",
                  "--model", "m"], prog="poisson-tasks", monkeypatch=monkeypatch, check=False)
    assert ran.code == 1, ran
    init_writes = set(written(before, tree(world.work)))
    assert init_writes == {"tools.mcp.json"}, init_writes
    named = set(re.findall(r"`([\w./-]+\.[a-z]+)`", exit_row("1")))
    assert named == walk_writes | init_writes, named
    assert "tokenizer file" in exit_row("1")

