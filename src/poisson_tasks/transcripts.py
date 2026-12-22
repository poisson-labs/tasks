"""An agent's attempt at a task, read from a file into the turns the verifier judges.

`poisson-tasks verify --transcript FILE` takes one attempt in one of four forms, told apart by
shape and refused when ambiguous:

- **OpenAI chat messages**: a JSON list of messages with roles, the assistant's carrying
  `tool_calls` and each tool's reply carrying `tool_call_id`.  The sampled calls are ordered as
  the export orders them for a run's records: by the `seq` the tool's answer opens with, a call
  the harness refused kept where it was made; a reply after the last call ends the attempt.  On a
  task on the user's own tools the calls are kept in the order they are written: an own tool's
  answer may open with any number.
- **One row of a verifiers `traces.jsonl`**: a JSON object with `traces`, read through the wheel's
  own trace type and ordered the same way, except that a row of a task on the user's own tools
  keeps its calls in the order they were made, as the run scored them: an own tool's answer may
  open with any number.  Its stop condition says whether the turn limit was hit.
- **Tasks' own turns**: a JSON list of `tasks.Turn`'s fields, `content`, `calls` (each
  `[name, arguments]`) and `finish_reason`, taken as written.
- **Tasks' own turns in an object** (`SCHEMA`): `{"schema": "poisson-tasks.transcript/1", "turns":
  [...], "turn_limit_hit": false}`, which also says whether the turn limit was hit, and may hold no
  turn.  `as_document` writes it.

`read_transcript` gives the turns and whether the attempt ended with a reply, and whether the
turn limit was hit where the form can say.  `with_reply` adds the reply a transcript does not hold.
`verdict_of` is the task's own verifier over them: `tasks.verify` with the direct parser's format,
or `own.verdict.verify` with the own export's on a task on the user's own tools.
`tests/test_fd5_verify.py` and `tests/test_ty_own_verify.py` say what each name does.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping, Sequence
from typing import Any

from poisson_tasks.tasks import FormatSpec, Turn, Verdict, verify

__all__ = [
    "OBJECT_FORM",
    "SCHEMA",
    "Transcript",
    "as_document",
    "is_own_task",
    "is_traces_row",
    "read_transcript",
    "verdict_of",
    "with_reply",
]

SCHEMA = "poisson-tasks.transcript/1"
"""The schema the object form names."""

OPENAI_FORM = "openai"
TRACES_FORM = "traces"
TURNS_FORM = "turns"
OBJECT_FORM = "transcript"

_ROLES = frozenset({"system", "user", "assistant", "tool", "developer"})
_TURN_KEYS = frozenset({"content", "calls", "finish_reason"})
_FORMAT = FormatSpec(name="direct", markers=())
_OWN_FORMAT = FormatSpec(name="export", markers=())

_EXPECTED = (
    "OpenAI chat messages (a JSON list of messages with roles), one row of a verifiers "
    "traces.jsonl (a JSON object with traces), or Tasks' own turns (a JSON list of content, "
    f"calls and finish_reason, or a JSON object with schema {SCHEMA} and turns)"
)


@dataclasses.dataclass(frozen=True)
class Transcript:
    """One attempt: the form it was read from, its turns, whether it ended with a reply, and
    whether the turn limit was hit (`None` when the form cannot say)."""

    form: str
    turns: tuple[Turn, ...]
    ended_with_reply: bool
    turn_limit_hit: bool | None


def is_traces_row(document: Any) -> bool:
    """Whether a parsed transcript is a row of a verifiers `traces.jsonl`, the form read through
    verifiers itself."""
    return isinstance(document, Mapping) and isinstance(document.get("traces"), list)


def is_own_task(bundle: Any) -> bool:
    """Whether a bundle is a task on the user's own tools (`own.generator.OwnBundle`)."""
    return hasattr(bundle, "set_name") and hasattr(bundle, "file_digest")


def as_document(turns: Sequence[Turn], turn_limit_hit: bool) -> dict[str, Any]:
    """The attempt in the object form, as JSON holds it: what `read_transcript` reads back."""
    document: dict[str, Any] = json.loads(json.dumps({
        "schema": SCHEMA,
        "turns": [{"content": turn.content, "calls": [list(call) for call in turn.calls],
                   "finish_reason": turn.finish_reason} for turn in turns],
        "turn_limit_hit": turn_limit_hit,
    }))
    return document


