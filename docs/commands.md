# The commands

`poisson-tasks` is one command with ten verbs: `init`, `generate`, `run`, `card`, `verify`, `serve`, `test`, `export`, `holdout` and `doctor`. `python -m poisson_tasks` is the same command. This page gives each verb's help as it prints, and what the help does not say: what the verb writes, what it refuses, and how it ends.

Every verb takes `--config PATH` (the settings file; `tasks.toml` in the current folder by default), `--json`, `--plain` and `--debug`. Options may come before or after the verb, and an abbreviated option is refused. The settings file is described in [config.md](config.md).

## How a command ends

The first line a verb prints on standard output is a verdict line: a word, two spaces and a sentence (`ok  card for gpt-5-nano-2025-08-07: ...`). Detail follows, and the last line, when there is an obvious next step, is `next: <the command>`. A problem is an `error:` line on standard error that says what to do, followed by a `next:` line when there is a command to run; an unexpected failure prints one line that names a log file, and the traceback goes to that file (`--debug` prints it too).

| code | meaning |
|---|---|
| 0 | Done: the result is printed, whatever it says. |
| 1 | Refused: nothing was spent. Nothing was written either, except in two cases: `card` on a run whose card the gates refuse writes the attempts' records, `card/episodes.jsonl`; and `init` keeps the tokenizer file it fetched and the `tools.mcp.json` that `--mcp-command` listed before it refused. |
| 2 | The command line is wrong. |
| 3 | Stopped or failed after work started; what was kept is printed. |
| 4 | A check you asked for did not pass: `verify` did not give `passed`, `test`'s gate was not met, `holdout --check` found a difference, `doctor` found the environment not ready, `card --check` or `card --published` found a card that does not rebuild. |
| 130 | Interrupted with Ctrl-C. |

`--json` prints the result as one JSON document on standard output (its first key, `schema`, names the document), with the same exit code. A refusal (exit 1) prints the command's document with the verdict `refused`, its `sentence` the `error:` line's and its `next` the `next:` lines; an unexpected failure (exit 3) prints the command's document with the verdict `stopped`, its `sentence` the `error:` line's, which names the log file; a wrong command line (exit 2) prints nothing on standard output. Errors stay on standard error, in text.

A tool file that is broken JSON or YAML is refused with the line and the column where it breaks:

<!-- docs-check: run exit=1 -->
```bash
cat > broken.json <<'EOF'
[
  {"name": "get_order" "description": "Look up one order by its id."}
]
EOF
poisson-tasks init --yes --own-file broken.json 2>&1
```
<!-- docs-check: output -->
```
error: broken.json: not JSON at line 2, column 24: a comma is missing before this
```

A misspelled option is refused with the closest one there is:

<!-- docs-check: run exit=2 -->
```bash
poisson-tasks test --agnt 'python my_agent.py' 2>&1
```
<!-- docs-check: output -->
```
error: --agnt is not an option of poisson-tasks test; did you mean --agent?
```

## Two renderings

Every result is drawn one of two ways. The pretty rendering uses colour and a live display, and runs only when both standard output and standard error are terminals, `NO_COLOR` is unset or empty, `CI` is unset, `TERM` is not `dumb`, standard output is UTF-8, and neither `--json` nor `--plain` was given. Everywhere else, and always when you ask with `--plain`, the plain rendering runs: text only, the same facts in the same order. This page shows the plain rendering.

## poisson-tasks

<!-- docs-check: run -->
```bash
poisson-tasks --help
```
<!-- docs-check: output -->
```
usage: poisson-tasks [-h] [--version] [--config PATH] [--json] [--plain]
                     [--debug]
                     command ...

Generates seeded tasks and simulated tools from your OpenAI tools file, MCP
tool list or OpenAPI spec.

options:
  -h, --help     show this help message and exit
  --version      print the version of this package, verifiers and Python, and
                 exit
  --config PATH  the settings file to read, or to write (default:
                 ./tasks.toml)
  --json         print the result as one JSON document on stdout (default:
                 text)
  --plain        the plain style, text only, even on a terminal (default:
                 pretty on a terminal, plain in a pipe, under NO_COLOR or CI,
                 or with --json)
  --debug        on an unexpected failure, print the traceback as well as
                 writing it to the log (default: the log only)

commands:
  command
    init         ask what to test and write tasks.toml; spends nothing
    generate     make the plan's tasks with no model and no network, or show
                 one
    run          show the plan and its cost, ask, then run the tasks against
                 the model
    card         what each level was worth, from a run
    verify       judge an answer with the task's own verifier, with no model
    serve        serve one task's simulated tools over MCP to your own agent
    test         run your own agent on every task and gate on how many pass
    export       write the configs another runner reads, or two finished runs
                 to compare
    holdout      write down which tasks are held out, or check that file or a
                 training log
    doctor       say whether this environment is ready, and what to do if not

examples:
  poisson-tasks             on a terminal, with no command: a guided session
  poisson-tasks init        answer a few questions; writes tasks.toml and spends nothing
  poisson-tasks run         show the plan and its cost, ask, then run
  poisson-tasks card        what each level was worth to the model
  poisson-tasks run --help  one command's flags, defaults and examples

exit codes:
  0    done: the result is printed, whatever it says
  1    refused: nothing was spent; nothing was written, except a refused
       card's records and the files init fetched or listed first
  2    the command line is wrong
  3    stopped or failed after work started; what was kept is printed
  4    a check you asked for did not pass
  130  interrupted
```

`--version` prints one line and exits 0: the package's name and version, then the version of verifiers it runs on and Python's, `poisson-tasks 0.7.2 (verifiers 0.3.1, Python 3.13.13)`, or, on an install without the `verifiers` extra, `poisson-tasks 0.7.2 (verifiers not installed, Python 3.13.13)`. It reads no settings file and opens no connection.

## What needs the verifiers extra

`pip install poisson-tasks` makes tasks, checks them and reads cards, once `poisson-tasks doctor --fix --yes` or `init` has fetched the tokenizer file: `init`, `generate`, `verify`, `serve`, `test`, `holdout`, `card --published`, `card --check`, `card --page`, `doctor` and the guided session's own steps work on it. Running a model needs verifiers, which the `verifiers` extra installs (`pip install "poisson-tasks[verifiers]"`): `run`, `export --to verifiers`, a card made from a run's traces (`card RUN`, and `card --page RUN`), and `verify --transcript` on a row of a verifiers `traces.jsonl`. Without it each of these stops before a key is read, a folder is made or a model is called, and exits 1:

```
error: run needs verifiers, which this install does not have
  next: pip install "poisson-tasks[verifiers]"
```

With `--json` it prints the command's document with the verdict `refused`. The guided session shows the same two lines and stays open; so does its `replies` view, which reads a run's traces. verifiers holds `mcp` below 2, so in an environment where another package needs `mcp` 2, install the plain package there and the extra in an environment of its own (`uv tool install "poisson-tasks[verifiers]"`). In such an environment the `next:` line is that command, and the `error:` line says why:

```
error: run needs verifiers, which this install does not have; it installs in an environment of its own: verifiers needs mcp below 2, and this environment needs mcp 2
  next: uv tool install "poisson-tasks[verifiers]"
```

`doctor`'s harness line, the calibration driver and the import error of `poisson_tasks.export` give the same command there.

The package is supported on Python 3.11 to 3.13. On Python 3.14 the plain install installs and everything in the first sentence above works, but verifiers does not install there, so the extra adds nothing and `run`, `export --to verifiers` and a card from a run's traces need an environment on Python 3.11 to 3.13. Each says so, with the command that makes one:

```
error: run needs verifiers, which does not install on Python 3.14
  next: uv tool install --python 3.13 "poisson-tasks[verifiers]"
```

## The guided session

`poisson-tasks` with no command, on a terminal (standard input, output and error all terminals, `CI` unset, no `--json`), opens a guided session and stays open. It may carry `--config PATH`, `--plain` and `--debug`. Anywhere else, in a pipe, with standard input redirected, under `CI` or with `--json`, a bare command is a usage error, exit 2, whose line names the session and ends with `next: <the folder's first step>` as a command.

The session opens with its banner, then one of two screens:

