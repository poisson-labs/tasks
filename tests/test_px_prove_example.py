"""The Under Prove example runs from the installed package, frozen as tests.

`python -m poisson_tasks.prove_example [--store DIR]` is the scripted path through Prove, shipped
in the package: from `pip install "poisson-tasks[prove]"`, with no checkout.  Its default store
is `./example-store` in the current folder, never inside the installed package.  The repository's
`examples/prove_sweep/run.py` stays, a short file that runs the packaged module with its store
beside itself, so its command line, its default and what it prints are as they were, and the
release check `scripts/release/prove_e2e.py` (which Prove's own check runs from Tasks' latest tag)
keeps working unedited.

The invariants:
- **I1.1** from an installed wheel with `[prove]`, in an empty folder outside the repository,
  `python -m poisson_tasks.prove_example --store DIR` exits 0 and prints the lines the repository
  script printed at 0.4.5 for the same store (`tests/fixtures/px/run-0.4.5.py`, run in the same
  environment), paths and Prove's run ids aside, down to the line that names the store. After it
  come the commands to look at the episodes, which run as printed from the example's folder, and
  where to go next (`ENDING`; `tests/test_dw_prove_example.py` runs them);
- **I1.2** with no `--store` it writes under `./example-store` in the current folder, and the
  installed package's folder lists the same files after the run as before;
- **I1.3** the repository script runs unedited with its store beside itself, and prints what the
  packaged module prints; `scripts/release/prove_e2e.py` keeps its `--example` default and also runs
  the packaged command (its run is `tests/test_pi_e2e.py`'s PI5.1, rerun);
- **I1.4** without Prove installed, the module refuses with exit 1, one `error:` line and
  `next: pip install "poisson-tasks[prove]"`, before writing anything;
- **I1.5** with the tokenizer file present it opens no socket: run with every socket barred, in
  it and in the Prove processes it starts, it exits 0;
- **I1.6** the wheel holds `poisson_tasks/prove_example.py`; `docs/prove.md` leads with the
  packaged route (`pip install "poisson-tasks[prove]"`, `poisson-tasks doctor --fix --yes`,
  `python -m poisson_tasks.prove_example`) in blocks the docs check runs, and the repository route
  comes after; `docs/python.md`'s table of examples lists the module, as installed with the
  package, and its section "What other programs may read" does not;
- **I1.7** `python -m poisson_tasks.prove_example --help` exits 0 with the module's description and
  `--store`'s default, `./example-store`, and runs nothing; a wrong argument exits 2 with one
  `error:` line naming it and nothing on stdout.

I1.1 to I1.5 install the wheel into environments of their own, from PyPI (`poisson-prove` and the
package's requirements), as `tests/test_pi_e2e.py` does: they need the network.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.fd6_support import REPO, built_wheel, tokenizer_file, wheel_names
from tests.test_fd6_docs import RUN, blocks_of

__all__ = ["built_wheel", "wheel_names"]

MODULE = "poisson_tasks.prove_example"
REFERENCE = Path(__file__).with_name("fixtures") / "px" / "run-0.4.5.py"
REFERENCE_SHA256 = "3c7c15398e83aa87921c5e26e181a9f2617310c4443608eed945488eb2d1cc47"
"""`examples/prove_sweep/run.py` at v0.4.5 (and v0.4.4), byte for byte."""
EXAMPLE = REPO / "examples" / "prove_sweep" / "run.py"
E2E = REPO / "scripts" / "release" / "prove_e2e.py"
EXTRA_LINE = 'pip install "poisson-tasks[prove]"'
RUN_ID = re.compile(r"\b\d{8}T\d{6}Z-[0-9a-f]{4}\b")


# ---------------------------------------------------------------------------
# environments of their own
# ---------------------------------------------------------------------------


def child_env(home: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    drop = {"PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "PYTHONSTARTUP"}
    env = {k: v for k, v in os.environ.items() if k not in drop}
    home.mkdir(parents=True, exist_ok=True)
    env.update({"HOME": str(home), "NO_COLOR": "1", "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONUNBUFFERED": "1"})
    env.update(extra or {})
    return env


def make_venv(where: Path, wheel: Path, extra: str) -> Path:
    """A venv holding `wheel` (with `[extra]` when given) from PyPI, and the tokenizer file."""
    subprocess.run([sys.executable, "-m", "venv", str(where)], check=True, capture_output=True)
    python = where / "bin" / "python"
    wanted = f"{wheel}[{extra}]" if extra else str(wheel)
    uv = shutil.which("uv")
    if uv is not None:
        done = subprocess.run([uv, "pip", "install", "--python", str(python), wanted],
                              capture_output=True, text=True, timeout=1800, check=False)
    else:
        done = subprocess.run([str(python), "-m", "pip", "install", wanted],
                              capture_output=True, text=True, timeout=1800, check=False)
    assert done.returncode == 0, (done.stdout + done.stderr)[-3000:]
    found = subprocess.run(
        [str(python), "-c", "import poisson_tasks.fetch_encoding as f; print(f.ENCODING_PATH)"],
        capture_output=True, text=True, check=True, env=child_env(where / "home"),
        cwd=where).stdout.strip()
    shutil.copy2(tokenizer_file(), found)
    return python


@pytest.fixture(scope="module")
def with_prove(built_wheel: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The python of a venv with the wheel and its `prove` extra."""
    return make_venv(tmp_path_factory.mktemp("px-prove") / "venv", built_wheel, "prove")


