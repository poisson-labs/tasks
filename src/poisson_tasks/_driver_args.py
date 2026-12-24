"""The run drivers' command lines, and the answers that need nothing heavy.

`python -m poisson_tasks.calibration_run` loads the calibration code, and that loads the
tokenizer file, which a fresh install does not have until it is fetched.  `--help`, a mistaken
command line and a bundle that is not one are answered before any of that: when the driver is run
as a program it calls `early()` first, and `early()` exits when it has answered.  So this module
imports the standard library only, and holds what those answers need: the parser, the names it
offers, and the check of a bundle's path.  The refusal without verifiers takes the extra's install
line from `poisson_tasks._extra_line`, which imports the standard library only too.  `card_run`,
the hosted models' driver, is answered the same way: `build_card_run_parser`, `early_card_run`.
So are the knob probe, `build_knob_probe_parser` and `early_knob_probe`, and the measurement of the
version 2 cards, `build_measurement_parser` and `early_measurement`.

**What each step reads.**  The notebook adds one set of options (`--local`, `--durable`,
`--mirror-interval`, `--design`) to nearly every step, and its cells are frozen, so a step accepts
the options it does not read.  `READS` says which it reads; the others are accepted, are not
required, and are not shown in the step's help.  `tests/test_fd6_scripts.py` holds the table.
"""

from __future__ import annotations

import argparse
import math
import pathlib
import sys
import zipfile
from collections.abc import Sequence
from typing import Any

__all__ = [
    "CARD_CONCURRENCY",
    "CARD_MODELS",
    "CARD_V2",
    "DESIGNS",
    "KNOB_PROBE",
    "KNOB_PROBE_BASE_URL",
    "KNOB_PROBE_CONCURRENCY",
    "KNOB_PROBE_KEY_VAR",
    "KNOB_PROBE_MODEL",
    "MANIFEST",
    "PORT",
    "READS",
    "bundle_refusal",
    "build_card_run_parser",
    "build_knob_probe_parser",
    "build_measurement_parser",
    "build_parser",
    "early",
    "early_card_run",
    "early_knob_probe",
    "early_measurement",
    "refuse_without_verifiers",
]

PORT = 8000
"""The port the pinned server listens on unless told otherwise."""
KNOB_PROBE = "knob-probe"
CARD_V2 = "card-v2"
DESIGNS: tuple[str, ...] = ("card", KNOB_PROBE, CARD_V2)
"""What a run of the driver measures: the generator-0 calibration card, the knob probe, or the
version 2 card's design.  `--design` chooses, on every step that takes the run's folders."""
CARD_MODELS: tuple[str, ...] = ("gpt-6-luna", "claude-haiku-5-5", "gpt-5-nano-2025-08-07")
"""The hosted models `card_run run --model` takes: the rows of `card_models.MODELS`, named here
because that table's module loads the tokenizer file."""
CARD_CONCURRENCY = 16
"""`card_run run`'s episodes in flight at once unless told otherwise."""
KNOB_PROBE_MODEL = "gpt-5-nano-2025-08-07"
"""The model `knob_probe run` measures unless told otherwise: `calibration.MODEL_A`, named here
because that module loads the tokenizer file."""
KNOB_PROBE_BASE_URL = "https://api.openai.com/v1"
"""Where that model is served."""
KNOB_PROBE_KEY_VAR = "MODEL_API_KEY"
"""The variable whose line in the `.env` file holds the probe's key."""
KNOB_PROBE_CONCURRENCY = 128
"""The probe's episodes in flight at once unless told otherwise."""
MANIFEST = "MANIFEST.sha256"
"""The file in a bundle that names every other file and its sha256."""

_UNREAD = pathlib.Path("/nonexistent/an-option-this-step-does-not-read")
"""What a step that does not read a folder is given for it: a path nothing can be written under."""

# Each shared option, with the help a step that reads it shows.
_SHARED: dict[str, tuple[dict[str, Any], str]] = {
    "--local": ({"type": pathlib.Path},
                "the runtime's local working folder, lost when the runtime drops"),
    "--durable": ({"type": pathlib.Path},
                  "the folder that survives the runtime (Google Drive on Colab)"),
    "--port": ({"type": int, "default": PORT},
               f"the port the model server listens on (default: {PORT})"),
    "--mirror-interval": ({"type": float, "default": 30.0},
                          "seconds between copies of the local folder to the durable one "
                          "(default: 30)"),
    "--design": ({"choices": DESIGNS, "default": "card"},
                 "what the run measures: card, the generator-0 calibration card; knob-probe, "
                 "the knob probe; or card-v2, the version 2 card's design (default: card)"),
}

