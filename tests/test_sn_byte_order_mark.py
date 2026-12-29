"""A tool file that opens with a byte order mark, as some editors on Windows write.

- **SN3.1**: the line of a byte that is not UTF-8 text is the same with the mark and without it;
- **SN3.2**: so is all else a broken file is told, a tab in YAML among it.
"""

from __future__ import annotations

import pytest

from tests.fd5_support import World, invoke, world
from tests.ty_support import PROG

__all__ = ["world"]

MARK = b"\xef\xbb\xbf"
BAD = "holds a byte that is not UTF-8 text"


@pytest.mark.parametrize(("data", "line"), [
    (b"\xe9[]", 1), (b"[\xe9]", 1), (b"[\n\xe9]", 2), (b"[1,\n\n\xe9]", 3), (b"\n\n\n\xe9", 4),
    ('{"a": 1,\n"b": "é"}'.encode("latin-1"), 2),
])
def test_sn3_1_the_line_is_the_same_with_the_mark(
    data: bytes, line: int, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    for held in (data, MARK + data):
        (world.work / "tools.json").write_bytes(held)
        ran = invoke(["init", "--yes", "--no-fetch", "--no-check-key", "--own-file", "tools.json"],
                     prog=PROG, monkeypatch=monkeypatch)
        assert ran.code == 1 and ran.err_lines == [f"error: tools.json: line {line} {BAD}"], ran


@pytest.mark.parametrize("data", [
    b"openapi: 3.0.0\npaths:\n\t/a: 1\n", b"\ta: 1\n", b"a: 1\n b: 2\n", b"a: b: c\n",
    b'{"a": 1,\n"b" 2}', b"[1, 2", b'{"name": "a"}',
])
def test_sn3_2_so_is_everything_else_it_says(data: bytes) -> None:
    from poisson_tasks import config

    assert config._broken_at(MARK + data) == config._broken_at(data)
