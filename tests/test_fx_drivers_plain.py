"""What the two 0.5.0 drivers do without the `verifiers` extra.

`python -m poisson_tasks.card_run` runs a model through verifiers, so a run needs the extra; its
help does not.  `python -m poisson_tasks.measurement` reads filed cards and runs nothing, so none
of it needs the extra.

- **PD.1** `card_run --help`, and each step's, prints the help and exits 0, with nothing on
  stderr, and loads neither verifiers nor the tokenizer (a fresh install has no encoding file).
- **PD.2** every other whole command line of `card_run` is refused in the two lines every driver
  gives, exit 1, and makes no file; a mistaken one is argparse's own answer, exit 2.
- **PD.3** `measurement analyze ROOT --into DIR` reads a filed version 2 card and writes the two
  files, and `--check DIR` finds them as the records give them.  It loads none of the modules
  only the extra's commands may load.
- **PD.4** the constants the two drivers share are the same objects under each name they have, and
  the parser offers the models the design's table holds.

Each command runs in a process where `verifiers` cannot be imported, so the tests hold the same
thing on an install with the extra and on one without it.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
CARDS = REPO / "tests" / "fixtures" / "card_v2"
BUILT_IN_HASH = "98cbd21dc912bed4dbde5398748b832aae4711c2096f0092c296eab77b52eac3"
OWN_TOOLS_HASH = "f01bcf327965f6c8c5351cc7c985b9e1bf6cf5caacbeb8fbba2cc06215886032"
STEPS = ("run", "rerun-void", "artifact", "file")
EXTRA_ONLY = (
    "poisson_tasks.export", "poisson_tasks.own.export", "poisson_tasks.taskset",
    "poisson_tasks.calibration_run", "poisson_tasks.knob_probe", "poisson_tasks_own",
    "poisson_tasks.card_run",
)
"""The modules only the extra's commands import (`tests/test_lr_install.py`, `EXTRA_ONLY`)."""

_AS_A_PROGRAM = r'''
import atexit, importlib.abc, json, os, runpy, sys

class NoVerifiers(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name == "verifiers" or name.startswith("verifiers."):
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
        return None

sys.meta_path.insert(0, NoVerifiers())
seen, module = sys.argv[1], sys.argv[2]

def loaded():
    with open(seen, "w", encoding="utf-8") as file:
        json.dump(sorted(n for n in sys.modules if n.startswith(("poisson_tasks", "verifiers"))),
                  file)

atexit.register(loaded)
sys.argv = [module, *sys.argv[3:]]
runpy.run_module(module, run_name="__main__", alter_sys=True)
'''


def without_verifiers(tmp_path: Path, module: str, *args: str
                      ) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """`python -m module args` where `verifiers` cannot be imported, run in an empty folder, and
    the package's modules it had loaded when it ended."""
    seen, work = tmp_path / "loaded.json", tmp_path / "work"
    work.mkdir(exist_ok=True)
    env = {name: value for name, value in os.environ.items()
           if not name.startswith(("POISSON_TASKS_", "FORCE_COLOR"))}
    env.update({"NO_COLOR": "1", "COLUMNS": "100", "PYTHONDONTWRITEBYTECODE": "1"})
    done = subprocess.run([sys.executable, "-c", _AS_A_PROGRAM, str(seen), module, *args],
                          cwd=work, env=env, capture_output=True, text=True, check=False,
                          timeout=600)
    return done, list(json.loads(seen.read_text(encoding="utf-8")))


@pytest.mark.parametrize("step", [None, *STEPS])
def test_pd_1_card_run_prints_its_help_without_verifiers(step: str | None, tmp_path: Path) -> None:
    words = [] if step is None else [step]
    done, loaded = without_verifiers(tmp_path, "poisson_tasks.card_run", *words, "--help")
    assert (done.returncode, done.stderr) == (0, ""), (done.returncode, done.stderr[-2000:])
    assert done.stdout.startswith(
        " ".join(["usage: python -m poisson_tasks.card_run", *words])), done.stdout
    if step is None:
        assert all(name in done.stdout for name in STEPS), done.stdout
    if step == "run":
        for model in ("gpt-6-luna", "claude-haiku-5-5", "gpt-5-nano-2025-08-07"):
            assert model in done.stdout, done.stdout
    assert "poisson_tasks.tokenizer" not in loaded, loaded


