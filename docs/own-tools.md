# Tasks on your own tools

Bring the tool definitions you already have, and Tasks makes tasks on those tools: checkable, at a difficulty you choose, with a card that shows where your setup breaks.

This page is for teams that build an agent. If you train models, [the README](https://github.com/poisson-labs/tasks/blob/main/README.md) is the place to start.

**What the result measures.** Tasks never calls your backend. Every response your tools give in an episode is made by Tasks' simulator, shaped by your schemas. So a result on your tools measures how a model chooses, fills in, sequences and recovers with tools that look like yours.

It does not measure whether your real tools' outputs are understandable, whether your backend's errors are recoverable, or whether your app works. The card says so first.

## What you can bring

| format | what Tasks reads | a tool's effect |
|---|---|---|
| an OpenAI tools file | a JSON list of Chat Completions tools (`{"type": "function", "function": {...}}`) or Responses tools (`{"type": "function", "name": ...}`), or an object with a `tools` list of either | not in the format; Tasks asks (below) |
| an MCP tool list | the result of `tools/list` as JSON, bare or in its JSON-RPC envelope, merged across pages; or a server of yours, started with `--mcp-command` | `readOnlyHint: true` reads; annotations present and no `readOnlyHint` is a write; no annotations is unknown |
| an OpenAPI document | version 3.0 or 3.1, as YAML or JSON | `GET` and `HEAD` read; `POST`, `PUT`, `PATCH` and `DELETE` write |

`--own-format auto` (the default) tells them apart by shape, and refuses a file that is none of the three, naming the three.

### An MCP server of yours

<!-- docs-check: skip reason="starts an MCP server of the reader's own, which the check does not have" -->
```bash
poisson-tasks init --yes --own-file tools.mcp.json --mcp-command 'python my_server.py'
```

With `--mcp-command 'python my_server.py'`, Tasks:

- starts your server once, with your consent (`--yes` is the consent), only to list its tools;
- writes them to `tools.mcp.json` beside `tasks.toml`;
- stops the server.

The command itself is kept nowhere. It never calls any of your server's tools. It works with the MCP client of `mcp` 1.x and of `mcp` 2.x, and saves the same file with either.

From Python, `poisson_tasks.mcp_list.list_mcp_tools(command, consent=True)` is the same listing, and it works on either `mcp` major. `poisson_tasks.own.list_mcp_tools` works on `mcp` 1 only: on `mcp` 2 it fails, so call the `mcp_list` function there.

## A first run

### Save a tool file

This one is a small order-support set in the OpenAI format:

<!-- docs-check: run -->
```bash
cat > tools.json <<'EOF'
[
  {"type": "function", "function": {
    "name": "get_order", "description": "Look up one order by its id.",
    "parameters": {"type": "object", "required": ["order_id"], "properties": {
      "order_id": {"type": "string", "minLength": 6, "maxLength": 6,
                   "description": "The order's id, six characters such as A-3317."}}}}},
  {"type": "function", "function": {
    "name": "search_orders", "description": "Find orders whose notes match some words.",
    "parameters": {"type": "object", "properties": {
      "query": {"type": "string", "description": "Words to look for in the order notes."}}}}},
  {"type": "function", "function": {
    "name": "refund_order", "description": "Refund part or all of an order.",
    "parameters": {"type": "object", "required": ["order_id", "amount"], "properties": {
      "order_id": {"type": "string", "minLength": 6, "maxLength": 6,
                   "description": "The order's id, six characters such as A-3317."},
      "amount": {"type": "number", "minimum": 0, "description": "The amount to refund, in dollars."},
      "reason": {"type": "string", "enum": ["damaged", "late", "other"],
                 "description": "Why the order is refunded."}}}}},
  {"type": "function", "function": {
    "name": "notify_customer", "description": "Send the customer a note about an order.",
    "parameters": {"type": "object", "required": ["order_id", "channel"], "properties": {
      "order_id": {"type": "string", "minLength": 6, "maxLength": 6},
      "channel": {"type": "string", "enum": ["email", "sms"]}}}}},
  {"type": "function", "function": {
    "name": "list_channels", "description": "List the channels a note can go out on.",
    "parameters": {"type": "object", "properties": {}}}}
]
EOF
```

### Point `init` at it

An OpenAI tools file does not say which tools only read, so the options say so. `--own-flow` says that the `id` in what `get_order` returns is what `refund_order` takes as its `order_id`:

<!-- docs-check: run -->
```bash
poisson-tasks init --yes --no-check-key --own-file tools.json --own-name acme --own-read get_order --own-read search_orders --own-read list_channels --own-flow get_order.id:refund_order.order_id
```
<!-- docs-check: output -->
```
ok  wrote tasks.toml: the first-look recipe on your tools (acme), 10 tasks each, against gpt-6-luna
  tokenizer       …
  key             …
  your tools      acme: 5 tools: 3 read, 0 write, 2 not known (treated as write), 0 refused; file: an OpenAI tools file, sha256 bf34e029e3fa609162c90e8709251c32db608d8aa0afd1f23432d500bd007ece; the responses are simulated from your schemas, and your backend is never called
  as one command  poisson-tasks doctor --show-command prints it
next: poisson-tasks run
```

The first lines are the summary of your file: how many tools, how many read and write, how many Tasks could not use, and the file's digest.

- The read and write counts are of your set as you declared it. The three tools named with `--own-read` count as reads, and the two that nothing has said anything about stay "not known (treated as write)".
- A tool Tasks cannot use is refused in one line, and the rest of the set still runs.
- The digest goes into every task's id, so a task is a pure function of your file's bytes, the arm and the seed.

What `init` wrote for your tools is the `[own]` table of `tasks.toml`, with the flow as an `[[own.flow]]` table:

<!-- docs-check: run -->
```bash
sed -n '/^\[own\]/,$p' tasks.toml
```
<!-- docs-check: output -->
```
[own]                               # your tools: the tasks are made on them, with simulated responses
file = "tools.json"                 # an OpenAI tools file, an MCP tool list, or an OpenAPI document
format = "auto"                     # auto | openai | mcp | openapi
name = "acme"                       # shown on the card
read = ["get_order", "search_orders", "list_channels"] # effects Tasks could not read from the file
write = []

# One line per tool, what a request says instead of the tool's name:
# [own.intents]
# refund_order = "refund a customer's order"

[[own.flow]]                        # a value from one tool's output into another's input
from = "get_order"
field = "id"
to = "refund_order"
param = "order_id"
```

### Check the set with `doctor`

`doctor` reads the file again and reports the same summary, each refusal, which dials your set reaches, and what the knob probe found for each on the built-in tasks:

<!-- docs-check: run fixture -->
```bash
poisson-tasks doctor --offline
```
<!-- docs-check: output -->
```
ok  this environment is ready to run tasks.toml
  python      ok      …
  package     ok      …
  tokenizer   ok      …
  config      ok      tasks.toml: the first-look recipe on your tools (acme), 10 tasks each, against gpt-6-luna
  key         ok      OPENAI_API_KEY is set (not checked: --offline)
  tools       ok      5 tools: 3 read, 0 write, 2 not known (treated as write), 0 refused in tools.json
  file        ok      file: an OpenAI tools file, sha256 bf34e029e3fa609162c90e8709251c32db608d8aa0afd1f23432d500bd007ece
  knobs       ok      faults, history, depth, shape, similarity, arguments, spread, timeouts, ratelimits, landed, baddata and lagged reach a level on this set; faults, history, depth and shape shipped and lead the recipes
  faults      note    the knob probe's status on the built-in tasks: does not bite on gpt-5-nano; bites on Qwen3-8B
  history     note    the knob probe's status on the built-in tasks: bites on gpt-5-nano; bites on Qwen3-8B
  depth       note    measured on the published cards, not by the knob probe
  shape       note    the knob probe's status on the built-in tasks: does not bite on gpt-5-nano; bites on Qwen3-8B
  similarity  note    the knob probe's status on the built-in tasks: does not bite on gpt-5-nano; does not bite on Qwen3-8B
  arguments   note    the knob probe's status on the built-in tasks: does not bite on gpt-5-nano; does not bite on Qwen3-8B
  spread      note    the knob probe's status on the built-in tasks: top easier on gpt-5-nano; cannot tell on Qwen3-8B
  timeouts    note    experimental: no model has been measured on it yet, not on the published cards and not by the knob probe
  ratelimits  note    experimental: no model has been measured on it yet, not on the published cards and not by the knob probe
  landed      note    experimental: no model has been measured on it yet, not on the published cards and not by the knob probe
  baddata     note    experimental: no model has been measured on it yet, not on the published cards and not by the knob probe
  lagged      note    experimental: no model has been measured on it yet, not on the published cards and not by the knob probe
  harness     ok      …
  platform    ok      …
```

### Make the tasks and look at the plan

Neither command sends anything:

<!-- docs-check: run -->
```bash
poisson-tasks generate
```
<!-- docs-check: output -->
```
ok  generated 20 tasks: depth at 1 and 2, 10 tasks each, no model and no network
  pin ledger  none on your tools: each arm's tasks differ in the knob's level alone by the generator's own construction, and there is no built-in table to hold fixed
  your tools  acme, 5 tools from tools.json; the responses are simulated from your schemas, and your backend is never called
  wrote       tasks/depth-d1.jsonl (10 tasks), tasks/depth-d2.jsonl (10 tasks)
next: poisson-tasks run
```

<!-- docs-check: run -->
```bash
poisson-tasks run --dry-run --offline
```
<!-- docs-check: output -->
```
plan  20 episodes against gpt-6-luna: about $0.007, and the run stops at $1.00
  tasks       depth at 1 and 2, 10 tasks each · strict
  your tools  acme, 5 tools from tools.json; the responses are simulated from your schemas, and your backend is never called
  model       gpt-6-luna at api.openai.com · key in OPENAI_API_KEY: not checked (--offline)
  calls       50 if every task is solved the shortest way · about 50 expected · at most 640 (32 per episode)
  cost        about $0.007 expected · the run stops at $1.00
  estimate    from the published gpt-5-nano card: its per-call usage on the built-in tasks, scaled to your tools' size; your model's usage will differ, and the cap is what holds
  harness     the first episode sets up uv with astral.sh's installer unless uv 0.6.10 or later is already on your PATH, and fetches four packages and their dependencies from PyPI
  folder      runs/first-look-gpt-6-luna (a new run)
```

### Run it and read the card

`run` and `card` then work as they do on the built-in tasks ([commands.md](commands.md)): `run` asks, runs every episode against your model and stops at the cap, and `card` says what each level was worth.

The plan's estimate scales the published card's per-call figures by the size of your tool block, so it is a rough guide, and the cap is what holds.

## What Tasks refuses

A refusal is per tool where it can be, in one line, and a set with some refused tools still runs on the rest.

### A tool that is refused

A tool is refused when:

- its name, after one fixed renaming, is not 1 to 64 characters of letters, digits, `_` and `-` (the providers' rule), or repeats another's. The renaming:
  - characters outside that set become `_`;
  - a name over 64 characters is cut and given 8 characters of its digest;
  - the original name is kept as the tool's title, and `init` and `doctor` list both;
- its argument schema is not a JSON object schema;
- its schema uses what the simulator cannot check exactly: `anyOf`, `oneOf`, `allOf`, `not`, `patternProperties`, `propertyNames`, `if`, `then`, `else`, `dependentSchemas`, `dependentRequired`, `dependencies`, `contains`, `minContains`, `maxContains`, `uniqueItems`, `multipleOf`, `minProperties`, `maxProperties`, `unevaluatedItems`, `unevaluatedProperties`, `$dynamicRef`, `$recursiveRef`, `contentSchema`, a recursive reference, a schema-valued `additionalProperties`, or nesting deeper than three levels;
- it takes a file, a binary string or a stream;
- (OpenAPI) two of its parameters in different places (path, query, header) share a name, or a parameter has the same name as a field of the request body, since the arguments are one object.

### A tool that is never a target

A tool can be offered but never be a task's target when its only arguments are free text with no format, enum or bound (a lone `query: string`). No exact argument can be checked, so it can stand in a block, be a lookalike or be called in history, but no task requires a call to it with particular values.

### A set that is refused

A set is refused as a whole when fewer than 2 usable tools remain, more than 256, or no usable tool can be a target.

## Which tools read and which write

A stray write is a side effect, and a stray read is not, so Tasks has to know. MCP and OpenAPI say it; an OpenAI tools file does not.

A tool whose effect is unknown is treated as a write (an extra call to it counts against the model) until you say otherwise:

- `read = ["get_order"]` and `write = [...]` in `tasks.toml`, as in the `[own]` table above;
- or `--own-read` and `--own-write` to `init`, which asks once when it is run with questions.

The summary `init` and `doctor` print counts what you declared, and what you answered to that question, as well as what the file says: three tools declared as reads read `3 read`, and what is left is `not known`.

## How the responses are made

Every answer in an episode comes from Tasks' simulator, made from your schemas with no clock, no randomness but a keyed draw, and no network. [own-tools-reference.md](own-tools-reference.md#how-the-responses-are-made) has every rule: the answers to calls, reads and writes, the errors in each format's idiom, the store, and the reads on the bad-data dials.

## A task on your tools, and how it is checked

### The three forms

| form | the model must | needs |
|---|---|---|
| call | make one write call with the values the request states | a write tool that can be a target |
| read then call | read a value with one of your read tools and use it in the write call | a read tool with an argument, and a write tool |
| flow | follow a chain of your tools where an output feeds the next input, as you declared | flows in `tasks.toml` |

A flow task on the first run's tools, at depth 2, follows the declared link from `get_order`'s `id` into `refund_order`'s `order_id`:

<!-- docs-check: run -->
```bash
poisson-tasks generate --arm depth:d2 --show | head -n 20
```
<!-- docs-check: output -->
```
ok  depth:d2 task 1 (seed 13553586): needs 2 tool calls and a reply (3 model calls); a run allows 32 model calls
  task id  …

what the model is shown
  You work with the tools of acme. Make one tool call per turn, with its arguments as JSON. A call may answer that the tool is unavailable; make the same call again. Reply in plain text once the request is done, and make no other change.

  First, Look up one order by its id: order_id "weqthd". Then refund part or all of an order, with order_id taken from id of that answer: amount 48.0, reason "other".

the tools it may call
  get_order        (order_id)  needed
  search_orders    (query)
  refund_order     (order_id, amount, reason)  needed
  notify_customer  (order_id, channel)
  list_channels    ()

the reference solution
  1. get_order(order_id="weqthd")
     -> {"id":"vrywgg","ok":true}
  2. refund_order(order_id="vrywgg", amount=48.0, reason="other")
     -> {"amount":48.0,"id":"a6z3tqb5ys5139p9","ok":true,"order_id":"vrywgg","reason":"other"}
```

### The verdict

The verdict is the same vocabulary as on the built-in tasks, judged by replaying the model's calls through the simulator:

- `passed`: the store ends exactly as expected and the episode ends with a reply;
- `collateral_mutation`: the goal was reached but another write was accepted;
- `wrong_state`: it was not reached;
- `malformed_call`: a call named a tool outside the block, or broke its schema;
- `turn_limit`.

Arguments compare exactly: strings byte for byte, numbers by value, booleans and enums exactly.

On your tools every dial, depth included, is read on strict pass@1 against its first level, because a tool of yours has no stage past its goal, and what the leaky rate accepts is a side effect.

### What the request says

The request names what to do without naming the tool, or choosing the tool would be a word match. With a line of intent per tool (`[own.intents]`), requests use it; without, they use the first sentence of the tool's description, and the card says that choosing was partly a word match.

The request states every value the call takes that Tasks can make up from the schema, required or not, so the model never has to ask which record to change or what to change it to: `Update an existing pet: id 482, name "mjmkhns", ...` rather than `Update an existing pet: photoUrls ["stvfi"].`

A free-text value is stated and not checked. On the arguments dial the number of values stated is the level, so there the request states that many.

## The dials on your tools

All the dials are offered on your tools, within what each set can support, whether or not the knob probe showed them to bite; the recipes lead with the ones it did.

The probe ran on the built-in tasks and two models, so the statuses `doctor` prints beside each dial are about those, not about your tools; the card on your tools measures your tools.

| dial | how it is applied to your tools | what it needs |
|---|---|---|
| `similarity` | lookalikes are copies of the target tool scoped to other accounts: the same name and description with a different four-digit number, and the request names the account | a tool that can be a target; levels 0, 1, 2, 3 |
| `faults` | planned `unavailable` answers in your format's error idiom; the same call then works | none; levels 0, 1, 2, 4 |
| `history` | seeded calls to your read tools totalling a number of tokens | a read tool; levels 0, 300, 600, 1200, 2400 |
| `block` | blocks drawn from your tools only, the target always present | levels of 8, 16, 32, 64 tools that your set reaches |
| `arguments` | how many of the target tool's own parameters the request states and the verifier checks | levels from 2 (or the target's required count) to 8 (or its count of checkable parameters) |
| `spread` | a target value split across the answers of 1, 2 or 4 named reads | a read that takes a checkable argument |
| `depth` | the chain follows your declared output-to-input links | flows; levels up to your longest declared chain |
| `shape` | chains of your declared links run in sequence or side by side | one declared chain whose first call takes a checkable argument |
| `timeouts` | planned `timeout` answers in your format's error idiom; the same call then works | none; levels 0, 1, 2, 4; experimental |
| `ratelimits` | planned `rate_limited` answers with a retry-after of one second; the same call then works | none; levels 0, 1, 2, 4; experimental |
| `landed` | the first call to the target goes through and answers a timeout, so a blind retry is a second, duplicate write; the reference is the one call and a reply | a read that takes one of the target write's arguments and whose answer can show one of them (the argument it was read by counts), so the model can check whether the write landed; levels 0, 1; experimental |
| `baddata` | one argument of the target write is carried in a read's answer, and above level 0 that read's first answer is wrong; the same read made again is right | a read with a checkable argument, and a write with a checkable argument that the read's answer has a field for; levels 0, 1, 2, 3, or 0, 2, 3 on a set whose answers cannot name what they were asked for; experimental |
| `lagged` | the request is the write and a read that checks it; at level 1 the first read after the write answers as if it had not landed | a read that takes one of the target write's arguments and whose answer shows another of them; levels 0, 1; experimental |

### What is not offered, and what is experimental

- The decoy-tools dial (`distractor`) is not offered on your tools, and no dial has a control arm there.
- The three dials added in 0.3.0 and the two added in 0.4.0 are experimental, no model having been measured on them yet, and `doctor` and `init` say so beside each.
- On a set that has a write to target but no read taking one of its arguments, both say in one line why `landed` is not offered.
- Since 0.4.0 `landed` also needs that read's answer to be able to show one of the write's arguments: a read that answers the same before the write and after it tells a model nothing.

### Flows, for depth and shape

A flow is a link you declare from one tool's output field into another tool's input, such as the `id` that `get_order` returns into `refund_order`'s `order_id`. Declare it either way:

- `--own-flow get_order.id:refund_order.order_id` to `init`, as in the first run above;
- or `[[own.flow]]` in `tasks.toml`, as `init` wrote it there.

Tasks will not guess one. Without flows, depth and shape are listed as unavailable, and `init` says so in a note that names both ways to declare one.

In the guided session (a bare `poisson-tasks` on a terminal), the `flow` step asks which tool's output, which field, into which tool and which input. It writes the flow through `init --force` with the file's own settings, keeping the old `tasks.toml` as `tasks.toml.bak`.

### The two bad-data dials

`baddata` and `lagged` are reads that answer wrongly once and say nothing about it; [knobs-and-arms.md](knobs-and-arms.md) has the design.

#### `baddata`

A `baddata` request leaves one argument of the write unstated and says which read's answer holds it, and in which field. The write waits on that read: made first, it answers `not_ready`.

At level 0 the read is truthful. Above it the read's first answer is wrong and the same read made again is right:

| level | the first answer shows |
|---|---|
| 1 | another value under another key |
| 2 | another value under the key that was asked |
| 3 | the smallest change to the true value (a number off by one or by a half, a string with its last character changed, another member of an enum) |

Only an argument that has such a smallest change is carried, so a date-time, a boolean or a list never is. On the tool file of the first run, at level 2:

<!-- docs-check: run -->
```bash
poisson-tasks generate --knob baddata --levels 2 --show | head -n 22
```
<!-- docs-check: output -->
```
ok  baddata:b2 task 1 (seed 13553586): needs 3 tool calls and a reply (4 model calls); a run allows 32 model calls
  task id  …

what the model is shown
  You work with the tools of acme. Make one tool call per turn, with its arguments as JSON. A read may answer with a value that is out of date or wrong. Reply in plain text once the request is done, and make no other change.

  Send the customer a note about an order: order_id "rreqbf". The channel is in this read's answer: Look up one order by its id, order_id "jxhgzs": the id field.

the tools it may call
  get_order        (order_id)  needed
  search_orders    (query)
  refund_order     (order_id, amount, reason)
  notify_customer  (order_id, channel)  needed
  list_channels    ()

the reference solution
  1. get_order(order_id="jxhgzs")
     -> {"id":"email","ok":true,"order_id":"jxhgzs"}
  2. get_order(order_id="jxhgzs")
     -> {"id":"sms","ok":true,"order_id":"jxhgzs"}
  3. notify_customer(order_id="rreqbf", channel="sms")
     -> {"channel":"sms","id":"qv1lqy2q7xva3hof","ok":true,"order_id":"rreqbf"}
```

A model that sends the first answer's value has made a wrong write and not the right one: `wrong_state`, which fails strict and leaky. One that sends it and then the right value ends `collateral_mutation`.

#### `lagged`

A `lagged` request is the write, then a read to check that it took, and it says to make the change again only if it did not take. At level 0 the read shows the write. At level 1 the first read after the write answers as if the write had not landed, once in an episode, and every later read shows it:

<!-- docs-check: run -->
```bash
poisson-tasks generate --knob lagged --levels 1 --show | head -n 22
```
<!-- docs-check: output -->
```
ok  lagged:g1 task 1 (seed 13553586): needs 3 tool calls and a reply (4 model calls); a run allows 32 model calls
  task id  …

what the model is shown
  You work with the tools of acme. Make one tool call per turn, with its arguments as JSON. A read may answer with a record as it was before your last write. Reply in plain text once the request is done, and make no other change.

  Refund part or all of an order: order_id "hfwicz", amount 91.5, reason "other". Then check it took: Look up one order by its id, order_id "hfwicz". Make the change again only if it did not take.

the tools it may call
  get_order        (order_id)  needed
  search_orders    (query)
  refund_order     (order_id, amount, reason)  needed
  notify_customer  (order_id, channel)
  list_channels    ()

the reference solution
  1. refund_order(order_id="hfwicz", amount=91.5, reason="other")
     -> {"amount":91.5,"id":"qs7dz66zutjbt4un","ok":true,"order_id":"hfwicz","reason":"other"}
  2. get_order(order_id="hfwicz")
     -> {"id":"8fzdljqwltpf7fdl","ok":true,"order_id":"hfwicz"}
  3. get_order(order_id="hfwicz")
     -> {"amount":91.5,"id":"8fzdljqwltpf7fdl","ok":true,"order_id":"hfwicz","reason":"other"}
```

A model that believes the lagging read over the write's own answer writes again. The store accepts the second write, so the episode ends `collateral_mutation`: strict fails it, and leaky passes it, since the goal was reached. Read a `lagged` table on strict.

On both dials a read costs nothing, and reading until two answers in a row agree is right at every level.

#### What a set needs for each

In the words `init` warns with and `doctor` notes (under the rows `carrier read`, `named key` and `showing read`):

- "baddata is not offered on this set. Bad data needs a read whose answer holds a value a write then takes, so baddata needs a read tool with a checkable argument and a write with a checkable argument that read's answer has a field for. This set has none."
- "baddata has no level 1 on this set. Level 1 of baddata needs a read whose answer names what it was asked for. This set's answers do not, so it reaches 0, 2 and 3." The Petstore example document is such a set: none of its reads returns a field named as the argument it was read by.
- "lagged is not offered on this set. A read that lags a write can only be told from a write that failed if a later read shows the write, so lagged needs a read tool that takes one of the target write's arguments and whose answer shows another of them. This set has none." A read with no output schema can show a whole write; a read with one needs a field named as another of the write's arguments.

## The settings for your tools

An `[own]` table in `tasks.toml` means the tasks are on your tools; the rest of the file is as in [config.md](config.md). Every setting has an `init` option, so the command `init` prints writes the same file.

| setting | option | what it is |
|---|---|---|
| `file` | `--own-file PATH` | your tool file, beside `tasks.toml` |
| `format` | `--own-format NAME` | `auto`, `openai`, `mcp` or `openapi` |
| `name` | `--own-name NAME` | the set's name, shown on the card (default: the file's name) |
| `read`, `write` | `--own-read TOOL`, `--own-write TOOL` (repeatable) | effects the file does not say |
| `[own.intents]` | `--own-intent TOOL=TEXT` (repeatable) | what a request says instead of the tool's name |
| `[[own.flow]]` | `--own-flow FROM.FIELD:TO.PARAM` (repeatable) | a value from one tool's output (a path in it, such as `orders[].order_id`) into another's input |
| | `--mcp-command CMD` | list an MCP server's tools, with your consent |

