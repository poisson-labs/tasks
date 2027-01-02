"""The home folders in the source distribution's files are made up.

A made-up name passes, and so does a path with no name.
"""

from __future__ import annotations

import re
import tarfile
from pathlib import Path

import pytest

from tests.test_pi_license import built_sdist

__all__ = ["built_sdist"]

MADE_UP = {b"Shared", b"someone", b"user", b"you", b".cache"}
"""What may follow the folder that holds the home folders: the names the tests and the docs made
up, macOS's own shared folder, and the cache of a run whose home had no name."""
HOME = re.compile(rb"(?:/|\\{1,2})(?:Users|home)(?:/|\\{1,2})([A-Za-z0-9._-]+)")
TEMPORARY = re.compile(rb"/private/(?:var/folders|tmp)/[A-Za-z0-9]")
"""A Mac's temporary folders, whose paths can name the account too."""


def real_paths(held: bytes) -> list[bytes]:
    homes = [found.group() for found in HOME.finditer(held) if found.group(1) not in MADE_UP]
    return homes + [found.group() for found in TEMPORARY.finditer(held)]


def test_sr_3_no_file_of_the_source_distribution_holds_a_real_home_folder(
    built_sdist: Path
) -> None:
    found, read = {}, 0
    with tarfile.open(built_sdist) as archive:
        for member in archive.getmembers():
            opened = archive.extractfile(member)
            if opened is None:
                continue
            read += 1
            if paths := real_paths(opened.read()):
                found[member.name] = sorted(set(paths))
    assert read > 500, read
    assert found == {}


@pytest.mark.parametrize("parts", [
    ("", "Users", "ada", ".cache"), ("", "home", "ada", "code"), ("", "home", "runner", "work"),
    ("", "private", "tmp", "ada"), ("", "private", "var", "folders", "zz"),
], ids="-".join)
def test_sr_3_a_real_one_is_found_in_any_text(parts: tuple[str, ...]) -> None:
    path = "/".join(parts).encode()
    assert real_paths(b'{"argv": ["' + path + b'/bin/python"]}')


def test_sr_3_a_windows_one_is_found_as_written_and_in_json() -> None:
    for slash in ("\\", "\\\\"):
        assert real_paths(slash.join(("C:", "Users", "ada", "code")).encode())


@pytest.mark.parametrize("name", sorted(MADE_UP), ids=lambda name: name.decode())
def test_sr_3_a_made_up_one_passes(name: bytes) -> None:
    assert real_paths(b'"/home/' + name + b'/runs"') == []
    assert real_paths(b"cd /Users/<user>/runs") == []
