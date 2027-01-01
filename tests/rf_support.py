"""Shared ground for the `tests/test_rf_*.py` tests: every way a verb refuses (exit 1), driven
under `--json` and without it, frozen with them.

**The sites.**  A refusal is a `raise Refusal(...)` in `src/poisson_tasks/cli/`.  `sites()` reads
them from the source with `ast`: each site is its file, its enclosing function, and its place
among that function's refusals, counted from 1 in source order (`Site`).  The line is kept for the
reader only; nothing is matched on it, so an edit above a site does not move it.

**The walk** (`WALK`) has one row per site, in the order of `sites()`, and one row per exit-1
ending that is not a `raise Refusal`: `card RUN` on a card the gates refuse, which returns its
document with the verdict `refused`, and `run` answered "no" at its question, which stops with
`stopped`.  Each row gives the argv, how the folder is made (`prepare`), what is patched for the
row (`patch`), what stdin is (`stdin`), what is held around the call (`around`), and the files a
call of the row is expected to write (`writes`).

**Which site a call reached** is read, never assumed: while a row runs, `Refusal.__init__` records
the frame that built each refusal (`reached`), and the row's site must be among them.  A row run in
a fresh interpreter (`fresh=True`: no tokenizer file, no published card, a low limit on open
files) does the same through `tests/rf_child.py`.

**Two runs of a row start from the same place.**  `run_row` makes the row's folder, runs it, keeps
what it printed and the files under the working folder and home, empties both, makes the folder
again and runs the other form.  Both runs use the same paths, so stderr is compared byte for byte.

**Fixtures.**  The fd5 world (`tests/fd5_support.py`), the served fixture model
(`tests/fixtures/model_server.py`), the run folders the run engine made (`tests/fd4_support.py`,
and one run on own tools made here the same way), a faked Windows, a terminal's answers, the run
lock held by another process (`tests/fd9_support.py`), the pin ledger patched to refuse, verifiers'
scripts folder patched to be empty, and for the two guards no argv reaches, a wrapper of the
library call that feeds them.  Four sites refuse a tool file that has changed since the plan was
made; no argv changes a file between two reads of one call, so their rows edit the file once the
plan is read (`edit_after_resolve`), or for `holdout` once its hash is taken
(`edit_before_tasks_are_made`).

**What every expectation is computed from**: the source's own sites, the verb modules' `SCHEMA`
constants, and what the same call prints without `--json`; never the dispatcher under test.
"""

from __future__ import annotations

import ast
import contextlib
import dataclasses
import hashlib
import importlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from tests import ts_support as ts
from tests.fd3_support import KEY, KEY_VAR
from tests.fd5_support import (
    Answers,
    World,
    base_env,
    fixture_flags,
    invoke,
    package_copy,
    patch_everywhere,
    tree,
    write_config,
)

_SUITE_ENVIRONMENT = {name: os.environ.get(name) for name in ("HOME", "TMPDIR")}
"""The suite's own home and temporary folder, read when this module is imported: a run the engine
makes for the session uses them, not a test's world."""

REPO = Path(__file__).resolve().parents[1]
CLI = REPO / "src" / "poisson_tasks" / "cli"
FIXTURES = Path(__file__).with_name("fixtures")
CHILD = Path(__file__).with_name("rf_child.py")
RUN_042 = FIXTURES / "lr" / "run-0.4.2"
ACME = FIXTURES / "o1" / "acme-mcp-tools-list.json"
ACME_YAML = FIXTURES / "o1" / "acme-openapi-3.1.yaml"
MCP_SERVER = FIXTURES / "lr" / "mcp_server.py"
ACME_FLOWS = ("search_orders.orders[].order_id:get_order.order_id",
              "get_order.order_id:refund_order.order_id")
QUIET = ("--yes", "--no-fetch", "--no-check-key")
PLAIN_HTTP = "http://tasks-refusal-walk.invalid/v1"
OWN_ARM = "depth:d2"
"""An arm of the plan `own_file` writes."""
"""An endpoint on plain HTTP that is not this machine: a key is never sent to it."""

VERB_MODULES = {
    "card": "poisson_tasks.cli._card",
    "doctor": "poisson_tasks.cli._doctor",
    "export": "poisson_tasks.cli._export",
    "generate": "poisson_tasks.cli._generate",
    "holdout": "poisson_tasks.cli._holdout",
    "init": "poisson_tasks.cli._init",
    "run": "poisson_tasks.cli._run",
    "serve": "poisson_tasks.cli._serve",
    "test": "poisson_tasks.cli._test",
    "verify": "poisson_tasks.cli._verify",
}


def schema_of(verb: str) -> str:
    """The verb module's own `SCHEMA` constant."""
    return str(importlib.import_module(VERB_MODULES[verb]).SCHEMA)


# ---------------------------------------------------------------------------
# the sites, read from the source
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Site:
    file: str
    function: str
    place: int
    """Its place among the function's `raise Refusal`, from 1, in source order."""
    line: int = dataclasses.field(default=0, compare=False)

    @property
    def key(self) -> tuple[str, str, int]:
        return (self.file, self.function, self.place)

    def __str__(self) -> str:
        return f"{self.file}:{self.function}#{self.place}"


def _raised_name(node: ast.Raise) -> str | None:
    exc = node.exc
    if isinstance(exc, ast.Call):
        func = exc.func
        if isinstance(func, ast.Name):
            return func.id
        if isinstance(func, ast.Attribute):
            return func.attr
    return None


def raises_of(kind: str, folder: Path = CLI) -> list[Site]:
    """Every `raise <kind>(...)` in the package's command modules, as sites, by file in name
    order and in source order within each."""
    found: list[Site] = []
    for path in sorted(folder.glob("*.py")):
        parsed = ast.parse(path.read_text(encoding="utf-8"))
        counts: dict[str, int] = {}

        def walk(node: ast.AST, function: str, path: Path = path,
                 counts: dict[str, int] = counts) -> None:
            for child in ast.iter_child_nodes(node):
                inside = (child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                          else function)
                if isinstance(child, ast.Raise) and _raised_name(child) == kind:
                    counts[inside] = counts.get(inside, 0) + 1
                    found.append(Site(path.name, inside, counts[inside], child.lineno))
                walk(child, inside)

        walk(parsed, "<module>")
    return found


def sites() -> list[Site]:
    return raises_of("Refusal")


def site_at(file: str, line: int, kind: str = "Refusal") -> Site | None:
    """The site whose `raise <kind>` statement holds `line` of `file`, read from the source."""
    path = CLI / file
    if not path.is_file():
        return None
    parsed = ast.parse(path.read_text(encoding="utf-8"))
    by_line: dict[int, Site] = {}
    for site in raises_of(kind):
        if site.file == file:
            by_line[site.line] = site
    for node in ast.walk(parsed):
        if isinstance(node, ast.Raise) and _raised_name(node) == kind:
            end = getattr(node, "end_lineno", node.lineno) or node.lineno
            if node.lineno <= line <= end:
                return by_line.get(node.lineno)
    return None