READS: dict[str, tuple[str, ...]] = {
    "serve": ("--local", "--port"),
    "stop-server": ("--local",),
    "preflight": ("--local", "--durable", "--port", "--design"),
    "phase1": ("--local", "--durable", "--port", "--mirror-interval", "--design"),
    "probe": ("--local", "--durable", "--port", "--mirror-interval", "--design"),
    "phase3": ("--local", "--durable", "--port", "--mirror-interval", "--design"),
    "status": ("--durable",),
    "rerun-void": ("--local", "--durable", "--mirror-interval", "--design"),
    "bundle": ("--durable", "--design"),
}
"""The shared options each step reads.  The steps that take the run's folders are these; a step
reads a folder or does not, and the others it accepts and ignores."""

_STEPS = (
    ("stop-server", "stop the server this runtime started, by the process id it recorded"),
    ("preflight", "check the GPU, the serving stack, that thinking is off and the generator, "
                  "and record them"),
    ("phase1", "the plumbing pass, with its gate"),
    ("probe", "the hardest levels; stop if the model floors"),
    ("status", "what the durable folder holds"),
)

_BUNDLE = "a bundle is the .zip `bundle` writes, or the folder it unzips to"


def bundle_refusal(bundle: pathlib.Path) -> str | None:
    """Why `bundle` is not one, in one sentence, or `None`: it does not exist, a file that is not
    a .zip archive, or a folder with no manifest.  A .zip's own manifest is checked once it is
    unpacked."""
    root = pathlib.Path(bundle)
    if not root.exists():
        return f"{bundle}: no such bundle ({_BUNDLE})"
    if root.is_file() and not zipfile.is_zipfile(root):
        return f"{bundle} is not a bundle: it is not a .zip archive ({_BUNDLE})"
    if root.is_dir() and not (root / MANIFEST).is_file():
        return f"{bundle} is not a bundle: it holds no {MANIFEST} ({_BUNDLE})"
    return None


def unread(path: pathlib.Path | None) -> pathlib.Path:
    """The folder a step was given, or the path a step that does not read it is given."""
    return _UNREAD if path is None else path


def _not_below_zero(text: str) -> float:
    """A limit in seconds or hours: a finite number, 0 or more.  `nan` is past no limit and `inf`
    is none."""
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value < 0:
        raise argparse.ArgumentTypeError(f"takes a number, 0 or more, as 6.0, not {text}")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m poisson_tasks.calibration_run",
        description=(
            "The driver the Colab notebook calls, one step to a notebook cell. It serves one "
            "pinned model with vLLM on the notebook's GPU and runs a calibration card, or the "
            "knob probe, against it. Every step saves to a durable folder, so a runtime that "
            "drops resumes where it stopped. It is for rebuilding the published cards; it is "
            "not the user's command, and `poisson-tasks` is."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar="STEP")

    def step(name: str, text: str) -> argparse.ArgumentParser:
        return sub.add_parser(name, help=text, description=text[0].upper() + text[1:] + ".")

    def shared(p: argparse.ArgumentParser, name: str) -> None:
        """All the shared options on the step: the ones it reads, with help (and the folders it
        reads required), and the others accepted without it."""
        for option, (kwargs, text) in _SHARED.items():
            reads = option in READS[name]
            folder = option in ("--local", "--durable")
            p.add_argument(option, **kwargs, required=reads and folder,
                           help=text if reads else argparse.SUPPRESS)

    p = step("install-vllm", "install the pinned vLLM into a virtual environment of its own")
    p.add_argument("--venv", type=pathlib.Path, required=True,
                   help="the folder to make the virtual environment in")
    p.add_argument("--dry-run", action="store_true",
                   help="say what would be installed, and install nothing")
    p.add_argument("--design", choices=DESIGNS, default="card",
                   help="the design whose pinned vLLM is installed: card-v2's model is served "
                        "by another vLLM than the other two (default: card)")

    p = step("serve", "start the pinned server and wait until it is healthy")
    shared(p, "serve")
    p.add_argument("--vllm", default="vllm",
                   help="the vllm executable (default: vllm, found on the path)")
    p.add_argument("--tokenizer-config", type=pathlib.Path, default=None,
                   help="a tokenizer_config.json to read the chat template from (default: "
                        "downloaded from the pinned revision)")
    p.add_argument("--timeout", type=_not_below_zero, default=1800.0,
                   help="seconds to wait for the server to be healthy (default: 1800)")

    for name, text in _STEPS:
        shared(step(name, text), name)

    p = step("phase3", "the main run: every arm of the design, resumable")
    shared(p, "phase3")
    p.add_argument("--wall-clock-hours", type=_not_below_zero, required=True,
                   help="the compute allowance, in hours, across every resume; the run "
                        "stops cleanly at whichever of this, the token budget or the "
                        "provider's credit comes first")

    p = step("rerun-void", "the knob probe's step: set an arm that was void by its instrument "
                           "rate aside for its one re-run")
    shared(p, "rerun-void")
    p.add_argument("--arm", required=True,
                   help="the arm to set aside, as it is written in the probe's outcome, "
                        "such as history:t2400")
    p.add_argument("--cause", required=True,
                   help="what failed: the server, the key or the provider")

    p = step("finalize", "rebuild the card from a durable folder, with no GPU")
    p.add_argument("--durable", type=pathlib.Path, required=True,
                   help="the durable folder the run kept")
    p.add_argument("--out", type=pathlib.Path, required=True,
                   help="the folder to write the card into")
    p.add_argument("--port", type=int, default=PORT,
                   help=f"the port the server was on, which the card records (default: {PORT})")

    p = step("bundle", "zip the card, the reports and vLLM's log with a sha256 manifest, "
                       "for downloading and `verify`")
    shared(p, "bundle")

    p = step("verify", "check a bundle's manifest and recompute its card from its records")
    p.add_argument("bundle", type=pathlib.Path,
                   help="the bundle: the .zip `bundle` writes, or the folder it unzips to")
    p.add_argument("--into", type=pathlib.Path, default=None,
                   help="copy the bundle's files into this folder once they check out "
                        "(default: copy nothing)")
    return parser


