"""The plan: `tasks.toml`, init's flags, the provider presets and the resolved plan.

One settings file says what to run, against which model, and when to stop.  This module reads
it, writes it, builds it from `init`'s flags, and resolves it to the plan a run carries out: the
arms, the seeds, the attempts, the model and the decoding.  `tests/test_fd1_config.py` says what
each name does.

**One validation.**  A file and a set of flags are both turned into the same document and read
by the same reader, so a value refused in the file is refused as a flag, under the same key.  A
refusal is a `ConfigError`: one line, naming the setting (and, for a file, the line it is written
on), with `.key` its dotted path and `.suggestion` the nearest known key or choice.

**Pure.**  Importing this module imports no `verifiers` and none of `tasks`, `calibration` and
`export`, which load the tokenizer file at import; reading, writing and resolving open no socket
and write no file.  So a settings file can be read and checked in an environment with no
tokenizer.  Resolving a plan needs the published design (`calibration`), and so the tokenizer:
`resolve_plan` checks for the file first and raises `TokenizerMissing` before importing anything.

**The design's literals.**  Because `calibration` cannot be imported here, this module carries its
own copy of the declared decoding, of model A's name and rates, and of the design's sixty tasks
and five attempts.  The tests hold each equal to the published card's.

**Your own tools**: a settings file with an `[own]` table makes its tasks on
the user's tools.  `[own]` holds `file`, `format`, `name`, `read`, `write`, `[own.intents]` and
`[[own.flow]]`, read into `OwnConfig`, and every one of its settings has an `init` flag of its own
(`OWN_INIT_FLAGS`, beside `INIT_FLAGS`).  Reading the file stays pure: what needs the tool file
(a tool name in `read`, `write`, the intents or a flow; the recipe, or the custom knob and its
levels, on this set) is checked when the plan is resolved, which reads the tool file from `root`.
Beside `[own]`, `[measure] preset` may name any recipe, and `custom` any knob on own tools; the
set decides which are offered, when the plan is resolved.  `tests/test_o2_config.py` pins this.

**Several dials in one file**: `[measure.dials]`, with `preset = "custom"`, holds one line per
dial with its levels, in place of `knob` and `levels`, on your own tools and on the built-in
tasks.  A file that has it is version 2; every other file is still written as version 1.  A
file's version is read before anything else in it, so one that a later Tasks wrote is refused as
that, whatever keys it holds.  `tests/test_pb_table.py` pins this.

**Tasks to train on**: `[tasks] split = "train"` puts every arm of the plan on the train split,
from any recipe but the published cards'.  No split in the file means the eval split, and nothing
that writes a file writes `split = "eval"`.  A file with the key is version 2 too, so a Tasks that
does not know the key refuses the file and never makes test tasks from it.
`tests/test_ts_settings.py` pins this.
"""

from __future__ import annotations

import dataclasses
import datetime
import hashlib
import importlib
import json
import math
import os
import re
import shlex
import tomllib
import types
import urllib.parse
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from poisson_tasks.arms import (
    _CONTROL_PAIRS,
    _GENERATOR_VERSIONS_BEFORE,
    DEFAULT_GENERATOR_VERSION,
    RECIPES,
    arm_from_id,
)
from poisson_tasks.knobs import ArmSpec, arm_id, levels
from poisson_tasks.tokenizer import _ENCODING_PATH

__all__ = [
    "ProjectConfig",
    "ModelConfig",
    "PriceConfig",
    "MeasureConfig",
    "TasksConfig",
    "DecodingConfig",
    "LimitsConfig",
    "OutputConfig",
    "OwnConfig",
    "ConfigError",
    "TokenizerMissing",
    "load_config",
    "loads_config",
    "dump_config",
    "InitFlag",
    "INIT_FLAGS",
    "OWN_INIT_FLAGS",
    "INIT_FLAG_ALIASES",
    "config_from_init_args",
    "default_spend_cap",
    "Plan",
    "resolve_plan",
    "refuse_left_generator_version",
    "tool_calls_refused",
    "runs_with_no_reasoning",
    "cache_writes_billed",
    "own_tools_unmet",
    "plan_hash",
    "plan_toolset",
    "read_own_tools",
    "plan_tool_bytes",
    "plan_flows",
    "own_file_path",
    "names_a_refused_tool",
    "OWN_LIST_FILE",
    "equivalent_init_command",
    "seeds_as_text",
    "Preset",
    "PRESETS",
    "PUBLISHED_PRICES",
    "PUBLISHED_PRICE_PRESETS",
    "published_price",
    "PRESET_NAMES",
    "SCHEMA_VERSION",
]

SCHEMA_VERSION = 1
"""The version `init` writes: the lowest that can hold the file."""
_DIALS_VERSION = 2
"""The version of a file with `[measure.dials]`, and the newest this Tasks reads."""

_NOT_SENT = "not sent"
# `[measure] preset` takes each recipe offered, then `custom`; a recipe whose knobs have not
# shipped is refused by name.
_PRESETS = (*(name for name, recipe in RECIPES.items() if recipe.offered), "custom")
# Beside `[own]` the preset may name any recipe, and the set decides when the plan is resolved.
_OWN_PRESETS = (*RECIPES, "custom")
# The knobs `[measure] preset = "custom"` offers on the built-in tasks, each with its control
# pairs: the published cards' two, and since 0.3.0 the timeouts and ratelimits knobs, whose one
# control pair is the knob's lowest and highest level, since each failed call makes the episode
# longer and the highest level adds the most, and since 0.4.0 the baddata knob, which has no
# control arm (`_NO_CONTROL_ARM` below says why).  Not `arms._CONTROL_PAIRS`, which says which
# arms the published cards measured.
_CUSTOM_CONTROLS: dict[str, tuple[tuple[int, int], ...]] = {
    **_CONTROL_PAIRS,
    "timeouts": ((0, 4),),
    "ratelimits": ((0, 4),),
    "baddata": (),
}
_KNOBS = tuple(_CUSTOM_CONTROLS)
# Why a knob `custom` offers has no control arm, said when `controls = true` asks for one.
_NO_CONTROL_ARM = {
    "baddata": (
        "baddata has no control arm: a model that trusts the first answer makes exactly "
        "level 0's calls, and the one extra read is made only by an episode that checks, so "
        "level 0 is already the control"
    ),
}
# The knobs offered on your own tools, and not on the built-in tasks, with the reason in one
# line: a knob the library has and this file does not take on the built-in tasks is refused
# naming the knobs it does take, and this one is refused naming where it is offered.
_OWN_ONLY = {
    "landed": (
        "landed is offered on your own tools only: on the built-in ledger a repeated stage "
        "call is refused and changes nothing, so a write that landed and answered a timeout "
        "has no duplicate for the end-state check to catch"
    ),
    "lagged": (
        "lagged is offered on your own tools only: the built-in ledger has no read of a "
        "record and refuses a repeated stage call, so a read that lags a write has nothing to "
        "show and a second write nothing to break"
    ),
}
# The knobs on a user's own tools, in the own generator's order (`own.generator.KNOBS`, which
# cannot be imported here: it loads the tokenizer).  The tests hold this copy equal to it.
_OWN_KNOBS = ("similarity", "faults", "history", "block", "arguments", "spread", "depth", "shape",
              "timeouts", "ratelimits", "landed", "baddata", "lagged")
# The dials `[measure.dials]` takes on the built-in tasks: every knob the library makes built-in
# tasks for.  `[measure] knob` takes `_KNOBS` alone.
_BUILT_IN_DIALS = ("depth", "distractor", "similarity", "faults", "history", "block", "arguments",
                   "shape", "spread", "timeouts", "ratelimits", "baddata")
_OWN_FORMATS = ("auto", "openai", "mcp", "openapi")
_OWN_GENERATOR_VERSION = "own-4"
# The own-tools labels before this one, each with the release whose generator change retired
# it: refused in a settings file in one line that says what moved and what the label is now.
# The built-in labels before `DEFAULT_GENERATOR_VERSION` are `arms._GENERATOR_VERSIONS_BEFORE`,
# refused the same way since 0.5.0.
_OWN_GENERATOR_VERSIONS_BEFORE = {"own-1": "0.3.0", "own-2": "0.4.0", "own-3": "0.5.0"}
OWN_LIST_FILE = "tools.mcp.json"
"""Where `init --mcp-command` saves the listed tools, beside the settings file."""
_STRICTNESSES = ("strict", "leaky")
_SPLITS = ("eval", "train")
_FIRST_LOOK_LEVELS = (1, 3, 8)
_SEED_SPACE = 2**32
_MOST_SEEDS = 1_000_000  # the most seeds one `--seeds` names, its ranges counted together

# The published cards' design: `calibration.S`, `calibration.N` and `calibration.DECODING`.
_CARD_TASKS = 60
_CARD_ATTEMPTS = 5
_CARD_DECODING: dict[str, Any] = {
    "temperature": 1.0,
    "top_p": 1.0,
    "reasoning_effort": "low",
    "max_tokens": 2048,
}
# The `openai` preset's default model since 0.4.3: the replacement OpenAI names for
# gpt-5-nano-2025-08-07, which it shut down on 2026-12-11.
_PUBLISHED_MODEL = "gpt-6-luna"
# The decoding fields `init` leaves unsent on a preset, unless a flag sets them.  Current Claude
# models answer a request that carries both `temperature` and `top_p` with a 400, and
# Anthropic's OpenAI-compatible endpoint ignores `reasoning_effort`, so on the `anthropic` preset
# neither is sent and the model runs at its own defaults.
_UNSENT_BY_DEFAULT: dict[str, tuple[tuple[str, str], ...]] = {
    "anthropic": (("--top-p", "top_p"), ("--reasoning-effort", "reasoning_effort")),
}


@dataclasses.dataclass(frozen=True)
class _ToolCalls:
    """What OpenAI says of one model's function tools on Chat Completions, which every episode of
    a run sends: the one effort they are taken `at` (`None`: at none), the effort the model runs
    at when none is `unsent`, and the page that says so, with the date it was read."""

    at: str | None
    unsent: str | None
    page: str
    read_on: str


# OpenAI answers a request with function tools at any other effort with a 400, so these are the
# models `init` writes another default for, and the runs refused before they start.  A model is
# here because OpenAI's page says it, and a model not here is never refused.  The migration guide
# says it of every model since GPT-5.4; GPT-6.3 Astra's own page lists its efforts, and `none` is
# not one.
_OPENAI_TOOL_CALLS: dict[str, _ToolCalls] = {
    name: _ToolCalls(at, unsent, "developers.openai.com/api/docs/" + page, read_on)
    for name, at, unsent, page, read_on in (
        ("gpt-6-luna", "none", "medium", "models/gpt-6-luna", "2026-12-24"),
        ("gpt-6-sol", "none", "medium", "models/gpt-6-sol", "2026-12-24"),
        ("gpt-5.6", "none", "medium", "guides/upgrading-to-gpt-5p6-sol", "2026-12-24"),
        ("gpt-5.6-sol", "none", "medium", "guides/upgrading-to-gpt-5p6-sol", "2026-12-24"),
        ("gpt-5.6-terra", "none", "medium", "guides/upgrading-to-gpt-5p6-sol", "2026-12-24"),
        ("gpt-5.6-luna", "none", "medium", "guides/upgrading-to-gpt-5p6-sol", "2026-12-24"),
        ("gpt-5.5", "none", "medium", "guides/migrate-to-responses", "2026-12-24"),
        ("gpt-5.5-2026-04-23", "none", "medium", "guides/migrate-to-responses", "2026-12-24"),
        ("gpt-5.4", "none", "none", "guides/migrate-to-responses", "2026-12-24"),
        ("gpt-5.4-2026-03-05", "none", "none", "guides/migrate-to-responses", "2026-12-24"),
        ("gpt-5.4-mini", "none", "none", "guides/migrate-to-responses", "2026-12-24"),
        ("gpt-5.4-mini-2026-03-17", "none", "none", "guides/migrate-to-responses", "2026-12-24"),
        ("gpt-5.4-nano", "none", "none", "guides/migrate-to-responses", "2026-12-24"),
        ("gpt-5.4-nano-2026-03-17", "none", "none", "guides/migrate-to-responses", "2026-12-24"),
        ("gpt-6-astra", None, None, "guides/function-calling", "2026-12-24"),
        ("gpt-6.1-sol", None, None, "models/gpt-6.1-sol", "2026-12-24"),
        ("gpt-6.1-terra", None, None, "models/gpt-6.1-terra", "2026-12-24"),
        ("gpt-6.2-astra", None, None, "guides/latest-model/gpt-6.2-astra", "2026-12-24"),
        ("gpt-6.2-sol", None, None, "guides/latest-model/gpt-6.2-astra", "2026-12-24"),
        ("gpt-6.3-astra", None, None, "guides/migrate-to-responses", "2026-12-24"),
        # served by the Responses API alone
        ("gpt-6-cyber", None, None, "models/gpt-6-cyber", "2026-12-24"),
        ("gpt-6.2-cyber", None, None, "models/gpt-6.2-cyber", "2026-12-24"),
        ("gpt-5.6-cyber", None, None, "models/gpt-5.6-cyber", "2026-12-24"),
        ("gpt-5.5-pro", None, None, "models/gpt-5.5-pro", "2026-12-24"),
        ("gpt-5.5-pro-2026-04-23", None, None, "models/gpt-5.5-pro", "2026-12-24"),
        ("gpt-5.4-pro", None, None, "models/gpt-5.4-pro", "2026-12-24"),
        ("gpt-5.4-pro-2026-03-05", None, None, "models/gpt-5.4-pro", "2026-12-24"),
    )
}

_DEFAULT_TOKEN_CAP = 2_000_000
_DEFAULT_SPEND_FLOOR = 1.0


class ConfigError(ValueError):
    """A config refused: `.key` is the dotted path, `.line` the line where one is known, and
    `.suggestion` the nearest known key or choice within two edits."""

    def __init__(
        self,
        message: str,
        *,
        key: str | None = None,
        line: int | None = None,
        suggestion: str | None = None,
    ) -> None:
        super().__init__(message)
        self.key = key
        self.line = line
        self.suggestion = suggestion