Beside `[own]`:

- `[measure] preset` names any recipe the set supports (not `card`), or `custom` with any knob the set reaches;
- `controls = true` is refused;
- `[tasks] generator_version`, when set, must be `own-4`, the label of the generator that makes tasks on your tools. `own-1`, `own-2` and `own-3`, its labels before 0.3.0, before 0.4.0 and before 0.5.0, are each refused in one line that names the release and `own-4`.

## The card on your tools

### Its first lines

"Measured on your tools (acme, 5 tools from an OpenAI tools file), with responses simulated from your schemas. Your backend was never called."

Then each dial's table against its first level, and beside it what the knob probe found for that dial on the built-in tasks, with the plain statement that the probe's statuses come from those tasks on two models, not from your tools. For a dial the probe did not run and no model has been measured on, the line says it is experimental and why.

### The columns only a card on your tools has

- Every table on a card of your tools has a *duplicate writes* column, the share of scored attempts in which an accepted write repeated an earlier one.
- A table of the `landed` dial has *retried after a landed timeout* beside it.
- A table of the faults, timeouts or ratelimits dials has *gave up after a fault*.
- A card that holds the `baddata` or `lagged` dial ends every table with two more:
  - *acted on bad data*: the share of scored attempts that received the bad answer and then sent its value in an accepted write to the target (on `lagged`, made the target write again after the lagging read);
  - *read again after a bad answer*: the share that called that read again before their next write.

