"""`generate --arm` and `--knob` beside a settings file: the tasks the file describes.

On the built-in tasks both wrote ten strict tasks into `./tasks`, whatever the file said, while the
help gave the file's count, strictness and folder as the defaults and `--arm --show` showed the
file's own tasks.  On your own tools `--knob` kept the file's count and dropped its strictness.

- **SG.11** the tasks written are those `generate` alone writes for the same arm: the file's count
  or seeds, its strictness and its split, in its tasks folder, on both kinds of tools.
- **SG.11** every task `--arm --show` shows is one `--arm` writes.
- **SG.11** an option on the command line wins over the file, each by itself.
- **SG.11** a file with none of these set, and no file at all, give what they gave: ten strict tasks
  in `./tasks`.
- **SG.11** the settings file is left alone, and a file already there is not replaced.
- **SG.11** `docs/commands.md` and the help say so.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from pathlib import Path

import pytest

from tests import pb_support as pb
from tests.fd5_support import World, calibration, error_lines, invoke, tree, world, write_config

__all__ = ["world"]

CUSTOM = ["--recipe", "custom", "--knob", "depth", "--levels", "1,3"]
FILES: dict[str, list[str]] = {
    "a count": [*CUSTOM, "--tasks-per-level", "12"],
    "a list of seeds": [*CUSTOM, "--seeds", "7,9,404"],
    "leaky": [*CUSTOM, "--strictness", "leaky", "--tasks-per-level", "3"],
    "train": [*CUSTOM, "--split", "train", "--tasks-per-level", "3"],
    "a folder": [*CUSTOM, "--tasks-per-level", "3", "--tasks-dir", "made"],
}
NAMES = {"--arm": ["--arm", "depth:d3"], "--knob": ["--knob", "depth", "--levels", "3"]}


@pytest.fixture
def at(world: World, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(world.work)
    return Path(world.work)


def generate(argv: Sequence[str], monkeypatch: pytest.MonkeyPatch) -> str:
    ran = invoke(["generate", *argv], prog=pb.PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    return ran.out


def lines(out: str) -> list[dict[str, object]]:
    return [json.loads(line) for line in out.splitlines()]


@pytest.mark.parametrize("names", list(NAMES))
@pytest.mark.parametrize("file", list(FILES))
def test_sg_11_they_write_the_tasks_generate_alone_writes(
    file: str, names: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_config(at / "tasks.toml", FILES[file])
    settings = (at / "tasks.toml").read_bytes()
    generate([], monkeypatch)
    (folder,) = [path for path in at.iterdir() if path.is_dir()]
    assert folder.name == ("made" if file == "a folder" else "tasks")
    wanted = {path.name: path.read_bytes() for path in folder.iterdir() if "d3" in path.name}
    assert len(wanted) == 1
    for path in folder.iterdir():
        path.unlink()
    generate(NAMES[names], monkeypatch)
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == wanted
    assert [path for path in at.iterdir() if path.is_dir()] == [folder]
    assert (at / "tasks.toml").read_bytes() == settings
    before = tree(at)
    again = invoke(["generate", *NAMES[names]], prog=pb.PROG, monkeypatch=monkeypatch, check=False)
    assert again.code == 1 and "pass --force" in error_lines(again)[0], again
    assert tree(at) == before


@pytest.mark.parametrize("file", list(FILES))
def test_sg_11_every_task_shown_is_one_that_is_written(
    file: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_config(at / "tasks.toml", FILES[file])
    written = [line["task_id"] for line in lines(generate(["--arm", "depth:d3", "--print"],
                                                          monkeypatch))]
    shown = [json.loads(generate(["--arm", "depth:d3", "--show", "--task", str(place), "--json"],
                                 monkeypatch))["task_id"] for place in range(1, len(written) + 1)]
    assert shown == written


@pytest.mark.parametrize("names", list(NAMES))
def test_sg_11_an_option_wins_over_the_file(
    names: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_config(at / "tasks.toml", [*FILES["leaky"], "--split", "train", "--tasks-dir", "made"])
    named = NAMES[names]
    whole = generate([*named, "--print"], monkeypatch)
    listed = [line["seed"] for line in lines(generate([*named, "--seeds", "5,6", "--print"],
                                                      monkeypatch))]
    assert listed == [5, 6]
    assert generate([*named, "--tasks-per-level", "2", "--print"], monkeypatch) == "".join(
        whole.splitlines(keepends=True)[:2])
    strict = generate([*named, "--strictness", "strict", "--print"], monkeypatch)
    test_split = generate([*named, "--split", "eval", "--print"], monkeypatch)
    assert len({whole, strict, test_split}) == 3
    write_config(at / "strict.toml", [*CUSTOM, "--tasks-per-level", "3", "--split", "train"])
    write_config(at / "eval.toml", FILES["leaky"])
    for file, wanted in (("strict.toml", strict), ("eval.toml", test_split)):
        alone = invoke(["--config", file, "generate", *named, "--print"], prog=pb.PROG,
                       monkeypatch=monkeypatch)
        assert alone.out == wanted, file
    generate([*named, "--out", "elsewhere"], monkeypatch)
    assert (at / "elsewhere").is_dir() and not (at / "made").exists()


@pytest.mark.parametrize("names", list(NAMES))
def test_sg_11_a_plain_file_and_no_file_give_the_ten_they_gave(
    names: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bare = generate([*NAMES[names], "--print"], monkeypatch)
    assert [line["seed"] for line in lines(bare)] == list(calibration().seed_list()[:10])
    write_config(at / "tasks.toml", CUSTOM)
    assert generate([*NAMES[names], "--print"], monkeypatch) == bare
    generate(NAMES[names], monkeypatch)
    assert (at / "tasks" / "depth-d3.jsonl").read_text(encoding="utf-8") == bare


def test_sg_11_on_your_own_tools_knob_keeps_the_files_strictness(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = pb.dials_file(at, {"faults": (0, 1)})
    text = path.read_text(encoding="utf-8")
    assert text.count('strictness = "strict"') == 1
    knob = ["--knob", "faults", "--print"]
    strict = generate(knob, monkeypatch)
    path.write_text(text.replace('strictness = "strict"', 'strictness = "leaky"'),
                    encoding="utf-8")
    leaky = generate(["--print"], monkeypatch)
    assert leaky != strict
    held = {line["task_id"] for line in lines(generate(knob, monkeypatch))}
    assert held >= {line["task_id"] for line in lines(leaky)}
    assert generate([*knob, "--strictness", "strict"], monkeypatch) == strict


def test_sg_11_the_page_and_the_help_say_so(monkeypatch: pytest.MonkeyPatch) -> None:
    page = (pb.REPO / "docs" / "commands.md").read_text(encoding="utf-8")
    section = page[page.index("\n## generate\n"):page.index("\n## run\n")]
    sentences = re.split(r"(?<=\.) ", " ".join(section.split()))
    assert any(all(word in sentence for word in (
        "`--arm`", "`--knob`", "settings file's", "seeds", "strictness", "split", "folder"))
        for sentence in sentences), section
    assert "ten strict tasks, unless" not in section
    said = " ".join(invoke(["generate", "--help"], prog=pb.PROG, monkeypatch=monkeypatch).out.split())
    for words in ("(default: 10, or the settings file's)", "(default: strict, or the settings file's)",
                  "(default: the settings file's tasks folder, or ./tasks/)"):
        assert words in said, said
