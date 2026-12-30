"""Two fixes of `verify` on the routes main adds: `verify` on your own tools, the transcript in an
object, and `--reply`.

`tests/test_cr_generate_verify.py` and `tests/test_cr_own_order.py` hold the two fixes on the routes
the release line has.  Main's `verify` also judges a task on your own tools (named by `--arm` with a
settings file that has `[own]`, or by a tasks file `generate` wrote on them), reads a fourth form of
transcript (`{"schema": "poisson-tasks.transcript/1", "turns": [...]}`) and takes `--reply`.  What
is held on those:

- **A traces row of a task on your own tools is judged on its calls in the order made.**  The run
  recorded in `tests/fixtures/cr/own-run-0.4.7/` was made against the scripted reference model on
  the acme set whose writes answer with a bare number.  Each of its four rows, given to `verify
  --transcript` in that folder, gets the verdict the run's own scorer gives (the calls in the order
  made), with and without `--json`, whether the task is named by `--arm` and `--seed` or by the
  tasks file `generate` writes there.  The rows are ones where the calls ordered by the numbers
  their answers open with get another verdict, so a reader that orders them that way fails here.
- **The tokenizer check comes before the transcript is read.**  On a copy of the package without
  the tokenizer file, `verify --transcript` is refused exactly as `verify --self-check` is (exit 1,
  the same one line and the same next command), on your own tools in every form `verify` reads,
  on the built-in tasks in the object form, and with `--reply`, with and without `--json`.  On an
  install without the verifiers extra a traces row is refused for the tokenizer file too, and not
  for the extra: the file is missing first.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from tests.fd5_support import (
    REPO,
    World,
    bare_package,
    error_lines,
    fresh,
    invoke,
    next_commands,
    strict_json,
    world,
    write_config,
)

__all__ = ["bare_package", "world"]

PROG = "poisson-tasks"
RECORDED = REPO / "tests" / "fixtures" / "cr" / "own-run-0.4.7"
ROWS = (("shape-w1", 1), ("shape-w1", 2), ("shape-w2", 1), ("shape-w2", 2))
"""Each recorded row: its arm's folder and its line, counted from 1."""
ACME = REPO / "tests" / "fixtures" / "o1" / "acme-mcp-tools-list.json"
ACME_FLOWS = ("search_orders.orders[].order_id:get_order.order_id",
              "get_order.order_id:refund_order.order_id")


def call(argv: list[str], monkeypatch: pytest.MonkeyPatch) -> Any:
    return invoke(argv, prog=PROG, monkeypatch=monkeypatch, check=True)


# ---------------------------------------------------------------------------
# a traces row on your own tools, judged on its calls in the order made
# ---------------------------------------------------------------------------


def recorded_line(folder: str, line: int) -> str:
    path = RECORDED / "runs" / "custom-scripted" / folder / "traces.jsonl"
    return path.read_text(encoding="utf-8").splitlines()[line - 1]


def recorded_row(folder: str, line: int) -> dict[str, Any]:
    """A recorded row, read afresh: validating a trace changes the dict it is handed."""
    row: dict[str, Any] = json.loads(recorded_line(folder, line))
    return row


def made_in_order(trace: dict[str, Any]) -> tuple[list[tuple[str, Any]], str | None]:
    """The sampled calls of a written trace in the order they were made, read from its nodes as
    written, and its final reply, if it ended with one."""
    calls: list[tuple[str, Any]] = []
    reply: str | None = None
    for node in trace["nodes"]:
        message = node.get("message") or {}
        if node.get("sampled") and message.get("role") == "assistant":
            made = message.get("tool_calls") or []
            for call in made:
                calls.append((call["name"], json.loads(call["arguments"] or "{}")))
            reply = None if made else str(message.get("content") or "")
    return calls, reply


def verdicts_of(row: dict[str, Any]) -> tuple[str, str]:
    """The strict label of the row's calls judged in the order made, one per turn as the harness
    sent them, and the one its calls ordered by the numbers their answers open with get."""
    import verifiers.v1 as vf

    from poisson_tasks import _wheel
    from poisson_tasks.export import _ordered_turns
    from poisson_tasks.own.export import _EXPORT_FORMAT, OwnTaskData, bundle_from_data
    from poisson_tasks.own.verdict import verify
    from poisson_tasks.tasks import Turn

    written = row["traces"][0]
    bundle = bundle_from_data(OwnTaskData.model_validate(written["task"]["data"]))
    limit = written.get("stop_condition") == "max_turns"
    calls, reply = made_in_order(written)
    turns = [Turn(content="", calls=(call,), finish_reason="tool_calls") for call in calls]
    if reply is not None:
        turns.append(Turn(content=reply, calls=(), finish_reason="stop"))
    made = verify(bundle, tuple(turns), reply is not None, limit, _EXPORT_FORMAT)
    trace = _wheel.type_adapter(vf.Trace).validate_python(
        _wheel.as_written_today(json.loads(json.dumps(written))))
    by_number_turns, ended = _ordered_turns(trace)
    by_number = verify(bundle, by_number_turns, ended, limit, _EXPORT_FORMAT)
    return made.strict_label, by_number.strict_label