def with_reply(transcript: Transcript, reply: str) -> Transcript:
    """The attempt with the final reply its transcript does not hold.  One that already ends
    with a reply is a `ValueError`."""
    if transcript.ended_with_reply:
        raise ValueError("the transcript already ends with a reply")
    last = Turn(content=reply, calls=(), finish_reason="stop")
    return dataclasses.replace(transcript, turns=(*transcript.turns, last), ended_with_reply=True)


def read_transcript(text: str, *, as_written: bool = False) -> Transcript:
    """The attempt `text` holds, in one of the four forms.  A text in none of them, or that
    could be read as two, is a `ValueError` of one line naming the form expected.  `as_written`
    keeps the calls of chat messages in the order they are written, whatever number an answer
    opens with: the order of an attempt on the user's own tools."""
    try:
        document = json.loads(text)
    except ValueError as reason:
        raise ValueError(
            f"the transcript is not JSON ({reason}); verify reads {_EXPECTED}"
        ) from None
    if isinstance(document, Mapping):
        if is_traces_row(document):
            return _from_traces_row(document)
        if document.get("schema") == SCHEMA:
            return _from_object(document)
        raise ValueError(
            f"the transcript is a JSON object without traces or schema {SCHEMA}; verify reads "
            f"{_EXPECTED}"
        )
    if not isinstance(document, list):
        raise ValueError(
            f"the transcript is neither a JSON list nor an object; verify reads {_EXPECTED}"
        )
    if not document:
        raise ValueError(
            "the transcript is an empty list, which could be OpenAI chat messages or Tasks' own "
            f"turns; verify reads {_EXPECTED}"
        )
    if not all(isinstance(item, Mapping) for item in document):
        raise ValueError(
            "the transcript's list holds something that is not a message or a turn; verify "
            f"reads {_EXPECTED}"
        )
    messages = all("role" in item for item in document)
    turns = all(_TURN_KEYS <= set(item) for item in document)
    if messages and turns:
        raise ValueError(
            "the transcript could be read as OpenAI chat messages and as Tasks' own turns; "
            f"verify reads {_EXPECTED}"
        )
    if messages:
        return _from_messages(document, as_written)
    if turns:
        return _from_turns(document)
    raise ValueError(f"the transcript's list is in no form verify reads: {_EXPECTED}")


def verdict_of(
    bundle: Any, transcript: Transcript, *, turn_limit_hit: bool | None = None
) -> Verdict:
    """The task's own verdict on the attempt: `tasks.verify` over the transcript's turns, with
    the direct parser's format, or on a task on the user's own tools `own.verdict.verify`, with
    the format the own export scores a run with.  `turn_limit_hit` says what the form cannot;
    given, it wins."""
    limit = turn_limit_hit if turn_limit_hit is not None else bool(transcript.turn_limit_hit)
    if is_own_task(bundle):
        from poisson_tasks.own import verdict as own_verdict

        judged: Verdict = own_verdict.verify(
            bundle, transcript.turns, transcript.ended_with_reply, limit, _OWN_FORMAT)
        return judged
    return verify(bundle, transcript.turns, transcript.ended_with_reply, limit, _FORMAT)


# ---------------------------------------------------------------------------
# the four forms
# ---------------------------------------------------------------------------


def _arguments(value: Any) -> Any:
    """A call's arguments as the verifier takes them: JSON text parsed, lists as tuples."""
    if isinstance(value, str):
        try:
            value = json.loads(value or "{}")
        except ValueError:
            return value
    return _deep(value)


def _deep(value: Any) -> Any:
    if isinstance(value, list):
        return tuple(_deep(item) for item in value)
    return value


def _seq_of(content: Any) -> int | None:
    """The `seq` a tool's answer opens with, or `None` for an answer the harness made itself."""
    if not isinstance(content, str):
        return None
    head = content.split(" ", 1)[0]
    return int(head) if head.isdigit() else None


def _ordered(
    calls: Sequence[tuple[int | None, tuple[str, Any]]], reply: str | None
) -> tuple[tuple[Turn, ...], bool]:
    """One turn per sampled call, ordered by the answers' `seq` (a call with none keeps its
    place), then the reply as a last turn when the attempt ended with one."""
    keys: list[float] = []
    last = -1.0
    for seq, _ in calls:
        key = float(seq) if seq is not None else last + 0.5
        last = max(last, key)
        keys.append(key)
    order = sorted(range(len(calls)), key=lambda index: (keys[index], index))
    turns = [Turn(content="", calls=(calls[index][1],), finish_reason="tool_calls")
             for index in order]
    ended = reply is not None
    if ended:
        turns.append(Turn(content=reply or "", calls=(), finish_reason="stop"))
    return tuple(turns), ended