@contextlib.contextmanager
def reached(kind: str = "Refusal") -> Iterator[list[Site]]:
    """Every `kind` (`Refusal` or `Usage`) built while the block runs, as the site that built
    it."""
    from poisson_tasks.cli import _result

    seen: list[Site] = []
    cls = getattr(_result, kind)
    original = cls.__init__

    def built(self: Any, *args: Any, **kwargs: Any) -> None:
        frame = sys._getframe(1)
        where = Path(frame.f_code.co_filename)
        if where.parent.name == "cli" and where.parent.parent.name == "poisson_tasks":
            site = site_at(where.name, frame.f_lineno, kind)
            if site is not None:
                seen.append(site)
        original(self, *args, **kwargs)

    cls.__init__ = built
    try:
        yield seen
    finally:
        cls.__init__ = original


# ---------------------------------------------------------------------------
# a row of the walk
# ---------------------------------------------------------------------------


@dataclasses.dataclass
class RowWorld:
    """What a row's steps are given: the test's world, its monkeypatch, and the fixtures it may
    ask for, made when first asked."""

    world: World
    monkeypatch: pytest.MonkeyPatch
    request: pytest.FixtureRequest
    stack: contextlib.ExitStack = dataclasses.field(default_factory=contextlib.ExitStack)
    notes: dict[str, Any] = dataclasses.field(default_factory=dict)

    @property
    def work(self) -> Path:
        return self.world.work

    @property
    def model(self) -> Any:
        """The served fixture model, started once for the test."""
        if "model" not in self.notes:
            from tests.fixtures.model_server import FixtureModel

            served = FixtureModel()
            served.start()
            self.request.addfinalizer(served.close)
            self.notes["model"] = served
        return self.notes["model"]

    def fd4(self, scenario: str) -> Path:
        """A run folder the run engine made for an fd4 scenario, made under the suite's own home
        (the harness program verifiers prepares is recorded once per process, so it must not
        sit in a home a row empties)."""
        runs = self.request.getfixturevalue("fd4_runs")
        with suite_home():
            made = runs[scenario]
        return Path(made.folder)

    def own_scripted(self) -> Path:
        """A run on own tools against a model no published card measured."""
        return own_scripted_run(self.request)


@dataclasses.dataclass(frozen=True)
class Row:
    site: str
    """`file:function#place` for a raise row, or `ending:<name>` for an exit-1 ending."""
    verb: str
    argv: tuple[str, ...]
    why: str
    prepare: Callable[[RowWorld], None] = lambda rw: None
    patch: Callable[[RowWorld], None] = lambda rw: None
    stdin: Callable[[], Any] | None = None
    around: Callable[[RowWorld], contextlib.AbstractContextManager[Any]] | None = None
    writes: tuple[str, ...] = ()
    """Files and folders under the working folder a call of the row writes (or, for the run
    lock taken mid-call, the fixture makes), relative to it."""
    fresh: bool = False
    fresh_job: Callable[[RowWorld], Mapping[str, Any]] | None = None
    extra: bool = False
    """Reaches its site only with the verifiers extra installed (a verb that refuses without it
    first)."""
    caught: bool = False
    """The site's refusal is caught by its caller: the call exits 0."""
    ending: str | None = None
    """For an exit-1 ending that is not a raise: the verdict its document carries."""

    @property
    def id(self) -> str:
        return self.site.replace(":", "-").replace("#", "-")


@dataclasses.dataclass(frozen=True)
class Call:
    code: int
    out: str
    err: str
    reached: tuple[Site, ...]
    work: dict[str, bytes | None]
    home: dict[str, bytes | None]
    requests: tuple[tuple[str, str], ...] = ()

    def __str__(self) -> str:
        return (f"exited {self.code}, reached {[str(s) for s in self.reached]}\n"
                f"--- stdout\n{self.out}--- stderr\n{self.err}")


def _empty(folder: Path) -> None:
    for child in list(folder.iterdir()):
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()


def _requests(rw: RowWorld) -> tuple[tuple[str, str], ...]:
    served = rw.notes.get("model")
    if served is None:
        return ()
    with served._lock:
        return tuple((seen.method, seen.path) for seen in served.requests)


def _call(row: Row, rw: RowWorld, json_form: bool) -> Call:
    argv = list(row.argv) + (["--json"] if json_form else [])
    before = len(_requests(rw))
    if row.fresh:
        done = _fresh(row, rw, argv)
    else:
        with contextlib.ExitStack() as held:
            if row.around is not None:
                held.enter_context(row.around(rw))
            argv = [str(rw.notes["port"]) if word == "<held port>" else word for word in argv]
            with reached() as seen:
                ran = invoke(argv, prog="poisson-tasks", monkeypatch=rw.monkeypatch,
                             stdin=row.stdin() if row.stdin is not None else None, check=False)
            rw.stack.close()
        done = Call(ran.code, ran.out, ran.err, tuple(seen), {}, {})
    return dataclasses.replace(done, work=tree(rw.work), home=tree(rw.world.home),
                               requests=_requests(rw)[before:])


def _fresh(row: Row, rw: RowWorld, argv: list[str]) -> Call:
    job = dict(row.fresh_job(rw) if row.fresh_job is not None else {})
    scratch = Path(tempfile.mkdtemp(prefix="rf-child-"))
    try:
        record = scratch / "record.json"
        body = {"argv": argv, "prog": "poisson-tasks", "record": str(record), **job}
        (scratch / "job.json").write_text(json.dumps(body), encoding="utf-8")
        extra = {"PYTHONPATH": str(job["package_root"])} if job.get("package_root") else {}
        done = subprocess.run(
            [sys.executable, "-P", str(CHILD), str(scratch / "job.json")], cwd=rw.work,
            env=base_env(rw.world, extra), input=b"", capture_output=True, timeout=600,
            check=False,
        )
        kept = json.loads(record.read_text(encoding="utf-8")) if record.exists() else {}
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    seen = []
    for file, line in kept.get("reached", []):
        site = site_at(file, line)
        if site is not None:
            seen.append(site)
    return Call(done.returncode, done.stdout.decode("utf-8", "replace"),
                done.stderr.decode("utf-8", "replace"), tuple(seen), {}, {})


@dataclasses.dataclass(frozen=True)
class Pair:
    start_work: dict[str, bytes | None]
    start_home: dict[str, bytes | None]
    text: Call
    json: Call


def run_row(row: Row, world: World, monkeypatch: pytest.MonkeyPatch,
            request: pytest.FixtureRequest, *, forms: Sequence[str] = ("text", "json")) -> Pair:
    """The row run in each form, each from the same start, in the same folders."""
    rw = RowWorld(world, monkeypatch, request)
    if not row.fresh:
        monkeypatch.setenv(KEY_VAR, KEY)
    row.patch(rw)
    calls: dict[str, Call] = {}
    start_work: dict[str, bytes | None] = {}
    start_home: dict[str, bytes | None] = {}
    for form in forms:
        for folder in (world.work, world.home, world.tmp):
            _empty(folder)
        row.prepare(rw)
        start_work, start_home = tree(world.work), tree(world.home)
        calls[form] = _call(row, rw, form == "json")
    empty = Call(0, "", "", (), {}, {})
    return Pair(start_work, start_home, calls.get("text", empty), calls.get("json", empty))


