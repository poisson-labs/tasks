"""The sdist leaves out the local agent files a checkout may hold, and the wheel does not move.

**The cause.**  hatchling decides what goes into an sdist from the project's `.gitignore`; it does
not read `.git/info/exclude`.  A checkout that keeps `CLAUDE.md`, `AGENTS.md` and
`.githooks/commit-msg` as untracked files, left out of git only through `.git/info/exclude`,
builds an sdist that ships all three, empty.

**The change.**  `.gitignore` names the three paths, so hatchling leaves them out.

What each test holds:

- S1: an sdist built with `uv build --offline` from a copy of this checkout's tracked files, with
  the three made in the copy as untracked files (and left out through the copy's
  `.git/info/exclude`, as a working checkout has them), lists none of the three.  The files are
  made in the copy only, never in this checkout;
- S2: the wheel built from that copy has the same files, each with the same bytes, as the wheel
  built from the 0.4.6 release commit; the dist-info folder's version, `METADATA`'s `Version`
  line and `RECORD` (which hashes `METADATA`) are compared with the version taken out.  The
  modules changed on purpose since 0.4.6 (`CHANGED_SINCE_RELEASE`; no module is added,
  `ADDED_SINCE_RELEASE`) and their `RECORD` lines are left out of the comparison, and so
  are `METADATA`'s lines this release changes on purpose (`METADATA_CHANGED`: none, this release
  changes no requirement) and its body, which is the README;
- S3: `.gitignore` names the three paths: `git check-ignore`, with no exclude file and no global
  ignore file, finds each ignored by it.

The builds need `uv` and git.  They use uv's cache alone (`--offline`) and, where hatchling is
not in it, the network.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tarfile
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
RELEASED = "3787d46"
"""The 0.4.6 release commit (tag v0.4.6): the wheel the change must not move.  Fetching a commit
from a remote takes its full name."""
RELEASED_FULL = "3787d46c52d8713d875839ddf6f878c8bddcb375"
AGENT_FILES = ("CLAUDE.md", "AGENTS.md", ".githooks/commit-msg")
CHANGED_SINCE_RELEASE = (
    # one refusal for an MCP server that is gone, whichever exception reports it
    "poisson_tasks/mcp_list.py",
    # the command's document on an unexpected failure under --json
    "poisson_tasks/cli/__init__.py",
    # a Ctrl-C stop's sentence, and the declared price printed as written
    "poisson_tasks/cli/_init.py", "poisson_tasks/cli/_session.py",
    # comments and docstrings only: plain wording, rules named by docs/cli-look.md's numbers
    "poisson_tasks/_open_files.py", "poisson_tasks/arms.py", "poisson_tasks/calibration.py",
    "poisson_tasks/cli/_banner.py", "poisson_tasks/cli/_common.py", "poisson_tasks/cli/_doctor.py",
    "poisson_tasks/cli/_format.py", "poisson_tasks/cli/_generate.py",
    "poisson_tasks/cli/_parser.py", "poisson_tasks/cli/_plain.py", "poisson_tasks/cli/_pretty.py",
    "poisson_tasks/cli/_run.py", "poisson_tasks/config.py", "poisson_tasks/own/card.py",
    "poisson_tasks/own/export.py", "poisson_tasks/own/recipes.py", "poisson_tasks/runs.py",
    "poisson_tasks_own/__init__.py",
    # 0.4.8's fixes: the Prove adapter's replay, the export's note naming the cards' version, the
    # fetch's wording and temporary file, produced_by without verifiers, the Prove example without
    # the tokenizer file, quoted export commands, verify's self-check and tokenizer refusal, and
    # own-tools calls judged in the order made
    "poisson_tasks/adapter.py", "poisson_tasks/cards.py", "poisson_tasks/export.py",
    "poisson_tasks/fetch_encoding.py", "poisson_tasks/prove_example.py",
    "poisson_tasks/provenance.py", "poisson_tasks/task_lines.py", "poisson_tasks/transcripts.py",
    "poisson_tasks/cli/_export.py", "poisson_tasks/cli/_verify.py",
)
"""The wheel's files this release may change on purpose since 0.4.6.  S2 compares every other
file, so a change anywhere else (a hashed generator module above all) fails it."""
ADDED_SINCE_RELEASE = re.compile(r"(?!)")
"""The modules this release adds: none, so any added file fails S2."""
METADATA_CHANGED: tuple[bytes, ...] = ()
"""`METADATA`'s lines this release changes on purpose, beside `Version`: none."""

