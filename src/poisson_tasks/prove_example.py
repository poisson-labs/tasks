"""Run the depth knob's arms through Prove, end to end, and read the outcomes.

    python -m poisson_tasks.prove_example [--store DIR]

This is the whole scripted path: a pre-registration file, a registry module built from
it, a Prove sweep spec, and three real `poisson-prove sweep` runs (two arms of depth and the
control for the longer one) driven by the reference policy -- the one that plays each task
correctly. Every episode should come back
`passed`, because the policy is the answer the generator shipped with the task. That is
the point of the scripted path: it exercises the plumbing with the model taken out, so a
later failure is a model's and not the instrument's.

It needs Prove installed (`pip install "poisson-tasks[prove]"`), so that `poisson_prove` is
importable and `python -m poisson_prove` runs. Nothing else, and no network: the tasks are
generated in process and the policy is a function. Without Prove it refuses in one line, before
it writes anything; without the tokenizer file too, naming the command that fetches it.

Files it writes, under `--store` (default: ./example-store in the current folder, never inside
the installed package):

    registration.toml   the pre-registration: knob, arms, slack, horizon, split
    sweep.toml          Prove's own spec: the cfg axes, held at one value each
    registry.py         `load_registry(...)` plus one module-level callable per arm. It is beside
                        `sweep.toml` because Prove imports a target with the spec's folder first
                        on the path, so a printed command needs no PYTHONPATH
    runs/               the store the sweep writes to

`examples/prove_sweep/run.py` in the repository runs this module with its store beside itself.
"""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import pathlib
import re
import shlex
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from typing import Any, NoReturn

from poisson_tasks.cards import PUBLISHED_GENERATOR_VERSION
from poisson_tasks.knobs import ArmSpec, arm_id

DEFAULT_STORE = "./example-store"
EXTRA_LINE = 'pip install "poisson-tasks[prove]"'
FETCH_LINE = "poisson-tasks doctor --fix --yes"
TRACE_PAGE = "https://github.com/poisson-labs/trace/blob/main/docs/recipes/with-tasks-and-prove.md"

GENERATOR_VERSION = PUBLISHED_GENERATOR_VERSION  # the version the published cards were measured at
SLACK = 4  # N16: the turn budget is the turns the arm needs, plus this
SPLIT = "eval"
STRICTNESS = "strict"
REPLICATES = 8
MAX_MDE = "0.99"  # this run is about the plumbing, not about detecting an effect
SALT = "0123456789abcdef"
PASSED = "passed"

# Two arms of one knob -- depth 1 and depth 3 -- and depth 1's control arm. Same
# scenario, same tools, same prompt shape; the only difference between d1 and d3 is how
# many chained stage calls the goal is away.
#
# `depth:d1+h3` is the control: a depth-1 task whose prompt is seeded with the history a
# depth-3 episode would have produced, so it is as *long* as d3 without being as *deep*.
# Leaving it out is a pre-registration error, and `validate_preregistration` says so --
# try deleting it from this list and running again.
ARMS = [
    ArmSpec("depth", 1, None, STRICTNESS, SPLIT, GENERATOR_VERSION),
    ArmSpec("depth", 3, None, STRICTNESS, SPLIT, GENERATOR_VERSION),
    ArmSpec("depth", 1, 3, STRICTNESS, SPLIT, GENERATOR_VERSION),
]


def registration_text() -> str:
    """The pre-registration, as TOML.

    `horizon` is N17's declared number: the largest turn budget any arm in this
    registration has. `validate_preregistration` recomputes it and refuses a document
    that states a different one, so it cannot drift from the arms beside it.
    """
    horizon = max(arm.max_turns(SLACK) for arm in ARMS)
    arms = json.dumps([arm_id(a) for a in ARMS])
    return (
        f'knob = "depth"\n'
        f'strictness = "{STRICTNESS}"\n'
        f'split = "{SPLIT}"\n'
        f'generator_version = "{GENERATOR_VERSION}"\n'
        f"slack = {SLACK}\n"
        f"horizon = {horizon}\n"
        f"arms = {arms}\n"
    )