class TokenizerMissing(FileNotFoundError):
    """The tokenizer file is not in this environment, so no plan can be resolved."""


# ---------------------------------------------------------------------------
# the provider presets
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Preset:
    """One provider preset.  `None` means the setting has no default and must be given.
    `key_check_path` is appended to the endpoint, with `{model}` for the model's name.
    `asks_endpoint` and `asks_price` say whether `init` asks that question for this preset."""

    name: str
    label: str
    endpoint: str | None
    api_key_env: str | None
    default_model: str | None
    key_check_path: str
    asks_endpoint: bool
    asks_price: bool
    price_page: str | None = None
    """Where the provider lists its prices, for a provider known by name."""


_PRESET_ROWS = (
    Preset(
        name="openai",
        label="OpenAI",
        endpoint="https://api.openai.com/v1",
        api_key_env="OPENAI_API_KEY",
        default_model=_PUBLISHED_MODEL,
        key_check_path="/models/{model}",
        asks_endpoint=False,
        asks_price=True,
        price_page="https://developers.openai.com/api/docs/pricing",
    ),
    Preset(
        name="anthropic",
        label="Anthropic",
        endpoint="https://api.anthropic.com/v1/",
        api_key_env="ANTHROPIC_API_KEY",
        default_model=None,
        key_check_path="/models/{model}",
        asks_endpoint=False,
        asks_price=True,
        price_page="https://platform.claude.com/docs/en/about-claude/pricing",
    ),
    Preset(
        name="ollama",
        label="A model on this machine, through Ollama",
        endpoint="http://127.0.0.1:11434/v1",
        api_key_env="",
        default_model="qwen3:8b",
        key_check_path="/models",
        asks_endpoint=False,
        asks_price=False,
    ),
    Preset(
        name="vllm",
        label="A model on this machine or your network, through vLLM",
        endpoint="http://127.0.0.1:8000/v1",
        api_key_env="",
        default_model=None,
        key_check_path="/models",
        asks_endpoint=True,
        asks_price=False,
    ),
    Preset(
        name="openai-compatible",
        label="Another OpenAI-compatible endpoint (a URL)",
        endpoint=None,
        api_key_env=None,
        default_model=None,
        key_check_path="/models",
        asks_endpoint=True,
        asks_price=True,
    ),
)

PRESETS: Mapping[str, Preset] = types.MappingProxyType({row.name: row for row in _PRESET_ROWS})
PRESET_NAMES: tuple[str, ...] = tuple(PRESETS)


# ---------------------------------------------------------------------------
# the config: its attributes are the file's keys
# ---------------------------------------------------------------------------


class _Figure(float):
    """A price's figure as a person wrote it: the number, and its spelling in `written`.

    It is the float in every other way (equal, hashed, printed and saved as JSON alike); only
    `_as_written` reads the spelling, for the settings file and the command that writes it."""

    written: str


_TOML_NUMBER = re.compile(r"[+-]?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")


def _figure(text: str) -> float:
    """The number `text` spells, keeping the spelling where TOML reads it as the same number.
    Python reads some that TOML does not (`.5`, `5.`, `1_0`): those are the number
    alone, so the file can always be read back."""
    figure = _Figure(text)
    if _TOML_NUMBER.fullmatch(text) is None:
        return float(figure)
    figure.written = text
    return figure


def _as_written(value: float) -> str:
    """A price's figure as it was given, or the number in its shortest form."""
    return value.written if isinstance(value, _Figure) else repr(value)


@dataclasses.dataclass(frozen=True)
class PriceConfig:
    input: float
    cached_input: float
    output: float
    read_on: str


@dataclasses.dataclass(frozen=True)
class ModelConfig:
    provider: str
    name: str
    base_url: str
    api_key_env: str
    allow_plain_http_key: bool = False
    price: PriceConfig | None = None


PUBLISHED_PRICES: Mapping[str, PriceConfig] = types.MappingProxyType(
    {
        "gpt-6-luna": PriceConfig(
            input=0.10, cached_input=0.01, output=0.50, read_on="2026-11-15"
        ),
        "claude-haiku-5-5": PriceConfig(
            input=0.10, cached_input=0.01, output=0.50, read_on="2026-11-15"
        ),
        "gpt-5-nano-2025-08-07": PriceConfig(
            input=0.05, cached_input=0.005, output=0.40, read_on="2026-09-25"
        ),
    }
)
"""The price table: each published model that is paid for in dollars, at the rates its provider's
page gave on the date beside them, in dollars per million tokens.  OpenAI shut
gpt-5-nano-2025-08-07 down on 2026-12-11; its row is the price it had.  The open model has no
row: it is paid for in compute, and the presets that serve it ask for no price."""
PUBLISHED_PRICE_PRESETS: Mapping[str, str] = types.MappingProxyType(
    {
        "gpt-6-luna": "openai",
        "claude-haiku-5-5": "anthropic",
        "gpt-5-nano-2025-08-07": "openai",
    }
)
"""The preset that serves each model of the price table.  `init` prefills a model's price on
that preset and on no other."""


def published_price(provider: str, model: str) -> PriceConfig | None:
    """The price `init` prefills for `model` on the preset `provider`, or `None`."""
    if PUBLISHED_PRICE_PRESETS.get(model) != provider:
        return None
    return PUBLISHED_PRICES[model]


_CACHE_WRITES_BILLED = frozenset({
    "gpt-6-luna", "gpt-6-sol", "gpt-5.6", "gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna",
})
"""The OpenAI models that bill a cache write, at 1.25 times the uncached input rate, of those that
take a run's tool calls: "GPT-5.6 and later" on developers.openai.com/api/docs/guides/prompt-caching
and the "30m write" column of developers.openai.com/api/docs/pricing, read 2026-12-25."""


def _at_openai(base_url: str) -> bool:
    """Whether an endpoint is OpenAI's own: api.openai.com, or one of its regional addresses
    (`us.api.openai.com`)."""
    try:
        host = urllib.parse.urlsplit(base_url).hostname or ""
    except ValueError:
        return False
    return host == "api.openai.com" or host.endswith(".api.openai.com")


@dataclasses.dataclass(frozen=True)
class MeasureConfig:
    preset: str
    knob: str | None = None
    levels: tuple[int, ...] | None = None
    controls: bool | None = None
    strictness: str | None = None
    dials: tuple[tuple[str, tuple[int, ...]], ...] | None = None
    """`[measure.dials]`: each dial with its levels, both as written.  With it `knob` and `levels`
    are `None`."""


@dataclasses.dataclass(frozen=True)
class TasksConfig:
    per_level: int | None
    seeds: tuple[int, ...] | None
    attempts: int
    generator_version: str | None = None
    split: str = "eval"
    """`"eval"`, the tasks to test on, or `"train"`, the tasks to train on."""


@dataclasses.dataclass(frozen=True)
class DecodingConfig:
    temperature: float
    top_p: float | str
    reasoning_effort: str
    max_tokens: int | str


@dataclasses.dataclass(frozen=True)
class LimitsConfig:
    spend_usd: float | None
    tokens: int | None
    max_model_calls: int
    concurrency: int


@dataclasses.dataclass(frozen=True)
class OutputConfig:
    runs: str
    tasks: str


@dataclasses.dataclass(frozen=True)
class OwnConfig:
    """The `[own]` table: the tool file (relative to the settings file),
    its format (`auto` decides by shape), the set's name (`None`: the file's stem), the tools
    declared read and write, the intents as `(tool, text)` pairs in the file's order, and the
    flows as `(from, field, to, param)`."""

    file: str
    format: str = "auto"
    name: str | None = None
    read: tuple[str, ...] = ()
    write: tuple[str, ...] = ()
    intents: tuple[tuple[str, str], ...] = ()
    flows: tuple[tuple[str, str, str, str], ...] = ()


@dataclasses.dataclass(frozen=True)
class ProjectConfig:
    version: int
    model: ModelConfig
    measure: MeasureConfig
    tasks: TasksConfig
    decoding: DecodingConfig
    limits: LimitsConfig
    output: OutputConfig
    own: OwnConfig | None = None


# The file's tables and the keys each may hold, in the order the file is written in.
_KEYS: dict[str, tuple[str, ...]] = {
    "": ("version", "model", "measure", "tasks", "decoding", "limits", "output", "own"),
    "model": ("provider", "name", "base_url", "api_key_env", "allow_plain_http_key", "price"),
    "model.price": ("input", "cached_input", "output", "read_on"),
    "measure": ("preset", "knob", "levels", "controls", "strictness", "dials"),
    "measure.dials": (),  # its keys are dials, which `_Reader.dials` checks
    "tasks": ("split", "per_level", "seeds", "attempts", "generator_version"),
    "decoding": ("temperature", "top_p", "reasoning_effort", "max_tokens"),
    "limits": ("spend_usd", "tokens", "max_model_calls", "concurrency"),
    "output": ("runs", "tasks"),
    "own": ("file", "format", "name", "read", "write", "intents", "flow"),
}
_FLOW_KEYS = ("from", "field", "to", "param")


# ---------------------------------------------------------------------------
# words for a message
# ---------------------------------------------------------------------------


def _a_level_of(dial: str) -> str:
    """`a depth level`, `an arguments level`."""
    return f"{'an' if dial[0] in 'aeiou' else 'a'} {dial} level"


def _show(value: Any) -> str:
    """A value as the file would write it, for a message: never a Python repr."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_show(item) for item in value) + "]"
    if isinstance(value, Mapping):
        return "a table"
    return str(value)


def _bare_variable_name(value: str) -> str | None:
    """The variable's name inside a value written as a shell would write it (`$NAME`,
    `${NAME}`, `NAME=...`), or `None` when nothing of that shape names a variable."""
    match = re.fullmatch(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)"
                         r"|([A-Za-z_][A-Za-z0-9_]*)=.*", value, re.S)
    if match is None:
        return None
    return next(group for group in match.groups() if group is not None)


def _is_knob(word: str) -> bool:
    """Whether the library makes tasks for a knob of this name, offered here or not."""
    try:
        levels(word)
    except ValueError:
        return False
    return True


def _listed(items: Sequence[Any], last: str = "and") -> str:
    words = [str(item) for item in items]
    if len(words) < 2:
        return "".join(words)
    return ", ".join(words[:-1]) + f" {last} " + words[-1]


def _not_shipped(knobs: Sequence[str]) -> str:
    """The knobs a recipe waits on, said as not shipped: it is offered once any one ships."""
    if len(knobs) == 1:
        return f"{knobs[0]} has not shipped"
    if len(knobs) == 2:
        return f"neither {knobs[0]} nor {knobs[1]} has shipped"
    return f"none of {_listed(knobs)} has shipped"


def _edits(a: str, b: str) -> int:
    """The edit distance between two words: insertions, deletions and substitutions."""
    row = list(range(len(b) + 1))
    for i, left in enumerate(a, start=1):
        previous, row[0] = row[0], i
        for j, right in enumerate(b, start=1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (left != right))
    return row[-1]


def _nearest(word: str, known: Sequence[str]) -> str | None:
    """The known word nearest to `word`, when it is within two edits; the first of equals."""
    best: tuple[int, str] | None = None
    for candidate in known:
        distance = _edits(word, candidate)
        if distance <= 2 and (best is None or distance < best[0]):
            best = (distance, candidate)
    return None if best is None else best[1]


def _whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


# ---------------------------------------------------------------------------
# where each key is written in a file
# ---------------------------------------------------------------------------

_KEY_PART = r"""(?:[A-Za-z0-9_-]+|"[^"]*"|'[^']*')"""
_DOTTED_KEY = rf"{_KEY_PART}(?:\s*\.\s*{_KEY_PART})*"
_HEADER = re.compile(rf"^\s*\[\s*({_DOTTED_KEY})\s*\]\s*(?:#.*)?$")
_ASSIGNMENT = re.compile(rf"^\s*({_DOTTED_KEY})\s*=")


def _key_lines(text: str) -> dict[str, int]:
    """The 1-based line each table header and each key is written on, by dotted path.

    `tomllib` gives a line only for a file that is not TOML, so a refused key's line is found in
    the text.  It reads table headers and `key = value` lines, which is how this file is written;
    a key set some other way (inside an inline table) takes the line of the table around it.
    """
    lines: dict[str, int] = {}
    table: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        header = _HEADER.match(line)
        assignment = None if header else _ASSIGNMENT.match(line)
        if header:
            table = [part.strip("\"'") for part in re.findall(_KEY_PART, header.group(1))]
            parts = table
        elif assignment:
            parts = table + [
                part.strip("\"'") for part in re.findall(_KEY_PART, assignment.group(1))
            ]
        else:
            continue
        for end in range(len(table) + 1 if assignment else 1, len(parts) + 1):
            lines.setdefault(".".join(parts[:end]), number)
    return lines


def _name_in_file(key: str) -> str:
    """A key as a reader of the file knows it: `[tasks] per_level`, `[measure]`, `version`."""
    table, _, last = key.rpartition(".")
    if key in _KEYS:
        return f"[{key}]"
    return f"[{table}] {last}" if table else last


# ---------------------------------------------------------------------------
# the one reader, of a file's document and of the document init's flags make
# ---------------------------------------------------------------------------

_MISSING: Any = object()


