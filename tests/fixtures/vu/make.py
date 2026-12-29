"""How the files in this folder were made, once, with Tasks 0.7.1 as published on PyPI, whose
runs go through verifiers 0.3.1.  They are the proof that a run made before the move to a later
verifiers still reads, resumes or is refused as it should, so **nothing rewrites them**: the
script refuses a folder that holds any of them.  Kept so a reader can see what each one is.

    uv venv made && uv pip install -p made "poisson-tasks[verifiers]==0.7.1" pytest
    made/bin/python -m poisson_tasks.fetch_encoding
    made/bin/python tests/fixtures/vu/make.py --into NEW_FOLDER    (outside any home folder)

Every model call goes to a stand-in on this machine: `tests/fixtures/model_server.py`, and for the
plan on a tool file `tests/o2_support.py`'s.  Nothing here calls a model.

| file | what it is |
|---|---|
| `run-before/` | depth at 1 and 3, 2 tasks each, 2 attempts each, finished; its `tasks.toml`, and in the run's folder the card 0.7.1 made from it, `card/` |
| `own-run-before/` | the same for a plan on `fixtures/o1/acme-mcp-tools-list.json`: shape at 1 and 2; with its tool file |
| `partial-before/` | the plan of `run-before` stopped by a spend cap: the first arm whole, one good episode of the second |
| `no-usage-before/` | the plan of `run-before` against a stand-in whose answers report no usage |
| `task-lines-before.jsonl` | what `generate` wrote for the plan of `run-before`: its two files, depth 1's first |
| `requests-before.jsonl` | every request body of a plan of one task run once at depth 3, in the order sent |
| `context-stop-before.jsonl` | the one row of a one-episode run whose second request was refused as past the context window |

The stand-ins listen on `PORT` while the files are made, below the ports any system hands out, so
no test finds something else there.  A finished run sends nothing.  A test that goes on with one
copies it and points the copy at its own stand-in (`tests/vu_support.py`, `rebased`).
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
PORT = 21571
KEY_VAR = "FIXTURE_API_KEY"
KEY = "sk-made-up-0123456789"
MADE = ("run-before", "own-run-before", "partial-before", "no-usage-before",
        "task-lines-before.jsonl", "requests-before.jsonl", "context-stop-before.jsonl")

SETTINGS = """\
version = 1

[model]
provider = "openai-compatible"
name = "{model}"
base_url = "http://127.0.0.1:{port}/v1"
api_key_env = "FIXTURE_API_KEY"

[model.price]
input = 10.0
cached_input = 5.0
output = 20.0
read_on = "2026-09-25"

[measure]
preset = "custom"
knob = "{knob}"
levels = {levels}

[tasks]
per_level = {tasks}
attempts = {attempts}

[decoding]
temperature = 1.0
top_p = 1.0
reasoning_effort = "low"
max_tokens = 2048

[limits]
spend_usd = 100.0
max_model_calls = 32
concurrency = 1

[output]
runs = "runs"
tasks = "tasks"
"""
OWN = """
[own]
file = "tools.json"
format = "auto"
name = "acme"
read = []
write = []

[[own.flow]]
from = "search_orders"
field = "orders[].order_id"
to = "get_order"
param = "order_id"

