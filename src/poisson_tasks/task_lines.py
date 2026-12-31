"""A task line: what `generate` writes and `verify --tasks` reads, with no `verifiers` installed.

A task line is one task's data as JSON, in a format of this package's own that does not move with
verifiers. It began as what the export's task data wrote on verifiers 0.3.1: `TaskLine` and
`OwnTaskLine` keep that release's `TaskData` fields, then the bundle's, in the same order, with the
same types and defaults, and its message models in `prompt`. A later verifiers writes other fields
of its own. The export's `ExportTaskData` reads a line, a line reads what the export writes, and
either gives the same task with the same id. The export keeps its own classes, which subclass
verifiers', and builds them from the same keyword arguments (`_line_fields`).

Also here, because none of them needs `verifiers`: the two directions of the wire, a trace's
sampled calls in the order the harness sent them, and the verdict on a trace.  The export imports
them from this module.
"""

from __future__ import annotations

import json as _json
from typing import Annotated as _Annotated
from typing import Any as _Any
from typing import Literal as _Literal

from pydantic import BaseModel as _BaseModel
from pydantic import ConfigDict as _ConfigDict
from pydantic import Field as _Field

from poisson_tasks.knobs import PinRecord as _PinRecord
from poisson_tasks.replies import reply_of as _reply_of
from poisson_tasks.tasks import FormatSpec as _FormatSpec
from poisson_tasks.tasks import TaskBundle as _TaskBundle
from poisson_tasks.tasks import Turn as _Turn
from poisson_tasks.tasks import Verdict as _Verdict
from poisson_tasks.tasks import VerifierSpec as _VerifierSpec
from poisson_tasks.tasks import _task_id as _built_in_task_id
from poisson_tasks.transcripts import _answer_text
from poisson_tasks.transcripts import from_trace as _from_trace
from poisson_tasks.transcripts import verdict_of as _verdict_of

__all__ = [
    "MAX_MODEL_CALLS",
    "MEASURED_HARNESS",
    "TaskLine",
    "OwnTaskLine",
    "bundle_from_data",
    "own_bundle_from_data",
    "task_id_of",
    # what `generate` writes a line from; named as the export's own forward direction
    "_data_from_bundle",
    "_own_data_from_bundle",
]

MAX_MODEL_CALLS = 32
"""The model calls a run allows per episode: four times the deepest task's minimum (eight, at
`depth:d8`).  Defined here, where reading it needs no `verifiers`; `poisson_tasks.taskset` pins
it as the env's turn limit, and the calibration driver and the knob probe read it from there."""

MEASURED_HARNESS = "null"
"""X9: the harness every pinned measurement was made under.  `docs/verifiers-export.md`
says what a run under another one costs."""

# The reward's own format spec.  The pass predicate is decided before the format check
# (`tasks.verify` orders them so) and the taskset does not know the serving pin's parser, so the
# export scores with no markers and leaves `malformed_call` to the adapter's own `verify`.
_EXPORT_FORMAT = _FormatSpec(name="export", markers=())


# ---------------------------------------------------------------------------
# verifiers 0.3.1's message models, as a task line's prompt holds them
# ---------------------------------------------------------------------------


class TextContentPart(_BaseModel):
    type: _Literal["text"] = "text"
    text: str


class ImageUrlSource(_BaseModel):
    url: str


class ImageUrlContentPart(_BaseModel):
    type: _Literal["image_url"] = "image_url"
    image_url: ImageUrlSource


ContentPart = _Annotated[TextContentPart | ImageUrlContentPart, _Field(discriminator="type")]
MessageContent = str | list[ContentPart]


class SystemMessage(_BaseModel):
    role: _Literal["system"] = "system"
    content: MessageContent


class UserMessage(_BaseModel):
    role: _Literal["user"] = "user"
    content: MessageContent


class ToolCall(_BaseModel):
    id: str
    type: _Literal["function", "custom"] = "function"
    name: str
    arguments: str


