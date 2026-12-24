"""An agent for `tests/test_fx_test_folder.py` that reads the whole run folder while it runs, and
then does what `tests/ty_test_agent.py` does with the same script.

    python tests/fx_folder_agent.py SEEN SCRIPT [HOW TASK]

**SEEN** is a file outside the run folder.  Each attempt appends two JSON lines to it, one before
it does anything and one after its calls and its reply: `task`, `when` (`start` or `end`) and
`files`, every file of the run folder by its path in it, with its text.  The folder is found from
`POISSON_TASKS_MESSAGES`, which `test` hands every agent.

**HOW**, for the attempts at **TASK** only, is done before the script's behaviour:

- `lose-my-folder` deletes the attempt's own folder, so `test` cannot write its transcript there
  and fails in a way it does not expect;
- `make-tasks-folder` makes the run folder's `tasks/`, with a file of the first arm's name in it;
- `make-tasks-file` makes a file of the name `tasks` there, so the folder cannot be made.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests import ty_test_agent  # noqa: E402


def main(seen: str, script: str, how: str = "", only: str = "") -> int:
    messages = Path(os.environ["POISSON_TASKS_MESSAGES"])
    task, run = os.environ["POISSON_TASKS_TASK"], messages.parents[2]

    def look(when: str) -> None:
        files = {str(path.relative_to(run)): path.read_text(encoding="utf-8", errors="replace")
                 for path in sorted(run.rglob("*")) if path.is_file()}
        ty_test_agent._log(seen, {"task": task, "when": when, "files": files})

    look("start")
    if task == only and how == "lose-my-folder":
        shutil.rmtree(messages.parent)
    elif task == only and how == "make-tasks-folder":
        (run / "tasks").mkdir()
        first = sorted((run / "episodes").iterdir())[0].name.rpartition("-")[0]
        (run / "tasks" / f"{first}.jsonl").write_text("not a task\n", encoding="utf-8")
    elif task == only and how == "make-tasks-file":
        (run / "tasks").write_text("not a folder\n", encoding="utf-8")
    code = ty_test_agent.run(script)
    look("end")
    return code


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
