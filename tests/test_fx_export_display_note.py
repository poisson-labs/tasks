"""#30, what an exported run's display means: `export` says it, and so do the docs.

`poisson-tasks export --to verifiers` writes the eval configs and prints the `vf-run` command that
runs each.  `vf-run` is verifiers', and so is what it prints (0.5.2, which this package pins):

- it closes with one line, `N/M episodes ok, mean reward R: <folder>` (`verifiers/v1/cli/run.py`),
  where an episode is ok when it ended without an error, whatever it scored, one that outgrew the
  model's context window among them; and it exits 1 when any episode is not ok;
- it prints no usage at all.  The card and `run` price every call's own usage.

Tasks cannot change a library's display, so `export` now says what the display means, in a second
`note` row under the first and in `--json` (`notes`), and `docs/verifiers-export.md` and
`docs/commands.md` say it with the way to the real figure.

What each test holds:

- the note is printed, in both ways of calling the command's name, and says what ok counts, that
  the mean reward is the score, when the program exits 1, and where the cost is; the first note says
  what `run` adds, and the name the token limit goes out under;
- `--json` carries both notes as a list;
- the two docs pages show the note in their `export` output block, and `docs/verifiers-export.md`
  explains the display and names the file the real spend is summed from;
- the installed verifiers still does what the note says (a guard: the note is true of 0.5.2, and
  fails the day the pin moves to a verifiers that does otherwise).
"""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from tests.fd5_support import (
    REPO,
    Ran,
    World,
    config,
    invoke,
    prog,
    strict_json,
    world,
)

__all__ = ["prog", "world"]

FIRST = (
    "run that way, vf-run leaves out what run adds (the plan, the instrument tally, the "
    "out-of-credit stop, the failure-streak stop and the watchdog), and it sends the token limit "
    "as max_tokens, which OpenAI's reasoning models refuse"
)
DISPLAY = (
    "vf-run counts an episode ok when it ended without an error, whatever it scored (mean reward "
    "is the score); an episode that outgrew the model's context window counts as ok with a reward "
    "of 0; it exits 1 when any episode did not end ok, and prints no usage: the card and run are "
    "where the cost is"
)


def _exported(world: World, prog: str, monkeypatch: pytest.MonkeyPatch, *extra: str) -> Ran:
    made = config().config_from_init_args(["--tasks-per-level", "2"])
    (world.work / "tasks.toml").write_text(config().dump_config(made), encoding="utf-8")
    ran = invoke(["export", "--to", "verifiers", *extra], prog=prog, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    return ran


def test_fx30_1_export_says_what_the_evals_display_means(
    prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Red before the change: one note, about what the program leaves out."""
    ran = _exported(world, prog, monkeypatch)
    notes = [line.strip() for line in ran.lines if line.strip().startswith("note")]
    assert len(notes) == 2, ran
    assert " ".join(notes[0].split()) == "note " + FIRST, notes[0]
    assert " ".join(notes[1].split()) == "note " + DISPLAY, notes[1]


def test_fx30_2_the_json_carries_both_notes(
    prog: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Red before the change: the result has no `notes`."""
    ran = _exported(world, prog, monkeypatch, "--json")
    notes = strict_json(ran.out)["notes"]
    assert notes == [FIRST, DISPLAY]


def _output_block_after(text: str, command: str) -> str:
    """The `docs-check: output` block that follows the run block of `command`."""
    start = text.index(f"```bash\n{command}\n```")
    marker = text.index("<!-- docs-check: output -->", start)
    opening = text.index("```", marker)
    return text[opening: text.index("\n```", opening + 3)]


@pytest.mark.parametrize("page", ["docs/commands.md", "docs/verifiers-export.md"])
def test_fx30_3_the_docs_show_the_note_in_the_export_block(page: str) -> None:
    """Red before the change: the block shows the first note and the warning line only."""
    text = (Path(REPO) / page).read_text(encoding="utf-8")
    block = _output_block_after(text, "poisson-tasks export --to verifiers | head -n 5")
    assert "  note  " + FIRST in block and "  note  " + DISPLAY in block, block


def test_fx30_4_the_export_page_explains_the_display_and_where_the_real_spend_is() -> None:
    """The page explains the closing line: ok is not the verdict, the reward is, and an episode that
    outgrew the context window is among the ok ones."""
    text = " ".join((Path(REPO) / "docs/verifiers-export.md").read_text(encoding="utf-8").split())
    assert "episodes ok, mean reward" in text
    start = text.index("Reading the display")
    said = text[start: text.index("## ", start)]
    assert "ended without an error" in said and "not the verdict" in said, said
    assert "context window" in said and "`vf-run`" in said, said
    assert "`traces.jsonl`" in text and "`calls`" in text and "`usage`" in text
    assert "`poisson-tasks run`" in text


def test_fx30_5_the_installed_verifiers_does_what_the_note_says() -> None:
    """A guard, green by construction: the note describes the closing line and the exit of verifiers
    0.5.2's program, which this package pins.  If the pin moves to a verifiers that labels, counts
    or exits otherwise, this fails and the note is read again."""
    from verifiers.v1 import env, trace
    from verifiers.v1.cli import run

    source = inspect.getsource(run)
    assert 'print(f"{ok}/{total} episodes ok, mean reward {reward:.3f}: {out}")' in source
    assert "ok += int(episode.ok)" in source
    assert "    if ok < total:\n        raise SystemExit(1)\n" in source
    assert "usage" not in source.replace("USAGE", "").replace('"usage: ', ""), "it prints a usage"
    assert "episode.ok = all(t.ok for t in episode.traces)" in inspect.getsource(env)
    assert "self.ok = False" in inspect.getsource(trace.Trace.record_error)
