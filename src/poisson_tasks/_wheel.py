"""Everything Poisson Tasks takes from inside verifiers, in this one file.

`verifiers.v1` is the part of verifiers meant for others, and any module here may import it.  What
lies deeper moves, is renamed or goes away from one release to the next, and code that reaches for
it breaks at the moment it is used, in the middle of a run.  So only this module reaches there.
Moving the package to another verifiers then means reading one file against it.

What may live here:

- a name of verifiers' own that Tasks needs from where that release keeps it (`_PLACES`);
- a small thing verifiers did once, and Tasks still depends on, kept here as Tasks' own: how a run's
  rows are written, read back and matched to its tasks;
- what stands between the harness and the endpoint: the gate every model call passes.

Nothing about tasks, plans, prices or cards belongs here, and this module imports none of the
package.

Importing it imports the standard library alone, so a plain install has it too: verifiers and
pydantic are imported inside the functions that need them.  Its users call it by attribute at the
time (`_wheel.load_environment(...)`), so what a test puts in a name's place is what they get.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import importlib
import json
from collections import Counter
from collections.abc import AsyncIterator, Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

__all__ = [
    "CONTEXT_OVERFLOW_MARKERS",
    "EvalConfig",
    "EvalRunInfo",
    "ProviderError",
    "TraceError",
    "append_episode",
    "as_written_today",
    "distribute",
    "has_sse_data",
    "is_context_stop",
    "load_environment",
    "load_kept",
    "model_calls",
    "output_path",
    "read_episodes",
    "reports_usage",
    "request_as_before",
    "run_shielded",
    "runtimes_base",
    "save_config",
    "type_adapter",
    "whole_answer_as_stream",
    "wire_args",
]

_TRACES_FILE = "traces.jsonl"


# ---------------------------------------------------------------------------
# verifiers' own names
# ---------------------------------------------------------------------------

_PLACES = {
    "EvalConfig": ("verifiers.v1.configs.cli.eval", "EvalConfig"),
    "EvalRunInfo": ("verifiers.v1.episode", "EvalRunInfo"),
    "ProviderError": ("verifiers.v1.errors", "ProviderError"),
    "TraceError": ("verifiers.v1.trace", "Error"),
    "load_environment": ("verifiers.v1.utils.loaders", "load_environment"),
    "output_path": ("verifiers.v1.cli.output", "output_path"),
    "run_shielded": ("verifiers.v1.utils.aio", "run_shielded"),
    "runtimes_base": ("verifiers.v1.runtimes.base", None),
    "save_config": ("verifiers.v1.cli.output", "save_config"),
}
"""Each name this module gives, and where verifiers 0.3.1 keeps it: a module and what to take from
it, or `None` for the module itself."""

if TYPE_CHECKING:
    # `__getattr__` would make every attribute of this module one that exists, a misspelt one too
    EvalConfig: Any
    EvalRunInfo: Any
    ProviderError: Any
    TraceError: Any
    load_environment: Any
    output_path: Any
    run_shielded: Any
    runtimes_base: Any
    save_config: Any
else:

    def __getattr__(name: str) -> Any:
        """verifiers' own `name`, imported when it is asked for."""
        if name not in _PLACES:
            raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
        place, attribute = _PLACES[name]
        module = importlib.import_module(place)
        return module if attribute is None else getattr(module, attribute)


# ---------------------------------------------------------------------------
# a run's rows
# ---------------------------------------------------------------------------


_adapters: dict[Any, Any] = {}


def type_adapter(kind: Any) -> Any:
    """pydantic's reader and writer of `kind`, made once for each type: making one is slow, and a
    run needs it for every episode."""
    if kind not in _adapters:
        from pydantic import TypeAdapter

        _adapters[kind] = TypeAdapter(kind)
    return _adapters[kind]


async def append_episode(run_dir: Path, episode: Any, lock: asyncio.Lock) -> None:
    """Append one finished episode to the arm's `traces.jsonl` as one line.  `lock` keeps two
    episodes' lines apart, and the line is written whole even when the run is being cancelled."""
    from verifiers.v1.utils.aio import run_shielded

    def write() -> None:
        # the episode's own type, so that what a subclass of a trace declares is written too
        data = type_adapter(type(episode)).dump_json(episode, exclude_none=True)
        with (Path(run_dir) / _TRACES_FILE).open("ab") as handle:
            handle.write(data + b"\n")

    async def persist() -> None:
        async with lock:
            await asyncio.to_thread(write)

    await run_shielded(persist())


