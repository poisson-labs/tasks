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
to a whole dollar. The cap is checked on measured usage, so a run can pass it by what the calls
already in flight cost, and by calls that broke off before the endpoint said what they used: those
cannot be counted, and `run` says how many there were. [config.md](config.md) has the cap's
settings.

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
- Without one, uv's installer from astral.sh puts `uv` and `uvx` in `~/.local/bin`, replacing an
  older uv there.
- Either way, six packages and their dependencies come from PyPI, into the folder `UV_CACHE_DIR`
  names when you set one, and otherwise into a cache verifiers keeps for the harness,
  `~/.cache/verifiers/runtimes/scripts/.uv-cache`.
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
  harness    ok      each run's first episode sets up uv with astral.sh's installer unless uv 0.6.10 or later is already on your PATH, and fetches six packages and their dependencies from PyPI
```

### verifiers and uv's leftovers

- verifiers' cache, in `~/.cache/verifiers`, with the harness's packages in
  `runtimes/scripts/.uv-cache` unless you set `UV_CACHE_DIR`;
- one empty `uv-<16 hex>.lock` file in the temporary folder, which uv writes for the harness's
  script environment and keeps.

While an episode runs, its prompt and a port file sit in your temporary folder (`TMPDIR`, or `/tmp`
without one); they are removed when it ends.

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
three commands beside `poisson-tasks`: `vf-run`, `vf-debug` and `vf-validate`.

verifiers needs exactly `mcp` 2.2.0, and `openai` below 3. In an environment where another package
needs another `mcp`, or `openai` 3, install the plain package there, and the extra in an environment
of its own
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

## What your endpoint has to do

`run` asks for every answer as a stream, so each request carries `stream` and `stream_options`.
Your endpoint has to take the two, and then do one of these:

- stream the answer and end it with `data: [DONE]`, as OpenAI's own does;
- send the answer whole, as one JSON document. This works under `poisson-tasks run`, and not under
  verifiers' own `vf-run` or a trainer, which read only a stream.

Where an endpoint refuses the two fields, or ends a stream without `data: [DONE]`, every call fails.

## What goes over the network

A run sends your key to your model's endpoint and nowhere else, and uploads nothing. Generating
tasks, `generate`, `verify`, `export`, `card` and `doctor --offline` open no connection to a
model.
