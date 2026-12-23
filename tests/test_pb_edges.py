"""Corners beside the frozen `tests/test_pb_*.py` files: what `generate` does with two options that
both choose the tasks, with a price that has no cap and with a plan whose task count is fixed, and
which run folders a settings file with one `knob` and no `levels` takes for its own.  And what the
set's README says of the model its settings file names: `test` reads none of it.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from tests import pb_support as pb
from tests.fd5_support import Ran, invoke

SIDES = ("own tools", "built-in tasks")


@pytest.fixture()
def at(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def one_knob(folder: Path, side: str) -> Path:
    path = folder / "tasks.toml"
    path.write_text(pb.base_text(folder, own=side == "own tools"), encoding="utf-8")
    return path


def generate(argv: list[str], monkeypatch: pytest.MonkeyPatch) -> Ran:
    return invoke(["generate", *argv], prog=pb.PROG, monkeypatch=monkeypatch)


def refusal(ran: Ran) -> str:
    (line,) = [line for line in ran.err.splitlines() if line.startswith("error: ")]
    return line


@pytest.mark.parametrize("side", SIDES)
def test_a_count_and_a_list_of_seeds_together_are_refused(
    side: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Neither is dropped for the other."""
    one_knob(at, side)
    ran = generate(["--seeds", "404,55", "--tasks-per-level", "3"], monkeypatch)
    assert (ran.code, ran.out) == (2, ""), ran
    assert "--seeds" in refusal(ran) and "--tasks-per-level" in refusal(ran), ran
    assert not (at / "tasks").exists()


@pytest.mark.parametrize("side", SIDES)
def test_a_count_is_used_beside_a_price_with_no_spend_cap(
    side: str, at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No `init` command writes such a file; the cap shapes no task, so the count is used."""
    path = one_knob(at, side)
    text = path.read_text(encoding="utf-8")
    capped = [line for line in text.splitlines() if line.startswith("spend_usd = ")]
    assert len(capped) == 1, text
    path.write_text(text.replace(f"{capped[0]}\n", "tokens = 2000000\n"), encoding="utf-8")
    ran = generate(["--tasks-per-level", "3", "--out", "jobs"], monkeypatch)
    assert ran.code == 0, ran
    assert {name: len(found) for name, found in pb.ids_in(at / "jobs").items()} == {"depth-d1": 3}


def test_a_count_is_refused_where_the_plan_fixes_it(
    at: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The published cards' design has sixty tasks per level: another count is not dropped."""
    (at / "tasks.toml").write_text(pb.plain_text(at, "--recipe", "card"), encoding="utf-8")
    ran = generate(["--tasks-per-level", "3"], monkeypatch)
    assert (ran.code, ran.out) == (2, ""), ran
    assert "--tasks-per-level" in refusal(ran), ran


ALL_OF_FAULTS: Mapping[str, tuple[int, ...]] = {"faults": (0, 1, 2, 4)}


@pytest.mark.parametrize(("dials", "same"), [
    (ALL_OF_FAULTS, True), ({"depth": (1, 2)}, False),
    ({**ALL_OF_FAULTS, "depth": (1, 2)}, False)],
    ids=["its own knob", "another knob", "its knob and another"])
def test_a_file_with_a_knob_and_no_levels_finds_no_plan_of_other_dials(
    dials: Mapping[str, tuple[int, ...]], same: bool, at: Path
) -> None:
    """With no `levels` the plan has every level the tools reach, which the file does not say, so
    the dials are what tells it from another plan."""
    from poisson_tasks.folder import read_folder

    made = at / "runs" / "custom-gpt-6-luna"
    made.mkdir(parents=True)
    (made / "plan.json").write_text(json.dumps(pb.plan_facts(pb.dials_file(at, dials))),
                                    encoding="utf-8")
    (at / "tasks.toml").write_text(pb.plain_text(
        at, "--recipe", "custom", "--knob", "faults", "--seeds", pb.levels_text(pb.SEEDS),
        *pb.OWN_FLAGS), encoding="utf-8")
    found = read_folder(at / "tasks.toml")
    assert found.problem is None, found.problem
    assert [facts.this_plan for facts in found.runs] == [same]


def test_the_sets_result_is_the_same_whatever_model_its_settings_file_names(
    tmp_path: Path,
) -> None:
    """The README's sentence: `test` calls no model and reads none of the provider, the model, its
    address or the key's name.  The other model is one nothing serves, with a key that is not set,
    and a word of `[model]` in what is printed or in the report would differ."""
    assert "`test` calls no model and reads none of it" in " ".join(
        (pb.SET / "README.md").read_text(encoding="utf-8").split())
    other = {'provider = "openai"': 'provider = "openai-compatible"',
             'name = "gpt-6-luna"': 'name = "a-model-nothing-serves"',
             'base_url = "https://api.openai.com/v1"': 'base_url = "http://127.0.0.1:9/v1"',
             f'api_key_env = "{pb.KEY_VAR}"': 'api_key_env = "NOT_SET_API_KEY"'}
    path = pb.python_first(tmp_path / "bin")
    said, reports = [], []
    for name, changed in (("as-it-is", {}), ("another", other)):
        folder = pb.set_copy(tmp_path / name)
        text = (folder / "tasks.toml").read_text(encoding="utf-8")
        for old, new in changed.items():
            assert text.count(old) == 1, old
            text = text.replace(old, new)
        (folder / "tasks.toml").write_text(text, encoding="utf-8")
        done = pb.command(["test", "--agent", "python -m poisson_tasks.agent_example", "--arm",
                           "landed:l1", "--seeds", "1,5"], folder, PATH=path)
        assert done.returncode == 0, done.stdout + done.stderr
        said.append(done.stdout + done.stderr)
        report = json.loads((folder / "test-runs" / f"{pb.NAME}-1" / "report.json").read_text(
            encoding="utf-8"))
        for episode in report["episodes"]:
            assert episode.pop("seconds") >= 0  # how long the attempt took, which varies
        reports.append(report)
    assert "2 of 2 attempts passed" in said[0], said[0]
    assert said[0] == said[1]
    assert reports[0] == reports[1]
