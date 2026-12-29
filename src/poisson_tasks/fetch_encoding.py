"""Fetch the o200k_base encoding file into the package, using tiktoken itself.

The reference tokenizer reads one local file, `data/o200k_base.tiktoken`, and never
reaches the network (see `tokenizer.py`).  That file is **not** in this repository and
is not shipped in the distribution: the terms under which the encoding file may be
redistributed could not be established, so it is fetched once, here, instead of being
copied in.  What it is and where it comes from is set out in NOTICE.

Run it after installing the package::

    python -m poisson_tasks.fetch_encoding

Nothing is hard-coded but the encoding's name.  The URL and the expected sha256 are
read out of the installed tiktoken, so the file this writes is the file that version of
tiktoken would have fetched for itself, and a tiktoken upgrade that moved either one
would be followed here rather than silently disagreed with.

The download goes through `tiktoken.load.read_file`, which fetches and returns the
bytes and writes nothing: `read_file_cached` is the one that leaves a copy under
`$TIKTOKEN_CACHE_DIR`, and the tokenizer's offline guarantee (T2) is that no such copy
appears.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import secrets
import socket
import sys
from typing import NoReturn

import tiktoken.load

__all__ = ["ENCODING_NAME", "ENCODING_PATH", "encoding_source", "fetch", "main"]

ENCODING_NAME = "o200k_base"
ENCODING_PATH = pathlib.Path(__file__).resolve().parent / "data" / f"{ENCODING_NAME}.tiktoken"


def encoding_source() -> tuple[str, str]:
    """The URL and expected sha256 the installed tiktoken holds for `ENCODING_NAME`.

    tiktoken states both inside the encoding's constructor, as the two arguments it
    passes to `load_tiktoken_bpe`, and exposes them nowhere else.  So the constructor is
    called with that loader stood aside: it records the pair and returns an empty rank
    table, and the constructor's own return value is discarded.  Calling it is what
    keeps this honest -- a constructor that changed its URL, its hash or its loader
    would be followed or would fail here, rather than leaving a stale copy behind.
    """
    import tiktoken_ext.openai_public as public

    recorded: dict[str, str] = {}

    def record(blobpath: str, expected_hash: str | None = None) -> dict[bytes, int]:
        recorded["blobpath"] = blobpath
        recorded["expected_hash"] = expected_hash or ""
        return {}

    constructor = getattr(public, ENCODING_NAME)
    original = public.load_tiktoken_bpe
    public.load_tiktoken_bpe = record
    try:
        constructor()
    finally:
        public.load_tiktoken_bpe = original

    if not recorded.get("blobpath") or not recorded.get("expected_hash"):
        raise RuntimeError(
            f"tiktoken {_tiktoken_version()} does not build {ENCODING_NAME} from a hashed "
            f"file; this module cannot fetch it. Recorded: {recorded!r}"
        )
    return recorded["blobpath"], recorded["expected_hash"]


def _tiktoken_version() -> str:
    import importlib.metadata

    try:
        return importlib.metadata.version("tiktoken")
    except importlib.metadata.PackageNotFoundError:  # pragma: no cover - not installed
        return "(unknown version)"


def fetch(*, force: bool = False) -> pathlib.Path:
    """Put the encoding file in place and return its path.

    Idempotent: a file already there and already matching the expected hash is left
    alone and nothing is fetched, unless `force`.  The write is atomic, so an
    interrupted fetch leaves no half file for the tokenizer to read, and each fetch
    writes a temporary file of its own, so two fetches at once both succeed and leave
    nothing but the file behind.
    """
    path, _fetched = _fetch(force=force)
    return path


def _fetch(*, force: bool) -> tuple[pathlib.Path, bool]:
    """`fetch`, and whether it fetched: False only when the file in place was kept."""
    blobpath, expected = encoding_source()

    if not force and ENCODING_PATH.exists():
        if hashlib.sha256(ENCODING_PATH.read_bytes()).hexdigest() == expected:
            return ENCODING_PATH, False

    blob: bytes = tiktoken.load.read_file(blobpath)
    digest = hashlib.sha256(blob).hexdigest()
    if digest != expected:
        raise RuntimeError(
            f"{blobpath} is not the file tiktoken {_tiktoken_version()} expects: "
            f"sha256 {digest}, expected {expected}"
        )

    ENCODING_PATH.parent.mkdir(parents=True, exist_ok=True)
    # A name of this fetch's own, beside the file and named after it, so that a folder the user
    # cannot write is reported naming the file.  Opened as a plain write opens a file, so the
    # file ends with the mode the process's umask gives, readable by others under the usual one.
    tmp = ENCODING_PATH.with_name(f"{ENCODING_PATH.name}.{secrets.token_hex(8)}.part")
    try:
        tmp.write_bytes(blob)
        os.replace(tmp, ENCODING_PATH)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return ENCODING_PATH, True


def _why(failed: BaseException) -> str:
    """Why a fetch failed, in a few words.  `requests` nests three or four errors and prints them
    all on one line, so the kind of the outer one is read, and the text of the one at the bottom.
    An address from the proxy settings is never in the words: it can hold a password."""
    import requests.exceptions as kinds

    if not isinstance(failed, kinds.RequestException):
        return str(failed) or type(failed).__name__
    if isinstance(failed, kinds.InvalidURL | kinds.InvalidSchema):
        # the file's own address is a constant, so what cannot be used is a proxy's
        return "a proxy set in this environment cannot be used"
    if isinstance(failed, kinds.SSLError):
        return "the server's certificate was not accepted"
    if isinstance(failed, kinds.Timeout):
        return "no answer in time"
    if isinstance(failed, kinds.HTTPError) and failed.response is not None:
        return f"the server answered {failed.response.status_code}"
    causes: list[BaseException] = []
    link: BaseException | None = failed
    while link is not None and link not in causes:
        causes.append(link)
        link = link.__cause__ or link.__context__
    system = [str(one.strerror or one) for one in causes
              if isinstance(one, OSError) and not isinstance(one, kinds.RequestException)]
    reason = system[-1] if system else ""
    if isinstance(failed, kinds.ProxyError):
        return "the proxy did not let it through" + (f" ({reason})" if reason else "")
    if any(isinstance(one, socket.gaierror) for one in causes):
        return "no address was found for that host; is this machine online?"
    return reason or "the connection was cut"


class _Parser(argparse.ArgumentParser):
    """A command-line mistake is one line on stderr, and exit 2."""

    def error(self, message: str) -> NoReturn:
        self.exit(2, f"error: {message}\n")


# Laid out by hand, so the path in the epilog is never broken across lines.
_DESCRIPTION = """\
Fetch the o200k_base encoding file into the package, using tiktoken itself.