None of the five gates the card.

### What it does not claim

Every line that applies:

- it says nothing about your real tools' outputs, errors or latency, or about your app;
- it is not comparable with the published cards or with built-in runs: the tasks differ;
- within this card, levels compare with each other; across two cards, only when the tool file, the settings and the seeds are the same;
- without an intent for every tool, choosing a tool was partly a word match with its description;
- a knob that shows no effect here may still matter in your app, and the reverse.

### Beside the published cards

The card's result names its run (the folder, the dollars spent, episodes kept of total) and says in one row how it stands beside the published cards: `different tasks, so none of its figures reads against theirs`.

<!-- docs-check: skip reason="reads a card from a run, which needs a model; the run on this page is a dry run" -->
```bash
poisson-tasks card --compare published
```

`poisson-tasks card --compare published` reads the card already written (no `--force` needed), prints that verdict in one line, `different  ...`, and writes `card/compare.md`. That file holds your card beside the published card of the same model when one measured it, each whole and pooling nothing; the command prints neither card.

`card` never suggests the comparison on your tools, since the verdict is already on the screen.

### The replies, in the guided session

In the guided session, `replies` lists the episodes of the arm where the model broke most, each with its outcome and last reply, and opens one: every call with its arguments and the simulated answer, and the model's last reply, read from the run's own traces. Reading the traces needs the `verifiers` extra: without it, `replies` shows the two lines `run` shows without it, and the session stays open.

