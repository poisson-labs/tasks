# Using it from Python

Everything the command does is a library, and you can use the library without the command: make tasks, judge answers, check a contrast, hand tasks to another runner, read the published cards and read your own tools. This page shows each piece with a snippet you can run. The names on it are the package's public API; a name that starts with an underscore is not.

Generating a task needs the tokenizer file, a 3.6 MB file the package fetches once, because it counts tokens in the way the published cards do. `poisson-tasks init` offers to fetch it, `poisson-tasks doctor --fix --yes` fetches it, and so does:

<!-- docs-check: skip reason="fetches the tokenizer file over the network; the job puts the file in place before it runs the blocks" -->
```bash
python -m poisson_tasks.fetch_encoding
```

## One task, and the verdict on an answer

An arm is one setting of one dial. `ArmSpec` names it with six fields: the knob, the level, the control (a higher level this arm stands in for, or none), the strictness, the split and the generator version. `generate(arm, seed)` returns the task: its prompts, the tools in the order the model sees them, the goal, a reference solution with what the domain returns for every call, the wrong answers it ships with, and the hashes that identify it. `verify` judges a transcript against it with no model.

<!-- docs-check: run -->
```python
from poisson_tasks.knobs import ArmSpec
from poisson_tasks.tasks import FormatSpec, Turn, generate, verify

arm = ArmSpec("depth", 3, None, "strict", "eval", "0")
bundle = generate(arm, seed=7)

turns = tuple(Turn("", (call,), "tool_calls") for call in bundle.reference_calls)
turns += (Turn("Done.", (), "stop"),)

verdict = verify(bundle, turns, True, False, FormatSpec("direct", ()))
assert verdict.label == "passed"
print(bundle.task_id)
print(verdict.label)
```
<!-- docs-check: output -->
```
6e74f5d8d64618452501004f317f64fe412ec389675f6406163bc4be687cfdf6
passed
```

`generate(arm, seed)` returns a `TaskBundle`. The fields a user reads:

| field | what |
|---|---|
| `task_id` | a digest over everything below; two equal ids are the same task |
| `arm_id` | which arm generated it, e.g. `depth:d3` |
| `seed`, `split` | the draw. `eval` and `train` draw record ids from disjoint word lists, so on the built-in tasks no eval task can equal a train task. On your own tools one can, where the values are few; [`poisson-tasks holdout`](training.md) compares them |
| `system_prompt`, `prompt` | what the model is shown. `prompt` is a string on a plain arm, and a message list on a control arm, which seeds history |
| `tools` | the tool block, as JSON schemas, in the order the model sees them |
| `goal` | `(class, record_id, stage)` -- what counts as done |
| `reference_calls`, `reference_observations` | one correct solution, and what the domain returns for it |
| `negative_controls` | wrong answers, keyed by the outcome each should earn |
| `verifier` | the strictness this task is judged under |
| `pins` | the pin-ledger measurements taken off this bundle (see [knobs-and-arms.md](knobs-and-arms.md)) |
| `engine_hash`, `generator_hash` | what produced it. A task whose hashes differ from the ones a card recorded is not the task that card measured |

`initial_state` and `expected_final_state` are the ledger before and after, as sorted
`(class, record_id, stage, token)` rows.

`verify(bundle, turns, ended_with_reply, turn_limit_hit, fmt)` returns a `Verdict`, and is a pure function of those five arguments: no clock, no network, no model. (A sixth, optional `spec`, names the mock domain's table; leave it out and the package's own is used.) `ended_with_reply` is yours to say: give `False` for a last message with no text, which is no reply wherever Tasks judges an attempt itself. Its `label` is one of ten: `passed` when the ledger ends exactly at the goal with nothing else moved and the episode ended with a reply, and otherwise the first of `malformed_call`, `turn_limit`, `overshoot`, `wrong_state` and `collateral_mutation` that matches. `verifier_error`, `replay_mismatch`, `api_error` and `wall_timeout` are assigned by whatever ran the episode, never by `verify`. Every episode is judged strict and leaky at once (`strict_label` and `leaky_pass`). [The task](the-task.md) describes the domain and the verdicts.