The reference tokenizer reads this one local file and never reaches the network. The
file is not shipped with the package, so run this once after installing it. A file
already in place with the sha256 the installed tiktoken expects is left alone, and
nothing is fetched."""


def _refused(sentence: str) -> int:
    """A fetch that did not happen is one line on stderr, and exit 1."""
    print(f"error: {sentence}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    import requests.exceptions

    # Run by its path, the module has no `__spec__`; the command it stands for is the same.
    module = __spec__.name if __spec__ is not None else "poisson_tasks.fetch_encoding"
    parser = _Parser(
        prog=f"python -m {module}", description=_DESCRIPTION,
        epilog=f"The file is written to:\n  {ENCODING_PATH}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--force", action="store_true",
        help="fetch the file again even if a copy with the expected sha256 is already in place",
    )
    force: bool = parser.parse_args(sys.argv[1:] if argv is None else argv).force

    try:
        blobpath, expected = encoding_source()
    except RuntimeError as failed:
        return _refused(str(failed))
    try:
        path, fetched = _fetch(force=force)
    except requests.exceptions.RequestException as failed:
        return _refused(f"the tokenizer file could not be fetched from {blobpath}: {_why(failed)}")
    except OSError as failed:
        return _refused(f"the tokenizer file cannot be written at {ENCODING_PATH} "
                        f"({(failed.strerror or type(failed).__name__).lower()})")
    except RuntimeError as failed:
        return _refused(str(failed))
    verb = f"fetched from {blobpath}" if fetched else "already present"
    print(f"{ENCODING_NAME}: {verb}\n  path   {path}\n  sha256 {expected}")
    return 0


if __name__ == "__main__":  # pragma: no cover - the entry point
    raise SystemExit(main())