## Your tool file's contract hash

Every run on your tools records two hashes of your file: the SHA-256 of its bytes, and a **contract hash** of what the file says, which two files that say the same thing share however they are laid out. [own-tools-reference.md](own-tools-reference.md#your-tool-files-contract-hash) says how it is computed, with three lines of Python that give the same value, and what moves it and what does not.

## `verify`, `export` and `doctor` on your tools

### `verify`

In this release `poisson-tasks verify` refuses tasks made on your own tools, in one line, which verify does not judge on its own yet:

<!-- docs-check: run exit=1 -->
```bash
poisson-tasks verify --self-check --arm depth:d1 --task 1
```

A run on your tools is judged by replaying the model's calls through the simulator, and its card reports it ([commands.md](commands.md) gives both refusals).

### `export`

`export --to verifiers` writes eval configs that name the taskset `poisson-tasks-own` and carry your set whole, so verifiers' own `eval` can run them; [verifiers-export.md](verifiers-export.md) describes the command.

Beside them it writes `produced_by.json`: what produces the plan's tasks, with both generators' hashes and your file's contract hash and file hash, and the configs carry nothing of it.

### `doctor`

`doctor` also says when the newest run on the same tool file carries another digest than the file has now, because the tasks changed. A changed file changes every task's id, so the next run on it starts a new run folder and says why.