def registry_text(registration: pathlib.Path, digest: str) -> str:
    """A registry module loads the registration under its hash, then puts the targets it built
    into the module's globals, where `--target` can reach them. It finds the registration beside
    itself, so it imports from any folder."""
    return (
        "from pathlib import Path\n\n"
        "from poisson_tasks.adapter import load_registry\n\n"
        f"REGISTRY = load_registry(Path(__file__).with_name({registration.name!r}),\n"
        f"                         sha256={digest!r})\n"
        "globals().update(REGISTRY.targets)\n"
    )


def sweep_text(horizon: int) -> str:
    """Prove's spec. Every cfg axis is held at one value, because this run is about
    the plumbing and not about a contrast; `t_unit = "turns"` is what the horizon counts.

    `replicates` and `--max-mde` are a real gate: Prove refuses a design it judges
    underpowered for the effect you say you want to detect, before it runs anything. At 8
    replicates it will only accept a loose `--max-mde`, which is honest for a run whose
    outcome is known in advance."""
    # Imported here and not at the top: the task module reads the tokenizer file when it is
    # imported, and `--help` and a mistaken flag must not need it.
    from poisson_tasks.tasks import generate

    generator_hash = generate(ARMS[0], 0).generator_hash
    return (
        'target_id = "poisson-tasks-example"\n'
        't_unit = "turns"\n'
        f"replicates = {REPLICATES}\n\n"
        f'[axes.slack]\ntype = "continuous"\nvalues = [{SLACK}]\n\n'
        f'[axes.horizon]\ntype = "continuous"\nvalues = [{horizon}]\n\n'
        f'[axes.strictness]\ntype = "categorical"\nvalues = ["{STRICTNESS}"]\n\n'
        f'[axes.generator_hash]\ntype = "categorical"\nvalues = ["{generator_hash}"]\n'
    )


def prove(store: pathlib.Path, *words: str,
          timeout: int = 300) -> subprocess.CompletedProcess[str]:
    """Run Prove's command line on `store`, as `python -m poisson_prove` of this Python."""
    return subprocess.run(
        [sys.executable, "-m", "poisson_prove", "--store", str(store), *words],
        capture_output=True, text=True, timeout=timeout,
    )


def sweep(store: pathlib.Path, spec: pathlib.Path, target: str) -> str:
    done = prove(store, "sweep", str(spec), "--target", target, "--max-mde", MAX_MDE,
                 "--salt", SALT, "--yes", "--json", timeout=600)
    # The text form of `sweep` names the run by its name; the id is in the JSON document.
    try:
        run_id = json.loads(done.stdout)["run_id"]
    except (ValueError, KeyError, TypeError):
        run_id = None
    if done.returncode != 0 or not isinstance(run_id, str):
        raise SystemExit(
            f"poisson-prove sweep --target {target} exited {done.returncode}\n"
            f"--- stdout\n{done.stdout}\n--- stderr\n{done.stderr}"
        )
    return run_id


def inspected(store: pathlib.Path, run_id: str, outcome: str) -> list[dict[str, Any]]:
    """The run's episodes that ended in `outcome`, as `poisson-prove inspect --json` gives them:
    each with its `config`, `seed`, `replicate_index`, `outcome` and `t`."""
    done = prove(store, "inspect", run_id, "--event", outcome, "--json")
    try:
        rows = json.loads(done.stdout)["episodes"]
    except (ValueError, KeyError, TypeError):
        rows = None
    if done.returncode != 0 or not isinstance(rows, list):
        raise SystemExit(
            f"poisson-prove inspect {run_id} --event {outcome} exited {done.returncode}\n"
            f"--- stdout\n{done.stdout}\n--- stderr\n{done.stderr}"
        )
    return [dict(row) for row in rows]