def as_written_today(row: Any) -> Any:
    """A saved row, or one trace of one, as verifiers writes it now.  Returned as it is read; the
    file on disk is never touched.

    verifiers 0.3.1 wrote two filters on an agent's retries, `include` and `exclude`, both empty.
    A later release has neither and refuses a row that names one, so the two go when both are
    empty.  A filter that holds something is left where it is: Tasks never wrote one, and dropping
    it would change what the row says."""
    traces = _at(row, "traces")
    for holder in (row, *(traces if isinstance(traces, list) else ())):
        retries = _at(holder, "agent", "config", "retries")
        if isinstance(retries, dict) and retries.get("include") == [] == retries.get("exclude"):
            del retries["include"], retries["exclude"]
    return row


def _at(holder: Any, *path: str) -> Any:
    """What `holder` has at `path`, or `None` where the path does not lead on."""
    for name in path:
        holder = holder.get(name) if isinstance(holder, dict) else None
    return holder


def read_episodes(run_dir: Path, trace_type: Any) -> list[Any]:
    """The episodes of the arm's `traces.jsonl` in the file's order, each trace as `trace_type`."""
    from verifiers.v1.episode import WireEpisode

    traces = type_adapter(trace_type)
    episodes = []
    with (Path(run_dir) / _TRACES_FILE).open(encoding="utf-8") as lines:
        for line in lines:
            if not line.strip():
                continue
            row = as_written_today(json.loads(line))
            episode = WireEpisode.model_validate({**row, "traces": []})
            episode.traces = [traces.validate_python(trace) for trace in row["traces"]]
            episodes.append(episode)
    return episodes


def ids_by_hash(run_dir: Path) -> dict[str, str]:
    """The task id of each row of the arm's `traces.jsonl`, by the hash beside it."""
    path = Path(run_dir) / _TRACES_FILE
    found: dict[str, str] = {}
    for line in path.read_bytes().splitlines() if path.exists() else ():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        key, by = _at(row, "task", "key"), _at(row, "task", "hash")
        if isinstance(key, str) and isinstance(by, str):
            found[by] = key
    return found


def load_kept(
    run_dir: Path,
    keys: Sequence[str],
    attempts: int,
    complete: Callable[[Any], bool] | None = None,
) -> tuple[list[Any], dict[str, int]]:
    """The arm's good episodes, and how many each task of `keys` still owes: up to `attempts` for
    each time its key is listed.

    A row belongs to the task whose id it carries as `task.key`.  The id is the generator's own and
    names the same task under any verifiers; the hash verifiers also writes is of the task's data
    in one release's shape, and moves with it.

    **Not only a question**: `traces.jsonl` is written again with the kept rows alone, each as the
    bytes it was, so the failed ones are gone afterwards and whoever needs them reads them first.
    `complete` says whether an episode is kept, by `ok` when it is not given.  A line cut off, a row
    of another shape and one with no id are owed again, never an error."""
    path = Path(run_dir) / _TRACES_FILE
    wanted = {key: count * attempts for key, count in Counter(keys).items()}
    good: dict[str, list[tuple[bytes, Any]]] = {key: [] for key in wanted}
    for line in path.read_bytes().splitlines(keepends=True) if path.exists() else ():
        try:
            row = as_written_today(json.loads(line))
        except ValueError:
            continue
        key = _at(row, "task", "key")
        if not isinstance(key, str) or len(good.get(key, ())) >= wanted.get(key, 0):
            continue
        episode = _good_episode(row, complete)
        if episode is not None:
            good[key].append((line if line.endswith(b"\n") else line + b"\n", episode))
    kept = [pair for rows in good.values() for pair in rows]
    # whole or not at all: a run stopped here still has every row it had
    fresh = path.with_suffix(".jsonl.tmp")
    fresh.write_bytes(b"".join(line for line, _ in kept))
    fresh.replace(path)
    owed = {key: count - len(good[key]) for key, count in wanted.items() if count > len(good[key])}
    return [episode for _, episode in kept], owed


