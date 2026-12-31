"""What the tests of the counted, stopped and resumed runs share (`tests/test_vu_*.py`).

A run goes against the fixture model (`tests/fixtures/model_server.py`), through the command
(`invoke`, in this process) wherever a person would see the result, and through
`runs.run_plan` where the test needs a cap below the run's estimate, which `run` asks about first.

**The money plan.**  Depth at 1 and 8, one task each, three attempts, three episodes at once: 6
calls and then 27, 33 in all, each costing a tenth of a cent.  With a cap worth 16 calls the run is
stopped in the middle of the deep episodes.

**The folders made before.**  `tests/fixtures/vu/` holds runs that Tasks 0.7.1 made
(`make.py` there says how).  Nothing here writes to them: a test works on a copy.
"""

from __future__ import annotations

import contextlib
import dataclasses
import importlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from tests.fd2_fakes import network_guard
from tests.fd3_support import KEY, KEY_VAR, stub_bin
from tests.fd5_support import NoStdin, Ran, World, base_env, invoke
from tests.fixtures.model_server import FixtureModel

FIXTURES = Path(__file__).with_name("fixtures")
BEFORE = FIXTURES / "vu"
"""The folders Tasks 0.7.1 made."""
PROG = "poisson-tasks"
RUN_NAME = "custom-fixture-reference"
"""The run folder's name, under `runs/`, of every plan here."""
PRICE = (1.0, 0.25, 3.0)
"""Dollars per million tokens of input, cached input and output: a call costs `CALL` dollars."""
CALL = 0.001
CALL_TOKENS = 1100
NO_USAGE_STOP = "the endpoint reports no usage, so no spend cap can be held"
TO_GO_ON = ("have the endpoint report usage; or, with nothing counting what it spends, take "
            "[model.price] out of tasks.toml and set tokens under [limits] in place of spend_usd")


def wheel() -> Any:
    return importlib.import_module("poisson_tasks._wheel")


def settings(
    base_url: str,
    *,
    levels: Sequence[int] = (1,),
    seeds: Sequence[int] = (404,),
    attempts: int = 1,
    concurrency: int = 1,
    price: Sequence[float] | None = PRICE,
    tokens: int | None = None,
    max_tokens: Any = 2048,
) -> str:
    """A `tasks.toml` for a depth plan against the fixture model.  With a price the cap is $100;
    without one it is `tokens`."""
    rates = "" if price is None else (
        f"[model.price]\ninput = {price[0]}\ncached_input = {price[1]}\noutput = {price[2]}\n"
        'read_on = "2026-12-29"\n\n')
    cap = "spend_usd = 100.0" if price is not None else f"tokens = {tokens or 500_000}"
    return f"""version = 1

[model]
provider = "openai-compatible"
name = "fixture-reference"
base_url = "{base_url}"
api_key_env = "{KEY_VAR}"

{rates}[measure]
preset = "custom"
knob = "depth"
levels = {list(levels)}

[tasks]
seeds = {list(seeds)}
attempts = {attempts}

[decoding]
temperature = 1.0
top_p = 1.0
reasoning_effort = "low"
max_tokens = {json.dumps(max_tokens)}

[limits]
{cap}
max_model_calls = 32
concurrency = {concurrency}

[output]
runs = "runs"
tasks = "tasks"
"""


MONEY_PLAN: Mapping[str, Any] = {"levels": (1, 8), "attempts": 3, "concurrency": 3}
MONEY_CALLS = 3 * 2 + 3 * 9


def write(folder: Path, text: str) -> None:
    (folder / "tasks.toml").write_text(text, encoding="utf-8")


def plan_in(folder: Path) -> Any:
    config = importlib.import_module("poisson_tasks.config")
    return config.resolve_plan(config.load_config(folder / "tasks.toml"), root=folder)


def run_folder(folder: Path, name: str = RUN_NAME) -> Path:
    return folder / "runs" / name


def command(monkeypatch: pytest.MonkeyPatch, *argv: str) -> Ran:
    return invoke(list(argv), prog=PROG, monkeypatch=monkeypatch, stdin=NoStdin())


def low_caps(monkeypatch: pytest.MonkeyPatch) -> None:
    """`run` takes a cap as low as a small plan can meet: it refuses one under its estimate, and
    keeps back what the published card says a first episode may use."""
    runs = importlib.import_module("poisson_tasks.runs")

    def no_estimate(*_: object, **__: object) -> None:
        raise ValueError("this test's caps are under it")

    monkeypatch.setattr(runs, "estimate", no_estimate)
    monkeypatch.setattr(runs, "_reservation", lambda *_: (0.0, 0))