def refuse_without_verifiers(program: str) -> None:
    """Exit 1 with the refusal every command that needs verifiers gives, before anything is read
    or made, when verifiers is not installed: the calibration driver and the knob probe run a
    model through it.  `program` is how the module was run.  The install line is the one that
    works in this environment (`poisson_tasks._extra_line`)."""
    import importlib.util

    try:
        found = importlib.util.find_spec("verifiers") is not None
    except (ImportError, ValueError):
        found = False
    if found:
        return
    from poisson_tasks._extra_line import refusal

    sentence, line = refusal(program)
    print(f"error: {sentence}", file=sys.stderr)
    print(f"  next: {line}", file=sys.stderr, flush=True)
    raise SystemExit(1)


def early(argv: Sequence[str] | None = None) -> None:
    """Answer what needs nothing heavy and exit; return when the command has to run.

    `--help` and a mistaken command line are argparse's own answers (exit 0 and exit 2).  A bundle
    that is not one is one `error:` line and exit 1."""
    args = build_parser().parse_args(list(sys.argv[1:] if argv is None else argv))
    if args.command == "verify":
        sentence = bundle_refusal(args.bundle)
        if sentence is not None:
            print(f"error: {sentence}", file=sys.stderr, flush=True)
            raise SystemExit(1)


