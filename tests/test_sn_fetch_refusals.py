"""What `python -m poisson_tasks.fetch_encoding` says when the tokenizer file cannot be fetched or
written.

- **SN4.1**: a proxy that refuses, set in the environment of a process of its own: one line on
  standard error with the address the file was asked from and why, nothing on standard output,
  exit 1, and never the proxy's password;
- **SN4.2**: so for no address found, a refused connection, a certificate, no answer in time, an
  answer that is an error, a connection that is cut, and a proxy setting that is no address;
- **SN4.3**: a folder that cannot be written is named, and nothing is left in it;
- **SN4.4**: a file with other bytes than the tokenizer's is one line too;
- **SN4.5**: `init` and `doctor --fix` give the same few words, after the words they had;
- **SN4.6**: a proxy setting `requests` does not refuse itself, one with no host or with an empty or
  overlong part in it, is said to be unusable like the others, in all three commands;
- **SN4.7**: a certificate file the environment names and that is not there is a fetch that failed,
  not a file that cannot be written;
- **SN4.8**: a connection cut before the server showed a certificate is not said to be one that was
  not accepted;
- **SN4.9**: a tokenizer file in place that cannot be read is fetched again.
"""

from __future__ import annotations

import dataclasses
import hashlib
import os
import socket
import ssl
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import pytest
import requests
import tiktoken.load

from poisson_tasks import fetch_encoding
from tests.fd5_support import World, invoke, patch_everywhere, world

__all__ = ["world"]

URL = "https://example.invalid/encodings/o200k_base.tiktoken"
SECRET = "made-up-secretword"
WHERE = f"error: the tokenizer file could not be fetched from {URL}: "
NO_ADDRESS = "no address was found for that host; is this machine online?"


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    moved = tmp_path / "data" / "o200k_base.tiktoken"
    monkeypatch.setattr(fetch_encoding, "ENCODING_PATH", moved)
    monkeypatch.setattr(fetch_encoding, "encoding_source",
                        lambda: (URL, hashlib.sha256(b"the file").hexdigest()))
    for name in list(os.environ):
        if name.lower().endswith("_proxy"):
            monkeypatch.delenv(name)
    return moved


def _said(capsys: pytest.CaptureFixture[str]) -> str:
    code = fetch_encoding.main(["--force"])
    held = capsys.readouterr()
    assert code == 1 and held.out == "", held
    assert held.err.count("\n") == 1 and held.err.endswith("\n"), held.err
    return held.err.rstrip("\n")


def test_sn4_1_a_proxy_that_refuses_is_one_line_with_the_address_and_no_password() -> None:
    with socket.socket() as held:  # a port nothing listens on
        held.bind(("127.0.0.1", 0))
        port = held.getsockname()[1]
    env = {name: value for name, value in os.environ.items()
           if not name.lower().endswith("_proxy")}
    env["HTTPS_PROXY"] = f"http://someone:{SECRET}@127.0.0.1:{port}"
    done = subprocess.run([sys.executable, "-m", "poisson_tasks.fetch_encoding", "--force"],
                          capture_output=True, text=True, timeout=120, env=env)
    assert (done.returncode, done.stdout) == (1, ""), done
    address, _digest = fetch_encoding.encoding_source()
    assert done.stderr == (f"error: the tokenizer file could not be fetched from {address}: the "
                           "proxy did not let it through (Connection refused)\n"), done.stderr


def _raising(error: BaseException) -> Any:
    def read(url: str) -> bytes:
        raise error
    return read


def _over_tls(cause: Exception) -> requests.exceptions.SSLError:
    failed = requests.exceptions.SSLError("a long text")
    failed.__context__ = cause
    return failed


def _answered(status: int) -> requests.exceptions.HTTPError:
    response = requests.Response()
    response.status_code = status
    return requests.exceptions.HTTPError("a long text", response=response)


