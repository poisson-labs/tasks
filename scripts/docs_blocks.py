"""The docs' marked blocks, run from an installed wheel, page by page, each output block compared.

    python scripts/docs_blocks.py --venv VENV [--install plain|verifiers] [--tokenizer FILE]
                                  [--out FILE] [PAGE ...]

VENV is a venv that holds the wheel built from the commit, with its dependencies; the PAGEs are
Markdown files, by default every page of the README, `docs/` and the READMEs of `sets/` that has a
`docs-check: run` block. Each page runs in a fresh folder with a fresh HOME, its blocks in file
order, the markers read as CONTRIBUTING.md gives them. The README of a ready-made set
(`sets/<name>/README.md`) runs in a copy of the set's folder, since its commands read the files
beside it. `docs/training.md` and `docs/prove.md` run with the payments set's files in their folder
that their first blocks download. A `run` block runs under bash (a `python` block under VENV's
python) and must exit 0, or the `exit=N` its marker names; a `tty` block runs on a pseudo-terminal,
typing the marker's answers; a `fixture` block runs against the repository's fixture model
(`tests/fixtures/model_server.py`), with a made-up key. An `output` block is
compared line by line with what the block before it printed to standard output, trailing spaces
ignored and a `…` matching any run of characters. The blocks marked `skip` are listed, not run.

Run it with a Python that can import this checkout's tests (the checkout's dev venv): it reads
the blocks with `tests/test_fd6_docs.py`'s own parser, the one the marker test uses. The
tokenizer file is copied into VENV's `poisson_tasks/data/` when it is not there yet, as
`docs/python.md`'s first block says the check does (by default this checkout's copy, which
`python -m poisson_tasks.fetch_encoding` puts in place). `uv` must be on the PATH, for the export
page's `uv run vf-run`, and that block needs PyPI.

`--install` names what VENV holds. With `verifiers` (the default) every block runs. With `plain`,
an install without the `verifiers` extra, a block that needs the extra is listed and not run, with
the output block after it: one that runs a model (`run`, `export`, `card` on a run, `uv run
vf-run`), imports the export or the taskset, or runs `doctor` where the output it shows has the
extra's `harness ... ok` line. Every other block runs, so the plain install is checked on each
page.

A block that runs the packaged Prove example (`python -m poisson_tasks.prove_example`) or
`export --to prove` needs Prove, which is an optional extra: it runs when VENV holds
`poisson_prove`, and is listed and not run when it does not. Where VENV holds it, `test` ends with
one line more, the export that compares the run with the one before it. A page shows what `test`
prints without Prove, so that line is not compared, unless the page shows it.

Prints a transcript, writes it to `--out` too when given, and exits 0 only when every block held.
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from tests.test_fd6_docs import RUN, Block, blocks_of  # noqa: E402

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07|\r")
PAYMENTS = REPO / "sets" / "payments-back-office"
DOWNLOADED = {"docs/training.md": [PAYMENTS / "tools.json"],
              "docs/prove.md": [PAYMENTS / "tools.json", PAYMENTS / "tasks.toml"]}
"""A page's downloads, which the check does not make: this checkout's copies of the files."""
TOKENIZER = REPO / "src" / "poisson_tasks" / "data" / "o200k_base.tiktoken"
MADE_UP_KEY = "sk-fixture-made-up"
RUN_TIMEOUT = 1800
TTY_TIMEOUT = 900


def default_pages() -> list[Path]:
    pages = [REPO / "README.md", *sorted((REPO / "docs").glob("*.md")),
             *sorted((REPO / "sets").glob("*/README.md"))]
    return [page for page in pages
            if any(RUN.match(block.marker or "") for block in blocks_of(page.read_text("utf-8")))]


def place_tokenizer(venv: Path, tokenizer: Path) -> str:
    """Where VENV imports `poisson_tasks` from, after the tokenizer file is put beside it."""
    found = subprocess.run([str(venv / "bin" / "python"), "-I", "-c",
                            "import poisson_tasks; print(poisson_tasks.__file__)"],
                           capture_output=True, text=True, check=True).stdout.strip()
    data = Path(found).parent / "data"
    if not (data / tokenizer.name).exists():
        shutil.copyfile(tokenizer, data / tokenizer.name)
    return found


def fixture_server(venv: Path, work: Path) -> tuple[subprocess.Popen[bytes], str]:
    port_file = work / ".fixture-port"
    proc = subprocess.Popen([str(venv / "bin" / "python"),
                             str(REPO / "tests" / "fixtures" / "model_server.py"),
                             "--port-file", str(port_file), "--log", str(work / ".fixture.jsonl")],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(100):
        if port_file.exists() and port_file.read_text().strip():
            return proc, f"http://127.0.0.1:{port_file.read_text().strip()}/v1"
        time.sleep(0.1)
    proc.kill()
    raise SystemExit("the fixture model did not start")


def run_tty(cmd: str, env: dict[str, str], cwd: Path, answers: list[str]) -> tuple[int, str]:
    """Run `cmd` on a pseudo-terminal, typing the next answer each time it goes quiet."""
    import pty
    import select

    pid, fd = pty.fork()
    if pid == 0:
        os.chdir(cwd)
        os.execvpe("bash", ["bash", "-c", cmd], env)
    out = b""
    pending = list(answers)
    deadline = time.monotonic() + TTY_TIMEOUT
    while time.monotonic() < deadline:
        ready, _, _ = select.select([fd], [], [], 1.5)
        if ready:
            try:
                chunk = os.read(fd, 65536)
            except OSError:
                break
            if not chunk:
                break
            out += chunk
        elif pending:
            os.write(fd, (pending.pop(0) + "\r").encode())
    else:
        os.kill(pid, 9)
    _, status = os.waitpid(pid, 0)
    os.close(fd)
    return os.waitstatus_to_exitcode(status), ANSI.sub("", out.decode("utf-8", "replace"))


def differences(expected: str, actual: str) -> list[str]:
    want = [line.rstrip() for line in expected.strip("\n").splitlines()]
    got = [line.rstrip() for line in actual.strip("\n").splitlines()]
    problems = []
    for i in range(max(len(want), len(got))):
        w = want[i] if i < len(want) else None
        g = got[i] if i < len(got) else None
        if w is None or g is None or not re.fullmatch(
                ".*".join(re.escape(part) for part in w.split("…")), g):
            problems.append(f"    line {i + 1}: expected {w!r}\n    line {i + 1}: printed  {g!r}")
    return problems


NEEDS_THE_EXTRA = re.compile(
    r"^\s*poisson-tasks (?:run|export)\b(?!.*--help)(?!.*--to prove\b)"
    r"|^\s*poisson-tasks card\b(?!.*--help)(?!\s+--(?:published|check)\b)"
    r"(?!\s+--page\s*(?:--out\s+\S+\s*)?$)"
    r"|\buv run vf-run\b"
    r"|\bpoisson_tasks\.(?:export|taskset)\b",
    re.MULTILINE,
)
"""A block body that needs the `verifiers` extra: a command that runs a model, exports, or makes a
card from a run's traces, and the Python that imports the export or the taskset."""
HARNESS_OK = re.compile(r"^\s*harness\s+ok\b", re.MULTILINE)


