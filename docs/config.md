# The settings file: `tasks.toml`

One file says what to run, against which model, and when to stop. [`init`](commands.md) writes it, once, at the end of its questions; every other command reads it. You can edit it freely, and `poisson-tasks doctor` checks it. It never holds a key, only the name of the environment variable that does.

The file is TOML. A command reads `tasks.toml` in the current folder, or the file `--config PATH` names. Every key can also be given to `init` as an option, so `poisson-tasks doctor --show-command` prints the one command that writes the file you have.

This is the file `init` writes for a first look:

<!-- docs-check: run -->
```bash
poisson-tasks init --yes --no-check-key --provider openai --recipe first-look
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

The file it wrote:

```toml
# Poisson Tasks: what to run, against which model, and when to stop.
# Edit it freely.  It never holds a key, only the name of the variable that does.
version = 1

[model]
provider = "openai"                 # openai | anthropic | ollama | vllm | openai-compatible
name = "gpt-6-luna"                 # the model id the endpoint expects
base_url = "https://api.openai.com/v1"
api_key_env = "OPENAI_API_KEY"      # the NAME of the variable that holds the key; "" for none.
                                    # Its name must contain API_KEY, which keeps the key from the program under test.
# allow_plain_http_key = false      # send the key over plain http to another machine

[model.price]                       # dollars per million tokens, from your provider's price page
input = 0.1
cached_input = 0.01
output = 0.5
read_on = "2026-11-15"              # when you read them

[measure]
preset = "first-look"               # first-look | error-recovery | long-sessions | planning | profile | card | custom
# With preset = "custom":
# knob = "depth"                    # depth | distractor | timeouts | ratelimits | baddata (experimental)
# levels = [1, 3, 8]
# controls = false
# strictness = "strict"             # strict | leaky

[tasks]
per_level = 10                      # 1 to 60, from the published cards' seed list; or:
# seeds = [404, 55, 2121]
attempts = 1
# generator_version = "4"           # leave unset: another version moves every task id

[decoding]                          # sent with every model call; "not sent" leaves a field out
temperature = 1.0
top_p = 1.0
reasoning_effort = "none"
max_tokens = 2048

[limits]
spend_usd = 1.00                    # the run stops once it has spent this
# tokens = 2_000_000
max_model_calls = 32                # per episode
concurrency = 8

[output]
runs = "runs"                       # run folders go here, beside this file
tasks = "tasks"
```

## Every key

An unknown key or table is refused with the line it is on, and with the nearest one it could be when one is near (`[tasks] "per_levle" is not a setting; did you mean "per_level"?`); a value that is out of range is refused the same way:

```text
error: tasks.toml line 28: [tasks] per_level is 61; it must be from 1 to 60
```

### `version`

The settings file's version, `1` or `2`. A file with a `[measure.dials]` table or a `split` under `[tasks]` must say `version = 2`, and Tasks 0.6.1 is the first release that reads it. `init` writes version 2 for such a file and version 1 for every other. A file written by a newer Poisson Tasks is refused, and says so, before any other key in it is read.

### `[model]`

| key | what it is | allowed |
|---|---|---|
| `provider` | the kind of endpoint | `openai`, `anthropic` (through Anthropic's OpenAI-compatible endpoint), `ollama`, `vllm`, `openai-compatible` |
| `name` | the model's name as the endpoint spells it | text; the default depends on the provider |
| `base_url` | the endpoint | a URL that starts with `http://` or `https://` |
| `api_key_env` | the NAME of the variable that holds the key | a variable's name that contains `API_KEY`, or `""` for a model that needs no key. verifiers starts each episode's program in a process of its own and leaves every variable whose name contains `API_KEY` out of its environment, so a key named this way never reaches the program under test |
| `allow_plain_http_key` | send the key over plain `http` to another machine | `true` or `false`; the default is `false`, and a key is never sent in the clear to a host that is not on this machine |

