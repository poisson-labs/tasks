"""Load a taskset by its id with verifiers alone, as a trainer's worker does, for
`tests/test_vu_exported.py`: `python tests/vu_trainer_child.py JOB.json`.

The job names tasksets (`tasksets`, each the mapping a config file holds) and the file to write to
(`into`).  Nothing here imports Tasks: verifiers finds it by the taskset's id.

- Without `wire`: from each taskset two tasks are asked for and one is picked with `.select`; the
  picked one is written down as its key, its hash and its wire data, and one episode of it is run
  against `endpoint`, with the model `model` and the key in the variable `key`.
- With `wire`, one task's wire data for each taskset: the task is built again from it, and its key
  and hash are written down.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import verifiers.v1 as vf
from verifiers.v1.configs.select import SelectConfig
from verifiers.v1.utils import loaders


def names_of(kind: type) -> list[str]:
    return [one.__name__ for one in kind.__mro__]


def picked(mapping: dict[str, Any], job: dict[str, Any]) -> dict[str, Any]:
    config = loaders.taskset_config_type(mapping["id"]).model_validate(mapping)
    whole = vf.load_taskset(config)
    chosen = whole.select(SelectConfig(limit=1, skip=1))
    (task,) = list(chosen)
    env = vf.load_environment(vf.resolve_env_config({"taskset": mapping}))
    client = vf.EvalClientConfig(base_url=job["endpoint"], api_key_var=job["key"])

    async def go() -> Any:
        async with env.serving():
            return await env.run_episode(task, vf.ModelContext(model=job["model"], client=client))

    episode = asyncio.run(go())
    (trace,) = episode.traces
    return {
        "tasks": len(list(whole)), "bounded": chosen.bounded,
        "yields": type(chosen).task_type().__name__, "task": names_of(type(task)),
        "key": task.key, "hash": task.hash, "wire": task.data.model_dump(mode="json"),
        "ok": episode.ok, "errors": [str(one) for one in [*episode.errors, *trace.errors]],
        "rewards": {name: one.score for name, one in trace.rewards.items()},
        "metrics": dict(trace.metrics),
    }


def rebuilt(mapping: dict[str, Any], wire: dict[str, Any]) -> dict[str, Any]:
    config = loaders.taskset_config_type(mapping["id"]).model_validate(mapping)
    kind = type(vf.load_taskset(config)).task_type()
    task = kind(kind.data_type().model_validate(wire), config.task)
    return {"key": task.key, "hash": task.hash}


def main() -> int:
    job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    alone = not any(name.split(".")[0] == "poisson_tasks" for name in sys.modules)
    if "wire" in job:
        found = [rebuilt(one, wire) for one, wire in zip(job["tasksets"], job["wire"],
                                                         strict=True)]
    else:
        found = [picked(one, job) for one in job["tasksets"]]
    Path(job["into"]).write_text(json.dumps({"alone": alone, "found": found}), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
