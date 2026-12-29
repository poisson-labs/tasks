"""The reasons a download fails, in few words: `fetch_encoding`, `init` and `doctor` print them."""

from __future__ import annotations

import socket
import ssl

__all__ = ["Unfetched", "of_requests", "why"]

UNUSABLE_PROXY = "a proxy set in this environment cannot be used"


class Unfetched(OSError):
    """A fetch that failed with an error that is not one of `requests`; its text is the reason."""


def _kinds(failed: BaseException) -> set[str]:
    """The names of the kinds of `requests` error `failed` is; none for any other error.  They are
    read by name: tiktoken fetches with `requests`, which this package does not depend on."""
    return {kind.__name__ for kind in type(failed).__mro__
            if kind.__module__ == "requests.exceptions"}


def of_requests(failed: BaseException) -> bool:
    """Whether the fetch itself failed, and not the writing of the file: both are an `OSError`."""
    return isinstance(failed, Unfetched) or bool(_kinds(failed))


def why(failed: BaseException) -> str:
    """Why a fetch failed, in a few words.  `requests` nests three or four errors and prints them
    all on one line, so the kind of the outer one is read, and the text of the one at the bottom.
    An address from the proxy settings is never in the words: it can hold a password."""
    kinds = _kinds(failed)
    if not kinds:
        if isinstance(failed, (TypeError, ValueError)):
            # `requests` lets these through where a proxy's address has no host, or a part of it
            # that is empty or too long
            return UNUSABLE_PROXY
        return str(failed) or type(failed).__name__
    if kinds & {"InvalidURL", "InvalidSchema"}:
        # the file's own address is a constant, so what cannot be used is a proxy's
        return UNUSABLE_PROXY
    if "Timeout" in kinds:
        return "no answer in time"
    answer = getattr(failed, "response", None)
    if "HTTPError" in kinds and answer is not None:
        return f"the server answered {answer.status_code}"
    causes: list[BaseException] = []
    link: BaseException | None = failed
    while link is not None and link not in causes:
        causes.append(link)
        link = link.__cause__ or link.__context__
    if "SSLError" in kinds:
        if any(isinstance(one, ssl.SSLCertVerificationError) for one in causes):
            return "the server's certificate was not accepted"
        return "no secure connection could be made"
    system = [str(one.strerror or one) for one in causes
              if isinstance(one, OSError) and not _kinds(one)]
    reason = system[-1] if system else ""
    if "ProxyError" in kinds:
        return "the proxy did not let it through" + (f" ({reason})" if reason else "")
    if any(isinstance(one, socket.gaierror) for one in causes):
        return "no address was found for that host; is this machine online?"
    return reason or "the connection was cut"