def site_held(row: Row, call: Call) -> list[str]:
    """Why `call` did not reach `row`'s site, or nothing when it did."""
    if row.ending is not None:
        if call.reached or call.code != 1:
            return [f"the ending was not reached: exit {call.code}, refusals "
                    f"{[str(site) for site in call.reached]}"]
        return []
    wanted = row.site
    found = [str(site) for site in call.reached]
    if wanted not in found:
        return [f"the call reached {found or 'no refusal'}, not {wanted}"]
    return []


def written(start: Mapping[str, bytes | None], after: Mapping[str, bytes | None]) -> list[str]:
    """What is under the folder after and was not at the start, or has other bytes."""
    return sorted(name for name, data in after.items()
                  if name not in start or start[name] != data)


# ---------------------------------------------------------------------------
# folders the rows start from
# ---------------------------------------------------------------------------


def plan_file(rw: RowWorld, **options: Any) -> Any:
    """`tasks.toml` for a plan against the served fixture model: depth at the given levels (1 by
    default), one task, one attempt, a cap no row reaches unless it says so."""
    levels = options.pop("levels", "1")
    base_url = options.pop("base_url", None) or rw.model.base_url
    return write_config(rw.work / "tasks.toml", fixture_flags(base_url, levels=levels, **options))


def offline_plan_file(rw: RowWorld, *flags: str) -> Any:
    """`tasks.toml` for a plan that needs no endpoint to read: the OpenAI preset, one task."""
    return write_config(rw.work / "tasks.toml", ["--tasks-per-level", "1", *flags])


def own_file(rw: RowWorld, *flags: str, source: Path = ACME, name: str = "tools.json",
             price: bool = False) -> Any:
    """`tasks.toml` on the acme tool set with its two flows, one task per level, against the
    served fixture model."""
    shutil.copy(source, rw.work / name)
    words = ["--own-file", name, *[w for flow in ACME_FLOWS for w in ("--own-flow", flow)],
             "--tasks-per-level", "1", "--model", "fixture-reference",
             "--base-url", rw.model.base_url, "--api-key-env", KEY_VAR]
    if price:
        words += ["--price", "0.10,0.01,0.50", "--price-read-on", "2026-11-15",
                  "--spend-cap", "1"]
    else:
        words += ["--no-price", "--token-cap", "1000000"]
    return write_config(rw.work / "tasks.toml", [*words, *flags])


def run_copy(rw: RowWorld, name: str = "run") -> Path:
    target = rw.work / name
    shutil.copytree(RUN_042, target)
    return target


def run_folder_of(rw: RowWorld) -> Path:
    """The folder `run` picks for the settings file's plan."""
    from poisson_tasks import config, runs

    settings = config.load_config(rw.work / "tasks.toml")
    plan = config.resolve_plan(settings, root=rw.work)
    return Path(runs.find_run(plan, rw.work / settings.output.runs).path)


def failing_command() -> str:
    import shlex

    return shlex.join([sys.executable, "-c", "raise SystemExit(3)"])


# ---------------------------------------------------------------------------
# patches
# ---------------------------------------------------------------------------


def windows(rw: RowWorld) -> None:
    import platform

    rw.monkeypatch.setattr("sys.platform", "win32")
    rw.monkeypatch.setattr(platform, "system", lambda: "Windows")


def pins_refused(rw: RowWorld) -> None:
    """The pin ledger refuses every contrast, as `tests/test_fd5_generate.py` patches it."""
    from poisson_tasks import knobs

    real = knobs.check_pins

    def check_pins(bundles: Any) -> Any:
        return dataclasses.replace(real(bundles), refused=True,
                                   violations=(("N1", "the scenarios differ"),))

    patch_everywhere(rw.monkeypatch, "poisson_tasks.knobs", "check_pins", check_pins)


def no_scripts(rw: RowWorld) -> None:
    """verifiers' `eval` is not beside this Python: the scripts folder is an empty one."""
    import sysconfig

    empty = Path(tempfile.mkdtemp(prefix="rf-scripts-"))
    real = sysconfig.get_path

    def get_path(name: str, *args: Any, **kwargs: Any) -> str:
        return str(empty) if name == "scripts" else real(name, *args, **kwargs)

    rw.monkeypatch.setattr(sysconfig, "get_path", get_path)


def own_unset(rw: RowWorld) -> None:
    """The guard behind `init`'s own-tools reading: the library's config comes back with no
    `[own]` table, which no argv makes (every caller has given `--own-file` first)."""
    from poisson_tasks import config

    real = config.config_from_init_args

    def config_from_init_args(*args: Any, **kwargs: Any) -> Any:
        return dataclasses.replace(real(*args, **kwargs), own=None)

    rw.monkeypatch.setattr(config, "config_from_init_args", config_from_init_args)


def no_cap(rw: RowWorld) -> None:
    """The guard behind `run`'s cap check: the settings come back with neither cap, which the
    settings reader refuses in a file and no flag takes away."""
    from poisson_tasks import config
    from poisson_tasks.cli import _common

    real = _common.load_settings

    def load_settings(ctx: Any) -> Any:
        settings = real(ctx)
        limits = config.LimitsConfig(spend_usd=None, tokens=None,
                                     max_model_calls=settings.limits.max_model_calls,
                                     concurrency=settings.limits.concurrency)
        return dataclasses.replace(settings, limits=limits)

    patch_everywhere(rw.monkeypatch, "poisson_tasks.cli._common", "load_settings", load_settings)


def edit_after_resolve(rw: RowWorld) -> None:
    """The tool file changes once the plan is read, as an editor saving it while the command
    runs would: one byte is added after `resolve` returns the plan."""
    from poisson_tasks.cli import _common

    real = _common.resolve

    def resolve(*args: Any, **kwargs: Any) -> Any:
        plan = real(*args, **kwargs)
        if plan.own is not None:
            path = Path(plan.own["file"])
            path.write_bytes(path.read_bytes() + b"\n")
        return plan

    patch_everywhere(rw.monkeypatch, "poisson_tasks.cli._common", "resolve", resolve)