def _good_episode(row: Any, complete: Callable[[Any], bool] | None) -> Any | None:
    """The saved row as an episode, or `None` when it did not end well or cannot be read."""
    from verifiers.v1.episode import WireEpisode

    if "traces" not in row:
        return None
    try:
        episode = WireEpisode.model_validate(row)
        good = episode.ok if complete is None else complete(episode)
    except Exception:  # noqa: BLE001 - a row of any other shape is run again
        return None
    return episode if good else None


def distribute(keys: Sequence[str], owed: Mapping[str, int], attempts: int) -> list[int]:
    """How many episodes each task of `keys` still runs: what is owed under its key, at most
    `attempts` each, given to the tasks in order where two share a key."""
    left = dict(owed)
    counts = []
    for key in keys:
        count = min(attempts, left.get(key, 0))
        if count:
            left[key] -= count
        counts.append(count)
    return counts


CONTEXT_OVERFLOW_MARKERS = (
    "context_length_exceeded",
    "exceeds the context window",
    "reduce the length of the messages",
    "maximum context length",
    "prompt is too long",
    "request_too_large",
    "request entity too large",
    "exceeds the maximum number of tokens",
    "maximum prompt length is",
)
"""What a provider's refusal says when a conversation has outgrown the model's context window: a
copy of the list verifiers' own harness goes by, so that a folder is read without importing it."""


def is_context_stop(trace: Mapping[str, Any]) -> bool:
    """Whether one trace of a saved row ended at the model's context window: its stop says so, or
    the provider refused one of its calls in words that do (`CONTEXT_OVERFLOW_MARKERS`)."""
    if trace.get("stop_condition") == "context_length":
        return True
    for call in trace.get("calls") or []:
        error = call.get("error") or {}
        said = str(error.get("message") or "").lower()
        if error.get("status_code") in (400, 413) and any(
            marker in said for marker in CONTEXT_OVERFLOW_MARKERS
        ):
            return True
    return False


# ---------------------------------------------------------------------------
# a request
# ---------------------------------------------------------------------------


def request_as_before(body: Mapping[str, Any]) -> dict[str, Any]:
    """A copy of a chat request in the shape providers have been sent so far.

    The token limit goes as `max_completion_tokens`, in the place `max_tokens` had, since OpenAI's
    reasoning models refuse the older name.  A tool's message carries no `name`.  Nothing else
    changes, and a body that names both limits, or neither, keeps them as they are."""
    renamed = "max_tokens" in body and "max_completion_tokens" not in body
    sent = {"max_completion_tokens" if renamed and key == "max_tokens" else key: value
            for key, value in body.items()}
    if isinstance(sent.get("messages"), list):
        sent["messages"] = [_without_name(message) for message in sent["messages"]]
    return sent


def _without_name(message: Any) -> Any:
    """A tool's message without its `name`; any other message as it is."""
    if not isinstance(message, dict) or message.get("role") != "tool" or "name" not in message:
        return message
    return {key: value for key, value in message.items() if key != "name"}


def wire_args(sampling: Any) -> dict[str, Any]:
    """What a request carries for these sampling settings (a `SamplingConfig`), for a request built
    by hand: every field that is set, what is under `extra_body` lifted to the top, in the shape
    the harness's own requests have (`request_as_before`)."""
    args = sampling.model_dump(exclude_none=True)
    extra = {key: value for key, value in (args.pop("extra_body", None) or {}).items()
             if value is not None}
    if "max_tokens" in args:
        # one limit: the setting's own wins over one written by hand
        extra.pop("max_completion_tokens", None)
    return request_as_before({**extra, **args})


# ---------------------------------------------------------------------------
# an answer
# ---------------------------------------------------------------------------


def reports_usage(usage: Any) -> bool:
    """Whether an answer's usage says anything.  One whose tokens are all zero does not: an
    answered call has read something and written something."""
    return usage is not None and any(
        (usage.prompt_tokens, usage.cached_input_tokens, usage.completion_tokens))


def says_usage(usage: Any) -> bool:
    """The same of a saved call's usage."""
    return isinstance(usage, dict) and any(
        usage.get(name) for name in ("prompt_tokens", "cached_input_tokens", "completion_tokens"))


def has_sse_data(chunk: bytes) -> bool:
    """Whether a chunk of a stream carries an event's data, and not a comment alone."""
    return any(line.startswith(b"data:") for line in chunk.splitlines())