class AssistantMessage(_BaseModel):
    role: _Literal["assistant"] = "assistant"
    content: str | None = None
    reasoning_content: str | None = None
    tool_calls: list[ToolCall] | None = None
    provider_state: list[dict[str, _Any]] | None = None


class ToolMessage(_BaseModel):
    role: _Literal["tool"] = "tool"
    tool_call_id: str
    content: MessageContent
    name: str | None = None


Message = _Annotated[
    SystemMessage | UserMessage | AssistantMessage | ToolMessage,
    _Field(discriminator="role"),
]


# ---------------------------------------------------------------------------
# verifiers 0.3.1's TaskData fields, then each kind of line's own
# ---------------------------------------------------------------------------


class LineArtifact(_BaseModel):
    """An item of `TaskData.artifacts`: a path restored in another runtime (unused by Tasks)."""

    source: str
    exclude: list[str] = _Field(default_factory=list)
    required: bool = True


class LineTimeout(_BaseModel):
    """`TaskData.timeout`: per-task timeouts, in seconds (unused by Tasks)."""

    model_config = _ConfigDict(frozen=True)

    setup: float | None = None
    agent: float | None = None
    finalize: float | None = None
    scoring: float | None = None


class LineResources(_BaseModel):
    """`TaskData.resources`: per-task resource limits (unused by Tasks)."""

    model_config = _ConfigDict(frozen=True)

    cpu: float | None = None
    memory: float | None = None
    gpu: str | None = None
    disk: float | None = None


class _LineBase(_BaseModel):
    """verifiers 0.3.1's `TaskData`: its fields, in its order, with its defaults."""

    model_config = _ConfigDict(frozen=True)

    idx: int | None = None
    name: str | None = None
    description: str | None = None
    prompt: str | list[Message] | None = None
    system_prompt: str | None = None
    image: str | None = None
    workdir: str | None = None
    network_allow: list[str] = _Field(default_factory=lambda: ["*"])
    network_block: list[str] = _Field(default_factory=list)
    artifacts: list[LineArtifact] = _Field(default_factory=list)
    timeout: LineTimeout = LineTimeout()
    resources: LineResources = LineResources()


class TaskLine(_LineBase):
    """A built-in task's line: `TaskData`'s fields, then the whole bundle's, as `ExportTaskData`
    carries them.  Titled as that class, so a line that does not validate is refused in the same
    words with or without `verifiers`."""

    model_config = _ConfigDict(frozen=True, title="ExportTaskData")

    task_id: str = ""
    arm_id: str = ""
    seed: int = 0
    split: str = ""
    scenario_hash: str = ""
    tools: list[dict[str, _Any]] = _Field(default_factory=list)
    seq_start: int = 1
    template_id: str = ""
    prompt_slots: list[list[str]] = _Field(default_factory=list)
    initial_state: list[list[_Any]] = _Field(default_factory=list)
    expected_final_state: list[list[_Any]] = _Field(default_factory=list)
    goal: list[_Any] = _Field(default_factory=list)
    reference_calls: list[list[_Any]] = _Field(default_factory=list)
    reference_observations: list[str] = _Field(default_factory=list)
    negative_controls: dict[str, list[list[_Any]]] = _Field(default_factory=dict)
    strictness: str = "strict"
    pin_arm_id: str = ""
    pin_values: dict[str, _Any] = _Field(default_factory=dict)
    pin_unmeasured: dict[str, str] = _Field(default_factory=dict)
    engine_hash: str = ""
    generator_hash: str = ""