@contextlib.contextmanager
def held_port(rw: RowWorld) -> Iterator[None]:
    """Another listener on 127.0.0.1 at `<held port>` for the call: the same port for each form
    of the row, picked by the system the first time."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", rw.notes.get("port", 0)))
        sock.listen()
        rw.notes["port"] = sock.getsockname()[1]
        yield


@contextlib.contextmanager
def no_verifiers_around(rw: RowWorld) -> Iterator[None]:
    from tests.cm_support import no_verifiers

    with no_verifiers():
        yield


def held_before(rw: RowWorld) -> contextlib.AbstractContextManager[Any]:
    from tests.fd9_support import hold_lock

    return hold_lock(rw.notes["run folder"])


def lock_taken_mid_call(rw: RowWorld) -> None:
    """Another process takes the run folder after `run` has looked for a holder and before it
    takes the lock: the free key check makes the plan's folder and holds its lock, then answers
    as it would."""
    from poisson_tasks import providers
    from tests.fd9_support import hold_lock

    real = providers.check_key

    def check_key(*args: Any, **kwargs: Any) -> Any:
        folder = run_folder_of(rw)
        folder.mkdir(parents=True, exist_ok=True)
        rw.stack.enter_context(hold_lock(folder))
        return real(*args, **kwargs)

    patch_everywhere(rw.monkeypatch, "poisson_tasks.providers", "check_key", check_key)


# ---------------------------------------------------------------------------
# runs the run engine makes, once per session
# ---------------------------------------------------------------------------

_OWN_RUN: list[Path] = []


@contextlib.contextmanager
def suite_home() -> Iterator[None]:
    """The suite's own `HOME` and temporary folder while the block runs, the test's after."""
    saved = {name: os.environ.get(name) for name in _SUITE_ENVIRONMENT}
    saved_tempdir = tempfile.tempdir
    try:
        for name, value in _SUITE_ENVIRONMENT.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        tempfile.tempdir = None
        yield
    finally:
        tempfile.tempdir = saved_tempdir
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def own_scripted_run(request: pytest.FixtureRequest) -> Path:
    """One run of the acme set on own tools, one task per level, against the scripted model, which
    no published card measured.  Made once per process."""
    if _OWN_RUN:
        return _OWN_RUN[0]
    if shutil.which("uv") is None:
        pytest.skip("the `null` harness launches its program through uv")
    from poisson_tasks import config, runs
    from tests.o2_support import reference_model
    from tests.test_o2_run import own_bundles

    work = Path(request.getfixturevalue("tmp_path_factory").mktemp("rf-own-run"))
    (work / "tools.json").write_bytes(ACME.read_bytes())
    saved = os.environ.get("O2_API_KEY")
    os.environ["O2_API_KEY"] = "EMPTY"
    try:
        with reference_model() as model:
            flags = ["--provider", "openai-compatible", "--model", "scripted",
                     "--base-url", model.base_url, "--api-key-env", "O2_API_KEY", "--no-price",
                     "--token-cap", "1000000", "--recipe", "first-look", "--tasks-per-level",
                     "1", "--concurrency", "1", "--own-file", "tools.json",
                     *[w for flow in ACME_FLOWS for w in ("--own-flow", flow)]]
            plan = config.resolve_plan(config.config_from_init_args(flags), root=work)
            for bundle in own_bundles(plan):
                model.register(bundle)
            folder = runs.find_run(plan, work / "runs")
            with suite_home():
                result = runs.run_plan(plan, folder,
                                       caps={"spend_usd": None, "tokens": 1_000_000},
                                       concurrency=1, watchdog_seconds=300)
            assert result.verdict == "done", result
    finally:
        if saved is None:
            os.environ.pop("O2_API_KEY", None)
        else:
            os.environ["O2_API_KEY"] = saved
    _OWN_RUN.append(Path(folder.path))
    return _OWN_RUN[0]


# ---------------------------------------------------------------------------
# the walk
# ---------------------------------------------------------------------------


def _bad_intent(rw: RowWorld) -> None:
    own_file(rw)
    path = rw.work / "tasks.toml"
    text = path.read_text(encoding="utf-8")
    text = text.replace("# [own.intents]", "[own.intents]").replace(
        '# refund_order = "refund a customer\'s order"', 'no_such_tool = "do a thing"')
    assert "no_such_tool" in text
    path.write_text(text, encoding="utf-8")


def _typo_file(rw: RowWorld) -> None:
    offline_plan_file(rw, "--recipe", "custom", "--knob", "depth", "--levels", "1,3")
    path = rw.work / "tasks.toml"
    path.write_text(path.read_text(encoding="utf-8").replace('knob = "depth"', 'knob = "dpeth"', 1),
                    encoding="utf-8")


def _price_no_dollar_cap(rw: RowWorld, *, own: bool) -> None:
    if own:
        own_file(rw, price=True)
    else:
        offline_plan_file(rw, "--price", "1,0.5,2", "--price-read-on", "2026-01-01",
                          "--spend-cap", "5")
    path = rw.work / "tasks.toml"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    edited = ["tokens = 100000\n" if line.startswith("spend_usd = ") else line for line in lines]
    assert edited != lines
    path.write_text("".join(edited), encoding="utf-8")


def _overwrite(rw: RowWorld) -> None:
    (rw.work / "t").mkdir()
    (rw.work / "t" / "depth-d1.jsonl").write_text("kept\n", encoding="utf-8")


def _zip_without_card(rw: RowWorld) -> None:
    with zipfile.ZipFile(rw.work / "bundle.zip", "w") as bundle:
        bundle.writestr(zipfile.ZipInfo("notes.txt", date_time=(2026, 1, 1, 0, 0, 0)),
                        "no card here\n")


def _unreadable_card(rw: RowWorld) -> None:
    (rw.work / "c").mkdir()
    (rw.work / "c" / "artifact.json").write_text("{}\n", encoding="utf-8")


def _plan_world(rw: RowWorld) -> None:
    plan_file(rw)


def _other_empty(rw: RowWorld) -> None:
    run_copy(rw, "run")
    (rw.work / "other").mkdir()


def _other_unreadable(rw: RowWorld) -> None:
    run_copy(rw, "run")
    (rw.work / "other").mkdir()
    shutil.copy(RUN_042 / "plan.json", rw.work / "other" / "plan.json")


def _silent_run(rw: RowWorld, name: str = "silent") -> None:
    shutil.copytree(rw.fd4("silent"), rw.work / name)


def _other_refused(rw: RowWorld) -> None:
    run_copy(rw, "run")
    _silent_run(rw, "other")


def _record_there(rw: RowWorld) -> None:
    own_file(rw)
    (rw.work / "attempt.json").write_text("{}\n", encoding="utf-8")


def _out_is_a_file(rw: RowWorld) -> None:
    own_file(rw)
    (rw.work / "taken").write_text("a file, not a folder\n", encoding="utf-8")


def _junit_there(rw: RowWorld) -> None:
    own_file(rw)
    (rw.work / "results.xml").write_text("<testsuites/>\n", encoding="utf-8")


def _own_run(rw: RowWorld) -> None:
    shutil.copytree(rw.own_scripted(), rw.work / "own-run")


def _two_levels(rw: RowWorld) -> None:
    plan_file(rw, levels="1,3")


def started_run(rw: RowWorld) -> Path:
    """The settings file's plan, and its run folder as a run that has started leaves it: its
    `plan.json`, written by the run engine's own writer."""
    from poisson_tasks import config, runs

    plan_file(rw)
    folder = run_folder_of(rw)
    folder.mkdir(parents=True)
    settings = config.load_config(rw.work / "tasks.toml")
    runs._write_plan(folder, config.resolve_plan(settings, root=rw.work))
    return folder