def episodes(store: pathlib.Path, run_id: str) -> list[dict[str, Any]]:
    """The stored episodes, read through Prove's own command.

    `inspect` prints the episodes behind one outcome, so this asks for `passed` first, which is
    every episode when the plumbing is sound, and for the other outcomes only when some episode
    is not among them. `outcome`, `t`, `seed` and the cfg are Prove's own columns.
    """
    rows = inspected(store, run_id, PASSED)
    if len(rows) < REPLICATES:
        from poisson_tasks.tasks import OUTCOMES

        for outcome in OUTCOMES:
            if outcome != PASSED:
                rows.extend(inspected(store, run_id, outcome))
    return sorted(rows, key=lambda r: int(r["replicate_index"]))


def replayed_meta(target: Callable[..., Any], row: Mapping[str, Any]) -> dict[str, Any]:
    """What the adapter records beside an episode -- the arm, the knob and level, the scenario
    and task ids, the pin record, and the calls the policy actually made.

    Prove's public verbs do not print a stored episode's `meta`, and `inspect` gives the way
    round that: an episode's cfg and seed, and the target to call with them. A scripted episode
    is a function of those two, so calling the target again is the stored episode, `meta`
    included.
    """
    return dict(target(row["config"], seed=int(row["seed"])).meta)


class _Parser(argparse.ArgumentParser):
    """A command-line mistake is one line on stderr, and exit 2."""

    def error(self, message: str) -> NoReturn:
        self.exit(2, f"error: {message}\n")


_DESCRIPTION = """\
Run the depth knob's arms through Prove, end to end, with the scripted reference policy in
place of a model: write a pre-registration, a registry module and a sweep spec, run three
sweeps, read their episodes back and compare two of them. Every episode should pass. It needs
the prove extra, calls no model and opens no connection."""


def _refuse(sentence: str, following: str) -> NoReturn:
    print(f"error: {sentence}", file=sys.stderr)
    print(f"  next: {following}", file=sys.stderr, flush=True)
    raise SystemExit(1)


def _need_tokenizer() -> None:
    """Refuse a run whose tokenizer file is absent or not the right file, in the words the
    commands use, naming the command that fetches it."""
    from poisson_tasks.providers import environment_report

    report = environment_report()
    if report.tokenizer == "present":
        return
    what = "is not in this environment" if report.tokenizer == "missing" else (
        "in this environment is not the file the tokenizer needs")
    _refuse(f"the tokenizer file {what} ({report.tokenizer_path})", FETCH_LINE)


def build_parser(prog: str, default_store: pathlib.Path | None = None) -> argparse.ArgumentParser:
    common: dict[str, Any] = {"formatter_class": argparse.RawDescriptionHelpFormatter}
    if "color" in inspect.signature(argparse.ArgumentParser.__init__).parameters:
        common["color"] = False  # Python 3.14 and later: help reads as on 3.13
    parser = _Parser(prog=prog, description=_DESCRIPTION, **common)
    shown = DEFAULT_STORE if default_store is None else str(default_store)
    parser.add_argument(
        "--store", type=pathlib.Path, metavar="DIR",
        default=pathlib.Path(DEFAULT_STORE) if default_store is None else default_store,
        help=f"the folder the example writes its files and Prove's store under (default: {shown})",
    )
    return parser


