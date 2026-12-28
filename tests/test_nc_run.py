"""Where `run`'s plan names the arguments a verdict does not compare, frozen as tests.  It needs the
`verifiers` extra, as `run` does.

- **NC3.1**: `run --dry-run` has the same row as `generate`, after `your tools`, and `--json` the
  same list; the payments set has neither.
"""

from __future__ import annotations

import pytest

from tests import nc_support as nc
from tests import pb_support as pb
from tests.fd5_support import World, invoke, strict_json, world
from tests.ty_support import PROG

__all__ = ["world"]

KEY = "OPENAI_API_KEY"


def test_nc3_1_the_plan_names_them(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(KEY, "sk-" + "made-up")
    (world.work / "tools.json").write_bytes(nc.PAYDESK.read_bytes())
    assert invoke(nc.init_argv(tasks=5), prog=PROG, monkeypatch=monkeypatch).code == 0
    ran = invoke(["run", "--dry-run", "--offline"], prog=PROG, monkeypatch=monkeypatch)
    assert ran.code == 0, ran
    assert nc.row(ran.out, "not compared") == nc.plain_text(nc.ALL_FOUR)
    labels = [line.split("  ")[1].strip() for line in ran.out.splitlines()
              if line.startswith("  ")]
    assert labels.index("not compared") == labels.index("your tools") + 1
    held = strict_json(invoke(["run", "--dry-run", "--offline", "--json"], prog=PROG,
                              monkeypatch=monkeypatch).out)["not_compared"]
    assert [(one["tool"], one["argument"]) for one in held] == [
        ("send_payout", "invoice_id"), ("add_audit_note", "invoice_id"),
        ("add_audit_note", "note"), ("send_payout", "memo")]


def test_nc3_1_the_payments_sets_plan_says_nothing_new(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(KEY, "sk-" + "made-up")
    pb.set_copy(world.work)
    for more in ([], ["--json"]):
        ran = invoke(["run", "--dry-run", "--offline", *more], prog=PROG, monkeypatch=monkeypatch)
        assert ran.code == 0, ran
        nc.says_nothing(ran.out + ran.err)
