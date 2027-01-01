"""Your own agent on one task made from your own tools, from Python.

`load_tasks(config)` gives a settings file's tasks, and `ToolSession(task)` is one attempt at one
of them.  The session hands the agent the request (`messages`, `system_prompt`) and the tools
(`tools_openai`, `tools_mcp`), answers each call from the simulator (`call`), and judges the
attempt as a run does (`finish`).  Your backend is never called, and no model is.

    for task in load_tasks("tasks.toml"):
        session = ToolSession(task)
        reply = my_agent(session.messages, session.tools_openai(), session.call)
        assert session.finish(reply).label == "passed"

`transcript` is the attempt as the object `poisson-tasks verify --transcript` reads
(`transcripts.SCHEMA`), and `verify` gives it the verdict `finish` gave.

Importing the module needs neither the tokenizer file nor verifiers.  Making a task and answering
for one need the tokenizer file: without it, `load_tasks` and `ToolSession` raise the
`FileNotFoundError` that names the command that fetches it.  `OwnBundle`, a task, and `Verdict`,
what `finish` returns, are loaded when first used.  `tests/test_ty_agent_session.py` says what
each name does.
"""

from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from poisson_tasks.own.generator import OwnBundle
    from poisson_tasks.tasks import Turn, Verdict

__all__ = ["OwnBundle", "ToolSession", "Verdict", "load_tasks"]

_NOT_AN_OBJECT = "the arguments must be a JSON object"


def __getattr__(name: str) -> Any:
    if name == "OwnBundle":
        from poisson_tasks.own.generator import OwnBundle

        return OwnBundle
    if name == "Verdict":
        from poisson_tasks.tasks import Verdict

        return Verdict
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def load_tasks(config: str | os.PathLike[str] = "tasks.toml") -> list[OwnBundle]:
    """The tasks of the settings file's plan, arm by arm and each arm's seeds in order: the tasks
    `poisson-tasks generate` writes.  The tool file is found beside the settings file.  Settings
    without an `[own]` table are a `ValueError`."""
    from poisson_tasks import config as settings_file

    settings = settings_file.load_config(config)
    if settings.own is None:
        raise ValueError(f"{os.fspath(config)} has no [own] table, so its tasks are the built-in "
                         "ones; a session runs tasks made from your own tools")
    # Loaded before the plan is made: without the tokenizer file this import says so.
    from poisson_tasks.own import generator  # noqa: F401
    from poisson_tasks.runs import own_bundles

    plan = settings_file.resolve_plan(settings, root=Path(config).parent)
    return [bundle for arm in plan.arms for bundle in own_bundles(plan, arm, plan.seeds)]