class OwnTaskLine(_LineBase):
    """A task line on your own tools: `TaskData`'s fields, then every field of its bundle, as
    `poisson_tasks.own.export.OwnTaskData` carries them, and titled as that class."""

    model_config = _ConfigDict(frozen=True, title="OwnTaskData")

    task_id: str = ""
    arm_id: str = ""
    seed: int = 0
    split: str = ""
    strictness: str = "strict"
    set_name: str = ""
    source_format: str = ""
    file_digest: str = ""
    generator_hash: str = ""
    form: str = ""
    request: str = ""
    tools: list[dict[str, _Any]] = _Field(default_factory=list)
    target: str = ""
    target_tool: str = ""
    stated: list[list[_Any]] = _Field(default_factory=list)
    named_reads: list[list[_Any]] = _Field(default_factory=list)
    fault_plan: dict[str, int] = _Field(default_factory=dict)
    reference_calls: list[list[_Any]] = _Field(default_factory=list)
    reference_observations: list[str] = _Field(default_factory=list)
    negative_controls: dict[str, list[list[_Any]]] = _Field(default_factory=dict)
    effects: list[list[str]] = _Field(default_factory=list)
    output_schemas: list[list[_Any]] = _Field(default_factory=list)
    steps: list[dict[str, _Any]] = _Field(default_factory=list)



# ---------------------------------------------------------------------------
# the two directions of X2
# ---------------------------------------------------------------------------


def _deep_tuple(value: _Any) -> _Any:
    """Every list back to a tuple, all the way down.

    The bundle's own list is the tool schema's `required`, which never passes through
    here: the tools are carried as the mappings they are and rebuilt with `dict`.
    """
    if isinstance(value, (list, tuple)):
        return tuple(_deep_tuple(item) for item in value)
    return value


def _call_pair(pair: _Any) -> tuple[str, _Any]:
    """One `(name, arguments)` call, with the arguments as the engine wants them.

    A call's arguments are usually a JSON object and come back as a `dict`.  Clause 2 of
    the format check needs arguments that are *not* an object, and `tasks.py` generates a
    control whose arguments are a tuple; JSON has no tuple, so that one arrives as a
    list and is restored here.
    """
    name, arguments = pair
    return (str(name), _deep_tuple(arguments) if isinstance(arguments, list) else arguments)


def _to_wire_message(message: dict[str, _Any]) -> dict[str, _Any]:
    """One seeded message, from the bundle's OpenAI chat shape into the wheel's.

    Only an assistant message differs: 0.3.1's `vf.ToolCall` is flat, where OpenAI nests
    the name and the arguments under `function`.  An assistant message in the seeded
    history carries tool calls and no content, and the wheel's model leaves `content`
    unset rather than null, which is what makes the trip back exact.
    """
    if message["role"] != "assistant":
        return dict(message)
    return {
        "role": "assistant",
        "tool_calls": [
            {
                "id": call["id"],
                "type": call["type"],
                "name": call["function"]["name"],
                "arguments": call["function"]["arguments"],
            }
            for call in message["tool_calls"]
        ],
    }


def _from_wire_message(message: _Any) -> dict[str, _Any]:
    """The other direction: one wire message back into the bundle's chat shape.

    A message is read by its `role`, so verifiers' message models and this module's read alike.
    """
    role = getattr(message, "role", None)
    if role == "assistant":
        return {
            "role": "assistant",
            "tool_calls": [
                {
                    "id": call.id,
                    "type": call.type,
                    "function": {"name": call.name, "arguments": call.arguments},
                }
                for call in message.tool_calls or []
            ],
        }
    if role == "tool":
        return {
            "role": "tool",
            "tool_call_id": message.tool_call_id,
            "content": message.content,
        }
    return {"role": role, "content": message.content}


def _line_fields(bundle: _TaskBundle) -> dict[str, _Any]:
    """X2's forward direction, field for field: the keyword arguments of a built-in task's line,
    for `TaskLine` here and for the export's `ExportTaskData`."""
    prompt: _Any = (
        bundle.prompt
        if isinstance(bundle.prompt, str)
        else [_to_wire_message(message) for message in bundle.prompt]
    )
    return dict(
        prompt=prompt,
        system_prompt=bundle.system_prompt,
        task_id=bundle.task_id,
        arm_id=bundle.arm_id,
        seed=bundle.seed,
        split=bundle.split,
        scenario_hash=bundle.scenario_hash,
        tools=[dict(tool) for tool in bundle.tools],
        seq_start=bundle.seq_start,
        template_id=bundle.template_id,
        prompt_slots=[list(slot) for slot in bundle.prompt_slots],
        initial_state=[list(row) for row in bundle.initial_state],
        expected_final_state=[list(row) for row in bundle.expected_final_state],
        goal=list(bundle.goal),
        reference_calls=[list(call) for call in bundle.reference_calls],
        reference_observations=list(bundle.reference_observations),
        negative_controls={
            label: [list(call) for call in calls]
            for label, calls in bundle.negative_controls.items()
        },
        strictness=bundle.verifier.strictness,
        pin_arm_id=bundle.pins.arm_id,
        pin_values=dict(bundle.pins.values),
        pin_unmeasured=dict(bundle.pins.unmeasured),
        engine_hash=bundle.engine_hash,
        generator_hash=bundle.generator_hash,
    )