@pytest.fixture(scope="module")
def without_prove(built_wheel: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The python of a venv with the wheel alone: no Prove."""
    return make_venv(tmp_path_factory.mktemp("px-plain") / "venv", built_wheel, "")


def package_folder(python: Path) -> Path:
    found = subprocess.run([str(python), "-c",
                            "import poisson_tasks, pathlib; "
                            "print(pathlib.Path(poisson_tasks.__file__).parent)"],
                           capture_output=True, text=True, check=True,
                           env=child_env(python.parent.parent / "home")).stdout.strip()
    return Path(found)


def listing(folder: Path) -> list[str]:
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*")
                  if "__pycache__" not in path.parts)


def run(python: Path, argv: list[str], cwd: Path, env: dict[str, str] | None = None
        ) -> subprocess.CompletedProcess[str]:
    cwd.mkdir(parents=True, exist_ok=True)
    return subprocess.run([str(python), *argv], cwd=cwd, capture_output=True, text=True,
                          timeout=1800, check=False,
                          env=env if env is not None else child_env(cwd.parent / "home"))


def normalised(text: str, *stores: Path) -> list[str]:
    for store in stores:
        text = text.replace(str(store.resolve()), "<store>").replace(str(store), "<store>")
    return [RUN_ID.sub("<run id>", line.rstrip()) for line in text.splitlines()]


def reference_lines(python: Path, root: Path) -> list[str]:
    store = root / "reference" / "store"
    done = run(python, [str(REFERENCE), "--store", str(store)], root / "reference")
    assert done.returncode == 0, done.stderr[-3000:]
    return normalised(done.stdout, store)


ENDING = """
to look at the episodes, and call one again with the `next:` line this ends with:
  cd <store>
  poisson-prove --store runs inspect <run id> --event passed

to compare an agent before and after a change, with Trace (another example, with runs of its own):
  https://github.com/poisson-labs/trace/blob/main/docs/recipes/with-tasks-and-prove.md
""".splitlines()
"""What the example prints after the line that names the store."""


def expected_lines(python: Path, root: Path) -> list[str]:
    """The 0.4.5 script's lines, with `ENDING` in place of its one last command."""
    lines = reference_lines(python, root)
    assert lines[-2:] == [
        "the store is at <store>/runs.",
        "  poisson-prove --store <store>/runs inspect <run id> --event passed",
    ]
    return [*lines[:-1], *ENDING]


def test_px_the_reference_is_the_0_4_5_script() -> None:
    assert hashlib.sha256(REFERENCE.read_bytes()).hexdigest() == REFERENCE_SHA256


# ---------------------------------------------------------------------------
# I1.1, I1.2: from the installed wheel
# ---------------------------------------------------------------------------


def test_px_i1_1_the_packaged_module_prints_what_the_0_4_5_script_printed(
    with_prove: Path, tmp_path: Path
) -> None:
    store = tmp_path / "work" / "store"
    done = run(with_prove, ["-m", MODULE, "--store", str(store)], tmp_path / "work")
    assert done.returncode == 0, (done.stdout + done.stderr)[-3000:]
    assert normalised(done.stdout, store) == expected_lines(with_prove, tmp_path)


def test_px_i1_2_with_no_store_it_writes_in_the_current_folder_and_not_in_the_package(
    with_prove: Path, tmp_path: Path
) -> None:
    package = package_folder(with_prove)
    before = listing(package)
    work = tmp_path / "empty"
    done = run(with_prove, ["-m", MODULE], work)
    assert done.returncode == 0, (done.stdout + done.stderr)[-3000:]
    assert (work / "example-store" / "registration.toml").is_file(), listing(work)
    assert sorted(path.name for path in work.iterdir()) == ["example-store"], listing(work)
    assert listing(package) == before


# ---------------------------------------------------------------------------
# I1.3: the repository script and the release check
# ---------------------------------------------------------------------------


def test_px_i1_3_the_repository_script_runs_with_its_store_beside_itself(
    with_prove: Path, tmp_path: Path
) -> None:
    copy = tmp_path / "examples" / "prove_sweep" / "run.py"
    copy.parent.mkdir(parents=True)
    shutil.copy2(EXAMPLE, copy)
    done = run(with_prove, [str(copy)], tmp_path / "elsewhere")
    assert done.returncode == 0, (done.stdout + done.stderr)[-3000:]
    store = copy.parent / "example-store"
    assert (store / "registration.toml").is_file()
    assert not (tmp_path / "elsewhere" / "example-store").exists()
    assert normalised(done.stdout, store) == expected_lines(with_prove, tmp_path)


def test_px_i1_3_the_release_check_keeps_its_example_and_runs_the_packaged_command() -> None:
    text = E2E.read_text(encoding="utf-8")
    assert '"examples/prove_sweep/run.py"' in text or "examples/prove_sweep/run.py" in text
    assert MODULE in text, "prove_e2e.py runs the packaged command too"


# ---------------------------------------------------------------------------
# I1.4: without Prove
# ---------------------------------------------------------------------------


def test_px_i1_4_without_prove_it_refuses_before_writing_anything(
    without_prove: Path, tmp_path: Path
) -> None:
    work = tmp_path / "empty"
    done = run(without_prove, ["-m", MODULE, "--store", str(work / "store")], work)
    assert done.returncode == 1, (done.stdout + done.stderr)[-3000:]
    errors = [line for line in done.stderr.splitlines() if line.startswith("error: ")]
    assert len(errors) == 1, done.stderr
    nexts = [line.split("next:", 1)[1].strip() for line in done.stderr.splitlines()
             if line.strip().startswith("next:")]
    assert nexts == [EXTRA_LINE], done.stderr
    assert "Traceback" not in done.stderr
    assert list(work.iterdir()) == []


# ---------------------------------------------------------------------------
# I1.5: no socket
# ---------------------------------------------------------------------------

BAR = '''import sys


def _bar(event, args):
    if event == "socket.__new__":
        raise OSError(f"a socket was opened: {args!r}")


sys.addaudithook(_bar)
'''


def test_px_i1_5_it_opens_no_socket(with_prove: Path, tmp_path: Path) -> None:
    barred = tmp_path / "barred"
    barred.mkdir()
    (barred / "sitecustomize.py").write_text(BAR, encoding="utf-8")
    env = child_env(tmp_path / "home", {"PYTHONPATH": str(barred)})
    control = run(with_prove, ["-c", "import socket; socket.socket()"], tmp_path / "c", env)
    assert control.returncode != 0 and "a socket was opened" in control.stderr
    work = tmp_path / "work"
    done = run(with_prove, ["-m", MODULE, "--store", str(work / "store")], work, env)
    assert done.returncode == 0, (done.stdout + done.stderr)[-3000:]
    assert "a socket was opened" not in done.stderr


# ---------------------------------------------------------------------------
# I1.6: the wheel and the docs
# ---------------------------------------------------------------------------


def test_px_i1_6_the_wheel_holds_the_module(wheel_names: list[str]) -> None:
    assert "poisson_tasks/prove_example.py" in wheel_names


def test_px_i1_6_docs_prove_leads_with_the_packaged_route_in_blocks_the_check_runs() -> None:
    blocks = blocks_of((REPO / "docs" / "prove.md").read_text(encoding="utf-8"))
    commands = [(block, line.strip()) for block in blocks for line in block.body.splitlines()
                if line.strip() and not line.strip().startswith("#")]
    wanted = [EXTRA_LINE, "poisson-tasks doctor --fix --yes", f"python -m {MODULE}"]
    found = [next((i for i, (_, line) in enumerate(commands) if line == want), None)
             for want in wanted]
    assert None not in found, [line for _, line in commands]
    assert found == sorted(found), found
    module_block = commands[found[2]][0]
    assert RUN.match(module_block.marker or ""), module_block.marker
    repository = next(i for i, (_, line) in enumerate(commands) if "prove_sweep/run.py" in line)
    assert repository > found[2], [line for _, line in commands]


def section(text: str, title: str) -> str:
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines)
                 if line.startswith("#") and line.lstrip("#").strip() == title)
    level = len(lines[start]) - len(lines[start].lstrip("#"))
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("#")
                and len(lines[i]) - len(lines[i].lstrip("#")) <= level), len(lines))
    return "\n".join(lines[start + 1:end])