class ToolSession:
    """One attempt at `task` by your own agent.

    `max_calls` is how many tool calls the attempt may make; a call past it is refused and changes
    nothing.  `task_name` is what the attempt is called, by default the task's arm and seed.  Calls
    may come from several threads: they are taken one at a time.  Two sessions share nothing."""

    def __init__(self, task: OwnBundle, *, max_calls: int = 32,
                 task_name: str | None = None) -> None:
        # `tasks` counts tokens, so this is where a missing tokenizer file is named.
        from poisson_tasks.own import simulator
        from poisson_tasks.tasks import Turn

        self.system_prompt: str = task.system_prompt
        self.request: str = task.request
        self.task_name: str = (f"{task.arm_id} seed {task.seed}" if task_name is None
                               else task_name)
        self.max_calls: int = max_calls
        self._task = task
        self._simulator = simulator
        self._turn = Turn
        self._block: dict[str, Any] = {str(tool["name"]): tool for tool in task.tools}
        self._state = simulator.start(task)
        self._turns: list[Turn] = []
        self._limit_hit = False
        self._finished = False
        self._lock = threading.Lock()

    @property
    def messages(self) -> list[dict[str, Any]]:
        """The chat messages the attempt opens with, without the system text: one user message,
        and on a `history` task above level 0 the earlier calls and answers after it.  A list of
        your own each time."""
        prompt = self._task.prompt
        if isinstance(prompt, str):
            return [{"role": "user", "content": prompt}]
        return [copy.deepcopy(dict(message)) for message in prompt]

    def tools_openai(self) -> list[dict[str, Any]]:
        """The task's tools, in order, as an OpenAI chat request's `tools`."""
        return [{"type": "function",
                 "function": {"name": tool["name"], "description": tool["description"],
                              "parameters": copy.deepcopy(tool["parameters"])}}
                for tool in self._task.tools]

    def tools_mcp(self) -> list[dict[str, Any]]:
        """The task's tools, in order, as an MCP `tools/list` result's `tools`."""
        return [{"name": tool["name"], "description": tool["description"],
                 "inputSchema": copy.deepcopy(tool["parameters"])}
                for tool in self._task.tools]

    def call(self, name: str, arguments: Any) -> dict[str, Any]:
        """Answer one tool call: `text`, `structured` (an MCP result's `structuredContent`, or
        `None`) and `is_error`, which is true for a failed call whatever the tool file's format: an
        error of an OpenAI or an OpenAPI tool is told in its text, and marked here as well.

        A tool the task does not have, and arguments that are not a JSON object, are answered with
        an error and recorded, as a run records them.  A call past `max_calls` is answered with an
        error and not recorded.  After `finish`, a `RuntimeError`."""
        with self._lock:
            self._refuse_when_finished()
            if len(self._turns) >= self.max_calls:
                self._limit_hit = True
                return _refused(f"call limit reached: this task allows {self.max_calls} tool calls")
            name, held = str(name), _as_json(arguments)
            self._turns.append(self._turn(content="", calls=((name, held),),
                                          finish_reason="tool_calls"))
            if name not in self._block:
                return _refused(f'unknown tool "{name}"; the tools are {", ".join(self._block)}')
            if not self._simulator.reaches_the_server(name, held, self._block):
                return _refused(_NOT_AN_OBJECT)
            self._state, answer = self._simulator.step(self._task, self._state, (name, held))
            return {"text": answer.text, "structured": copy.deepcopy(answer.structured),
                    "is_error": answer.is_error or answer.code is not None}

    def finish(self, reply: str | None) -> Verdict:
        """End the attempt with the agent's final reply and judge it.  `None` or blank text is no
        reply (`replies.reply_of`).  A session finishes once: a second `finish` is a
        `RuntimeError`."""
        from poisson_tasks import transcripts
        from poisson_tasks.replies import reply_of

        with self._lock:
            self._refuse_when_finished()
            said = reply_of(reply)
            if said is not None:
                self._turns.append(self._turn(content=said, calls=(), finish_reason="stop"))
            self._finished = True
            return transcripts.verdict_of(self._task, transcripts.Transcript(
                form=transcripts.OBJECT_FORM, turns=tuple(self._turns),
                ended_with_reply=said is not None, turn_limit_hit=self._limit_hit))

    def transcript(self) -> dict[str, Any]:
        """The attempt so far, as the object `poisson-tasks verify --transcript` reads; after
        `finish`, with the reply."""
        from poisson_tasks import transcripts

        with self._lock:
            return transcripts.as_document(self._turns, self._limit_hit)

    def _refuse_when_finished(self) -> None:
        if self._finished:
            raise RuntimeError(f"the attempt at {self.task_name} is finished; make another "
                               "ToolSession for another attempt")


def _as_json(arguments: Any) -> Any:
    """The session's own copy of a call's arguments, as JSON holds them, so an agent that reuses
    its object changes nothing recorded.  A value JSON cannot hold is kept as its text, which is
    no JSON object and is answered and judged as one that is not."""
    try:
        return json.loads(json.dumps(arguments, allow_nan=False))
    except (TypeError, ValueError, RecursionError):
        return repr(arguments)


def _refused(text: str) -> dict[str, Any]:
    return {"text": text, "structured": None, "is_error": True}
