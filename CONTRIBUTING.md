# Contributing to Poisson Tasks

This page is for working on the package itself: cloning it, running its tests, and the few rules the repository keeps. If you only want to use it, [the README](README.md) is the page for that.

## How to help

Anyone can open an [issue](https://github.com/poisson-labs/tasks/issues): a bug, a question or an idea. Pull requests come from invited collaborators. To help, open an issue first.

## Set up a checkout

Python 3.11 to 3.13 on macOS or Linux. From a clone:

<!-- docs-check: skip reason="clones the repository and installs the checkout; the job installs the wheel built from the commit" -->
```bash
git clone https://github.com/poisson-labs/tasks.git
cd tasks

python3.11 -m venv .venv
.venv/bin/pip install -e ".[dev,verifiers]"
.venv/bin/python -m poisson_tasks.fetch_encoding
```

The `verifiers` extra is what runs a model, and most of the suite needs it. To install the versions
the suite is tested with, the ones CI's jobs without Prove use, add `-c constraints.txt` to the
install. `constraints.txt` pins every package that install brings, at the version the whole suite
last passed on; its header says how it is made again. The package's own dependencies keep floors
and two pins (`tiktoken`, and `verifiers` in its extra), and one ceiling (`renderers`, which
`verifiers` 0.5.2 does not load beside from 0.5.0 on), and CI's jobs with Prove
install without the file, so a new release of a dependency is met there first.

The plain install, without verifiers, is tested too, beside the `mcp` 2 a package such as the lab
needs. Its venv takes `-e ".[dev]"` with `mcp>=2.3,<3`, `openai>=3.59`, `anthropic>=2.14` and
`poisson-prove>=0.5.0`, and `-c constraints-plain.txt`, which pins that environment's versions the
same way. There, the tests that need verifiers are skipped with the reason "needs the verifiers
extra": they are listed in [`tests/needs_verifiers.txt`](tests/needs_verifiers.txt), one node id or
test file a line, and a listed test that passes without verifiers fails the run, so the list stays
exact ([`tests/lr_lanes.py`](tests/lr_lanes.py) reads it).

The last step fetches the o200k_base encoding file, about 3.6 MB, once. It is not shipped in this repository or in the distribution; [`NOTICE`](NOTICE) records why and what was checked. Generating tasks touches nothing else on the network, and the tokenizer never does.

## Run the tests

<!-- docs-check: skip reason="runs the whole test suite, which needs the checkout and PyPI" -->
```bash
.venv/bin/python -m pytest -q
```

Run it from the repository root. A bare `pytest` collects the same tests: `pyproject.toml` puts the root on the import path, which the tests that import one another need.

The suite needs the network: every test that runs an episode through the `null` harness needs PyPI and astral.sh, because the `verifiers` wheel installs `uv` and the harness's dependencies before each episode ([`tests/conftest.py`](tests/conftest.py) says how). Those tests skip when `uv` is missing, and the CI jobs install it. A run that starts from a background job should leave `SIGINT` at its default.

At 0.7.1 the suite is 10,846 tests: 9,827 pass and 1,019 skip with `pip install -e ".[dev,verifiers]"` on a checkout without Prove (counted by the whole-suite workflow on GitHub). Of the skipped ones, 936 need Prove (the adapter's, the bridge between the two scorers, the export of two test runs to Prove, and two runs of the Prove example); the other 83 are 59 tests of the plain install, 22 checks of the built wheel and its resolves, the wheel gate's test that reads today's PyPI, and the test that counts the whole suite, which it does only where every file is collected. The wheel checks run when `POISSON_TASKS_WHEEL` and `POISSON_TASKS_WHEEL_VENVS` name them ([`tests/test_lr_lanes.py`](tests/test_lr_lanes.py) says how); each says why. The Prove tests run with that extra installed too, `pip install -e ".[dev,verifiers,prove]"`, which brings `poisson-prove` from PyPI. [docs/prove.md](docs/prove.md) shows how.

At 0.7.1 the suite is 9,987 tests: 8,074 pass and 1,913 skip on the plain install beside `mcp` 2 (counted by the whole-suite workflow on GitHub). Of the skipped ones, 1,889 need the verifiers extra (1,864 tests, and 25 files that cannot be imported without it, each counted once), 22 check the built wheel and its resolves, one is the wheel gate's test that reads today's PyPI, and one counts the whole suite, which it does only where every file is collected.

Type checks and lint, which CI runs too:

<!-- docs-check: skip reason="needs the dev tools of a checkout" -->
```bash
.venv/bin/mypy               # strict, over src/
.venv/bin/mypy --strict src
.venv/bin/ruff check .
```

## The test files are frozen

Each module was built against tests written before it, and the suite is not edited to suit a build. Comments and docstrings in a test file may be corrected; assertions may not. A frozen test that looks wrong is a question for the maintainers, not an edit. When the maintainers rule that a frozen test must change (a docs page added, a literal that named a version), the change is its own commit, says which test and why, and the test's docstring says it was retrofitted and for what; 0.1.0, 0.2.1 and the docs rewrite after it each carried one. [`tests/conftest.py`](tests/conftest.py) is outside that freeze and holds the skip for the tests that need Prove.

The generator's three source files (`tasks.py`, `surface.py` and `knobs.py`) are frozen until the published cards are measured again: their bytes are in the generator hash, so an edit moves every task id and makes both published cards stale. They were changed by ruling for 0.3.0, to add the three transport-fault knobs (every task id moved and no built-in task's content did), again for 0.4.0, to add the two bad-data knobs (every task id moved again, and no other built-in task's content did), and again for 0.5.0, to fix what a spread task's answers say when they hold no part of the entry code (every task id moved again, and only the spread tasks' content did), and are frozen again at the new hash, which `tests/test_frozen_generator.py` holds; the own-tools generator's hash moved with them all three times and is held by `tests/test_o2b_kept.py`, the content of the two bad-data knobs' tasks by `tests/test_bd_kept.py`, and that 0.5.0 moved no other knob's tasks by `tests/test_g4_kept.py`. `engine.py` and the vocabulary table do not change either. What a run records about what produced it is computed in `provenance.py`, which no module in either generator's hash imports, so recording it moves no task. A test regenerates the 840 tasks of each published card, and every knob's kept tasks, and compares them with the recorded ones; it is the first thing to run after touching anything near them.

## Build the wheel

The wheel is built with hatchling from the working tree, and a test builds it and reads its file list. It ships the `poisson-tasks` command, the package's marker for type checkers (`py.typed`), the knob probe's table (`knob_status.json`) and the two published cards (`poisson_tasks/cards/`, mapped from the repository's `calibration/` folder). It does not ship the tokenizer file, the examples, the sets or the tests.

<!-- docs-check: skip reason="builds the wheel from a checkout" -->
```bash
.venv/bin/pip wheel . --no-deps --wheel-dir dist
```

## The docs are checked

Every fenced `bash`, `console` and `python` block in the README, in `docs/`, in each set's README and in this file carries a marker on the line before it, and a test fails when one does not. The markers say how each block is checked. A test holds that every marker is well formed and sits on a block. A test runs each command's `--help` and compares it with the help blocks in `docs/commands.md`, and one compares the settings file `init` writes with the TOML block in `docs/config.md`. [`scripts/docs_blocks.py`](scripts/docs_blocks.py) runs every `run` block of the README, `docs/` and the README of each set in `sets/` from the wheel built from the commit, each page in a folder of its own with a HOME of its own and its blocks in file order (a set's README in a copy of the set's folder), and compares each output block with what the block before it printed. CI runs it on every pull request and every push to main, in the fast lane's job without Prove. A marker is a comment:

```text
<!-- docs-check: run -->                           run it; it must exit 0
<!-- docs-check: run exit=N -->                    run it; it must exit N (a documented refusal)
<!-- docs-check: run tty answers="1,,,y" -->       run it on a pseudo-terminal, typing the answers
<!-- docs-check: run fixture -->                   a block that would cost money: run it against the
                                                   fixture model, with a made-up key
<!-- docs-check: run fixture env="MODEL,MODEL_BASE_URL,MODEL_API_KEY" -->
                                                   the same, for a block that reads its own variables
<!-- docs-check: output -->                        the block after a run block is its expected output;
                                                   "…" in a line matches any run of characters
<!-- docs-check: skip reason="..." -->             a block that cannot run in CI, with the reason
```

Write a value that varies (a path, a duration, a date) as `…` in the output block, so the page says honestly what varies.

To run the blocks yourself, install a wheel built from your tree in a venv of its own and point the script at it. It runs on the checkout's venv, since it reads the blocks with the marker test's own parser, and puts the checkout's tokenizer file into the wheel's venv when it is not there. The export page's `uv run vf-run` needs `uv` on the PATH and PyPI.

<!-- docs-check: skip reason="builds and installs a wheel from a checkout, then runs the docs' own blocks" -->
```bash
.venv/bin/pip wheel . --no-deps --wheel-dir dist
python3.11 -m venv <wheel venv>
<wheel venv>/bin/pip install dist/poisson_tasks-*.whl
.venv/bin/python scripts/docs_blocks.py --venv <wheel venv>
```

It prints each block's exit and each output block's lines that differ, and exits 1 when any block did not hold. A block that needs Prove (the packaged example, `python -m poisson_tasks.prove_example`, or `export --to prove`) runs when the wheel's venv holds Prove, as CI's plain-install job's does, and is listed and not run when it does not.

## Words in the docs

The README, `docs/` (but the three standards, `repo-hygiene.md`, `cli-look.md` and `releasing.md`) and `CHANGELOG.md` are for users. They carry no internal identifiers, no decision ids and no names of work sessions; "knob", "arm" and "level" are each explained where they first appear, and a number is shown with its unit. The pin ledger's row ids (`N1` to `N36`) appear only beside their names. A test reads the files with the same pattern the card text is held to.

## Notes for maintainers

**The vocabulary and the tool names.** No record-id word is a substring of any tool name the generator makes. The two 256-word lists are checked against the 112 names of the mock domain's own table, and the larger blocks the newer knobs make hold the same (896 distinct names at every knob's top level over forty seeds, checked by hand on 2026-10-26), though the test covers the 112. It was not always so: an earlier vocabulary carried six words that some tool name contains, and four of them (`city`, `disc`, `grad`, `port`) made pin-ledger row N7, which compares the prompt's words with the tool names, refuse a decoy-tools contrast that held the `r14` arm, the one level whose block keeps no read tool at all. The row is measured by substring over the user instruction's tokens, the record id is in the instruction, and the id is an injective function of the task seed, so a seed whose first word was one of the four had no way out. Depth was unaffected at every level. The current vocabulary draws the lists disjoint from every tool name.

**The export's tool server.** `ExportTask.toolsets(config)` returns a fresh `DomainToolset` on every call, because tool servers are launched per rollout and two rollouts of one task must not share a record or a counter. `setup_task` builds the engine state from the task data, `seq_start` included, which is why a depth control's first live observation is not numbered 1. The advertised block is the bundle's as written; `mcp`'s server class would otherwise derive a schema of its own from the body's signature. A call that fails its own schema still reaches the engine, because the engine is total and numbers every call: a call refused before the body would leave the live counter trailing a replay of the same calls. The module runs as `__main__` (`python -m poisson_tasks.export`), which is how verifiers launches a task-scoped tool server as a child process.

## Commits and history

Commits are signed and have plain, human-written messages. Devlogs and working notes live outside the repository. [`docs/repo-hygiene.md`](docs/repo-hygiene.md) is the lab's standard for what a public repository holds and never holds, [`docs/cli-look.md`](docs/cli-look.md) is the look every command of the lab's tools keeps (until the suite keeps one copy of it, in Prove), and [`docs/releasing.md`](docs/releasing.md) is the checklist every release follows.