@pytest.mark.parametrize(("failed", "words"), [
    (_over_tls(ssl.SSLCertVerificationError(1, "certificate verify failed")),
     "the server's certificate was not accepted"),
    (_over_tls(ssl.SSLEOFError(8, "EOF occurred in violation of protocol")),
     "no secure connection could be made"),
    (requests.exceptions.SSLError("a long text"), "no secure connection could be made"),
    (requests.exceptions.ReadTimeout("a long text"), "no answer in time"),
    (requests.exceptions.ConnectTimeout("a long text"), "no answer in time"),
    (_answered(503), "the server answered 503"),
    (requests.exceptions.ChunkedEncodingError("a long text"), "the connection was cut"),
    (requests.exceptions.InvalidProxyURL(f"http://someone:{SECRET}@["),
     "a proxy set in this environment cannot be used"),
    (requests.exceptions.InvalidSchema("Missing dependencies for SOCKS support."),
     "a proxy set in this environment cannot be used"),
], ids=["certificate", "a-cut-handshake", "tls", "read-timeout", "connect-timeout", "an-error", "cut", "proxy", "socks"])
def test_sn4_2_each_way_a_fetch_fails_is_a_few_words(
    failed: Exception, words: str, target: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(tiktoken.load, "read_file", _raising(failed))
    assert _said(capsys) == WHERE + words
    assert not target.exists()


@pytest.mark.parametrize(("failed", "words"), [
    (socket.gaierror(8, "nodename nor servname provided, or not known"), NO_ADDRESS),
    (ConnectionRefusedError(61, "Connection refused"), "Connection refused"),
], ids=["no-address", "refused"])
def test_sn4_2_what_requests_makes_of_the_network_is_read_to_its_cause(
    failed: OSError, words: str, target: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The errors `requests` itself nests, from a lookup that fails: nothing leaves the machine."""
    def lookup(*args: Any, **kwargs: Any) -> Any:
        raise failed
    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    assert _said(capsys) == WHERE + words


@pytest.mark.parametrize("proxy", [
    f"http://someone:{SECRET}@[::bad", f"notaurl://someone:{SECRET}@h:1",
    f"http://someone:{SECRET}@127.0.0.1:port", f"socks5://someone:{SECRET}@127.0.0.1:9",
    f"http://someone:{SECRET}@127.0.0.1:99999"], ids=["host", "scheme", "port", "socks", "high-port"])
def test_sn4_2_a_proxy_setting_that_is_no_address_is_one_line_without_its_password(
    proxy: str, target: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def lookup(*args: Any, **kwargs: Any) -> Any:
        raise ConnectionRefusedError(61, "Connection refused")
    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    monkeypatch.setenv("HTTPS_PROXY", proxy)
    said = _said(capsys)
    assert said.startswith(WHERE) and "proxy" in said and SECRET not in said, said


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0,
                    reason="root writes in any folder")
def test_sn4_3_a_folder_that_cannot_be_written_is_named(
    target: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(tiktoken.load, "read_file", lambda url: b"the file")
    target.parent.mkdir()
    target.parent.chmod(0o500)
    try:
        assert _said(capsys) == (
            f"error: the tokenizer file cannot be written at {target} (permission denied)")
        assert list(target.parent.iterdir()) == []
    finally:
        target.parent.chmod(0o700)


def test_sn4_4_a_file_with_other_bytes_is_one_line(
    target: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(tiktoken.load, "read_file", lambda url: b"another file")
    said = _said(capsys)
    assert said.startswith("error: ") and "sha256" in said, said
    assert not target.exists()


def _nested() -> Exception:
    """What `requests` raises where a host has no address: three errors, one in another."""
    failed = requests.exceptions.ConnectionError("HTTPSConnectionPool(host='h', port=443): Max "
                                                 "retries exceeded with url: /x (Caused by ...)")
    failed.__context__ = OSError("Failed to resolve")
    failed.__context__.__context__ = socket.gaierror(8, "nodename nor servname provided")
    return failed


def test_sn4_5_init_and_doctor_give_the_same_few_words(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import providers
    from poisson_tasks.cli import _init

    assert _init._fetch_problem(_nested()) == (
        f"the tokenizer file could not be fetched ({NO_ADDRESS})")
    assert _init._fetch_problem(RuntimeError("the sha256 is another")) == (
        "the tokenizer file could not be fetched (the sha256 is another)")

    def fetch() -> Path:
        raise _nested()
    held = dataclasses.replace(providers.environment_report(), tokenizer="missing")
    patch_everywhere(monkeypatch, "poisson_tasks.providers", "environment_report", lambda: held)
    patch_everywhere(monkeypatch, "poisson_tasks.providers", "fetch_tokenizer", fetch)
    ran = invoke(["doctor", "--fix", "--yes", "--offline"], prog="poisson-tasks",
                 monkeypatch=monkeypatch)
    said = " ".join(ran.out.split())
    assert f"missing: the fetch failed: {NO_ADDRESS}" in said, ran
    assert "HTTPSConnectionPool" not in ran.out + ran.err, ran


NOT_AN_ADDRESS = {
    "no-host": f"http://someone:{SECRET}@",
    "an-empty-part": f"http://someone:{SECRET}@a..b:80",
    "too-long-a-part": f"http://someone:{SECRET}@{'a' * 70}.example:80",
}
UNUSABLE = "a proxy set in this environment cannot be used"


@pytest.fixture
def cut_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """No name is looked up, so nothing leaves the machine."""
    def lookup(*args: Any, **kwargs: Any) -> Any:
        raise ConnectionRefusedError(61, "Connection refused")
    monkeypatch.setattr(socket, "getaddrinfo", lookup)


@pytest.mark.parametrize("proxy", NOT_AN_ADDRESS.values(), ids=NOT_AN_ADDRESS)
def test_sn4_6_a_proxy_setting_that_requests_does_not_refuse_is_one_line(
    proxy: str, target: Path, cut_off: None, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("HTTPS_PROXY", proxy)
    assert _said(capsys) == WHERE + UNUSABLE
    assert not target.exists()


@pytest.mark.parametrize("proxy", NOT_AN_ADDRESS.values(), ids=NOT_AN_ADDRESS)
def test_sn4_6_init_and_doctor_say_so_too(
    proxy: str, world: World, target: Path, cut_off: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from poisson_tasks import providers
    from poisson_tasks.cli import _init

    monkeypatch.setenv("HTTPS_PROXY", proxy)
    with pytest.raises((OSError, RuntimeError)) as failed:
        fetch_encoding.fetch(force=True)
    assert _init._fetch_problem(failed.value) == (
        f"the tokenizer file could not be fetched ({UNUSABLE})")

    held = dataclasses.replace(providers.environment_report(), tokenizer="missing")
    patch_everywhere(monkeypatch, "poisson_tasks.providers", "environment_report", lambda: held)
    ran = invoke(["doctor", "--fix", "--yes", "--offline"], prog="poisson-tasks",
                 monkeypatch=monkeypatch)
    assert f"missing: the fetch failed: {UNUSABLE}" in " ".join(ran.out.split()), ran
    assert SECRET not in ran.out + ran.err, ran


def test_sn4_7_a_missing_certificate_file_is_a_failed_fetch(
    target: Path, cut_off: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing = tmp_path / "no-such-bundle.pem"
    monkeypatch.setenv("REQUESTS_CA_BUNDLE", str(missing))
    said = _said(capsys)
    assert said.startswith(WHERE) and str(missing) in said and "written" not in said, said


def test_sn4_8_a_connection_cut_in_the_handshake_names_no_certificate(
    target: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A proxy on this machine opens the way, reads the first message and closes."""
    def cut(listening: socket.socket) -> None:
        there, _ = listening.accept()
        with there:
            there.recv(65536)
            there.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
            there.recv(65536)
            there.shutdown(socket.SHUT_RDWR)

    with socket.socket() as listening:
        listening.bind(("127.0.0.1", 0))
        listening.listen(1)
        threading.Thread(target=cut, args=(listening,), daemon=True).start()
        monkeypatch.setenv("HTTPS_PROXY", f"http://127.0.0.1:{listening.getsockname()[1]}")
        said = _said(capsys)
    assert said.startswith(WHERE) and "certificate" not in said, said


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="root reads any file")
def test_sn4_9_a_file_in_place_that_cannot_be_read_is_fetched_again(
    target: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(tiktoken.load, "read_file", lambda url: b"the file")
    target.parent.mkdir()
    target.write_bytes(b"the file")
    target.chmod(0o200)
    assert fetch_encoding.main([]) == 0, capsys.readouterr()
    assert target.read_bytes() == b"the file"
    assert "fetched from" in capsys.readouterr().out
