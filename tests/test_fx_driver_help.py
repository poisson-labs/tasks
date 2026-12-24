"""Every module of the package that is a command line answers `--help` on any install.

`python -m poisson_tasks.measurement` and `python -m poisson_tasks.knob_probe` answer `--help` and a
mistaken command line before anything heavy is loaded, as the two calibration drivers do, so with
no tokenizer file (a fresh install, before it is fetched) and with no `verifiers`:

- **DH.1** `--help`, and each step's, prints the help on stdout, nothing on stderr, and exits 0;
- **DH.2** a mistaken command line is argparse's own answer: the usage and one line, exit 2;
- **DH.3** neither loads the tokenizer or `verifiers`;
- **DH.4** a run is refused as it was: `knob_probe` without `verifiers` in the two lines every
  driver gives, before it makes a file (`tests/test_lr_plain.py` holds the key file unread), and
  either one, where it does run, needs the tokenizer file and names the command that fetches it.
- **DH.5** every module with a `__main__` block is one of the command lines here, each of which
  answers `--help` on such an install, or one of the two tool servers `verifiers` starts, which
  take no command line.
- **DH.6** what the parsers offer is what the modules hold: the same parser object, and the probe's
  model, address, key's variable and concurrency.

The package here is a copy with no tokenizer file, in processes where `verifiers` cannot be
imported, so an install with either gives the same answers.
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.fd5_support import bare_package
from tests.test_fx_drivers_plain import _AS_A_PROGRAM

__all__ = ["bare_package"]

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "poisson_tasks"
MEASUREMENT, PROBE = "poisson_tasks.measurement", "poisson_tasks.knob_probe"
STEPS = {MEASUREMENT: ("analyze",), PROBE: ("run", "rerun-void", "regate", "analyse")}
COMMAND_LINES = (
    "poisson_tasks", "poisson_tasks.agent_example", "poisson_tasks.calibration_run",
    "poisson_tasks.card_run", "poisson_tasks.fetch_encoding", PROBE, MEASUREMENT,
    "poisson_tasks.prove_example")
TOOL_SERVERS = ("poisson_tasks.export", "poisson_tasks.own.export")
"""What `verifiers` starts as `python -m <module>` to serve one task's tools."""


def ran(package: Path, tmp_path: Path, module: str, *args: str
        ) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """`python -m module args` on the copy, without `verifiers`, in an empty folder; and the
    package's modules it had loaded when it ended."""
    seen, work = tmp_path / "loaded.json", tmp_path / "work"
    work.mkdir(exist_ok=True)
    env = {name: value for name, value in os.environ.items()
           if not name.startswith(("POISSON_TASKS_", "FORCE_COLOR"))}
    env.update({"NO_COLOR": "1", "COLUMNS": "100", "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONPATH": str(package)})
    done = subprocess.run([sys.executable, "-c", _AS_A_PROGRAM, str(seen), module, *args],
                          cwd=work, env=env, capture_output=True, text=True, check=False,
                          timeout=600)
    return done, list(json.loads(seen.read_text(encoding="utf-8")))


@pytest.mark.parametrize(("module", "step"), [
    (module, step) for module, steps in STEPS.items() for step in (None, *steps)])
def test_dh_1_the_help_is_printed_with_no_tokenizer_file_and_no_verifiers(
    module: str, step: str | None, bare_package: Path, tmp_path: Path
) -> None:
    words = [] if step is None else [step]
    done, loaded = ran(bare_package, tmp_path, module, *words, "--help")
    assert (done.returncode, done.stderr) == (0, ""), (done.returncode, done.stderr[-2000:])
    assert done.stdout.startswith(" ".join([f"usage: python -m {module}", *words])), done.stdout
    if step is None:
        assert all(name in done.stdout for name in STEPS[module]), done.stdout
    assert [name for name in loaded
            if name == "poisson_tasks.tokenizer" or name.startswith("verifiers")] == [], loaded


