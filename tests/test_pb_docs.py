"""What the docs say of the payments back office set, of a settings table of several dials and of
`generate`'s options; the check that runs the set's README; and the bytes of its files.

- **The README** (`sets/payments-back-office/README.md`) says what the set is and that every record
  is synthetic, needs 0.6.1, shows the passing run, the failing run and one failed job, tells the
  two timeouts apart, lists the eleven settings, says how to run an agent of one's own, and says
  what the result measures in the words of `docs/own-tools.md`.
- **The docs check takes `sets/`.**  A set's README is held to the markers as every page is
  (`tests/test_fd6_docs.py`), and `scripts/docs_blocks.py` runs its `run` blocks in a copy of the
  set's folder, so a command finds `tasks.toml` and leaves nothing behind in the repository.
  `tests/test_pb_run.py` holds the README's printed blocks to a run.
- **The docs**: `docs/config.md` has the table and version 2, `docs/commands.md` has `--dial` and what
  `generate` does with an option given alone, and the changelog has an entry for each change.  The
  word limits are `tests/test_dt_docs.py`'s.
- **The bytes**: `.gitattributes` keeps git from changing a line ending under `sets/`, since the
  tool file's bytes are in every job's id.  `tests/test_fd6_wheel.py` holds the wheel to have no
  file of `sets/`.
"""

from __future__ import annotations

import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

from tests import pb_support as pb

README = pb.SET / "README.md"
VARIABLES = ("POISSON_TASKS_MCP_URL", "POISSON_TASKS_REQUEST", "POISSON_TASKS_SYSTEM",
             "POISSON_TASKS_TASK", "POISSON_TASKS_MESSAGES", "POISSON_TASKS_CONFIG")
MEASURES = "chooses, fills in, sequences and recovers with tools"


def one_line(text: str) -> str:
    return " ".join(text.split())


def readme() -> str:
    assert README.is_file(), f"the repository has no {README.relative_to(pb.REPO)}"
    return README.read_text(encoding="utf-8")


def page(name: str) -> str:
    return (pb.REPO / name).read_text(encoding="utf-8")


def prose(text: str) -> list[str]:
    """Each paragraph, list item and table row outside a fenced block, on one line."""
    outside = re.sub(r"(?ms)^(`{3,})[^`\n]*\n.*?^\1$", "\n", text)
    found: list[str] = []
    for part in re.split(r"\n\s*\n", outside):
        for item in re.split(r"\n(?=\s*(?:[-*] |\d+\. |\|))", part):
            if item.strip():
                found.append(one_line(item))
    return found


# ---------------------------------------------------------------------------
# the set's README
# ---------------------------------------------------------------------------

SYNTHETIC = ("Every record here is synthetic. Tasks' simulator makes each answer from the tool "
             "schemas. No payment system is called and no real payment, customer or bank line "
             "appears.")
KNOWS = ("This agent plays each job's correct calls, so it knows the answers; it shows the set "
         "works.")
WHICH_TIMEOUT = (
    "In one the refund did not go through, and the same refund again is right. In the other it "
    "did, and a second one pays the customer twice. The answer is the same in both. "
    "`get_last_refund` tells them apart.")


def test_pb_18_the_readme_says_every_record_is_synthetic_and_the_version_it_needs() -> None:
    said = one_line(readme())
    assert SYNTHETIC in said
    assert "It needs Tasks 0.6.1 or later." in said


def test_pb_36_the_readme_says_what_the_example_agent_shows_and_which_timeout_is_which() -> None:
    said = one_line(readme())
    assert KNOWS in said
    assert WHICH_TIMEOUT in said


def test_pb_36_the_readme_has_a_row_for_each_of_the_eleven_settings_in_the_plans_order() -> None:
    rows = [line for line in readme().splitlines() if line.lstrip().startswith("|")]
    named = [found[1] for row in rows
             if (found := re.match(r"\s*\|\s*`([a-z]+:[a-z]\d+)`\s*\|", row))]
    assert named == list(pb.SETTINGS)
    for row in rows:
        assert all(cell.strip() for cell in row.strip().strip("|").split("|")), row


