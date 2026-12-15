"""The models the version 2 cards are measured on, and the generators they are measured with.

Constants only: the hosted models' table, the open model's name and the two frozen generator
hashes.  The run's drivers (`card_run`, `calibration_run`) import verifiers, which the plain
install does not have, and reading filed cards (`measurement`) runs nothing, so what both need is
here, where no import reaches verifiers.  The drivers keep every name they had.
"""

from __future__ import annotations

import dataclasses as _dc
import types as _types
from collections.abc import Mapping as _Mapping
from typing import Any as _Any

from poisson_tasks import calibration as _cal
from poisson_tasks import config as _config

__all__ = [
    "FROZEN_GENERATOR_HASH",
    "FROZEN_OWN_GENERATOR_HASH",
    "OPEN_MODEL_ID",
    "OPEN_MODEL_REVISION",
    "OPEN_MODEL",
    "ModelRow",
    "MODELS",
    "CARD_DECODING",
    "QWEN_DECODING",
]

FROZEN_GENERATOR_HASH = "98cbd21dc912bed4dbde5398748b832aae4711c2096f0092c296eab77b52eac3"
FROZEN_OWN_GENERATOR_HASH = "f01bcf327965f6c8c5351cc7c985b9e1bf6cf5caacbeb8fbba2cc06215886032"
"""The built-in and the own-tools generators frozen from the merge of generator 4 until the last
paid run of 0.5.0.  Every version 2 card is measured on these two and on no other."""

OPEN_MODEL_ID = "Qwen/Qwen3.8-27B-FP8"
OPEN_MODEL_REVISION = "c3a462cc3d38cf351f3b26cbd763469eeb74ef81"
OPEN_MODEL = f"{OPEN_MODEL_ID}@{OPEN_MODEL_REVISION}"
"""The open model at its pinned revision, as its server names it and its card carries it.  How it
is served is `calibration_run.QWEN3_8_27B`."""

_NOT_SENT = "not sent"
CARD_DECODING: _Mapping[str, _Any] = _types.MappingProxyType(
    {"temperature": 1.0, "top_p": 1.0, "reasoning_effort": "low", "max_tokens": 8192}
)
"""A version 2 card's decoding where the interface takes all of it: 8,192 completion tokens a
call, so that a model that reasons is not cut mid-call."""
_CLAUDE_DECODING: _Mapping[str, _Any] = _types.MappingProxyType(
    {"temperature": 1.0, "top_p": _NOT_SENT, "reasoning_effort": _NOT_SENT, "max_tokens": 8192}
)
"""A Claude model through Anthropic's OpenAI-compatible endpoint: a request that carries both
`temperature` and `top_p` is refused, and the endpoint ignores `reasoning_effort`, so neither is
sent and the model runs at its own default effort."""
QWEN_DECODING: _Mapping[str, _Any] = CARD_DECODING
"""The open model, served by vLLM: the whole decoding, thinking on at its default."""


@_dc.dataclass(frozen=True)
class ModelRow:
    """One hosted model of the run: whether it is a card's model or the bridge, the preset that
    serves it, the endpoint, the decoding, the price its cap is counted in, the cap, what the
    provider calls the interface, the other `model` values the provider's page documents for
    the id, and the prompt length above which the provider's price is another one."""

    role: str
    provider: str
    base_url: str
    decoding: _Mapping[str, _Any]
    price: _config.PriceConfig
    cap: float
    api_surface: str
    aliases: tuple[str, ...] = ()
    prompt_length_threshold: int | None = None


def _endpoint(provider: str) -> str:
    endpoint = _config.PRESETS[provider].endpoint
    assert endpoint is not None
    return endpoint


MODELS: _Mapping[str, ModelRow] = _types.MappingProxyType(
    {
        "gpt-6-luna": ModelRow(
            role="card",
            provider="openai",
            base_url=_endpoint("openai"),
            decoding=CARD_DECODING,
            price=_config.PUBLISHED_PRICES["gpt-6-luna"],
            cap=50.0,
            api_surface="OpenAI chat completions",
        ),
        "claude-haiku-5-5": ModelRow(
            role="card",
            provider="anthropic",
            base_url=_endpoint("anthropic"),
            decoding=_CLAUDE_DECODING,
            price=_config.PUBLISHED_PRICES["claude-haiku-5-5"],
            cap=65.0,
            api_surface="Anthropic OpenAI-compatible endpoint",
            prompt_length_threshold=100_000,
        ),
        "gpt-5-nano-2025-08-07": ModelRow(
            role="bridge",
            provider="openai",
            base_url=_endpoint("openai"),
            decoding=_types.MappingProxyType(dict(_cal.DECODING)),
            price=_config.PUBLISHED_PRICES["gpt-5-nano-2025-08-07"],
            cap=15.0,
            api_surface="OpenAI chat completions",
        ),
    }
)
"""The hosted models, each with its spend cap.  gpt-5-nano's row is the bridge:
its last run before it retires, at the decoding and the price its generator-0 card and the knob
probe were run at, so that its depth arms can be read against that card's with only the
generator between them."""