@pytest.mark.parametrize(("module", "words"), [
    (MEASUREMENT, []), (MEASUREMENT, ["walk"]), (MEASUREMENT, ["analyze"]),
    (MEASUREMENT, ["analyze", "calibration"]),
    (MEASUREMENT, ["analyze", "calibration", "--into", "a", "--check", "b"]),
    (PROBE, []), (PROBE, ["walk"]), (PROBE, ["run", "--folder", "probe"]),
    (PROBE, ["run", "--folder", "probe", "--cap", "much"]), (PROBE, ["analyse", "--out", "o"]),
], ids=lambda value: value.rpartition(".")[2] if isinstance(value, str) else " ".join(value))
def test_dh_2_a_mistaken_command_line_is_argparses_own_answer(
    module: str, words: list[str], bare_package: Path, tmp_path: Path
) -> None:
    done, loaded = ran(bare_package, tmp_path, module, *words)
    assert (done.returncode, done.stdout) == (2, ""), (done.returncode, done.stderr[-2000:])
    assert done.stderr.startswith(f"usage: python -m {module}"), done.stderr
    last = done.stderr.splitlines()[-1]
    assert last.startswith(f"python -m {module}") and ": error: " in last, done.stderr
    assert "poisson_tasks.tokenizer" not in loaded, loaded
    assert list((tmp_path / "work").iterdir()) == []


def test_dh_4_a_run_of_the_probe_is_refused_without_verifiers_in_two_lines(
    bare_package: Path, tmp_path: Path
) -> None:
    done, _ = ran(bare_package, tmp_path, PROBE, "run", "--folder", "probe", "--cap", "1")
    assert (done.returncode, done.stdout) == (1, ""), done
    lines = done.stderr.splitlines()
    assert len(lines) == 2, done.stderr
    assert lines[0].startswith(f"error: python -m {PROBE} needs verifiers, "), lines
    assert lines[1].startswith("  next: ") and "poisson-tasks[verifiers]" in lines[1], lines
    assert list((tmp_path / "work").iterdir()) == []


def test_dh_4_a_measurement_needs_the_tokenizer_file_and_names_the_command_that_fetches_it(
    bare_package: Path, tmp_path: Path
) -> None:
    done, _ = ran(bare_package, tmp_path, MEASUREMENT, "analyze", "calibration", "--into", "out")
    assert done.returncode == 1 and done.stdout == "", done
    assert "python -m poisson_tasks.fetch_encoding" in done.stderr.splitlines()[-1], done.stderr
    assert list((tmp_path / "work").iterdir()) == []


def _started_with_dash_m() -> list[str]:
    """Every module of the package with an `if __name__ == "__main__":` block, and the package's
    own `__main__.py`, as `python -m` names it."""
    found = []
    for path in PACKAGE.rglob("*.py"):
        name = ".".join(("poisson_tasks", *path.relative_to(PACKAGE).with_suffix("").parts))
        tests = [ast.unparse(node.test) for node in ast.parse(path.read_text("utf-8")).body
                 if isinstance(node, ast.If)]
        if path.name == "__main__.py":
            found.append(name.removesuffix(".__main__"))
        elif "__name__ == '__main__'" in tests:
            found.append(name)
    return sorted(found)


def test_dh_5_every_module_started_with_dash_m_is_named_here() -> None:
    assert _started_with_dash_m() == sorted([*COMMAND_LINES, *TOOL_SERVERS])


@pytest.mark.parametrize("module", COMMAND_LINES)
def test_dh_5_every_command_line_answers_help_on_a_fresh_plain_install(
    module: str, bare_package: Path, tmp_path: Path
) -> None:
    done, _ = ran(bare_package, tmp_path, module, "--help")
    assert (done.returncode, done.stderr) == (0, ""), (done.returncode, done.stderr[-2000:])
    assert done.stdout.startswith("usage: "), done.stdout


def test_dh_6_the_measurements_parser_is_the_one_answered_early() -> None:
    from poisson_tasks import _driver_args, calibration, measurement

    assert measurement.build_parser is _driver_args.build_measurement_parser
    assert _driver_args.KNOB_PROBE_MODEL == calibration.MODEL_A


def test_dh_6_the_probes_parser_is_the_one_answered_early() -> None:
    """Needs the extra: the probe imports it."""
    from poisson_tasks import _driver_args, knob_probe

    assert knob_probe.build_parser is _driver_args.build_knob_probe_parser
    held = vars(knob_probe.build_parser().parse_args(["run", "--folder", "f", "--cap", "4"]))
    assert (held["model"], held["base_url"], held["concurrency"]) == (
        knob_probe.MODEL, knob_probe.BASE_URL, knob_probe.CONCURRENCY)
    assert _driver_args.KNOB_PROBE_KEY_VAR == knob_probe.KEY_VAR
