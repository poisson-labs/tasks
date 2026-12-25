"""Where a command's documents say that a task is a training task, and where the docs say so.

A document of training tasks has the key `split`, and one of any other task has no such key, so what
0.5.0 printed stays as it was."""

from __future__ import annotations

import re

import pytest

from tests import ts_support as ts
from tests.fd5_support import World, strict_json, world

__all__ = ["world"]


@pytest.mark.parametrize("tools", ["payments", None], ids=["own tools", "built-in tasks"])
@pytest.mark.parametrize("split", ["train", None], ids=["train", "no split"])
def test_the_document_of_one_task_shown_says_the_train_split(
    split: str | None, tools: str | None, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    ts.settings(world.work, "tasks.toml", {"timeouts": (0, 1)}, seeds=(1, 2), split=split,
                tools=tools)
    ran = ts.run(["generate", "--show", "--json"], monkeypatch)
    assert ran.code == 0, ran
    held = strict_json(ran.out)
    assert ("split" in held, held.get("split")) == (split is not None, split)


def test_commands_md_says_where_split_is() -> None:
    page = (ts.REPO / "docs" / "commands.md").read_text(encoding="utf-8")
    for verb in ("generate", "test"):
        (part,) = re.findall(rf"(?ms)^## {verb}$(.*?)(?=^## )", page)
        assert '`split`, `"train"`' in part, verb