needs_tools = pytest.mark.skipif(
    shutil.which("uv") is None or shutil.which("git") is None
    or not (REPO / ".git").exists(),
    reason="builds with uv from a git checkout of this repository",
)
pytestmark = needs_tools


def _git(*args: str, cwd: Path) -> str:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    done = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True,
                          check=True)
    return done.stdout


def _copy_tracked(into: Path) -> Path:
    """This checkout's tracked files, as they are in the working tree, copied into `into`, which
    is made a git repository holding them in its index."""
    into.mkdir(parents=True)
    for name in _git("ls-files", "-z", cwd=REPO).split("\0"):
        if not name:
            continue
        source = REPO / name
        if not source.is_file():
            continue
        target = into / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    _git("init", "-q", cwd=into)
    _git("add", "-A", cwd=into)
    return into


def _released_tree(into: Path) -> Path:
    """The 0.4.6 release commit's files, from `git archive`.  A shallow clone (a CI checkout) does
    not hold that commit; it is fetched from the remote first, and where it cannot be, the test is
    skipped."""
    held = subprocess.run(["git", "cat-file", "-e", f"{RELEASED}^{{commit}}"], cwd=REPO,
                          capture_output=True, check=False)
    if held.returncode != 0:
        fetched = subprocess.run(["git", "fetch", "--depth=1", "origin", RELEASED_FULL], cwd=REPO,
                                 capture_output=True, text=True, check=False, timeout=300)
        if fetched.returncode != 0:
            pytest.skip(f"the 0.4.6 release commit {RELEASED} is not in this checkout and "
                        f"cannot be fetched: {fetched.stderr.strip()[-300:]}")
    into.mkdir(parents=True)
    archive = subprocess.run(["git", "archive", RELEASED], cwd=REPO, capture_output=True,
                             check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(into)], input=archive, check=True)
    return into


def _build(tree: Path, out: Path, kind: str) -> Path:
    """`uv build` from uv's cache alone; where hatchling is not in the cache (a fresh runner),
    the same build with the network."""
    command = ["uv", "build", f"--{kind}", "--out-dir", str(out), str(tree)]
    done = subprocess.run([*command[:2], "--offline", *command[2:]],
                          capture_output=True, text=True, check=False, timeout=600)
    if done.returncode != 0:
        shutil.rmtree(out, ignore_errors=True)
        done = subprocess.run(command, capture_output=True, text=True, check=False, timeout=600)
    assert done.returncode == 0, done.stderr[-2000:]
    pattern = "*.tar.gz" if kind == "sdist" else "*.whl"
    built = sorted(out.glob(pattern))
    assert len(built) == 1, built
    return built[0]