def _started_elsewhere(rw: RowWorld) -> None:
    folder = started_run(rw)
    from poisson_tasks import config, provenance

    settings = config.load_config(rw.work / "tasks.toml")
    record = provenance.produced_by(config.resolve_plan(settings, root=rw.work))
    record = {**record, "segment": "started", "builtin_generator_hash": "0" * 64}
    (folder / "produced_by.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")


def _held_before(rw: RowWorld) -> None:
    folder = started_run(rw)
    (folder / "run.lock").write_bytes(b"")
    rw.notes["run folder"] = folder


def _not_tasks(rw: RowWorld) -> None:
    (rw.work / "x.jsonl").write_text("not a task line\n", encoding="utf-8")


def _blank_tasks(rw: RowWorld) -> None:
    (rw.work / "x.jsonl").write_text("\n\n", encoding="utf-8")


def _one_task_file(rw: RowWorld) -> None:
    from poisson_tasks import arms, task_lines, tasks

    bundle = tasks.generate(arms.arm_from_id("depth:d1"), 1)
    (rw.work / "x.jsonl").write_text(task_lines._data_from_bundle(bundle).model_dump_json() + "\n",
                                     encoding="utf-8")


def _junk_transcript(rw: RowWorld) -> None:
    (rw.work / "t.json").write_text('"not a transcript"\n', encoding="utf-8")


def _ended_transcript(rw: RowWorld) -> None:
    (rw.work / "t.json").write_text(
        '[{"content": "Done.", "calls": [], "finish_reason": "stop"}]\n', encoding="utf-8")


def _bad_tool_file(rw: RowWorld) -> None:
    (rw.work / "tools.json").write_text('{"tools": 5}\n', encoding="utf-8")


def _refused_tool(rw: RowWorld) -> None:
    """The acme set and one more tool, whose argument schema uses a word Tasks does not take."""
    held = json.loads(ACME.read_text(encoding="utf-8"))
    held["tools"].append({"name": "search_notes", "description": "Notes of a day.", "inputSchema": {
        "type": "object", "properties": {"day": {"type": "string"}},
        "oneOf": [{"required": ["day"]}]}})
    (rw.work / "tools.json").write_text(json.dumps(held) + "\n", encoding="utf-8")


def _no_recipe_tool_file(rw: RowWorld) -> None:
    """The acme set's three reads and none of its writes: no shipped knob reaches a set with no
    write to target, so no recipe fits."""
    held = json.loads(ACME.read_text(encoding="utf-8"))
    held["tools"] = [tool for tool in held["tools"]
                     if (tool.get("annotations") or {}).get("readOnlyHint")]
    (rw.work / "tools.json").write_text(json.dumps(held) + "\n", encoding="utf-8")


def _acme(rw: RowWorld) -> None:
    shutil.copy(ACME, rw.work / "tools.json")


def _other_list(rw: RowWorld) -> None:
    (rw.work / "tools.mcp.json").write_text('{"tools": []}\n', encoding="utf-8")


def _nan_tool_file(rw: RowWorld) -> None:
    lines = ACME_YAML.read_text(encoding="utf-8").splitlines(keepends=True)
    at = next(i for i, line in enumerate(lines) if line.startswith("openapi:")) + 1
    (rw.work / "tools.yaml").write_text("".join([*lines[:at], "x-odd: .nan\n", *lines[at:]]),
                                        encoding="utf-8")
    words = ["--own-file", "tools.yaml", "--tasks-per-level", "1", "--model", "fixture-reference",
             "--base-url", rw.model.base_url, "--api-key-env", KEY_VAR, "--no-price",
             "--token-cap", "1000000", "--recipe", "error-recovery"]
    write_config(rw.work / "tasks.toml", words)


def _bare(rw: RowWorld) -> Mapping[str, Any]:
    return {"package_root": str(rw.request.getfixturevalue("bare_package"))}


def _no_cards(rw: RowWorld) -> Mapping[str, Any]:
    root = Path(tempfile.mkdtemp(prefix="rf-no-cards-"))
    return {"package_root": str(package_copy(root, tokenizer=True))}


def _low_open_files(rw: RowWorld) -> Mapping[str, Any]:
    """A hard limit on open files below what a run of one episode needs."""
    from poisson_tasks import _open_files

    need = _open_files.needed(1)
    return {"soft": need - 1, "hard": need - 1}


def _answers(*words: str) -> Callable[[], Any]:
    return lambda: Answers(list(words))


def holdout_files(tools: str | None = None, **splits: Mapping[str, Any]) -> Callable[[RowWorld], None]:
    """Makes the settings files `<name>.toml` for `holdout`, each with what `ts_support.settings`
    takes: by default depth at 1 on the built-in tasks at seed 1."""
    def prepare(rw: RowWorld) -> None:
        for name, given in splits.items():
            options = {"dials": {"depth": (1,)}, "seeds": (1,), "tools": tools, **given}
            ts.settings(rw.work, f"{name}.toml", options.pop("dials"), **options)

    return prepare


def _write_text(rw: RowWorld, name: str, text: str) -> None:
    (rw.work / name).write_text(text, encoding="utf-8")


def _one_name_two_sets(rw: RowWorld) -> None:
    holdout_files("payments", train={"dials": {"faults": (0,)}, "split": "train"})(rw)
    holdout_files("acme", test={"dials": {"faults": (0,)}, "flags": (
        "--own-file", "acme.json", "--own-name", "payments")})(rw)


def _own_called_built_in(rw: RowWorld) -> None:
    holdout_files("acme", test={"dials": {"faults": (0,)}, "flags": (
        "--own-file", "acme.json", "--own-name", "built-in")})(rw)


def edit_before_tasks_are_made(rw: RowWorld) -> None:
    """The tool file changes after its hash is taken and before a task is made from it."""
    from poisson_tasks import runs

    real = runs.own_bundles

    def edited(*args: Any, **kwargs: Any) -> Any:
        path = rw.work / "tools.json"
        path.write_bytes(path.read_bytes() + b"\n")
        return real(*args, **kwargs)

    patch_everywhere(rw.monkeypatch, "poisson_tasks.runs", "own_bundles", edited)


HELD_OUT = ts.file_bytes({
    "schema": ts.FILE_SCHEMA, "poisson_tasks_version": "0.6.0", **ts.HASHES,
    "tokenizer": ts.TOKENIZER,
    "worlds": {"built-in": {"tools": ["submit"], "generator_version": "4"}},
    "train": [{"name": "train", "world": "built-in", "split": "train", "strictness": "strict",
               "arms": ["depth:d1"], "seeds": [1], "seed_list_hash": ts.seed_list_hash([1])}],
    "validation": [],
    "test": [{"name": "test", "world": "built-in", "split": "eval", "strictness": "strict",
              "arms": ["depth:d2"], "seeds": [1], "seed_list_hash": ts.seed_list_hash([1])}],
})
"""A held-out file written by hand, which a check reads as far as its log."""
NO_KEYS = ts.file_bytes({"schema": ts.FILE_SCHEMA})
TRAINED = {"world": "built-in", "arm": "depth:d1", "split": "train", "seed": 1, "trained": True}


