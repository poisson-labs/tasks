"""Runs made before the move to a later verifiers, read by this version.

The folders of `tests/fixtures/vu/` were made by Tasks 0.7.1 on verifiers 0.3.1 (`make.py` there),
and `lr/run-0.4.2` and `cr/own-run-0.4.7` by earlier releases on the same.  Each test works on a
copy.

- Every reader of a saved row reads each of those rows; the one change a read makes is to leave out
  two empty filters an old row carries, and the file on disk is never touched.
- A card made from such a run is the card the release that ran it made, and names the verifiers it
  ran on, read from its rows and not from this install.  A run that names none names the install.
- A card prints no cost it does not know: an arm with an answer that reported no usage has none of
  the figures made from usage, and everything else about it is as it was.
- A folder's episodes are matched to its plan by the task's id, so its state is known without
  verifiers, and a row with no id, or a strange one, is owed.
- The ids of the tasks and the lines `generate` writes are what they were.
"""

from __future__ import annotations

import copy
import json
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import World, world
from tests.vu_support import (
    BEFORE,
    FIXTURES,
    arms_of,
    change,
    change_record,
    command,
    copy_before,
    files,
    installed,
    on_version,
    outcome,
    plan_in,
    result,
    rewrite,
    row,
    rows_of,
    wheel,
    without_verifiers,
)

__all__ = ["world"]

OLD_RUNS = {
    "0.7.1": BEFORE / "run-before" / "runs" / "custom-fixture-reference",
    "0.7.1 on a tool file": BEFORE / "own-run-before" / "runs" / "custom-scripted",
    "0.4.2": FIXTURES / "lr" / "run-0.4.2",
    "0.4.7 on a tool file": FIXTURES / "cr" / "own-run-0.4.7" / "runs" / "custom-scripted",
}
MADE_ON = "0.3.1"


# ---------------------------------------------------------------------------
# the readers of a saved row
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", OLD_RUNS)
def test_every_reader_of_a_saved_row_reads_an_old_one(name: str, tmp_path: Path) -> None:
    import verifiers.v1 as vf

    from poisson_tasks import transcripts
    from poisson_tasks.cli import _session

    run = tmp_path / "run"
    shutil.copytree(OLD_RUNS[name], run)
    read = 0
    for arm in arms_of(run):
        text = (arm / "traces.jsonl").read_text(encoding="utf-8")
        rows = rows_of(arm)
        assert len(wheel().read_episodes(arm, vf.Trace)) == len(rows) > 0
        for line in text.splitlines():
            assert transcripts.read_transcript(line).turns
            assert _session._answers(line)
            read += 1
        keys = list(dict.fromkeys(one["task"]["key"] for one in rows))
        attempts = max(sum(one["task"]["key"] == key for one in rows) for key in keys)
        kept, owed = wheel().load_kept(arm, keys, attempts)
        assert (len(kept), owed) == (len(rows), {})
        assert (arm / "traces.jsonl").read_text(encoding="utf-8") == text
    assert read >= 4


def test_the_one_change_a_read_makes_to_a_row(tmp_path: Path) -> None:
    arm = OLD_RUNS["0.7.1"] / "depth-d1"
    path = tmp_path / "traces.jsonl"
    shutil.copy2(arm / "traces.jsonl", path)
    was = path.read_bytes(), path.stat().st_mtime_ns
    held = json.loads(path.read_text(encoding="utf-8").splitlines()[0])

    def retries(holder: dict[str, Any]) -> dict[str, Any]:
        found = holder["agent"]["config"]["retries"]
        assert isinstance(found, dict)
        return found

    # an old row carries the two on each trace; one with them on the row itself is the same
    held["agent"] = copy.deepcopy(held["traces"][0]["agent"])
    read = wheel().as_written_today(copy.deepcopy(held))
    wanted = copy.deepcopy(held)
    for holder in (wanted, *wanted["traces"]):
        assert (retries(holder).pop("include"), retries(holder).pop("exclude")) == ([], [])
    assert read == wanted
    assert wheel().as_written_today(copy.deepcopy(wanted)) == wanted, "a row with neither"
    assert wheel().as_written_today(copy.deepcopy(held["traces"][0])) == wanted["traces"][0]
    for filters in ({"include": ["x"], "exclude": []}, {"include": [], "exclude": ["x"]}):
        kept = copy.deepcopy(held)
        for holder in (kept, *kept["traces"]):
            retries(holder).update(filters)
        assert wheel().as_written_today(copy.deepcopy(kept)) == kept, filters
    assert (path.read_bytes(), path.stat().st_mtime_ns) == was


# ---------------------------------------------------------------------------
# its card
# ---------------------------------------------------------------------------