@pytest.fixture(scope="module")
def checkout_with_agent_files(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    copy = _copy_tracked(tmp_path_factory.mktemp("sd") / "checkout")
    for name in AGENT_FILES:
        path = copy / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
    exclude = copy / ".git" / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    exclude.write_text("".join(f"{name}\n" for name in AGENT_FILES), encoding="utf-8")
    untracked = _git("status", "--porcelain", "--ignored", "--untracked-files=all", cwd=copy)
    assert all(f"!! {name}" in untracked for name in AGENT_FILES), untracked
    yield copy


def _sdist_names(sdist: Path) -> list[str]:
    with tarfile.open(sdist) as archive:
        return [member.name.split("/", 1)[1] for member in archive.getmembers()
                if "/" in member.name]


def test_sd_s1_the_sdist_lists_none_of_the_agent_files(
    checkout_with_agent_files: Path, tmp_path: Path,
) -> None:
    """Red before the change: the sdist holds all three."""
    sdist = _build(checkout_with_agent_files, tmp_path / "dist", "sdist")
    names = _sdist_names(sdist)
    assert "pyproject.toml" in names and any(n.startswith("src/poisson_tasks/") for n in names)
    shipped = [name for name in AGENT_FILES if name in names]
    assert shipped == [], shipped


# ---------------------------------------------------------------------------
# S2: the wheel does not move
# ---------------------------------------------------------------------------

_VERSIONED = re.compile(r"^(poisson_tasks)-[^/]+(\.dist-info/)")


def _wheel_files(wheel: Path) -> dict[str, bytes]:
    """Every file of `wheel` by name, with the version taken out of the dist-info folder's name,
    of `METADATA`'s `Version` line and of `RECORD`'s lines."""
    files: dict[str, bytes] = {}
    with zipfile.ZipFile(wheel) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = _VERSIONED.sub(r"\1-VERSION\2", info.filename)
            if name in CHANGED_SINCE_RELEASE:
                continue
            data = archive.read(info)
            if name.endswith(".dist-info/METADATA"):
                # the header fields only: the body is the README, which the docs tests hold
                data = data.split(b"\n\n", 1)[0]
                data = re.sub(rb"(?m)^Version: .*$", b"Version: VERSION", data)
                for line in METADATA_CHANGED:
                    data = re.sub(line, b"", data)
            elif name.endswith(".dist-info/RECORD"):
                lines = []
                for line in data.decode("utf-8").splitlines():
                    if line.split(",", 1)[0] in CHANGED_SINCE_RELEASE:
                        continue
                    path = _VERSIONED.sub(r"\1-VERSION\2", line.split(",", 1)[0])
                    lines.append(path if path.endswith(("/METADATA", "/RECORD"))
                                 else _VERSIONED.sub(r"\1-VERSION\2", line))
                data = "\n".join(sorted(lines)).encode("utf-8")
            files[name] = data
    return files


def test_sd_s2_the_wheel_is_the_released_wheel_file_for_file(
    checkout_with_agent_files: Path, tmp_path: Path,
) -> None:
    """Holds before the change and guards it: leaving files out of the sdist moves nothing in
    the wheel."""
    built = _wheel_files(_build(checkout_with_agent_files, tmp_path / "now", "wheel"))
    released = _wheel_files(_build(_released_tree(tmp_path / "released"), tmp_path / "then",
                                   "wheel"))
    added = sorted(set(built) - set(released))
    assert len(added) <= 1 and all(ADDED_SINCE_RELEASE.match(name) for name in added), added
    for name in added:
        del built[name]
        built = {key: (b"\n".join(line for line in value.split(b"\n")
                                   if not line.startswith(name.encode() + b","))
                       if key.endswith(".dist-info/RECORD") else value)
                 for key, value in built.items()}
    assert sorted(built) == sorted(released), sorted(set(built) ^ set(released))
    moved = [name for name in built if built[name] != released[name]]
    assert moved == [], moved


# ---------------------------------------------------------------------------
# S3: .gitignore names the three
# ---------------------------------------------------------------------------


def test_sd_s3_gitignore_names_the_three_paths(tmp_path: Path) -> None:
    """Asked of git in a copy whose only ignore file is this checkout's `.gitignore`.  Red before
    the change: none of the three is named."""
    copy = _copy_tracked(tmp_path / "checkout")
    (copy / ".git" / "info" / "exclude").write_text("", encoding="utf-8")
    for name in AGENT_FILES:
        path = copy / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
    named = {}
    for name in AGENT_FILES:
        done = subprocess.run(
            ["git", "-c", "core.excludesFile=" + os.devnull, "check-ignore", "-v", name],
            cwd=copy, capture_output=True, text=True, check=False,
            env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"},
        )
        named[name] = done.stdout.split(":", 1)[0] if done.returncode == 0 else None
    assert named == {name: ".gitignore" for name in AGENT_FILES}, named
