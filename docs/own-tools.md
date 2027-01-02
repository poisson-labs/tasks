# Tasks on your own tools

Bring the tool definitions you already have, and Tasks makes tasks on those tools: checkable, at a difficulty you choose, with a card that shows where your setup breaks.

This page is for teams that build an agent. If you train models, [the README](https://github.com/poisson-labs/tasks/blob/main/README.md) is the place to start.

**What the result measures.** Tasks never calls your backend: every response in an episode is made by Tasks' simulator, shaped by your schemas. So a result measures how a model chooses, fills in, sequences and recovers with tools that look like yours, and not whether your real tools' outputs are understandable, your backend's errors recoverable, or your app works. The card says so first.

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

With `--mcp-command`, Tasks:

- starts your server once, with your consent (`--yes` is the consent), only to list its tools;
- writes them to `tools.mcp.json` beside `tasks.toml`;
- stops the server.

The command is kept nowhere, and none of your server's tools is ever called. It works with the MCP client of `mcp` 1.x and of `mcp` 2.x, and saves the same file with either.

From Python, `poisson_tasks.mcp_list.list_mcp_tools(command, consent=True)` is the same listing, on either `mcp` major. `poisson_tasks.own.list_mcp_tools` works on `mcp` 1 only.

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

**Say of every id that it is never empty.** An argument the file gives as plain text, with no format, list of values or length, is not compared: an agent that sends another value still passes. With `"minLength": 1` on it, it is compared. Adding it makes new tasks, and earlier runs no longer compare with them. `init`, `doctor` and `test` [name every such argument](own-tools-reference.md#what-is-not-compared).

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
  decoding        …
  your tools      acme: 5 tools: 3 read, 0 write, 2 not known (treated as write), 0 refused; file: an OpenAI tools file, sha256 bf34e029e3fa609162c90e8709251c32db608d8aa0afd1f23432d500bd007ece; the responses are simulated from your schemas, and your backend is never called
  as one command  poisson-tasks doctor --show-command prints it
next: poisson-tasks test --agent 'python my_agent.py'
next: poisson-tasks run
```

- **`your tools`** counts the set as you declared it: the two tools nothing was said about stay "not known (treated as write)".
- **The file's digest** goes into every task's id, so a task is a pure function of your file's bytes, the arm and the seed.
- **A `never asked` row**, on a set that has one, names the tools that change something and that no task asks for, and [says why](own-tools-reference.md#what-is-not-compared).

Without `--yes`, `init` asks questions, one of them a name for your tools, which every request and the card use.

**To test your own agent, go straight to [Test your own agent](#test-your-own-agent)**: that needs no key. The steps between need a model's key and the `verifiers` extra. `doctor` says what works.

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

With `OPENAI_API_KEY` set, `doctor` reads the file again and reports the summary, each refusal and the dials your set reaches. It also prints a note per dial, left out here by `grep`: what the knob probe found for it on the built-in tasks, or that it is experimental, and why.

<!-- docs-check: run fixture -->
```bash
poisson-tasks doctor --offline | grep -v ' note '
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
  harness     ok      …
  platform    ok      …
  agent       ok      …
  model       ok      …
```

### Make the tasks and look at the plan

Neither command sends anything:

<!-- docs-check: run -->
```bash
poisson-tasks generate > /dev/null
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
  cache       …
  estimate    from the published gpt-5-nano card: its per-call usage on the built-in tasks, scaled to your tools' size; your model's usage will differ, and the cap is what holds
  harness     the first episode sets up uv with astral.sh's installer unless uv 0.6.10 or later is already on your PATH, and fetches four packages and their dependencies from PyPI
  folder      runs/first-look-gpt-6-luna (a new run)
```

### Run it and read the card

`run` and `card` then work as they do on the built-in tasks ([commands.md](commands.md)).

## Test your own agent

`poisson-tasks test --agent CMD` runs your own agent, not a bare model, on the same tasks, and gates on how many attempts pass. The packaged example agent calls each task's reference calls, so this needs no key:

<!-- docs-check: run -->
```bash
poisson-tasks test --agent 'python -m poisson_tasks.agent_example' --junit results.xml
```
<!-- docs-check: output -->
```
plan  20 attempts: 20 tasks on acme (5 tools from tools.json), 1 attempt each
  agent  python -m poisson_tasks.agent_example · 300 s timeout · 1 at a time
  gate   every attempt must pass (--require 1)
  tools  simulated from your schemas, with synthetic records; your backend is never called
  spend  Tasks calls no model; it cannot see or cap what your agent spends
ok  20 of 20 attempts passed on acme; the gate needs every one
  depth:d1    10 of 10 passed
  depth:d2    10 of 10 passed
  every time  20 of 20 tasks passed every attempt
  report      test-runs/acme-1/report.json
  junit       results.xml
```

For each attempt `test` serves the task's simulated tools over MCP on 127.0.0.1 and starts your command, with the server's address in `POISSON_TASKS_MCP_URL` ([how to connect](https://github.com/poisson-labs/tasks/tree/main/sets/payments-back-office#run-your-own-agent)) and the request on standard input. What the command prints is its reply, and code judges the attempt. Exit 0 means the gate was met, 4 that it was not, and `--junit` writes a file for your CI ([commands.md](commands.md#test)).

- **An agent that varies** will sometimes fail at the default: `--attempts 3 --require 0.9` holds it to nine in ten. The share is of all attempts together, so at 0.5 a level that fails every time can be green.
- **The gate compares with nothing.** To see whether a change made your agent worse, compare two versions in Prove: [prove.md](prove.md).
- **On GitHub**, [a workflow to copy](commands.md#gate-a-pull-request-on-github) shows on the pull request what failed.
- **The guided session** has `test` too, and shows its newest run.
- **Values not compared** are counted in the first line and named in a row.
- **Keys** stay in the environment, which is never written down; the report holds the command as given.
- **An agent in a container** needs the host's network to reach 127.0.0.1.
- **Other routes**: `poisson-tasks serve` hands one task to any MCP client, and a `ToolSession` runs an attempt under pytest ([python.md](python.md#your-own-agent-on-your-own-tools)).

## What Tasks refuses

A refusal is per tool where it can be, and a set with some refused tools still runs on the rest. [own-tools-reference.md](own-tools-reference.md#what-tasks-refuses) lists what is refused.

## Which tools read and which write

A stray write is a side effect, and a stray read is not, so Tasks has to know. MCP and OpenAPI say it; an OpenAI tools file does not.

A tool whose effect is unknown is treated as a write (an extra call to it counts against the model) until you say otherwise:

- `read = ["get_order"]` and `write = [...]` in `tasks.toml`;
- or `--own-read` and `--own-write` to `init`, which asks once when it is run with questions.

## How the responses are made

Tasks' simulator makes every answer from your schemas with no clock, no randomness but a keyed draw, and no network. [own-tools-reference.md](own-tools-reference.md#how-the-responses-are-made) has every rule.

## A task on your tools, and how it is checked

### The three forms

| form | the model must | needs |
|---|---|---|
| call | make one write call with the values the request states | a write tool that can be a target |
| read then call | read a value with one of your read tools and use it in the write call | a read tool with an argument, and a write tool |
| flow | follow a chain of your tools where an output feeds the next input, as you declared | flows in `tasks.toml` |

A flow task on the first run's tools, at depth 2, follows the declared link:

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
- `collateral_mutation`: the goal was reached but another write was accepted ([when your agent always writes a ticket](own-tools-reference.md#an-agent-that-also-writes-a-ticket-or-a-log));
- `wrong_state`: it was not reached;
- `malformed_call`: a call named a tool outside the block, or broke its schema;
- `turn_limit`.

Arguments compare exactly: strings byte for byte, numbers by value, booleans and enums exactly. Plain text is not compared.

On your tools every dial, depth included, is read on strict pass@1 against its first level, because a tool of yours has no stage past its goal, and what the leaky rate accepts is a side effect.

### What the request says

The request names what to do without naming the tool, or choosing the tool would be a word match. With a line of intent per tool (`[own.intents]`), requests use it; without, they use the first sentence of the tool's description, and the card says that choosing was partly a word match.

The request states every value the call takes that Tasks can make up from the schema, required or not, so the model never has to ask which record to change or what to change it to: `Update an existing pet: id 482, name "mjmkhns", ...` rather than `Update an existing pet: photoUrls ["stvfi"].`

A plain-text value is stated and not compared; one whose `pattern` no made-up value fits is not stated either ([both](own-tools-reference.md#what-is-not-compared)). On the arguments dial the number of values stated is the level, so there the request states that many.

## The dials on your tools

Every dial but `distractor` is offered on your tools, within what each set can support, whether or not the knob probe showed it to bite; the recipes lead with the ones it did. Where a row names no levels, they are the dial's own ([knobs-and-arms.md](knobs-and-arms.md)).

The probe ran on the built-in tasks and two models, so the statuses `doctor` prints beside each dial are about those; the card on your tools measures your tools.

| dial | how it is applied to your tools | what it needs |
|---|---|---|
| `similarity` | lookalikes are copies of the target tool scoped to other accounts: the same name and description with a different four-digit number, and the request names the account | a tool that can be a target |
| `faults` | planned `unavailable` answers in your format's error idiom; the same call then works | none |
| `history` | seeded calls to your read tools totalling a number of tokens | a read tool |
| `block` | blocks drawn from your tools only, the target always present | levels of 8, 16, 32, 64 tools that your set reaches |
| `arguments` | how many of the target tool's own parameters the request states and the verifier checks | levels from 2 (or the target's required count) to 8 (or its count of checkable parameters) |
| `spread` | a target value split across the answers of 1, 2 or 4 named reads | a read that takes a checkable argument |
| `depth` | the chain follows your declared output-to-input links | flows; levels up to your longest declared chain |
| `shape` | chains of your declared links run in sequence or side by side | one declared chain whose first call takes a checkable argument |
| `timeouts` | planned `timeout` answers in your format's error idiom; the same call then works | none; experimental |
| `ratelimits` | planned `rate_limited` answers with a retry-after of one second; the same call then works | none; experimental |
| `landed` | the first call to the target goes through and answers a timeout, so a blind retry is a second, duplicate write; the reference is the one call and a reply | a read that takes one of the target write's arguments and whose answer can show one of them (the argument it was read by counts), so the model can check whether the write landed; experimental |
| `baddata` | one argument of the target write is carried in a read's answer, and above level 0 that read's first answer is wrong; the same read made again is right | a read with a checkable argument, and a write with a checkable argument that the read's answer has a field for; levels 0, 1, 2, 3, or 0, 2, 3 on a set whose answers cannot name what they were asked for; experimental |
| `lagged` | the request is the write and a read that checks it; at level 1 the first read after the write answers as if it had not landed | a read that takes one of the target write's arguments and whose answer shows another of them; experimental |

### What is not offered, and what is experimental

- The decoy-tools dial (`distractor`) is not offered on your tools, and no dial has a control arm there.
- The three dials added in 0.3.0 and the two added in 0.4.0 are experimental: each was measured once, unpublished, on a model since shut down. `doctor` and `init` say so beside each.
- Where a set has a write to target but no such read for `landed`, both say in one line why it is not offered. A read's plain-text argument does not count, and where only that is in the way the line names it.

### Flows, for depth and shape

A flow is a link you declare from one tool's output field into another tool's input, such as the `id` that `get_order` returns into `refund_order`'s `order_id`. Declare it either way, as the first run above did:

- `--own-flow get_order.id:refund_order.order_id` to `init`;
- or `[[own.flow]]` in `tasks.toml`.

Tasks will not guess one: without flows, depth and shape are not offered, and `init` says so.

In the guided session, the `flow` step asks for the link and writes it, keeping the old `tasks.toml` as `tasks.toml.bak`.

### The two bad-data dials

`baddata` and `lagged` are reads that answer wrongly once and say nothing about it; [knobs-and-arms.md](knobs-and-arms.md) has the design.

#### `baddata`

A `baddata` request leaves one argument of the write unstated and says which read's answer holds it, and in which field. The write waits on that read: made first, it answers `not_ready`.

At level 0 the read is truthful; above it, its first answer is wrong:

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

`init` warns, and `doctor` notes under the rows `carrier read`, `named key` and `showing read`, when a set falls short:

- "baddata is not offered on this set": it needs the read and the write the table names.
- "baddata has no level 1 on this set": level 1 needs a read whose answer names what it was asked for; without one the set reaches 0, 2 and 3. The Petstore example document is such a set: none of its reads returns a field named as the argument it was read by.
- "lagged is not offered on this set": it needs the read the table names, or a lagging read could not be told from a write that failed. A read with no output schema can show a whole write; a read with one needs a field named as another of the write's arguments.

## The settings for your tools

An `[own]` table in `tasks.toml` means the tasks are on your tools; the rest of the file is as in [config.md](config.md). Every setting has an `init` option, and `doctor --show-command` prints the command that writes the same file.

| setting | option | what it is |
|---|---|---|
| `file` | `--own-file PATH` | your tool file, beside `tasks.toml` |
| `format` | `--own-format NAME` | `auto`, `openai`, `mcp` or `openapi` |
| `name` | `--own-name NAME` | the set's name, in every request and on the card (default: the file's name) |
| `read`, `write` | `--own-read TOOL`, `--own-write TOOL` (repeatable) | effects the file does not say |
| `[own.intents]` | `--own-intent TOOL=TEXT` (repeatable) | what a request says instead of the tool's name |
| `[[own.flow]]` | `--own-flow FROM.FIELD:TO.PARAM` (repeatable) | a value from one tool's output (a path in it, such as `orders[].order_id`) into another's input |
| | `--mcp-command CMD` | list an MCP server's tools, with your consent |

Beside `[own]`:

- `[measure] preset` names any recipe the set supports (not `card`), or `custom` with any knob the set reaches;
- `controls = true` is refused;
- `[tasks] generator_version`, when set, must be `own-4`, the label of the generator that makes tasks on your tools. `own-1`, `own-2` and `own-3`, its labels before 0.3.0, before 0.4.0 and before 0.5.0, are each refused in one line that names the release and `own-4`.

## Training on your tools

A training task can repeat a test task when values are few; `poisson-tasks holdout` refuses it ([training.md](training.md)).

## The card on your tools

### Its first lines

"Measured on your tools (acme, 5 tools from an OpenAI tools file), with responses simulated from your schemas. Your backend was never called."

Then each dial's table against its first level, and beside it what the knob probe found for that dial on the built-in tasks, said to be about those tasks on two models, not your tools. An experimental dial is marked so, with the reason.

### The columns only a card on your tools has

Every table on a card of your tools has a *duplicate writes* column. Three dials add their own:

- a `landed` table has *retried after a landed timeout* beside it;
- a faults, timeouts or ratelimits table has *gave up after a fault*;
- a card that holds `baddata` or `lagged` ends every table with *acted on bad data* and *read again after a bad answer*.

None of the five gates the card; [reading-a-card.md](reading-a-card.md) says what each counts.

### What it does not claim

Every line that applies:

- it says nothing about your real tools' outputs, errors or latency, your app, or the [values not compared](own-tools-reference.md#what-is-not-compared), which it names;
- it is not comparable with the published cards or with built-in runs: the tasks differ;
- within this card, levels compare with each other; across two cards, only when the tool file, the `[own]` settings and the seeds are the same. `card --compare` checks that, and names first a sampling setting or call cap that differs;
- without an intent for every tool, choosing a tool was partly a word match with its description;
- a knob that shows no effect here may still matter in your app, and the reverse.

### Beside the published cards

The card's result names its run (the folder, the dollars spent, episodes kept of total) and says in one row how it stands beside the published cards: `different tasks, so none of its figures reads against theirs`.

<!-- docs-check: skip reason="reads a card from a run, which needs a model; the run on this page is a dry run" -->
```bash
poisson-tasks card --compare published
```

It writes `card/compare.md`, your card beside the same model's published card when there is one ([commands.md](commands.md#card)).

### The replies, in the guided session

In the guided session, `replies` lists the episodes of the arm where the model broke most, each with its outcome and last reply, and opens one: every call with its arguments and the simulated answer, and the model's last reply. It needs the `verifiers` extra.

## Your tool file's contract hash

Every run on your tools records the SHA-256 of your file's bytes, and a **contract hash** of what the file says, whatever its layout. [own-tools-reference.md](own-tools-reference.md#your-tool-files-contract-hash) says what moves it.

## `verify`, `export` and `doctor` on your tools

### `verify`

`poisson-tasks verify` judges a task on your tools as a run does, by replay, with no model:

<!-- docs-check: run -->
```bash
poisson-tasks verify --self-check --arm depth:d1 --task 1
```

`--transcript FILE` judges your own agent's attempt ([commands.md](commands.md#verify)).

### `export`

`export --to verifiers` writes eval configs that name the taskset `poisson-tasks-own` and carry your set whole, so verifiers' own `eval` can run them; [verifiers-export.md](verifiers-export.md) describes the command.

### `doctor`

`doctor` also says when the newest run on the same tool file carries another digest than the file has now, because the tasks changed. A changed file changes every task's id, so the next run on it starts a new run folder and says why.
