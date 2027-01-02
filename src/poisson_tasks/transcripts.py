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

`read_transcript` gives the turns and whether the attempt ended with a reply, whether the turn
limit was hit where the form can say, and the tool answers the first two forms hold; `from_trace`
gives the same of a verifiers trace.  A last message that holds no text is no reply
(`replies.reply_of`), in every form.  `with_reply` adds the reply a transcript does not hold.

`verdict_of` is the one judge: `verify --transcript`, the training reward, a card's records and
`ToolSession.finish` all give its verdict.  It is the task's own verifier over the turns
(`tasks.verify`, or `own.verdict.verify` on a task on the user's own tools), and `replay_mismatch`
when the attempt holds tool answers that are not the ones its calls get (`compare_answers`): the
verifier replays the calls, so its verdict is about the answers the replay gives and no others.
`tests/test_fd5_verify.py`, `tests/test_ty_own_verify.py`, `tests/test_ja_answers.py` and
`tests/test_jd_reply.py` say what each name does.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import os
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from poisson_tasks import _wheel, surface
from poisson_tasks.engine import init_state
from poisson_tasks.replies import reply_of
from poisson_tasks.tasks import FormatSpec, Turn, Verdict, scenario_for, verify

__all__ = [
    "Compared",
    "Difference",
    "OBJECT_FORM",
    "REPLAY_MISMATCH",
    "SCHEMA",
    "Transcript",
    "as_document",
    "compare_answers",
    "from_trace",
    "is_own_task",
    "is_traces_row",
    "models_part",
    "read_transcript",
    "reward_of",
    "verdict_of",
    "with_reply",
]

_logger = logging.getLogger(__name__)

SCHEMA = "poisson-tasks.transcript/1"
"""The schema the object form names."""

OPENAI_FORM = "openai"
TRACES_FORM = "traces"
TURNS_FORM = "turns"
OBJECT_FORM = "transcript"

REPLAY_MISMATCH = "replay_mismatch"
"""The outcome of an attempt that holds other tool answers than its calls get."""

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
    """One attempt: the form it was read from, its turns, whether it ended with a reply, whether
    the turn limit was hit (`None` when the form cannot say), and the answer each call got, in the
    order of the turns' calls (`None` for a call with no answer; `None` for all of them when the
    form holds no answers)."""

    form: str
    turns: tuple[Turn, ...]
    ended_with_reply: bool
    turn_limit_hit: bool | None
    answers: tuple[str | None, ...] | None = None

    @property
    def ended_without_text(self) -> bool:
        """Whether the attempt ended on a message that calls no tool and holds no text."""
        return bool(self.turns) and not self.turns[-1].calls and not self.ended_with_reply


@dataclasses.dataclass(frozen=True)
class Difference:
    """The first call whose answer is not the one the tool gives: its place among the model's
    calls, from 1, its name, the answer the attempt holds (`None` when it holds none) and the
    tool's own."""

    call: int
    name: str
    held: str | None
    given: str

    def said(self, where: str) -> str:
        """The difference in one line, each answer cut short around the first character that
        differs; `where` is what holds the first."""
        same = 0 if self.held is None else len(os.path.commonprefix([self.held, self.given]))
        held = "no answer" if self.held is None else _shown(self.held, same)
        return (f"call {self.call}, {self.name}: {where} holds {held}, the tool answers "
                f"{_shown(self.given, same)}")


@dataclasses.dataclass(frozen=True)
class Compared:
    """What comparing an attempt's tool answers with the tools' own found: how many of the model's
    calls reach the tools, how many of those had an answer to compare, and the first that
    differs.  `ended_at` is the call, by its place and its tool, that the replay fails on, as on a
    number too large to compare: no answer is known from there on, and none is compared."""

    calls: int
    compared: int
    difference: Difference | None
    ended_at: tuple[int, str] | None = None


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


def from_trace(trace: Any, *, own: bool) -> Transcript:
    """The attempt a verifiers trace holds.  The calls are in the order the tool server numbered
    them, or on a task on the user's own tools (`own`) in the order they were made."""
    from poisson_tasks.task_lines import _ordered_exchanges, _ordered_turns

    turns, ended = _ordered_turns(trace, as_made=own)
    return Transcript(
        form=TRACES_FORM, turns=turns, ended_with_reply=ended,
        turn_limit_hit=trace.stop_condition == "max_turns",
        answers=tuple(content for content, _call in _ordered_exchanges(trace, as_made=own)),
    )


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
    """The task's own verdict on the attempt: `tasks.verify` over the turns the model made
    (`models_part`), with the direct parser's format, or on a task on the user's own tools
    `own.verdict.verify`, with the format the own export scores a run with; and `replay_mismatch`,
    whatever that verdict is, when the attempt holds a tool answer its calls do not get.
    `turn_limit_hit` says what the form cannot; given, it wins."""
    limit = turn_limit_hit if turn_limit_hit is not None else bool(transcript.turn_limit_hit)
    attempt = models_part(bundle, transcript)
    if is_own_task(bundle):
        from poisson_tasks.own import verdict as own_verdict

        judged: Verdict = own_verdict.verify(
            bundle, attempt.turns, attempt.ended_with_reply, limit, _OWN_FORMAT)
    else:
        judged = verify(bundle, attempt.turns, attempt.ended_with_reply, limit, _FORMAT)
    if _compared(bundle, attempt).difference is None:
        return judged
    return dataclasses.replace(judged, label=REPLAY_MISMATCH, strict_label=REPLAY_MISMATCH,
                               leaky_pass=False)


def reward_of(bundle: Any, trace: Any) -> float:
    """The training reward of a verifiers trace: 1.0 exactly when its verdict is a strict
    `passed`.  A trace that holds other tool answers than its calls get earns 0.0, as the record a
    card keeps of it scores nothing, and one warning says which call differs: 0.0 for such a trace
    is about the harness or the tool server and not about the model."""
    transcript = from_trace(trace, own=is_own_task(bundle))
    verdict = verdict_of(bundle, transcript)
    if verdict.strict_label == REPLAY_MISMATCH:
        difference = compare_answers(bundle, transcript).difference
        assert difference is not None
        _logger.warning("task %s: the reward is 0 because the trace's tool answers are not the "
                        "ones its calls get; %s", bundle.task_id, difference.said("the trace"))
    return 1.0 if verdict.strict_label == "passed" else 0.0


# ---------------------------------------------------------------------------
# the tool answers an attempt holds
# ---------------------------------------------------------------------------


def models_part(bundle: Any, transcript: Transcript) -> Transcript:
    """The attempt without the earlier calls the task's own prompt holds (a `history` task's, and
    a `depth` control's), when chat messages repeat them: they are not the model's."""
    if transcript.form != OPENAI_FORM or isinstance(bundle.prompt, str):
        return transcript
    asked = _from_messages(bundle.prompt, True)
    count = len(asked.answers or ())
    held = [call for turn in transcript.turns for call in turn.calls][:count]
    if (transcript.answers or ())[:count] != asked.answers or held != [
            call for turn in asked.turns for call in turn.calls]:
        return transcript
    # chat messages are read as one turn per call
    return dataclasses.replace(transcript, turns=transcript.turns[count:],
                               answers=(transcript.answers or ())[count:])


def compare_answers(bundle: Any, transcript: Transcript) -> Compared:
    """The tool answers the attempt holds beside the ones the model's calls get, byte for byte.

    A call that never reaches the tools (a name the task does not show, or arguments that are no
    JSON object) is answered by the agent's own harness and is not compared.  A call with no
    answer is a difference when the attempt went on after it, with a reply or with a call that
    was answered; calls left without one at the end were cut off, and are not compared.  Nor is
    an attempt that holds no answer at all, nor a call the replay fails on or one after it."""
    return _compared(bundle, models_part(bundle, transcript))


def _compared(bundle: Any, attempt: Transcript) -> Compared:
    calls = [call for turn in attempt.turns for call in turn.calls]
    held = attempt.answers or (None,) * len(calls)
    reached = _reach_the_tools(bundle, calls)
    given: dict[int, dict[str, Any]] = {}
    ended_at: tuple[int, str] | None = None
    try:
        for index, answer in zip(reached, _answers_given(
                bundle, [calls[index] for index in reached]), strict=True):
            given[index] = answer
    except Exception:  # as the judge takes it: the attempt cannot be judged, and nothing else ends
        for index in reached[len(given):][:1]:
            ended_at = (index + 1, calls[index][0])
    answered = [index for index, answer in enumerate(held) if answer is not None]
    end = 0 if not answered else len(calls) if attempt.ended_with_reply else answered[-1] + 1
    first = next((index for index in given if index < end
                  and not _is_answer(held[index], given[index])), None)
    return Compared(
        calls=len(reached), compared=sum(1 for index in given if held[index] is not None),
        difference=None if first is None else Difference(
            call=first + 1, name=calls[first][0], held=held[first], given=given[first]["text"]),
        ended_at=ended_at)


def _reach_the_tools(bundle: Any, calls: Sequence[tuple[str, Any]]) -> list[int]:
    """The places of the calls that reach the tools: the task shows the tool, and the arguments
    are a JSON object."""
    if is_own_task(bundle):
        from poisson_tasks.own import simulator

        block = {str(tool["name"]): tool for tool in bundle.tools}
        return [index for index, (name, arguments) in enumerate(calls)
                if simulator.reaches_the_server(name, arguments, block)]
    names = {str(tool["name"]) for tool in bundle.tools}
    return [index for index, (name, arguments) in enumerate(calls)
            if name in names and isinstance(arguments, dict)]


def _answers_given(
    bundle: Any, calls: Sequence[tuple[str, Any]]
) -> Iterator[dict[str, Any]]:
    """What the tools answer to each of the calls that reach them: its `text`, and on the user's
    own tools its `structured`, its `is_error` as the simulator gives it, and whether it `failed`.
    The calls are answered in their order, as the tool server answered them, by the functions it
    and the verifier use."""
    if is_own_task(bundle):
        from poisson_tasks.own import simulator

        held = simulator.start(bundle)
        for call in calls:
            held, answer = simulator.step(bundle, held, call)
            yield {"text": answer.text, "structured": answer.structured,
                   "is_error": answer.is_error, "failed": answer.code is not None}
        return
    names = tuple(str(tool["name"]) for tool in bundle.tools)
    shown = surface.display_map(bundle.seed, bundle.split, bundle.arm_id, bundle.goal, names)
    plan = surface.reference_plan(bundle.arm_id, shown, bundle.reference_calls)
    kind = surface.fault_kind(bundle.arm_id) or "unavailable"
    stated = surface.stated_values(bundle.arm_id, shown, bundle.reference_calls)
    spread = surface.spread_answers(bundle.arm_id, shown, bundle.reference_calls,
                                    bundle.reference_observations)
    state = init_state(scenario_for(bundle.seed, bundle.split), bundle.seq_start)
    counts: dict[str, int] = {}
    for name, arguments in calls:
        state, counts, observation = surface.apply_planned(
            state, counts, (surface.engine_name(shown, name), arguments), plan, stated=stated,
            spread=spread, kind=kind)
        yield {"text": observation}


def _is_answer(held: str | None, given: Mapping[str, Any]) -> bool:
    """Whether the answer an attempt holds is the one the tool gives: its text, byte for byte, or
    on the user's own tools the object `ToolSession.call` returns, as JSON."""
    if held == given["text"]:
        return True
    if held is None or "is_error" not in given:
        return False
    try:
        value = json.loads(held)
    except (ValueError, RecursionError):
        return False
    # `call` marks every failed call.  Up to 0.7.2 it gave the simulator's own mark, which an
    # OpenAI or an OpenAPI tool's error does not have: a transcript kept then holds that.
    own = {name: part for name, part in given.items() if name != "failed"}
    marked = {**own, "is_error": own["is_error"] or given["failed"]}
    return isinstance(value, dict) and _canonical(value) in (_canonical(marked), _canonical(own))


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=dict)