def outcome(ran: Ran) -> list[str]:
    """What `run` printed once it had ended: from its last `done` or `stopped` line on."""
    at = max(i for i, line in enumerate(ran.lines) if line.startswith(("done", "stopped")))
    return ran.lines[at:]


def row(lines: Sequence[str], label: str) -> str | None:
    """A labelled row of a screen, its value alone, joined where it was folded."""
    for index, line in enumerate(lines):
        if line.startswith(f"  {label}  "):
            words = [line.strip().removeprefix(label).strip()]
            for more in lines[index + 1:]:
                if not more.startswith("    "):
                    break
                words.append(more.strip())
            return " ".join(words)
    return None


def result(ran: Ran) -> dict[str, Any]:
    """The document `run --json` printed."""
    held = json.loads(ran.out)
    assert isinstance(held, dict)
    return held


def ledger(folder: Path) -> list[dict[str, Any]]:
    path = folder / "spend.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def summed(folder: Path, key: str) -> Any:
    return sum(line.get(key) or 0 for line in ledger(folder))


def files(root: Path) -> dict[str, bytes]:
    return {str(path.relative_to(root)): path.read_bytes()
            for path in sorted(root.rglob("*")) if path.is_file()}


def rows_of(arm: Path) -> list[dict[str, Any]]:
    """An arm's rows; a last line that a killed run left unended is not one."""
    text = (arm / "traces.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines(keepends=True) if line.endswith("\n")]


def rewrite(arm: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    """An arm's rows written again, as compactly as verifiers writes them."""
    (arm / "traces.jsonl").write_text("".join(
        json.dumps(one, separators=(",", ":"), ensure_ascii=False) + "\n" for one in rows),
        encoding="utf-8")


def arms_of(folder: Path) -> list[Path]:
    return [path.parent for path in sorted(folder.glob("*/traces.jsonl"))]


def change(folder: Path, edit: Callable[[int, dict[str, Any]], None]) -> None:
    """Every row of every arm of `folder`, changed by `edit(its place in the folder, the row)`."""
    place = 0
    for arm in arms_of(folder):
        rows = rows_of(arm)
        for one in rows:
            edit(place, one)
            place += 1
        rewrite(arm, rows)


def on_version(one: dict[str, Any], version: str | None) -> None:
    """The row says it was made on this verifiers, or, with `None`, on none it names."""
    for trace in one["traces"]:
        if version is None:
            trace.pop("verifiers", None)
        else:
            trace["verifiers"] = {"version": version}


def change_record(folder: Path, **fields: Any) -> None:
    """The run's record with these fields of each line changed."""
    path = folder / "produced_by.jsonl"
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    path.write_text("".join(json.dumps({**line, **fields}) + "\n" for line in lines),
                    encoding="utf-8")


def installed() -> str:
    import importlib.metadata

    return importlib.metadata.version("verifiers")


@pytest.fixture
def model() -> Iterator[FixtureModel]:
    with FixtureModel() as made:
        yield made


# ---------------------------------------------------------------------------
# a counter around the gate
# ---------------------------------------------------------------------------


class Counted:
    """What every gate opened while it is in place was told, added up."""

    def __init__(self) -> None:
        self.before = self.after = self.used = self.broke_off = 0
        self.tokens = {"prompt_tokens": 0, "cached_input_tokens": 0, "completion_tokens": 0}


def counting(monkeypatch: pytest.MonkeyPatch) -> Counted:
    """A counter around `_wheel.model_calls`: it counts each callback, adds up each usage, and
    passes them on to the run's own."""
    module, seen = wheel(), Counted()
    real = module.model_calls

    def model_calls(before: Any = None, after: Any = None, used: Any = None,
                    broke_off: Any = None) -> Any:
        def told(name: str, own: Any) -> Any:
            def tell(session: str, *facts: Any) -> None:
                setattr(seen, name, getattr(seen, name) + 1)
                if name == "used":
                    for kind in seen.tokens:
                        seen.tokens[kind] += getattr(facts[0], kind) or 0
                if own is not None:
                    own(session, *facts)
            return tell

        return real(before=told("before", before), after=told("after", after),
                    used=told("used", used), broke_off=told("broke_off", broke_off))

    monkeypatch.setattr(module, "model_calls", model_calls)
    return seen


# ---------------------------------------------------------------------------
# Ctrl-C on the command, in a process of its own
# ---------------------------------------------------------------------------


def wait_until(ready: Callable[[], bool], seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if ready():
            return True
        time.sleep(0.05)
    return ready()


def interrupted(world: World, argv: Sequence[str], when: Callable[[], bool]) -> tuple[int, str]:
    """`poisson-tasks <argv>` in a process group of its own, sent Ctrl-C once `when()` holds:
    its exit code and what it printed on standard output."""
    job, out = world.tmp / "job.json", world.tmp / "stdout.txt"
    job.write_text(json.dumps({"argv": list(argv), "prog": PROG,
                               "record": str(world.tmp / "record.json")}), encoding="utf-8")
    env = base_env(world, {"PATH": os.environ["PATH"], KEY_VAR: KEY})
    child = Path(__file__).with_name("fd5_child.py")
    with out.open("wb") as stdout, (world.tmp / "stderr.txt").open("wb") as stderr:
        process = subprocess.Popen([sys.executable, "-P", str(child), str(job)], cwd=world.work,
                                   env=env, stdout=stdout, stderr=stderr, start_new_session=True)
    try:
        held = wait_until(lambda: when() or process.poll() is not None, 120) and when()
        assert held, (world.tmp / "stderr.txt").read_text(encoding="utf-8")
        os.killpg(process.pid, signal.SIGINT)
        code = process.wait(60)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(10)
    return code, out.read_text(encoding="utf-8")


def copy_before(name: str, work: Path) -> Path:
    """A copy of one of the folders made before, in `work`: its settings, its tool file and its
    run.  Returns the run's folder."""
    shutil.copytree(BEFORE / name, work, dirs_exist_ok=True)
    (found,) = [path for path in (work / "runs").iterdir() if path.is_dir()]
    return found


# ---------------------------------------------------------------------------
# a run of this version, finished, and copies of it
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Finished:
    """A finished run: the folder that holds its settings and `runs/`, and the model it asked."""

    work: Path
    model: FixtureModel

    def copy(self, work: Path) -> Path:
        """A copy in `work`; returns the run's folder there."""
        shutil.copytree(self.work, work, dirs_exist_ok=True)
        return run_folder(work)

    def half(self, work: Path) -> Path:
        """A copy as a run killed part way leaves it: depth 1 whole, one good episode of depth 3,
        and the start of the row that was being written."""
        folder = self.copy(work)
        traces = folder / "depth-d3" / "traces.jsonl"
        first, second = traces.read_bytes().splitlines(keepends=True)
        traces.write_bytes(first + second[:200])
        spend = folder / "spend.jsonl"
        spend.write_bytes(b"".join(spend.read_bytes().splitlines(keepends=True)[:-1]))
        return folder


@pytest.fixture(scope="module")
def finished(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Finished]:
    """Depth at 1 and 3, one task each, two attempts each: four episodes, twelve calls, made once
    for a file's tests, whose copies ask the same model."""
    work = tmp_path_factory.mktemp("finished")
    runs = importlib.import_module("poisson_tasks.runs")
    with FixtureModel() as made, pytest.MonkeyPatch.context() as patch:
        write(work, settings(made.base_url, levels=(1, 3), attempts=2, concurrency=2))
        stubs = stub_bin(tmp_path_factory.mktemp("stub-bin"))
        patch.setenv("PATH", f"{stubs}{os.pathsep}{os.environ.get('PATH', '')}")
        patch.setenv(KEY_VAR, KEY)
        patch.setenv("NO_PROXY", "127.0.0.1,localhost")
        patch.chdir(work)
        plan = plan_in(work)
        with network_guard(patch):
            done = runs.run_plan(plan, runs.find_run(plan, "runs"),
                                 caps={"spend_usd": 100.0, "tokens": None}, concurrency=2)
        assert (done.verdict, made.calls()) == ("done", 12), done
        yield Finished(work, made)


@contextlib.contextmanager
def ready_to_run(tmp_path_factory: pytest.TempPathFactory, work: Path
                 ) -> Iterator[pytest.MonkeyPatch]:
    """`work` as the working folder and this process's environment for a run, for a fixture whose
    one run several tests read: what `harness_env` gives one test."""
    with pytest.MonkeyPatch.context() as patch:
        stubs = stub_bin(tmp_path_factory.mktemp("stub-bin"))
        patch.setenv("PATH", f"{stubs}{os.pathsep}{os.environ.get('PATH', '')}")
        patch.setenv(KEY_VAR, KEY)
        patch.setenv("NO_PROXY", "127.0.0.1,localhost")
        patch.chdir(work)
        yield patch


# ---------------------------------------------------------------------------
# a Python that cannot import verifiers
# ---------------------------------------------------------------------------

_WITHOUT = """\
import sys

class Refused:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] == "verifiers":
            raise ImportError("verifiers is not to be imported here")

sys.meta_path.insert(0, Refused())
"""


def without_verifiers(code: str, where: Path) -> str:
    """What `code` prints in a fresh Python where importing verifiers raises."""
    done = subprocess.run([sys.executable, "-c", _WITHOUT + code], cwd=where, capture_output=True,
                          text=True, check=False)
    assert done.returncode == 0, done.stderr
    return done.stdout