def _is_error_event(chunk: bytes) -> bool:
    """Whether an event is the endpoint reporting a failure: its JSON has `error` and no
    `choices`.  Some endpoints write `"error": null` beside the choices of every event."""
    if b'"error"' not in chunk:
        return False
    data = b"\n".join(line.removeprefix(b"data:") for line in chunk.splitlines()
                      if line.startswith(b"data:"))
    try:
        event = json.loads(data)
    except ValueError:
        return False
    return isinstance(event, dict) and "error" in event and "choices" not in event


def whole_answer_as_stream(
    reply: Any, dialect: Any, cut: Callable[[], None] | None = None
) -> Any:
    """The relayed reply, its answer given as the events of a stream when the endpoint sent it as
    one JSON document; any other reply as it came.  `cut` is called when a document ends before it
    is whole.

    A proxy or a small server may answer whole though it was asked to stream, and then the harness,
    which reads events, would fail every call.  The events are the ones verifiers itself makes of
    an answer it holds whole.  What was sent is told by its first byte and never by the content
    type, which such servers often leave out or get wrong."""
    return dataclasses.replace(reply, chunks=_as_events(reply.chunks, dialect, cut))


async def _as_events(
    chunks: AsyncIterator[bytes], dialect: Any, cut: Callable[[], None] | None
) -> AsyncIterator[bytes]:
    held: list[bytes] = []
    async for chunk in chunks:
        held.append(chunk)
        if chunk.strip():
            break
    # no event of a stream can begin with a brace
    whole = bool(held) and held[-1].lstrip().startswith(b"{")
    if whole:
        held += [chunk async for chunk in chunks]
        held = _events_of(b"".join(held), dialect, cut) or held
    for chunk in held:
        yield chunk
    if not whole:
        async for chunk in chunks:
            yield chunk


def _events_of(
    document: bytes, dialect: Any, cut: Callable[[], None] | None
) -> list[bytes] | None:
    """The events that say what a whole answer says, or `None` for a document that is not one: cut
    off, an error, or JSON of some other kind."""
    try:
        answer = json.loads(document)
    except ValueError:
        if cut is not None:
            cut()
        return None
    try:
        dialect.validate_response(answer)
        _number_tool_calls(answer)
        return list(dialect.stream_events(answer))
    except Exception:  # noqa: BLE001 - not an answer, and verifiers says so of what was sent
        return None


def _number_tool_calls(answer: dict[str, Any]) -> None:
    """Give each tool call its place, which a stream's reader tells two calls apart by and a whole
    answer need not carry; verifiers 0.3.1 does not add it."""
    for choice in answer.get("choices") or []:
        for place, call in enumerate(_at(choice, "message", "tool_calls") or []):
            call.setdefault("index", place)


# ---------------------------------------------------------------------------
# the gate every model call passes
# ---------------------------------------------------------------------------


def _nothing(*_: Any) -> None:
    pass


@dataclasses.dataclass(frozen=True)
class _Listener:
    """Who is told of each call while a gate is open."""

    before: Callable[[str], None]
    used: Callable[[str, Any], None]
    after: Callable[[str, Any], None]
    broke_off: Callable[[str], None]


class _Following:
    """One relayed call, followed as its reply passes and told of once, when nothing more of it
    can come."""

    def __init__(self, session_id: str, dialect: Any, listener: _Listener) -> None:
        self._session_id = session_id
        self._dialect = dialect
        self._parser = dialect.stream_parser()
        self._listener = listener
        self._taken_up = False
        self._over = False

    def take_up(self) -> None:
        """The endpoint began on the call, so it may bill it whether or not an answer comes."""
        self._taken_up = True

    def read(self, chunk: bytes) -> None:
        """Take in one chunk, before the harness has it."""
        if self._over or not has_sse_data(chunk):
            return
        try:
            last = self._feed(chunk)
        except Exception:  # noqa: BLE001 - verifiers' own reader meets it too, and fails the call
            readable, last = False, False
        else:
            readable = True
        if last or not readable:
            self.end(answered=last)

    def _feed(self, chunk: bytes) -> bool:
        """Give the parser one event the way verifiers does; whether it was the stream's last."""
        from verifiers.v1.dialects.base import is_sse_done_event

        if _is_error_event(chunk):
            # verifiers 0.3.1's parser would take it for an event with nothing in it
            raise ValueError("the endpoint reported a failure")
        last = bool(self._dialect.is_terminal_event(chunk))
        if self._parser.on_done is not None and is_sse_done_event(chunk):
            self._parser.on_done()
        self._parser.feed(chunk)
        self._taken_up = True
        return last

    def end(self, *, answered: bool) -> None:
        """Nothing more of the call can come: tell what it was.  Only the first end counts."""
        if self._over:
            return
        self._over = True
        try:
            response = self._parser.finish()
        except Exception:  # noqa: BLE001 - what had come is no answer, whole or in part
            response = None
        reported = response is not None and reports_usage(response.usage)
        if response is not None and reported:
            self._listener.used(self._session_id, response.usage)
        if response is not None and answered:
            self._listener.after(self._session_id, response)
        elif self._taken_up and not reported:
            self._listener.broke_off(self._session_id)