def needs_the_extra(block: Block, following: Block | None) -> bool:
    """Whether `block`, a run block, needs the `verifiers` extra (`following` is the block after
    it, the output it is compared with when that is an output block)."""
    if NEEDS_THE_EXTRA.search(block.body):
        return True
    shows = following is not None and following.marker == "output"
    return (re.search(r"^\s*poisson-tasks doctor\b", block.body, re.MULTILINE) is not None
            and shows and following is not None and HARNESS_OK.search(following.body) is not None)


NEEDS_PROVE = re.compile(r"\bpoisson_tasks\.prove_example\b|\bexport --to prove\b")
"""A block body that needs Prove: the packaged example, which starts Prove's own command, and the
export that writes to its store."""
COMPARE_LINE = "next: poisson-tasks export --to prove "
"""How the line starts that `test` ends with where Prove is installed and an earlier run fits."""


def without_compare_line(expected: str, actual: str) -> str:
    """`actual` with no last line that offers the comparison, unless `expected` shows one."""
    lines = actual.rstrip("\n").splitlines()
    if COMPARE_LINE in expected or not lines or not lines[-1].startswith(COMPARE_LINE):
        return actual
    return "\n".join(lines[:-1]) + "\n"


def holds_prove(venv: Path) -> bool:
    """Whether VENV can import `poisson_prove`."""
    return subprocess.run([str(venv / "bin" / "python"), "-I", "-c",
                           "import importlib.util, sys; "
                           "sys.exit(importlib.util.find_spec('poisson_prove') is None)"],
                          capture_output=True, check=False).returncode == 0