`poisson_tasks.outcomes.describe(label)` gives each label's plain sentence, the one `verify` and the cards print.

`poisson-tasks verify` does the same from the command line, with a task's own answers or an attempt of yours ([commands.md](commands.md) has its refusals). It judges tasks made on your own tools too, by replaying the calls through the simulator, and it compares the tool answers an attempt holds with the ones the replay gives.

## Arms by their id

A user names an arm by its id, such as `depth:d3`, and never by six fields. `arms.arm_from_id` is the inverse of `knobs.arm_id`; the other three fields are given by name.

<!-- docs-check: run -->
```python
from poisson_tasks import arms
from poisson_tasks.knobs import arm_id

arm = arms.arm_from_id("depth:d3")
print(arm)
print(arm_id(arm))
print(arms.arm_from_id("faults:f2", strictness="leaky", generator_version="0").strictness)
```
<!-- docs-check: output -->
```
ArmSpec(knob='depth', level=3, control=None, strictness='strict', split='eval', generator_version='4')
depth:d3
leaky
```

An id that is not written the way `arm_id` writes it (`bogus:d1`, or `depth:d03` for `depth:d3`) is refused in one line that names what is wrong. The level is not judged here. The settings file takes only the levels the published cards measured; the export config takes any level the generator can make, and warns when no published card measured it, as for `depth:d4`.

## A contrast, held to the pin ledger

Two arms of one knob should differ in that knob and in nothing else. The pin ledger is thirty-one equalities across the arms of a contrast, measured on the generated tasks; [knobs-and-arms.md](knobs-and-arms.md) lists them. `check_pins` runs them, and `arms.describe_pins` turns the report into one sentence.

<!-- docs-check: run -->
```python
from poisson_tasks import arms
from poisson_tasks.knobs import check_pins
from poisson_tasks.tasks import generate

ids = ["depth:d1", "depth:d3", "depth:d8"]
bundles = {i: generate(arms.arm_from_id(i, generator_version="0"), 404) for i in ids}
report = check_pins(bundles)
print(report.refused)
print(arms.describe_pins(report))
```
<!-- docs-check: output -->
```
False
The depth contrast across depth:d1, depth:d3 and depth:d8 holds everything but the depth level fixed.
```

A contrast that breaks a row is refused before any model runs: `report.refused` is true and `report.violations` names the rows.

## Task ids and the generator version

A task's id is a hash of the task, the generator's source and a short label, the generator version. Change any of them and the id changes. Two labels give the same prompt, tools, goal and reference solution, and different ids.

- The command and the settings file use the package's default label, `arms.DEFAULT_GENERATOR_VERSION`, and never ask. `poisson-tasks generate --generator-version` and `[tasks] generator_version` set another, for a library user who needs to reproduce tasks made under another label. The settings file refuses the labels the default has left (`"1"`, `"2"` and `"3"`), since no release at one of them made the tasks this generator would make under it; [config.md](config.md) has the line.
- Both published cards were measured at label `"0"`, on an earlier build of the generator: their generator hash is that build's at `"0"`. The tasks they hold regenerate today with the same text, and with other ids, so `card --published` says each card is *not current for this install*, and a run's card cannot be read beside them.
- The examples use `"0"`, to match the label the cards carry. The export notes on every arm that no published card covers it as given, naming `"0"`: at the default label because the cards' label is `"0"`, and at `"0"` because the cards were measured on an earlier build. Neither label gives the cards' own ids under today's generator.

## Handing tasks to another runner

`generate` writes one JSON Lines file for every arm, one task per line, in the form `poisson_tasks.task_lines` defines: the task data verifiers' taskset loads, read and written here without verifiers. A custom pipeline can read those files directly, and `bundle_from_data` turns a line back into the task `generate` returned. A program that reads task lines imports `poisson_tasks.task_lines`, never `poisson_tasks.export`: `export` needs the `verifiers` extra, and a task line read through either is the same bytes. The model calls a run allows per episode are there too, `poisson_tasks.task_lines.MAX_MODEL_CALLS` (32), with no extra needed.

