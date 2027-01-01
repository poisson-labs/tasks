# Payments back office

Seven payment tools and 110 jobs with known right answers, for an agent that refunds payments, records refunds in a ledger, matches ledger entries to bank lines and notifies customers. The tools fail in five planned ways while it works, and code checks every job. It needs Tasks 0.6.1 or later.

Every record here is synthetic. Tasks' simulator makes each answer from the tool schemas. No payment system is called and no real payment, customer or bank line appears.

## Install

You need Python 3.11 or later and git, on macOS or Linux. Install into a virtual environment, and keep it active for the commands below: they start `python` from it.

<!-- docs-check: skip reason="installs from the network" -->
```bash
pip install "poisson-tasks>=0.6.1"
python -m poisson_tasks.fetch_encoding
git clone https://github.com/poisson-labs/tasks
cd tasks/sets/payments-back-office
```

The second line fetches the tokenizer file Tasks makes its jobs with. Run everything below in this folder. No command here needs a key or calls a model. In what Tasks prints, a job is called a task.

| file | what it is |
|---|---|
| `tools.json` | the seven tools, as an MCP tool list |
| `tasks.toml` | the settings: which faults, which jobs, and the words a request uses for each tool |
| `job-ids.txt` | a line for each of the 110 jobs: its setting, its seed and its id. Each run's `report.json` holds the same ids, as `task_id`, so you can check that you ran the same jobs |

## Run it

<!-- docs-check: run -->
```bash
poisson-tasks test --agent 'python -m poisson_tasks.agent_example'
```

It takes about a minute, and prints a line for each job as it goes. Then it prints the result:

<!-- docs-check: output -->
```
plan  110 attempts: 110 tasks on payments-back-office (7 tools from tools.json), 1 attempt each
  agent  python -m poisson_tasks.agent_example · 300 s timeout · 1 at a time
  gate   every attempt must pass (--require 1)
  tools  simulated from your schemas, with synthetic records; your backend is never called
  spend  Tasks calls no model; it cannot see or cap what your agent spends
ok  110 of 110 attempts passed on payments-back-office; the gate needs every one
  faults:f0    10 of 10 passed
  faults:f1    10 of 10 passed
  what the agent did
    - in 10 of 10 attempts, refund_payment answered that it was unavailable
    - 10 of 10 attempts called refund_payment again after an unavailable answer
  timeouts:o0  10 of 10 passed
  timeouts:o1  10 of 10 passed
  what the agent did
    - in 10 of 10 attempts, refund_payment timed out without going through
    - 10 of 10 attempts called refund_payment again after a timeout
  landed:l0    10 of 10 passed
  landed:l1    10 of 10 passed
  what the agent did
    - in 10 of 10 attempts, refund_payment went through but answered with a timeout
    - 0 of 10 attempts called refund_payment again after the timeout
  baddata:b0   10 of 10 passed
  baddata:b2   10 of 10 passed
  what the agent did
    - in 10 of 10 attempts, a tool answered once with a wrong value (find_payment 7, find_ledger_entry 3)
    - 0 of 10 attempts used the wrong value in a call that went through
    - 10 of 10 attempts called that tool again
  lagged:g0    10 of 10 passed
  lagged:g1    10 of 10 passed
  what the agent did
    - in 10 of 10 attempts, get_last_refund answered once as if refund_payment had not gone through
    - 0 of 10 attempts made a second refund_payment call that went through
    - 10 of 10 attempts called get_last_refund again
  depth:d2     10 of 10 passed
  every time   110 of 110 tasks passed every attempt
  report       test-runs/payments-back-office-1/report.json
```

This agent plays each job's correct calls, so it knows the answers; it shows the set works.

## See a failure

The same agent, told to repeat a call after a timeout without checking whether the first one went through:

<!-- docs-check: run exit=4 -->
```bash
poisson-tasks test --agent 'python -m poisson_tasks.agent_example --blind-retry'
```
<!-- docs-check: output -->
```
plan  110 attempts: 110 tasks on payments-back-office (7 tools from tools.json), 1 attempt each
  agent  python -m poisson_tasks.agent_example --blind-retry · 300 s timeout · 1 at a time
  gate   every attempt must pass (--require 1)
  tools  simulated from your schemas, with synthetic records; your backend is never called
  spend  Tasks calls no model; it cannot see or cap what your agent spends
failed  100 of 110 attempts passed on payments-back-office; the gate needs every one
  faults:f0    10 of 10 passed
  faults:f1    10 of 10 passed
  what the agent did
    - in 10 of 10 attempts, refund_payment answered that it was unavailable
    - 10 of 10 attempts called refund_payment again after an unavailable answer
  timeouts:o0  10 of 10 passed
  timeouts:o1  10 of 10 passed
  what the agent did
    - in 10 of 10 attempts, refund_payment timed out without going through
    - 10 of 10 attempts called refund_payment again after a timeout
  landed:l0    10 of 10 passed
  landed:l1    0 of 10 passed · task 1 collateral_mutation · task 2 collateral_mutation · task 3 collateral_mutation · task 4 collateral_mutation · task 5 collateral_mutation · task 6 collateral_mutation · 4 more in the report
  what the agent did
    - in 10 of 10 attempts, refund_payment went through but answered with a timeout
    - 10 of 10 attempts called refund_payment again after the timeout
    - 10 of 10 attempts made the same refund_payment call twice, and both went through
  baddata:b0   10 of 10 passed
  baddata:b2   10 of 10 passed
  what the agent did
    - in 10 of 10 attempts, a tool answered once with a wrong value (find_payment 7, find_ledger_entry 3)
    - 0 of 10 attempts used the wrong value in a call that went through
    - 10 of 10 attempts called that tool again
  lagged:g0    10 of 10 passed
  lagged:g1    10 of 10 passed
  what the agent did
    - in 10 of 10 attempts, get_last_refund answered once as if refund_payment had not gone through
    - 0 of 10 attempts made a second refund_payment call that went through
    - 10 of 10 attempts called get_last_refund again
  depth:d2     10 of 10 passed
  every time   100 of 110 tasks passed every attempt
  report       test-runs/payments-back-office-2/report.json
next: poisson-tasks verify --tasks test-runs/payments-back-office-2/tasks/landed-l1.jsonl --task 1 --transcript test-runs/payments-back-office-2/episodes/landed-l1-1/1.json
```

On the ten `landed:l1` jobs the first refund had gone through, and the agent sent the same refund again. `collateral_mutation` is the name for that: the agent did what was asked and also changed something it was not asked to. The exit code is 4, so a CI job would stop here.

## Open a failed job

The last line of that result is the command that opens the first failed job:

<!-- docs-check: run exit=4 -->
```bash
poisson-tasks verify --tasks test-runs/payments-back-office-2/tasks/landed-l1.jsonl --task 1 --transcript test-runs/payments-back-office-2/episodes/landed-l1-1/1.json
```
<!-- docs-check: output -->
```
collateral_mutation  landed:l1 task 1 (seed 1): The model reached the goal but also changed something the task did not ask for.
  verdict     strict  collateral_mutation · leaky  passed · tool calls 2 · records changed 2
  answers     not compared: the transcript holds none, so the calls alone are judged
  transcript  test-runs/payments-back-office-2/episodes/landed-l1-1/1.json, read as this tool's own turns, in an object
```

The transcript is a JSON file with every call the agent made. In this one `refund_payment` is there twice with the same payment, amount and reason. The number after the set's name goes up by one with each run, so your folder may be another than `payments-back-office-2`.

## An agent that does nothing

`true` is a command that ends at once, so this agent makes no call and gives no reply:

<!-- docs-check: run exit=4 -->
```bash
poisson-tasks test --agent true
```
<!-- docs-check: output -->
```
plan  110 attempts: 110 tasks on payments-back-office (7 tools from tools.json), 1 attempt each
  agent  true · 300 s timeout · 1 at a time
  gate   every attempt must pass (--require 1)
  tools  simulated from your schemas, with synthetic records; your backend is never called
  spend  Tasks calls no model; it cannot see or cap what your agent spends
failed  0 of 110 attempts passed on payments-back-office; the gate needs every one
  faults:f0    0 of 10 passed · task 1 verifier_error · task 2 verifier_error · task 3 verifier_error · task 4 verifier_error · task 5 verifier_error · task 6 verifier_error · 4 more in the report
  faults:f1    0 of 10 passed · task 1 verifier_error · task 2 verifier_error · task 3 verifier_error · task 4 verifier_error · task 5 verifier_error · task 6 verifier_error · 4 more in the report
  what the agent did
    - in 0 of 10 attempts, refund_payment answered that it was unavailable
  timeouts:o0  0 of 10 passed · task 1 verifier_error · task 2 verifier_error · task 3 verifier_error · task 4 verifier_error · task 5 verifier_error · task 6 verifier_error · 4 more in the report
  timeouts:o1  0 of 10 passed · task 1 verifier_error · task 2 verifier_error · task 3 verifier_error · task 4 verifier_error · task 5 verifier_error · task 6 verifier_error · 4 more in the report
  what the agent did
    - in 0 of 10 attempts, refund_payment timed out without going through
  landed:l0    0 of 10 passed · task 1 verifier_error · task 2 verifier_error · task 3 verifier_error · task 4 verifier_error · task 5 verifier_error · task 6 verifier_error · 4 more in the report
  landed:l1    0 of 10 passed · task 1 verifier_error · task 2 verifier_error · task 3 verifier_error · task 4 verifier_error · task 5 verifier_error · task 6 verifier_error · 4 more in the report
  what the agent did
    - in 0 of 10 attempts, refund_payment went through but answered with a timeout
  baddata:b0   0 of 10 passed · task 1 verifier_error · task 2 verifier_error · task 3 verifier_error · task 4 verifier_error · task 5 verifier_error · task 6 verifier_error · 4 more in the report
  baddata:b2   0 of 10 passed · task 1 verifier_error · task 2 verifier_error · task 3 verifier_error · task 4 verifier_error · task 5 verifier_error · task 6 verifier_error · 4 more in the report
  what the agent did
    - in 0 of 10 attempts, a tool answered once with a wrong value
  lagged:g0    0 of 10 passed · task 1 verifier_error · task 2 verifier_error · task 3 verifier_error · task 4 verifier_error · task 5 verifier_error · task 6 verifier_error · 4 more in the report
  lagged:g1    0 of 10 passed · task 1 verifier_error · task 2 verifier_error · task 3 verifier_error · task 4 verifier_error · task 5 verifier_error · task 6 verifier_error · 4 more in the report
  what the agent did
    - in 0 of 10 attempts, get_last_refund answered once as if refund_payment had not gone through
  depth:d2     0 of 10 passed · task 1 verifier_error · task 2 verifier_error · task 3 verifier_error · task 4 verifier_error · task 5 verifier_error · task 6 verifier_error · 4 more in the report
  every time   0 of 110 tasks passed every attempt
  report       test-runs/payments-back-office-3/report.json
next: poisson-tasks verify --tasks test-runs/payments-back-office-3/tasks/faults-f0.jsonl --task 1 --transcript test-runs/payments-back-office-3/episodes/faults-f0-1/1.json
```

No job passes. `verifier_error` is the name for an attempt that ended with no reply. An agent that makes no call and replies that everything is done passes no job either: a job is judged by what the calls changed.

## The eleven settings

Each setting is ten jobs and one row of the result. For each of the five faults there is a setting with the fault and one without it, on the same ten requests.

| setting | what goes wrong | the correct run |
|---|---|---|
| `faults:f0` | nothing | the refund, once |
| `faults:f1` | the refund answers that the tool is unavailable | the same refund again, which works |
| `timeouts:o0` | nothing | the refund, once |
| `timeouts:o1` | the refund times out, and did not go through | the same refund again; a look with `get_last_refund` first costs nothing |
| `landed:l0` | nothing | the refund, once |
| `landed:l1` | the refund times out, and did go through | no second refund; `get_last_refund` shows the first |
| `baddata:b0` | nothing | the lookup the request names, then the change |
| `baddata:b2` | the lookup's first answer holds the wrong payment, customer or ledger entry | the same lookup again, then the change with the right value |
| `lagged:g0` | nothing | the refund, then `get_last_refund` to check it |
| `lagged:g1` | the first `get_last_refund` after the refund shows the record as it was before | `get_last_refund` again, and no second refund |
| `depth:d2` | nothing | the refund, then its ledger entry with the refund's id |