[[own.flow]]
from = "get_order"
field = "order_id"
to = "refund_order"
param = "order_id"
"""


def settings(*, model: str = "fixture-reference", knob: str = "depth", levels: str = "[1, 3]",
             tasks: int = 2, attempts: int = 2) -> str:
    return SETTINGS.format(model=model, port=PORT, knob=knob, levels=levels, tasks=tasks,
                           attempts=attempts)


def command(work: Path, *argv: str, code: int = 0) -> str:
    """One `poisson-tasks` command in `work`, held to its exit code."""
    done = subprocess.run([str(Path(sys.executable).parent / "poisson-tasks"), *argv], cwd=work,
                          env={**os.environ, "NO_COLOR": "1"},
                          capture_output=True, text=True, check=False)
    print(f"{work.name}: poisson-tasks {' '.join(argv)}: exit {done.returncode}\n{done.stdout}")
    if done.returncode != code:
        raise SystemExit(done.stderr)
    return done.stdout


def listening_on(module: Any) -> None:
    """The stand-in in `module` listens on `PORT`."""
    server = module.ThreadingHTTPServer

    class Fixed(server):  # type: ignore[misc, valid-type]
        def __init__(self, address: tuple[str, int], handler: Any) -> None:
            super().__init__((address[0], PORT), handler)

    module.ThreadingHTTPServer = Fixed


def keep(work: Path, into: Path) -> None:
    """The settings, the tool file and the run with its card, and nothing else a command left."""
    into.mkdir()
    for name in ("tasks.toml", "tools.json"):
        if (work / name).is_file():
            shutil.copy(work / name, into / name)
    shutil.copytree(work / "runs", into / "runs")


def main() -> int:
    parser = argparse.ArgumentParser(description="Make the fixtures of this folder, once.")
    parser.add_argument("--into", type=Path, required=True, help="a folder that holds none of them")
    into = parser.parse_args().into.resolve()
    versions = {name: importlib.metadata.version(name) for name in ("poisson-tasks", "verifiers")}
    if versions != {"poisson-tasks": "0.7.1", "verifiers": "0.3.1"}:
        raise SystemExit(f"these files are made with Tasks 0.7.1 and verifiers 0.3.1: {versions}")
    if any((into / name).exists() for name in MADE):
        raise SystemExit(f"{into} holds some of them; nothing rewrites them")
    into.mkdir(parents=True, exist_ok=True)
    work = into / "work"

    def folder(name: str, text: str) -> Path:
        made = work / name
        made.mkdir(parents=True)
        (made / "tasks.toml").write_text(text, encoding="utf-8")
        return made

    # A row names the folder its harness ran in, under the home folder: a home of the run's own,
    # so no file here names a person's.  uv still finds its Pythons and its cache.
    for name, held in (("UV_PYTHON_INSTALL_DIR", ".local/share/uv/python"),
                       ("UV_CACHE_DIR", ".cache/uv")):
        os.environ.setdefault(name, str(Path.home() / held))
    (work / "home").mkdir(parents=True)
    os.environ.update({"HOME": str(work / "home"), KEY_VAR: KEY})
    from poisson_tasks import config, runs

    sys.path.insert(0, str(REPO))
    from tests.fixtures import model_server

    listening_on(model_server)
    with model_server.FixtureModel() as model:
        at = folder("run-before", settings())
        command(at, "run", "--yes")
        command(at, "card")
        command(at, "generate", "--out", "made")
        keep(at, into / "run-before")
        (into / "task-lines-before.jsonl").write_bytes(b"".join(
            (at / "made" / f"depth-d{level}.jsonl").read_bytes() for level in (1, 3)))

        at = folder("partial-before", settings())
        # A depth 1 episode costs $0.02 here and a depth 3 one $0.04: $0.08 for the first arm.
        # `run` asks before a cap below its estimate, so the library is called.
        plan = config.resolve_plan(config.load_config(at / "tasks.toml"), root=at)
        os.chdir(at)
        found = runs.find_run(plan, "runs")
        stopped = runs.run_plan(plan, found, caps={"spend_usd": 0.15}, concurrency=1)
        print(f"partial-before: {stopped}")
        keep(at, into / "partial-before")

        model.mode = "fixture-no-usage"
        at = folder("no-usage-before", settings())
        command(at, "run", "--yes")
        keep(at, into / "no-usage-before")
        model.mode = None

        model.requests.clear()
        at = folder("requests", settings(levels="[3]", tasks=1, attempts=1))
        command(at, "run", "--yes")
        (into / "requests-before.jsonl").write_text(
            "".join(json.dumps(seen.body) + "\n" for seen in model.posts()), encoding="utf-8")

        model.mode = "fixture-context-after-1"
        at = folder("context", settings(levels="[3]", tasks=1, attempts=1))
        command(at, "run", "--yes")
        (rows,) = (at / "runs").glob("*/*/traces.jsonl")
        shutil.copy(rows, into / "context-stop-before.jsonl")

    from tests import o2_support

    listening_on(o2_support)
    with o2_support.reference_model() as own_model:
        at = folder("own-run-before", settings(model="scripted", knob="shape",
                                               levels="[1, 2]") + OWN)
        shutil.copy(REPO / "tests/fixtures/o1/acme-mcp-tools-list.json", at / "tools.json")
        plan = config.resolve_plan(config.load_config(at / "tasks.toml"), root=at)
        for arm in plan.arms:
            for bundle in runs.own_bundles(plan, arm, plan.seeds):
                own_model.register(bundle)
        command(at, "run", "--yes")
        command(at, "card")
        keep(at, into / "own-run-before")
    shutil.rmtree(work)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