<!-- docs-check: run -->
```bash
poisson-tasks generate --arm depth:d1 --tasks-per-level 2
```
<!-- docs-check: output -->
```
ok  generated 2 tasks: depth at 1, 2 tasks each, no model and no network
  pin ledger  one arm, depth:d1: there is no contrast to check
  wrote       tasks/depth-d1.jsonl (2 tasks)
next: poisson-tasks run
```

<!-- docs-check: run -->
```python
import json

from poisson_tasks.task_lines import TaskLine, bundle_from_data

with open("tasks/depth-d1.jsonl", encoding="utf-8") as lines:
    for line in lines:
        bundle = bundle_from_data(TaskLine.model_validate(json.loads(line)))
        print(bundle.arm_id, bundle.task_id[:12], len(bundle.tools), "tools")
```
<!-- docs-check: output -->
```
depth:d1 …
depth:d1 …
```

To run the tasks under verifiers yourself, install the `verifiers` extra (`pip install "poisson-tasks[verifiers]"`): `ExportTaskset` is a verifiers taskset over a declared list of seeds, scored by the generator's own verifier, with the task's tools served over MCP. [verifiers-export.md](verifiers-export.md) has the names, the signals and the tool server.

<!-- docs-check: run -->
```python
import dataclasses

from poisson_tasks.export import ExportTaskset, ExportTasksetConfig
from poisson_tasks.knobs import ArmSpec

arm = ArmSpec(knob="depth", level=3, control=None, strictness="strict",
              split="eval", generator_version="0")
taskset = ExportTaskset(ExportTasksetConfig(arm=dataclasses.asdict(arm), seeds=[404, 55, 2121]))
for task in taskset.load():
    print(task.key[:12], len(task.data.tools), "tools")
```
<!-- docs-check: output -->
```
…
…
…
```

## The published cards, and what the knob probe found

The cards ship inside the package. `cards.published()` lists them by their model's short name, `cards.recompute` rebuilds one from its own records and says whether the rebuilt card is the stored one byte for byte and whether it is current for this install, and `arms.knob_status()` is the table of what the knob probe found, read from a file in the package. `cards.archived()` lists the cards an earlier generator measured, once a release keeps those apart from the current ones; it is empty until then. Which dials are shipped and which are experimental is computed from that table (`arms.labels`), so `arms.SHIPPED_KNOBS` and `arms.EXPERIMENTAL_KNOBS` follow the file.

<!-- docs-check: run -->
```python
from poisson_tasks import arms, cards

for card in cards.published():
    made = cards.recompute(card)
    print(card.name, made.identical, made.current, made.records)

print(arms.knob_status()["knobs"]["history"]["says"])
print(arms.SHIPPED_KNOBS)
```
<!-- docs-check: output -->
```
gpt-5-nano True False 4200
qwen3-8b True False 4200
ships: bites on gpt-5-nano; bites on Qwen3-8B
('faults', 'history', 'shape')
```

## Measuring a model

`poisson-tasks run` and `poisson-tasks card` are built on four functions of `poisson_tasks.calibration`: `run_arm` runs one cell (one arm, one model), `records_from_run` turns a finished run folder into per-episode records, `build_artifact` computes every figure from them under a `Provenance` block, and `render_document` renders the card. `build_artifact` is where a card's refusals are enforced ([reading-a-card.md](reading-a-card.md) lists them).

A per-episode record (`calibration.EpisodeRecord`) carries two fields for the `baddata` and `lagged` dials, `acted_on_bad_data` and `read_again_after_bad`. Each is `True` or `False` on an arm of those dials above level 0, and `None` on every other arm and at level 0; a field that is `None` is left out of the record's written line, so the `episodes.jsonl` of an older card keeps its bytes. A cell that has them carries `acted_on_bad_data_count` and `acted_on_bad_data_share`, `read_again_after_bad_count` and `read_again_after_bad_share`, which are the card's two columns.

