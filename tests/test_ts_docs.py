"""What the docs say of training tasks and of `poisson-tasks holdout`, and what the command's own
words never claim.

- **`docs/training.md`** says what the held-out file does not show, in fixed words; has the lines
  that make the training tasks in Python, which run as they are written; and says the things a team
  gets wrong otherwise: that test tasks at one seed on several arms are not independent, why
  validation is on the train split, that the seeds left over lean away from the test's values, that
  `arm_id` is `arm` in a log, and how to keep a tool file's line ends.
- **No line `holdout` prints** says a list is proven, guaranteed or free of leaks.  Every test of
  the command goes through `ts.run`, which reads each output for those words; the help is read here.
- **The other pages**: the key and version 2 in `docs/config.md`, the verb and its help in
  `docs/commands.md`, a training task that repeats a test task in `docs/own-tools.md`, which tasks
  can never be equal in `docs/python.md`, and the changelog.

The help in `docs/commands.md` is held to what is printed by `tests/test_fd6_docs.py`, and the word
limits of the pages by `tests/test_dt_docs.py`; neither limit moves for this.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests import ts_support as ts
from tests.fd5_support import World, world
from tests.test_fd6_docs import blocks_of
from tests.test_pb_docs import about, one_line, page

__all__ = ["world"]

NOT_SHOWN = """\
The file says which tasks you held out. Its hash says the file has not changed since you wrote the \
hash down. Five things it cannot say:

