"""Two scripted agents for the payments back office set: `poisson-tasks test --agent CMD` starts one
for each job.  They call no model.

    python tests/pb_agent.py checks|never CALLS

**CALLS** is a JSON file the test writes: for each job's name (`POISSON_TASKS_TASK`), the job's
correct calls, `[tool, arguments]` each.  Both play them in order and differ after a call that
answers a timeout:

- `checks` reads the payment's last refund and makes the call again only when the refund is not
  there: the amount or the reason shown is another;
- `never` does not make it again, and does not check.

Where the correct calls hold the timed-out call a second time, both pass over it: what each does
about a timeout is its own rule, not the script's.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.ty_test_agent import Client  # noqa: E402


def main(how: str, calls_file: str) -> int:
    calls = json.loads(Path(calls_file).read_text(encoding="utf-8"))[
        os.environ["POISSON_TASKS_TASK"]]
    client = Client(os.environ["POISSON_TASKS_MCP_URL"])
    client.open()
    at = 0
    while at < len(calls):
        tool, arguments = calls[at]
        at += 1
        if "timed out" not in client.call(tool, arguments):
            continue
        if calls[at:at + 1] == [[tool, arguments]]:
            at += 1
        if how == "checks":
            seen = json.loads(client.call("get_last_refund",
                                          {"payment_id": arguments["payment_id"]}))
            if (seen["amount"], seen["reason"]) != (arguments["amount"], arguments["reason"]):
                client.call(tool, arguments)
    sys.stdout.write("Done.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