def _data_from_bundle(bundle: _TaskBundle) -> TaskLine:
    """A built-in task's line."""
    return TaskLine(**_line_fields(bundle))


def bundle_from_data(data: _Any) -> _TaskBundle:
    """X2's other direction: "task data re-serialised to a bundle".  `data` is a built-in
    task's line: a `TaskLine`, or the export's `ExportTaskData`, which carries the same fields.

    The result is equal to the generated bundle, not merely equal under a canonical hash
    -- and the difference is load-bearing.  A rebuilt bundle whose state rows came back
    as lists is refused by `tasks.verify` as a defective bundle (`verifier_error`), so
    a consumer that rebuilds one needs the stronger statement.  Every tuple the bundle
    holds is restored here, the pin record's nested ones included; the tool schemas'
    `required` lists stay lists, because that is what the bundle has.
    """
    prompt: _Any = (
        data.prompt
        if isinstance(data.prompt, str)
        else tuple(_from_wire_message(message) for message in data.prompt or [])
    )
    return _TaskBundle(
        task_id=data.task_id,
        arm_id=data.arm_id,
        seed=data.seed,
        split=data.split,
        scenario_hash=data.scenario_hash,
        system_prompt=data.system_prompt or "",
        prompt=prompt,
        tools=tuple(dict(tool) for tool in data.tools),
        seq_start=data.seq_start,
        template_id=data.template_id,
        prompt_slots=tuple(_deep_tuple(slot) for slot in data.prompt_slots),
        initial_state=tuple(_deep_tuple(row) for row in data.initial_state),
        expected_final_state=tuple(_deep_tuple(row) for row in data.expected_final_state),
        goal=_deep_tuple(data.goal),
        reference_calls=tuple(_call_pair(call) for call in data.reference_calls),
        reference_observations=tuple(data.reference_observations),
        negative_controls={
            label: tuple(_call_pair(call) for call in calls)
            for label, calls in data.negative_controls.items()
        },
        verifier=_VerifierSpec(strictness=data.strictness),
        pins=_PinRecord(
            arm_id=data.pin_arm_id,
            values={key: _deep_tuple(value) for key, value in data.pin_values.items()},
            unmeasured=dict(data.pin_unmeasured),
        ),
        engine_hash=data.engine_hash,
        generator_hash=data.generator_hash,
    )


def _own_call_pair(pair: _Any) -> tuple[str, _Any]:
    """One `(name, arguments)` call; a control's arguments that are not an object came as a
    tuple and arrive as a list."""
    name, arguments = pair
    return (str(name), tuple(arguments) if isinstance(arguments, list) else arguments)


