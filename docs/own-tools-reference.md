# Your own tools: what is refused, how the responses are made, and the contract hash

The reference half of [own-tools.md](own-tools.md): what Tasks refuses, the rules its simulator answers your tools by, and how your tool file's contract hash is computed. The examples use the tool file of that page's first run:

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

A set is refused as a whole when fewer than 2 usable tools remain, more than 256, or no usable tool can be a target. A set with no tool that writes is read, since a read can take a value a call is checked on, but a task targets a write, so `init` refuses it in one line; `--own-write` declares a tool that writes.

## How the responses are made

Everything is pure: no clock but a fixed one, no randomness but the keyed draw, and no network.

### Answers to calls and reads

- A call the task expects, or any read, answers with a JSON object. When the tool has an output schema, the object conforms to it, with values drawn from the file's digest, the seed, the tool and its arguments; otherwise it is `{"ok": true, "id": "<value>"}`.
- Strings respect `format`, enums and bounds.
- The draw depends on the call's content and not on its position, so the same call in the same episode always gets the same answer.
- The values a task needs (a value that one call hands the next) sit in a named string field of a response, chosen when the task is made.

### Answers to writes

A write that is accepted answers with what it was sent: every argument under its name.

- When the tool has an output schema, each argument goes into the matching field of the tool's output schema when the value fits that field (drawn as usual when it does not).
- When the tool has no output schema, each goes beside `ok` and `id` (an argument named `id` is the answer's `id`).

The values a task hands from one call to the next are placed after that, so a value the task serves is never overwritten.

### Errors

Errors come in each format's own idiom:

| format | an error is |
|---|---|
| OpenAI tools | `{"error": {"code": "...", "message": "..."}}` |
| MCP | a result with `isError: true` and the message as text |
| OpenAPI | `{"status": 404, "detail": "..."}` |

Your own agent reaches the tools over MCP whatever the file's format, so there `test`, `serve` and `ToolSession.call` also mark a failed call as an error (`isError`, `is_error`).

| code | status | when |
|---|---|---|
| `not_found` | 404 | |
| `invalid_arguments` | 422 | |
| `not_ready` | 409 | a step before its prerequisite |
| `unavailable` | 503 | a planned fault |
| `timeout` | 504 | a planned timeout: whether the call went through is not known |
| `rate_limited` | 429 | a planned rate limit, with `retry_after: 1` beside the message in the OpenAI and OpenAPI idioms |

### The store

A small store of records keyed by the values the task names.

- A write the task expects moves its record; any other accepted write is recorded as a side effect.
- The store keeps every accepted write, and a read reflects them. After a write, a read whose checkable arguments all name values the write was sent, under the same names, answers with the written values (the latest such write wins).
- Before any such write, and for a read that shares no argument name with a write, a read answers as it always did.
- The expected write made a second time is accepted and recorded as a side effect and as a duplicate write, because Tasks cannot know that a write of yours is idempotent.

### Reads on the bad-data dials

On a `baddata` or `lagged` arm, and on no other, a read's answer also says what it was asked. The call's arguments are placed in it by the rule a write's answer follows: each under its own name in the matching field of the output schema when the value fits that field, or beside `ok` and `id` when the tool has no output schema.

An answer for another record can then be told from an answer for the record asked. A read whose output schema has no field named as one of its arguments cannot say it. On every other dial a read answers as before.

- On a `baddata` arm above level 0, the one read the request names answers wrongly the first time it is made and correctly from then on.
- On a `lagged` arm at level 1, the first read that would show the target write answers as if the write had not landed, once in an episode, and every later read shows it.

Neither is an error: both come back in the tool's ordinary answer shape, with nothing on them to say so.

### What is not compared

A value the tool file gives as plain text is stated in the request and not compared, because nothing in the file says that it is anything but words. An attempt that sends another value there still passes. `init`, `doctor`, `generate`, `run`, `test` and `verify` name each such argument of the tasks they are about, under two rows, and `card` names those of the tasks a run made, under what the card does not claim:

| row | the argument | what makes it compared |
|---|---|---|
| `not compared` | plain text: a string, or an argument with no type, that has no format, list of values or length | `"minLength": 1` on it, which says that it is never empty. Beside some patterns Tasks can then make up no value; there it takes the pattern's place, and the row says so |
| `not stated` | one with a `pattern`, or another limit, that no value Tasks can make up fits. No request states it, and the value an attempt gives there is not compared | a limit that a made-up value can fit: for an id with a `pattern`, `"minLength": 1` in the pattern's place |

- A row names six arguments at most, required ones first, and says where the rest are listed. The documents hold them all, as [`not_compared`](commands.md#machine-outputs).
- A tool that changes something is in no task when all its arguments are plain text, when it has none, or when it needs one that no value fits, unless tasks call it on the way along a flow you declared: `depth` goes eight calls deep at most, so of a longer chain it calls the last eight. `init` and `doctor` name each in a `never asked` row, with the reason, and what makes tasks ask for it where something does.
- `generate`, `run` and `test` read every task. `init` and `doctor` read 1,000 of a plan's tasks at most, as many of each level, and the row says when that is not every one.
- An id that one call reads and a later call uses, as on a declared flow, is held by the same rule, on both ends.
- Either change is a change to the tool file, so it makes new tasks, and earlier runs no longer compare with them. On `arguments`, whose levels are how many compared values a call carries, it can also change which levels there are, and the settings file then has to name one of those.
- With `"minLength": 1` a note or a memo is compared too, byte for byte. Leave it plain text unless your agent has to send it word for word.
- `landed`, `baddata` and `lagged` need a read with an argument that is compared. Where a set has the read and its argument is plain text, the line that says the dial is not offered names both, and with `"minLength": 1` on the argument the dial is offered.

### An agent that also writes a ticket or a log

A job asks for one change. An agent that makes it and then records a ticket, because its team's rule is to, has made a change the job did not ask for, and every job ends `collateral_mutation`. If your agent always does so, say that the tool only reads: give `--own-read record_ticket` to `init`, or add the tool to `read` under `[own]` in `tasks.toml`.

The ticket then counts for nothing, and the same agent passes the jobs it does right. What you give up:

- **Nothing judges the tickets.** One with a wrong value, two of them or none at all passes too.
- **No job asks for a ticket**, so nothing tests that your agent can write one.
- **On `baddata`, `lagged` and `spread` a job can use the tool as a lookup**, as in "The order_id is in this read's answer: Record a ticket about an order". Leave those dials out.
- **The jobs are new ones**, so earlier runs no longer compare with them.

### Two limits of the judge, for now

- On a `shape` arm, two jobs can make the same middle call: the same tool with the same arguments, such as a lookup whose one argument is a two-value enum. Such a call is taken as the step of the job listed first that has not made it yet. For now, a run that does the jobs in the order the request lists them is judged right; in another order, the repeated call is answered `not_ready` when that earlier job has not made the step before it, and a correct run can be judged wrong.
- Numbers are compared as floats for now. Two integers are taken as equal when they round to the same float, which happens only when one of them is above `2**53` (9,007,199,254,740,992) in size: `9007199254740993` is taken as equal to `9007199254740992`. An integer argument larger than the largest float, about 1.8 × `10**308`, cannot be made a float, and an episode that sends one where it is compared is judged `verifier_error`.

## Your tool file's contract hash

Every run on your tools records, before its first request, two hashes of your file beside the generators' ([reading-a-card.md](reading-a-card.md) shows where the card prints them).

- The file's own hash is the SHA-256 of its bytes, the digest `init` shows.
- The **contract hash** is the SHA-256 of what the file says, written one fixed way, so that two files that say the same thing have the same contract hash however they are laid out.

### How it is computed

1. Read the file's bytes. Each command makes its plan from the file as it is when the command starts; a plan already made, such as the one an exported config carries, refuses a file whose bytes have changed since, because its tasks have changed.
2. Parse them as Tasks parses a tool file: as JSON, or else as YAML.
3. Write what was parsed in JSON's own terms: a YAML date or time becomes its ISO text (`2026-10-26`), and a key that is not text becomes its JSON text (an OpenAPI document's unquoted `200:` becomes `"200"`). A value JSON cannot carry (NaN, an infinity, binary data, a set, or two keys that become one, such as `200` and `"200"`) is refused in one line that names the place, and nothing is spent or written.
4. Write it as JSON with the keys sorted, no spaces, the text as UTF-8 and no escapes for characters beyond ASCII.
5. Take the SHA-256 of those bytes, in lower-case hex, with nothing added in front.

For a JSON file that is three lines of Python, with nothing of this package; on the first run's tool file it gives the same value as `poisson_tasks.provenance.tool_spec_hash`:

<!-- docs-check: run -->
```python
import hashlib, json
doc = json.loads(open("tools.json", "rb").read())
print(hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")).hexdigest())

from poisson_tasks import provenance
print(provenance.tool_spec_hash(open("tools.json", "rb").read()))
```
<!-- docs-check: output -->
```
cf8af7f03f9931e506b7ba9a67ad16386c55be943bc2eb31e1f97e1d0b659157
cf8af7f03f9931e506b7ba9a67ad16386c55be943bc2eb31e1f97e1d0b659157
```

### What moves it and what does not

**What does not move it:**

- whitespace and indentation;
- the order of the keys in any object;
- JSON against YAML for the same document;
- `\u00e9` against `é`;
- a YAML date against the same text in quotes.

**What moves it:**

- any change to a string (one character of a description is enough);
- the order of a list;
- a value added or removed;
- a number's type (`1` and `1.0` are two values).

Text is hashed as it was written, with no Unicode normalisation, so an `é` written as one character and as `e` with an accent are two contracts.

The hash covers the whole file you gave, not only the tools Tasks kept from it: the file is the contract you bring and version, so a change Tasks does not read, such as a refused tool, an `info.version` or a server URL, moves it too.

### A reformatted file

**A reformatted file keeps its contract hash and still gives other tasks.** Tasks draws every task from the file's bytes, so the same tools with other whitespace give other tasks, with other ids.

`card --compare` between two such runs says so: they share one tool contract, but the file was reformatted, and tasks are drawn from the file's bytes, so their tasks differ, and no figure of one is set beside the other's.