def _checked(data: bytes = HELD_OUT, log: str | None = None) -> dict[str, Any]:
    """The argv and the folder of a check of a file with these bytes against its own hash."""
    def prepare(rw: RowWorld) -> None:
        (rw.work / "holdout.json").write_bytes(data)
        if log is not None:
            (rw.work / "log.jsonl").write_text(log, encoding="utf-8")

    argv = ("holdout", "--check", "holdout.json", "--hash", hashlib.sha256(data).hexdigest())
    return {"argv": argv if log is None else (*argv, "--log", "log.jsonl"), "prepare": prepare}


WALK: list[Row] = [
    # _card.py
    Row("_card.py:_folder#1", "card", ("card",), "no run of the plan yet",
        prepare=_plan_world, extra=True),
    Row("_card.py:_run_card#1", "card", ("card", "run", "--compare", "other"),
        "the other folder holds no plan.json",
        prepare=lambda rw: _other_empty(rw), extra=True),
    Row("_card.py:_run_card#2", "card", ("card", "nowhere"), "a run the card reader refuses",
        extra=True),
    Row("_card.py:_run_card#3", "card", ("card", "silent", "--compare", "published"),
        "--compare on this run's refused card", prepare=_silent_run, extra=True),
    Row("_card.py:_compare_runs#1", "card", ("card", "run", "--compare", "other"),
        "the other card unreadable", prepare=_other_unreadable, extra=True),
    Row("_card.py:_compare_runs#2", "card", ("card", "run", "--compare", "other"),
        "the other card refused", prepare=_other_refused, extra=True),
    Row("_card.py:_own_beside_published#1", "card", ("card", "own-run", "--compare", "published"),
        "own tools, no published card of the model: caught, verdict different",
        prepare=_own_run, extra=True, caught=True,
        writes=("own-run/card", "own-run/card/artifact.json", "own-run/card/card.md",
                "own-run/card/compare.md", "own-run/card/episodes.jsonl")),
    Row("_card.py:_published#1", "card", ("card", "--published"),
        "an install with no published card", fresh=True, fresh_job=_no_cards),
    Row("_card.py:_check#1", "card", ("card", "--check", "bundle.zip"),
        "a bundle with no artifact.json", prepare=_zip_without_card),
    Row("_card.py:_check#2", "card", ("card", "--check", "nowhere"),
        "a folder with no artifact.json"),
    Row("_card.py:_check_folder#1", "card", ("card", "--check", "c"),
        "a card that cannot be recomputed", prepare=_unreadable_card),
    Row("_card.py:_page#1", "card", ("card", "--page", "nowhere"),
        "a run the card reader refuses", extra=True),
    # _common.py
    Row("_common.py:need_verifiers#1", "export", ("export", "--to", "verifiers"),
        "verifiers is not installed", prepare=lambda rw: offline_plan_file(rw),
        around=no_verifiers_around),
    Row("_common.py:need_tokenizer#1", "generate",
        ("generate", "--arm", "depth:d1", "--tasks-per-level", "1"),
        "the tokenizer file is not there", fresh=True, fresh_job=_bare),
    Row("_common.py:load_settings#1", "generate", ("generate", "--config", "nowhere.toml"),
        "--config names a file that is not there"),
    Row("_common.py:load_settings#2", "generate", ("generate",),
        "a settings file the reader refuses", prepare=_typo_file),
    Row("_common.py:resolve#1", "generate", ("generate",),
        "a plan the reader refuses: an intent for a tool the set lacks", prepare=_bad_intent),
    Row("_common.py:refuse_overwrite#1", "generate",
        ("generate", "--arm", "depth:d1", "--tasks-per-level", "1", "--out", "t"),
        "generate --out onto a file that is there", prepare=_overwrite),
    Row("_common.py:refuse_seed_outside_plan#1", "generate",
        ("generate", "--show", "--arm", "depth:d1", "--tasks-per-level", "1", "--seed", "999999"),
        "a seed the plan does not hold"),
    # _doctor.py
    Row("_doctor.py:doctor#1", "doctor", ("doctor", "--show-command"), "no settings file"),
    Row("_doctor.py:doctor#2", "doctor", ("doctor", "--show-command"),
        "no init command writes the file", prepare=lambda rw: _price_no_dollar_cap(rw, own=False)),
    Row("_doctor.py:doctor#3", "doctor", ("doctor", "--fix"),
        "--fix without --yes off a terminal, the tokenizer file not there", fresh=True,
        fresh_job=_bare),
    # _export.py
    Row("_export.py:_to_prove#1", "export", ("export", "--to", "prove", "before", "after"),
        "no such folder; without Poisson Prove, or with an older one, that it is needed"),
    Row("_export.py:_eval_path#1", "export", ("export", "--to", "verifiers"),
        "verifiers' eval is not beside this Python", prepare=lambda rw: plan_file(rw),
        patch=no_scripts, extra=True),
    Row("_export.py:export#1", "export", ("export", "--to", "verifiers"),
        "a key endpoint on plain HTTP", prepare=lambda rw: plan_file(rw, base_url=PLAIN_HTTP),
        extra=True),
    Row("_export.py:export#2", "export", ("export", "--to", "verifiers"),
        "the run record refused: a tool file JSON cannot carry", prepare=_nan_tool_file,
        extra=True),
    # _generate.py
    Row("_generate.py:_plan#1", "generate", ("generate",), "no settings file and no --arm"),
    Row("_generate.py:generate#1", "generate", ("generate",),
        "own tools, the tool file changed since the plan", prepare=lambda rw: own_file(rw),
        patch=edit_after_resolve, writes=("tools.json",)),
    Row("_generate.py:generate#2", "generate", ("generate", "--arm", "landed:l1"),
        "an arm the built-in generator does not build"),
    Row("_generate.py:generate#3", "generate",
        ("generate", "--arm", "depth:d1", "--arm", "depth:d3", "--tasks-per-level", "1"),
        "the pin ledger refuses the contrast", patch=pins_refused),
    Row("_generate.py:_one_task#1", "generate", ("generate", "--show"),
        "own tools, the tool file changed since the plan", prepare=lambda rw: own_file(rw),
        patch=edit_after_resolve, writes=("tools.json",)),
    Row("_generate.py:_one_task#2", "generate", ("generate", "--show", "--arm", "landed:l1"),
        "a task the built-in generator does not build"),
    Row("_generate.py:pick_task#1", "generate",
        ("generate", "--show", "--arm", "depth:d1", "--tasks-per-level", "1", "--task", "5"),
        "--task out of range"),
    # _holdout.py
    Row("_holdout.py:__init__#1", "holdout", ("holdout", "--test", "nowhere.toml"),
        "no settings file at the path"),
    Row("_holdout.py:__init__#2", "holdout", ("holdout", "--test", "test.toml"),
        "a settings file the library refuses",
        prepare=lambda rw: _write_text(rw, "test.toml", "version = 1\n[measure\n")),
    Row("_holdout.py:world_entry#1", "holdout", ("holdout", "--test", "tasks.toml"),
        "a tool file JSON cannot carry", prepare=_nan_tool_file),
    Row("_holdout.py:_refuse_lists#1", "holdout",
        ("holdout", "--train", "train.toml", "--test", "test.toml"),
        "--train on the eval split", prepare=holdout_files(train={}, test={"seeds": (2,)})),
    Row("_holdout.py:_refuse_lists#2", "holdout", ("holdout", "--test", "test.toml"),
        "--test on the train split", prepare=holdout_files(test={"split": "train"})),
    Row("_holdout.py:_refuse_lists#3", "holdout", ("holdout", "--test", "test.toml"),
        "own tools with the built-in tasks' name", prepare=_own_called_built_in),
    Row("_holdout.py:_refuse_lists#4", "holdout",
        ("holdout", "--test", "test.toml", "--test", "test=other.toml"),
        "two lists of one role, name and world",
        prepare=holdout_files(test={}, other={"seeds": (2,)})),
    Row("_holdout.py:_worlds#1", "holdout",
        ("holdout", "--train", "train.toml", "--test", "test.toml"),
        "one name for two sets of tools", prepare=_one_name_two_sets),
    Row("_holdout.py:_make#1", "holdout", ("holdout", "--test", "test.toml"),
        "the tool file changed since its hash was taken",
        prepare=holdout_files("payments", test={"dials": {"faults": (0,)}}),
        patch=edit_before_tasks_are_made, writes=("tools.json",)),
    Row("_holdout.py:_refuse_overlap#1", "holdout",
        ("holdout", "--train", "train.toml", "--validation", "val.toml", "--test", "test.toml"),
        "a seed in two roles", prepare=holdout_files(
            train={"split": "train", "seeds": (1, 2)}, val={"split": "train", "seeds": (2, 3)},
            test={})),
    Row("_holdout.py:_write#1", "holdout",
        ("holdout", "--test", "test.toml", "--out", "missing/holdout.json"),
        "no folder for the file", prepare=holdout_files(test={})),
    Row("_holdout.py:_held#1", "holdout", why="not a held-out file",
        **_checked(b'{"schema": "another/1"}\n')),
    Row("_holdout.py:need#1", "holdout", why="a held-out file without its keys",
        **_checked(NO_KEYS)),
    Row("_holdout.py:read_log#1", "holdout",
        (*_checked()["argv"], "--log", "missing.jsonl"), "no log at the path",
        prepare=_checked()["prepare"]),
    Row("_holdout.py:read_log#2", "holdout", why="an empty log", **_checked(log="")),
    Row("_holdout.py:read_log#3", "holdout", why="a log line with a key given twice",
        **_checked(log=json.dumps(TRAINED)[:-1] + ', "trained": false}\n')),
    Row("_holdout.py:read_log#4", "holdout", why="a log line that is no JSON object",
        **_checked(log='{"world": "built')),
    Row("_holdout.py:read_log#5", "holdout", why="a log line without a key",
        **_checked(log='{"world": "built-in"}\n')),
    Row("_holdout.py:read_log#6", "holdout", why="a log line with a value of the wrong kind",
        **_checked(log=json.dumps({**TRAINED, "seed": True}) + "\n")),
    Row("_holdout.py:read_log#7", "holdout", why="a log line whose task_id is no whole id",
        **_checked(log=json.dumps({**TRAINED, "task_id": "abc"}) + "\n")),
    Row("_holdout.py:_check#1", "holdout",
        ("holdout", "--check", "missing.json", "--hash", "0" * 64), "no file at --check"),
    Row("_holdout.py:_check#2", "holdout", why="a log with nothing trained on",
        **_checked(log=json.dumps({**TRAINED, "trained": False}) + "\n")),
    Row("_holdout.py:_check#3", "holdout", why="a log with task ids and no settings files",
        **_checked(log=json.dumps({**TRAINED, "task_id": "0" * 64}) + "\n")),
    # _init.py
    Row("_init.py:init#1", "init", ("init",), "stdin is not a terminal and no --yes"),
    Row("_init.py:init#2", "init", ("init", *QUIET), "tasks.toml is already there",
        prepare=lambda rw: offline_plan_file(rw)),
    Row("_init.py:init#3", "init",
        ("init", "--yes", "--no-fetch", "--base-url", PLAIN_HTTP, "--model", "m",
         "--provider", "openai-compatible", "--api-key-env", KEY_VAR),
        "a key endpoint on plain HTTP"),
    Row("_init.py:_read_own#1", "init", ("init", *QUIET, "--own-file", "tools.json"),
        "guard: the config comes back with no [own] table", prepare=_acme, patch=own_unset),
    Row("_init.py:_read_own#2", "init", ("init", *QUIET, "--own-file", "missing.json"),
        "the tool file cannot be read"),
    Row("_init.py:_read_own#3", "init",
        ("init", *QUIET, "--own-file", "tools.json", "--own-read", "search_notes"),
        "a tool Tasks refused, named as one that reads", prepare=_refused_tool),
    Row("_init.py:_read_own#4", "init", ("init", *QUIET, "--own-file", "tools.json"),
        "the reader refuses the tool file", prepare=_bad_tool_file),
    Row("_init.py:_list_server#1", "init",
        ("init", "--no-fetch", "--no-check-key", "--mcp-command", "<server>"),
        "the dialogue asks to start the server, and the answer is no",
        stdin=_answers("", "", "", "", "", "n")),
    Row("_init.py:_list_server#2", "init", ("init", *QUIET, "--mcp-command", "<failing>"),
        "the listing refused"),
    Row("_init.py:_list_server#3", "init", ("init", *QUIET, "--mcp-command", "<server>"),
        "another list is already there", prepare=_other_list),
    Row("_init.py:_default_recipe#1", "init", ("init", *QUIET, "--own-file", "tools.json"),
        "no recipe fits the set", prepare=_no_recipe_tool_file),
    # _run.py
    Row("_run.py:run#1", "run", ("run", "--yes"), "Windows", prepare=_plan_world, patch=windows,
        extra=True),
    Row("_run.py:run#2", "run", ("run", "--spend-cap", "1", "--yes"),
        "a cap in dollars where the settings hold no price",
        prepare=lambda rw: plan_file(rw, priced=False, spend_cap=None, token_cap=1_000_000),
        extra=True),
    Row("_run.py:run#3", "run", ("run", "--yes"),
        "guard: the settings come back with no cap", prepare=_plan_world, patch=no_cap,
        extra=True),
    Row("_run.py:run#4", "run", ("run", "--yes"), "the open-files limit too low",
        prepare=_plan_world, fresh=True, fresh_job=_low_open_files, extra=True),
    Row("_run.py:run#5", "run", ("run", "--run", "nowhere", "--yes"),
        "the run folder refused", prepare=_plan_world, extra=True),
    Row("_run.py:run#6", "run", ("run", "--yes"), "a key endpoint on plain HTTP",
        prepare=lambda rw: plan_file(rw, base_url=PLAIN_HTTP), extra=True),
    Row("_run.py:run#7", "run", ("run", "--yes"),
        "own tools, the tool file changed since the plan", prepare=lambda rw: own_file(rw),
        patch=edit_after_resolve, extra=True, writes=("tools.json",)),
    Row("_run.py:run#8", "run", ("run", "--yes"), "the pin ledger refuses the contrast",
        prepare=_two_levels, patch=pins_refused, extra=True),
    Row("_run.py:run#9", "run", ("run", "--yes"),
        "the folder was started with another generator", prepare=_started_elsewhere,
        extra=True),
    Row("_run.py:run#10", "run", ("run", "--yes"),
        "the key's variable is not set, after the plan",
        prepare=_plan_world, patch=lambda rw: rw.monkeypatch.delenv(KEY_VAR), extra=True),
    Row("_run.py:run#11", "run", ("run", "--yes"), "the key refused, after the plan",
        prepare=lambda rw: plan_file(rw, model="fixture-401"), extra=True),
    Row("_run.py:run#12", "run", ("run", "--yes"), "over the cap, after the plan",
        prepare=lambda rw: plan_file(rw, spend_cap=0.0001), extra=True),
    Row("_run.py:run#13", "run", ("run",), "stdin is not a terminal and no --yes, after the plan",
        prepare=_plan_world, extra=True),
    Row("_run.py:_refuse_held#1", "run", ("run", "--yes"),
        "the run folder held by another process before the call", prepare=_held_before,
        around=held_before, extra=True),
    Row("_run.py:_locked#1", "run", ("run", "--yes"),
        "the run folder taken by another process after the plan", prepare=_plan_world,
        patch=lock_taken_mid_call, extra=True,
        writes=("runs", "<run folder>", "<run folder>/run.lock")),
    # _verify.py
    Row("_verify.py:_bundle#1", "verify", ("verify", "--tasks", "missing.jsonl", "--self-check"),
        "no file at --tasks"),
    Row("_verify.py:_bundle#2", "verify", ("verify", "--tasks", "x.jsonl", "--self-check"),
        "not a file generate wrote", prepare=_not_tasks),
    Row("_verify.py:_bundle#3", "verify", ("verify", "--tasks", "x.jsonl", "--self-check"),
        "a file with no task", prepare=_blank_tasks),
    Row("_verify.py:_bundle#4", "verify",
        ("verify", "--tasks", "x.jsonl", "--task", "9", "--self-check"),
        "--task out of range of the file", prepare=_one_task_file),
    Row("_verify.py:_bundle#5", "verify", ("verify", "--self-check"), "no task named"),
    Row("_verify.py:_bundle#6", "verify",
        ("verify", "--arm", "depth:d1", "--task", "999", "--self-check"),
        "--task out of range of the plan"),
    Row("_verify.py:_bundle#7", "verify", ("verify", "--arm", "landed:l1", "--self-check"),
        "an arm the generator makes no built-in task for"),
    Row("_verify.py:verify#1", "verify", ("verify", "--arm", "depth:d1", "--task", "1"),
        "neither --self-check nor --transcript"),
    Row("_verify.py:_transcript#1", "verify",
        ("verify", "--arm", "depth:d1", "--task", "1", "--transcript", "missing.json"),
        "no transcript at the path"),
    Row("_verify.py:_transcript#2", "verify",
        ("verify", "--arm", "depth:d1", "--task", "1", "--transcript", "t.json"),
        "a transcript in no form", prepare=_junk_transcript),
    Row("_verify.py:_transcript#3", "verify",
        ("verify", "--arm", "depth:d1", "--task", "1", "--transcript", "t.json", "--reply", "Done."),
        "--reply for a transcript that ends with a reply", prepare=_ended_transcript),
    # _serve.py: each with --http, since --json needs it
    Row("_serve.py:serve#1", "serve", ("serve", "--arm", "depth:d1", "--task", "1", "--http"),
        "a built-in task"),
    Row("_serve.py:serve#2", "serve",
        ("serve", "--arm", OWN_ARM, "--task", "1", "--http", "--record", "missing/attempt.json"),
        "no folder for the record", prepare=lambda rw: own_file(rw)),
    Row("_serve.py:serve#3", "serve",
        ("serve", "--arm", OWN_ARM, "--task", "1", "--http", "--record", "attempt.json"),
        "the record is already there", prepare=_record_there),
    Row("_serve.py:serve#4", "serve",
        ("serve", "--arm", OWN_ARM, "--task", "1", "--http", "--port", "<held port>"),
        "the port is in use", prepare=lambda rw: own_file(rw), around=held_port),
    # _test.py: each before any folder is made or any agent starts
    Row("_test.py:test#1", "test", ("test", "--agent", "true"), "Windows",
        prepare=lambda rw: own_file(rw), patch=windows),
    Row("_test.py:test#2", "test", ("test", "--agent", "true"), "a plan with no [own] table",
        prepare=lambda rw: plan_file(rw, base_url=PLAIN_HTTP)),
    Row("_test.py:test#3", "test", ("test", "--agent", "no-such-agent-for-the-refusal-walk"),
        "the agent's command is not found", prepare=lambda rw: own_file(rw)),
    Row("_test.py:test#4", "test", ("test", "--agent", "true", "--out", "taken"),
        "--out names a file", prepare=_out_is_a_file),
    Row("_test.py:test#5", "test", ("test", "--agent", "true", "--junit", "missing/results.xml"),
        "no folder for the JUnit file", prepare=lambda rw: own_file(rw)),
    Row("_test.py:test#6", "test", ("test", "--agent", "true", "--junit", "results.xml"),
        "the JUnit file is already there", prepare=_junit_there),
    # exit-1 endings that are not a raise
    Row("ending:card-refused", "card", ("card", "silent"),
        "a card the gates refuse: its document, verdict refused", prepare=_silent_run,
        extra=True, ending="refused", writes=("silent/card", "silent/card/episodes.jsonl")),
    Row("ending:run-answered-no", "run", ("run",),
        "the question answered no: its document, verdict stopped", prepare=_plan_world,
        stdin=_answers("n"), extra=True, ending="stopped"),
]


def resolved(row: Row, world: World) -> Row:
    """`row` with its placeholders filled for `world`."""
    if not any(word.startswith("<") for word in row.argv):
        return row
    import shlex

    server = shlex.join([sys.executable, str(MCP_SERVER), "pages", str(world.tmp / "server.log"),
                         str(world.tmp / "server.marker")])
    words = tuple(server if w == "<server>" else failing_command() if w == "<failing>" else w
                  for w in row.argv)
    return dataclasses.replace(row, argv=words)


def expected_writes(row: Row, rw_work: Path, pair: Pair) -> list[str]:
    """The row's `writes`, with `<run folder>` read from the folder the call ran in."""
    out = []
    for name in row.writes:
        if name.startswith("<run folder>"):
            folders = [k for k, v in pair.json.work.items()
                       if v is None and k.startswith("runs/") and k.count("/") == 1]
            assert len(folders) == 1, folders
            name = name.replace("<run folder>", folders[0])
        out.append(name)
    return sorted(out)


__all__ = ["Row", "WALK", "Site", "sites", "raises_of", "run_row", "site_held", "written",
           "schema_of", "resolved", "expected_writes", "VERB_MODULES"]