def _answer_text(content: Any) -> str | None:
    """A tool message's content as text: its string, or the text of its one text part.  Content
    of any other shape is its JSON, which no tool answers."""
    if content is None or isinstance(content, str):
        return content
    if isinstance(content, Sequence) and len(content) == 1:
        (part,) = content
        if not isinstance(part, Mapping) and hasattr(part, "model_dump"):
            part = part.model_dump()
        if isinstance(part, Mapping) and part.get("type") == "text" and isinstance(
                part.get("text"), str):
            return str(part["text"])
    return json.dumps(content, default=str)


def _shown(text: str, same: int) -> str:
    """An answer on one line, in quotes: 60 characters of it, from just before `same`, the place
    where it stops being like the other."""
    start = same - 20 if same > 40 else 0
    cut = text[start:start + 60]
    line = "".join(char if char.isprintable() else json.dumps(char)[1:-1] for char in cut)
    return f'"{"…" if start else ""}{line}{"…" if start + 60 < len(text) else ""}"'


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
) -> tuple[tuple[Turn, ...], bool, list[int]]:
    """One turn per sampled call, ordered by the answers' `seq` (a call with none keeps its
    place), then the last message as a turn when it calls no tool (`reply`, its text); whether
    that text is a reply; and the place each ordered call was written at."""
    keys: list[float] = []
    last = -1.0
    for seq, _ in calls:
        key = float(seq) if seq is not None else last + 0.5
        last = max(last, key)
        keys.append(key)
    order = sorted(range(len(calls)), key=lambda index: (keys[index], index))
    turns = [Turn(content="", calls=(calls[index][1],), finish_reason="tool_calls")
             for index in order]
    if reply is not None:
        turns.append(Turn(content=reply, calls=(), finish_reason="stop"))
    return tuple(turns), reply_of(reply) is not None, order


