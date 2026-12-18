"""The fetched encoding file keeps the mode a plain write gives.

`fetch_encoding` writes a temporary file and moves it into place.  The file it leaves must have
the permissions any file the process writes would have under its umask: under the usual 022, read
by everyone, so that an environment or an image built by one user can be read by another.  A
temporary file made private (mode 0600, as `tempfile.mkstemp` makes one) would carry that mode
into place.  Held for a first fetch and for a fetch that replaces a file, under three umasks.
"""

from __future__ import annotations

import hashlib
import os
import pathlib
import stat
from collections.abc import Iterator

import pytest
import tiktoken.load

from poisson_tasks import fetch_encoding

BLOB = b"o200k_base stand-in bytes\n"
URL = "https://example.invalid/encodings/o200k_base.tiktoken"
SHA = hashlib.sha256(BLOB).hexdigest()


@pytest.fixture
def target(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> pathlib.Path:
    """The encoding path moved into the test's folder, and the download answered locally."""
    moved = tmp_path / "data" / "o200k_base.tiktoken"
    monkeypatch.setattr(fetch_encoding, "ENCODING_PATH", moved)
    monkeypatch.setattr(fetch_encoding, "encoding_source", lambda: (URL, SHA))
    monkeypatch.setattr(tiktoken.load, "read_file", lambda url: BLOB)
    return moved


@pytest.fixture(params=[0o022, 0o002, 0o077], ids=["umask-022", "umask-002", "umask-077"])
def umask(request: pytest.FixtureRequest) -> Iterator[int]:
    mask: int = request.param
    before = os.umask(mask)
    try:
        yield mask
    finally:
        os.umask(before)


def mode(path: pathlib.Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def plain_mode(folder: pathlib.Path) -> int:
    """The mode a plain write gives a new file in `folder` under the current umask."""
    folder.mkdir(parents=True, exist_ok=True)
    plain = folder.parent / "plain-write"
    plain.write_bytes(b"x")
    return mode(plain)


@pytest.mark.parametrize("force", [False, True], ids=["first-fetch", "replacing"])
def test_the_fetched_file_has_the_mode_a_plain_write_gives(
    target: pathlib.Path, umask: int, force: bool
) -> None:
    expected = plain_mode(target.parent)
    if force:
        target.write_bytes(b"an older copy")
        os.chmod(target, 0o600)
    assert fetch_encoding.fetch(force=force) == target
    assert target.read_bytes() == BLOB
    assert mode(target) == expected == 0o666 & ~umask, oct(mode(target))
    assert sorted(path.name for path in target.parent.iterdir()) == [target.name]