def run_page(page: Path, venv: Path, report: list[str], install: str = "verifiers",
             prove: bool = True) -> int:
    blocks: list[Block] = blocks_of(page.read_text("utf-8"), page)
    work = Path(tempfile.mkdtemp(prefix="docs-blocks-"))
    if page.parent.parent.name == "sets":
        shutil.copytree(page.parent, work, dirs_exist_ok=True)
    if page.is_relative_to(REPO):
        for file in DOWNLOADED.get(page.relative_to(REPO).as_posix(), []):
            shutil.copyfile(file, work / file.name)
    (work / ".home").mkdir()
    (work / ".tmp").mkdir()
    uv = shutil.which("uv")
    path = [str(venv / "bin")] + ([str(Path(uv).parent)] if uv else []) + ["/usr/bin", "/bin"]
    env = {"PATH": os.pathsep.join(dict.fromkeys(path)), "HOME": str(work / ".home"),
           "TMPDIR": str(work / ".tmp"), "COLUMNS": "80",
           "LANG": "C.UTF-8" if sys.platform == "linux" else "en_US.UTF-8"}
    shown = page.relative_to(REPO) if page.is_relative_to(REPO) else page
    report.append(f"## {shown}  (folder {work})")
    failures = 0
    server: subprocess.Popen[bytes] | None = None
    base = ""
    last_out: str | None = None
    skipping = False
    try:
        for at, block in enumerate(blocks):
            marker = block.marker or ""
            if marker == "output" and skipping:
                report.append(f"  output block at line {block.line}: its run was not run in "
                              "this install")
                skipping = False
                continue
            skipping = False
            following = blocks[at + 1] if at + 1 < len(blocks) else None
            if (install == "plain" and RUN.match(marker)
                    and needs_the_extra(block, following)):
                first = block.body.strip().splitlines()[0][:100]
                report.append(f"  line {block.line} [{marker}] {first}: needs the verifiers "
                              "extra, so it runs from that install")
                skipping = True
                last_out = None
                continue
            if not prove and RUN.match(marker) and NEEDS_PROVE.search(block.body):
                first = block.body.strip().splitlines()[0][:100]
                report.append(f"  line {block.line} [{marker}] {first}: needs Prove, which this "
                              "install does not hold, so it runs from one that does")
                skipping = True
                last_out = None
                continue
            if marker == "output":
                if last_out is None:
                    report.append(f"  output block at line {block.line}: no run before it")
                    failures += 1
                    continue
                problems = differences(block.body, without_compare_line(block.body, last_out))
                report.append(f"  output block at line {block.line}: "
                              + ("DIFFERS" if problems else "matches"))
                report.extend(problems)
                failures += bool(problems)
                continue
            if not RUN.match(marker):
                if marker.startswith("skip"):
                    report.append(f"  line {block.line}: skipped by its marker ({marker})")
                last_out = None
                continue
            run_env = dict(env)
            if " fixture" in marker:
                if server is None:
                    server, base = fixture_server(venv, work)
                names = re.search(r'env="([^"]*)"', marker)
                for name in names.group(1).split(",") if names else []:
                    run_env[name] = {"MODEL": "fixture-reference",
                                     "MODEL_BASE_URL": base}.get(name, MADE_UP_KEY)
                run_env.update(OPENAI_BASE_URL=base, OPENAI_API_KEY=MADE_UP_KEY)
            exit_named = re.search(r"exit=(\d+)", marker)
            want = int(exit_named.group(1)) if exit_named else 0
            if block.language in ("python", "py"):
                script = work / ".tmp" / f"block-{block.line}.py"
                script.write_text(block.body + "\n")
                cmd = f"python {shlex.quote(str(script))}"
            else:
                cmd = block.body
            started = time.monotonic()
            err = ""
            if " tty" in marker:
                answers = re.search(r'answers="([^"]*)"', marker)
                code, out = run_tty(cmd, run_env, work,
                                    answers.group(1).split(",") if answers else [])
            else:
                try:
                    done = subprocess.run(["bash", "-c", cmd], cwd=work, env=run_env,
                                          stdin=subprocess.DEVNULL, capture_output=True,
                                          text=True, timeout=RUN_TIMEOUT)
                    code, out, err = done.returncode, done.stdout, done.stderr
                except subprocess.TimeoutExpired:
                    code, out, err = -9, "", f"still running after {RUN_TIMEOUT} s"
            last_out = out
            ok = code == want
            failures += not ok
            first = block.body.strip().splitlines()[0][:100]
            report.append(f"  run at line {block.line} [{marker}] {first}: exit {code} "
                          f"(want {want}) in {time.monotonic() - started:.1f}s"
                          + ("" if ok else "  <-- EXIT DIFFERS"))
            if not ok:
                report.extend("    stderr: " + line for line in err.strip().splitlines()[-6:])
                report.extend("    stdout: " + line for line in out.strip().splitlines()[-6:])
    finally:
        if server is not None:
            server.terminate()
            server.wait()
        if not failures and sys.exc_info()[0] is None:  # kept to look at when a block failed
            shutil.rmtree(work, ignore_errors=True)
    report.append("")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--venv", type=Path, required=True,
                        help="a venv that holds the wheel built from the commit")
    parser.add_argument("--tokenizer", type=Path, default=TOKENIZER,
                        help="the tokenizer file to put in the venv when it is not there")
    parser.add_argument("--out", type=Path, help="also write the transcript here")
    parser.add_argument("--install", choices=("plain", "verifiers"), default="verifiers",
                        help="what VENV holds: plain leaves out the blocks that need the "
                             "verifiers extra, verifiers runs every block (default: verifiers)")
    parser.add_argument("pages", nargs="*", type=Path,
                        help="the pages to run (default: every page with a run block)")
    args = parser.parse_args(argv)
    venv = args.venv.resolve()
    pages = [page.resolve() for page in args.pages] or default_pages()
    report = [f"poisson_tasks from {place_tokenizer(venv, args.tokenizer)}", ""]
    prove = holds_prove(venv)
    failures = sum(run_page(page, venv, report, args.install, prove) for page in pages)
    ran = sum(line.startswith("  run at line") for line in report)
    compared = sum(line.startswith("  output block at line") for line in report)
    report.append(f"{len(pages)} pages, {ran} run blocks, {compared} output blocks, "
                  f"failures: {failures}")
    if not ran:
        report.append("no run block was found, so nothing was checked")
        failures += 1
    text = "\n".join(report) + "\n"
    print(text, end="")
    if args.out:
        args.out.write_text(text)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
