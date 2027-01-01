"""`run`'s four refusals after its plan is shown, under `--json`: the refusal's document with the
plan's figures, frozen as tests.

`run` shows its plan before four of its refusals: the key's variable not set, the estimate over the
cap, stdin not a terminal without `--yes`, and the run folder taken by another process between the
check for a holder and the lock.  Under `--json` each prints one document with the verdict
`refused`, the refusal's sentence, `next` holding the suggested command when there is one, and the
plan document's six `data` keys (`episodes`, `left`, `model`, `folder`, `estimate`, `cap`) with the
plan's values, so a program that read the plan's figures at exit 1 still finds them.

The invariant, **I14.6**: for each of the four, the document is that; nothing is spent (the
served fixture model receives no request but the free key check's, a `GET` of the model, which
runs before the plan, and with no key not even that); after the first three no run folder exists,
and after the fourth the run folder is the one the other holder made, holding only its lock.

The plan's values are read from `run --dry-run --offline --json` from the same start, which
prints the plan's document and stops (`--offline` skips the key check, so the fourth row's other
holder does not take the folder for it).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.fd5_support import World, invoke, strict_json, world
from tests.rf_support import WALK, Row, _empty, resolved, run_row

__all__ = ["world"]

PLAN_KEYS = ("episodes", "left", "model", "folder", "estimate", "cap")
AFTER_THE_PLAN = {row.site: row for row in WALK
                  if row.site in ("_run.py:run#10", "_run.py:run#11", "_run.py:run#12",
                                  "_run.py:run#13", "_run.py:_locked#1")}
SUGGESTS = {"_run.py:run#10": False, "_run.py:run#11": False, "_run.py:run#12": True,
            "_run.py:run#13": False, "_run.py:_locked#1": False}
"""Whether the refusal suggests a command: over the cap, `run --spend-cap` with a cap that holds
the estimate; the other four, none."""


def the_plan(row: Row, world: World, monkeypatch: pytest.MonkeyPatch,
             request: pytest.FixtureRequest) -> dict[str, Any]:
    """The plan document `run --dry-run --offline --json` prints from the row's start."""
    from tests.rf_support import RowWorld

    rw = RowWorld(world, monkeypatch, request)
    for folder in (world.work, world.home, world.tmp):
        _empty(folder)
    row.prepare(rw)
    ran = invoke(["run", "--dry-run", "--offline", "--json"], prog="poisson-tasks",
                 monkeypatch=monkeypatch, check=False)
    assert ran.code == 0, ran
    document = strict_json(ran.out)
    assert document["verdict"] == "plan", document
    return {key: document[key] for key in PLAN_KEYS}


@pytest.mark.parametrize("site", list(AFTER_THE_PLAN))
def test_rf_i14_6_a_refusal_after_the_plan_is_refused_with_the_plans_figures(
    site: str, world: World, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest,
) -> None:
    row = resolved(AFTER_THE_PLAN[site], world)
    pair = run_row(row, world, monkeypatch, request, forms=("json",))
    data = pair.json
    assert [str(s) for s in data.reached] == [site], str(data)
    assert data.code == 1, data
    document = strict_json(data.out)
    errors = [line for line in data.err.splitlines() if line.startswith("error: ")]
    assert len(errors) == 1, data
    assert document["verdict"] == "refused", document
    assert document["sentence"] == errors[0].removeprefix("error: "), document
    if SUGGESTS[site]:
        assert document.get("next") and document["next"][0].startswith("poisson-tasks run "), \
            document
    else:
        assert "next" not in document, document
    plan = the_plan(row, world, monkeypatch, request)
    assert {key: document.get(key) for key in PLAN_KEYS} == plan, (document, plan)


@pytest.mark.parametrize("site", list(AFTER_THE_PLAN))
def test_rf_i14_6_nothing_is_spent_and_no_run_folder_is_made(
    site: str, world: World, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest,
) -> None:
    row = resolved(AFTER_THE_PLAN[site], world)
    pair = run_row(row, world, monkeypatch, request, forms=("json",))
    data = pair.json
    assert [str(s) for s in data.reached] == [site], str(data)
    assert data.code == 1, data
    assert bool(data.requests) == (site != "_run.py:run#10"), \
        "the free key check asks the model first, and there is none with no key"
    assert all(method == "GET" and "/models" in path for method, path in data.requests), \
        data.requests
    folders = sorted(name for name, body in data.work.items()
                     if body is None and name.startswith("runs/") and name.count("/") == 1)
    if site == "_run.py:_locked#1":
        assert len(folders) == 1, folders
        inside = sorted(name for name in data.work if name.startswith(folders[0] + "/"))
        assert inside == [folders[0] + "/run.lock"], inside
        assert data.work[folders[0] + "/run.lock"] == b"", "the holder writes nothing in it"
    else:
        assert folders == [], folders