`init` reads `OPENAI_BASE_URL` from your shell for the `openai` provider, and says so when it asks its questions.

### `[model.price]`

Dollars per million tokens, from your provider's price page: `input`, `cached_input`, `output`, and `read_on`, the date you read them (`"2026-11-15"`). Tasks fills in a price for three models, each with the date it was read; check it against the provider's page before you rely on it.

| model | on the provider | input | cached input | output | read on |
|---|---|---|---|---|---|
| `gpt-6-luna` | `openai` | 0.10 | 0.01 | 0.50 | 2026-11-15 |
| `claude-haiku-5-5` | `anthropic` | 0.10 | 0.01 | 0.50 | 2026-11-15 |
| `gpt-5-nano-2025-08-07` | `openai` | 0.05 | 0.005 | 0.40 | 2026-09-25 |

OpenAI shut `gpt-5-nano-2025-08-07` down on 2026-12-11; its row is the price it had. A model is filled in only on the provider that serves it, and no other model is filled in. Without a price a run is capped in tokens, not dollars, and its plan shows no dollar figure; `init` says so in a `price` line when you give it a model with no price.

A run's dollars leave out one charge. OpenAI bills a cache write at 1.25 times the uncached input price on GPT-5.6 and later, `gpt-6-luna` among them ([its page](https://developers.openai.com/api/docs/guides/prompt-caching), read 2026-12-25), and a run's records hold no count of cache writes, so they are priced as plain input in the estimate, the spend and the cap. It adds at most a quarter of the cost of the uncached input, so OpenAI's bill is never more than 25% above the figure, or the cap, because of it. For a cap that covers it, set `input` to 1.25 times the page's price: the figure is then the most it can be. OpenAI's earlier models bill no cache writes.

### `[measure]`

`preset` says what to measure:

| preset | what it measures | tasks per level, attempts |
|---|---|---|
| `first-look` | where does depth start to hurt? Depth at 1, 3 and 8 | 10, 1 |
| `error-recovery` | does it retry when a call fails? Faults at 0, 1, 2 and 4 | 10, 1 |
| `long-sessions` | does earlier work in the conversation throw it off? History at 0, 600 and 2400 | 10, 1 |
| `planning` | chains and parallel steps: depth at 1, 3 and 8, and shape at 1 and 4 | 10, 1 |
| `profile` | one line per knob: depth at 1 and 8, faults at 0 and 4, history at 0 and 2400, shape at 1 and 4 | 20, 2 |
| `card` | the published cards' design: depth and the decoy-tools dial at every level, with their control arms | 60, 5 |
| `custom` | the knob and levels you name, or several dials with `[measure.dials]` | yours |

`tool-choice` (similarity and block) and `reading-and-filling` (spread and arguments) are recipes that wait on knobs the knob probe did not ship; the file refuses them, naming the knobs. The knobs themselves stay available ([knobs-and-arms.md](knobs-and-arms.md) says what the probe found).

With `preset = "custom"`:

| key | what it is | allowed |
|---|---|---|
| `knob` | the dial | `depth`, `distractor` (experimental), `timeouts` (experimental), `ratelimits` (experimental) or `baddata` (experimental); on your own tools any knob the set reaches, `landed` (experimental) and `lagged` (experimental) among them. `lagged` without an `[own]` table is refused in one line that says it is offered on your own tools only |
| `levels` | the levels to run | a list of the levels the published cards measured: 1, 2, 3, 5 and 8 for depth, 0, 2, 4, 8 and 14 for the decoy-tools dial; 0, 1, 2 and 4 for timeouts and ratelimits; 0, 1, 2 and 3 for baddata; on your own tools, the levels the set reaches |
| `controls` | add the control arms | `true` or `false`; timeouts and ratelimits have one control pair, levels 0 and 4, so with either knob it needs both chosen; baddata has no control arm, so `true` with it is refused in one line that says why |
| `strictness` | what counts as a pass | `strict` or `leaky`; leaky tasks carry other ids than strict ones, so they cannot sit beside the published cards |