@pytest.fixture
def recorded_folder(world: World) -> Path:
    """The recorded run's folder, copied into the test's working folder: its settings file (with
    `[own]`), its tool file and its run."""
    for name in ("tasks.toml", "tools.json"):
        shutil.copy(RECORDED / name, world.work / name)
    return world.work


def test_the_recorded_rows_get_another_verdict_with_their_calls_ordered_by_number() -> None:
    """Guard: the rows are the reference model's, so passed in the order made, and fail with
    their calls ordered by number, so the tests below can fail."""
    for folder, line in ROWS:
        made, by_number = verdicts_of(recorded_row(folder, line))
        assert (made, by_number != "passed") == ("passed", True), (folder, line, by_number)


def task_named(how: str, row: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
               work: Path) -> list[str]:
    """The flags that name the row's task: `--arm` and `--seed`, or the tasks file `generate`
    writes in the settings file's folder and the row's place in it."""
    data = row["traces"][0]["task"]["data"]
    if how == "arm":
        return ["--arm", data["arm_id"], "--seed", str(data["seed"])]
    made = call(["generate", "--arm", data["arm_id"]], monkeypatch)
    assert made.code == 0, made
    path = work / "tasks" / f"{data['arm_id'].replace(':', '-')}.jsonl"
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    (place,) = [n for n, task in enumerate(lines, 1) if task["seed"] == data["seed"]]
    # The same task: main's generator label for your own tools enters the id, nothing else.
    for field in ("request", "reference_calls", "steps", "tools", "file_digest"):
        assert lines[place - 1][field] == data[field], field
    return ["--tasks", str(path.relative_to(work)), "--task", str(place)]