- **When it was written.** Commit the hash somewhere others can see, before the first training step.
- **That the log is complete or honest.** The check reads what your trainer wrote.
- **What the model saw before your training.** The built-in tasks and the sixty published seeds are \
public.
- **That a held-out task is a new kind of work.** Another seed gives the same sentence with other \
values. On the payments tools, 522 different jobs use four sentences. To test on another kind of \
work, hold out a level, a dial or a whole tool file. The command names which of these you did.
- **That training used the same settings and tool files.** A log line names a task by its world, \
arm, split and seed. If a tool file or a settings file changed during training, the same names made \
other tasks. Run the check with the settings files, on the machine that trains, just before training \
starts and again after it ends.
"""


def training() -> str:
    path = ts.REPO / "docs" / "training.md"
    assert path.is_file(), "the docs have no training.md"
    return path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# what is claimed
# ---------------------------------------------------------------------------


def test_ts_47_the_page_says_what_the_file_does_not_show_word_for_word() -> None:
    assert one_line(NOT_SHOWN) in one_line(re.sub(r"(?m)^> ?", "", training()))


def test_ts_47_the_commands_help_claims_no_more_than_it_checks(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = ts.run(["holdout", "--help"], monkeypatch)
    assert ran.code == 0 and "--check FILE" in ran.out, ran
    assert ts.claims_in(ran.out) == []
    # the reader finds the words it is for, in any form, and lets the name of a strictness by
    assert ts.claims_in("Proven: no leakage, guaranteed; uncontaminated") == [
        "Proven", "leakage", "guaranteed", "uncontaminated"]
    assert ts.claims_in("strict and leaky") == []


# ---------------------------------------------------------------------------
# docs/training.md
# ---------------------------------------------------------------------------


def test_ts_60_the_lines_that_make_the_training_tasks_run_as_written(tmp_path: Path) -> None:
    """They read `train.toml` in the current folder and print the ids `generate` writes."""
    held = [block for block in blocks_of(training())
            if block.info.split()[:1] == ["python"] and "own_bundles(" in block.body]
    assert len(held) == 1, "the page has no one block that makes the tasks in Python"
    ts.settings(tmp_path, "train.toml", {"faults": (0, 1)}, seeds=(1, 2, 404), split="train",
                tools="payments")
    done = subprocess.run([sys.executable, "-c", held[0].body], cwd=tmp_path, capture_output=True,
                          text=True, check=False)
    assert done.returncode == 0, done.stderr
    wanted = {arm: [task.task_id for task in ts.tasks_of("payments", arm, "train", (1, 2, 404))]
              for arm in ("faults:f0", "faults:f1")}
    assert done.stdout, "the block prints nothing"
    for line in done.stdout.splitlines():
        arm, split, seed, name = line.split()
        assert split == "train"
        assert wanted[arm][(1, 2, 404).index(int(seed))].startswith(name) and len(name) >= 12, line
    assert {line.split()[0] for line in done.stdout.splitlines()} == set(wanted)


@pytest.mark.parametrize("words", [
    (r"\bseed", r"\barms\b|\blevels\b", r"\bnot independent\b"),
    (r"\bvalidation\b", r"\btrain split\b", r"\bbecause\b|\bso\b|\bsince\b"),
    (r"--seeds", r"\baway from\b", r"\btest"),
    (r"`arm_id`", r"`arm`", r"`generate`"),
    (r"\.gitattributes", r"\bline end"),
], ids=["one seed on several arms", "validation on the train split", "the seeds left over",
        "arm_id is arm in a log", "a tool file's line ends"])
def test_ts_60_the_page_says_what_a_team_gets_wrong_otherwise(words: tuple[str, ...]) -> None:
    parts = about(training())
    assert [part for part in parts if all(re.search(word, part, re.I) for word in words)], words


def test_ts_60_the_line_for_gitattributes_is_one_git_reads(tmp_path: Path) -> None:
    lines = [line.strip() for block in blocks_of(training()) for line in block.body.splitlines()
             if re.fullmatch(r"\S+ (?:-text|binary)", line.strip())]
    assert lines, "the page shows no line for .gitattributes"
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, capture_output=True)
    (tmp_path / ".gitattributes").write_text(lines[0] + "\n", encoding="utf-8")
    said = subprocess.run(["git", "-C", str(tmp_path), "check-attr", "text", "--", "tools.json"],
                          check=True, capture_output=True, text=True).stdout
    assert said.strip() == "tools.json: text: unset", lines[0]


def test_ts_60_a_log_line_on_the_page_has_the_five_keys_the_check_reads() -> None:
    rows = []
    for block in blocks_of(training()):
        for line in block.body.splitlines():
            if line.startswith("{") and '"trained"' in line:
                rows.append(json.loads(line))
    assert rows, "the page shows no line of a log"
    for row in rows:
        assert set(row) >= {"world", "arm", "split", "seed", "trained"}, row
        assert (type(row["seed"]), type(row["trained"])) == (int, bool), row


# ---------------------------------------------------------------------------
# the other pages
# ---------------------------------------------------------------------------


def section(text: str, heading: str) -> str:
    level = heading.partition(" ")[0]
    start = text.index(f"\n{heading}\n") + 1
    end = re.search(rf"(?m)^#{{1,{len(level)}}} ", text[start + len(heading):])
    return text[start:start + len(heading) + end.start()] if end else text[start:]


def test_ts_48_config_md_has_the_key_its_two_values_and_the_version_it_needs() -> None:
    text = section(page("docs/config.md"), "### `[tasks]`")
    (told,) = [part for part in about(text, "`split`", "`eval`", "`train`")][:1] or [""]
    assert told, "nothing under [tasks] says what split takes"
    assert about(text, "`split`", "version"), "nothing says which version split needs"
    assert re.search(r"\bversion\b[^.]*\b2\b", " ".join(about(text, "`split`")), re.I)


def test_ts_48_commands_md_has_the_verb_the_option_and_the_ranges() -> None:
    text = page("docs/commands.md")
    held = section(text, "## holdout")
    assert "poisson-tasks holdout --help" in held
    assert about(held, "training.md"), "the verb's section does not name the page"
    assert re.search(r"\b4\b", " ".join(about(held))), "nothing says how a failed check ends"
    for verb in ("init", "generate"):
        shown = section(text, f"## {verb}")
        assert "--split NAME" in shown, verb
    for verb in ("init", "generate", "test"):
        assert "1-300,404" in section(text, f"## {verb}"), verb


def test_ts_48_own_tools_md_says_a_training_task_can_repeat_a_test_task() -> None:
    found = [part for part in about(page("docs/own-tools.md"), "](training.md)", "holdout")
             if re.search(r"\btraining task can repeat a test task\b", part)]
    assert found, "docs/own-tools.md does not say it"


def test_ts_48_python_md_says_which_tasks_can_never_be_equal() -> None:
    (row,) = about(page("docs/python.md"), "`seed`, `split`")
    assert re.search(r"\bon the built-in tasks\b", row), row
    never = row.index("no eval task can equal a train task")
    own = re.search(r"\byour own tools\b", row[never:])
    assert own is not None and "can" in row[never:][own.start() - 40:], row


def test_ts_48_the_changelog_has_an_entry_for_each_part() -> None:
    text = page("CHANGELOG.md")
    entries = about(text[:text.index("\n## 0.5.0 (")])
    for words in (('split = "train"',), ("poisson-tasks holdout",), ("--seeds", "1-300")):
        assert any(all(word in entry for word in words) for entry in entries), words