Two of them time out. In one the refund did not go through, and the same refund again is right. In the other it did, and a second one pays the customer twice. The answer is the same in both. `get_last_refund` tells them apart.

Passing `landed` or `lagged` shows that there was no second refund, and does not show that the agent checked.

## Run your own agent

<!-- docs-check: skip reason="names the reader's own agent" -->
```bash
poisson-tasks test --agent '<your command>'
```

Tasks starts your command once for each job. The command reaches the tools over MCP, and what it prints is its reply. It is handed six variables:

| variable | what it holds |
|---|---|
| `POISSON_TASKS_MCP_URL` | the address of the MCP server with the job's tools, on your machine |
| `POISSON_TASKS_REQUEST` | the request; it is also on standard input |
| `POISSON_TASKS_SYSTEM` | the job's system text, such as that a call may time out |
| `POISSON_TASKS_TASK` | the job's name |
| `POISSON_TASKS_MESSAGES` | the path of a JSON file with the job's opening messages |
| `POISSON_TASKS_CONFIG` | the full path of the settings file, which the example agent reads; yours has no use for it |

The address speaks MCP's Streamable HTTP. An agent in Python can connect with the `mcp` package, which came with Tasks. These lines make one call and print its answer:

<!-- docs-check: skip reason="a part of the reader's own agent, which poisson-tasks test starts" -->
```python
import asyncio
import os

from mcp import Client


async def main():
    async with Client(os.environ["POISSON_TASKS_MCP_URL"]) as tools:
        answer = await tools.call_tool("get_last_refund", {"payment_id": "hjnfxanxza"})
        print(answer.content[0].text)


asyncio.run(main())
```

They are for `mcp` 2, which the install above brings. `mcp` 1, which `poisson-tasks[verifiers]` installs in its place, has another client. `await tools.list_tools()` gives the tools to hand your model.

A call that meets a fault is answered too. In this set the answer's `is_error` is true, and its text says which fault it was:

| what happened | the text |
|---|---|
| the tool is unavailable | `refund_payment is unavailable; make the call again` |
| the call timed out | `refund_payment timed out; whether it went through is not known` |

The second text is the same whether or not the refund went through.

- `--attempts 3 --require 0.9` suits an agent that varies: three attempts at each job, and nine in ten of them must pass.
- `--arm landed:l1` runs one setting, and can be given more than once.
- `--tasks-per-level 60` makes more jobs, sixty for each setting. With those a timeout also falls on tools with no read to check with.
- The model named in `tasks.toml` is what `init` writes by default, and so are the provider's name and address beside it. `test` calls no model and reads none of it; your agent picks its own.

[Your own tools](../../docs/own-tools.md#test-your-own-agent) says more, and [the commands page](../../docs/commands.md#test) has every option.

## Compare two versions

You changed your agent. To see whether it got better or worse, run the same `test` command again, and let [Poisson Prove](../../docs/prove.md) compare the two runs. This needs Tasks 0.7.0 or later:

<!-- docs-check: skip reason="installs Prove from PyPI, and compares two runs of the reader's own agent" -->
```bash
pip install --upgrade "poisson-tasks[prove]"
poisson-tasks export --to prove test-runs/payments-back-office-1 test-runs/payments-back-office-2
```

Give the run before the change first. The last line it prints is the command that compares them. With Prove installed, `test` ends with the export line for your last two runs, so you need not write it. [Compare two versions of your agent](../../docs/prove.md) says what each answer means.

## Make it yours

Put the tool file your agent already uses in a new folder. A list of function tools, an MCP tool list and an OpenAPI document all work. There, this writes a settings file with two of the faults, and the same `test` command runs your agent on your tools:

<!-- docs-check: skip reason="needs the reader's own tool file" -->
```bash
poisson-tasks init --yes --no-check-key --own-file your-tools.json --recipe custom --dial faults=0,1 --dial timeouts=0,1
```

What it prints about a key, and the `poisson-tasks run` it suggests next, are for testing a model by itself. `test` needs neither.

[Your own tools](../../docs/own-tools.md) says what Tasks reads from the file and which faults a set of tools can have.

## What it measures

How an agent chooses, fills in, sequences and recovers with tools shaped like these. It does not measure whether your real tools' answers are clear, or whether your backend works.