def test_pb_36_the_readme_says_how_to_run_an_agent_and_tools_of_ones_own() -> None:
    text = readme()
    said = one_line(text)
    assert [name for name in VARIABLES if name not in said] == []
    assert "MCP" in said
    assert "--attempts 3 --require 0.9" in said
    assert "init" in said and "--own-file" in said
    # more jobs: other seeds also reach tools with no read to check with
    assert any("--tasks-per-level 60" in part and "timeout" in part and "no read" in part
               for part in prose(text)), "nothing says what --tasks-per-level 60 also reaches"
    links = re.findall(r"\]\(([^)\s]+)\)", text)
    assert sum(link.partition("#")[0].endswith("docs/own-tools.md") for link in links) >= 2, links


def test_pb_36_the_readme_says_what_the_result_measures_in_the_docs_own_words() -> None:
    assert MEASURES in one_line(page("docs/own-tools.md"))
    assert MEASURES in one_line(readme())


def test_pb_36_the_readme_goes_from_what_it_is_to_what_it_measures_in_order() -> None:
    said = one_line(readme())
    parts = ["It needs Tasks 0.6.1 or later.", "Every record here is synthetic.",
             'pip install "poisson-tasks>=0.6.1"', "python -m poisson_tasks.fetch_encoding",
             "poisson-tasks test --agent 'python -m poisson_tasks.agent_example'", KNOWS,
             "poisson-tasks test --agent 'python -m poisson_tasks.agent_example --blind-retry'",
             "poisson-tasks verify --tasks", WHICH_TIMEOUT, "--attempts 3 --require 0.9",
             "--own-file", MEASURES]
    assert [part for part in parts if part not in said] == []
    places = [said.index(part) for part in parts]
    assert places == sorted(places), dict(zip(parts, places, strict=True))


def test_pb_16_every_command_in_the_readme_is_one_the_command_line_reads() -> None:
    from poisson_tasks.cli._parser import build_parser
    from tests.test_fd6_docs import COMMAND_FENCES, blocks_of

    commands = [shlex.split(line) for block in blocks_of(readme())
                if block.language in COMMAND_FENCES
                for line in block.body.replace("\\\n", " ").splitlines()
                if line.startswith("poisson-tasks ")]
    verbs = [command[1] for command in commands]
    assert {"test", "verify", "init"} <= set(verbs), verbs
    for command in commands:
        try:
            build_parser(pb.PROG).parse_args(command[1:])
        except SystemExit:
            pytest.fail(f"not a command Tasks reads: {shlex.join(command)}")


# ---------------------------------------------------------------------------
# the docs check, on a set
# ---------------------------------------------------------------------------


def test_pb_16_the_docs_check_takes_a_sets_readme() -> None:
    from scripts import docs_blocks
    from tests import test_fd6_docs

    assert README in test_fd6_docs.checked_files()
    assert README in docs_blocks.default_pages()


def test_pb_16_a_sets_blocks_run_in_a_copy_of_its_folder(tmp_path: Path) -> None:
    from scripts import docs_blocks

    folder = tmp_path / "sets" / "made-up"
    folder.mkdir(parents=True)
    (folder / "held.txt").write_text("held\n", encoding="utf-8")
    text = "\n".join([
        "<!-- docs-check: run -->", "```bash", "cat held.txt && echo more >> held.txt", "```",
        "<!-- docs-check: output -->", "```", "held", "```",
        "<!-- docs-check: run -->", "```bash", "cat held.txt && echo new > new.txt", "```",
        "<!-- docs-check: output -->", "```", "held", "more", "```", ""])
    (folder / "README.md").write_text(text, encoding="utf-8")
    report: list[str] = []
    failures = docs_blocks.run_page(folder / "README.md", Path(sys.prefix), report)
    assert failures == 0, "\n".join(report)
    assert sorted(path.name for path in folder.iterdir()) == ["README.md", "held.txt"]
    assert (folder / "held.txt").read_text(encoding="utf-8") == "held\n"
    # a page that is not a set's still starts in an empty folder
    other = tmp_path / "docs" / "made-up"
    shutil.copytree(folder, other)
    assert docs_blocks.run_page(other / "README.md", Path(sys.prefix), []) > 0


