"""`serve`: one task made from your own tools, its simulated tools served over MCP to your agent.

The task is named as `verify` names one: `--arm ID` with `--task N` or `--seed S`, or
`--tasks FILE --task N`.  A built-in task is refused: `serve` is for tasks made from your own
tools.  One `ToolSession` answers every call, with the settings file's `[limits]
max_model_calls` as its allowance (32 with `--tasks`).

**Where it speaks.**  By default MCP goes over standard input and output, and standard output
carries nothing else: every line `serve` prints goes to standard error.  With `--http` it serves
Streamable HTTP at `http://127.0.0.1:<port>/mcp`, and its one line on standard output is
`serving  <url>`, printed once the port is open (with `--json`, one document instead).  There is
no host to choose: nothing is served off this machine.

**How it ends.**  Over stdio, the client closing standard input ends it with 0; SIGTERM ends it
with 0 and Ctrl-C with 130, over either transport.  How it ended goes to standard error, since
standard output is the client's, or already holds the one line or document.  With `--record
FILE`, the attempt's tool calls are written there each time, as the object
`verify --transcript FILE --reply TEXT` judges; an agent's final reply never reaches the server, so
the record holds none.  The record's file and folder are checked before anything is served.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from poisson_tasks.cli import _format
from poisson_tasks.cli._common import Context, load_settings, need_tokenizer
from poisson_tasks.cli._result import Refusal, Result, Usage

SCHEMA = "poisson-tasks.serve/1"
TASKS_FILE_CALLS = 32
"""The call allowance of a task named in a tasks file, which carries no settings."""

ENDED = {"closed": ("the client closed standard input", 0),
         "SIGTERM": ("ended by a signal", 0),
         "SIGINT": ("interrupted", 130)}
"""How serving ended: the words of the `stopped` line, and the exit code."""


def serve(ctx: Context) -> Result:
    args = ctx.args
    if args.port is not None and not args.http:
        raise Usage("--port is the port --http serves on; over stdio there is none: add --http, "
                    "or leave out --port")
    if args.json and not args.http:
        raise Usage("--json needs --http: over stdio, standard output carries MCP and nothing "
                    "else")
    try:
        need_tokenizer(ctx, SCHEMA)
        from poisson_tasks import agent_server, transcripts
        from poisson_tasks.agent_session import ToolSession
        from poisson_tasks.cli._verify import _bundle

        bundle, name = _bundle(ctx)
        if not transcripts.is_own_task(bundle):
            raise Refusal(f"{name} is a built-in task; serve serves only tasks made from your "
                          "own tools (the settings file's [own] table, or a tasks file generate "
                          "wrote from them)")
        max_calls = (TASKS_FILE_CALLS if args.tasks is not None
                     else int(load_settings(ctx).limits.max_model_calls))
        record = None if args.record is None else Path(args.record)
        if record is not None and (not record.parent.is_dir() or record.is_dir()):
            raise Refusal(f"{args.record} is a folder; --record names the file to write"
                          if record.is_dir() else
                          f"there is no folder {record.parent} for the record {args.record}")
        if record is not None and record.exists() and not args.force:
            raise Refusal(f"{args.record} is already there; --force writes over it",
                          [ctx.command(*ctx.typed, "--force")])
        session = ToolSession(bundle, max_calls=max_calls, task_name=name)
        sock = None
        if args.http:
            port = 0 if args.port is None else int(args.port)
            try:
                sock = agent_server.bind(port)
            except OSError as error:
                raise Refusal(_bind_refused(port, args.port is not None, error)) from None
    except KeyboardInterrupt:
        if args.http:
            raise
        # over stdio, standard output is the client's even before anything is served
        _say("stopped  interrupted: nothing was written")
        return Result(schema=SCHEMA, verdict="stopped", sentence="interrupted: nothing was "
                      "written", tone="warn", silent=True, exit=130)
    serving = _Serving(ctx, session, bundle, name, max_calls, record)
    if args.show_request:
        _say(f"system text:\n{bundle.system_prompt}\nrequest:\n{bundle.request}\n")
    if sock is None:
        _say(f"serving  {name} over standard input and output")
        serving.detail()
        return serving.ran(lambda: agent_server.serve_stdio(session, serving.finish))
    url = agent_server.url_of(sock)

    def announce() -> None:
        shown = Result(schema=SCHEMA, verdict="serving", sentence=url,
                       data={"url": url, "task": name, "task_id": bundle.task_id,
                             "max_calls": max_calls, "record": args.record})
        if ctx.json:
            ctx.ui.json(shown)
        else:
            ctx.ui.show(shown)
        serving.announced = True
        serving.detail()

    return serving.ran(lambda: agent_server.serve_http(session, sock, announce=announce,
                                                       finish=serving.finish))


def _bind_refused(port: int, chosen: bool, error: OSError) -> str:
    """Why `--http` cannot listen: the port in use, or the system's own reason (a port below
    1024 needs more rights on Linux, an address this machine does not have)."""
    from poisson_tasks import agent_server

    if agent_server.port_in_use(error):
        return (f"port {port} on {agent_server.HOST} is in use; leave out --port and the system "
                "picks a free one")
    reason = error.strerror or type(error).__name__
    if chosen:
        return (f"port {port} on {agent_server.HOST} cannot be opened ({reason}); leave out "
                "--port and the system picks a free one")
    return f"no port on {agent_server.HOST} can be opened ({reason})"


def _say(text: str) -> None:
    """One or more lines on standard error, written straight to its file: a signal handler may
    write the ending while the program is inside a write of its own, and the stream's buffer
    would refuse a second write in the middle of one."""
    line = text.rstrip("\n") + "\n"
    try:
        sys.stderr.flush()
        os.write(sys.stderr.fileno(), line.encode("utf-8", "replace"))
    except (AttributeError, OSError, ValueError):
        sys.stderr.write(line)
        sys.stderr.flush()


class _Serving:
    """What the ending needs: the session, the record's path, and how to say it ended."""

    def __init__(self, ctx: Context, session: Any, bundle: Any, name: str, max_calls: int,
                 record: Path | None) -> None:
        self.ctx = ctx
        self.session = session
        self.bundle = bundle
        self.name = name
        self.max_calls = max_calls
        self.record = record
        self.announced = False
        # read once now, so the ending (perhaps in a signal handler) imports nothing
        session.transcript()

    def detail(self) -> None:
        record = "none" if self.record is None else str(self.ctx.args.record)
        _say(f"  task      {self.name}\n"
             f"  calls     up to {self.max_calls}\n"
             f"  record    {record}")

    def finish(self, how: str) -> int:
        """Write the record and say how serving ended; the exit code."""
        words, code = ENDED[how]
        if self.record is None:
            _say(f"stopped  {words}: no record was asked for")
            return code
        document = self.session.transcript()
        calls = sum(len(turn["calls"]) for turn in document["turns"])
        try:
            _write(self.record, json.dumps(document, ensure_ascii=False) + "\n")
        except OSError as error:
            _say(f"stopped  {words}\nerror: the record could not be written to "
                 f"{self.ctx.args.record} ({error.strerror or type(error).__name__})")
            return 3
        _say(f"stopped  {words}: the record of {_format.plural(calls, 'tool call')} is in "
             f"{self.ctx.args.record}")
        return code

    def ran(self, serve: Any) -> Result:
        """Run `serve`; an unexpected failure once serving has begun is one `error:` line on
        standard error, exit 3, with the record written, and no second document on stdout."""
        try:
            code = int(serve())
        except Exception as error:  # noqa: BLE001 - the line the command prints for any failure
            import traceback

            from poisson_tasks.cli import failure_message

            line = "error: " + failure_message(self.ctx.prog, error)
            if self.ctx.args.debug:
                line += "\n" + "".join(traceback.format_exception(error)).rstrip("\n")
            if self.record is not None:
                try:
                    _write(self.record, json.dumps(self.session.transcript(),
                                                   ensure_ascii=False) + "\n")
                except OSError:
                    pass
            _say(line)
            code = 3
        return Result(schema=SCHEMA, verdict="stopped", sentence="", silent=True, exit=code)


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