def _own_line_fields(bundle: _Any) -> dict[str, _Any]:
    """The keyword arguments of a task line on your own tools: every field of its bundle, as
    `poisson_tasks.own.export` writes them."""
    prompt: _Any = (
        bundle.prompt if isinstance(bundle.prompt, str)
        else [_to_wire_message(dict(message)) for message in bundle.prompt]
    )
    return dict(
        prompt=prompt,
        system_prompt=bundle.system_prompt,
        task_id=bundle.task_id,
        arm_id=bundle.arm_id,
        seed=bundle.seed,
        split=bundle.split,
        strictness=bundle.strictness,
        set_name=bundle.set_name,
        source_format=bundle.source_format,
        file_digest=bundle.file_digest,
        generator_hash=bundle.generator_hash,
        form=bundle.form,
        request=bundle.request,
        tools=[dict(tool) for tool in bundle.tools],
        target=bundle.target,
        target_tool=bundle.target_tool,
        stated=[[name, value] for name, value in bundle.stated],
        named_reads=[[tool, args, field] for tool, args, field in bundle.named_reads],
        fault_plan=dict(bundle.fault_plan),
        reference_calls=[list(call) for call in bundle.reference_calls],
        reference_observations=list(bundle.reference_observations),
        negative_controls={label: [list(call) for call in calls]
                           for label, calls in bundle.negative_controls.items()},
        effects=[[name, effect] for name, effect in bundle.effects],
        output_schemas=[[name, schema] for name, schema in bundle.output_schemas],
        steps=[dict(step) for step in bundle.steps],
    )


def _own_data_from_bundle(bundle: _Any) -> OwnTaskLine:
    """A task line on your own tools."""
    return OwnTaskLine(**_own_line_fields(bundle))


def own_bundle_from_data(data: _Any) -> _Any:
    """The bundle a task line on your own tools carries, every tuple restored."""
    from poisson_tasks.own.generator import OwnBundle as _OwnBundle

    prompt: _Any = (
        data.prompt if isinstance(data.prompt, str)
        else tuple(_from_wire_message(message) for message in data.prompt or [])
    )
    return _OwnBundle(
        task_id=data.task_id,
        arm_id=data.arm_id,
        seed=data.seed,
        split=data.split,
        strictness=data.strictness,
        set_name=data.set_name,
        source_format=data.source_format,
        file_digest=data.file_digest,
        generator_hash=data.generator_hash,
        form=data.form,
        system_prompt=data.system_prompt or "",
        request=data.request,
        prompt=prompt,
        tools=tuple(dict(tool) for tool in data.tools),
        target=data.target,
        target_tool=data.target_tool,
        stated=tuple((str(name), value) for name, value in data.stated),
        named_reads=tuple((str(tool), args, str(field)) for tool, args, field in data.named_reads),
        fault_plan=dict(data.fault_plan),
        reference_calls=tuple(_own_call_pair(call) for call in data.reference_calls),
        reference_observations=tuple(data.reference_observations),
        negative_controls={label: tuple(_own_call_pair(call) for call in calls)
                           for label, calls in data.negative_controls.items()},
        effects=tuple((str(name), str(effect)) for name, effect in data.effects),
        output_schemas=tuple((str(name), schema) for name, schema in data.output_schemas),
        steps=tuple(dict(step) for step in data.steps),
    )


def task_id_of(bundle: _Any) -> str:
    """The task id a bundle's other fields make, built-in or on your own tools.  A bundle read from
    a line `generate` wrote carries this id; one that carries another was changed."""
    if isinstance(bundle, _TaskBundle):
        return _built_in_task_id(bundle)
    from poisson_tasks.own.generator import _task_id as _own_task_id

    return _own_task_id(bundle)


# ---------------------------------------------------------------------------
# the verdict: X4's ordering, then the task layer's own verifier
# ---------------------------------------------------------------------------


def _seq_of(content: _Any) -> int | None:
    """The `seq` a tool message's observation opens with, or `None`.

    `None` is not an error: under the `null` harness a call whose arguments are not a
    JSON object, or whose name is outside the advertised block, never reaches the tool
    server.  The harness answers it itself with an `error: ...` line that carries no
    number, and the engine's counter does not move.
    """
    if not isinstance(content, str):
        return None
    head = content.split(" ", 1)[0]
    return int(head) if head.isdigit() else None