`knob`, `levels`, `controls` and `strictness` are refused under any other preset.

### `[measure.dials]`

Several dials in one plan, with `preset = "custom"`. Each key is a dial, and its value is the list of levels to run:

```toml
[measure.dials]
faults = [0, 1]
timeouts = [0, 1]
depth = [2]
```

The plan has the dials in the file's order, and each dial's levels from low to high. `strictness` and everything in `[tasks]` hold for every dial. `init` takes the same table as `--dial faults=0,1 --dial timeouts=0,1 --dial depth=2`.

| the tasks | the dials `[measure.dials]` takes | the levels |
|---|---|---|
| on your own tools, with an `[own]` table | `similarity`, `faults`, `history`, `block`, `arguments`, `spread`, `depth`, `shape`, `timeouts`, `ratelimits`, `landed`, `baddata`, `lagged` | those the set of tools reaches |
| the built-in tasks | `depth`, `distractor`, `similarity`, `faults`, `history`, `block`, `arguments`, `shape`, `spread`, `timeouts`, `ratelimits`, `baddata` | the dial's own ([knobs-and-arms.md](knobs-and-arms.md)) |

The table stands in place of `knob` and `levels`, and `[measure.dials]` beside either is refused. So is `[measure.dials]` with `controls` set to `true`: control arms belong to one knob. The table is also refused under any other preset, when it is empty, when a dial has no level or the same one twice, and in a file that says `version = 1`. [The payments back office set](https://github.com/poisson-labs/tasks/tree/main/sets/payments-back-office) is a settings file with six dials.

### `[tasks]`

| key | what it is | allowed |
|---|---|---|
| `per_level` | how many tasks at each level | 1 to 60. It takes the first `n` of the published cards' sixty seeds, so a first look runs the same tasks the cards measured |
| `seeds` | the tasks' seeds | a list of whole numbers, instead of `per_level` |
| `split` | which tasks: `eval` to test on, `train` to train on | `eval`, the default, or `train`. The key needs `version = 2`, and `init --split train` writes both. [training.md](training.md) says what the two are for |
| `attempts` | how many attempts at each task | 1 or more; more than one shows pass@k. The published cards use 5 |
| `generator_version` | the label that enters every task id | leave it unset; another version moves every task id, so the tasks are none a published card measured. It is `"4"` since 0.5.0 (`"own-4"` on your own tools). A file that still names a label the generator has left is refused in one line that names the release that changed the generator and the label now: `"1"`, `"2"` and `"3"` on the built-in tasks, and `own-1`, `own-2` and `own-3` on your own tools; `init` refuses such a label (exit 2), and `doctor` says a file that names one is not ready. On the built-in tasks a label the generator never had, such as `"0"` or a name of your own, is still taken |

The `card` preset is the published cards' design, so it refuses a `per_level` or `attempts` that is not that design's (60 and 5), and refuses `seeds` and a `split` of `train`.

### `[decoding]`

Sent with every model call. A value of `"not sent"` leaves a field out of every request, for a provider that refuses it.

On the `anthropic` provider `init` writes `top_p = "not sent"` and `reasoning_effort = "not sent"`, and says so when it writes the file. Current Claude models answer a request that carries both `temperature` and `top_p` with an error, and Anthropic's OpenAI-compatible endpoint ignores `reasoning_effort`, so the model runs at its own default for both. `--top-p` and `--reasoning-effort` still set either.

For OpenAI's `gpt-6-luna`, `gpt-6-sol` and its GPT-5.4, 5.5 and 5.6 models `init` writes `reasoning_effort = "none"`, and says so: OpenAI takes their tool calls on Chat Completions, the interface every run uses, at no other effort. So the default run measures the model with no reasoning. `doctor` and `run` refuse a file that gives one of them another effort, before anything is sent, and print the command that writes the file again with `"none"`; a file from 0.5.0 says `"low"` and meets this. They also refuse the OpenAI models whose tool calls Chat Completions takes at no effort: `gpt-6-astra`, `gpt-6.1-sol`, `gpt-6.1-terra`, `gpt-6.2-astra`, `gpt-6.2-sol`, `gpt-6.3-astra`, and the GPT-5.4 to 6.2 pro and cyber models. Only OpenAI's own address is checked, and `--reasoning-effort` still sets any value.

`init`'s defaults for an OpenAI model and for a Claude model are therefore not the same settings, and their runs can still be set side by side. Two settings files, one for each model:

<!-- docs-check: run -->
```bash
poisson-tasks init --yes --no-check-key --config openai.toml --provider openai --model gpt-6-luna
poisson-tasks init --yes --no-check-key --config claude.toml --provider anthropic --model claude-haiku-5-5
```

Then the two runs, which need a key for each provider, and the comparison:

<!-- docs-check: skip reason="runs two hosted models, which needs a key for each and is charged" -->
```bash
poisson-tasks run --config openai.toml
poisson-tasks run --config claude.toml
poisson-tasks card runs/first-look-gpt-6-luna --compare runs/first-look-claude-haiku-5-5
```

`--compare` names the settings that differ first, each with both values, and sets the two cards side by side. What differs between them is then the model and its settings together, and no figure tells you how much of it is the model's alone. Everything else has to be the same: the tasks, the attempts, the strictness and the split.

To keep the settings out of it, leave the same two out of the OpenAI run as well: write its file with `--top-p "not sent" --reasoning-effort "not sent"`. Each model then runs at its provider's own default for both. That works for the GPT-5.4 models, and for any OpenAI model that takes tool calls with no effort sent. It does not work for `gpt-6-luna`, `gpt-6-sol` and the GPT-5.5 and 5.6 models: OpenAI takes their tool calls only with `"none"` sent, and Anthropic's endpoint ignores that value, so a Claude file that says `"none"` too would record a setting the model did not run at. For those no pair of settings is the same on both sides, and a comparison with an Anthropic model is always of the model and its settings together.

| key | allowed | default |
|---|---|---|
| `temperature` | a number above 0; it is always sent, because repeated attempts at a task need a decoding that is not deterministic | `1.0` |
| `top_p` | a number above 0 and at most 1, or `"not sent"` | `1.0`; `"not sent"` on `anthropic` |
| `reasoning_effort` | text such as `"low"`, or `"not sent"` | `"low"`; `"none"` for the OpenAI models above; `"not sent"` on `anthropic` |
| `max_tokens` | a whole number, 1 or more, or `"not sent"` | `2048` |

### `[limits]`

| key | what it is | allowed | default |
|---|---|---|---|
| `spend_usd` | the run stops once it has spent this many dollars | a number above 0 | the larger of $1.00 and twice the estimate, rounded up to a whole dollar |
| `tokens` | the run stops once it has used this many tokens | a whole number | `2_000_000` when there is no price |
| `max_model_calls` | model calls allowed per episode | 1 or more | `32` |
| `concurrency` | episodes at once | 1 or more | `8` |

A run has to have a finite cap: a price and `spend_usd`, or `tokens`, or both. A cap is held by what the endpoint reports: where answers report no usage, a run with a price stops, and one with only tokens goes on and says that its cap cannot be held. The cap is not part of what identifies a run, so raising it resumes the same run.

### `[output]`

`runs` and `tasks` are the folders, beside the settings file, where run folders and `generate`'s files go. They default to `runs` and `tasks`.

### `[own]`

The presence of an `[own]` table means the tasks are made on your own tools. Its keys are `file`, `format`, `name`, `read`, `write`, `[own.intents]` and `[[own.flow]]`, each with an `init` option; [own-tools.md](own-tools.md) describes them.

## Checking the file

`poisson-tasks doctor` reads the file and says what is wrong in it, with the line. `poisson-tasks run --dry-run --offline` prints the plan the file asks for without sending anything.