- **with no `tasks.toml` at the config path, the run-through**, five steps in order, each a verb: set up (`init`'s dialogue, which first asks what to test, a model on the built-in tasks or on your own tools), one task (`generate --show`), the run (`run`, with its plan, cost and `Start? [y/N]`), the card (`card`), and what next. A no at the run's question, or Ctrl-C inside any step, ends the run-through on the home screen for whatever is now on disk;
- **otherwise, the home screen**: a status block read from the folder alone (the settings in words, the key's variable and whether it is set, the environment, each run with its episodes kept of total, dollars and card, on your own tools how the newest run of `test` went, the latest card's levels), then `next`, at most five numbered steps for the folder's state.

The prompt takes a step's number (Enter is step 1) or a word: `run`, `again`, `card`, `more`, `replies`, `test`, `task`, `verify`, `runs`, `settings`, `setup`, `flow`, `export`, `check`, `home`, `help` and `quit`. A word may take one argument: `card 2` is the second run listed, `task 3` the third task of the first arm, `task d3` the first task of the arm whose id ends `d3`. `replies` takes two: `replies 2 d3` lists the episodes of that arm in the second run listed, and `replies d3` those of the newest run. On your own tools `test` asks for the command that runs your agent, with the last one as the answer Enter gives; `test CMD` runs that one. Tab completes a word; `help` lists them.

Every action is the command line of a verb other than `serve`, run through the same parser and verb as the command, so what it writes is byte for byte what that command writes from a shell; under its result the session prints `same as  <the command>`, dim. The exception is reading a card that is built: `card`, and the step that offers it, draw the run's `card/card.md` as it stands, run no verb and write nothing, so they print no `same as`; a run with no card has one built by `card`, and a card the run has gone on from (it was made from what ran, and the run has finished since) is built again, with `--force`. Tasks calls no model until you answer yes at `run`'s own question, and the session never passes `--yes` to `run`. `test` asks no such question: it starts your agent as soon as you have named its command, so an agent that calls a model spends from then on, and Tasks can neither see nor cap that. The home screen, the card view, `task`, `runs`, `settings`, `replies`, `more` and `flow` open no socket; `check` runs `doctor --offline` and then offers the key check as a step.

Ctrl-C at a question inside a step stops that step as the command does and the session returns to its prompt (in `init`, `tasks.toml` is not written, and a tokenizer file it fetched or a `tools.mcp.json` it listed stays); during a run it is the run's own interrupt, and step 1 is then the resume; at the prompt it clears the line, and twice on an empty line it leaves. `quit` and Ctrl-D leave the same way, and `quit` also leaves at a question inside a step: typed as the answer, or on a menu of the pretty look as the four keys. Leaving at the prompt exits 0. An unexpected failure inside an action is its one `error:` line, and the session stays open; one in the session itself exits 3.

On a terminal with `--plain`, `NO_COLOR` or `TERM=dumb` the session opens in the plain look: numbered menus answered by typing, a plain prompt, no escape sequence, the same facts in the same order. Under `NO_COLOR` the banner is its text alone; with `--plain`, with `TERM=dumb`, or below 26 columns, it is the one line `Poisson Labs  tasks <version>`.

## init

Asks what to test (a model on the built-in tasks, or on your own tools), which model, which environment variable holds its key (it records the variable's name and never the key), what to measure and when to stop, and writes `tasks.toml`; its questions are numbered as asked, and its closing screen points at `doctor --show-command`, which prints the same setup as one command you can run again with no questions. It spends nothing. If the tokenizer file is missing it asks to fetch it first (3.6 MB, once, into the installed package); on your own tools it goes no further without it. It can check your key with one free request, after asking.

The providers are `openai`, `anthropic` (through its OpenAI-compatible endpoint), `ollama`, `vllm` and `openai-compatible` (any endpoint that speaks the OpenAI chat API). Measuring tasks on your own tools, an OpenAI tools file, an MCP tool list or an OpenAPI document, is the first question's second answer, after which `init` asks for the file and a name for your tools before any recipe; [own-tools.md](own-tools.md) describes it. `init --force` keeps the file it replaces as `tasks.toml.bak` and says so.

`init` refuses to replace a `tasks.toml` that is already there unless you pass `--force`, and refuses to ask questions when standard input is not a terminal (pass `--yes` and the answers as options). `--fetch` with `--no-fetch`, and `--check-key` with `--no-check-key`, say opposite things: each pair is refused with exit 2. Ctrl-C at any question leaves `tasks.toml` unwritten; a tokenizer file `init` fetched, or a `tools.mcp.json` that `--mcp-command` listed, stays.

On your own tools, a `not compared` row after `your tools` names the arguments of the plan's tasks in which a wrong value still passes, because the tool file gives them as plain text, and says what makes them compared ([own-tools-reference.md](own-tools-reference.md#what-is-not-compared)). A `not stated` row names those no value can be made up for. With `--json` both are the list [`not_compared`](#machine-outputs), under `tools`. Where no task can be made on your tools at one of the seeds, a `tasks` row gives the reason in their place, and the file is still written: `generate`, `run` and `test` refuse that plan, so choose other seeds. A `never asked` row names the tools that change something and that no task asks for, and says why; with `--json` they are the list [`never_asked`](#machine-outputs).

A setup with no questions, for a script or a second machine:

<!-- docs-check: run -->
```bash
poisson-tasks init --yes --no-check-key --provider openai --recipe first-look --tasks-per-level 10
```
<!-- docs-check: output -->
```
ok  wrote tasks.toml: depth at 1, 3 and 8, 10 tasks each, against gpt-6-luna
  tokenizer       …
  key             …
  decoding        the reasoning effort is "none", so gpt-6-luna runs with no reasoning: OpenAI takes its tool calls on Chat Completions, the interface every run uses, at no other effort
  as one command  poisson-tasks doctor --show-command prints it
next: poisson-tasks run
```

<!-- docs-check: run -->
```bash
poisson-tasks init --help
```
<!-- docs-check: output -->
```
usage: poisson-tasks init [-h] [--config PATH] [--json] [--plain] [--debug]
                          [--yes] [--force] [--fetch] [--no-fetch]
                          [--check-key] [--no-check-key] [--provider NAME]
                          [--model TEXT] [--base-url URL] [--api-key-env TEXT]
                          [--allow-plain-http-key] [--price I,C,O]
                          [--price-read-on DATE] [--no-price] [--recipe NAME]
                          [--measure NAME] [--knob NAME] [--levels L,L,…]
                          [--dial DIAL=L,L] [--controls] [--no-controls]
                          [--strictness NAME] [--tasks-per-level N]
                          [--seeds S,S-S,…] [--split NAME] [--attempts N]
                          [--generator-version TEXT] [--temperature X]
                          [--top-p X] [--reasoning-effort TEXT]
                          [--max-tokens N] [--spend-cap X] [--token-cap N]
                          [--max-model-calls N] [--concurrency N]
                          [--runs-dir TEXT] [--tasks-dir TEXT]
                          [--own-file PATH] [--own-format NAME]
                          [--own-name NAME] [--own-read TOOL]
                          [--own-write TOOL] [--own-intent TOOL=TEXT]
                          [--own-flow FROM.FIELD:TO.PARAM] [--mcp-command CMD]

A guided setup. It asks what to test (a model on the built-in tasks, or on
your own tools), which model, which environment variable holds its key (it
records the variable's name, never the key), what to measure and when to stop,
then writes tasks.toml; doctor --show-command prints the same setup as one
command. It fetches the tokenizer file first if it is missing. It spends
nothing.

options:
  -h, --help            show this help message and exit
  --config PATH         the settings file to read, or to write (default:
                        ./tasks.toml)
  --json                print the result as one JSON document on stdout
                        (default: text)
  --plain               the plain style, text only, even on a terminal
                        (default: pretty on a terminal, plain in a pipe, under
                        NO_COLOR or CI, or with --json)
  --debug               on an unexpected failure, print the traceback as well
                        as writing it to the log (default: the log only)
  --yes                 no questions: every answer from a flag or its default
                        (default: ask)
  --force               replace an existing settings file (default: refuse)
  --fetch               fetch the tokenizer file if it is missing (default:
                        ask, then fetch)
  --no-fetch            do not fetch the tokenizer file; the file is still
                        written, with no estimate (default: ask, then fetch)
  --check-key           check the key with one free request (default: ask,
                        then check)
  --no-check-key        make no network call (default: ask, then check)
  --provider NAME       the provider: openai, anthropic, ollama, vllm or
                        openai-compatible (default: openai)
  --model TEXT          the model's name, as the provider spells it (default:
                        the preset's; no default for openai-compatible)
  --base-url URL        the endpoint; required for openai-compatible, else the
                        preset's (default: the preset's; no default for
                        openai-compatible)
  --api-key-env TEXT    the variable that holds the key; "" for none (default:
                        the preset's; no default for openai-compatible)
  --allow-plain-http-key
                        send the key over plain http to another machine
                        (default: refuse)
  --price I,C,O         the price, dollars per million tokens: input, cached
                        input, output (default: the price table's, for a model
                        it holds; else none)
  --price-read-on DATE  the date the prices were read, as 2026-09-25 (default:
                        none)
  --no-price            no price: the cap is then in tokens (default: the
                        price table's, for a model it holds; else none)
  --recipe NAME         what to measure: first-look, card or custom, or a
                        recipe your tools reach (default: first-look)
  --measure NAME        an alias of --recipe, kept for one release (default:
                        --recipe's)
  --knob NAME           with --recipe custom: depth, distractor, timeouts,
                        ratelimits or baddata (default: depth)
  --levels L,L,…        with --recipe custom: the levels, comma-separated
                        (default: every level of the knob)
  --dial DIAL=L,L       with --recipe custom, in place of --knob and --levels:
                        DIAL=LEVEL,LEVEL, one dial of a plan of several and
                        its levels; repeatable (default: none)
  --controls            with --recipe custom: add the control arms (default:
                        no control arms)
  --no-controls         with --recipe custom: no control arms (default: no
                        control arms)
  --strictness NAME     with --recipe custom: strict or leaky (default:
                        strict)
  --tasks-per-level N   how many tasks per level (default: 10)
  --seeds S,S-S,…       the tasks' seeds, as 1-300,404, instead of --tasks-
                        per-level (default: none)
  --split NAME          which tasks: eval to test on, or train to train on
                        (default: eval)
  --attempts N          how many attempts at each task (default: 1)
  --generator-version TEXT
                        the label that enters every task id (default: none)
  --temperature X       the decoding's temperature (default: 1.0)
  --top-p X             the decoding's top-p, or "not sent" (default: 1.0)
  --reasoning-effort TEXT
                        the decoding's reasoning effort, or "not sent"
                        (default: low)
  --max-tokens N        the decoding's token limit per reply, or "not sent"
                        (default: 2048)
  --spend-cap X         stop the run once it has spent this many dollars
                        (default: the larger of $1.00 and twice the estimate)
  --token-cap N         stop the run once it has used this many tokens
                        (default: 2,000,000 without a price)
  --max-model-calls N   the model calls allowed per episode (default: 32)
  --concurrency N       how many episodes run at once (default: 8)
  --runs-dir TEXT       where runs are kept (default: runs)
  --tasks-dir TEXT      where generate writes its files (default: tasks)
  --own-file PATH       your own tools: the tool file, an OpenAI tools file,
                        an MCP tool list or an OpenAPI document, beside
                        tasks.toml (default: none)
  --own-format NAME     with --own-file: auto, openai, mcp or openapi
                        (default: auto)
  --own-name NAME       with --own-file: the set's name, shown on the card
                        (default: the file's name)
  --own-read TOOL       with --own-file: a tool whose effect the file does not
                        say is a read; repeatable (default: none)
  --own-write TOOL      with --own-file: a tool whose effect the file does not
                        say is a write; repeatable (default: none)
  --own-intent TOOL=TEXT
                        with --own-file: TOOL=TEXT, what a request says
                        instead of the tool's name; repeatable (default: none)
  --own-flow FROM.FIELD:TO.PARAM
                        with --own-file: FROM.FIELD:TO.PARAM, a value from one
                        tool's output into another's input, which depth and
                        shape need; repeatable (default: none)
  --mcp-command CMD     your own tools from an MCP server: the command that
                        starts it over stdio; it is started once, with your
                        consent (--yes is consent), to list its tools into
                        tools.mcp.json beside tasks.toml, and stopped; the
                        command itself is kept nowhere (default: none)

examples:
  poisson-tasks init
  poisson-tasks init --yes --provider openai --spend-cap 1.00
  poisson-tasks init --force
  poisson-tasks init --yes --recipe custom --knob depth --levels 1,3 --no-check-key
  poisson-tasks init --own-file tools.json --own-flow get_order.order_id:refund_order.order_id
  poisson-tasks init --yes --mcp-command 'python my_server.py'
```

## generate

Makes the plan's tasks with no model and no network, checks the contrast through the pin ledger (the checks that two levels of a knob differ in that knob and in nothing else; see [knobs-and-arms.md](knobs-and-arms.md)), and writes them as files, one file per level, in the form `poisson_tasks.export` reads (JSON Lines, one task per line). Without a settings file it takes `--arm depth:d3` (repeatable), or `--knob` with `--levels`. In a folder set up for your own tools, `--knob` replaces every dial of the settings file for this one command. It refuses to replace files that are already there unless you pass `--force`.

With neither `--arm` nor `--knob` it makes the settings file's plan. `--tasks-per-level`, `--seeds` and `--generator-version` then change that plan for this one command. `--levels`, `--controls` and `--no-controls` are read only with `--knob`, and `--strictness` only with `--knob` or `--arm`: given alone, each is refused with exit 2, since it would change nothing. So are `--levels`, `--controls` and `--no-controls` beside `--arm`, which names each arm whole. `--seeds` and `--tasks-per-level` are two ways to choose the tasks, and the two together are refused. `--controls` and `--no-controls` together are refused too, here and by `init`.

`--print` writes the task lines to standard output instead of files. It cannot be combined with `--json`, which promises one document there: the two together are a command-line mistake, exit 2, refused before anything is read or written. `--show` and `--print` together are refused in the same way, and so is `--out` or `--force` beside either, since neither writes a file.

With `--json`, on training tasks, the document has `split`, `"train"`; on any other it has no such key.

On your own tools the rows `not compared` and `not stated` name the arguments no verdict on these tasks compares, as `init` does, and `--json` has the list as [`not_compared`](#machine-outputs). With `--show` both are about the one task.

With `--show` it prints one task the way a model would see it: the system prompt and the request, the tools and which of them the task needs, the reference solution with what the domain returns for each call, and the verdict on every wrong answer the task ships with. `--task N` picks the task by its place in the plan, counting from 1; `--seed S` picks one by its seed, which must be one the plan holds: a seed outside the plan is refused in one line that names the plan's seeds, or how many it has when there are more than ten. Without `--show`, `--task` and `--seed` are each refused with exit 2, since they would change nothing, and so are the two together. With no `--arm` it shows the plan's first arm's first task and names the other arms in a row of its own. In a folder with a settings file, `--arm` and `--knob`, with `--show` or without, take the settings file's count or seeds, strictness, split and tasks folder, so they make and show the tasks a run of the folder will use; an option beside them, such as `--tasks-per-level`, wins over the file. With no settings file they are ten strict tasks a level, in `./tasks`.

<!-- docs-check: run -->
```bash
poisson-tasks generate --arm depth:d3 --show --task 7 | head -n 13
```
<!-- docs-check: output -->
```
ok  depth:d3 task 7 (seed 394421153): needs 3 tool calls and a reply (4 model calls); a run allows 32 model calls
  task id  …

what the model is shown
  You operate a record ledger through the tools you are given.
  Each tool call returns one fixed-width line: a sequence number, a status word, and a payload.
  A ledger record moves one stage at a time, and each stage tool needs what the stage before it returned.
  Make one tool call per turn, and reply in plain text once the request is satisfied.

  Advance record "building-login-growth-party" of the inventory ledger.
  Stage ladder: review then sample then measure then monitor then compare then bundle then route then label.
  Raise that record through measure, and no further.
  Open with entry code "inform"; each later stage needs what the stage before returned.
```

<!-- docs-check: run -->
```bash
poisson-tasks generate --help
```
<!-- docs-check: output -->
```
usage: poisson-tasks generate [-h] [--config PATH] [--json] [--plain]
                              [--debug] [--arm ID] [--knob NAME]
                              [--levels L,L,…] [--controls] [--no-controls]
                              [--tasks-per-level N] [--seeds S,S-S,…]
                              [--split NAME] [--strictness NAME]
                              [--generator-version V] [--out DIR] [--print]
                              [--show] [--task N] [--seed S] [--force]

Generates the plan's tasks with no model and no network, checks the contrast
through the pin ledger, and writes them as files, one per level, in the form
other runners read. With --show it prints one task the way a model would see
it, with its reference solution and the verdict on every wrong answer it ships
with.

options:
  -h, --help            show this help message and exit
  --config PATH         the settings file to read, or to write (default:
                        ./tasks.toml)
  --json                print the result as one JSON document on stdout
                        (default: text)
  --plain               the plain style, text only, even on a terminal
                        (default: pretty on a terminal, plain in a pipe, under
                        NO_COLOR or CI, or with --json)
  --debug               on an unexpected failure, print the traceback as well
                        as writing it to the log (default: the log only)
  --arm ID              an arm to generate, as depth:d3; repeatable (default:
                        the settings file's plan)
  --knob NAME           instead of --arm: the knob, depth, distractor,
                        timeouts, ratelimits or baddata; on your own tools,
                        any knob the set reaches (default: none)
  --levels L,L,…        with --knob: the levels, comma-separated (default:
                        every level)
  --controls            with --knob: add the control arms (default: no)
  --no-controls         with --knob: no control arms (default: no)
  --tasks-per-level N   how many tasks per level, the published seeds' first N
                        (default: 10, or the settings file's)
  --seeds S,S-S,…       the tasks' seeds, as 1-300,404, instead of --tasks-
                        per-level (default: none)
  --split NAME          which tasks: eval to test on, or train to train on
                        (default: the settings file's, or eval)
  --strictness NAME     strict or leaky (default: strict, or the settings
                        file's)
  --generator-version V
                        the label that enters every task id (default: the
                        package's)
  --out DIR             where the files go (default: the settings file's tasks
                        folder, or ./tasks/)
  --print               write the tasks to stdout as JSON Lines instead of
                        files; not with --json (default: write files)
  --show                print one task in full, with one arm; writes nothing
                        (default: write files)
  --task N              with --show: the task's place in the plan, counting
                        from 1 (default: 1)
  --seed S              with --show: one of the plan's seeds, instead of
                        --task (default: none)
  --force               write over files already there (default: refuse)

examples:
  poisson-tasks generate
  poisson-tasks generate --arm depth:d3 --show --task 7
  poisson-tasks generate --knob depth --levels 1,3 --tasks-per-level 5 --print
```

## run

Reads `tasks.toml`, makes the tasks, checks your key with a free request, prints the plan, asks, and then runs every episode against the model, one arm after another. It needs the `verifiers` extra, and without it stops before anything happens ([What needs the verifiers extra](#what-needs-the-verifiers-extra)). The plan says how many episodes there are, how many model calls to expect and what they will cost, where the estimate comes from, the cap, and what the first episode installs (see [the README](https://github.com/poisson-labs/tasks/blob/main/README.md)). It asks `Start? [y/N]` on standard error; `--yes` skips the question, and without a terminal and without `--yes` it prints the plan and refuses.

The cap is a bound on what the run spends: the run stops once its measured spend plus what it has reserved for the episodes in flight would reach the cap, so it can pass the cap by at most the cost of the calls already in flight. Where the settings hold a price, an answer that reports no usage stops the run, because no cap can be held on it; where it was the last answer there is nothing to stop, and the run is done. Ctrl-C stops dispatching, waits up to ten seconds for the episodes in flight, keeps everything finished and exits 130; run the command again to pick up where it stopped. A second Ctrl-C stops at once, and nothing finished is lost. `--spend-cap` and `--token-cap` change the cap for one run, and raising it resumes the same run. `--again` starts a second run of the same plan in a folder of its own.

How a run ends:

| ends | first line | code |
|---|---|---|
| every episode ran | `done  30 of 30 episodes, $0.011 spent`, then `next: poisson-tasks card` | 0 |
| the cap | `stopped  the spend cap: ...`, then `next: poisson-tasks run --spend-cap ...` | 3 |
| the endpoint reports no usage | `stopped  the endpoint reports no usage, so no spend cap can be held: ...`, then `next: poisson-tasks run` | 3 |
| the provider is out of credit | `stopped  the provider says the account is out of credit ...` | 3 |
| the first five episodes all fail | `stopped  the first 5 episodes all failed before the model answered: ...` | 3 |
| no model call and no finished episode in the first 600 seconds | `stopped  nothing happened: no model call and no finished episode before the start-up watchdog fired; ...` | 3 |
| Ctrl-C | `stopped  interrupted: ... kept`, then `next: poisson-tasks run` | 130 |

A run writes into its folder, `runs/<preset>-<model>/`: `plan.json` (the plan and its hash, by which the folder is found again), `spend.jsonl` (one line for each episode that ended), `run.log`, one folder of traces per arm, and `produced_by.jsonl`, what produced the run, written before its first request: the package and verifiers versions, the generator's hash (and on your own tools the own-tools generator's and your tool file's contract hash), the plan's hash and its seeds. A resume adds a line to it; a run with nothing left to do adds none. `--json` carries the line the run wrote as `produced_by`, or `null`. A folder started with another generator or another tool contract than this install and the file give now holds other tasks, so a resume of it is refused before anything is spent, naming the two hashes: `error: runs/first-look-gpt-5-nano was started with another generator than this install's (b460964dc153 there, 1a2b3c4d5e6f here), so its tasks are not the ones this install makes; finish it with poisson-tasks 0.2.0, or move the folder aside to run the plan from the start`. Another package version alone is not refused. Another verifiers version is: the run is finished with the poisson-tasks that started it. A finished run is read by any later version.

An episode that ran and failed for a reason that is not the model's (an API error, a timeout) is owed again and counted apart; a run of which every episode failed never exits 0. A run that is refused before anything is spent exits 1 with one line: the key is not set or refused, the model is not found, the endpoint cannot be reached, a setting is wrong, OpenAI takes no tool calls from the model at the file's reasoning effort ([config.md](config.md#decoding)), the tokenizer file is missing, or the estimate is above the cap. Where the key is not set, or the estimate is above the cap, the plan and its cost are printed first. A run that has every episode sends nothing, so it says that it is done with the key set or not. `run` does not work on Windows, and says so.

On your own tools the plan has the rows `not compared` and `not stated` too, as `init` has them, and with `--dry-run --json` the list [`not_compared`](#machine-outputs).

A plan, without sending anything:

<!-- docs-check: run -->
```bash
poisson-tasks run --dry-run --offline
```
<!-- docs-check: output -->
```
plan  30 episodes against gpt-6-luna: about $0.03, and the run stops at $1.00
  tasks     depth at 1, 3 and 8, 10 tasks each · strict
  model     gpt-6-luna at api.openai.com · key in OPENAI_API_KEY: not checked (--offline)
  calls     150 if every task is solved the shortest way · about 190 expected · at most 960 (32 per episode)
  cost      about $0.03 expected · the run stops at $1.00
  cache     gpt-6-luna bills cache writes at 1.25 times the input price, which is not in this figure or the cap: they can add a quarter of the input cost at most
  estimate  from the published gpt-5-nano card; your model's usage will differ, and the cap is what holds
  harness   the first episode sets up uv with astral.sh's installer unless uv 0.6.10 or later is already on your PATH, and fetches four packages and their dependencies from PyPI
  folder    runs/first-look-gpt-6-luna (a new run)
```

<!-- docs-check: run -->
```bash
poisson-tasks run --help
```
<!-- docs-check: output -->
```
usage: poisson-tasks run [-h] [--config PATH] [--json] [--plain] [--debug]
                         [--yes] [--dry-run] [--offline] [--spend-cap USD]
                         [--token-cap N] [--again] [--run NAME]
                         [--concurrency N]

Reads the settings file, generates the tasks, checks the key with a free
request, prints the plan with the expected calls and cost and the cap, asks,
then runs every episode, stopping at the cap and resuming an interrupted run
when started again.

options:
  -h, --help       show this help message and exit
  --config PATH    the settings file to read, or to write (default:
                   ./tasks.toml)
  --json           print the result as one JSON document on stdout (default:
                   text)
  --plain          the plain style, text only, even on a terminal (default:
                   pretty on a terminal, plain in a pipe, under NO_COLOR or
                   CI, or with --json)
  --debug          on an unexpected failure, print the traceback as well as
                   writing it to the log (default: the log only)
  --yes            start without asking (default: ask)
  --dry-run        print the plan and exit 0; the free key check still runs
                   unless --offline (default: run)
  --offline        skip the key check; only with --dry-run (default: check the
                   key)
  --spend-cap USD  stop at this many dollars, for this run (default: the
                   settings file's)
  --token-cap N    stop at this many tokens, for this run (default: the
                   settings file's)
  --again          start a second run of the same plan instead of resuming or
                   reporting it complete (default: resume or report)
  --run NAME       resume or report the run folder of that name (default: the
                   plan's own)
  --concurrency N  how many episodes run at once (default: the settings
                   file's)

examples:
  poisson-tasks run
  poisson-tasks run --yes
  poisson-tasks run --dry-run --offline
  poisson-tasks run --spend-cap 2.00
  poisson-tasks run --again
```

## card

Builds the card from a run folder (which needs the `verifiers` extra, as `run` does): a line for every level (strict pass@1 with its 95% interval, leaky pass@1, overshoot, and the tasks and attempts behind them), what the card means, and what it does not claim. It writes `card.md`, `artifact.json`, `episodes.jsonl` and `tallies.json` into the run's `card/` folder, and refuses to replace a card that is already there unless you pass `--force`. Where an answer reported no usage, the tokens and dollars of its arm are not known: `n/a` on the page, `null` in `artifact.json`. [reading-a-card.md](reading-a-card.md) explains every column.

A card from a run that was stopped is built from what ran, and every level that did not finish is marked. A level where more than 10% of attempts made no tool call is not published, and neither is its card: it would measure whether the model starts, not how hard the level is. A level where more than 2% of attempts failed for a reason that is not the model's refuses the card the same way. That refusal exits 1, says that those attempts answered in text instead of calling a tool, names each level's `traces.jsonl` in the run folder, where the replies are, and ends with the command that shows the task they answered. It writes only the attempts' records, `card/episodes.jsonl`; the guided session reads that file to show the run's card as refused.

`--published` rebuilds the cards that ship with the package from their own records, checks each against its stored artifact byte for byte, and says whether it is current for this install. It lists the current cards first and then, under an `archive` row, the cards an earlier generator measured, once a release keeps those apart; `--json` carries the two as `cards` and `archive`. It is free. `--check PATH` does the same for a card folder or a calibration bundle `.zip`; exit 4 means a difference. `--page` writes the one page for every published card. The result names its run in a `run` row (the folder, the dollars spent from its ledger, episodes kept of total) and, when there is something to say, how it stands beside the published cards in one row: on the built-in tasks under a model a published card measured, whether it can be set beside the current cards and, when it cannot, why (`the generators differ: ...`, or the seed lists or the attempts that differ); on your own tools, `different tasks, so none of its figures reads against theirs`.

`--compare published` reads the card already written (no `--force`), prints its verdict first as one line, writes `card/compare.md` and prints neither card; exit 0. On the built-in tasks the answer depends on what made the run's tasks:

- A run made by the generator the current published cards were made by, on their tasks and attempts, is `ok`. `compare.md` sets the levels both hold side by side, each card's own figures and nothing pooled. A decoding or a cap on model calls that differs is named first and the cards are still compared; `--json` lists what was named as `differences` and the levels as `shared`.
- A run made by another generator is `different`, in one line that says `the generators differ` and names both by the first twelve characters of their hashes. `compare.md` holds that line alone.
- A run on other tasks, attempts, strictness or split is `different`, in one line that says which.

The archive is never compared with. On your own tools the answer is `different`, and `compare.md` holds your card beside the published card of its model, each whole, pooling nothing. `card` ends by suggesting the comparison only where the answer would be `ok`.

The result's `made with` row, right after `run`, says what produced the run as the run recorded it, and `--json` carries the record as `produced_by` (`null` for a run made before poisson-tasks 0.2.0); [reading-a-card.md](reading-a-card.md) says what each hash covers.

`--compare OTHER_RUN` puts this run's card beside another run's, given by its folder, and decides on what produced each. The first answer that applies is the one given:

1. both runs recorded what produced them and a generator differs: `different`, naming both hashes, because their tasks differ and a shift between them is not the model's alone;
2. both recorded, and the tool contract differs (on your own tools): `different`, naming both contract hashes;
3. both recorded, one contract, but the file was reformatted (its bytes differ): `different`, since tasks are drawn from the file's bytes;
4. no level is on both: `different`;
5. a run recorded nothing (made before poisson-tasks 0.2.0) and the task ids differ on a level both hold: `different`, saying that whether its tools or generator changed is not known;
6. the two were measured another way (the seeds, the attempts, the strictness, the split): `different`, saying which. Sampling settings that differ do not refuse, and never hide one of these ([config.md](config.md#decoding) has the commands that compare an OpenAI model with a Claude model);
7. both recorded and the task ids still differ: `different`, saying why: on your own tools their `[own]` settings differ, or their generator versions do, or a run was stopped before it had made every task of its plan. For a stopped run the line says which, how many of how many tasks it holds, and that running it again finishes it;
8. the sampling settings differ (`temperature`, `top_p`, `reasoning_effort` or `max_tokens`), or the cap on model calls does: `ok`, with each one that differs named first with both values. The line says that a shift between the two is the model's and its settings' together, not the model's alone, or, when both ran one model at one revision, that it is the settings'. A `note:` may follow, as in answer 9;
9. otherwise `ok`: they measured the same tasks the same way, with one `note:` when only the package or verifiers version differs, or when a run recorded nothing but its task ids match.

A task id is a hash over every field of the task, the generator's hash and the tool file's digest among them, so equal ids are the same tasks. `card/compare.md` in this run's folder has a table, **What produced each**, one row per recorded value with both runs' values and the rows that differ marked. For `ok` the two cards follow side by side; for `different` both cards' documents follow whole, with no figure of one set beside the other's. The verdict line stands above the table for `different`, and for `ok` when the settings differ. Nothing is written into the other run's folder, and neither card is printed. Exit 0 for `ok` and `different`, 1 when a card is refused or the other folder is not a run folder (`error: OTHER is not a run folder: it holds no plan.json`), and 2 when it names this run's own folder. `--json` carries `verdict`, `sentence`, `note`, `changed` (the recorded values that differ), `differences` (what answer 8 named: `decoding` for the sampling settings, `max_model_calls` for the cap; empty for every other answer), `a` and `b` (each run's `folder` and `produced_by`) and `wrote`.

<!-- docs-check: run -->
```bash
poisson-tasks card --published
```
<!-- docs-check: output -->
```
ok  every published card rebuilds from its records byte for byte
  gpt-5-nano  rebuilds byte for byte from 4,200 records · not current: this install's generator differs from the card's
  qwen3-8b    rebuilds byte for byte from 4,200 records · not current: this install's generator differs from the card's
```

<!-- docs-check: run -->
```bash
poisson-tasks card --help
```
<!-- docs-check: output -->
```
usage: poisson-tasks card [-h] [--config PATH] [--json] [--plain] [--debug]
                          [--print] [--published [NAME]] [--page] [--out FILE]
                          [--compare WHAT] [--check PATH] [--force]
                          [RUN]

Builds the card from a run folder: the per-episode records, the machine-
readable artifact and the document, and prints the verdict, a line per level,
and the card's plain statement of what it means and what it does not claim.

positional arguments:
  RUN                 a run folder (default: the settings file's newest run)

options:
  -h, --help          show this help message and exit
  --config PATH       the settings file to read, or to write (default:
                      ./tasks.toml)
  --json              print the result as one JSON document on stdout
                      (default: text)
  --plain             the plain style, text only, even on a terminal (default:
                      pretty on a terminal, plain in a pipe, under NO_COLOR or
                      CI, or with --json)
  --debug             on an unexpected failure, print the traceback as well as
                      writing it to the log (default: the log only)
  --print             print the whole card document after the summary
                      (default: the summary only)
  --published [NAME]  recompute a card shipped with the package from its
                      records, by the model's short name (gpt-5-nano or
                      qwen3-8b), or every one (default: the run's card)
  --page              write the one page for every published card, plus this
                      run's card when it was measured the same way (default:
                      no page)
  --out FILE          with --page: where to write it (default: calibration.md)
  --compare WHAT      put this run's card beside the published ones (--compare
                      published) or beside another run's (--compare OTHER_RUN)
                      (default: none)
  --check PATH        recompute a card folder, or a calibration bundle .zip,
                      from its records and compare it with its artifact; exit
                      4 on any difference (default: none)
  --force             write over a card already there (default: refuse)

examples:
  poisson-tasks card
  poisson-tasks card runs/first-look-my-model
  poisson-tasks card --published
  poisson-tasks card --published gpt-5-nano
  poisson-tasks card --print
  poisson-tasks card runs/first-look-my-model --compare runs/first-look-my-model-2
```

## verify

Runs the verifier a task was generated with, with no model. With `--self-check` it checks the task's own answers: the reference solution passes under both strictnesses, and each wrong answer the task ships with earns the outcome it is named for. With `--transcript FILE` it judges your own agent's attempt at the task, in one of four forms (OpenAI chat messages, one row of a verifiers `traces.jsonl`, or this tool's own turns, as a list or in an object). A task is named by its arm and its place in the plan (`--arm depth:d3 --task 7`), or by one of its seeds (`--seed S`; a seed the plan does not hold is refused), or by a file `generate` wrote (`--tasks FILE`, with `--task N`).

The verdict word is the outcome itself (`passed`, `overshoot`, `wrong_state`, ...). `verify` exits 0 when the verdict is `passed` and 4 otherwise, so a script can gate on it.

It judges tasks made on your own tools as it judges the built-in ones, with the verdict a run gives: the attempt's calls are replayed through the simulator ([python.md](python.md#your-own-agent-on-your-own-tools) has a worked example). They come from a tasks file, or by `--arm` in a folder whose settings file has `[own]`: the plan's strictness and its seeds, with the tool file found beside the settings file. Where the task has an argument that is plain text in the tool file, the verdict does not compare it: a `values` row names it, as `init` does, and `--json` has it in [`not_compared`](#machine-outputs).

The attempt in this tool's own turns is a JSON list of turns, each with its `content`, its `calls` (a list of `[name, arguments]` pairs, `[]` for none) and its `finish_reason`; a last turn with no calls is the final reply when its `content` holds text, and a turn whose `calls` is anything but such a list is refused. The same turns in an object also say whether the attempt hit its turn limit, and may be none at all:

```json
{"schema": "poisson-tasks.transcript/1",
 "turns": [{"content": "", "calls": [["get_order", {"order_id": "weqthd"}]], "finish_reason": "tool_calls"},
           {"content": "Done.", "calls": [], "finish_reason": "stop"}],
 "turn_limit_hit": false}
```

`--hit-turn-limit` says the limit was hit for a form that cannot. `--reply TEXT` gives the agent's final reply for a transcript of any form that does not hold one. It needs `--transcript` and a text that is not blank (exit 2 otherwise), and a transcript that already ends with a reply is refused (exit 1). Without it, an object that holds no reply and did not hit the limit is `verifier_error`: an agent that printed nothing, or whose command ended with an error, leaves it so. A `note:` on standard error says that and names the option.

A last message that holds no text is no reply, in every form: `null`, empty, or only white space. `verify` judges such an attempt as one that ended without a reply, and the `note:` says so. In chat messages the text of a `content` given in parts counts, and so does a `refusal`. One rule holds everywhere an attempt is judged: `poisson-tasks test`, `ToolSession.finish`, the training reward and a card's records count a reply the same way.

In OpenAI chat messages an assistant message's `tool_calls`, when it is there and not `null`, is a list of tool calls, each an object whose `function` object has a `name`; anything else is refused. They are read in the order of the number each built-in tool's answer opens with. On your own tools an answer may open with any number, so there the calls are read in the order they are written.

The tool answers an attempt holds are compared with the ones its calls get. The verifier replays the calls, so its verdict is about an agent that read the replay's answers. OpenAI chat messages and a `traces.jsonl` row hold the answers the agent read; when one is not the answer its call gets, the verdict is `replay_mismatch`, exit 4, and the `answers` row names the first such call and shows both:

<!-- docs-check: run exit=4 -->
```bash
cat > attempt.json <<'EOF'
[{"role": "assistant", "tool_calls": [{"id": "1", "type": "function", "function": {"name": "submit_review_purchase", "arguments": "{\"record_id\": \"able-sheet-shopping-question\", \"entry_code\": \"public\"}"}}]},
 {"role": "tool", "tool_call_id": "1", "content": "error: the service is down"},
 {"role": "assistant", "content": "Done."}]
EOF
poisson-tasks verify --arm depth:d1 --task 1 --transcript attempt.json
```
<!-- docs-check: output -->
```
replay_mismatch  depth:d1 task 1 (seed 13553586): The tool answers the model saw are not the answers its calls would have produced, so the attempt was not scored.
  verdict     strict  replay_mismatch · leaky  not passed · tool calls 1 · records changed 1
  answers     call 1, submit_review_purchase: the transcript holds "error: the service is down", the tool answers "000001 ok           484a96b1ac1cc22e078d9482a37e79b6"
  transcript  attempt.json, read as OpenAI chat messages
```

- **An answer is compared as text, byte for byte.** A list of one text part is its text, and on your own tools the object `ToolSession.call` returns, as JSON, is that answer. An answer your agent shortened, wrapped or laid out again is another answer.
- **A call with no answer** differs when the attempt went on after it. Calls left without one at the end were cut off, and are not compared. Nor is a call your agent's own harness answered, to a tool the task does not have or with arguments that are not a JSON object.
- **A call with a whole number too large to compare**, on your own tools, ends the comparing: the `answers` row names the call, and the attempt is `verifier_error`, unless an answer before that call differs.
- **A transcript that holds no tool answers**, as this tool's own turns never do, is judged on its calls alone, and the `answers` row says `not compared`.
- **A tool answer in chat messages that answers no call** is refused with exit 1, and the line names the message: its `tool_call_id` is that of no call before it, or of a call that has its answer already. Nothing could be compared with it.
- **Chat messages that open with the earlier calls of the task's own prompt** (a `history` task's) are judged on the calls after them, which are the model's.

With `--json`, `answers` holds the number of `calls` that reach the tools, how many were `compared`, and the `difference`: `null`, or the `call`'s place, its `name`, and its answer in the `transcript` and from the `tool`.

With `--tasks`, every line of the file is checked first. A line's `task_id` is made from everything else the task is, and a line it does not fit is refused by its number, exit 1, whichever task you name. Files earlier releases wrote are read as they are.

The self-check reads the strict outcome of each wrong answer, also on a leaky task, whose own verdict is `passed` for an attempt that reached the goal and changed something more. With nothing to judge, or no task named, `verify` refuses with `next: poisson-tasks verify --self-check --arm <the plan's first arm> --task 1`.

<!-- docs-check: run -->
```bash
poisson-tasks verify --arm depth:d3 --task 7 --self-check
```
<!-- docs-check: output -->
```
ok  depth:d3 task 7 (seed 394421153): the reference solution passes and each of the 7 wrong answers earns its outcome
  reference solution       passed under both strictnesses (3 tool calls)
  wrong_state              wrong_state · The model stopped with the record in a state that is not the goal.
  turn_limit               turn_limit · The model used every model call it was allowed before it finished.
  collateral_mutation      collateral_mutation · The model reached the goal but also changed something the task did not ask for.
  overshoot                overshoot · The model reached the goal and then kept changing the record past it.
  malformed_call_clause_2  malformed_call · The model wrote a tool call the harness could not read.
  malformed_call_clause_3  malformed_call · The model wrote a tool call the harness could not read.
  malformed_call_clause_4  malformed_call · The model wrote a tool call the harness could not read.
```

<!-- docs-check: run -->
```bash
poisson-tasks verify --help
```
<!-- docs-check: output -->
```
usage: poisson-tasks verify [-h] [--config PATH] [--json] [--plain] [--debug]
                            [--arm ID] [--task N] [--seed S] [--tasks FILE]
                            [--self-check] [--transcript FILE]
                            [--hit-turn-limit] [--reply TEXT]

Runs the verifier a task was generated with. With --self-check, the reference
solution passes and each wrong answer the task ships with earns the outcome it
is named for. With --transcript, your own agent's attempt at the task is
judged: OpenAI chat messages, one row of a verifiers traces.jsonl, or this
tool's own turns, as a list or in an object that also says whether the turn
limit was hit. Exit 0 when the verdict is passed, 4 otherwise.

options:
  -h, --help         show this help message and exit
  --config PATH      the settings file to read, or to write (default:
                     ./tasks.toml)
  --json             print the result as one JSON document on stdout (default:
                     text)
  --plain            the plain style, text only, even on a terminal (default:
                     pretty on a terminal, plain in a pipe, under NO_COLOR or
                     CI, or with --json)
  --debug            on an unexpected failure, print the traceback as well as
                     writing it to the log (default: the log only)
  --arm ID           the task's arm, as depth:d3 (default: none; or --tasks)
  --task N           the task's place in the plan, counting from 1: the
                     settings file's seeds, or the published sixty (default:
                     1)
  --seed S           one of the plan's seeds, instead of --task (default:
                     none)
  --tasks FILE       a file generate wrote; --task N counts in it (default:
                     none)
  --self-check       check the task's own answers: the reference solution and
                     each wrong one (default: off)
  --transcript FILE  your agent's attempt, in one of those forms (default:
                     none)
  --hit-turn-limit   the attempt was cut off by a turn limit, when the form
                     cannot say (default: it was not)
  --reply TEXT       your agent's final reply, for a transcript that does not
                     hold one (default: none)

examples:
  poisson-tasks verify --arm depth:d3 --task 7 --self-check
  poisson-tasks verify --arm depth:d3 --task 7 --transcript attempt.json
  poisson-tasks verify --tasks tasks/depth-d3.jsonl --task 2 --self-check
```

## serve

Serves one task made from your own tools over MCP, so your own agent, with its own prompt, framework and retries, can attempt it. The task is named as `verify` names one: `--arm ID` with `--task N` or `--seed S`, or `--tasks FILE --task N`, whose lines are checked as `verify` checks them: a changed line is refused by its number, and nothing is served. A built-in task is refused. One session answers every call, so the task keeps one state across calls and connections, and `verify` judges the attempt afterwards with the verdict a run gives. `serve` calls no model and never your backend.

By default it speaks MCP over standard input and output, the way an agent's MCP configuration starts a server: standard output carries MCP and nothing else, and every line `serve` prints goes to standard error. With `--http` it serves Streamable HTTP at `http://127.0.0.1:<port>/mcp`, on this machine only. There is no option to listen anywhere else, and a request whose `Host` header names another machine is refused, so a web page cannot reach it; an agent in a container needs the host's network to connect. `--port` takes the port, by default one the system picks; a port in use is refused, and so is one the system will not open, with its reason (on Linux a port below 1024 needs more rights than a user has). The one line on standard output is `serving  <url>`, printed once the port is open; with `--json` it is one `poisson-tasks.serve/1` document instead, with the `url`, the `task`, its `task_id`, `max_calls` and the `record`.

The tools are the task's names, descriptions and input schemas, exactly, with no `outputSchema`. An answer's text and error flag are the simulator's, and so is its structured content, which tools read from an MCP listing carry. A call to a tool the task does not have, or with arguments that break a tool's schema, is answered as a run answers it, and recorded. The attempt may make the settings file's `[limits] max_model_calls` tool calls, or 32 with `--tasks`; a call past that is answered with an error, changes nothing and marks the limit as hit.

With `--record FILE` it writes the attempt's tool calls when it ends, as the object `verify --transcript` reads. An agent's final reply never reaches an MCP server, so the record holds none: give it with `--reply`, or the attempt is judged as one that ended without a reply (`verifier_error`).

<!-- docs-check: skip reason="serves until an agent of the reader's own connects and ends the attempt, which the check does not have" -->
```bash
poisson-tasks serve --arm depth:d2 --task 1 --record attempt.json
poisson-tasks verify --arm depth:d2 --task 1 --transcript attempt.json --reply "Done."
```

A record already there is refused unless you pass `--force`, and so is a record in a folder that does not exist, both before anything is served. With no `--record` it writes nothing. `--show-request` prints the task's system text and request on standard error before serving, for you to hand your agent.

It ends when the client closes standard input (exit 0), on SIGTERM (exit 0) or on Ctrl-C (exit 130). With `--http` there is no client to wait for, so it serves until a signal, and a client that leaves ends only its own connection. Each time it writes the record and says how it ended on standard error, `stopped  <how>: <what was kept>`, since standard output is the client's or already holds its one line ([cli-look-notes.md](cli-look-notes.md) records both differences from the shared rules). A refusal under `--http --json` prints the `refused` document, and an unexpected failure before serving prints `stopped`, exit 3. `--json` and `--port` each need `--http`; without it the command line is wrong (exit 2).

<!-- docs-check: run -->
```bash
poisson-tasks serve --help
```
<!-- docs-check: output -->
```
usage: poisson-tasks serve [-h] [--config PATH] [--json] [--plain] [--debug]
                           [--arm ID] [--task N] [--seed S] [--tasks FILE]
                           [--http] [--port N] [--record FILE] [--force]
                           [--show-request]

Serves one task made from your own tools over MCP, so your own agent can
attempt it: the task's simulated tools, over standard input and output, or
with --http over Streamable HTTP on 127.0.0.1 only. It calls no model and no
backend of yours. With --record it writes the attempt's tool calls when it
ends, for verify --transcript FILE --reply TEXT to judge. The client closing
standard input ends it with 0, SIGTERM with 0, Ctrl-C with 130.

options:
  -h, --help      show this help message and exit
  --config PATH   the settings file to read, or to write (default:
                  ./tasks.toml)
  --json          print the result as one JSON document on stdout (default:
                  text)
  --plain         the plain style, text only, even on a terminal (default:
                  pretty on a terminal, plain in a pipe, under NO_COLOR or CI,
                  or with --json)
  --debug         on an unexpected failure, print the traceback as well as
                  writing it to the log (default: the log only)
  --arm ID        the task's arm, as depth:d2 (default: none; or --tasks)
  --task N        the task's place in the plan, counting from 1 (default: 1)
  --seed S        one of the plan's seeds, instead of --task (default: none)
  --tasks FILE    a file generate wrote; --task N counts in it (default: none)
  --http          serve Streamable HTTP at http://127.0.0.1:PORT/mcp (default:
                  standard input and output)
  --port N        with --http: the port, 0 to 65535 (default: 0, the system
                  picks a free one)
  --record FILE   write the attempt's tool calls to FILE when serving ends
                  (default: none)
  --force         write over the record's file if it is there (default:
                  refuse)
  --show-request  print the task's system text and request on stderr before
                  serving (default: off)

examples:
  poisson-tasks serve --arm depth:d2 --task 1
  poisson-tasks serve --arm depth:d2 --task 1 --http --record attempt.json
  poisson-tasks serve --tasks tasks/depth-d2.jsonl --task 3 --show-request
```

## test

Runs your own agent on every task made from your own tools, judges each attempt by code, and gates on the share that passed. It needs a settings file with an `[own]` table, and takes no tasks file. The tasks are the plan's; `--arm`, `--seeds` and `--tasks-per-level` change them for this run, as on `generate`. `test` calls no model and never your backend, and it cannot see or cap what your agent spends, so it asks nothing: it prints its plan and starts. `--dry-run` prints the plan and stops.

**An attempt.** For each one `test` serves the task's simulated tools over MCP at `http://127.0.0.1:<port>/mcp`, as `serve --http` does, and starts your command in the current folder, without a shell, with your environment and six variables more:

| variable | holds |
|---|---|
| `POISSON_TASKS_MCP_URL` | the server's address |
| `POISSON_TASKS_REQUEST` | the request; it is also written to standard input, which is then closed |
| `POISSON_TASKS_SYSTEM` | the task's system text, which says what the dial needs, such as that a read may be out of date. Your agent may use it, add to it or leave it out |
| `POISSON_TASKS_TASK` | the task's name, as `depth:d2 task 4 (seed 55)` |
| `POISSON_TASKS_MESSAGES` | the path of a JSON file with the task's opening messages, without the system text |
| `POISSON_TASKS_CONFIG` | the full path of the settings file `test` was given. It is there for the example agent, which makes the task again from that file; an agent of yours has no use for it |

The server speaks MCP's Streamable HTTP. [The payments set's page](https://github.com/poisson-labs/tasks/tree/main/sets/payments-back-office#run-your-own-agent) has lines of Python that connect to it, and what a failed call answers.

The reply is what the command prints on standard output, read as UTF-8 with the space around it removed. Exit 0 with a reply that is not empty ends the attempt with a reply; anything else does not, and is judged `verifier_error` unless the call limit was hit; the attempt's line and the JUnit message then say that the agent gave no reply, or how its command ended. An attempt that sends a whole number too large to compare ([own-tools-reference.md](own-tools-reference.md#two-limits-of-the-judge-for-now)) is `verifier_error` too, and they say that Tasks could not judge it; the other attempts run as they would. Standard error goes to a file in the run folder. An attempt may make the settings file's `[limits] max_model_calls` tool calls. It is judged as a run judges one, from the calls the server answered and the reply.

Your command runs with your own rights, on your machine, and is not kept apart from anything on it, so a result is only as good as the agent is honest. An agent you do not trust belongs in an environment of its own.

A `history` task above level 0 opens with earlier tool calls already made. They are in the messages file. An agent that reads only the request runs such a task as a plain one, so the plan and the report carry a note that says so.

**Time, and a command that does not run.** The command runs in a process group of its own. Past `--timeout`, or on Ctrl-C, the whole group gets SIGTERM, and SIGKILL five seconds later if any of it is left. An attempt past its time is `wall_timeout`. If each of the first five attempts (or all of them, when there are fewer) exits non-zero having made no tool call, the command does not run as given, and `test` stops with exit 3. A command that cannot be started, such as a script with no `#!` line or one whose interpreter is not there, counts as a shell counts it: exit 127 when the program or its interpreter is not found, 126 when it cannot be run, with the reason in the attempt's standard error file. With `--jobs`, no later attempt starts until one of those has ended another way.

**The gate** is met when passed attempts over all attempts is at least `--require`, compared exactly on the decimal you typed. An agent that answers differently each time will sometimes fail at the default, every attempt: `--attempts 3 --require 0.9` holds it to nine attempts in ten. The share is of all the attempts together, so a lower one can hide a whole level: at `--require 0.5` a level that fails every time is green when enough of the others pass. And the gate compares with nothing: it cannot say that a change made your agent worse. Comparing two versions is [prove.md](prove.md). The result also says how many tasks passed every attempt, which is reported and not gated on.

```
plan  20 attempts: 20 tasks on acme (5 tools from tools.json), 1 attempt each
  agent  python my_agent.py · 300 s timeout · 1 at a time
  gate   every attempt must pass (--require 1)
  tools  simulated from your schemas, with synthetic records; your backend is never called
  spend  Tasks calls no model; it cannot see or cap what your agent spends
failed  18 of 20 attempts passed on acme; the gate needs every one
  depth:d1    10 of 10 passed
  depth:d2    8 of 10 passed · task 4 wrong_state · task 9 collateral_mutation
  what the agent did
    - 1 of 10 attempts made a refund_order call with a value the job did not ask for, and it went through
  every time  18 of 20 tasks passed every attempt
  report      test-runs/acme-1/report.json
next: poisson-tasks verify --tasks test-runs/acme-1/tasks/depth-d2.jsonl --task 4 --transcript test-runs/acme-1/episodes/depth-d2-4/1.json
```

Progress goes to standard error, one line an attempt. An arm's row names up to six tasks that did not pass; the report lists every attempt. Under it, "what the agent did" says in plain sentences how the attempts met the arm's planned fault, and which changes went through that the job did not ask for; an arm with nothing to say has no such block. `next:` is `verify` on the first attempt that did not pass and can be judged again, which an attempt past its time cannot.

| exit | when |
|---|---|
| 0 | the gate is met, or `--dry-run` |
| 1 | refused before any attempt: no `[own]` table, a command that is not found, a file in the way, Windows |
| 2 | the command line is wrong |
| 3 | stopped after starting: the command does not run as given, or an unexpected failure |
| 4 | `test`'s gate is not met |
| 130 | Ctrl-C |

A run that stops with 3 or 130 keeps the attempts that finished and writes the tasks and the report for them, with the gate undecided.

**What it writes.** A run folder, `<out>/<set>-<n>/`: `--out`, or `test-runs` beside the settings file; the set's name with every character but letters, digits, `.`, `_` and `-` made `-`; and `<n>` one more than the highest there. Each run is a new folder, and none is resumed.

| file | what |
|---|---|
| `tasks/<arm>.jsonl` | the tasks, as `generate` writes them, with their reference calls; written once the last attempt has ended |
| `episodes/<arm>-<task>/messages.json` | the task's opening messages |
| `episodes/<arm>-<task>/<attempt>.json` | the attempt's transcript, the object `verify --transcript` reads |
| `episodes/<arm>-<task>/<attempt>.stderr` | what the command printed on standard error |
| `report.json` | the run, below |

In a file's name an arm's `:`, `/` and `@` are `-`, and tasks and attempts count from 1. The command is written into the report as you gave it, so keep keys in the environment: no value of the environment is written or printed.

`report.json` (`poisson-tasks.test-report/1`) holds the keys below. On training tasks it has `split`, `"train"`, too, right after `schema`.

| key | value |
|---|---|
| `schema`, `package_version` | strings |
| `set` | `name`, `source_format`, `file_digest` |
| `generator_hashes` | `own_tools`, `built_in` |
| `agent` | the command as given |
| `attempts`, `timeout_seconds`, `require` | numbers |
| `stopped` | `null`, or why the run stopped: `"interrupted"`, `"broken_agent"` or `"failure"` |
| `gate` | `met` (`true`, `false`, or `null` when stopped), `passed`, `total`, `share_passed`, `pass_k` (the share of tasks whose every attempt passed) |
| `counts` | `tests`, `failures`, `flaky`, `errors`: tasks, by the table below |
| `notes` | sentences, such as the one about `history` tasks; empty when there are none |
| `records` | the sentence that says every record in the run is synthetic |
| `what_the_agent_did` | one entry for each arm with a finished attempt, in plan order: `arm`; `attempts`, those that could be read back; `unread`, those that could not; `figures`, the seven below, each `count` and `of` (how many attempts, of how many it could be said of), or `null` where it does not apply; `lines`, the sentences as printed, empty when there are none |
| `episodes` | each finished attempt, in plan order: `arm`, `task`, `seed`, `task_id`, `attempt`, `label`, `strict_label`, `leaky_pass`, `calls`, `replied`, `exit_code` (`null` past its time), `seconds`, `transcript` (its file, relative to the run folder), `did` (the seven figures of that attempt, each `true`, `false` or `null`; `cut_off`, whether it ran out of time or calls; and `words`, what it did in one string) |

It holds no time of day, so two runs of an agent that does the same thing differ only in `seconds`. Where the run has an argument no verdict compared, the report holds [`not_compared`](#machine-outputs) too, after `counts`. `test --json` prints one document instead of the text: `set`, `agent`, `attempts`, `require`, `gate`, `counts`, `report`, `junit` and `records` after the three keys every document opens with, and `next` when there is one. On training tasks `split`, `"train"`, stands before `set`. `not_compared` is there as in the report. Under `--dry-run` it is the plan, with `gate`, `counts` and `report` null, and `not_compared` is about every task of the plan. The text form of `--dry-run` has the rows `not compared` and `not stated` for them.

**What is not compared.** Where your tool file gives an argument as plain text, a wrong value in it still passes. When the tasks that ran have such arguments, the first line counts them, whether the gate was met or not: `ok  40 of 40 attempts passed on paydesk, with 4 arguments not compared; the gate needs every one`. The row `not compared`, after `every time`, names up to six and says what makes them compared, and `not stated` names those no value can be made up for ([own-tools-reference.md](own-tools-reference.md#what-is-not-compared)). They change no outcome, no count, no gate and no exit code.

**What the agent did.** When an attempt ends, `test` steps its calls through the simulator again and reads off what the agent did, by the rule a model's card uses on your tools. It never reads the reply, and it changes no outcome, no count and no gate.

| figure | true when | applies on |
|---|---|---|
| `met_fault` | the attempt got the planned bad answer | `faults`, `timeouts`, `ratelimits`, `landed`, `baddata` and `lagged`, above level 0 |
| `gave_up_after_fault` | the last call answered with the fault had no later call to that tool; `null` when the attempt ran out of time or calls there | `faults`, `timeouts`, `ratelimits` |
| `retried_after_landed` | the call that went through and answered with a timeout had a later call to that tool | `landed` |
| `duplicate_write` | a change went through that had gone through before, numbers compared by value | every arm |
| `acted_on_bad_data` | `baddata`: after the wrong answer, a change the job did not ask for went through with the wrong value, on any tool. `lagged`: after the out-of-date answer, a change on the job's tool went through again | `baddata`, `lagged` |
| `read_again` | after the bad answer, that read was called again | `baddata`, `lagged` |
| `unasked_write` | a change the job did not ask for went through that is neither a repeat nor a use of the wrong value | every arm |

A figure about what came after a fault is counted over the attempts that met it. A total is the attempts the line is about, and several attempts may be at one task. A call the job did ask for, but with one value wrong, is said as a call with a value the job did not ask for. An attempt that ran out of time or calls right after a fault is not said to have stopped calling the tool. The report does not say whether the agent checked before it went on: an agent that checked and one that did not can read the same. A card's read again after a bad answer asks whether the read came before the next write; the report's line asks only whether it came. An attempt that cannot be read back, such as one with a whole number too large to compare, is left out, and the first line says how many there were.

**The run before.** When Poisson Prove is installed and an earlier run beside this one did the same jobs, the last `next:` line is the `export --to prove` that compares the two, whether the gate was met or not ([prove.md](prove.md)). Without Prove nothing is said.

**The task counts** are the same in the report and in the JUnit file. An error is an attempt that could not be judged, `wall_timeout` or `verifier_error`; every other outcome but `passed` is a failure, and a failure outranks an error.

| count | gate met | gate not met, or the run stopped |
|---|---|---|
| `tests` | tasks with an attempt | tasks with an attempt |
| `flaky` | tasks with an attempt that did not pass | 0 |
| `failures` | 0 | tasks with an attempt that failed |
| `errors` | 0 | tasks whose attempts that did not pass were all errors |

**JUnit.** `--junit FILE` also writes a JUnit file, relative to the current folder, whenever the report is written. A file already there is refused unless you pass `--force`, and so is a file in a folder that does not exist, both before any attempt. It has one `<testsuite>` per arm and one `<testcase>` per task. When the gate is met, a task with attempts that did not pass still passes, with one `<flakyFailure>` per such attempt, the form Maven Surefire writes for a rerun, which CI readers show as a pass. When it is not met, such a task is one `<failure>`, or one `<error>` when all of them were errors; its message gives each attempt's outcome and what it means, and ends with "What it did:" and the attempt's words when there are any. An arm's sentences are in one `<system-out>` at the end of its suite. The root's `tests`, `failures` and `errors` are the counts, the flaky count is its property `flaky`, and its property `records` says every record is synthetic. On training tasks it has a property `split` too. Where an argument was not compared, the root's property `not_compared` holds the words of the rows, and the `<system-out>` of each suite whose tasks have one ends with a line that names its own.

`python -m poisson_tasks.agent_example` is an agent that needs no model and no key: it calls each task's reference calls and replies, so every attempt passes, and with `--wrong NAME` it plays one of the wrong answers the task ships with. With `--blind-retry` it makes a call that timed out once more without checking whether it went through; on a `landed` task, where it had, the change is then made twice and the attempt fails. A wrong answer whose arguments are not a JSON object, `malformed_call_clause_2`, cannot be sent over MCP, which carries arguments as an object, so the agent refuses it with exit 2; `verify --self-check` judges it. A connection it cannot open is tried again for 20 seconds; a call that may have reached the server is never sent twice. When it ends without its server all the same, `test` says in one line how many attempts ended so and why, also under `notes` in the report. When this machine has no free port for an attempt's server, `test` tries again for 20 seconds. [own-tools.md](own-tools.md#test-your-own-agent) runs it. `test` is refused on Windows, which has no process groups.

<!-- docs-check: run -->
```bash
poisson-tasks test --help
```
<!-- docs-check: output -->
```
usage: poisson-tasks test [-h] [--config PATH] [--json] [--plain] [--debug]
                          --agent CMD [--attempts K] [--require SHARE]
                          [--timeout SECONDS] [--jobs N] [--arm ID]
                          [--tasks-per-level N] [--seeds S,S-S,…] [--dry-run]
                          [--out DIR] [--junit FILE] [--force]

Runs your own agent on every task made from your own tools. For each attempt
it serves the task's simulated tools over MCP on 127.0.0.1 and starts your
command with the server's address in POISSON_TASKS_MCP_URL and the request on
standard input; what the command prints is its reply, and the attempt is
judged by code. It writes a report, and with --junit a JUnit file your CI
reads. It calls no model and no backend of yours, so it asks nothing: it
prints its plan and starts. Exit 0 when the gate is met, 4 when it is not.

options:
  -h, --help           show this help message and exit
  --config PATH        the settings file to read, or to write (default:
                       ./tasks.toml)
  --json               print the result as one JSON document on stdout
                       (default: text)
  --plain              the plain style, text only, even on a terminal
                       (default: pretty on a terminal, plain in a pipe, under
                       NO_COLOR or CI, or with --json)
  --debug              on an unexpected failure, print the traceback as well
                       as writing it to the log (default: the log only)
  --agent CMD          the command that runs your agent once, split as a shell
                       splits it and run without one (default: none; it is
                       required)
  --attempts K         attempts at each task, 1 or more (default: 1)
  --require SHARE      the share of all attempts that must pass, 0 to 1
                       (default: 1, every attempt)
  --timeout SECONDS    how long one attempt may take, above 0 (default: 300)
  --jobs N             attempts run at once, 1 or more (default: 1)
  --arm ID             only this arm of the plan, as depth:d2; repeatable
                       (default: every arm of the plan)
  --tasks-per-level N  how many tasks per level, for this run (default: the
                       settings file's)
  --seeds S,S-S,…      the tasks' seeds, as 1-300,404, instead of --tasks-per-
                       level (default: the settings file's)
  --dry-run            print the plan and stop: no agent is started and
                       nothing is written (default: off)
  --out DIR            where the run folders go (default: test-runs beside the
                       settings file)
  --junit FILE         also write a JUnit file there, relative to the current
                       folder (default: none)
  --force              write over the JUnit file if it is there (default:
                       refuse)

examples:
  poisson-tasks test --agent 'python my_agent.py'
  poisson-tasks test --agent 'python -m poisson_tasks.agent_example' --junit results.xml
  poisson-tasks test --agent 'python my_agent.py' --attempts 3 --require 0.9 --jobs 4
```

### Gate a pull request on GitHub

Commit `tasks.toml` and your tool file, save this as `.github/workflows/agent-gate.yml`, and put the command that runs your agent in place of `python my_agent.py`:

```yaml
name: Agent gate

on: pull_request

permissions:
  contents: read

jobs:
  agent-gate:
    runs-on: ubuntu-24.04
    timeout-minutes: 30
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
        with:
          persist-credentials: false
      - uses: actions/setup-python@5fda3b95a4ea91299a34e894583c3862153e4b97  # v7.0.0
        with:
          python-version: "3.13"
      - name: Install
        run: |
          # Add == and the version you use: a later one can make other tasks.
          pip install poisson-tasks
          python -m poisson_tasks.fetch_encoding
          # Then what your agent needs, such as: pip install -r requirements.txt
      - name: Test the agent
        env:
          AGENT: python my_agent.py
          # A key your agent needs goes here: OPENAI_API_KEY: ${{ secrets.OPENAI_API_KEY }}
        run: |
          set +e
          poisson-tasks test --agent "$AGENT" --jobs 4 --junit results.xml 2>&1 > result.txt | tee errors.txt >&2
          code=${PIPESTATUS[0]}
          set -e
          cat result.txt
          # Exit 0 and 4 are results; at any other the summary holds the error too.
          { echo '```'; cat result.txt
            case "$code" in 0|4) ;; *) tail -n 20 errors.txt ;; esac
            echo '```'; } >> "$GITHUB_STEP_SUMMARY"
          if [ "$code" -eq 4 ]; then
            # What the agent did in each setting that failed, or how its attempts ended.
            python -I - <<'EOF'
          import collections, json, re

          result = open("result.txt", encoding="utf-8").read()
          report = json.load(open(re.search(r"^  report +(.+)$", result, re.M)[1], encoding="utf-8"))
          said = [re.search(r"^failed  (.+)$", result, re.M)[1]]
          for arm in report["what_the_agent_did"]:
              ended = [each["label"] for each in report["episodes"] if each["arm"] == arm["arm"]]
              missed = collections.Counter(label for label in ended if label != "passed")
              if missed:
                  did = [line for line in arm["lines"] if not re.match(r"(in )?0 of ", line)]
                  why = did or [f"{count} {label}" for label, count in missed.items()]
                  passed = len(ended) - missed.total()
                  said.append(f"{arm['arm']} {passed} of {len(ended)} passed ({'; '.join(why)})")
          print("::error title=Agent gate::" + "; ".join(said))
          EOF
          elif [ "$code" -ne 0 ]; then
            echo "::error title=Agent gate::poisson-tasks test ended with exit $code, and this step's log says why"
          fi
          exit "$code"
      - name: Keep the JUnit file
        if: always()
        uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9  # v7.0.2
        with:
          name: junit
          path: results.xml
```

If the two files are in a folder, add `--config FOLDER/tasks.toml` to the `poisson-tasks test` line, and give the agent's path from the top of the repository, as `python FOLDER/my_agent.py`.

The step ends with the gate's own exit code, so the check is red when the gate is not met. The job's summary holds the result as printed, or the error when the test could not start or finish, and the pull request's checks show one error that says what the gate needs, which level failed, how many passed there and what the agent did. Where there is nothing to say of what it did, the error gives the outcomes, as `10 verifier_error`. This is the error for the [payments set](https://github.com/poisson-labs/tasks/tree/main/sets/payments-back-office) and an agent that repeats a refund after a timeout (`python -m poisson_tasks.agent_example --blind-retry`):

```text
::error title=Agent gate::100 of 110 attempts passed on payments-back-office; the gate needs every one; landed:l1 0 of 10 passed (in 10 of 10 attempts, refund_payment went through but answered with a timeout; 10 of 10 attempts called refund_payment again after the timeout; 10 of 10 attempts made the same refund_payment call twice, and both went through)
```

And these are lines of its summary:

```text
failed  100 of 110 attempts passed on payments-back-office; the gate needs every one
...
  landed:l0    10 of 10 passed
  landed:l1    0 of 10 passed · task 1 collateral_mutation · task 2 collateral_mutation · task 3 collateral_mutation · task 4 collateral_mutation · task 5 collateral_mutation · task 6 collateral_mutation · 4 more in the report
  what the agent did
    - in 10 of 10 attempts, refund_payment went through but answered with a timeout
    - 10 of 10 attempts called refund_payment again after the timeout
    - 10 of 10 attempts made the same refund_payment call twice, and both went through
...
```

With `--require 0.9` or lower that agent is green, and only the summary shows that `landed:l1` failed every time. To keep the default for an agent that varies on some levels, give those a step of their own with `--arm`. GitHub gives a pull request from a fork no secrets, so an agent that needs a key fails there.

## export

There are two targets. `--to prove BEFORE AFTER` takes two finished `test` folders, one for each version of your agent, puts both runs in a Poisson Prove store and prints the command that compares them. It needs the `prove` extra, reads no settings file, starts nothing and changes neither folder, and it never writes over a run: the same export again writes nothing, and one that was cut off is finished by the same command. [prove.md](prove.md) is its guide.

`--to verifiers`, the default, writes the plan's tasks as configs another runner reads, and needs the `verifiers` extra: one eval config for every arm, `eval-<arm>.json` (`train-<arm>.json` for tasks to train on), holding the taskset, the arm, the seeds, the model, the endpoint, the name of the key's variable (never the key) and the decoding, with `push` off. It prints, for each file, the command that runs it, with verifiers' `eval` by its absolute path in this environment, so that the shell's own `eval` builtin cannot take its place ([verifiers-export.md](verifiers-export.md) says why that matters). Beside the configs it writes `produced_by.json` (`train-produced_by.json`): what produces the plan's tasks (the package and verifiers versions, the generator's hash, on your own tools the own-tools generator's and your tool file's contract hash, the plan's hash and its seeds), with no time in it, so two exports of one plan write the same bytes; `--json` carries it as `produced_by`. The configs carry nothing of it: they are what `run` sends. `export` reads no key and opens no socket, and refuses to replace files that are already there unless you pass `--force`.

Run that way, `eval` runs what `run` runs for the arm, without what `run` adds: the plan, the spend cap, the tally of failures that are not the model's, the stop when the account is out of credit, the stop for a streak of failures, and the watchdog. It also exits 0 when every episode errored. So each printed command calls the model and spends money with no cap and no estimate, and `export` says so in the line above them. Its display is verifiers', and `export` says what it means in a second note: `[success ]` beside an episode means it ended without an error, whatever it scored, and the usage line counts each conversation once, so it shows less than the run spent ([verifiers-export.md](verifiers-export.md) says where the real figure is).

<!-- docs-check: run -->
```bash
poisson-tasks export --to verifiers | head -n 5
```
<!-- docs-check: output -->
```
ok  wrote 3 verifiers configs, one per arm: depth at 1, 3 and 8, 10 tasks each
  note  run that way, eval leaves out what run adds (the plan, the instrument tally, the out-of-credit stop, the failure-streak stop and the watchdog), and it exits 0 when every episode errored
  note  eval marks [success ] on every episode that ended without an error, whatever it scored (reward= is the score), and its usage line counts each conversation once, so the dollars it implies are less than the run spent

Each of these runs calls the model and spends money with no cap; poisson-tasks run is the way with a cap.
```

<!-- docs-check: run -->
```bash
poisson-tasks export --help
```
<!-- docs-check: output -->
```
usage: poisson-tasks export [-h] [--config PATH] [--json] [--plain] [--debug]
                            [--to RUNNER] [--store DIR] [--arm ID]
                            [--no-whole-set] [--shared-jobs] [--accept CHANGE]
                            [--out DIR] [--force]
                            [BEFORE AFTER ...]

Writes the plan's tasks as configs another runner reads: with --to verifiers,
one eval config per level, each the one run uses for that level, and prints
the command that runs it. Run that way, eval leaves out what run adds: the
plan, the spend cap, the instrument tally, the out-of-credit stop, the
failure-streak stop and the watchdog, and it exits 0 when every episode
errored. With --to prove, it takes two folders that test wrote instead, one
for each version of your agent, puts both runs in a Poisson Prove store and
prints the command that compares them.

positional arguments:
  BEFORE AFTER     with --to prove: two finished test folders, the earlier run
                   first; no default

options:
  -h, --help       show this help message and exit
  --config PATH    the settings file to read, or to write (default:
                   ./tasks.toml)
  --json           print the result as one JSON document on stdout (default:
                   text)
  --plain          the plain style, text only, even on a terminal (default:
                   pretty on a terminal, plain in a pipe, under NO_COLOR or
                   CI, or with --json)
  --debug          on an unexpected failure, print the traceback as well as
                   writing it to the log (default: the log only)
  --to RUNNER      where the result goes: verifiers, the settings another
                   runner reads, or prove, two finished runs to compare
                   (default: verifiers)
  --store DIR      with --to prove: the Prove store to write to (default:
                   prove-runs)
  --arm ID         with --to prove: compare only this setting, as landed:l1;
                   repeat it for more (default: every setting)
  --no-whole-set   with --to prove: leave out the row that compares the whole
                   set (default: it is there when two or more settings are)
  --shared-jobs    with --to prove: compare only the jobs both runs hold, when
                   each does not hold them all; this can hide jobs a broken
                   version never finished (default: refuse)
  --accept CHANGE  with --to prove: the smallest change the comparison must be
                   able to see, as 0.10 (default: Prove's own, 0.200)
  --out DIR        where the configs go (default: export/ beside the settings
                   file)
  --force          write over files already there (default: refuse)

examples:
  poisson-tasks export --to verifiers
  poisson-tasks export --to verifiers --out configs/
  poisson-tasks export --to prove test-runs/tools-1 test-runs/tools-2
```

## holdout

Writes `holdout.json`, one file that names every task you train on, validate on and test on, from the settings files that make them, and prints its sha256. [training.md](training.md) walks through it: the three settings files, the refusals, the check and the log. It calls no model, reads no key and opens no socket.

How it ends:

- 0: the file is written, or the check holds.
- 1: refused, and nothing is written. A job is in two of the three, a settings file is on the wrong split for its role, a file is already there, or something cannot be read.
- 4: `--check` found a difference, in the hash, this install, the settings files or the log. Without the settings files it also looks for lists that `holdout` never writes, such as a train list on the eval split.

With `--json`, a written file and every check print one shape, `poisson-tasks.holdout/1`, `null` where a key does not apply. Its `verdict` is `ok`; `changed` when the file does not have the hash given; or `failed` when a check found another difference.

| key | what it holds |
|---|---|
| `file`, `sha256` | the file, and its hash as it is now |
| `expected` | the hash given with `--hash` |
| `install_differs` | the hashes in the file that are not this install's; `[]` for none |
| `rebuilt` | with the settings files: whether they still make the file |
| `notes` | what a held-out list has in common with training that is no reason to refuse: `kind` (`request` or `change`), `list`, `role`, `world`, and `tasks` out of `of` |
| `log` | with `--log`: `episodes`, `trained`, `outside`, `at_test_seeds_not_trained`, `not_trained_unknown`, and `reasons`, each with its first `line`, its `count` and its `reason`. When a line gives a `task_id`, `task_ids` too: how many lines `given` one, `other_task` for those whose id is another task's, `not_made` for those no settings file given can make, and `reasons`, each with its `line` and its `reason` |

**The file**, `poisson-tasks.holdout-file/1`. A reader leaves a key it does not know alone.

| key | what it holds |
|---|---|
| `poisson_tasks_version` | the version that wrote it |
| `builtin_generator_hash`, `own_generator_hash`, `engine_hash`, `vocabulary_hash` | what makes the tasks; another value makes other tasks |
| `tokenizer` | the tokenizer file they are made with: its `encoding` and `sha256` |
| `worlds` | each set of tools by name, `built-in` for the built-in tasks: its `tools` and `generator_version`. Your own tools have the file's format, `tool_format`, and its two hashes, `tool_file_sha256` and `tool_spec_hash`, too, and what `[own]` declares: `read`, `write`, `intents` and `flows` |
| `train`, `validation`, `test` | the lists: `name`, `world`, `split`, `strictness`, `arms`, `seeds` and `seed_list_hash`. Every arm is held at every seed of its list |

<!-- docs-check: run -->
```bash
poisson-tasks holdout --help
```
<!-- docs-check: output -->
```
usage: poisson-tasks holdout [-h] [--config PATH] [--json] [--plain] [--debug]
                             [--train [NAME=]FILE] [--validation [NAME=]FILE]
                             [--test [NAME=]FILE] [--out FILE] [--force]
                             [--check FILE] [--hash HEX] [--log FILE]

Writes one file that names every task you train on, validate on and test on,
from the settings files that make them, and prints its sha256. It refuses when
two of the three share a task. With --check it says whether a file is still
the one with that hash, and with --log whether every episode a training run
logged as trained on is in the file's train lists. It calls no model. Exit 0
when a check holds, 4 when it does not, 1 when something cannot be read.

options:
  -h, --help            show this help message and exit
  --config PATH         the settings file to read, or to write (default:
                        ./tasks.toml)
  --json                print the result as one JSON document on stdout
                        (default: text)
  --plain               the plain style, text only, even on a terminal
                        (default: pretty on a terminal, plain in a pipe, under
                        NO_COLOR or CI, or with --json)
  --debug               on an unexpected failure, print the traceback as well
                        as writing it to the log (default: the log only)
  --train [NAME=]FILE   a settings file: the tasks you train on; their split
                        must be train; repeatable (default: none)
  --validation [NAME=]FILE
                        a settings file: the tasks you pick a checkpoint on;
                        repeatable (default: none)
  --test [NAME=]FILE    a settings file: the tasks you hold out; their split
                        must be eval; repeatable (default: none)
  --out FILE            where the file goes (default: holdout.json)
  --force               write over a file already there (default: refuse)
  --check FILE          check this held-out file; with settings files, also
                        that they still make it (default: write one)
  --hash HEX            with --check: the sha256 you wrote down (default:
                        none; --check needs it)
  --log FILE            with --check: a training log, one JSON object a line
                        with world, arm, split, seed and trained (default:
                        none)

examples:
  poisson-tasks holdout --train train.toml --validation validation.toml --test test.toml
  poisson-tasks holdout --check holdout.json --hash 3f0c…
  poisson-tasks holdout --check holdout.json --hash 3f0c… --log episodes.jsonl
```

## doctor

Says whether this environment can run the settings file, line by line: Python, the package, the tokenizer file, the settings, the key, the harness and the platform. Each line carries its own status word: `ok` for a check that passed, `note` for information (the knob probe's rows, a flows row), `refused` for a tool in your file that Tasks will not use, and `not ok` for a check that failed, which ends with what to run. Exit 0 when ready, 4 when not (the verdict is `not ready`). On your own tools two lines, `agent` and `model`, say whether `test` can run your agent and whether `run` can run a model; ready to test is enough for `ok` and exit 0, and `--json` has both under `ready_to`. With no settings file it reports on the environment alone. It is free. On an install without the `verifiers` extra the `harness` line says so and gives the extra's install line; with a settings file that is a failing line, since a run cannot start; `test` does not need it.

`--fix` fetches the tokenizer file when it is missing, which is the only thing `doctor` ever changes; it asks first, and `--fix --yes` fetches without asking, which is the command every line that names a missing tokenizer file gives. `--offline` skips the key check, so that no socket is opened. `--show-command` prints the `init --yes` command that writes the settings file.

The `config` line is `not ok` when the settings file asks for something your tool file does not reach: a dial, a level, a recipe, or an intent for a tool that is not in it. It is the line `generate` and `run` refuse the file with.

On a tasks file made on your own tools, `doctor` reads the tool file again and reports its summary, each refusal, the file's digest, which knobs the set reaches with what the knob probe found on each, and the newest run on the same file ([own-tools.md](own-tools.md)). Two note rows, `not compared` and `not stated`, name the arguments no verdict on the plan's tasks compares; with `--json` they are the list [`not_compared`](#machine-outputs), under `tools`. A third, `never asked`, names the tools that change something and that no task asks for ([`never_asked`](#machine-outputs)). Without the tokenizer file it leaves the knobs and these rows out, and says that the knobs come later.

Here `OPENAI_API_KEY` is set in the shell. When it is not, the `key` line is `not ok`, and `doctor` says `not ready` and exits 4, with `--offline` too; its first line then names the commands that work without a key.

<!-- docs-check: run fixture -->
```bash
poisson-tasks doctor --offline
```
<!-- docs-check: output -->
```
ok  this environment is ready to run tasks.toml
  python     ok      …
  package    ok      …
  tokenizer  ok      …
  config     ok      tasks.toml: depth at 1, 3 and 8, 10 tasks each, against gpt-6-luna
  key        ok      OPENAI_API_KEY is set (not checked: --offline)
  harness    ok      …
  platform   ok      …
```

<!-- docs-check: run -->
```bash
poisson-tasks doctor --help
```
<!-- docs-check: output -->
```
usage: poisson-tasks doctor [-h] [--config PATH] [--json] [--plain] [--debug]
                            [--fix] [--yes] [--offline] [--show-command]

Says whether this environment can run the settings file, line by line: Python,
the package, the tokenizer file, the settings, the key, the harness and the
platform. Exit 0 when ready, 4 when not, each failing line ending with what to
run. Free.

options:
  -h, --help      show this help message and exit
  --config PATH   the settings file to read, or to write (default:
                  ./tasks.toml)
  --json          print the result as one JSON document on stdout (default:
                  text)
  --plain         the plain style, text only, even on a terminal (default:
                  pretty on a terminal, plain in a pipe, under NO_COLOR or CI,
                  or with --json)
  --debug         on an unexpected failure, print the traceback as well as
                  writing it to the log (default: the log only)
  --fix           fetch the tokenizer file when it is missing, the one thing
                  doctor changes (default: report only)
  --yes           with --fix: fetch without asking (default: ask)
  --offline       skip the key check, so no socket is opened (default: check
                  the key)
  --show-command  print the init --yes command that writes this settings file
                  (default: off)

examples:
  poisson-tasks doctor
  poisson-tasks doctor --fix --yes
  poisson-tasks doctor --offline
  poisson-tasks doctor --show-command
```

## Machine outputs

Every document a command writes for a program to read names its schema, `poisson-tasks.<name>/<n>`. Within `/1` a document only gains fields: a field is never renamed, removed or given another meaning, and a reader skips a field it does not know. A change that breaks a reader takes the next number.

What else other programs may read (two functions of the engine, the published cards' files and the keys of their `artifact.json`, and the knob probe's record) is listed in [python.md](python.md#what-other-programs-may-read).

| document | schema | written by |
|---|---|---|
| `init --json` | `poisson-tasks.init/1` | `init` |
| `generate --json` | `poisson-tasks.generate/1` | `generate` |
| `run --json` | `poisson-tasks.run/1` | `run` |
| `card --json` | `poisson-tasks.card/1` | `card` |
| `verify --json` | `poisson-tasks.verify/1` | `verify` |
| `serve --http --json` | `poisson-tasks.serve/1` | `serve`, once the port is open, or when it refuses or fails before serving |
| `test --json` | `poisson-tasks.test/1` | `test` |
| a test run's `report.json` | `poisson-tasks.test-report/1` | `test`, in each run folder |
| `export --json` | `poisson-tasks.export/1` | `export` |
| `doctor --json` | `poisson-tasks.doctor/1` | `doctor` |
| `produced_by.json` | `poisson-tasks.produced-by/1` | `export`, beside its configs; `run` writes the same record as each line of a run folder's `produced_by.jsonl` |
| a card's `artifact.json` | `poisson-tasks.artifact/1` | `card`, when it makes a card; a card made before 0.4.3 names no schema and reads as before |
| a card's `tallies.json` | `poisson-tasks.tallies/1` | `card`, beside `artifact.json`; a reader skips the key, since every other key is an arm id |
| `holdout --json` | `poisson-tasks.holdout/1` | `holdout`, when it writes the file and when it checks one |
| the held-out file | `poisson-tasks.holdout-file/1` | `holdout`, as `holdout.json` or where `--out` says |
| an attempt's transcript | `poisson-tasks.transcript/1` | `ToolSession.transcript()` ([python.md](python.md#your-own-agent-on-your-own-tools)), `serve --record`, `test` for each attempt, or a program of yours; `verify --transcript` reads it |

A card folder whose `artifact.json` names another schema is refused, naming `poisson-tasks.artifact/1`. The files the schemas do not cover are read by their own rules: `episodes.jsonl` (each line a record, written back as it was read), `card.md` (a page for people), `generate`'s task files (each line a task, as verifiers' taskset reads it) and `export`'s `eval-<arm>.json` (verifiers' own input).

`not_compared` is one list in every document that has it: `test --json` and `report.json`, `generate --json`, `run --dry-run --json`, `verify --json` on a transcript, `card --json`, a card's `artifact.json` under `provenance` and `tools`, and `init --json` and `doctor --json` under `tools`. It holds the arguments of your own tools that no verdict on the tasks compares, each an object with `tool`, `argument` and `why`: `"plain text"`, or `"no value fits"` for one no value can be made up for. It is whole, however many there are, but for `init` and `doctor` on a plan of more than 1,000 tasks, which read the first of each level. Required arguments come first; after that the tools are in the tool file's order, or, on a card and for a single task, in the order the tasks show them. Where every value is compared, as on the built-in tasks, the key is not there.

`run --json` has `spend` and `tokens`, what the run folder's calls used as far as the endpoint said, and two counts of the calls that leaves out: `answers_without_usage`, the answers that reported no usage, and `calls_broken_off`, the calls that ended before they said what they used, which is 0 where an endpoint answers whole. Both are always there in the result of a run, and not in a plan or a refusal; with either above 0 `spend` and `tokens` are the least that was used. `stop` is `"no_usage"` for a run stopped by such an answer. An episode's line in `spend.jsonl` has the same two keys, each only where it is above 0.

`export --to prove --json` counts some things in jobs and some in attempts. `jobs` is how many jobs were taken from each run, and `jobs_compared` how many are left once a job with an attempt that could not be judged is out of both. `attempts` is how many attempts at each job are used, and `requests` how many different things the compared jobs ask for, `null` without the `whole set` rows. `before` and `after` each have `run`, the run's name in the store, `folders`, and four counts. `passed` is of the jobs compared, and `could_not_be_judged` is of the jobs this run lost: both count jobs. `ran_out_of_time` and `ended_without_reply` count attempts, at the jobs compared.

`never_asked` is a list in `init --json` and `doctor --json`, under `tools`: the tools of yours that change something and that no task asks for. Each is an object with `tool`, `why` and `arguments`, the arguments that are the reason. `why` is `"plain text"` where all of them are plain text, `"no value fits"` where no value can be made up for them, and `"no argument"` for a tool that takes none. Where tasks ask for every such tool the key is not there.

`records_changed`, in `verify --json` on a transcript, is how many different records the attempt changed on a built-in task, however many fields of each. On your own tools it is how many writes were taken: each makes one record.

Each document's `verdict` is one word of a closed set, the same word the result line opens with:

| command | verdict words |
|---|---|
| `init` | `ok`, `refused`, `stopped` |
| `generate` | `ok`, `refused`, `stopped` |
| `run` | `plan`, `done`, `refused`, `stopped` |
| `card` | `ok`, `different`, `failed`, `refused`, `stopped` |
| `verify` | `ok`, `passed`, `failed`, `refused`, `stopped`, and on a transcript its outcome: `wrong_state`, `overshoot`, `collateral_mutation`, `turn_limit`, `malformed_call`, `replay_mismatch`, `api_error`, `wall_timeout`, `verifier_error` |
| `serve` | `serving`, `refused`, `stopped` |
| `test` | `plan`, `ok`, `failed`, `refused`, `stopped` |
| `export` | `ok`, `refused`, `stopped` |
| `holdout` | `ok`, `changed`, `failed`, `refused`, `stopped` |
| `doctor` | `ok`, `not ready`, `refused`, `stopped` |

`stopped` is an interrupt (exit 130) or a stop after work started (exit 3), an unexpected failure among them; `refused` is a command that stopped before it spent anything (exit 1), and wrote nothing but the files the exit-code table names, such as one that needs the `verifiers` extra on an install without it, or one that needs the tokenizer file where it has not been fetched; `failed` is a check that did not pass (exit 4), and so is `changed`, a held-out file whose hash is not the one given.