def _from_messages(messages: Sequence[Mapping[str, Any]], as_written: bool) -> Transcript:
    open_ids: list[str] = []
    calls: list[tuple[str, Any]] = []
    answered: dict[int, Any] = {}
    reply: str | None = None
    for message in messages:
        role = message.get("role")
        if role not in _ROLES:
            raise ValueError(
                f"the transcript's messages carry a role verify does not know, "
                f"{json.dumps(role, ensure_ascii=False)}; the roles are system, user, assistant "
                "and tool"
            )
        if role == "assistant":
            made = message.get("tool_calls")
            if made is None:
                made = []
            if not isinstance(made, list) or not all(
                isinstance(call, Mapping) and isinstance(call.get("function"), Mapping)
                and isinstance(call["function"].get("name"), str) for call in made
            ):
                raise ValueError(
                    "the transcript's messages hold tool_calls that are not a list of OpenAI "
                    "tool calls, each an object whose function object has a name; verify reads "
                    f"{_EXPECTED}"
                )
            for call in made:
                function = call["function"]
                open_ids.append(str(call.get("id", "")))
                calls.append((function["name"], _arguments(function.get("arguments"))))
            reply = None if made else str(message.get("content") or "")
        elif role == "tool":
            wanted = str(message.get("tool_call_id", ""))
            for index, call_id in enumerate(open_ids):
                if call_id == wanted and index not in answered:
                    answered[index] = message.get("content")
                    break
    rows = [(None if as_written else _seq_of(answered.get(index)), call)
            for index, call in enumerate(calls)]
    turns, ended = _ordered(rows, reply)
    return Transcript(form=OPENAI_FORM, turns=turns, ended_with_reply=ended, turn_limit_hit=None)


def _from_turns(rows: Sequence[Mapping[str, Any]]) -> Transcript:
    turns = []
    for row in rows:
        calls = row["calls"]
        if not isinstance(calls, list) or not all(
            isinstance(call, list) and len(call) == 2 for call in calls
        ):
            raise ValueError(
                "the transcript holds a turn whose calls are not a list of [name, arguments] "
                f"pairs; verify reads {_EXPECTED}"
            )
        turns.append(Turn(
            content=str(row.get("content") or ""),
            calls=tuple((str(name), _deep(arguments)) for name, arguments in calls),
            finish_reason=str(row.get("finish_reason") or ""),
        ))
    ended = bool(turns) and not turns[-1].calls
    return Transcript(form=TURNS_FORM, turns=tuple(turns), ended_with_reply=ended,
                      turn_limit_hit=None)


def _from_object(document: Mapping[str, Any]) -> Transcript:
    rows, limit = document.get("turns"), document.get("turn_limit_hit")
    if not isinstance(rows, list) or not all(
        isinstance(row, Mapping) and _TURN_KEYS <= set(row) for row in rows
    ):
        raise ValueError(
            "the transcript's turns are not a list of turns, each with content, calls and "
            f"finish_reason; verify reads {_EXPECTED}"
        )
    if not isinstance(limit, bool):
        raise ValueError(
            f"the transcript's turn_limit_hit is not true or false; verify reads {_EXPECTED}"
        )
    return dataclasses.replace(_from_turns(rows), form=OBJECT_FORM, turn_limit_hit=limit)


def _from_traces_row(row: Mapping[str, Any]) -> Transcript:
    traces = row["traces"]
    if not traces:
        raise ValueError(
            "the traces.jsonl row records no trace, so there is no attempt to judge"
        )
    import verifiers.v1 as vf
    from pydantic import TypeAdapter

    from poisson_tasks.calibration import _is_own_task
    from poisson_tasks.export import _ordered_turns

    try:
        trace = TypeAdapter(vf.Trace).validate_python(traces[0])
    except ValueError as reason:
        first = str(reason).splitlines()[0]
        raise ValueError(f"the traces.jsonl row's first trace cannot be read ({first})") from None
    task = traces[0].get("task") if isinstance(traces[0], Mapping) else None
    data = task.get("data") if isinstance(task, Mapping) else None
    own = isinstance(data, Mapping) and _is_own_task(data)
    turns, ended = _ordered_turns(trace, as_made=own)
    return Transcript(
        form=TRACES_FORM, turns=turns, ended_with_reply=ended,
        turn_limit_hit=trace.stop_condition == "max_turns",
    )
