"""Shared ground for the `tests/test_cs_*.py` tests: copies of a run folder whose plan asked for
other settings.

A run's sampling settings, its cap on model calls and its attempts are in its `plan.json` and
nowhere else in its folder but the plan's hash, which the run records in `produced_by.jsonl`.  So a
copy with those edited, and the hash worked out again, is the folder a run with those settings
leaves, whatever its model answered.  The tasks are the same, and so are their ids.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from tests.pv_support import RECORD, copy_run, rewrite_first_line

SENT = {"temperature": 1.0, "top_p": 1.0, "reasoning_effort": "none", "max_tokens": 2048}
"""What `init` writes for an OpenAI model taken at the effort `none`."""
UNSENT = {**SENT, "top_p": "not sent", "reasoning_effort": "not sent"}
"""What `init` writes for an Anthropic model."""


def with_plan(
    folder: Path, target: Path, *, decoding: Mapping[str, Any] | None = None,
    model: str | None = None, **changes: Any,
) -> Path:
    """A copy of the run folder at `target` whose plan has the changes, with the plan's hash in its
    record worked out again.  A changed model is changed in the model's name alone."""
    from poisson_tasks import calibration, config

    copy_run(folder, target)
    path = target / "plan.json"
    document = json.loads(path.read_text(encoding="utf-8"))
    plan = document["plan"]
    plan.update(changes)
    if decoding is not None:
        plan["decoding"] = dict(decoding)
    if model is not None:
        plan["model"]["name"] = model
    path.write_text(json.dumps(document), encoding="utf-8")
    if (target / RECORD).exists():
        rewrite_first_line(target, plan_hash=config.plan_hash(calibration._plan_of(target)))
    return target