def build_card_run_parser() -> argparse.ArgumentParser:
    """`python -m poisson_tasks.card_run`'s command line."""
    parser = argparse.ArgumentParser(
        prog="python -m poisson_tasks.card_run",
        description="The version 2 card's run on a hosted model: phase 1 and the 56 arms under a "
        "spend cap, a void arm's one re-run, and filing a finished run (see the module "
        "docstring).",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run", help="phase 1, then every arm; run again, it goes on")
    p.add_argument("--model", required=True, choices=CARD_MODELS,
                   help="the model, a row of the design's table")
    p.add_argument("--folder", type=pathlib.Path, required=True,
                   help="the run's folder: its record, both phases, the records, the artifact")
    p.add_argument("--cap", type=float, required=True,
                   help="the folder's spend cap, in dollars; a larger one on a later call "
                        "resumes a run the cap stopped")
    p.add_argument("--concurrency", type=int, default=CARD_CONCURRENCY,
                   help=f"episodes in flight at once (default: {CARD_CONCURRENCY})")
    p.add_argument("--env-file", type=pathlib.Path, default=pathlib.Path(".env"),
                   help="the file the key is read from (default: .env)")
    p.add_argument("--key-var", default=None,
                   help="the variable whose line in that file holds the key (default: the "
                        "provider's own, OPENAI_API_KEY or ANTHROPIC_API_KEY)")
    p.add_argument("--base-url", default=None, help=argparse.SUPPRESS)
    p = sub.add_parser("rerun-void", help="set a void arm aside for its one re-run")
    p.add_argument("--folder", type=pathlib.Path, required=True)
    p.add_argument("--arm", required=True)
    p.add_argument("--cause", required=True,
                   help="what failed: the server, the key or the provider")
    p = sub.add_parser("artifact", help="write a run folder's artifact.json again; runs nothing")
    p.add_argument("--folder", type=pathlib.Path, required=True)
    p = sub.add_parser("file", help="copy a finished run's card files under a calibration folder")
    p.add_argument("--folder", type=pathlib.Path, required=True)
    p.add_argument("--into", type=pathlib.Path, required=True,
                   help="the calibration folder; a bridge record goes under its bridge/")
    return parser


def early_card_run(argv: Sequence[str] | None = None) -> None:
    """Answer `card_run`'s `--help` and a mistaken command line as argparse does (exit 0 and exit
    2), with nothing heavy loaded; return when the command has to run."""
    build_card_run_parser().parse_args(list(sys.argv[1:] if argv is None else argv))


def build_knob_probe_parser() -> argparse.ArgumentParser:
    """`python -m poisson_tasks.knob_probe`'s command line."""
    parser = argparse.ArgumentParser(
        prog="python -m poisson_tasks.knob_probe",
        description="The knob probe: gpt-5-nano's run, a void arm's one re-run, a failed phase "
        "1's one re-gate, and the outcome from both models' records (see the module docstring).",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run", help="phase 1, the eighteen arms and the outcome; resumes")
    p.add_argument("--folder", type=pathlib.Path, required=True,
                   help="the run's folder: its record, both phases, the records and the outcome")
    p.add_argument("--cap", type=float, required=True, help="the spend cap, in dollars")
    p.add_argument("--concurrency", type=int, default=KNOB_PROBE_CONCURRENCY)
    p.add_argument("--env-file", type=pathlib.Path, default=pathlib.Path(".env"),
                   help=f"the file the key is read from, as a {KNOB_PROBE_KEY_VAR}= line")
    p.add_argument("--base-url", default=KNOB_PROBE_BASE_URL, help=argparse.SUPPRESS)
    p.add_argument("--model", default=KNOB_PROBE_MODEL, help=argparse.SUPPRESS)
    p = sub.add_parser("rerun-void", help="set a void arm aside for its one re-run")
    p.add_argument("--folder", type=pathlib.Path, required=True)
    p.add_argument("--arm", required=True)
    p.add_argument("--cause", required=True,
                   help="what failed: the server, the key or the provider")
    p.add_argument("--model", default=KNOB_PROBE_MODEL, help=argparse.SUPPRESS)
    p = sub.add_parser(
        "regate", help="read a failed phase 1 again under the share rule, once; runs nothing")
    p.add_argument("--folder", type=pathlib.Path, required=True)
    p.add_argument("--reason", required=True, help="why phase 1 is read again, recorded with it")
    p = sub.add_parser("analyse", help="the outcome from one or both models' records")
    p.add_argument("--records", type=pathlib.Path, action="append", required=True,
                   help="a folder of one model's records (episodes.jsonl, tallies.json, ...)")
    p.add_argument("--out", type=pathlib.Path, required=True)
    return parser


def early_knob_probe(argv: Sequence[str] | None = None) -> None:
    """Answer `knob_probe`'s `--help` and a mistaken command line as argparse does (exit 0 and
    exit 2), with nothing heavy loaded; return when the command has to run."""
    build_knob_probe_parser().parse_args(list(sys.argv[1:] if argv is None else argv))


def build_measurement_parser() -> argparse.ArgumentParser:
    """`python -m poisson_tasks.measurement`'s command line."""
    parser = argparse.ArgumentParser(
        prog="python -m poisson_tasks.measurement",
        description="The measurement of the experimental dials on the version 2 cards: read a "
        "calibration folder and write the outcome, or check a filed outcome against the records.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("analyze", help="read every card's records by the registered rule")
    p.add_argument("root", type=pathlib.Path,
                   help="the calibration folder: the cards, bridge/ and generator-0/")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--into", type=pathlib.Path,
                       help="the folder outcome.json and outcome.md are written into")
    group.add_argument("--check", type=pathlib.Path,
                       help="a folder holding a filed outcome: write nothing, exit 0 when both "
                            "files rebuild byte for byte and 4 when either differs")
    return parser


def early_measurement(argv: Sequence[str] | None = None) -> None:
    """Answer `measurement`'s `--help` and a mistaken command line as argparse does (exit 0 and
    exit 2), with nothing heavy loaded; return when the command has to run."""
    build_measurement_parser().parse_args(list(sys.argv[1:] if argv is None else argv))