# ---------------------------------------------------------------------------
# the docs
# ---------------------------------------------------------------------------


def about(text: str, *words: str) -> list[str]:
    """The paragraphs that hold every one of `words`."""
    return [part for part in prose(text) if all(word in part for word in words)]


def test_pb_37_config_md_has_the_table_and_a_file_with_it_is_read(tmp_path: Path) -> None:
    from tests.test_fd6_docs import blocks_of

    held = [match[1] for block in blocks_of(page("docs/config.md"))
            if (match := re.search(r"(?ms)^(\[measure\.dials\].*?)(?=^\[|\Z)", block.body))]
    assert held, "docs/config.md shows no [measure.dials]"
    for number, table in enumerate(held):
        folder = tmp_path / str(number)
        text = pb.with_measure(pb.base_text(folder), pb.measure_section(table))
        (folder / "tasks.toml").write_text(text, encoding="utf-8")
        assert len(pb.settings_of(folder / "tasks.toml")) > 1, table


def test_pb_37_config_md_names_each_sides_dials_version_2_and_the_refusals() -> None:
    text = page("docs/config.md")
    said = one_line(text)
    assert "measure.dials" in said
    section = said[said.index("measure.dials"):]
    for dials in (pb.OWN_DIALS, pb.BUILT_IN_DIALS):
        assert [dial for dial in dials if dial not in section] == []
    assert re.search(r"\bversion\b[^.]*\b2\b", said, re.I), "nothing says what version 2 is"
    # what the table is not read beside
    for word in ("`knob`", "`levels`", "`controls`", "refused"):
        assert about(text, "measure.dials", word), word


def test_pb_37_commands_md_has_dial_and_generates_options_alone() -> None:
    text = page("docs/commands.md")
    assert "--dial DIAL=L,L" in text
    generate = text[text.index("\n## generate\n"):]
    generate = generate[:generate.index("\n## ", 5)]
    told = [part for part in prose(generate) if "`--strictness`" in part and "refused" in part]
    assert told, "nothing says which of generate's options are refused alone"
    section = " ".join(prose(generate))
    for option in ("--levels", "--controls", "--no-controls", "--strictness", "--tasks-per-level",
                   "--seeds", "--generator-version"):
        assert f"`{option}" in section, option


def test_pb_37_the_changelog_has_an_entry_for_each_change() -> None:
    text = page("CHANGELOG.md")
    entries = prose(text[:text.index("\n## 0.5.0 (")])
    for words in (("payments-back-office",), ("[measure.dials]",), ("--blind-retry",),
                  ("generate", "--tasks-per-level", "refused")):
        assert any(all(word in entry for word in words) for entry in entries), words


# ---------------------------------------------------------------------------
# the bytes
# ---------------------------------------------------------------------------


def git(folder: Path, *argv: str) -> str:
    done = subprocess.run(["git", "-c", "core.autocrlf=true", *argv], cwd=folder, check=True,
                          capture_output=True, text=True)
    return done.stdout


def attributes(folder: Path, names: Sequence[str]) -> dict[str, str]:
    """git's `text` attribute of each path: `unset` is a file whose bytes git leaves alone."""
    said = git(folder, "check-attr", "text", "--", *names)
    return {line.split(": ")[0]: line.split(": ")[2] for line in said.splitlines()}


def test_pb_38_git_leaves_the_bytes_of_every_file_of_a_set_alone(tmp_path: Path) -> None:
    kept = pb.REPO / ".gitattributes"
    assert kept.is_file(), "the repository has no .gitattributes"
    shutil.copy(kept, tmp_path / ".gitattributes")
    git(tmp_path, "init", "--quiet")
    names = [*(f"sets/payments-back-office/{name}" for name in pb.SET_FILES),
             "sets/another/deeper/tools.json"]
    assert attributes(tmp_path, names) == dict.fromkeys(names, "unset")
    # and nothing else of the repository is changed by the line
    assert attributes(tmp_path, ["src/poisson_tasks/config.py", "README.md"]) == {
        "src/poisson_tasks/config.py": "unspecified", "README.md": "unspecified"}