EXAMPLE_MODULES = (MODULE, "poisson_tasks.agent_example")
"""The examples installed with the package: this one, and the agent `test --agent` runs as its
own example (retrofitted with `test`)."""


@pytest.mark.parametrize("module", EXAMPLE_MODULES)
def test_px_i1_6_docs_python_lists_the_module_with_the_examples_and_not_as_promised(
    module: str,
) -> None:
    text = (REPO / "docs" / "python.md").read_text(encoding="utf-8")
    examples = section(text, "The examples, as source to read")
    rows = [line for line in examples.splitlines() if line.startswith("|") and module in line]
    assert len(rows) == 1, examples
    assert "installed with the package" in rows[0], rows[0]
    assert module not in section(text, "What other programs may read")


# ---------------------------------------------------------------------------
# I1.7: --help and a wrong argument
# ---------------------------------------------------------------------------


def test_px_i1_7_help_gives_the_store_default_and_runs_nothing(tmp_path: Path) -> None:
    done = subprocess.run([sys.executable, "-m", MODULE, "--help"], cwd=tmp_path,
                          capture_output=True, text=True, timeout=300, check=False)
    assert (done.returncode, done.stderr) == (0, ""), done.stderr[-2000:]
    flat = " ".join(done.stdout.split())
    assert "--store" in flat and "./example-store" in flat, done.stdout
    assert "poisson-prove sweep" not in done.stdout and not any(tmp_path.iterdir())


def test_px_i1_7_a_wrong_argument_is_one_error_line_and_exit_2(tmp_path: Path) -> None:
    done = subprocess.run([sys.executable, "-m", MODULE, "--bogus"], cwd=tmp_path,
                          capture_output=True, text=True, timeout=300, check=False)
    lines = [line for line in done.stderr.splitlines() if line.strip()]
    assert done.returncode == 2, done.stderr[-2000:]
    assert done.stdout == "" and len(lines) == 1, done.stderr[-2000:]
    assert lines[0].startswith("error: ") and "--bogus" in lines[0], lines[0]
    assert not any(tmp_path.iterdir())
