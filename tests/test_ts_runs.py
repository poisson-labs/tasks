"""The train split in what needs the `verifiers` extra: `run`, `card`, `export` and the finished
runs of a folder.  The whole file is named in `tests/needs_verifiers.txt`.

- A train settings file and a file of test tasks run, export and build their cards side by side in
  one folder, in either order, with no `--force`.  A train run's folder, and an export's record of
  what made it, carry the name of the other with `train-` in front.
- A train run's card says which split its tasks are from, in its first line and on its page, and is
  never put beside a card of test tasks.  A card of test tasks has the page it had.
- Every config an export writes from a train file makes train tasks.
- A file that does not ask for the split gives the lines and files it gave
  (`tests/fixtures/ts/kept-with-verifiers.json`).

The runs are against stand-ins on this machine: the repo's model for the built-in tasks
(`tests/fixtures/model_server.py`), and for own tools a server that makes each task's right calls.
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from tests import pb_support as pb
from tests import ts_support as ts
from tests.fd3_support import KEY, KEY_VAR, harness_env, needs_uv, stub_bin
from tests.fd4_support import fd4_runs
from tests.fd5_support import World, invoke, strict_json, world
from tests.fixtures.model_server import FixtureModel
from tests.test_fd5_card import copied

__all__ = ["fd4_runs", "harness_env", "world"]

SPLITS = ("train", "eval")
MODEL = "fixture-reference"
SETS: Mapping[str, tuple[str | None, ts.Dials, tuple[str, str]]] = {
    # the tools, the dials, and the order the two files run in
    "own tools": ("payments", {"faults": (0,)}, ("train", "eval")),
    "built-in tasks": (None, {"depth": (1, 2)}, ("eval", "train")),
}


def model_flags(base_url: str) -> tuple[str, ...]:
    return ("--provider", "openai", "--model", MODEL, "--base-url", base_url, "--api-key-env",
            KEY_VAR, "--no-price", "--token-cap", "10000000")


def both(which: str, folder: Path, *more: str) -> None:
    """`train.toml` and `eval.toml`, the same but for the split."""
    tools, dials, _ = SETS[which]
    for split in SPLITS:
        ts.settings(folder, f"{split}.toml", dials, seeds=(1, 2), tools=tools,
                    flags=(*ts.FLAGS[tools], *more), split="train" if split == "train" else None)


# ---------------------------------------------------------------------------
# two finished runs in one folder
# ---------------------------------------------------------------------------


@contextmanager
def right_calls(tasks: Sequence[Any]) -> Iterator[str]:
    """The URL of a chat endpoint that makes the right calls of the task whose request it is
    asked, one a turn, and then replies."""
    calls = {task.request: task.reference_calls for task in tasks}
    assert len(calls) == len(tasks), "two of the tasks ask the same thing"

    class Endpoint(BaseHTTPRequestHandler):
        def answer(self, held: dict[str, Any]) -> None:
            data = json.dumps(held).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802 - the base class's name
            self.answer({"id": MODEL, "object": "model"})

        def do_POST(self) -> None:  # noqa: N802
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            asked = json.dumps([message.get("content") for message in body["messages"]
                                if message["role"] == "user"])
            (mine,) = [held for request, held in calls.items()
                       if json.dumps(request)[1:-1] in asked]
            step = sum(message["role"] == "assistant" for message in body["messages"])
            message: dict[str, Any] = {"role": "assistant", "content": "Done."}
            if step < len(mine):
                name, arguments = mine[step]
                message = {"role": "assistant", "content": None, "tool_calls": [{
                    "id": f"call_{step}", "type": "function",
                    "function": {"name": name, "arguments": json.dumps(dict(arguments))}}]}
            self.answer({
                "id": f"chatcmpl-{step}", "object": "chat.completion", "created": 0,
                "model": body["model"],
                "choices": [{"index": 0, "message": message,
                             "finish_reason": "tool_calls" if step < len(mine) else "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 5, "total_tokens": 105}})

        def log_message(self, *args: Any) -> None:
            return None

    server = ThreadingHTTPServer(("127.0.0.1", 0), Endpoint)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/v1"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture(scope="module")
def finished(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, dict[str, Any]]]:
    """For each kind of tools a folder where `run --yes` and then `card` were given both settings
    files, one after the other, and what each printed."""
    root = tmp_path_factory.mktemp("finished")
    path = f"{stub_bin(root / 'stub-bin')}:{pb.python_first(root / 'bin')}"

    def made(which: str, base_url: str) -> dict[str, Any]:
        folder = root / which.replace(" ", "-")
        both(which, folder, *model_flags(base_url))
        held: dict[str, Any] = {"folder": folder}
        for verb in ("run", "card"):
            for split in SETS[which][2]:
                argv = ["--config", f"{split}.toml", verb, *(["--yes"] if verb == "run" else [])]
                held[verb, split] = pb.command(argv, folder, PATH=path, **{KEY_VAR: KEY},
                                               NO_PROXY="127.0.0.1,localhost")
        return held

    tasks = [task for split in SPLITS for task in ts.tasks_of("payments", "faults:f0", split, (1, 2))]
    with FixtureModel() as model, right_calls(tasks) as own, ThreadPoolExecutor(2) as pool:
        yield dict(zip(SETS, pool.map(made, SETS, (own, model.base_url)), strict=True))


@needs_uv
@pytest.mark.parametrize("which", list(SETS))
def test_ts_10_and_11_the_two_runs_and_their_cards_stand_side_by_side(
    which: str, finished: Mapping[str, Any]
) -> None:
    held = finished[which]
    for verb in ("run", "card"):
        for split in SPLITS:
            done = held[verb, split]
            assert done.returncode == 0, done.stdout + done.stderr
    runs = held["folder"] / "runs"
    assert sorted(path.name for path in runs.iterdir()) == [
        f"custom-{MODEL}", f"train-custom-{MODEL}"]
    for name, split in ((f"custom-{MODEL}", "eval"), (f"train-custom-{MODEL}", "train")):
        plan = json.loads((runs / name / "plan.json").read_text(encoding="utf-8"))["plan"]
        assert {arm["split"] for arm in plan["arms"]} == {split}
        records = [json.loads(line) for line in
                   (runs / name / "card" / "episodes.jsonl").read_text("utf-8").splitlines()]
        assert len(records) == 2 * len(plan["arms"])
        artifact = json.loads((runs / name / "card" / "artifact.json").read_text("utf-8"))
        # a card of test tasks has no such key: no mark means the eval split
        assert artifact["provenance"].get("split", "eval") == split
        assert ("split" in artifact["provenance"]) == (split == "train")


@needs_uv
@pytest.mark.parametrize("which", list(SETS))
def test_ts_12_and_15_a_train_cards_first_line_says_the_split_and_the_others_does_not(
    which: str, finished: Mapping[str, Any]
) -> None:
    first = {split: next(line for line in finished[which]["card", split].stdout.splitlines()
                         if line.startswith("ok  card for ")) for split in SPLITS}
    assert re.search(r", 2 tasks each on the train split\b", first["train"]), first
    assert first["train"].replace(ts.ON_TRAIN, "") == first["eval"]


@needs_uv
@pytest.mark.parametrize("which", list(SETS))
def test_ts_14_each_settings_file_finds_its_own_finished_run_and_not_the_others(
    which: str, finished: Mapping[str, Any]
) -> None:
    from poisson_tasks.folder import read_folder

    for split, own in (("train", f"train-custom-{MODEL}"), ("eval", f"custom-{MODEL}")):
        runs = read_folder(finished[which]["folder"] / f"{split}.toml").runs
        assert {run.name for run in runs if run.this_plan} == {own}, split
        assert len(runs) == 2
        assert all(run.kept == run.total > 0 and run.card == "built" for run in runs)


# ---------------------------------------------------------------------------
# the card's page
# ---------------------------------------------------------------------------


@needs_uv
@pytest.mark.parametrize(("scenario", "split"), [("train", "train"), ("strict", "eval")])
def test_ts_15_the_page_names_the_split_its_tasks_are_from_and_rebuilds(
    scenario: str, split: str, fd4_runs: Any, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run of a plan made in Python, which could ask for train tasks before a settings file
    could."""
    folder = copied(fd4_runs, scenario, world)
    ran = invoke(["card", str(folder)], prog=ts.PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    page = (folder / "card" / "card.md").read_text(encoding="utf-8")
    assert re.findall(r"\bover S = (\d+) seeds from the (\w+) split\b", page) == [("2", split)]
    other = {"train": "eval", "eval": "train"}[split]
    assert f"{other} split" not in page
    assert page.count(f"{split} split") == 1
    again = invoke(["card", "--check", str(folder / "card")], prog=ts.PROG, monkeypatch=monkeypatch)
    assert again.code == 0, again
    first = next(line for line in ran.lines if line.startswith("ok  card for "))
    assert (ts.ON_TRAIN in first) == (split == "train"), first


@needs_uv
def test_ts_16_a_train_card_is_not_put_beside_a_card_of_test_tasks(
    fd4_runs: Any, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """(guard)"""
    folders = {name: copied(fd4_runs, name, world, name=name) for name in ("train", "strict")}
    for one, other, said in (("train", "strict", ("train", "eval")),
                             ("strict", "train", ("eval", "train"))):
        ran = invoke(["card", str(folders[one]), "--compare", str(folders[other]), "--force"],
                     prog=ts.PROG, monkeypatch=monkeypatch)
        words = " ".join(ran.out.split())
        assert words.startswith("different "), ran
        assert (f"the splits differ: one card's tasks are from the {said[0]} split and the other's "
                f"from the {said[1]}") in words, ran


# ---------------------------------------------------------------------------
# `run --dry-run` and `export`
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("which", list(SETS))
def test_ts_12_and_67_a_dry_run_says_it_in_its_tasks_row_and_changes_nothing_else(
    which: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    both(which, world.work)
    out = {split: ts.run(["--config", f"{split}.toml", "run", "--dry-run", "--offline"],
                         monkeypatch) for split in SPLITS}
    assert out["train"].code == out["eval"].code == 0, out
    rows = {split: ts.rows_named(ran.out, "tasks") for split, ran in out.items()}
    assert len(rows["train"]) == 1 and rows["train"][0].count(ts.ON_TRAIN) == 1, out["train"]
    assert out["train"].out.count(ts.ON_TRAIN) == 1, out["train"]
    assert rows["train"][0].replace(ts.ON_TRAIN, "") == rows["eval"][0]
    assert ts.ON_TRAIN not in out["train"].first
    assert out["train"].first == out["eval"].first


def exported(split: str, monkeypatch: pytest.MonkeyPatch, *more: str) -> Any:
    return ts.run(["--config", f"{split}.toml", "export", "--to", "verifiers", *more], monkeypatch)


@pytest.mark.parametrize("order", [("train", "eval"), ("eval", "train")],
                         ids=["train first", "train second"])
@pytest.mark.parametrize("which", list(SETS))
def test_ts_10_11_and_51_the_two_exports_stand_side_by_side_under_their_own_names(
    which: str, order: tuple[str, str], world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    both(which, world.work)
    said = {}
    for split in order:
        ran = exported(split, monkeypatch)
        assert ran.code == 0, ran
        said[split] = ran.first
    assert said["train"].count(ts.ON_TRAIN) == 1, said
    assert said["train"].replace(ts.ON_TRAIN, "") == said["eval"]
    folder = world.work / "export"
    arms = [f"{dial}-{ts.LETTERS[dial]}{level}" for dial, levels in SETS[which][1].items()
            for level in levels]
    assert sorted(path.name for path in folder.iterdir()) == sorted([
        "produced_by.json", "train-produced_by.json",
        *(f"{split}-{arm}.json" for split in SPLITS for arm in arms)])
    for split in SPLITS:
        for arm in arms:
            assert splits_in(json.loads((folder / f"{split}-{arm}.json").read_text("utf-8"))) == [
                split], (split, arm)


def splits_in(value: Any) -> list[str]:
    """The value of every key `split` in a document."""
    if isinstance(value, dict):
        return [*(value[key] for key in value if key == "split"),
                *(one for each in value.values() for one in splits_in(each))]
    return [one for each in value for one in splits_in(each)] if isinstance(value, list) else []


@pytest.mark.parametrize("which", list(SETS))
def test_ts_51_the_record_of_an_export_is_its_own_files_plan(
    which: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks.provenance import produced_by

    both(which, world.work)
    for split, name in (("train", "train-produced_by.json"), ("eval", "produced_by.json")):
        assert exported(split, monkeypatch).code == 0
        held = json.loads((world.work / "export" / name).read_text(encoding="utf-8"))
        assert held == json.loads(json.dumps(produced_by(ts.plan_of(
            world.work / f"{split}.toml")))), split


def test_ts_13_an_exports_document_keeps_its_keys(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The split of an export is in its configs and its file names; `--json` gains no key."""
    both("own tools", world.work)
    held = {split: strict_json(exported(split, monkeypatch, "--json").out) for split in SPLITS}
    assert held["train"]["verdict"] == held["eval"]["verdict"] == "ok", held
    assert list(held["train"]) == list(held["eval"])


@pytest.mark.parametrize("case", list(ts.KEPT))
def test_ts_02_a_dry_run_and_an_export_of_a_version_1_file_are_what_they_were(
    case: str, tmp_path: Path
) -> None:
    """(guard)"""
    now = ts.kept_facts(case, tmp_path / "at", True)
    before = ts.recorded("kept-with-verifiers.json")[case]
    assert list(now) == list(before)
    for what, held in before.items():
        assert now[what] == held, what


@pytest.mark.parametrize("case", list(ts.KEPT))
def test_ts_03_a_dry_run_and_an_export_say_nothing_of_the_eval_split(
    case: str, tmp_path: Path
) -> None:
    tools, _, dial, _ = ts.KEPT[case]
    held = {}
    for split in (None, "eval"):
        folder = tmp_path / str(split)
        ts.settings(folder, "tasks.toml", {dial: (1,)}, seeds=(1, 2), tools=tools, split=split)
        held[split] = ts.transcript(folder, ts.commands_of(case, True))
        for argv in ts.commands_of(case, True):
            assert held[split][" ".join(argv)]["code"] == 0, held[split][" ".join(argv)]
        del held[split]["files"]["tasks.toml"]
        said = {what: text for what, text in held[split].items() if what != "files"}
        assert ts.ON_TRAIN not in str(said) and "eval split" not in str(said)
    assert held["eval"] == held[None]
