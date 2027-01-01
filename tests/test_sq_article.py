"""A level that a dial does not have is refused with the article the dial's name takes."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests import nc_support as nc
from tests.fd5_support import World, invoke, world
from tests.ty_support import PROG

__all__ = ["world"]


@pytest.mark.parametrize(("words", "said"), [
    (["--knob", "arguments", "--levels", "9"], "level 9 is not an arguments level on this set"),
    (["--knob", "faults", "--levels", "9"], "level 9 is not a faults level on this set"),
    (["--dial", "arguments=9"], "arguments: level 9 is not an arguments level on this set"),
    (["--dial", "faults=9"], "faults: level 9 is not a faults level on this set")])
def test_sq12_the_article_is_the_one_the_name_takes(
    words: list[str], said: str, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    Path("tools.json").write_bytes(nc.PAYDESK.read_bytes())
    ran = invoke(nc.init_argv("--recipe", "custom", *words), prog=PROG, monkeypatch=monkeypatch)
    assert ran.code != 0 and said in " ".join(ran.err.split()), ran