def _call_id(value: Any) -> str:
    """The id a chat message gives a call, and nothing where it gives none."""
    return "" if value is None else str(value)


def _message_text(message: Mapping[str, Any]) -> str:
    """The text an assistant's chat message shows: its content, or of a content given in parts
    the text of each; and where that says nothing, its refusal."""
    content = message.get("content")
    if isinstance(content, list):
        content = "".join(
            str(part.get(part["type"]) or "") if isinstance(part, Mapping)
            and part.get("type") in ("text", "refusal") else json.dumps(part, default=str)
            for part in content)
    text = str(content or "")
    return text if reply_of(text) is not None else str(message.get("refusal") or "")


def _from_messages(messages: Sequence[Mapping[str, Any]], as_written: bool) -> Transcript:
    open_ids: list[str] = []
    calls: list[tuple[str, Any]] = []
    answered: dict[int, str | None] = {}
    reply: str | None = None
    for number, message in enumerate(messages, 1):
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
                open_ids.append(_call_id(call.get("id")))
                calls.append((function["name"], _arguments(function.get("arguments"))))
            reply = None if made else _message_text(message)
        elif role == "tool":
            wanted = _call_id(message.get("tool_call_id"))
            index = next((index for index, call_id in enumerate(open_ids)
                          if call_id == wanted and index not in answered), None)
            if index is None:
                to = f"to the call {json.dumps(wanted, ensure_ascii=False)}, which"
                names = ("with no tool_call_id" if not wanted else
                         f"{to} is answered already" if wanted in open_ids else
                         f"{to} no message before it made")
                raise ValueError(f"the transcript's message {number} is a tool answer {names}, so "
                                 "it cannot be compared with what the tool gives")
            answered[index] = _answer_text(message.get("content")) or ""
    rows = [(None if as_written else _seq_of(answered.get(index)), call)
            for index, call in enumerate(calls)]
    turns, ended, order = _ordered(rows, reply)
    return Transcript(form=OPENAI_FORM, turns=turns, ended_with_reply=ended, turn_limit_hit=None,
                      answers=tuple(answered.get(index) for index in order))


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
    ended = bool(turns) and not turns[-1].calls and reply_of(turns[-1].content) is not None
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

    from poisson_tasks.calibration import _is_own_task

    try:
        trace = _wheel.type_adapter(vf.Trace).validate_python(
            _wheel.as_written_today(traces[0]))
    except ValueError as reason:
        first = str(reason).splitlines()[0]
        raise ValueError(f"the traces.jsonl row's first trace cannot be read ({first})") from None
    task = traces[0].get("task") if isinstance(traces[0], Mapping) else None
    data = task.get("data") if isinstance(task, Mapping) else None
    return from_trace(trace, own=isinstance(data, Mapping) and _is_own_task(data))