A record's `ended_without_text` is `True` when the episode is `verifier_error` only because its last message held no text, and is left out of every other record's line. Such an episode is scored, as a failed attempt; every other `verifier_error` leaves the denominator.

A record's `answers_without_usage` is how many of the episode's answers did not say what they used, and is left out of the line where every answer said. With it the record's token counts are less than the episode used.

## Your own tools

`own.read_tools` reads an OpenAI tools file, an MCP tool list or an OpenAPI document (as bytes) into one form, refusing in one line each what it cannot use. [own-tools.md](own-tools.md) describes what to do with the result.

<!-- docs-check: run -->
```python
import json

from poisson_tasks import own

tools = [
    {"type": "function", "function": {
        "name": "get_order", "description": "Look up one order by its id.",
        "parameters": {"type": "object", "required": ["order_id"],
                       "properties": {"order_id": {"type": "string", "minLength": 6, "maxLength": 6}}}}},
    {"type": "function", "function": {
        "name": "refund_order", "description": "Refund part or all of an order.",
        "parameters": {"type": "object", "required": ["order_id", "amount"],
                       "properties": {"order_id": {"type": "string", "minLength": 6, "maxLength": 6},
                                      "amount": {"type": "number", "minimum": 0}}}}},
]
reading = own.read_tools(json.dumps(tools).encode("utf-8"), name="orders")
print(own.summary(reading).splitlines()[0])
```
<!-- docs-check: output -->
```
2 tools: 0 read, 0 write, 2 not known (treated as write), 0 refused
```

To list the tools of an MCP server of yours, `poisson_tasks.mcp_list.list_mcp_tools(command, consent=True)` starts the server once, lists its tools and stops it; it works on either `mcp` major, and returns the bytes `own.read_tools` reads. `poisson_tasks.own.list_mcp_tools` works on `mcp` 1 only.

`own.summary` counts what the file says. The command's summary counts the set after what you declared in `tasks.toml`: `own.apply_effects(reading.toolset, read=[...], write=[...])` is the set it counts, and a tool you declared as a read is a read there.

## Your own agent on your own tools

`poisson_tasks.agent_session` runs your own agent on tasks made from your own tools, in your own tests, whatever it is built with. `poisson_tasks.agent_session.load_tasks(config="tasks.toml")` gives the tasks of a settings file that has an `[own]` table, the ones `poisson-tasks generate` writes, arm by arm. `poisson_tasks.agent_session.ToolSession(task)` is one attempt at one of them: it hands the agent the request and the tools, answers each call from the simulator, and judges the attempt as a run does. Your backend is never called, no model is, and neither the `verifiers` extra nor an MCP server is needed.

With a set of tools and the settings `init` writes for them:

<!-- docs-check: run -->
```bash
cat > orders.json <<'EOF'
[
  {"type": "function", "function": {
    "name": "get_order", "description": "Look up one order by its id.",
    "parameters": {"type": "object", "required": ["order_id"], "properties": {
      "order_id": {"type": "string", "minLength": 6, "maxLength": 6}}}}},
  {"type": "function", "function": {
    "name": "refund_order", "description": "Refund part or all of an order.",
    "parameters": {"type": "object", "required": ["order_id", "amount"], "properties": {
      "order_id": {"type": "string", "minLength": 6, "maxLength": 6},
      "amount": {"type": "number", "minimum": 0}}}}}
]
EOF
poisson-tasks init --yes --no-check-key --config orders.toml --own-file orders.json --own-read get_order --own-flow get_order.id:refund_order.order_id --recipe custom --knob depth --levels 1,2 --tasks-per-level 2 > /dev/null
```

a test of the agent is a loop, or a pytest test parametrized over `load_tasks()`. The agent here plays the task's reference solution; yours reads the messages and calls the tools:

<!-- docs-check: run -->
```python
import json
from pathlib import Path

from poisson_tasks.agent_session import ToolSession, load_tasks


def my_agent(task, messages, tools, call):
    for name, arguments in task.reference_calls:
        answer = call(name, arguments)
        assert not answer["is_error"], answer["text"]
    return "Done."


for task in load_tasks("orders.toml"):
    session = ToolSession(task)
    reply = my_agent(task, session.messages, session.tools_openai(), session.call)
    print(session.task_name, session.finish(reply).label)

Path("attempt.json").write_text(json.dumps(session.transcript()), encoding="utf-8")
```
<!-- docs-check: output -->
```
depth:d1 seed 13553586 passed
depth:d1 seed 27616517 passed
depth:d2 seed 13553586 passed
depth:d2 seed 27616517 passed
```

The last line saves the loop's last attempt, at the second `depth:d2` task. The command line gives it the same verdict:

<!-- docs-check: run -->
```bash
poisson-tasks verify --config orders.toml --arm depth:d2 --task 2 --transcript attempt.json
```
<!-- docs-check: output -->
```
passed  depth:d2 task 2 (seed 27616517): The model reached the goal exactly and stopped there.
  verdict     strict  passed · leaky  passed · tool calls 2 · records changed 1
  answers     not compared: the transcript holds none, so the calls alone are judged
  transcript  attempt.json, read as this tool's own turns, in an object
```

