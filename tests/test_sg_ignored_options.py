"""Options of `generate` that changed nothing beside another, and the pair that says opposite things.

Each command line here ended with exit 0 and said nothing of the option it ignored.

- **SG.6** `--show` prints one task and `--print` all of them: the two together are refused.
- **SG.6** `--out` and `--force` are about the files `generate` writes: beside `--show` or `--print`,
  which write none, each is refused.
- **SG.6** `--controls` and `--no-controls` together are refused, in either order, by `generate` and
  by `init`; the first of the two was ignored.  One of them given twice is one of them.
- **SG.6** so are `init`'s `--fetch` with `--no-fetch` and `--check-key` with `--no-check-key`: a
  key was checked over the network after `--no-check-key`.
- Each refusal is one `error:` line, exit 2, with nothing on stdout and nothing written, with no
  settings file, beside a built-in one and beside one for your own tools.
- **SG.6** the control: each option by itself does what it did.
- **SG.6** `docs/commands.md` says which are refused.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Sequence
from pathlib import Path

import pytest

from tests import pb_support as pb
from tests.fd5_support import World, error_lines, invoke, tree, world
from tests.test_fx_generate_beside import ARM, KNOB, NO_FILE, OWN, SIDES, set_up

__all__ = ["world"]

BOTH_PRINT = ("--show prints one task in full and --print every task as a line; give one of them")
NO_FILES = "{} is read only when files are written; {} writes none, so it is refused"
OPPOSITE = "{} and {} say opposite things; give one of them"
IGNORED: list[tuple[list[str], str]] = [
    (["--show", "--print"], BOTH_PRINT),
    (["--print", "--show"], BOTH_PRINT),
    *(([how, *option], NO_FILES.format(option[0], how))
      for how in ("--show", "--print") for option in (["--out", "elsewhere"], ["--force"])),
    (["--show", "--out", "elsewhere", "--force"], NO_FILES.format("--out", "--show")),
    (["--print", "--force", "--out", "elsewhere"], NO_FILES.format("--out", "--print")),
]


@pytest.fixture
def at(world: World, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(world.work)
    return Path(world.work)


def refused(argv: Sequence[str], line: str, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    before = tree(folder)
    ran = invoke(argv, prog=pb.PROG, monkeypatch=monkeypatch, check=False)
    assert (ran.code, ran.out, error_lines(ran)) == (2, "", [f"error: {line}"]), ran
    assert tree(folder) == before


@pytest.mark.parametrize("side", SIDES)
@pytest.mark.parametrize("names", ["--arm", "--knob"])
def test_sg_6_an_option_that_would_be_ignored_is_refused(
    names: str, side: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_up(at, side)
    named = (ARM if names == "--arm" else KNOB)[side]
    for given, line in IGNORED:
        refused(["generate", *named, *given], line, at, monkeypatch)
        if side != NO_FILE:
            refused(["generate", *given], line, at, monkeypatch)


@pytest.mark.parametrize("argv", [["generate", "--knob", "depth"],
                                  ["init", "--yes", "--recipe", "custom", "--knob", "depth"]],
                         ids=["generate", "init"])
def test_sg_6_the_two_control_options_together_are_refused(
    argv: list[str], at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for pair in itertools.permutations(("--controls", "--no-controls")):
        line = OPPOSITE.format("--controls", "--no-controls")
        refused([*argv, *pair], line, at, monkeypatch)
        refused([*argv, pair[0], *pair], line, at, monkeypatch)


@pytest.mark.parametrize("pair", [("--fetch", "--no-fetch"), ("--check-key", "--no-check-key")],
                         ids=lambda pair: pair[0])
def test_sg_6_inits_other_two_pairs_are_refused_too(
    pair: tuple[str, str], at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    line = OPPOSITE.format(*pair)
    for first, second in (pair, pair[::-1]):
        refused(["init", "--yes", first, second], line, at, monkeypatch)
        refused(["init", "--yes", first, "--force", first, second], line, at, monkeypatch)
        refused(["init", first, second], line, at, monkeypatch)
    ran = invoke(["init", "--yes", "--no-fetch", "--no-fetch", "--no-check-key", "--no-check-key"],
                 prog=pb.PROG, monkeypatch=monkeypatch)
    assert ran.code == 0 and (at / "tasks.toml").is_file(), ran


def test_sg_6_each_by_itself_does_what_it_did(at: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def ran(*argv: str) -> str:
        done = invoke(["generate", *argv], prog=pb.PROG, monkeypatch=monkeypatch)
        assert done.code == 0, done
        return done.out

    arm = [*ARM[NO_FILE], "--tasks-per-level", "1"]
    assert ran(*arm, "--show").startswith("ok  depth:d2 task 1 ")
    printed = ran(*arm, "--print")
    assert tree(at) == {} or not any(at.iterdir())
    ran(*arm, "--out", "elsewhere")
    (made,) = (at / "elsewhere").iterdir()
    assert made.read_text(encoding="utf-8") == printed
    ran(*arm, "--out", "elsewhere", "--force")
    knob = [*KNOB[NO_FILE], "--tasks-per-level", "1", "--print"]
    assert ran(*knob, "--controls", "--controls") == ran(*knob, "--controls") != ran(*knob)
    assert ran(*knob, "--no-controls") == ran(*knob)


def test_sg_6_the_guided_setup_still_takes_either_as_its_default(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The setup adds the answer to the flags it was started with, which can say the opposite."""
    from poisson_tasks import config

    made = config.config_from_init_args(
        ["--recipe", "custom", "--knob", "depth", "--no-controls", "--controls"])
    assert made.measure.controls is True


def test_sg_6_commands_md_says_what_is_refused() -> None:
    page = (pb.REPO / "docs" / "commands.md").read_text(encoding="utf-8")
    section = page[page.index("\n## generate\n"):]
    sentences = re.split(r"(?<=\.) ", " ".join(section[:section.index("\n## ", 5)].split()))
    for words in (("`--show`", "`--print`", "together", "refused"),
                  ("`--out`", "`--force`", "refused"),
                  ("`--controls`", "`--no-controls`", "together", "refused")):
        assert any(all(word in sentence for word in words) for sentence in sentences), words
    setup = " ".join(page[page.index("\n## init\n"):page.index("\n## generate\n")].split())
    assert ("`--fetch` with `--no-fetch`, and `--check-key` with `--no-check-key`, say opposite "
            "things: each pair is refused with exit 2.") in setup
    assert OWN in SIDES