def carded(work: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, str]:
    """`card` on the run in `work`: the card's folder, and the screen."""
    for old in (work / "runs").glob("*/card"):
        shutil.rmtree(old)
    ran = command(monkeypatch, "card")
    assert ran.code == 0, ran
    (made,) = (work / "runs").glob("*/card")
    return made, ran.out


def artifact(card: Path) -> dict[str, Any]:
    held = json.loads((card / "artifact.json").read_text(encoding="utf-8"))
    assert isinstance(held, dict)
    return held


def without_the_release(text: str) -> str:
    """The card's files but for the version of Tasks that wrote them."""
    text = re.sub(r'("package_version": )"[^"]*"', r"\1null", text)
    return re.sub(r"(calibration artifact for poisson-tasks )\S+", r"\1VERSION", text)


@pytest.mark.parametrize("name", ["run-before", "own-run-before"])
def test_a_card_from_an_old_run_is_the_card_it_was(
    name: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = copy_before(name, world.work)
    before = {path: data.decode() for path, data in files(folder / "card").items()}
    card, _ = carded(world.work, monkeypatch)
    after = {path: data.decode() for path, data in files(card).items()}
    for path in ("episodes.jsonl", "tallies.json"):
        assert after[path] == before[path], path
    assert {path: without_the_release(text) for path, text in after.items()} == {
        path: without_the_release(text) for path, text in before.items()}


def named_versions(card: Path) -> tuple[Any, str]:
    """The verifiers the card's document and its page say the run went through."""
    page = (card / "card.md").read_text(encoding="utf-8").splitlines()[2]
    found = re.search(r"harness at verifiers (.+?) over S =", page)
    assert found is not None, page
    return artifact(card)["provenance"]["verifiers_version"], found.group(1)


def test_a_card_names_the_verifiers_its_rows_name(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = copy_before("run-before", world.work)
    (folder / "produced_by.jsonl").unlink()
    assert named_versions(carded(world.work, monkeypatch)[0]) == (MADE_ON, MADE_ON)

    change(folder, lambda place, one: on_version(one, "0.0.0"))
    assert named_versions(carded(world.work, monkeypatch)[0]) == ("0.0.0", "0.0.0")

    change(folder, lambda place, one: on_version(one, MADE_ON) if place < 6 else None)
    both = f"{MADE_ON} and 0.0.0"
    assert named_versions(carded(world.work, monkeypatch)[0]) == (both, both)


def test_a_card_of_rows_that_name_none_names_the_records_and_then_the_install(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = copy_before("run-before", world.work)
    change(folder, lambda place, one: on_version(one, None))
    change_record(folder, verifiers_version="0.0.0")
    assert named_versions(carded(world.work, monkeypatch)[0]) == ("0.0.0", "0.0.0")
    (folder / "produced_by.jsonl").unlink()
    assert named_versions(carded(world.work, monkeypatch)[0]) == (installed(), installed())


# ---------------------------------------------------------------------------
# a card of a run whose cost is not known
# ---------------------------------------------------------------------------

FROM_USAGE = ("prompt_tokens", "cached_input_tokens", "completion_tokens", "reasoning_tokens",
              "tokens_mean", "tokens_median", "tokens_p90", "tokens_per_strict_pass",
              "cached_input_share", "reasoning_share", "dollars")
FIRST_REQUEST = "first_request_prompt_tokens_median"
SENTENCE = ("Some answers in this run reported no usage. The tokens and dollars of an arm that has "
            "one are not known, and print n/a.")


def no_usage(one: dict[str, Any]) -> None:
    for call in one["traces"][0]["calls"]:
        del call["usage"]


def zeros(one: dict[str, Any]) -> None:
    for call in one["traces"][0]["calls"]:
        call["usage"] = {"prompt_tokens": 0, "completion_tokens": 0, "cached_input_tokens": 0}


def cells(card: Path) -> dict[str, dict[str, Any]]:
    return {cell["arm_id"]: cell for cell in artifact(card)["cells"]}


def cost_rows(card: Path, arm: str) -> tuple[list[str], list[str]]:
    """The arm's figures made from usage, as the page prints them: the last four columns of the
    calls and tokens table, and the token totals and the computed dollars."""
    page = (card / "card.md").read_text(encoding="utf-8")
    cost = page[page.index("## Cost per episode"):page.index("## Adjacent levels")]
    calls, _, totals = [[part.strip() for part in line.strip("|").split("|")]
                        for line in cost.splitlines() if line.startswith(f"| `{arm}`")]
    return calls[-4:], totals[2:7]


@pytest.mark.parametrize(("quiet", "arms"), [
    (no_usage, ("depth:d1", "depth:d3")), (zeros, ("depth:d1", "depth:d3")),
    (no_usage, ("depth:d3",)),
], ids=["no-usage", "zeros", "one-arm-alone"])
def test_a_card_prints_no_cost_it_does_not_know(
    quiet: Callable[[dict[str, Any]], None], arms: tuple[str, ...], world: World,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The same run with its usage and without it, so every other figure can be compared.  One
    episode of an arm is enough."""
    folder = copy_before("run-before", world.work)
    whole = cells(carded(world.work, monkeypatch)[0])
    for arm in arms:
        where = folder / arm.replace(":", "-")
        rows = rows_of(where)
        for one in rows if len(arms) == 2 else rows[-1:]:
            quiet(one)
        rewrite(where, rows)
    card, screen = carded(world.work, monkeypatch)
    for arm, cell in cells(card).items():
        if arm not in arms:
            assert cell == whole[arm]
            assert "n/a" not in " ".join(sum(cost_rows(card, arm), []))
            continue
        assert {name: cell[name] for name in FROM_USAGE} == dict.fromkeys(FROM_USAGE)
        assert cost_rows(card, arm) == (["n/a"] * 4, ["n/a"] * 5)
        if len(arms) == 2:
            assert cell[FIRST_REQUEST] is None
        same = set(cell) - {*FROM_USAGE, FIRST_REQUEST}
        assert {name: cell[name] for name in same} == {name: whole[arm][name] for name in same}
    page = (card / "card.md").read_text(encoding="utf-8")
    assert page.count(SENTENCE) == 1
    assert page.index("## Cost per episode") < page.index(SENTENCE) < page.index(
        "## Adjacent levels")
    said = str(row(screen.splitlines(), "run"))
    assert "at least $0.24 spent" in said, screen


def test_a_card_of_an_old_run_that_was_never_told_its_usage(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its ledger says nothing of it, and 0.7.1 said `$0.00 spent`: the rows tell."""
    copy_before("no-usage-before", world.work)
    card, screen = carded(world.work, monkeypatch)
    for arm, cell in cells(card).items():
        assert {name: cell[name] for name in (*FROM_USAGE, FIRST_REQUEST)} == dict.fromkeys(
            (*FROM_USAGE, FIRST_REQUEST)), arm
        assert (cell["pass_at_1"], cell["episodes_scored"]) == (1.0, 4)
    assert (card / "card.md").read_text(encoding="utf-8").count(SENTENCE) == 1
    said = str(row(screen.splitlines(), "run"))
    assert "$" not in said and "what was spent is not known" in said, screen


# ---------------------------------------------------------------------------
# which episodes a folder holds
# ---------------------------------------------------------------------------


def test_a_folders_state_needs_no_verifiers(tmp_path: Path) -> None:
    for name in ("run-before", "partial-before"):
        shutil.copytree(BEFORE / name, tmp_path / name)
    (tmp_path / "empty").mkdir()
    shutil.copy(BEFORE / "run-before" / "tasks.toml", tmp_path / "empty" / "tasks.toml")
    said = without_verifiers("""
from pathlib import Path
from poisson_tasks import config, runs

for name in ("run-before", "partial-before", "empty"):
    root = Path(name)
    plan = config.resolve_plan(config.load_config(root / "tasks.toml"), root=root)
    print(runs.find_run(plan, root / "runs").status)
""", tmp_path)
    assert said.split() == ["complete", "resume", "new"]


def test_a_row_with_no_key_or_a_strange_one_is_owed(tmp_path: Path) -> None:
    folder = tmp_path / "run"
    shutil.copytree(OLD_RUNS["0.7.1"], folder)
    changed, other = folder / "depth-d1", folder / "depth-d3"
    held = {arm: list(dict.fromkeys(one["task"]["key"] for one in rows_of(arm)))
            for arm in (changed, other)}
    rows = rows_of(changed)
    del rows[1]["task"]["key"]
    rows[2]["task"]["key"] = "another"
    rewrite(changed, rows)
    lines = (changed / "traces.jsonl").read_bytes().splitlines(keepends=True)
    kept, owed = wheel().load_kept(changed, held[changed], 2)
    assert len(kept) == 2 and owed == dict.fromkeys(held[changed], 1)
    assert (changed / "traces.jsonl").read_bytes() == lines[0] + lines[3]
    kept, owed = wheel().load_kept(other, held[other], 2)
    assert (len(kept), owed) == (4, {})


def test_the_calibrations_count_of_what_is_owed_goes_by_key(tmp_path: Path) -> None:
    from poisson_tasks import calibration

    partial = BEFORE / "partial-before" / "runs" / "custom-fixture-reference"
    keys = list(dict.fromkeys(one["task"]["key"] for one in rows_of(OLD_RUNS["0.7.1"] / "depth-d3")))
    owed = {keys[0]: 1, keys[1]: 2}
    for name, edit in (("as it was", False), ("other hashes", True)):
        arm = tmp_path / name / "depth-d3"
        shutil.copytree(partial / "depth-d3", arm)
        if edit:
            rows = rows_of(arm)
            for one in rows:
                for holder in (one, *one["traces"]):
                    holder["task"]["hash"] = "0" * 64
            rewrite(arm, rows)
        again = tmp_path / f"{name} again" / "depth-d3"
        shutil.copytree(arm, again)
        assert calibration.owed_after_interrupt(arm, keys, 2) == owed, name
        assert wheel().load_kept(again, keys, 2)[1] == owed, name


def test_the_calibrations_count_takes_the_hashes_it_took(tmp_path: Path) -> None:
    """0.7.1 was given each task's `hash`.  A script that still gives them keeps its rows."""
    from poisson_tasks import calibration

    partial = BEFORE / "partial-before" / "runs" / "custom-fixture-reference" / "depth-d3"
    whole = {one["task"]["hash"]: one["task"]["key"] for one in rows_of(OLD_RUNS["0.7.1"] / "depth-d3")}
    by_hash, by_key = tmp_path / "hash" / "depth-d3", tmp_path / "key" / "depth-d3"
    for arm in (by_hash, by_key):
        shutil.copytree(partial, arm)
    owed = calibration.owed_after_interrupt(by_key, list(whole.values()), 2)
    assert calibration.owed_after_interrupt(by_hash, list(whole), 2) == {
        given: owed[key] for given, key in whole.items() if key in owed}
    kept = (by_key / "traces.jsonl").read_bytes()
    assert kept and (by_hash / "traces.jsonl").read_bytes() == kept
    assert calibration.owed_after_interrupt(by_hash, ["f" * 64, *whole], 2)["f" * 64] == 2
    assert (by_hash / "traces.jsonl").read_bytes() == kept


@pytest.mark.parametrize(("name", "count", "said"), [
    ("no-usage-before", 24, "what was spent is not known"), ("run-before", 0, "$"),
])
def test_an_old_run_opened_again_says_what_was_never_reported(
    name: str, count: int, said: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """0.7.1's ledger has no word of it, so the kept rows are asked."""
    folder = copy_before(name, world.work)
    before = files(folder)
    held = result(command(monkeypatch, "run", "--yes", "--json"))
    assert (held["verdict"], held["answers_without_usage"]) == ("done", count), held
    assert said in outcome(command(monkeypatch, "run", "--yes"))[0]
    assert files(folder) == before


def test_a_reported_cost_that_leaves_an_answer_out_is_not_shown(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Some endpoints report dollars of their own.  Where one answer of a level reported nothing,
    their sum is less than it cost, like every other figure."""
    folder = copy_before("run-before", world.work)
    for arm in arms_of(folder):
        rows = rows_of(arm)
        for one in rows:
            for call in one["traces"][0]["calls"]:
                call["usage"]["cost"] = 0.125
        if arm.name == "depth-d3":
            no_usage(rows[-1])
        rewrite(arm, rows)
    card, _ = carded(world.work, monkeypatch)
    held = cells(card)
    assert held["depth:d1"]["reported_cost"] > 0
    assert held["depth:d3"]["reported_cost"] is None
    assert "0.125" not in " ".join(sum(cost_rows(card, "depth:d3"), []))


# ---------------------------------------------------------------------------
# the tasks
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", ["run-before", "own-run-before"])
def test_the_ids_of_a_plans_tasks_are_what_they_were(name: str, world: World) -> None:
    from poisson_tasks import runs, tasks

    folder = copy_before(name, world.work)
    plan = plan_in(world.work)
    for arm in plan.arms:
        made = (runs.own_bundles(plan, arm, plan.seeds) if plan.own is not None
                else [tasks.generate(arm, seed) for seed in plan.seeds])
        where = folder / f"{arm.knob}-{'d' if arm.knob == 'depth' else 'w'}{arm.level}"
        held = dict.fromkeys(one["task"]["key"] for one in rows_of(where))
        assert [str(bundle.task_id) for bundle in made] == list(held)


def test_generate_writes_the_lines_it_wrote(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    copy_before("run-before", world.work)
    ran = command(monkeypatch, "generate", "--out", "made")
    assert ran.code == 0, ran
    made = b"".join((world.work / "made" / f"depth-d{level}.jsonl").read_bytes()
                    for level in (1, 3))
    assert made == (BEFORE / "task-lines-before.jsonl").read_bytes()