The session's own transcript holds the calls and the reply, and no tool answers, since the session gave them itself. You can also give `verify` your agent's chat messages. Then put each answer's `text`, or the whole object `call` returned as JSON, in its tool message as it is: `verify` compares them with the simulator's, and an answer that differs makes the verdict `replay_mismatch` ([commands.md](commands.md#verify)).

A session holds:

| member | what it is |
|---|---|
| `system_prompt`, `request` | the system text and the request, as text |
| `messages` | the chat messages the attempt opens with, without the system text: one user message, and on a `history` task above level 0 the earlier tool calls and answers after it |
| `tools_openai()` | the tools in order, as `{"type": "function", "function": {"name", "description", "parameters"}}` |
| `tools_mcp()` | the same tools as `{"name", "description", "inputSchema"}` |
| `call(name, arguments)` | answers one call with `{"text", "structured", "is_error"}`; `arguments` is the object, not its JSON text |
| `finish(reply)` | ends the attempt and gives its verdict; `None` or blank text is no reply |
| `transcript()` | the attempt so far, as the object `poisson-tasks verify --transcript` reads ([commands.md](commands.md#verify)) |
| `task_name`, `max_calls` | what the attempt is called (by default the arm and the seed), and how many tool calls it may make (32 unless `ToolSession(task, max_calls=N)` says otherwise) |

Nothing the agent does raises while the attempt is under way. A tool the task does not have, and arguments that are not a JSON object, are answered with an error the agent can read, and count against it as they do in a run. A call past `max_calls` is answered `call limit reached: ...` and is not part of the attempt. Calls from several threads are taken one at a time. After `finish`, `call` and a second `finish` raise `RuntimeError`.

Importing the module needs nothing fetched. Without the tokenizer file, `load_tasks` and `ToolSession` raise `FileNotFoundError`, which names the command that fetches it; settings with no `[own]` table are a `ValueError`.

A task is a `poisson_tasks.agent_session.OwnBundle` and the verdict a `poisson_tasks.agent_session.Verdict`. Of each, these attributes are promised, and no others:

### A task: `OwnBundle`

| attribute | what it is |
|---|---|
| `task_id` | the task's id; two equal ids are the same task |
| `arm_id`, `seed` | the arm and the seed that made it |
| `strictness` | `strict`, or `leaky`, which also passes an attempt that reached the goal with a side effect |
| `set_name`, `source_format` | your tool set's name, and the format its file was read as |
| `system_prompt`, `request` | what the model is told |
| `tools` | the tools, each with its name, description and parameters |
| `reference_calls`, `reference_observations` | one correct solution, and what each of its calls is answered |
| `negative_controls` | the wrong answers the task ships with, by a name that opens with the outcome each earns |

### What `finish` gives: `Verdict`

| attribute | what it is |
|---|---|
| `label` | the outcome under the task's own strictness: `passed`, `malformed_call`, `turn_limit`, `wrong_state`, `collateral_mutation`, or `verifier_error` for an attempt that ended with neither a reply nor the limit, or that sent a number too large to compare |
| `strict_label` | the outcome a strict task gives |
| `leaky_pass` | whether the goal was reached, with a side effect or without |

## What produced a run

`poisson_tasks.provenance` holds what a run records about what produced it ([reading-a-card.md](reading-a-card.md) says what each value covers):

- `tool_spec_hash(data)` is a tool file's contract hash, from its bytes: the SHA-256 of the file as canonical JSON. A value JSON cannot carry is a `ValueError` of one line naming its place. [own-tools-reference.md](own-tools-reference.md#your-tool-files-contract-hash) gives the rule.
- `produced_by(plan)` is the record a run of a `config.Plan` by this install writes, as a dict with the same keys every time; a key that does not apply is `None`.
- `read_run(folder)` is what a run folder recorded, as a card reads it (with `resumed_with`, the later versions that resumed it), or `None` for a run that recorded nothing.

<!-- docs-check: run -->
```python
from poisson_tasks import provenance

compact = b'{"tools":[{"name":"get_order","description":"Look up one order."}]}'
spaced = b'{\n  "tools": [\n    {"description": "Look up one order.", "name": "get_order"}\n  ]\n}\n'
as_yaml = b"tools:\n  - name: get_order\n    description: Look up one order.\n"
print(provenance.tool_spec_hash(compact))
print(provenance.tool_spec_hash(spaced) == provenance.tool_spec_hash(as_yaml))
try:
    provenance.tool_spec_hash(b'{"tools": [{"name": "get_order", "limit": NaN}]}')
except ValueError as refused:
    print(refused)
```
<!-- docs-check: output -->
```
ee4cbdecd4814e38f8686b3bee522affbd4830b73963648374e659d5beb2c856
True
/tools/0/limit holds NaN, which JSON cannot carry; write it as JSON would
```

## What other programs may read

Beyond the names above and the documents in [commands.md](commands.md#machine-outputs), other programs read a few more things from the package, and these are promised too. Each is kept as listed here: a name keeps its signature, and a file keeps its keys with their meaning. A file may gain keys, so a reader skips a key it does not know.

**The engine's two functions.** The task's domain is a pure state machine, and a program that replays a task's calls uses the same two functions the verifier does, with no extra installed:

- `poisson_tasks.engine.init_state`: `init_state(scenario: Scenario, seq_start: int) -> DomainState`. The state a scenario starts in: every record at stage 0, and the sequence counter at `seq_start`.
- `poisson_tasks.engine.apply`: `apply(state: DomainState, call: tuple[str, Any]) -> tuple[DomainState, str]`. Runs one call, a tool's name with its arguments, and returns the state after it and the line the tool answers. It is a pure function of the state and the call, and total: a call that is wrong returns an error line and leaves the records as they were.

**The published cards' files.** `poisson_tasks.cards.published()` returns each published card with its short name and its `folder`. The folder holds `artifact.json`, `episodes.jsonl` (one record per episode, the records the card is rebuilt from) and, when the card has one, `tallies.json`. Find the folder through that function, not by a path in the repository: where the cards sit may change between releases, and the function follows them.

**The knob probe's record.** `poisson_tasks.arms.knob_status()` returns it. It is the package's file `poisson_tasks/knob_status.json`, read as it is.

<!-- docs-check: run -->
```python
import json

from poisson_tasks import arms, cards

for card in cards.published():
    artifact = json.loads((card.folder / "artifact.json").read_text(encoding="utf-8"))
    cell = artifact["cells"][0]
    print(card.name, cell["arm_id"], cell["episodes_scored"], sorted(artifact))

print(sorted(arms.knob_status()))
```
<!-- docs-check: output -->
```
gpt-5-nano depth:d1 300 ['cells', 'orderings', 'pairs', 'provenance', 'reach_pairs']
qwen3-8b depth:d1 300 ['cells', 'orderings', 'pairs', 'provenance', 'reach_pairs']
['about', 'knobs', 'models', 'probe']
```

### A published card's artifact.json

The document is `poisson-tasks.artifact/1` ([commands.md](commands.md#machine-outputs)). The published cards were made before the document named its schema, so theirs carry no key for it, and are read as that document. Its keys:

| key | what it holds |
|---|---|
| `cells[]` | one object per arm the card measured, with the keys in the next table |
| `provenance` | what the card was measured under: the models, the seeds, the generator and engine hashes, the decoding and the thresholds |
| `pairs[]` | each pair of levels of a knob compared on strict pass@1: `arm_a`, `arm_b` and the `verdict` |
| `reach_pairs` | the same pairs compared on the leaky measure |
| `orderings` | per knob, the levels in order with each level's figures |

Each cell:

| key | what it holds |
|---|---|
| `arm_id` | the arm, as `depth:d3` |
| `control` | whether the arm is a control arm |
| `model` | the model's id |
| `pass_at_1`, `pass_at_1_interval` | strict pass@1 and its interval, low then high |
| `leaky_at_1`, `leaky_at_1_interval` | the leaky measure at one attempt and its interval |
| `no_call_share` | the share of episodes in which the model made no tool call |
| `stopped_short_share` | the share that made at least one call but fewer than the task's minimum |
| `overshoot_share` | the share that went past the goal |
| `saturated` | whether strict pass@1 is at or below 0.05, or at or above 0.95, which leaves the level out of a comparison |
| `incomplete` | whether some of the level's episodes are missing |
| `S_observed` | how many tasks the cell holds |
| `n_declared` | how many attempts at each task were declared |
| `episodes_scored` | how many episodes were scored |
| `instrument_count` | how many episodes failed for a reason that is not the model's; one that ended with no reply is not among them |
| `model_calls_median` | the median model calls per episode |
| `tokens_median` | the median tokens per episode, or null where an answer reported no usage |
| `episode_seconds_median` | the median seconds per episode, or null where it was not recorded |
| `dollars` | what the cell cost, or null without a price or where an answer reported no usage |
| `outcome_mix` | how many episodes ended in each outcome |

### The probe's knob_status.json

| key | what it holds |
|---|---|
| `about` | one sentence on what the record is, with the status words |
| `probe` | how the probe measured: the generator, the seeds, the tasks and attempts, and the rule for each status |
| `models` | each probed model's id with its short name |
| `knobs` | one object per probed knob |

Each knob: `shipped` (whether the knob shipped), `outcome` (the decision in a word), `says` (the line the docs and the doctor command show) and `models` (that knob's status on each model, with the contrasts behind it).

## The examples, as source to read

Five short programs use the library. Three are in the repository's `examples` folder and are not installed with the package; the other two are modules of the package. Read them, and copy what you need. Each takes `--help`, and a mistaken argument gets one line.

| file | what it shows |
|---|---|
| [`examples/one_task.py`](https://github.com/poisson-labs/tasks/blob/main/examples/one_task.py) | one task, its reference solution, and the verdict on every answer it ships with (`poisson-tasks generate --show` and `verify --self-check` do the same from the command line) |
| [`examples/a_contrast.py`](https://github.com/poisson-labs/tasks/blob/main/examples/a_contrast.py) | the arms of a knob and the pin ledger over them, and a contrast the ledger refuses |
| [`examples/calibration_card.py`](https://github.com/poisson-labs/tasks/blob/main/examples/calibration_card.py) | a published card recomputed from its records (`poisson-tasks card --published` does the same) |
| `python -m poisson_tasks.agent_example` | installed with the package: an agent `poisson-tasks test` runs with no model and no key, which calls each task's reference calls over MCP with the standard library alone ([own-tools.md](own-tools.md#test-your-own-agent)) |
| `python -m poisson_tasks.prove_example` | installed with the package: the depth knob's arms run through Prove with the scripted reference policy, from a registration to the stored outcomes ([prove.md](prove.md)); it needs the `prove` extra |
