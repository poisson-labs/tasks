"""What `export --to verifiers` writes runs with verifiers' own program, and what Tasks exports
loads in verifiers alone.

- The configs hold only names verifiers knows, the commands are `vf-run`'s, and one of them, run as
  it is printed, ends with every episode ok.
- A trainer's worker that has only a taskset's id and its settings gets a bounded taskset, a task
  that is the same task on another machine, and episodes that end with a reward and the four
  metrics, on the eval split and on the train split, for the built-in tools and for a tool file.
"""

from __future__ import annotations

import dataclasses
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from tests import o2_support
from tests.fd3_support import KEY, KEY_VAR, harness_env, needs_uv
from tests.fd5_support import World, world
from tests.fixtures.model_server import FixtureModel
from tests.vu_support import (
    command,
    copy_before,
    model,
    plan_in,
    result,
    settings,
    wheel,
    write,
)

__all__ = ["harness_env", "model", "world"]


def configs_in(folder: Path) -> list[Path]:
    return sorted(folder.glob("eval-*"))


@pytest.mark.parametrize("plan", ["built-in", "on-a-tool-file"])
def test_the_json_keeps_its_keys_and_the_configs_are_verifiers_own(
    plan: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    if plan == "built-in":
        write(world.work, settings("http://127.0.0.1:9/v1", levels=(1, 3)))
    else:
        copy_before("own-run-before", world.work)
    ran = command(monkeypatch, "export", "--to", "verifiers", "--json")
    assert ran.code == 0, ran
    held = result(ran)
    assert {"files", "commands", "notes", "produced_by"} <= set(held)
    configs = configs_in(world.work / "export")
    assert len(configs) == len(held["files"]) == len(held["commands"]) == 2
    for path, line in zip(configs, held["commands"], strict=True):
        program, at, target = shlex.split(line)
        assert (Path(program).name, at, Path(target).name) == ("vf-run", "@", path.name), line
        mapping = json.loads(path.read_text(encoding="utf-8"))
        assert "push" not in mapping
        assert wheel().run_config(mapping).model == plan_in(world.work).model.name
    assert len(held["notes"]) == 2 and all("vf-run" in note for note in held["notes"])


@needs_uv
def test_a_printed_command_runs_every_episode(
    world: World, harness_env: Path, model: FixtureModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(world.work, settings(model.base_url, attempts=2, concurrency=2))
    ran = command(monkeypatch, "export", "--to", "verifiers")
    assert ran.code == 0, ran
    (config,) = configs_in(world.work / "export")
    (printed,) = [line.strip() for line in ran.lines if line.strip().endswith(config.name)
                  and " @ " in line]
    words = shlex.split(printed)
    assert Path(words[-3]).is_absolute() and Path(words[-3]).name == "vf-run", printed
    done = subprocess.run(words[-3:], cwd=world.work, capture_output=True, text=True, check=False,
                          timeout=600)
    assert done.returncode == 0, (done.stdout + done.stderr)[-3000:]
    assert "2/2 episodes ok, mean reward 1.000" in done.stdout, done.stdout[-3000:]
    assert model.calls() == 4


# ---------------------------------------------------------------------------
# as a trainer loads it
# ---------------------------------------------------------------------------


def child(job: dict[str, Any], work: Path, name: str, **places: Path) -> dict[str, Any]:
    """What `vu_trainer_child.py` wrote down for `job`, run with `places` in its environment."""
    asked, into = work / f"{name}.json", work / f"{name}-found.json"
    asked.write_text(json.dumps({**job, "into": str(into)}), encoding="utf-8")
    script = Path(__file__).with_name("vu_trainer_child.py")
    done = subprocess.run([sys.executable, "-P", str(script), str(asked)], cwd=work,
                          env={**os.environ, KEY_VAR: KEY,
                               **{key: str(value) for key, value in places.items()}},
                          capture_output=True, text=True, check=False, timeout=600)
    assert done.returncode == 0, (done.stdout + done.stderr)[-4000:]
    held = json.loads(into.read_text(encoding="utf-8"))
    assert held["alone"] is True, "Tasks was imported before verifiers was asked for the taskset"
    assert isinstance(held, dict)
    return held


def both_splits(work: Path, endpoint: str, own: bool) -> tuple[list[dict[str, Any]], list[Any]]:
    """The taskset's settings for two tasks on each split, and the bundles, two for each."""
    from poisson_tasks import runs, tasks

    if own:
        copy_before("own-run-before", work)
    else:
        write(work, settings(endpoint, seeds=(404, 405)))
    plan = plan_in(work)
    arms = [dataclasses.replace(plan.arms[0], split=split) for split in ("eval", "train")]
    made = [bundle for arm in arms for bundle in (
        runs.own_bundles(plan, arm, plan.seeds) if own
        else [tasks.generate(arm, seed) for seed in plan.seeds])]
    return [runs.verifiers_config(plan, arm)["env"]["taskset"] for arm in arms], made


@needs_uv
@pytest.mark.parametrize("kind", ["built-in", "on-a-tool-file"])
def test_a_trainer_loads_picks_and_runs_what_tasks_exports(
    kind: str, world: World, harness_env: Path, model: FixtureModel, tmp_path: Path
) -> None:
    own = kind == "on-a-tool-file"
    with o2_support.reference_model() as own_model:
        own_model.streams = True
        endpoint = own_model.base_url if own else model.base_url
        tasksets, bundles = both_splits(world.work, endpoint, own)
        for bundle in bundles if own else ():
            own_model.register(bundle)
        found = child({"tasksets": tasksets, "endpoint": endpoint, "model": "stand-in",
                       "key": KEY_VAR}, world.work, "first", TMPDIR=tmp_path)["found"]
    assert len({bundle.task_id for bundle in bundles}) == 4, "the two splits hold other tasks"
    for one, bundle in zip(found, bundles[1::2], strict=True):
        assert (one["tasks"], one["bounded"]) == (2, True)
        assert one["yields"] == ("OwnTask" if own else "ExportTask")
        assert one["yields"] in one["task"]
        assert one["key"] == bundle.task_id
        assert (one["errors"], one["ok"]) == ([], True)
        assert one["rewards"] == {"strict": 1.0}
        assert set(one["metrics"]) == {"leaky_pass", "mutation_count", "sampled_calls", "turns"}

    # and on another machine, whose uv cache and temporary folder are elsewhere
    away = {"UV_CACHE_DIR": tmp_path / "cache", "TMPDIR": tmp_path / "temporary"}
    for place in away.values():
        place.mkdir()
    again = child({"tasksets": tasksets, "wire": [one["wire"] for one in found]}, world.work,
                  "again", **away)["found"]
    assert again == [{"key": one["key"], "hash": one["hash"]} for one in found]
    text = json.dumps([one["wire"] for one in found])
    assert str(tmp_path) not in text and os.environ.get("UV_CACHE_DIR", "no such folder") \
        not in text
