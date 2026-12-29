# Before a run: what it costs, and what it changes on your machine

What a first run spends, what it writes outside the folder you work in, what it changes about
your shell's limits, and what it sends over the network. The [README](../README.md) has the
short version; this page has every item.

## Money

`run` prints its estimate before it asks, and the estimate names where it comes from (a
published card, scaled to your plan). A first look is 30 episodes against `gpt-6-luna`: about
three cents. The model runs with no reasoning, since OpenAI takes its tool calls at no other
effort on the interface a run uses ([config.md](config.md#decoding)).

Every run has a finite cap, by default the larger of $1.00 and twice the estimate, rounded up
to a whole dollar. The cap is checked on measured usage, so a run can pass it by at most what
the calls already in flight cost. [config.md](config.md) has the cap's settings.

One charge is in neither the estimate nor the cap: OpenAI's cache writes, on GPT-5.6 and later,
`gpt-6-luna` among them. They can put OpenAI's bill at most 25% above the figure or the cap. The plan
says so in a `cache` line, and [config.md](config.md#modelprice) says how to have the cap
cover them.

## What gets written outside your folder

`init` and `run` write only to the folder you work in (`tasks.toml`, `runs/`, `tasks/`), apart
from the following, which the first run does once or on every run.

### The tokenizer file

The tokenizer file, 3.6 MB, is fetched once from openaipublic.blob.core.windows.net into the
installed package. It is not shipped with the package; `poisson-tasks doctor --fix --yes` fetches
it too, without a question. The file goes inside the installed package, so an install that is
read-only afterwards fetches it once, at install time, with
`python -m poisson_tasks.fetch_encoding`. Where the file cannot be fetched, or the folder cannot be
written, that command says why in one line and exits 1.

### uv, for the harness

On every run, the first episode runs the harness's setup.

- With uv 0.6.10 or later already on your `PATH` (or in `~/.local/bin`, which the setup looks
  in first), the installer is not fetched and your uv is left as it is.
- Without one, uv's installer from astral.sh puts `uv` and `uvx` in `~/.local/bin` (and its
  receipt in `~/.config/uv`), replacing an older uv there.
- Either way, four packages and their dependencies come from PyPI into uv's cache.
- A run's harness installs no package released after 2026-11-30 12:00 UTC; setting
  `UV_EXCLUDE_NEWER` yourself overrides that cutoff.
- `run` sets `UV_NO_MODIFY_PATH=1` so the installer does not edit your shell start-up files.

The plan prints this in its `harness` line, and so does `doctor`:

<!-- docs-check: run -->
```bash
poisson-tasks doctor --offline | grep harness
```

<!-- docs-check: output -->
```
  harness    ok      each run's first episode sets up uv with astral.sh's installer unless uv 0.6.10 or later is already on your PATH, and fetches four packages and their dependencies from PyPI
```

### verifiers and uv's leftovers

- verifiers' cache, in `~/.cache/verifiers`;
- one `/tmp/vf-port-<hex>` file per episode, which verifiers leaves behind;
- one empty `uv-<16 hex>.lock` file in the temporary folder, which uv writes for the harness's
  script environment and keeps.

## Your limit on open files

For its own length, `run` raises its process's limit on open files as far as your hard limit
allows (macOS starts a shell at 256, and a run of 128 episodes at once needs up to 704). It
changes nothing outside that process. When the hard limit is too low it refuses before it
starts, in one line saying how to raise it.

Your shell's soft and hard limits are:

<!-- docs-check: run -->
```bash
ulimit -Sn; ulimit -Hn
```

## Commands verifiers installs

A run needs verifiers, which the `verifiers` extra installs (`pip install
"poisson-tasks[verifiers]"`); `pip install poisson-tasks` alone does not. verifiers installs
commands beside `poisson-tasks`: `eval`, `init`, `debug`, `replay`, `validate`, `gepa` and `vf-*`.
A bare `init` is verifiers' command, not this package's; this package's is `poisson-tasks init`.

verifiers holds `mcp` below 2. In an environment where another package needs `mcp` 2, install the
plain package there, and the extra in an environment of its own
(`uv tool install "poisson-tasks[verifiers]"`). There, every line that offers the extra (a
command's refusal, `doctor`'s harness line) gives that command, not the `pip` one.

## The versions it was tested with

Only `tiktoken` and the extra's `verifiers` are pinned, so an install takes the newest release of
everything else that the package allows, which can be newer than what a release was tested with.
Each release carries the exact versions its tests passed on, in two files at its tag on GitHub:
`constraints.txt` for the install with the `verifiers` extra, and `constraints-plain.txt` for the
plain install, tested beside `mcp` 2. To install those and no others, save the file and give it
to pip:

<!-- docs-check: skip reason="installs the published package from PyPI with a release's constraints file" -->
```bash
pip install "poisson-tasks[verifiers]" -c constraints.txt
pip install poisson-tasks -c constraints-plain.txt
```

A package the install does not need is not installed by the file. The `prove` extra is not in it:
Prove is tested on every published release, so it installs as the extra allows.

## What goes over the network

A run sends your key to your model's endpoint and nowhere else, and uploads nothing: it runs
verifiers with `push` off. Generating tasks, `generate`, `verify`, `export`, `card` and
`doctor --offline` open no connection to a model.