def main(argv: Sequence[str] | None = None, *, default_store: pathlib.Path | None = None,
         prog: str | None = None) -> None:
    """Run the example on `argv` (the process's own arguments by default). `default_store` is
    where it writes without `--store`: `./example-store` unless a caller keeps its own."""
    parser = build_parser(prog or "python -m poisson_tasks.prove_example", default_store)
    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    # The adapter imports Prove first and then the task module, which reads the tokenizer file:
    # without Prove the refusal is Prove's whether or not the file is there.
    try:
        from poisson_tasks.adapter import load_registry
    except ModuleNotFoundError:
        _refuse("Prove is not installed, and this example runs it", EXTRA_LINE)
    except (FileNotFoundError, ValueError):
        _need_tokenizer()
        raise
    out: pathlib.Path = args.store
    out.mkdir(parents=True, exist_ok=True)

    registration = out / "registration.toml"
    registration.write_text(registration_text())
    digest = hashlib.sha256(registration.read_bytes()).hexdigest()
    print(f"registration {registration}\n  sha256 {digest}")
    print("  " + registration_text().replace("\n", "\n  ").rstrip())

    (out / "registry.py").write_text(registry_text(registration, digest))

    registry = load_registry(registration, sha256=digest)
    print(f"\nregistry: slack {registry.slack}, horizon {registry.horizon}")
    print(f"  targets: {', '.join(sorted(registry.targets))}")

    spec = out / "sweep.toml"
    spec.write_text(sweep_text(registry.horizon))

    store = out / "runs"
    run_ids: dict[str, str] = {}
    for arm in ARMS:
        # The target name is the policy, then the arm id with every run of
        # non-alphanumeric characters collapsed to one underscore: `--target module:attr`
        # will not take a colon or a plus in an attribute name.
        target = "reference_" + re.sub(r"[^0-9A-Za-z]+", "_", arm_id(arm))
        print(f"\n--- poisson-prove sweep --target registry:{target} ---")
        run_id = sweep(store, spec, f"registry:{target}")
        rows = episodes(store, run_id)
        labels: dict[str, int] = {}
        for row in rows:
            label = str(row["outcome"])
            labels[label] = labels.get(label, 0) + 1
        print(f"  run_id   {run_id}")
        print(f"  episodes {len(rows)}  outcomes {labels}")
        for row in rows[:3]:
            meta = replayed_meta(registry.targets[target], row)
            print(f"    seed {row['seed']:>10}  t={row['t']}  {row['outcome']:<10} "
                  f"arm {meta['arm_id']}  {meta['sampled_calls']} calls")
        print(f"    ... {len(rows) - 3} more")
        run_ids[arm_id(arm)] = run_id

    # `poisson-prove diff` is how a knob is read: the same seeds under two arms. `--event` is
    # needed here because every episode passed, so there is no failure event for Prove
    # to infer. The number worth reading is `truncated`, and it should be 0: N17 is the claim
    # that the declared horizon cuts no arm of this registration short, and this is where it
    # is measured rather than asserted. `--json` carries it in every Prove the extra allows,
    # so this reads the document and prints that number and the verdict.
    print("\n--- poisson-prove diff: depth:d1 against depth:d3 (head) ---")
    diff = prove(store, "diff", run_ids["depth:d1"], run_ids["depth:d3"], "--event", PASSED,
                 "--json")
    if diff.returncode != 0:
        raise SystemExit(f"poisson-prove diff exited {diff.returncode}\n{diff.stderr}")
    compared = json.loads(diff.stdout)
    print(f"  {compared['verdict']}  {compared['sentence']}")
    print(f"  truncated {compared['truncated']}  (episodes the horizon cut short)")
    print("  ... (run the command yourself, without --json, for the report)")

    # Prove names a sweep file by where the reader stands, so the commands run from its folder:
    # there the `next:` line `inspect` ends with, which calls one episode again, runs as printed.
    print(f"\nthe store is at {store}.")
    print("\nto look at the episodes, and call one again with the `next:` line this ends with:")
    print(f"  cd {shlex.quote(str(out))}")
    print(f"  poisson-prove --store {store.name} inspect {run_ids['depth:d3']} --event passed")
    print("\nto compare an agent before and after a change, with Trace "
          "(another example, with runs of its own):")
    print(f"  {TRACE_PAGE}")


if __name__ == "__main__":
    main()