@pytest.mark.parametrize("how", ["arm", "tasks file"])
@pytest.mark.parametrize(("folder", "line"), ROWS, ids=[f"{f}-{n}" for f, n in ROWS])
def test_verify_on_your_own_tools_judges_a_traces_row_on_its_calls_in_the_order_made(
    folder: str, line: int, how: str, recorded_folder: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    made, _by_number = verdicts_of(recorded_row(folder, line))
    attempt = recorded_folder / "attempt.json"
    attempt.write_text(recorded_line(folder, line), encoding="utf-8")
    task = task_named(how, recorded_row(folder, line), monkeypatch, recorded_folder)
    plain = call(["verify", *task, "--transcript", "attempt.json"], monkeypatch)
    assert plain.code == (0 if made == "passed" else 4), plain
    assert plain.out.split()[0] == made, plain
    judged = call(["verify", *task, "--transcript", "attempt.json", "--json"], monkeypatch)
    held = strict_json(judged.out)
    assert (judged.code, held["strict"], held["form"]) == (plain.code, made, "traces"), judged


# ---------------------------------------------------------------------------
# the tokenizer file before the transcript, on main's routes
# ---------------------------------------------------------------------------

FORMS = {
    "openai chat messages": [{"role": "assistant", "content": "Done."}],
    "a verifiers traces row": {"traces": [{"stop_condition": "max_turns"}]},
    "this tool's own turns": [{"content": "Done.", "calls": [], "finish_reason": "stop"}],
    "this tool's own turns in an object": {"schema": "poisson-tasks.transcript/1", "turns": [],
                                           "turn_limit_hit": True},
}


def test_the_transcript_forms_are_every_form_verify_reads() -> None:
    """Guard: the forms below are every form `verify --transcript` reads on main."""
    from poisson_tasks import transcripts

    read = {transcripts.read_transcript(json.dumps(FORMS[form])).form
            for form in FORMS if form != "a verifiers traces row"}
    assert read | {transcripts.TRACES_FORM} == {
        transcripts.OPENAI_FORM, transcripts.TRACES_FORM, transcripts.TURNS_FORM,
        transcripts.OBJECT_FORM}
    assert transcripts.is_traces_row(FORMS["a verifiers traces row"])


def own_settings(work: Path) -> None:
    """A settings file with `[own]`: the acme tool set with its two flows, depth at 1, one task
    per level."""
    shutil.copy(ACME, work / "tools.json")
    write_config(work / "tasks.toml", [
        "--own-file", "tools.json", *[w for flow in ACME_FLOWS for w in ("--own-flow", flow)],
        "--recipe", "custom", "--knob", "depth", "--levels", "1", "--tasks-per-level", "1",
        "--no-price", "--token-cap", "1000000",
    ])


def refused_as_the_self_check(world: World, bare: Path, task: list[str], form: str,
                              tail: list[str]) -> None:
    attempt = world.work / "attempt.json"
    attempt.write_text(json.dumps(FORMS[form]), encoding="utf-8")
    job = {"package_must_be": str(bare)}
    reference = fresh(["verify", *task, "--self-check", *tail], prog=PROG, world=world,
                      package_root=bare, job=job)
    assert reference.code == 1, reference
    (line,) = error_lines(reference)
    assert "tokenizer file" in line, reference
    assert next_commands(reference.out + reference.err) == [f"{PROG} doctor --fix --yes"], reference
    judged = fresh(["verify", *task, "--transcript", str(attempt), *tail], prog=PROG, world=world,
                   package_root=bare, job=job)
    assert (judged.code, judged.out, judged.err) == (
        reference.code, reference.out, reference.err), (str(reference), str(judged))


def named(how: str, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    ran = call(["generate", "--arm", "depth:d1", *([] if Path("tasks.toml").exists()
                                                    else ["--tasks-per-level", "1"])],
               monkeypatch)
    assert ran.code == 0, ran
    return (["--tasks", "tasks/depth-d1.jsonl", "--task", "1"] if how == "tasks file"
            else ["--arm", "depth:d1", "--task", "1"])


@pytest.mark.parametrize("how", ["tasks file", "arm"])
@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
@pytest.mark.parametrize("form", list(FORMS))
def test_on_your_own_tools_a_transcript_without_the_tokenizer_file_is_refused_as_the_self_check(
    form: str, as_json: bool, how: str, world: World, monkeypatch: pytest.MonkeyPatch,
    bare_package: Path,
) -> None:
    own_settings(world.work)
    task = named(how, monkeypatch)
    refused_as_the_self_check(world, bare_package, task, form, ["--json"] if as_json else [])


@pytest.mark.parametrize("how", ["tasks file", "arm"])
@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
def test_a_transcript_in_an_object_without_the_tokenizer_file_is_refused_as_the_self_check(
    as_json: bool, how: str, world: World, monkeypatch: pytest.MonkeyPatch, bare_package: Path,
) -> None:
    task = named(how, monkeypatch)
    refused_as_the_self_check(world, bare_package, task, "this tool's own turns in an object",
                              ["--json"] if as_json else [])


@pytest.mark.parametrize("tools", ["built-in", "own"])
@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
@pytest.mark.parametrize("form", ["a verifiers traces row", "openai chat messages"])
def test_with_reply_a_transcript_without_the_tokenizer_file_is_refused_as_the_self_check(
    form: str, as_json: bool, tools: str, world: World, monkeypatch: pytest.MonkeyPatch,
    bare_package: Path,
) -> None:
    if tools == "own":
        own_settings(world.work)
    task = named("arm", monkeypatch)
    tail = ["--reply", "Done.", *(["--json"] if as_json else [])]
    attempt = world.work / "attempt.json"
    attempt.write_text(json.dumps(FORMS[form]), encoding="utf-8")
    job = {"package_must_be": str(bare_package)}
    reference = fresh(["verify", *task, "--self-check", *(["--json"] if as_json else [])],
                      prog=PROG, world=world, package_root=bare_package, job=job)
    judged = fresh(["verify", *task, "--transcript", str(attempt), *tail], prog=PROG,
                   world=world, package_root=bare_package, job=job)
    assert reference.code == 1, reference
    assert (judged.code, judged.out, judged.err) == (
        reference.code, reference.out, reference.err), (str(reference), str(judged))


# ---------------------------------------------------------------------------
# card --compare on a run an earlier version scored out of order
# ---------------------------------------------------------------------------

COMPARES = {
    "published": ["runs/custom-scripted", "--compare", "published"],
    "another run": ["runs/custom-scripted", "--compare", "runs/again"],
    "beside another run": ["runs/again", "--compare", "runs/custom-scripted"],
}
"""`card --compare`, which main adds: against the published cards, and run against run, with the
run scored out of order on either side (`runs/again` is a copy of it)."""


@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
@pytest.mark.parametrize("compare", list(COMPARES))
def test_card_compare_refuses_a_run_an_earlier_version_scored_out_of_order(
    compare: str, as_json: bool, world: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    shutil.copytree(RECORDED, world.work, dirs_exist_ok=True)
    shutil.copytree(world.work / "runs" / "custom-scripted", world.work / "runs" / "again")
    before = sorted(str(path.relative_to(world.work)) for path in world.work.rglob("*"))
    plain = call(["card", *COMPARES[compare]], monkeypatch)
    assert (plain.code, plain.out) == (1, ""), plain
    (line,) = error_lines(plain)
    assert "earlier version" in line and "out of order" in line and "again" in line, plain
    if as_json:
        judged = call(["card", *COMPARES[compare], "--json"], monkeypatch)
        held = strict_json(judged.out)
        assert (judged.code, held["verdict"]) == (1, "refused"), judged
        assert held["sentence"] == line.removeprefix("error: "), judged
    after = sorted(str(path.relative_to(world.work)) for path in world.work.rglob("*"))
    assert after == before, "card wrote something"