class _Reader:
    """Reads a document (the nested tables of a `tasks.toml`) into a `ProjectConfig`, or refuses.

    `name` turns a key into what its author calls it (the file's `[tasks] per_level`, or the
    flag `--tasks-per-level`), `source` is the file's name or `None` for flags, and `lines` is
    where each key is written.
    """

    def __init__(
        self,
        document: Mapping[str, Any],
        *,
        name: Callable[[str], str],
        source: str | None = None,
        lines: Mapping[str, int] | None = None,
    ) -> None:
        self.document = document
        self.name = name
        self.source = source
        self.lines = lines or {}

    # -- refusing ----------------------------------------------------------

    def line_of(self, key: str) -> int | None:
        """The line `key` is written on, or the line of the nearest table around it."""
        while key:
            if key in self.lines:
                return self.lines[key]
            key = key.rpartition(".")[0]
        return None

    def refusal(self, key: str, problem: str, *, suggestion: str | None = None) -> ConfigError:
        line = self.line_of(key)
        where = ""
        if self.source is not None:
            where = f"{self.source}: " if line is None else f"{self.source} line {line}: "
        return ConfigError(where + problem, key=key, line=line, suggestion=suggestion)

    # -- reaching into the document ------------------------------------------

    def get(self, key: str) -> Any:
        value: Any = self.document
        for part in key.split("."):
            if not isinstance(value, Mapping) or part not in value:
                return _MISSING
            value = value[part]
        return value

    def need(self, key: str) -> Any:
        value = self.get(key)
        if value is _MISSING:
            raise self.refusal(key, f"{self.name(key)} is not set, and it has to be")
        return value

    def table(self, key: str, *, required: bool = True) -> bool:
        """Whether the table `key` is there; refused when it is something other than a table."""
        value = self.get(key)
        if value is _MISSING:
            if required:
                raise self.refusal(key, f"{self.name(key)} is missing, and it has to be there")
            return False
        if not isinstance(value, Mapping):
            raise self.refusal(
                key, f"{key.rpartition('.')[2]} is {_show(value)}; it must be a table, [{key}]"
            )
        return True

    # -- one value of each kind ----------------------------------------------

    def whole(self, key: str, value: Any, *, low: int, high: int | None = None) -> int:
        allowed = f"{low} or more" if high is None else f"from {low} to {high}"
        if not _whole(value):
            raise self.refusal(
                key, f"{self.name(key)} is {_show(value)}; it must be a whole number, {allowed}"
            )
        if value < low or (high is not None and value > high):
            raise self.refusal(key, f"{self.name(key)} is {value}; it must be {allowed}")
        return int(value)

    def number(
        self,
        key: str,
        value: Any,
        *,
        above: float | None = None,
        low: float = 0.0,
        high: float | None = None,
    ) -> float:
        if above is not None:
            allowed = f"above {above:g}" + ("" if high is None else f" and at most {high:g}")
        else:
            allowed = f"{low:g} or more"
        if not _number(value):
            raise self.refusal(
                key, f"{self.name(key)} is {_show(value)}; it must be a number, {allowed}"
            )
        too_low = value <= above if above is not None else value < low
        if too_low or (high is not None and value > high):
            raise self.refusal(key, f"{self.name(key)} is {_show(value)}; it must be {allowed}")
        return float(value)

    def text(self, key: str, value: Any, what: str) -> str:
        if not isinstance(value, str) or not value:
            raise self.refusal(key, f"{self.name(key)} is {_show(value)}; it must be {what}")
        return value

    def switch(self, key: str, value: Any) -> bool:
        if not isinstance(value, bool):
            raise self.refusal(key, f"{self.name(key)} is {_show(value)}; it must be true or false")
        return value

    def choice(self, key: str, value: Any, choices: Sequence[str], what: str) -> str:
        if isinstance(value, str) and value in choices:
            return value
        offered = _listed(choices, "or")
        if not isinstance(value, str):
            raise self.refusal(
                key, f"{self.name(key)} is {_show(value)}; it must be one of {offered}"
            )
        near = _nearest(value, choices)
        hint = f'; did you mean "{near}"?' if near is not None else f"; it is one of {offered}"
        raise self.refusal(
            key, f"{self.name(key)}: {_show(value)} is not {what}{hint}", suggestion=near
        )

    def whole_list(self, key: str, value: Any, what: str) -> tuple[int, ...]:
        """A non-empty list of whole numbers with none repeated."""
        if not isinstance(value, list) or not all(_whole(item) for item in value):
            raise self.refusal(
                key, f"{self.name(key)} is {_show(value)}; it must be a list of whole numbers"
            )
        if not value:
            raise self.refusal(key, f"{self.name(key)} is empty; it must hold at least one {what}")
        repeated = sorted(item for item, times in Counter(value).items() if times > 1)
        if repeated:
            raise self.refusal(
                key,
                f"{self.name(key)} holds {_listed(repeated)} more than once; "
                f"each {what} is given once",
            )
        return tuple(value)

    # -- unknown keys and tables ---------------------------------------------

    def refuse_unknown(self, table: str = "") -> None:
        """Refuse the first key or table, in the order written, that the file does not have."""
        here = self.document if not table else self.get(table)
        for key, value in here.items():
            path = f"{table}.{key}" if table else key
            if key not in _KEYS[table]:
                near = _nearest(key, _KEYS[table])
                suggestion = None if near is None else (f"{table}.{near}" if table else near)
                if isinstance(value, Mapping):
                    problem = f"[{path}] is not a table of this file"
                    hint = "" if suggestion is None else f"; did you mean [{suggestion}]?"
                else:
                    problem = (f"[{table}] " if table else "") + f'"{key}" is not a setting'
                    hint = "" if near is None else f'; did you mean "{near}"?'
                raise self.refusal(path, problem + hint, suggestion=suggestion)
            if _KEYS.get(path) and isinstance(value, Mapping):
                self.refuse_unknown(path)

    # -- the tables ----------------------------------------------------------

    def config(self) -> ProjectConfig:
        self.refuse_newer()
        self.refuse_unknown()
        version = self.version()
        model = self.model()
        measure = self.measure()
        tasks = self.tasks(measure)
        decoding = self.decoding()
        limits = self.limits(model)
        output = self.output()
        own = self.own()
        return ProjectConfig(
            version=version,
            model=model,
            measure=measure,
            tasks=tasks,
            decoding=decoding,
            limits=limits,
            output=output,
            own=own,
        )

    @property
    def on_own_tools(self) -> bool:
        """Whether the document has an `[own]` table: its tasks are on the user's tools."""
        return self.get("own") is not _MISSING

    def refuse_newer(self) -> None:
        """Refuse a file a later Tasks wrote, before looking at a key or a table only it knows."""
        key = "version"
        version = self.get(key)
        if _whole(version) and version > _DIALS_VERSION:
            raise self.refusal(
                key,
                f"{self.name(key)} is {version}, which a newer Poisson Tasks wrote; this one "
                f"({_package_version()}) reads versions {SCHEMA_VERSION} to {_DIALS_VERSION}",
            )

    def version(self) -> int:
        return self.whole("version", self.need("version"), low=1)

    def model(self) -> ModelConfig:
        self.table("model")
        provider = self.choice(
            "model.provider", self.need("model.provider"), PRESET_NAMES, "a provider"
        )
        name = self.text(
            "model.name", self.need("model.name"), "the model's name, as the provider spells it"
        )
        key = "model.base_url"
        base_url = self.text(key, self.need(key), "the endpoint's URL")
        parts = urllib.parse.urlsplit(base_url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise self.refusal(
                key,
                f"{self.name(key)} is {_show(base_url)}; it must be a URL starting with "
                "https:// or http://",
            )
        key = "model.api_key_env"
        api_key_env = self.need(key)
        if not isinstance(api_key_env, str):
            raise self.refusal(
                key,
                f"{self.name(key)} is {_show(api_key_env)}; it must be the name of the "
                'environment variable that holds the key, or "" for no key',
            )
        if api_key_env and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", api_key_env):
            bare = _bare_variable_name(api_key_env)
            if bare is not None:
                raise self.refusal(
                    key,
                    f"{self.name(key)} is {_show(api_key_env)}, which is not a variable's name; "
                    f"write the name alone, as {bare}",
                    suggestion=bare,
                )
            raise self.refusal(
                key,
                f"{self.name(key)} is {_show(api_key_env)}, which is not a variable's name: a "
                "name is letters, digits and _, and does not start with a digit",
            )
        if api_key_env and "API_KEY" not in api_key_env.upper():
            raise self.refusal(
                key,
                f"{self.name(key)} is {_show(api_key_env)}; the variable's name must contain "
                'API_KEY, so that the key is kept from the program under test, or be "" for no '
                "key",
            )
        key = "model.allow_plain_http_key"
        allow = False if self.get(key) is _MISSING else self.switch(key, self.get(key))
        price = None
        if self.table("model.price", required=False):
            figures = {}
            for field in ("input", "cached_input", "output"):
                given = self.need(f"model.price.{field}")
                number = self.number(f"model.price.{field}", given)
                figures[field] = given if isinstance(given, _Figure) else number
            price = PriceConfig(read_on=self.read_on(), **figures)
        return ModelConfig(
            provider=provider,
            name=name,
            base_url=base_url,
            api_key_env=api_key_env,
            allow_plain_http_key=allow,
            price=price,
        )

    def read_on(self) -> str:
        key = "model.price.read_on"
        value = self.need(key)
        if type(value) is datetime.date:
            return value.isoformat()
        if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value, re.ASCII):
            try:
                datetime.date.fromisoformat(value)
            except ValueError:
                pass
            else:
                return value
        raise self.refusal(
            key,
            f"{self.name(key)} is {_show(value)}; it must be the date the prices were read, "
            'as "2026-09-25"',
        )

    def measure(self) -> MeasureConfig:
        self.table("measure")
        key = "measure.preset"
        value = self.need(key)
        own = self.on_own_tools
        recipe = RECIPES.get(value) if isinstance(value, str) else None
        if recipe is not None and not recipe.offered and not own:
            raise self.refusal(
                key,
                f"{self.name(key)}: {_show(value)} is a recipe not offered yet, because "
                f"{_not_shipped(recipe.waiting)}",
            )
        preset = self.choice(key, value, _OWN_PRESETS if own else _PRESETS, "a recipe")
        if own and preset == "card":
            raise self.refusal(
                key,
                f'{self.name(key)}: "card" is the published cards\' design, on the built-in tasks, '
                "and is never run on your tools; choose another recipe",
            )
        custom_keys = ("knob", "levels", "controls", "strictness", "dials")
        if preset != "custom":
            for field in custom_keys:
                key = f"measure.{field}"
                if self.get(key) is not _MISSING:
                    raise self.refusal(
                        key,
                        f"{self.name(key)} is read only when {self.name('measure.preset')} is "
                        f'"custom"; with "{preset}" it would change nothing, so it is refused',
                    )
            return MeasureConfig(preset=preset)

        given = {field: self.get(f"measure.{field}") for field in custom_keys}
        if given["dials"] is not _MISSING:
            return self.dials_measure(preset, given)
        if own:
            return self.own_measure(preset, given)
        knob = "depth"
        if given["knob"] is not _MISSING:
            key = "measure.knob"
            if isinstance(given["knob"], str) and given["knob"] in _OWN_ONLY:
                raise self.refusal(key, f"{self.name(key)}: {_OWN_ONLY[given['knob']]}")
            if isinstance(given["knob"], str) and given["knob"] not in _KNOBS and _is_knob(
                given["knob"]
            ):
                raise self.refusal(
                    key,
                    f"{self.name(key)}: {_show(given['knob'])} is a knob not offered here yet; "
                    f"the knobs offered are {_listed(_KNOBS)}",
                )
            knob = self.choice(key, given["knob"], _KNOBS, "a knob")
        candidates = levels(knob)
        chosen = candidates
        if given["levels"] is not _MISSING:
            key = "measure.levels"
            chosen = self.whole_list(key, given["levels"], "level")
            for level in chosen:
                if level not in candidates:
                    raise self.refusal(
                        key,
                        f"{self.name(key)}: level {level} is not {_a_level_of(knob)}; "
                        f"the levels are {_listed(candidates)}",
                    )
        controls = False
        if given["controls"] is not _MISSING:
            key = "measure.controls"
            controls = self.switch(key, given["controls"])
            pairs = _CUSTOM_CONTROLS[knob]
            if controls and knob in _NO_CONTROL_ARM:
                raise self.refusal(key, f"{self.name(key)} is true, and {_NO_CONTROL_ARM[knob]}")
            if controls and not any(low in chosen and high in chosen for low, high in pairs):
                both = _listed([f"{low} and {high}" for low, high in pairs], "or")
                raise self.refusal(
                    key,
                    f"{self.name(key)} is true, and no control arm fits these levels: a {knob} "
                    f"control arm needs both of its levels chosen, {both}",
                )
        strictness = "strict"
        if given["strictness"] is not _MISSING:
            strictness = self.choice(
                "measure.strictness", given["strictness"], _STRICTNESSES, "a strictness"
            )
        return MeasureConfig(
            preset=preset, knob=knob, levels=chosen, controls=controls, strictness=strictness
        )

    def own_measure(self, preset: str, given: Mapping[str, Any]) -> MeasureConfig:
        """`custom` beside `[own]`, for every knob:
        the knob is one of own tools' eight, its levels whole numbers, and there are no control
        arms; whether this set reaches the knob and its levels is the plan's to say."""
        knob = "depth"
        if given["knob"] is not _MISSING:
            key = "measure.knob"
            if isinstance(given["knob"], str) and given["knob"] not in _OWN_KNOBS and _is_knob(
                given["knob"]
            ):
                raise self.refusal(
                    key,
                    f"{self.name(key)}: {_show(given['knob'])} is not a knob on your tools; the "
                    f"knobs there are {_listed(_OWN_KNOBS)}",
                )
            knob = self.choice(key, given["knob"], _OWN_KNOBS, "a knob")
        chosen: tuple[int, ...] | None = None
        if given["levels"] is not _MISSING:
            chosen = self.whole_list("measure.levels", given["levels"], "level")
        self.no_own_controls(given["controls"])
        strictness = "strict"
        if given["strictness"] is not _MISSING:
            strictness = self.choice(
                "measure.strictness", given["strictness"], _STRICTNESSES, "a strictness"
            )
        return MeasureConfig(
            preset=preset, knob=knob, levels=chosen, controls=False, strictness=strictness
        )

    def no_own_controls(self, value: Any) -> None:
        """Refuse `controls = true` on your own tools, where there are no control arms."""
        key = "measure.controls"
        if value is not _MISSING and self.switch(key, value):
            raise self.refusal(
                key,
                f"{self.name(key)} is true, and there are no control arms on your tools: a "
                "control's length is made of the built-in table's own tools",
            )

    def dials_measure(self, preset: str, given: Mapping[str, Any]) -> MeasureConfig:
        """`custom` with `[measure.dials]`, on either kind of tasks: no knob, no levels and no
        control arms beside it, and one strictness for every dial."""
        dials = self.dials(given)
        if self.on_own_tools:
            self.no_own_controls(given["controls"])
        elif given["controls"] is not _MISSING:
            key = "measure.controls"
            if self.switch(key, given["controls"]):
                raise self.refusal(
                    key,
                    f"{self.name(key)} is true, and {self.name('measure.dials')} makes no "
                    "control arms: they belong to one dial, so give that dial alone, with "
                    f"{self.name('measure.knob')} and {self.name('measure.levels')}",
                )
        strictness = "strict"
        if given["strictness"] is not _MISSING:
            strictness = self.choice(
                "measure.strictness", given["strictness"], _STRICTNESSES, "a strictness"
            )
        return MeasureConfig(preset=preset, controls=False, strictness=strictness, dials=dials)

    def dials(self, given: Mapping[str, Any]) -> tuple[tuple[str, tuple[int, ...]], ...]:
        """The table's dials with their levels, in the order written.  The built-in tasks' levels
        are fixed, so one a dial does not have is refused here; which levels your own tools reach
        is the plan's to say."""
        table = "measure.dials"
        for field in ("knob", "levels"):
            if given[field] is not _MISSING:
                key = f"measure.{field}"
                raise self.refusal(
                    key,
                    f"{self.name(key)} and {self.name(table)} both say what to run; keep one",
                )
        self.table(table)
        if self.version() < _DIALS_VERSION:
            raise self.refusal(
                table,
                f"{self.name(table)} is read from version {_DIALS_VERSION} of this file on; "
                f"write version = {_DIALS_VERSION} at its top",
            )
        if not given["dials"]:
            raise self.refusal(
                table,
                f"{self.name(table)} names no dial; give each its levels, as faults = [0, 1]",
            )
        own = self.on_own_tools
        offered = _OWN_KNOBS if own else _BUILT_IN_DIALS
        dials: list[tuple[str, tuple[int, ...]]] = []
        for dial, value in given["dials"].items():
            key = f"{table}.{dial}"
            if not own and dial in _OWN_ONLY:
                raise self.refusal(key, f"{self.name(table)}: {_OWN_ONLY[dial]}")
            if dial not in offered:
                near = _nearest(dial, offered)
                where = "a dial on your tools" if own else "a dial of the built-in tasks"
                hint = (
                    f'; did you mean "{near}"?' if near is not None
                    else f"; the dials there are {_listed(offered)}"
                )
                raise self.refusal(
                    key, f"{self.name(table)}: {_show(dial)} is not {where}{hint}",
                    suggestion=near,
                )
            chosen = self.whole_list(key, value, "level")
            if not own:
                for level in chosen:
                    if level not in levels(dial):
                        raise self.refusal(
                            key,
                            f"{self.name(table)} {dial}: level {level} is not "
                            f"{_a_level_of(dial)}; the levels are {_listed(levels(dial))}",
                        )
            dials.append((dial, chosen))
        return tuple(dials)

    def tasks(self, measure: MeasureConfig) -> TasksConfig:
        card = measure.preset == "card"
        there = self.table("tasks", required=not card)
        given = {
            field: self.get(f"tasks.{field}") if there else _MISSING for field in _KEYS["tasks"]
        }
        version = None
        if given["generator_version"] is not _MISSING:
            version = self.text(
                "tasks.generator_version", given["generator_version"], "a generator version"
            )
        split = self.split(given["split"], card=card)
        if card:
            return self.card_tasks(given, version)

        per_level: int | None = None
        seeds: tuple[int, ...] | None = None
        if given["seeds"] is not _MISSING:
            key = "tasks.seeds"
            if given["per_level"] is not _MISSING:
                raise self.refusal(
                    key,
                    f"{self.name(key)} and {self.name('tasks.per_level')} are both set; a plan "
                    "takes its tasks from one of them",
                )
            written = given["seeds"]
            if self.source is None and isinstance(written, str):
                written = self.seed_ranges(key, written)
            seeds = self.whole_list(key, written, "seed")
            outside = [seed for seed in seeds if not 0 <= seed < _SEED_SPACE]
            if outside:
                raise self.refusal(
                    key,
                    f"{self.name(key)} holds {outside[0]}; a seed is a whole number from 0 to "
                    f"{_SEED_SPACE - 1}",
                )
        else:
            key = "tasks.per_level"
            per_level = self.whole(key, self.need(key), low=1, high=_CARD_TASKS)
        attempts = self.whole("tasks.attempts", self.need("tasks.attempts"), low=1)
        return TasksConfig(
            per_level=per_level,
            seeds=seeds,
            attempts=attempts,
            generator_version=version,
            split=split,
        )

    def split(self, value: Any, *, card: bool) -> str:
        """`[tasks] split`, which is `eval` when it is not there.  A file has to be version 2 to
        hold it, and the published cards' design is on the eval split alone."""
        key = "tasks.split"
        if value is _MISSING:
            return "eval"
        if self.source is not None and self.version() < _DIALS_VERSION:
            raise self.refusal(
                key,
                f"{self.name(key)} is read from version {_DIALS_VERSION} of this file on; write "
                f"version = {_DIALS_VERSION} at its top",
            )
        split = self.choice(key, value, _SPLITS, "a split")
        if card and split != "eval":
            raise self.refusal(
                key,
                f"{self.name(key)} is {_show(split)}; the published cards' design is on the eval "
                "split, and a plan that says anything else is not that design",
            )
        return split

    def seed_ranges(self, key: str, text: str) -> list[int]:
        """The seeds an option names, `1-300,404`: whole numbers and ranges with both ends in.
        They are counted before any list is made."""
        spans: list[tuple[int, int]] = []
        problem = ""
        for part in (part.strip() for part in text.split(",")):
            found = re.fullmatch(r"([0-9]+)-([0-9]+)", part)
            if found is not None:
                low, high = int(found[1]), int(found[2])
                if high < low:
                    problem = f"{part} runs backward; write {high}-{low}"
                    break
                spans.append((low, high))
            elif re.fullmatch(r"[+-]?[0-9]+", part):
                spans.append((int(part), int(part)))
            else:
                problem = "it takes whole numbers and ranges, as 1-300,404"
                break
        count = sum(high - low + 1 for low, high in spans)
        if not problem and count > _MOST_SEEDS:
            problem = f"that is {count:,} seeds, and one list holds at most {_MOST_SEEDS:,}"
        if problem:
            raise self.refusal(key, f"{self.name(key)} is {_show(text)}; {problem}")
        return [seed for low, high in spans for seed in range(low, high + 1)]

    def card_tasks(self, given: Mapping[str, Any], version: str | None) -> TasksConfig:
        """The card preset's `[tasks]`: absent, or exactly the published design."""
        design = (
            f"the published cards' design is {_CARD_TASKS} tasks per level and {_CARD_ATTEMPTS} "
            "attempts, and a plan that says anything else is not that design"
        )
        if given["seeds"] is not _MISSING:
            key = "tasks.seeds"
            raise self.refusal(key, f"{self.name(key)} is set; {design}")
        for field, fixed in (("per_level", _CARD_TASKS), ("attempts", _CARD_ATTEMPTS)):
            key = f"tasks.{field}"
            if given[field] is not _MISSING and (self.whole(key, given[field], low=1) != fixed):
                raise self.refusal(key, f"{self.name(key)} is {given[field]}; {design}")
        if version is not None and version != DEFAULT_GENERATOR_VERSION:
            key = "tasks.generator_version"
            raise self.refusal(
                key,
                f"{self.name(key)} is {_show(version)}; the card recipe makes its tasks at "
                f'"{DEFAULT_GENERATOR_VERSION}", this release\'s generator, and tasks at another '
                "version carry other ids",
            )
        return TasksConfig(
            per_level=_CARD_TASKS, seeds=None, attempts=_CARD_ATTEMPTS, generator_version=version
        )

    def decoding(self) -> DecodingConfig:
        self.table("decoding")
        key = "decoding.temperature"
        value = self.need(key)
        if value == _NOT_SENT:
            raise self.refusal(
                key,
                f'{self.name(key)} is "{_NOT_SENT}"; the temperature is always sent, because '
                "repeated attempts at a task need a decoding that is not deterministic",
            )
        temperature = self.number(key, value, above=0)
        key = "decoding.top_p"
        value = self.need(key)
        top_p: float | str = _NOT_SENT
        if value != _NOT_SENT:
            top_p = self.number(key, value, above=0, high=1)
        effort = self.text(
            "decoding.reasoning_effort",
            self.need("decoding.reasoning_effort"),
            f'a reasoning effort the provider takes, or "{_NOT_SENT}"',
        )
        key = "decoding.max_tokens"
        value = self.need(key)
        max_tokens: int | str = _NOT_SENT
        if value != _NOT_SENT:
            max_tokens = self.whole(key, value, low=1)
        return DecodingConfig(
            temperature=temperature, top_p=top_p, reasoning_effort=effort, max_tokens=max_tokens
        )

    def limits(self, model: ModelConfig) -> LimitsConfig:
        self.table("limits")
        spend: float | None = None
        tokens: int | None = None
        if self.get("limits.spend_usd") is not _MISSING:
            spend = self.number("limits.spend_usd", self.get("limits.spend_usd"), above=0)
        if self.get("limits.tokens") is not _MISSING:
            tokens = self.whole("limits.tokens", self.get("limits.tokens"), low=1)
        calls = self.whole("limits.max_model_calls", self.need("limits.max_model_calls"), low=1)
        concurrency = self.whole("limits.concurrency", self.need("limits.concurrency"), low=1)
        spend_name, tokens_name = self.name("limits.spend_usd"), self.name("limits.tokens")
        if spend is None and tokens is None:
            raise self.refusal(
                "limits",
                f"neither {spend_name} nor {tokens_name} is set, so nothing would stop the run; "
                "set one of them",
            )
        if spend is not None and model.price is None:
            raise self.refusal(
                "limits.spend_usd",
                f"{spend_name} is set and the model has no price, so dollars cannot be counted; "
                f"give the price, or cap the run with {tokens_name}",
            )
        return LimitsConfig(
            spend_usd=spend, tokens=tokens, max_model_calls=calls, concurrency=concurrency
        )

    def output(self) -> OutputConfig:
        self.table("output")
        return OutputConfig(
            runs=self.text("output.runs", self.need("output.runs"), "a folder's name"),
            tasks=self.text("output.tasks", self.need("output.tasks"), "a folder's name"),
        )

    # -- your own tools ---------------------------------------------------------

    def tool_names(self, key: str) -> tuple[str, ...]:
        """A list of tool names, none empty and none repeated; `[]` when the key is not set."""
        value = self.get(key)
        if value is _MISSING:
            return ()
        if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
            raise self.refusal(
                key, f"{self.name(key)} is {_show(value)}; it must be a list of tool names"
            )
        repeated = sorted({item for item in value if value.count(item) > 1})
        if repeated:
            raise self.refusal(
                key,
                f"{self.name(key)} holds {_listed(repeated)} more than once; name each tool once",
            )
        return tuple(value)

    def own(self) -> OwnConfig | None:
        if not self.table("own", required=False):
            return None
        file = self.text("own.file", self.need("own.file"), "the tool file's path")
        fmt = "auto"
        if self.get("own.format") is not _MISSING:
            fmt = self.choice(
                "own.format", self.get("own.format"), _OWN_FORMATS, "a format Tasks reads"
            )
        name: str | None = None
        if self.get("own.name") is not _MISSING:
            name = self.text("own.name", self.get("own.name"), "the set's name, shown on the card")
        read = self.tool_names("own.read")
        write = self.tool_names("own.write")
        both = [tool for tool in write if tool in read]
        if both:
            raise self.refusal(
                "own.write",
                f"{self.name('own.write')} and {self.name('own.read')} both hold "
                f"{_show(both[0])}; a tool is one or the other",
            )
        intents: list[tuple[str, str]] = []
        if self.get("own.intents") is not _MISSING:
            key = "own.intents"
            table = self.get(key)
            if not isinstance(table, Mapping):
                raise self.refusal(
                    key, f"intents is {_show(table)}; it must be a table, [own.intents]"
                )
            for tool, text in table.items():
                if not isinstance(text, str) or not text.strip():
                    raise self.refusal(
                        key,
                        f"{self.name(key)}: {tool} is {_show(text)}; an intent is one line of "
                        "text, what the request says instead of the tool's name",
                    )
                intents.append((str(tool), text))
        flows: list[tuple[str, str, str, str]] = []
        if self.get("own.flow") is not _MISSING:
            key = "own.flow"
            rows = self.get(key)
            if not isinstance(rows, list) or not all(isinstance(row, Mapping) for row in rows):
                raise self.refusal(
                    key,
                    f"flow is {_show(rows)}; each flow is a table, [[own.flow]], with from, "
                    "field, to and param",
                )
            for row in rows:
                for field in _FLOW_KEYS:
                    if field not in row:
                        raise self.refusal(
                            key,
                            f"{self.name(key)}: a flow is missing {field}; each flow needs "
                            f"{_listed(_FLOW_KEYS)}",
                        )
                    if not isinstance(row[field], str) or not row[field]:
                        raise self.refusal(
                            key,
                            f"{self.name(key)}: {field} is {_show(row[field])}; it must be text",
                        )
                extra = [field for field in row if field not in _FLOW_KEYS]
                if extra:
                    raise self.refusal(
                        key,
                        f'{self.name(key)}: "{extra[0]}" is not a setting of a flow; a flow has '
                        f"{_listed(_FLOW_KEYS)}",
                    )
                flows.append(tuple(str(row[field]) for field in _FLOW_KEYS))  # type: ignore[arg-type]
        return OwnConfig(
            file=file, format=fmt, name=name, read=read, write=write,
            intents=tuple(intents), flows=tuple(flows),
        )


