"""What kind of value each key of a card's files holds, for the one line that names a key damaged by
hand.  It is asked only when a card could not be rebuilt: the rebuild reads the files, and this says
which key it could not read."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

Check = Callable[[Any, str], "str | None"]
"""A value and its key's full name, to the words for what is wrong with it, or `None`."""


def _wrong(value: Any, name: str, kind: str) -> str:
    said = json.dumps(value, ensure_ascii=True)
    said = said if len(said) <= 40 else said[:37] + "..."
    return f"{name} is {said}, and a card has {kind} there"


def _whole(value: Any, name: str) -> str | None:
    right = isinstance(value, int) and not isinstance(value, bool)
    return None if right else _wrong(value, name, "a whole number")


def _number(value: Any, name: str) -> str | None:
    right = isinstance(value, (int, float)) and not isinstance(value, bool)
    return None if right else _wrong(value, name, "a number")


def _text(value: Any, name: str) -> str | None:
    return None if isinstance(value, str) else _wrong(value, name, "text")


def _list(each: Check) -> Check:
    def check(value: Any, name: str) -> str | None:
        if not isinstance(value, list):
            return _wrong(value, name, "a list")
        return next((said for at, one in enumerate(value)
                     if (said := each(one, f"{name}[{at}]")) is not None), None)
    return check


def _table(keys: dict[str, Check] | None = None, *, each: Check | None = None,
           needs: tuple[str, ...] = ()) -> Check:
    def check(value: Any, name: str) -> str | None:
        if not isinstance(value, dict):
            return _wrong(value, name, "a table")
        for key in needs:
            if key not in value:
                return f"{name} has no {key}"
        for key, one in value.items():
            how = (keys or {}).get(key, each)
            if how is not None and (said := how(one, f"{name}.{key}")) is not None:
                return said
        return None
    return check


def _or_none(how: Check) -> Check:
    return lambda value, name: None if value is None else how(value, name)


_RATES = ("input_rate", "cached_input_rate", "output_rate")


def _model(*needs: str) -> Check:
    """A model's entry: the keys it needs, and all three rates or none."""
    def check(value: Any, name: str) -> str | None:
        rates = _RATES if isinstance(value, dict) and any(one in value for one in _RATES) else ()
        return _table({"id": _text, **dict.fromkeys(_RATES, _number)},
                      needs=(*needs, *rates))(value, name)
    return check


_ALWAYS = ("engine_hash", "generator_hash", "vocabulary_hash", "package_version", "models",
           "decoding", "seed_list", "seed_list_hash", "S", "n", "bootstrap_resamples",
           "bootstrap_seed", "delta_star", "instrument_threshold", "serving")
_FIRST_DESIGN = (*_ALWAYS, "verifiers_version", "harness_id", "k_values", "saturation_high",
                 "saturation_low", "rate_read_date", "budget")
_BLOCK: dict[str, Check] = {
    **dict.fromkeys(("engine_hash", "generator_hash", "vocabulary_hash", "package_version",
                     "seed_list_hash", "rate_read_date", "harness_id"), _text),
    **dict.fromkeys(("verifiers_version", "strictness", "split"), _or_none(_text)),
    **dict.fromkeys(("S", "n", "bootstrap_resamples", "bootstrap_seed"), _whole),
    **dict.fromkeys(("max_model_calls", "concurrency"), _or_none(_whole)),
    **dict.fromkeys(("delta_star", "saturation_high", "saturation_low", "instrument_threshold",
                     "no_call_threshold"), _number),
    "models": _list(_model("id")),
    "decoding": _table(),
    "seed_list": _list(_whole),
    "k_values": _list(_whole),
    "budget": _table(),
    "serving": _table(each=_table({"kind": _text})),
    "arms": _or_none(_list(_text)),
    "tools": _or_none(_table({
        **dict.fromkeys(("kind", "name", "source_format", "file_digest", "generator"), _text),
        "tools": _whole, "intents": _list(_text), "flows": _whole,
        "not_compared": _list(_table({"tool": _text, "argument": _text, "why": _text},
                                     needs=("tool", "argument", "why")))})),
    "produced_by": _or_none(_table({"schema": _text, "seed_list_hash": _text})),
}
_TALLIES = _table({"schema": _text}, each=_table(each=_whole))


def damaged(folder: Path) -> str | None:
    """The key of the card's `artifact.json`, or of its `tallies.json`, that does not hold what a
    card's does, in words; `None` when each does."""
    stored = json.loads((folder / "artifact.json").read_text(encoding="utf-8"))
    said = None
    if not isinstance(stored, dict):
        said = "it holds no table"
    elif stored.get("card_version") not in (None, 2) or isinstance(stored.get("card_version"),
                                                                     bool):
        said = _wrong(stored["card_version"], "card_version", "2, or no such key,")
    elif "provenance" not in stored:
        said = "it has no provenance"
    else:
        if stored.get("card_version") == 2:
            read = _table(_BLOCK, needs=_ALWAYS)
        else:
            models = _list(_model("id", "revision", "endpoint_host"))
            read = _table({**_BLOCK, "models": models}, needs=_FIRST_DESIGN)
        said = read(stored["provenance"], "provenance")
        unknown = sorted(set(stored["provenance"]) - set(_BLOCK)) if said is None else []
        if unknown and stored.get("card_version") != 2:
            said = f"provenance has {unknown[0]}, and no card does"
    if said is not None:
        return f"its artifact.json cannot be read: {said}"
    tallies = folder / "tallies.json"
    if tallies.is_file():
        said = _TALLIES(json.loads(tallies.read_text(encoding="utf-8")), "the file")
        if said is not None:
            return f"its tallies.json cannot be read: {said}"
    return None