def _sampled_exchanges(trace: _Any) -> list[tuple[_Any, tuple[str, _Any]]]:
    """Every sampled tool call with the content of the tool message that answers it, or
    `None` when none does.

    `Trace.assistant_messages` is sampled-only, so a control arm's pre-seeded messages
    are excluded by construction (X4) -- but the *tool* messages are not, and the seeded
    history's call ids are `call_0`, `call_1`, ..., which a model's ids can collide with.
    Walking the nodes and consuming each tool message once matches a call to the message
    that follows it rather than to the first one that shares its id.  A message is read by its
    `role`, so a verifiers trace and any object of the same shape are read alike; its content is
    taken as text, which a trace may hold as a list of one text part.
    """
    open_calls: list[tuple[str, _Any]] = []
    open_ids: list[str] = []
    found: dict[int, _Any] = {}
    for node in trace.nodes:
        message = node.message
        role = getattr(message, "role", None)
        if node.sampled and role == "assistant":
            for call in message.tool_calls or []:
                try:
                    arguments: _Any = _json.loads(call.arguments or "{}")
                except ValueError:
                    arguments = call.arguments
                open_ids.append(call.id)
                open_calls.append((call.name, _deep_tuple(arguments)
                                   if isinstance(arguments, list) else arguments))
        elif role == "tool":
            for index, call_id in enumerate(open_ids):
                if call_id == message.tool_call_id and index not in found:
                    found[index] = _answer_text(message.content)
                    break
    return [(found.get(index), call) for index, call in enumerate(open_calls)]


def _sampled_calls(trace: _Any) -> list[tuple[int | None, tuple[str, _Any]]]:
    """Every sampled tool call with the `seq` of the tool message that follows it, which a
    call the harness answered itself does not have (`_seq_of`)."""
    return [(_seq_of(content), call) for content, call in _sampled_exchanges(trace)]


def _ordered_exchanges(
    trace: _Any, *, as_made: bool = False
) -> list[tuple[_Any, tuple[str, _Any]]]:
    """Every sampled tool call with its tool message's content (`_sampled_exchanges`), ordered
    by X4's key.

    X4 orders the calls "by the `seq` in the matching `Trace.tool_messages` content".  A
    call the harness refused has no such `seq`; it mutates nothing wherever it sorts, so
    it is kept in the position it was sampled in and nothing is pinned on the choice.

    `as_made` keeps every call in the order it was sampled: the order of a task on the user's
    own tools, whose answers carry no `seq`, so a number an answer opens with orders nothing.
    """
    rows = _sampled_exchanges(trace)
    if as_made:
        return rows
    keys: list[float] = []
    last = -1.0
    for content, _call in rows:
        seq = _seq_of(content)
        key = float(seq) if seq is not None else last + 0.5
        last = max(last, key)
        keys.append(key)
    return [rows[index] for index in sorted(range(len(rows)), key=lambda i: (keys[i], i))]


def _ordered_turns(
    trace: _Any, *, as_made: bool = False
) -> tuple[tuple[_Turn, ...], bool]:
    """The sampled calls as `tasks.Turn`s, in the order of `_ordered_exchanges`, then the last
    message when it calls no tool, and whether the episode ended with a reply
    (`replies.reply_of`)."""
    sampled = trace.assistant_messages
    turns = [
        _Turn(content="", calls=(call,), finish_reason="tool_calls")
        for _content, call in _ordered_exchanges(trace, as_made=as_made)
    ]
    if not sampled or sampled[-1].tool_calls:
        return tuple(turns), False
    last = sampled[-1].content or ""
    turns.append(_Turn(content=last, calls=(), finish_reason="stop"))
    return tuple(turns), _reply_of(last) is not None


def _verdict(data: _Any, trace: _Any) -> _Verdict:
    """The verdict on the trace, `transcripts.verdict_of`'s: `tasks.verify`'s, or
    `replay_mismatch` when the trace holds other tool answers than its calls get.  The reward is
    never its own expectation (X4).

    `turn_limit_hit` is the stop reason and nothing wider: a trace the
    wheel stopped at `max_turns`.  `is_truncated` is also true for a token limit and for a
    length-finished reply, and neither is a turn limit -- an episode cut by one of those
    ended for a reason the verdict's five arguments cannot see, and is `verifier_error`.
    """
    return _verdict_of(bundle_from_data(data), _from_trace(trace, own=False))