async def _passed_on(
    chunks: AsyncIterator[bytes], following: _Following
) -> AsyncIterator[bytes]:
    """The reply's chunks as they come, each one followed before it is passed on."""
    try:
        while True:
            try:
                chunk = await anext(chunks)
            except StopAsyncIteration:
                break
            except BaseException:
                # The reply was there and reading it failed or was cancelled.  The client holds an
                # event back until it is whole, so nothing of a broken one reaches this gate, and
                # the endpoint may have done all of its work.  A reader that merely stops asking
                # does so at the `yield` below, and is not one of these.
                following.take_up()
                raise
            following.read(chunk)
            yield chunk
    finally:
        following.end(answered=False)


@contextlib.contextmanager
def model_calls(
    before: Callable[[str], None] = _nothing,
    after: Callable[[str, Any], None] = _nothing,
    used: Callable[[str, Any], None] = _nothing,
    broke_off: Callable[[str], None] = _nothing,
) -> Iterator[None]:
    """While it is open, every model call verifiers' eval client makes passes this gate, by
    whichever of the client's two methods.  A request goes out as `request_as_before` gives it, an
    answer sent whole comes back as `whole_answer_as_stream` gives it, and each call is told of,
    with the session (the trace) that made it:

    - `before(session_id)`, before it is sent.  If this raises, the call is not sent.
    - `used(session_id, usage)`, once, as soon as nothing more of the call can come, when the
      endpoint said what it used.  A provider that has said so has billed the call, answered or not.
    - `after(session_id, response)`, once the answer is whole and before the harness has it, with
      verifiers' own response; when it reported a usage, `used` came just before.
    - `broke_off(session_id)`, once, for a call the endpoint took up and that ended with neither.

    A call that was refused, or whose reply holds no answer at all, is told of by `before` alone.
    An exception from any of the four reaches the caller.  Gates nest, and each is told of every
    call once."""
    from verifiers.v1.clients.eval import EvalClient

    listener = _Listener(before, used, after, broke_off)
    real_get_response, real_relay = EvalClient.get_response, EvalClient.relay

    async def get_response(
        self: Any, dialect: Any, body: Any, sampling: Any, session_id: str | None = None,
        *args: Any, **kwargs: Any,
    ) -> Any:
        session = str(session_id or "")
        listener.before(session)
        response = await real_get_response(
            self, dialect, body, sampling, session_id, *args, **kwargs)
        if reports_usage(response.usage):
            listener.used(session, response.usage)
        listener.after(session, response)
        return response

    async def relay(
        self: Any, dialect: Any, body: Any, session_id: str | None = None,
        *args: Any, **kwargs: Any,
    ) -> Any:
        session = str(session_id or "")
        listener.before(session)
        reply = await real_relay(
            self, dialect, request_as_before(body), session_id, *args, **kwargs)
        following = _Following(session, dialect, listener)
        reply = whole_answer_as_stream(reply, dialect, cut=following.take_up)

        async def close() -> None:
            try:
                following.end(answered=False)
            finally:
                await reply.close()

        return dataclasses.replace(
            reply, chunks=_passed_on(reply.chunks, following), close=close)

    EvalClient.get_response, EvalClient.relay = get_response, relay
    try:
        yield
    finally:
        EvalClient.get_response, EvalClient.relay = real_get_response, real_relay