def _package_version() -> str:
    from importlib import metadata

    try:
        return "version " + metadata.version("poisson-tasks")
    except metadata.PackageNotFoundError:
        return "this version"


# ---------------------------------------------------------------------------
# reading and writing the file
# ---------------------------------------------------------------------------


def _keep_price_figures(document: dict[str, Any], text: str) -> None:
    """Give the price's figures in `document`, the parsed `text`, their spelling in the file, so
    that the command that writes the file (`equivalent_init_command`) writes the same bytes."""
    model = document.get("model")
    price = model.get("price") if isinstance(model, dict) else None
    if not isinstance(price, dict):
        return
    spelled = tomllib.loads(text, parse_float=str)["model"]["price"]
    for field in ("input", "cached_input", "output"):
        if _number(price.get(field)):
            price[field] = _figure(str(spelled[field]))


def loads_config(text: str, *, source: str = "tasks.toml") -> ProjectConfig:
    """The config a `tasks.toml`'s text holds, or a `ConfigError` in one line."""
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        said = str(error)
        at = re.search(r" \(at line (\d+), column \d+\)$", said)
        line = int(at.group(1)) if at else max(len(text.splitlines()), 1)
        problem = re.sub(r" \(at [^()]*\)$", "", said)
        raise ConfigError(f"{source} line {line}: this is not TOML: {problem}", line=line) from None
    _keep_price_figures(document, text)
    return _Reader(document, name=_name_in_file, source=source, lines=_key_lines(text)).config()