WHOLE = {
    "run": ["run", "--model", "gpt-6-luna", "--folder", "a-run", "--cap", "1"],
    "rerun-void": ["rerun-void", "--folder", "a-run", "--arm", "depth:d1", "--cause", "the key"],
    "artifact": ["artifact", "--folder", "a-run"],
    "file": ["file", "--folder", "a-run", "--into", "calibration"],
}


@pytest.mark.parametrize("step", STEPS)
def test_pd_2_every_step_of_card_run_is_refused_in_two_lines_without_verifiers(
    step: str, tmp_path: Path
) -> None:
    done, _ = without_verifiers(tmp_path, "poisson_tasks.card_run", *WHOLE[step])
    assert (done.returncode, done.stdout) == (1, ""), done
    lines = done.stderr.splitlines()
    assert len(lines) == 2, done.stderr
    assert lines[0].startswith("error: python -m poisson_tasks.card_run needs verifiers, "), lines
    assert lines[1].startswith("  next: ") and "poisson-tasks[verifiers]" in lines[1], lines
    assert list((tmp_path / "work").iterdir()) == []


@pytest.mark.parametrize("words", [[], ["walk"], ["run", "--model", "gpt-6-luna"]],
                         ids=["no step", "no such step", "a folder left out"])
def test_pd_2_a_mistaken_card_run_command_line_is_argparses_own_answer(
    words: list[str], tmp_path: Path
) -> None:
    done, _ = without_verifiers(tmp_path, "poisson_tasks.card_run", *words)
    assert (done.returncode, done.stdout) == (2, ""), done
    assert done.stderr.startswith("usage: python -m poisson_tasks.card_run"), done.stderr
    assert "Traceback" not in done.stderr, done.stderr


def test_pd_3_measurement_reads_filed_cards_without_verifiers(tmp_path: Path) -> None:
    into = tmp_path / "outcome"
    done, loaded = without_verifiers(
        tmp_path, "poisson_tasks.measurement", "analyze", str(CARDS), "--into", str(into))
    assert (done.returncode, done.stderr) == (0, ""), (done.returncode, done.stderr[-2000:])
    assert sorted(path.name for path in into.iterdir()) == ["outcome.json", "outcome.md"]
    outcome = json.loads((into / "outcome.json").read_text(encoding="utf-8"))
    assert outcome["generator"] == BUILT_IN_HASH
    assert [(row["id"], row["run"]) for row in outcome["models"]] == [
        ("gpt-6-luna", "gpt-6-luna"), ("claude-haiku-5-5", None),
        ("Qwen/Qwen3.8-27B-FP8@c3a462cc3d38cf351f3b26cbd763469eeb74ef81", None)]
    assert [name for name in EXTRA_ONLY if name in loaded] == [], loaded
    checked, _ = without_verifiers(
        tmp_path, "poisson_tasks.measurement", "analyze", str(CARDS), "--check", str(into))
    assert (checked.returncode, checked.stderr) == (0, ""), checked


def test_pd_4_the_design_offers_the_models_its_table_holds() -> None:
    from poisson_tasks import _driver_args, card_models

    assert tuple(card_models.MODELS) == _driver_args.CARD_MODELS
    assert card_models.FROZEN_GENERATOR_HASH == BUILT_IN_HASH
    assert card_models.FROZEN_OWN_GENERATOR_HASH == OWN_TOOLS_HASH


def test_pd_4_the_drivers_keep_every_name_they_had() -> None:
    """Needs the extra: the two drivers import it."""
    from poisson_tasks import _driver_args, calibration_run, card_models, card_run

    for name in ("ModelRow", "MODELS", "CARD_DECODING", "QWEN_DECODING", "FROZEN_GENERATOR_HASH",
                 "FROZEN_OWN_GENERATOR_HASH"):
        assert getattr(card_run, name) is getattr(card_models, name), name
        assert name in card_run.__all__, name
    assert calibration_run.EXPECTED_GENERATOR_HASH is card_models.FROZEN_GENERATOR_HASH
    assert calibration_run.EXPECTED_OWN_GENERATOR_HASH is card_models.FROZEN_OWN_GENERATOR_HASH
    assert calibration_run.QWEN3_8_27B.served_name == card_models.OPEN_MODEL
    assert card_run.build_parser is _driver_args.build_card_run_parser