def load_config(path: str | os.PathLike[str]) -> ProjectConfig:
    """The config the file at `path` holds."""
    source = os.fspath(path)
    with open(source, "rb") as file:
        raw = file.read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ConfigError(f"{source}: this is not a text file in UTF-8") from None
    return loads_config(text, source=source)


def _toml_text(value: str) -> str:
    """A TOML basic string."""
    out = ['"']
    for char in value:
        if char in ('"', "\\"):
            out.append("\\" + char)
        elif char < " " or char == "\x7f":
            out.append(f"\\u{ord(char):04x}")
        else:
            out.append(char)
    out.append('"')
    return "".join(out)


def _toml(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return _toml_text(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml(item) for item in value) + "]"
    return repr(value)


def _dollars(value: float) -> str:
    """Dollars to the cent where that is exact (`1.00`), and in full otherwise."""
    cents = f"{value:.2f}"
    return cents if float(cents) == value else repr(value)


def _line(setting: str, comment: str = "") -> str:
    return f"{setting:<35} # {comment}" if comment else setting


def dump_config(config: ProjectConfig) -> str:
    """The `tasks.toml` that holds `config`: the same bytes in every process."""
    model, measure, tasks = config.model, config.measure, config.tasks
    decoding, limits, output = config.decoding, config.limits, config.output
    own = config.own
    custom = measure.preset == "custom"
    hint = "" if custom else "# "
    custom_values = (
        (measure.knob, measure.levels, measure.controls, measure.strictness)
        if custom
        else ("depth", _FIRST_LOOK_LEVELS, False, "strict")
    )
    knob, chosen, controls, strictness = custom_values
    # `card` is the published cards' design, which is never run on your tools
    presets = _PRESETS if own is None else tuple(name for name in _OWN_PRESETS if name != "card")
    knob_words = (
        _listed(_OWN_KNOBS, "or") if own is not None
        else "depth | distractor | timeouts | ratelimits | baddata (experimental)"
    )
    label = DEFAULT_GENERATOR_VERSION if own is None else _OWN_GENERATOR_VERSION

    out = [
        "# Poisson Tasks: what to run, against which model, and when to stop.",
        "# Edit it freely.  It never holds a key, only the name of the variable that does.",
        f"version = {config.version}",
        "",
        "[model]",
        _line(f"provider = {_toml(model.provider)}", " | ".join(PRESET_NAMES)),
        _line(f"name = {_toml(model.name)}", "the model id the endpoint expects"),
        f"base_url = {_toml(model.base_url)}",
        _line(
            f"api_key_env = {_toml(model.api_key_env)}",
            'the NAME of the variable that holds the key; "" for none.',
        ),
        _line(
            "", "Its name must contain API_KEY, which keeps the key from the program under test."
        ),
        _line(
            ("" if model.allow_plain_http_key else "# ")
            + f"allow_plain_http_key = {_toml(model.allow_plain_http_key)}",
            "send the key over plain http to another machine",
        ),
        "",
    ]
    if model.price is not None:
        out += [
            _line("[model.price]", "dollars per million tokens, from your provider's price page"),
            f"input = {_as_written(model.price.input)}",
            f"cached_input = {_as_written(model.price.cached_input)}",
            f"output = {_as_written(model.price.output)}",
            _line(f"read_on = {_toml(model.price.read_on)}", "when you read them"),
            "",
        ]
    else:
        out += [
            "# No price is set, so the run is capped in tokens.  To cap it in dollars, add the",
            "# model's price, in dollars per million tokens, and spend_usd under [limits]:",
            "# [model.price]",
            "# input = 0.05",
            "# cached_input = 0.005",
            "# output = 0.40",
            '# read_on = "2026-09-25"',
            "",
        ]
    out += [
        "[measure]",
        _line(f"preset = {_toml(measure.preset)}", " | ".join(presets)),
    ]
    if not custom:
        out.append('# With preset = "custom":')
    if measure.dials is None:
        out.append(_line(f"{hint}knob = {_toml(knob)}", knob_words))
        if chosen is None:
            out.append(_line("# levels = [1, 2]", "every level your tools reach, when unset"))
        else:
            out.append(f"{hint}levels = {_toml(chosen)}")
        if own is None:
            out.append(f"{hint}controls = {_toml(controls)}")
    out += [
        _line(f"{hint}strictness = {_toml(strictness)}", " | ".join(_STRICTNESSES)),
        "",
    ]
    if measure.dials is not None:
        out += [
            _line("[measure.dials]", "each dial with its levels, in the order they run"),
            *(f"{dial} = {_toml(its_levels)}" for dial, its_levels in measure.dials),
            "",
        ]
    out.append("[tasks]")
    if tasks.split != "eval":
        out.append(
            _line(
                f"split = {_toml(tasks.split)}",
                "tasks to train on; test tasks come from a file without this line",
            )
        )
    if tasks.seeds is None:
        out += [
            _line(
                f"per_level = {_toml(tasks.per_level)}",
                f"1 to {_CARD_TASKS}, from the published cards' seed list; or:",
            ),
            "# seeds = [404, 55, 2121]",
        ]
    else:
        out += [
            _line(
                f"seeds = {_toml(tasks.seeds)}",
                "one task per seed, at each level; or:",
            ),
            "# per_level = 10",
        ]
    out.append(f"attempts = {_toml(tasks.attempts)}")
    if tasks.generator_version is None:
        out.append(
            _line(
                f"# generator_version = {_toml(label)}",
                "leave unset: another version moves every task id",
            )
        )
    else:
        out.append(f"generator_version = {_toml(tasks.generator_version)}")
    out += [
        "",
        _line("[decoding]", f'sent with every model call; "{_NOT_SENT}" leaves a field out'),
        f"temperature = {_toml(decoding.temperature)}",
        f"top_p = {_toml(decoding.top_p)}",
        f"reasoning_effort = {_toml(decoding.reasoning_effort)}",
        f"max_tokens = {_toml(decoding.max_tokens)}",
        "",
        "[limits]",
    ]
    if limits.spend_usd is not None:
        out.append(
            _line(
                f"spend_usd = {_dollars(limits.spend_usd)}",
                "the run stops once it has spent this",
            )
        )
    if limits.tokens is not None:
        out.append(_line(f"tokens = {limits.tokens:_}", "the run stops once it has used this many"))
    else:
        out.append(f"# tokens = {_DEFAULT_TOKEN_CAP:_}")
    out += [
        _line(f"max_model_calls = {_toml(limits.max_model_calls)}", "per episode"),
        f"concurrency = {_toml(limits.concurrency)}",
        "",
        "[output]",
        _line(f"runs = {_toml(output.runs)}", "run folders go here, beside this file"),
        f"tasks = {_toml(output.tasks)}",
    ]
    if own is not None:
        out += [
            "",
            _line("[own]", "your tools: the tasks are made on them, with simulated responses"),
            _line(
                f"file = {_toml(own.file)}",
                "an OpenAI tools file, an MCP tool list, or an OpenAPI document",
            ),
            _line(f"format = {_toml(own.format)}", " | ".join(_OWN_FORMATS)),
            _line(
                f"name = {_toml(own.name)}" if own.name is not None else '# name = "my-tools"',
                "shown on the card"
                + ("" if own.name is not None else "; the file's stem when unset"),
            ),
            _line(f"read = {_toml(own.read)}", "effects Tasks could not read from the file"),
            f"write = {_toml(own.write)}",
            "",
        ]
        if own.intents:
            out.append(
                _line("[own.intents]", "one line per tool: what a request says instead of its name")
            )
            out += [f"{_toml_text(tool)} = {_toml(text)}" for tool, text in own.intents]
        else:
            out += [
                "# One line per tool, what a request says instead of the tool's name:",
                "# [own.intents]",
                '# refund_order = "refund a customer\'s order"',
            ]
        if own.flows:
            for source, field, sink, param in own.flows:
                out += [
                    "",
                    _line("[[own.flow]]", "a value from one tool's output into another's input"),
                    f"from = {_toml(source)}",
                    f"field = {_toml(field)}",
                    f"to = {_toml(sink)}",
                    f"param = {_toml(param)}",
                ]
        else:
            out += [
                "",
                "# Depth and shape need flows, a value from one tool's output into another's",
                "# input:",
                "# [[own.flow]]",
                '# from = "search_orders"',
                '# field = "orders[].order_id"',
                '# to = "refund_order"',
                '# param = "order_id"',
            ]
    return "\n".join(line.rstrip() for line in out) + "\n"


# ---------------------------------------------------------------------------
# init's flags
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class InitFlag:
    """One of init's flags that sets a key of the file: the flag, the key (or the table it sets
    whole), the kind of value it takes, and its default (`None` where the default depends on the
    provider, on another flag, or on the run's estimate)."""

    flag: str
    key: str
    type: str
    default: Any


INIT_FLAGS: tuple[InitFlag, ...] = (
    InitFlag("--provider", "model.provider", "choice", "openai"),
    InitFlag("--model", "model.name", "text", None),
    InitFlag("--base-url", "model.base_url", "text", None),
    InitFlag("--api-key-env", "model.api_key_env", "text", None),
    InitFlag("--allow-plain-http-key", "model.allow_plain_http_key", "switch", False),
    InitFlag("--price", "model.price", "prices", None),
    InitFlag("--price-read-on", "model.price.read_on", "date", None),
    InitFlag("--no-price", "model.price", "switch", False),
    InitFlag("--recipe", "measure.preset", "choice", "first-look"),
    InitFlag("--measure", "measure.preset", "choice", "first-look"),
    InitFlag("--knob", "measure.knob", "choice", "depth"),
    InitFlag("--levels", "measure.levels", "integers", None),
    InitFlag("--dial", "measure.dials", "dials", None),
    InitFlag("--controls", "measure.controls", "switch", False),
    InitFlag("--no-controls", "measure.controls", "switch", False),
    InitFlag("--strictness", "measure.strictness", "choice", "strict"),
    InitFlag("--tasks-per-level", "tasks.per_level", "integer", 10),
    InitFlag("--seeds", "tasks.seeds", "seeds", None),
    InitFlag("--split", "tasks.split", "choice", "eval"),
    InitFlag("--attempts", "tasks.attempts", "integer", 1),
    InitFlag("--generator-version", "tasks.generator_version", "text", None),
    InitFlag("--temperature", "decoding.temperature", "number", _CARD_DECODING["temperature"]),
    InitFlag("--top-p", "decoding.top_p", "number", _CARD_DECODING["top_p"]),
    InitFlag(
        "--reasoning-effort",
        "decoding.reasoning_effort",
        "text",
        _CARD_DECODING["reasoning_effort"],
    ),
    InitFlag("--max-tokens", "decoding.max_tokens", "integer", _CARD_DECODING["max_tokens"]),
    InitFlag("--spend-cap", "limits.spend_usd", "number", None),
    InitFlag("--token-cap", "limits.tokens", "integer", None),
    InitFlag("--max-model-calls", "limits.max_model_calls", "integer", 32),
    InitFlag("--concurrency", "limits.concurrency", "integer", 8),
    InitFlag("--runs-dir", "output.runs", "text", "runs"),
    InitFlag("--tasks-dir", "output.tasks", "text", "tasks"),
)

OWN_INIT_FLAGS: tuple[InitFlag, ...] = (
    InitFlag("--own-file", "own.file", "text", None),
    InitFlag("--own-format", "own.format", "choice", "auto"),
    InitFlag("--own-name", "own.name", "text", None),
    InitFlag("--own-read", "own.read", "names", None),
    InitFlag("--own-write", "own.write", "names", None),
    InitFlag("--own-intent", "own.intents", "pairs", None),
    InitFlag("--own-flow", "own.flow", "flows", None),
)
"""The own-tools flags, a table of their own beside `INIT_FLAGS`:
`--own-read`, `--own-write`, `--own-intent TOOL=TEXT` and `--own-flow
FROM.FIELD:TO.PARAM` repeat, each occurrence one entry.  `--mcp-command CMD` is `init`'s own: it
lists the server's tools into `tools.mcp.json` and sets `--own-file` to that."""

_FLAGS = {flag.flag: flag for flag in INIT_FLAGS}
_OWN_FLAGS = {flag.flag: flag for flag in OWN_INIT_FLAGS}
_REPEATED = ("names", "pairs", "flows", "dials")
# Init's flags that set no key of the file; they are init's own to act on.
_FLAGS_OF_INIT_ALONE = ("--yes", "--fetch", "--no-fetch", "--check-key", "--no-check-key")
_SWITCHED_OFF = ("--no-controls",)
INIT_FLAG_ALIASES: Mapping[str, str] = types.MappingProxyType({"--measure": "--recipe"})
"""A flag kept under an older name for one release, by the name it stands for: the older name
sets what the newer one does, and given both, the last one given counts, as with any flag given
twice.  Read-only: the one table the reader and `init`'s help read."""


def _name_as_flag(key: str) -> str:
    """The flag that sets `key`, or the table around it."""
    while key:
        for flag in (*INIT_FLAGS, *OWN_INIT_FLAGS):
            if flag.key == key:
                return flag.flag
        key = key.rpartition(".")[0]
    return "the cap"


def seeds_as_text(seeds: Sequence[int]) -> str:
    """Seeds as `--seeds` takes them, in their own order: three or more in a row as a range."""
    runs: list[list[int]] = []
    for seed in seeds:
        if runs and seed == runs[-1][-1] + 1:
            runs[-1].append(seed)
        else:
            runs.append([seed])
    return ",".join(
        f"{run[0]}-{run[-1]}" if len(run) > 2 else ",".join(str(seed) for seed in run)
        for run in runs
    )


def _flag_value(flag: InitFlag, text: str) -> Any:
    """A flag's text as the value the file would hold.  Text that is not of the flag's kind is
    left as text, and the reader refuses it under the flag's key.  A list of seeds is left as text
    too: the reader takes its ranges apart, and says what is wrong with one."""
    if flag.type == "integer" and re.fullmatch(r"[+-]?[0-9]+", text):
        return int(text)
    if flag.type == "number":
        try:
            return float(text)
        except ValueError:
            return text
    if flag.type == "integers":
        parts = [part.strip() for part in text.split(",")] if text.strip() else []
        if all(re.fullmatch(r"[+-]?[0-9]+", part) for part in parts):
            return [int(part) for part in parts]
    return text


def _given_flags(argv: Sequence[str]) -> dict[str, Any]:
    """Each flag in `argv` with its value; a flag given twice keeps its last value."""
    given: dict[str, Any] = {}
    words = list(argv)
    index = 0
    while index < len(words):
        word = words[index]
        index += 1
        name, equals, attached = word.partition("=")
        if name in _FLAGS_OF_INIT_ALONE and not equals:
            continue
        flag = _FLAGS.get(INIT_FLAG_ALIASES.get(name, name)) or _OWN_FLAGS.get(name)
        if flag is None:
            known = (*_FLAGS, *_OWN_FLAGS)
            near = _nearest(name, known) if name.startswith("--") else None
            hint = "" if near is None else f"; did you mean {near}?"
            raise ConfigError(f"{word} is not one of init's settings{hint}", suggestion=near)
        if flag.type in _REPEATED:
            if equals:
                text = attached
            elif index < len(words):
                text = words[index]
                index += 1
            else:
                raise ConfigError(f"{name} needs a value", key=flag.key)
            given.setdefault(flag.flag, []).append(text)
            continue
        if flag.type == "switch":
            if equals:
                raise ConfigError(f"{name} takes no value", key=flag.key)
            if name in ("--controls", "--no-controls"):
                given.pop("--controls", None)
                given.pop("--no-controls", None)
            given[name] = name not in _SWITCHED_OFF
            continue
        if equals:
            text = attached
        elif index < len(words):
            text = words[index]
            index += 1
        else:
            raise ConfigError(f"{name} needs a value", key=flag.key)
        given[flag.flag] = text if flag.type == "prices" else _flag_value(flag, text)
    return given


def default_spend_cap(expected_dollars: float | None) -> float:
    """Init's default spend cap, in dollars: the larger of $1.00 and twice the run's estimate,
    rounded up to a whole dollar.  With no estimate it is $1.00."""
    if expected_dollars is None:
        return _DEFAULT_SPEND_FLOOR
    if not _number(expected_dollars) or expected_dollars < 0:
        raise ValueError(f"an estimate is dollars, zero or more; got {expected_dollars!r}")
    return max(_DEFAULT_SPEND_FLOOR, float(math.ceil(2 * expected_dollars)))


def _price_from_flags(
    given: Mapping[str, Any], preset: Preset, model: str, fail: Callable[..., ConfigError]
) -> dict[str, Any] | None:
    figures, read_on = given.get("--price"), given.get("--price-read-on")
    if given.get("--no-price"):
        if figures is not None or read_on is not None:
            raise fail("model.price", "--no-price is given beside a price; give one or the other")
        return None
    if figures is None:
        prefilled = published_price(preset.name, model)
        if prefilled is None:
            if read_on is not None:
                raise fail("model.price", "--price-read-on is given with no --price")
            return None
        price = dataclasses.asdict(prefilled)
    else:
        parts = [part.strip() for part in figures.split(",")]
        try:
            numbers = [_figure(part) for part in parts]
        except ValueError:
            numbers = []
        if len(numbers) != 3:
            raise fail(
                "model.price",
                f"--price is {_show(figures)}; it takes three numbers, the dollars per million "
                "tokens of input, cached input and output, as 0.05,0.005,0.40",
            )
        if read_on is None:
            raise fail(
                "model.price.read_on",
                "--price needs --price-read-on, the date the prices were read, as 2026-09-25",
            )
        price = dict(zip(("input", "cached_input", "output"), numbers, strict=True))
    if read_on is not None:
        price["read_on"] = read_on
    return price


def config_from_init_args(
    argv: Sequence[str], *, expected_dollars: float | None = None
) -> ProjectConfig:
    """The config `init` writes for these flags, with every other setting at its default.

    `expected_dollars` is the run's estimate, which `init` computes and this module cannot (it
    needs the tokenizer); the default spend cap is made from it.  A flag refused is refused under
    the key it sets, exactly as the file would be.
    """
    given = _given_flags(argv)
    reader = _Reader({}, name=_name_as_flag)
    fail = reader.refusal

    provider = reader.choice(
        "model.provider", given.get("--provider", "openai"), PRESET_NAMES, "a provider"
    )
    preset = PRESETS[provider]
    model: dict[str, Any] = {"provider": provider}

    name = given.get("--model", preset.default_model)
    if name is None:
        raise fail(
            "model.name", f"--model is not given, and the {provider} preset has no default model"
        )
    endpoint = preset.endpoint
    if provider == "openai":
        endpoint = os.environ.get("OPENAI_BASE_URL") or endpoint
    base_url = given.get("--base-url", endpoint)
    if base_url is None:
        raise fail(
            "model.base_url",
            f"--base-url is not given, and the {provider} preset has no default endpoint",
        )
    api_key_env = given.get("--api-key-env", preset.api_key_env)
    if api_key_env is None:
        raise fail(
            "model.api_key_env",
            f"--api-key-env is not given, and the {provider} preset has no default: name the "
            'variable that holds the key, or pass --api-key-env "" for no key',
        )
    model.update(name=name, base_url=base_url, api_key_env=api_key_env)
    if given.get("--allow-plain-http-key"):
        model["allow_plain_http_key"] = True
    price = _price_from_flags(given, preset, name, fail)
    if price is not None:
        model["price"] = price

    own = _own_from_flags(given, fail)

    measure: dict[str, Any] = {"preset": given.get("--recipe", "first-look")}
    custom = {
        "knob": given.get("--knob", _MISSING),
        "levels": given.get("--levels", _MISSING),
        "controls": given.get("--controls", given.get("--no-controls", _MISSING)),
        "strictness": given.get("--strictness", _MISSING),
        "dials": _dials_from_flags(given, fail),
    }
    if measure["preset"] == "custom":
        if custom["dials"] is _MISSING:
            if custom["knob"] is _MISSING:
                custom["knob"] = "depth"
            if custom["levels"] is _MISSING and custom["knob"] in _KNOBS and own is None:
                custom["levels"] = list(levels(custom["knob"]))
            if custom["controls"] is _MISSING and own is None:
                custom["controls"] = False
        if custom["strictness"] is _MISSING:
            custom["strictness"] = "strict"
    measure.update({field: value for field, value in custom.items() if value is not _MISSING})

    # A recipe sets the tasks per level and the attempts; the flags still override them.
    tasks: dict[str, Any] = {}
    recipe = RECIPES.get(measure["preset"]) if isinstance(measure["preset"], str) else None
    per_level = _FLAGS["--tasks-per-level"].default if recipe is None else recipe.tasks_per_level
    attempts = _FLAGS["--attempts"].default if recipe is None else recipe.attempts
    if "--seeds" in given:
        tasks["seeds"] = given["--seeds"]
    if "--tasks-per-level" in given:
        tasks["per_level"] = given["--tasks-per-level"]
    elif "seeds" not in tasks:
        tasks["per_level"] = per_level
    tasks["attempts"] = given.get("--attempts", attempts)
    if "--generator-version" in given:
        tasks["generator_version"] = given["--generator-version"]
    if given.get("--split", "eval") != "eval":  # the file never says `split = "eval"`
        tasks["split"] = given["--split"]

    limits: dict[str, Any] = {}
    if "--spend-cap" in given:
        limits["spend_usd"] = given["--spend-cap"]
    elif price is not None:
        limits["spend_usd"] = default_spend_cap(expected_dollars)
    if "--token-cap" in given:
        limits["tokens"] = given["--token-cap"]
    elif price is None:
        limits["tokens"] = _DEFAULT_TOKEN_CAP

    def of(table: str) -> dict[str, Any]:
        prefix = table + "."
        return {
            flag.key.removeprefix(prefix): given.get(flag.flag, flag.default)
            for flag in INIT_FLAGS
            if flag.key.startswith(prefix) and (flag.flag in given or flag.default is not None)
        }

    decoding = of("decoding")
    for flag, field in _UNSENT_BY_DEFAULT.get(provider, ()):
        if flag not in given:
            decoding[field] = _NOT_SENT
    held = _OPENAI_TOOL_CALLS.get(name) if provider == "openai" or _at_openai(base_url) else None
    if held is not None and held.at is not None and "--reasoning-effort" not in given:
        decoding["reasoning_effort"] = held.at
    plain = custom["dials"] is _MISSING and "split" not in tasks
    document = {
        "version": SCHEMA_VERSION if plain else _DIALS_VERSION,
        "model": model,
        "measure": measure,
        "tasks": tasks,
        "decoding": decoding,
        "limits": {**limits, **{k: v for k, v in of("limits").items() if k not in limits}},
        "output": of("output"),
    }
    if own is not None:
        document["own"] = own
    return _Reader(document, name=_name_as_flag).config()


def _dials_from_flags(given: Mapping[str, Any], fail: Callable[..., ConfigError]) -> Any:
    """The `[measure.dials]` table the `--dial DIAL=LEVEL,LEVEL` flags make, one line from each, or
    `_MISSING` when none was given.  The reader then checks it as it checks the file's."""
    if "--dial" not in given:
        return _MISSING
    dials: dict[str, list[int]] = {}
    for text in given["--dial"]:
        dial, _equals, after = (part.strip() for part in text.partition("="))
        chosen = _flag_value(_FLAGS["--levels"], after)
        if not dial or not chosen or not isinstance(chosen, list):
            raise fail(
                "measure.dials",
                f"--dial is {_show(text)}; it takes DIAL=LEVEL,LEVEL, as faults=0,1",
            )
        if dial in dials:
            raise fail(
                "measure.dials",
                f"--dial gives {_show(dial)} more than once; give a dial once, with all its "
                "levels",
            )
        dials[dial] = chosen
    return dials


def _own_from_flags(
    given: Mapping[str, Any], fail: Callable[..., ConfigError]
) -> dict[str, Any] | None:
    """The `[own]` table the own-tools flags make, or `None` when none was given.  An own flag
    without `--own-file` is refused under `own.file`; an intent or a flow of the wrong shape under
    its key.  The reader then checks each value as it checks the file's."""
    if not any(flag in given for flag in _OWN_FLAGS):
        return None
    if "--own-file" not in given:
        raise fail(
            "own.file",
            "--own-file is not given, and the other --own flags need it: the tool file is what "
            "the tasks are made from",
        )
    own: dict[str, Any] = {"file": given["--own-file"]}
    if "--own-format" in given:
        own["format"] = given["--own-format"]
    if "--own-name" in given:
        own["name"] = given["--own-name"]
    if "--own-read" in given:
        own["read"] = list(given["--own-read"])
    if "--own-write" in given:
        own["write"] = list(given["--own-write"])
    if "--own-intent" in given:
        intents: dict[str, Any] = {}
        for text in given["--own-intent"]:
            tool, equals, words = text.partition("=")
            if not equals or not tool.strip():
                raise fail(
                    "own.intents",
                    f"--own-intent is {_show(text)}; it takes TOOL=TEXT, the tool's name and what "
                    "a request says instead of it",
                )
            intents[tool.strip()] = words
        own["intents"] = intents
    if "--own-flow" in given:
        flows: list[dict[str, Any]] = []
        for text in given["--own-flow"]:
            left, colon, right = text.partition(":")
            source, dot_from, field = left.partition(".")
            sink, dot_to, param = right.partition(".")
            if not (colon and dot_from and dot_to and source and field and sink and param):
                raise fail(
                    "own.flow",
                    f"--own-flow is {_show(text)}; it takes FROM.FIELD:TO.PARAM, as "
                    "search_orders.orders[].order_id:refund_order.order_id",
                )
            flows.append({"from": source, "field": field, "to": sink, "param": param})
        own["flow"] = flows
    return own


def equivalent_init_command(config: ProjectConfig, *, prog: str) -> list[str]:
    """The argv of the `init --yes ...` command that writes `config`'s file, byte for byte.

    Every setting is spelled out, the endpoint included, so the command writes the same file
    whatever `OPENAI_BASE_URL` says where it runs, and whatever the run's estimate is there.
    """
    model, measure, tasks = config.model, config.measure, config.tasks
    decoding, limits, output = config.decoding, config.limits, config.output

    def joined(values: Sequence[Any]) -> str:
        return ",".join(str(value) for value in values)

    command = [*shlex.split(prog), "init", "--yes"]
    command += ["--provider", model.provider, "--model", model.name]
    command += ["--base-url", model.base_url, "--api-key-env", model.api_key_env]
    if model.allow_plain_http_key:
        command.append("--allow-plain-http-key")
    if model.price is None:
        command.append("--no-price")
    else:
        price = model.price
        command += [
            "--price",
            joined([_as_written(x) for x in (price.input, price.cached_input, price.output)]),
        ]
        command += ["--price-read-on", price.read_on]
        if limits.spend_usd is None:
            raise ConfigError(
                "no init command writes this file: it gives the model a price and no "
                "spend_usd under [limits], and init always writes a dollar cap beside a price",
                key="limits.spend_usd",
            )
    command += ["--recipe", measure.preset]
    if measure.preset == "custom":
        if measure.dials is not None:
            for dial, chosen in measure.dials:
                command += ["--dial", f"{dial}={joined(chosen)}"]
        else:
            command += ["--knob", str(measure.knob)]
            if measure.levels is not None:
                command += ["--levels", joined(measure.levels)]
            if config.own is None:
                command.append("--controls" if measure.controls else "--no-controls")
        command += ["--strictness", str(measure.strictness)]
    if tasks.split != "eval":
        command += ["--split", tasks.split]
    if tasks.seeds is not None:
        # A version 1 file's command is the one it always was, with every seed written out.
        listed = joined if config.version == SCHEMA_VERSION else seeds_as_text
        command += ["--seeds", listed(tasks.seeds)]
    else:
        command += ["--tasks-per-level", str(tasks.per_level)]
    command += ["--attempts", str(tasks.attempts)]
    if tasks.generator_version is not None:
        command += ["--generator-version", tasks.generator_version]
    command += ["--temperature", repr(decoding.temperature)]
    command += [
        "--top-p",
        decoding.top_p if isinstance(decoding.top_p, str) else repr(decoding.top_p),
    ]
    command += ["--reasoning-effort", decoding.reasoning_effort]
    command += ["--max-tokens", str(decoding.max_tokens)]
    if limits.spend_usd is not None:
        command += ["--spend-cap", repr(limits.spend_usd)]
    if limits.tokens is not None:
        command += ["--token-cap", str(limits.tokens)]
    command += ["--max-model-calls", str(limits.max_model_calls)]
    command += ["--concurrency", str(limits.concurrency)]
    command += ["--runs-dir", output.runs, "--tasks-dir", output.tasks]
    own = config.own
    if own is not None:
        # The listed tools are kept, never the command that listed them: with
        # `--mcp-command` the file is the saved list, and the command says `--own-file`.
        command += ["--own-file", own.file, "--own-format", own.format]
        if own.name is not None:
            command += ["--own-name", own.name]
        for tool in own.read:
            command += ["--own-read", tool]
        for tool in own.write:
            command += ["--own-write", tool]
        for tool, text in own.intents:
            command += ["--own-intent", f"{tool}={text}"]
        for source, field, sink, param in own.flows:
            command += ["--own-flow", f"{source}.{field}:{sink}.{param}"]
    return command


# ---------------------------------------------------------------------------
# the plan
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Plan:
    """What a config runs: the arms in the published cards' own order (a recipe's in its own),
    the seeds in the order they run, the attempts at each task, the model, the decoding and the
    turn cap.  It carries no cap on spending, no concurrency and no folder: none of them changes
    what runs."""

    preset: str
    arms: tuple[ArmSpec, ...]
    seeds: tuple[int, ...]
    attempts: int
    model: ModelConfig
    decoding: Mapping[str, Any]
    max_model_calls: int
    own: Mapping[str, Any] | None = None
    """On a user's own tools: `file` (absolute), `format`, `name`, `read`,
    `write`, `intents` (tool to text, the file's order), `flows` (`from`, `field`, `to`, `param`
    mappings), `file_digest`, `source_format` and `tools` (the usable count); `None` otherwise."""


def _shortened(path: str) -> str:
    """A full path without its `.` and `..`, each `..` read as the system reads it: above a link,
    it is the folder above what the link names.  `os.path.abspath` takes the folder above the link
    itself.  Without a `..` after a link the two are the same."""
    drive, rest = os.path.splitdrive(path)
    done = drive + os.sep
    for part in rest.replace(os.altsep or os.sep, os.sep).split(os.sep):
        if part == os.pardir:
            done = os.path.dirname(os.path.realpath(done) if os.path.islink(done) else done)
        elif part not in ("", os.curdir):
            done = os.path.join(done, part)
    return done


def own_file_path(own: OwnConfig, root: str | os.PathLike[str] | None = None) -> str:
    """Where the tool file is: `[own] file` beside the settings file (`root`, the working folder
    when not given), absolute."""
    base = os.fspath(root) if root is not None else os.curdir
    return _shortened(os.path.join(os.getcwd(), base, own.file))


def names_a_refused_tool(own: OwnConfig, reading: Any) -> tuple[str, str] | None:
    """The setting of `[own]` that names a tool of the file which Tasks refused, and the words for
    it with the reason, or `None`.  Such a tool is in the file and not in the set: a name the file
    gives twice is refused the second time, and names the first tool."""
    in_the_set = {tool.name for tool in reading.toolset.tools}
    refused = {each.name: " ".join(each.reason.splitlines()) for each in reading.refused
               if each.name not in in_the_set}
    for key, named in (
        ("own.read", own.read),
        ("own.write", own.write),
        ("own.intents", [tool for tool, _text in own.intents]),
        ("own.flow", [tool for flow in own.flows for tool in (flow[0], flow[2])]),
    ):
        for tool in named:
            if tool in refused:
                return key, f"names {tool}, a tool Tasks refused: {refused[tool]}"
    return None


def _own_plan(config: ProjectConfig, root: str | os.PathLike[str] | None) -> tuple[Any, Any, Any]:
    """The tool set `[own]` names, read from its file with the declared effects, the declared
    flows and the intents; each refusal under the key of the setting it refuses."""
    assert config.own is not None
    own = config.own
    fail = _Reader({}, name=_name_in_file).refusal
    path = own_file_path(own, root)
    try:
        with open(path, "rb") as file:
            data = file.read()
    except OSError as error:
        raise fail(
            "own.file", f"[own] file: {own.file} cannot be read ({error.strerror})"
        ) from None
    tools = importlib.import_module("poisson_tasks.own")
    name = own.name if own.name is not None else os.path.splitext(os.path.basename(own.file))[0]
    try:
        reading = read_own_tools(data, format=own.format, name=name)
    except tools.OwnToolsError as refused:
        key = "own.format" if refused.kind == "format" else "own.file"
        raise fail(key, f"{_name_in_file(key)}: {own.file}: {refused}") from None
    toolset = reading.toolset
    refused_tool = names_a_refused_tool(own, reading)
    if refused_tool is not None:
        key, words = refused_tool
        raise fail(key, f"{_name_in_file(key)} {words}")
    names = {tool.name: tool for tool in toolset.tools}
    for key, declared in (("own.read", own.read), ("own.write", own.write)):
        for tool in declared:
            if tool not in names:
                raise fail(
                    key,
                    f"{_name_in_file(key)}: {_show(tool)} is not a tool of {own.file}; the names "
                    f"are {_listed(sorted(names))}",
                )
    toolset = tools.apply_effects(toolset, read=own.read, write=own.write)
    for tool, _text in own.intents:
        if tool not in names:
            raise fail(
                "own.intents",
                f"[own.intents]: {_show(tool)} is not a tool of {own.file}; the names are "
                f"{_listed(sorted(names))}",
            )
    generator = importlib.import_module("poisson_tasks.own.generator")
    flows = tuple(generator.Flow(*flow) for flow in own.flows)
    try:
        generator.check_flows(toolset, flows)
    except ValueError as refused:
        raise fail("own.flow", f"[[own.flow]]: {refused}") from None
    return toolset, flows, reading


def _own_arms(config: ProjectConfig, toolset: Any, flows: Any) -> tuple[ArmSpec, ...]:
    """The arms of the recipe, or of the custom knob or dials, on this set:
    a recipe is offered when the set reaches one of its shipped knobs; `card` never; `custom`
    takes any knob the set reaches, at levels it reaches, in the knob's order of levels, and the
    dials of `[measure.dials]` in the file's order."""
    measure = config.measure
    fail = _Reader({}, name=_name_in_file).refusal
    recipes = importlib.import_module("poisson_tasks.own.recipes")
    generator = importlib.import_module("poisson_tasks.own.generator")
    if measure.preset != "custom":
        table = recipes.recipes_for(toolset, flows=flows)
        recipe = table[measure.preset]
        if not recipe.offered:
            if measure.preset == "card":
                why = "it is the published cards' design, on the built-in tasks, and never on yours"
            else:
                shipped = recipes.shipped_knobs(toolset, flows=flows)
                lead = [knob for knob in recipe.knobs if knob in shipped]
                why = (
                    f"it leads with {_listed(recipe.knobs, 'or')}, and this set reaches none of "
                    "those that shipped"
                    if not lead else "none of its arms can be made on this set"
                )
            offered = [name for name, each in table.items() if each.offered]
            hint = (
                f"; the recipes offered on this set are {_listed(offered, 'or')}"
                if offered else "; no recipe is offered on this set"
            )
            raise fail(
                "measure.preset",
                f'[measure] preset: "{measure.preset}" is not offered on your tools: {why}{hint}',
            )
        return tuple(
            arm_from_id(arm, generator_version=_OWN_GENERATOR_VERSION) for arm in recipe.arms
        )
    offered = recipes.offered_knobs(toolset, flows=flows)

    def arms_of(knob: str, wanted: tuple[int, ...] | None, knob_key: str, levels_key: str,
                word: str) -> list[ArmSpec]:
        """One knob's arms at the levels `wanted` (every level reached when `None`), refused
        under the keys that name the knob and its levels."""
        if knob not in offered:
            why = (
                " (depth and shape need a flow, [[own.flow]])"
                if knob in ("depth", "shape") else ""
            )
            raise fail(
                knob_key,
                f'{_name_in_file(knob_key)}: "{knob}" reaches no level on this set{why}; the '
                f"{word} offered here are {_listed(offered, 'or') if offered else 'none'}",
            )
        reached = generator.knob_levels(toolset, knob, flows=flows)
        chosen = reached if wanted is None else wanted
        for level in chosen:
            if level not in reached:
                raise fail(
                    levels_key,
                    f"{_name_in_file(levels_key)}: level {level} is not {_a_level_of(knob)} on "
                    f"this set; the levels it reaches are {_listed(reached)}",
                )
        return [
            ArmSpec(
                knob=knob, level=level, control=None, strictness=measure.strictness or "strict",
                split="eval", generator_version=_OWN_GENERATOR_VERSION,
            )
            for level in reached
            if level in chosen
        ]

    if measure.dials is None:
        return tuple(arms_of(measure.knob or "depth", measure.levels, "measure.knob",
                             "measure.levels", "knobs"))
    return tuple(
        spec
        for dial, wanted in measure.dials
        for spec in arms_of(dial, wanted, f"measure.dials.{dial}", f"measure.dials.{dial}", "dials")
    )


def refuse_left_generator_version(config: ProjectConfig) -> None:
    """Refuse, as a `ConfigError` of one line, a `[tasks] generator_version` that names tasks no
    release at that label made: a built-in label the generator has left, or on your own tools any
    label but this release's.  `resolve_plan` refuses it first; `init` and `doctor` check a
    settings file with it, before they write or pass one."""
    named = config.tasks.generator_version
    if config.own is None and named is not None and named in _GENERATOR_VERSIONS_BEFORE:
        # A label the built-in generator has left names tasks no release at that label made.
        moved = _GENERATOR_VERSIONS_BEFORE[named]
        raise ConfigError(
            f"[tasks] generator_version is {_show(named)}; the built-in "
            f'generator changed in {moved} and is "{DEFAULT_GENERATOR_VERSION}" now, so '
            "leave it unset",
            key="tasks.generator_version",
        )
    if config.own is not None:
        if named in _OWN_GENERATOR_VERSIONS_BEFORE:
            moved = _OWN_GENERATOR_VERSIONS_BEFORE[named]
            raise ConfigError(
                f"[tasks] generator_version is {_show(named)}; the generator "
                f'on your tools changed in {moved} and is "{_OWN_GENERATOR_VERSION}" now, so '
                "leave it unset",
                key="tasks.generator_version",
            )
        if named not in (None, _OWN_GENERATOR_VERSION):
            raise ConfigError(
                f"[tasks] generator_version is {_show(named)}; tasks on your "
                f'tools are made by the generator "{_OWN_GENERATOR_VERSION}", so leave it unset',
                key="tasks.generator_version",
            )


def tool_calls_refused(config: ProjectConfig) -> ConfigError | None:
    """Why OpenAI would refuse every call of a run of `config`, as a `ConfigError` of one line, or
    `None`.  A run's calls carry function tools on Chat Completions, and OpenAI's pages say which
    models take them there at one reasoning effort, or at none; `.key` is the setting to change.
    Only at OpenAI's own address: what another endpoint serves under the same name is its own.
    `init`, `doctor` and `run` ask; a file is still read, and `resolve_plan` still resolves it."""
    name, effort = config.model.name, config.decoding.reasoning_effort
    held = _OPENAI_TOOL_CALLS.get(name)
    if held is None or not _at_openai(config.model.base_url):
        return None
    where = f"({held.page}, read {held.read_on})"
    if held.at is None:
        return ConfigError(
            f"[model] name is {_show(name)}, and OpenAI takes no tool calls from that model on "
            "Chat Completions, the interface every run uses, at any reasoning effort; name "
            f"another model {where}",
            key="model.name",
        )
    if (held.unsent if effort == _NOT_SENT else effort) == held.at:
        return None
    return ConfigError(
        f"[decoding] reasoning_effort is {_show(effort)}, and OpenAI takes tool calls from {name} "
        f"on Chat Completions, the interface every run uses, only at {_show(held.at)}; set it to "
        f"{_show(held.at)} {where}",
        key="decoding.reasoning_effort",
    )


def runs_with_no_reasoning(config: ProjectConfig) -> bool:
    """Whether `config` runs a model at `reasoning_effort = "none"` because OpenAI takes its tool
    calls at no other effort: what `init` says when it writes such a file."""
    held = _OPENAI_TOOL_CALLS.get(config.model.name)
    asked = config.model.provider == "openai" or _at_openai(config.model.base_url)
    return (asked and held is not None and held.at is not None
            and config.decoding.reasoning_effort == held.at)


def cache_writes_billed(model: ModelConfig) -> bool:
    """Whether the provider bills cache writes that a run's dollars leave out: a run prices input,
    cached input and output, and its traces hold no count of cache writes.  Only for a model with a
    price, at OpenAI's own address."""
    return (model.price is not None and model.name in _CACHE_WRITES_BILLED
            and _at_openai(model.base_url))


def own_tools_unmet(
    config: ProjectConfig, *, root: str | os.PathLike[str] | None = None
) -> ConfigError | None:
    """What `[own]` or `[measure]` asks of the tool file that it does not have, as the
    `ConfigError` `resolve_plan` refuses the file with, or `None`: a dial or a level the set does
    not reach, a recipe it is not offered, an intent for a tool it does not hold.  `root` is the
    settings file's folder.  Needs the tokenizer file, as `resolve_plan` does."""
    if config.own is None:
        return None
    try:
        toolset, flows, _reading = _own_plan(config, root)
        _own_arms(config, toolset, flows)
    except ConfigError as refused:
        return refused
    return None


def resolve_plan(config: ProjectConfig, *, root: str | os.PathLike[str] | None = None) -> Plan:
    """The plan `config` asks for.

    The published design is `calibration`'s, which loads the tokenizer file when it is imported;
    so the file is looked for first, and `TokenizerMissing` is raised before anything is imported.
    With `[own]`, the tool file is read from `root` (the settings file's folder; the working
    folder when not given), and the plan's `own` carries what the taskset needs.
    """
    if not _ENCODING_PATH.exists():
        raise TokenizerMissing(
            "the tokenizer file is not in this environment, and tasks cannot be made without "
            "it: fetch it once with `python -m poisson_tasks.fetch_encoding`"
        )
    calibration = importlib.import_module("poisson_tasks.calibration")
    measure, tasks = config.measure, config.tasks
    version = tasks.generator_version or DEFAULT_GENERATOR_VERSION
    card_arms: tuple[ArmSpec, ...] = calibration.arm_specs()
    own: dict[str, Any] | None = None

    refuse_left_generator_version(config)
    if config.own is not None:
        toolset, flows, _reading = _own_plan(config, root)
        arms = _own_arms(config, toolset, flows)
        own = {
            "file": own_file_path(config.own, root),
            "format": config.own.format,
            "name": toolset.name,
            "read": list(config.own.read),
            "write": list(config.own.write),
            "intents": dict(config.own.intents),
            "flows": [dict(zip(_FLOW_KEYS, flow, strict=True)) for flow in config.own.flows],
            "file_digest": toolset.file_digest,
            "source_format": toolset.source_format,
            "tools": len(toolset.tools),
        }
    elif measure.preset == "card":
        arms = card_arms
    elif measure.preset in RECIPES:
        arms = tuple(
            arm_from_id(arm, generator_version=version) for arm in RECIPES[measure.preset].arms
        )
    elif measure.dials is not None:
        # `custom` with a table: the dials in the file's order, each one's levels in its own.
        arms = tuple(
            ArmSpec(knob=dial, level=level, control=None,
                    strictness=measure.strictness or "strict", split="eval",
                    generator_version=version)
            for dial, wanted in measure.dials
            for level in levels(dial)
            if level in wanted
        )
    else:
        # `custom`: the knob's levels in the knob's order, then its control arms where both
        # levels are chosen; for the published cards' knobs that is `arm_specs()`'s order, and
        # the two knobs of 0.3.0 follow it.
        knob = measure.knob or "depth"
        chosen = set(levels(knob) if measure.levels is None else measure.levels)
        plain = [ArmSpec(knob=knob, level=level, control=None, strictness="strict", split="eval",
                         generator_version=DEFAULT_GENERATOR_VERSION)
                 for level in levels(knob) if level in chosen]
        controls = [
            ArmSpec(knob=knob, level=low, control=high, strictness="strict", split="eval",
                    generator_version=DEFAULT_GENERATOR_VERSION)
            for low, high in _CUSTOM_CONTROLS.get(knob, ())
            if bool(measure.controls) and low in chosen and high in chosen
        ]
        arms = tuple(
            arm_from_id(
                arm_id(spec), strictness=measure.strictness or "strict", generator_version=version
            )
            for spec in (*plain, *controls)
        )
    if tasks.split != "eval":
        arms = tuple(dataclasses.replace(spec, split=tasks.split) for spec in arms)

    if tasks.seeds is not None:
        seeds = tasks.seeds
    else:
        published: tuple[int, ...] = calibration.seed_list()
        seeds = published[: tasks.per_level]
    return Plan(
        preset=measure.preset,
        arms=arms,
        seeds=seeds,
        attempts=tasks.attempts,
        model=config.model,
        decoding=types.MappingProxyType(dataclasses.asdict(config.decoding)),
        max_model_calls=config.limits.max_model_calls,
        own=own,
    )


def plan_hash(plan: Plan) -> str:
    """The plan's identity, as lowercase hex: the same in every process.

    It moves with what runs (the arms, the seeds and their order, the attempts, the model's name,
    the endpoint, the decoding and the turn cap) and with nothing else: not the caps, the
    concurrency, the prices or the folders, and not which preset or key variable was named.  On a
    user's own tools it moves with what the tasks are made from too (the tool file's bytes and
    every `[own]` setting), and not with where the project sits: the file's path is left out.
    """
    identity: dict[str, Any] = {
        "plan": 1,
        "arms": [dataclasses.asdict(spec) for spec in plan.arms],
        "seeds": list(plan.seeds),
        "attempts": plan.attempts,
        "model": plan.model.name,
        "base_url": plan.model.base_url,
        "decoding": dict(plan.decoding),
        "max_model_calls": plan.max_model_calls,
    }
    if plan.own is not None:
        identity["own"] = {key: value for key, value in dict(plan.own).items() if key != "file"}
    canonical = json.dumps(identity, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def read_own_tools(data: bytes, *, format: str, name: str) -> Any:
    """`own.read_tools` for a command or a plan: the reading, with a file that has no end to
    read refused as the readers refuse any other (`own.OwnToolsError`, kind `shape`) in one
    line that says where it refers to itself, where the readers would run out of stack.  A file
    that is broken JSON or YAML is refused with the line and the column it breaks at."""
    tools = importlib.import_module("poisson_tasks.own")
    try:
        return tools.read_tools(data, format=format, name=name)
    except RecursionError:
        raise tools.OwnToolsError(_endless(data), "shape") from None
    except tools.OwnToolsError as refused:
        broken = _broken_at(data) if refused.kind == "shape" else None
        if broken is None:
            raise
        raise tools.OwnToolsError(broken, "shape") from None


# What the JSON reader found, by the words its message starts with, in plain ones.
_BROKEN_JSON = (
    ("Expecting ',' delimiter", "a comma is missing before this"),
    ("Expecting ':' delimiter", "a colon is missing before this"),
    ("Expecting property name", "a name in double quotes belongs here"),
    ("Illegal trailing comma", "nothing follows this comma, so it does not belong here"),
    ("Expecting value", "a value belongs here"),
    ("Unterminated string", "the text that starts here has no closing quote"),
    ("Invalid control character", "a line break or a tab stands inside a text, where a closing "
                                  "quote may be missing"),
    ("Invalid \\", "this backslash starts no escape that JSON has"),
    ("Extra data", "the JSON ends before this, and more follows"),
)


def _broken_at(data: bytes) -> str | None:
    """Where a tool file that is neither JSON nor YAML breaks, and what is wrong there; `None` for
    a file that parses, or whose place is not known.  A file that opens as a JSON document does is
    read as JSON, and any other as YAML."""
    readers = importlib.import_module("poisson_tasks.own._readers")
    try:
        readers.parse(data)
        return None
    except ValueError:
        pass
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as wrong:
        # its place is counted from after a byte order mark, in what follows the mark
        line = wrong.object[:wrong.start].count(10) + 1
        return f"line {line} holds a byte that is not UTF-8 text"
    if text.lstrip()[:1] in ("{", "["):
        try:
            json.loads(text)
        except json.JSONDecodeError as wrong:
            what = ("the file ends with something left open" if not text[wrong.pos:].strip() else
                    next((words for start, words in _BROKEN_JSON if wrong.msg.startswith(start)),
                         "it stops being JSON here"))
            return f"not JSON at line {wrong.lineno}, column {wrong.colno}: {what}"
    yaml = importlib.import_module("yaml")
    try:
        yaml.safe_load(text)
    except yaml.MarkedYAMLError as wrong:
        mark = wrong.problem_mark
        if mark is not None:
            tab = text[mark.index:mark.index + 1] == "\t"
            what = ("a tab stands where YAML takes spaces" if tab else
                    "the lines up to here leave something open, or are indented unevenly"
                    if isinstance(wrong, (yaml.scanner.ScannerError, yaml.parser.ParserError))
                    else "it cannot be read here")
            return f"not YAML at line {mark.line + 1}, column {mark.column + 1}: {what}"
    except yaml.YAMLError:
        pass
    return None


def _endless(data: bytes) -> str:
    """Why a tool file has no end to read: the YAML alias that holds itself, or the `$ref`
    that leads back to itself, by its place; failing both, that it nests too deeply."""
    parse = importlib.import_module("poisson_tasks.own._readers").parse
    try:
        document = parse(data)
        held = _holds_itself(document, [], frozenset())
        if held is not None:
            place = "".join("/" + part.replace("~", "~0").replace("/", "~1") for part in held)
            return (f"a cycle: {place or 'the top level'} is a YAML alias inside its own "
                    "anchor, so it holds itself")
        looped = _ref_loop(document)
        if looped is not None:
            return f"a $ref cycle through {looped}"
    except (ValueError, RecursionError):
        pass
    return ("it nests too deeply to read; a $ref or a YAML alias that leads back to itself "
            "does this")


def _holds_itself(value: Any, path: list[str], inside: frozenset[int]) -> list[str] | None:
    """The path of the first mapping or list found inside itself, or `None`."""
    if not isinstance(value, (dict, list)):
        return None
    if id(value) in inside:
        return path
    inside = inside | {id(value)}
    items = value.items() if isinstance(value, dict) else enumerate(value)
    for key, item in items:
        found = _holds_itself(item, [*path, str(key)], inside)
        if found is not None:
            return found
    return None


def _ref_loop(document: Any) -> str | None:
    """The first `$ref` whose chain of `$ref`s comes back to one it has passed, or `None`.
    Only references into the document itself (`#/...`) are followed."""
    refs: list[str] = []
    seen: set[int] = set()
    waiting = [document]
    while waiting:
        value = waiting.pop()
        if not isinstance(value, (dict, list)) or id(value) in seen:
            continue
        seen.add(id(value))
        if isinstance(value, dict):
            ref = value.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/"):
                refs.append(ref)
            waiting.extend(value.values())
        else:
            waiting.extend(value)
    for ref in sorted(refs):
        chain = [ref]
        while True:
            target = _at_pointer(document, chain[-1])
            following = target.get("$ref") if isinstance(target, dict) else None
            if not isinstance(following, str):
                break
            if following in chain:
                return following
            chain.append(following)
    return None


def _at_pointer(document: Any, ref: str) -> Any:
    """What `#/a/b` names in the document, or `None`."""
    value = document
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            return None
    return value


def plan_toolset(plan: Plan) -> Any:
    """The tool set a plan on own tools was made from (`own.OwnToolSet`): the file read again,
    refused (`ValueError`) when its bytes no longer have the digest the plan carries, with the
    declared effects applied.  A plan with no `own` is a `ValueError`."""
    own = plan.own
    if own is None:
        raise ValueError("this plan is on the built-in tasks, not on your tools")
    tools = importlib.import_module("poisson_tasks.own")
    data = plan_tool_bytes(plan)
    reading = read_own_tools(data, format=str(own["format"]), name=str(own["name"]))
    return tools.apply_effects(reading.toolset, read=list(own["read"]), write=list(own["write"]))


def plan_tool_bytes(plan: Plan) -> bytes:
    """The bytes of the tool file a plan on own tools was made from, read again and refused
    (`ValueError`) when they no longer have the digest the plan carries.  A plan with no `own`
    is a `ValueError`."""
    own = plan.own
    if own is None:
        raise ValueError("this plan is on the built-in tasks, not on your tools")
    path = str(own["file"])
    try:
        with open(path, "rb") as file:
            data = file.read()
    except OSError as error:
        raise ValueError(f"the tool file {path} cannot be read ({error.strerror})") from None
    digest = hashlib.sha256(data).hexdigest()
    if digest != str(own["file_digest"]):
        raise ValueError(
            f"the tool file {path} has changed since the plan was made (sha256 {digest[:12]}, "
            f"the plan's {str(own['file_digest'])[:12]}): its tasks changed, so make the plan again"
        )
    return data


def plan_flows(plan: Plan) -> tuple[Any, ...]:
    """The flows a plan on own tools declares, as the own generator's `Flow`s."""
    if plan.own is None:
        return ()
    generator = importlib.import_module("poisson_tasks.own.generator")
    return tuple(
        generator.Flow(str(f["from"]), str(f["field"]), str(f["to"]), str(f["param"]))
        for f in plan.own["flows"]
    )
