# Training on tasks, and holding some out

For people who train a model on these tasks and then measure it on others. Two things on this page keep the two apart:

- **`split = "train"`** in a settings file makes tasks to train on. Every other file makes tasks to test on.
- **`poisson-tasks holdout`** writes one file that names every task you hold out, refuses when a held-out task is also a training task, and later checks your training log against it.

Neither calls a model or needs a key. Tasks does not train anything: your trainer reads the tasks and writes the log. You need Tasks 0.6.1 or later (`pip install "poisson-tasks>=0.6.1"`), on Python 3.11 or later. The first `init` fetches the tokenizer file Tasks makes its tasks with.

## Three settings files

The example uses the seven payments tools of the [ready-made set](https://github.com/poisson-labs/tasks/tree/main/sets/payments-back-office). Fetch their file into an empty folder, or put your own tool file there as `tools.json`:

<!-- docs-check: skip reason="downloads the file; the check puts the repository's copy in the folder" -->
```bash
curl -fsSLO https://raw.githubusercontent.com/poisson-labs/tasks/main/sets/payments-back-office/tools.json
```

Then make a settings file for the tasks you train on, one for the tasks you pick a checkpoint on, and one for the tasks you test on:

<!-- docs-check: run -->
```bash
poisson-tasks --config train.toml init --yes --no-check-key --recipe custom \
  --own-file tools.json --own-name payments --split train \
  --dial faults=0,1 --dial timeouts=0,1 --seeds 1-300
poisson-tasks --config validation.toml init --yes --no-check-key --recipe custom \
  --own-file tools.json --own-name payments --split train \
  --dial faults=0,1 --dial timeouts=0,1 --seeds 301-350
poisson-tasks --config test.toml init --yes --no-check-key --recipe custom \
  --own-file tools.json --own-name payments \
  --dial faults=2 --dial lagged=1 --seeds 1-100
```

`init` writes a model into each file, prints how to set its key, and ends with a `next:` line that measures that model. Nothing on this page needs any of the three. `--seeds` takes numbers and ranges, and there is one task for each seed at each level, so `train.toml` makes 4 × 300 tasks.

What to choose for each:

- **Train** is on the train split, or `holdout` refuses it.
- **Validation** goes on the train split too, at other seeds, so the test split stays untouched until the test. `holdout` takes a validation file on either split.
- **Test** is on the eval split, which a file without `split` is on. Put something there that training never sees: here a second failure in a row (`faults` at 2) and a dial that is not trained on (`lagged`).

**Count seeds, not tasks, when you say how large a test is.** At one seed, several levels of a dial, and several dials, ask for the same job. So test tasks at one seed on several arms are not independent.

Leave out `--own-file` and `--own-name` to train on the built-in tasks. Everything below works the same way, and there no training task can equal a test task: the two splits name their records from word lists that share no word.

## Make the training tasks

<!-- docs-check: run -->
```bash
poisson-tasks --config train.toml generate
```
<!-- docs-check: output -->
```
ok  generated 1,200 tasks: faults at 0 and 1 and timeouts (experimental) at 0 and 1, 300 tasks each on the train split, no model and no network
…
  your tools  payments, 7 tools from tools.json; the responses are simulated from your schemas, and your backend is never called
  wrote       tasks/train-faults-f0.jsonl (300 tasks), tasks/train-faults-f1.jsonl (300 tasks), tasks/train-timeouts-o0.jsonl (300 tasks), tasks/train-timeouts-o1.jsonl (300 tasks)
  note        on your own tools a train task can still repeat a test task; poisson-tasks holdout compares them
next: poisson-tasks run --config train.toml
```

One JSON object a line, one line a task. Every file and folder of training tasks starts with `train-`, and one line of `init`, `generate`, `run`, `card`, `test`, `export` and `doctor` says "on the train split". A file or a folder whose name says no split holds test tasks. `verify`, `serve` and `generate --show` name one task, make it on the settings file's split, and do not say which that is.

A trainer in Python can make the same tasks itself:

<!-- docs-check: run -->
```python
from poisson_tasks import config, runs

plan = config.resolve_plan(config.load_config("train.toml"))
for spec in plan.arms:
    for task in runs.own_bundles(plan, spec, plan.seeds):
        print(task.arm_id, task.split, task.seed, task.task_id[:12])
```

[python.md](python.md#your-own-agent-on-your-own-tools) shows how to run an episode of such a task: the simulator answers each call, and the task's own code judges the end, which is your reward. Give the model each answer as the simulator gave it: under the verifiers export, the reward is 0 for an episode whose tool answers are not the ones its calls get ([the signals](verifiers-export.md#the-signals)). It is 0 too for an episode whose last message holds no text, such as one that reached its completion limit before it wrote a reply. On the built-in tasks the call is `tasks.generate(spec, seed)`.

## Write down what is held out

<!-- docs-check: run -->
```bash
poisson-tasks holdout --train train.toml --validation validation.toml --test test.toml
```
<!-- docs-check: output -->
```
ok  wrote holdout.json: 1 train list, 1 validation list, 1 test list
  sha256      …
  train       train on payments: 4 arms, 300 tasks each
  validation  validation on payments: 4 arms, 50 tasks each
  test        test on payments: 2 arms, 100 tasks each · lagged never trained on; faults:f2 never trained on
  compared    1,600 tasks on your own tools by request and right calls; no task is in two of train, validation and test
next: poisson-tasks holdout --check holdout.json --hash … --train train.toml --validation validation.toml --test test.toml
```

`holdout.json` lists every arm and seed of each list, the tools they are made from, and the hashes of the code that makes them. The `test` row says what about the test training never sees. The same settings files give the same bytes on any machine, so anyone with your files can make it again.

The `sha256` row is the file's hash. Put it in a file of its own, and commit both before the first training step:

<!-- docs-check: run -->
```bash
shasum -a 256 holdout.json | cut -c1-64 > holdout.sha256
```

Each option can be given again for more files of that role, on other tools too. A list is called by its file's name, or by the one you give: `--test harder=test.toml`.

### When it refuses

The two splits of your own tools draw their values from one pool. Where a tool's values are few, such as three rooms and two states, a training task often repeats a test task under another id. Two tasks are the same job when the request and the right calls are the same, a call made again after a failure counted once. `holdout` then writes nothing, exits 1 and says which seeds to use instead:

```text
error: nothing was written, because 1 file shares seeds or jobs with a list held out from it. train.toml: 28 of its 60 seeds cannot be used, as faults:f0 seed 5 is the same job as faults:f2 seed 6 in test; its 120 tasks are 20 different jobs. Use --seeds 1-4,6,8-10,13-15,17,18,21-23,26,28,29,32,34,37-41,45,50,51,56,57,60 for train.toml.
```

- **Give that list to the `init` command that made the file**, with `--force`, and run `holdout` again.
- **The `--seeds` left over lean away from the test's values**, since every seed that drew them is gone. Training then sees less of those values than chance would give it. When many seeds go, give the tools more values, or hold out a second tool file.
- **Two roles on one split may not share a seed of one tool file**, whatever their arms and whatever name its tools have, because levels and dials at one seed can ask for the same job. The same number on the two splits is fine.

A `note` row counts what is alike without being the same job: test tasks that ask what a training task asks and have other right calls, and test tasks that make the same change in other words. It never refuses.

## Check the file

Before training starts, and again after it ends, on the machine that trains:

<!-- docs-check: run -->
```bash
poisson-tasks holdout --check holdout.json --hash "$(cat holdout.sha256)" \
  --train train.toml --validation validation.toml --test test.toml
```
<!-- docs-check: output -->
```
ok  holdout.json is the file with that hash
  sha256    …
  rebuilt   from 3 settings files, byte for byte the same
  compared  1,600 tasks on your own tools by request and right calls; no task is in two of train, validation and test
```

Without the settings files it checks the hash, this install and that the lists hold together, and makes no task, so it does not see a tool file that changed. A check that does not hold exits 4 and says what differs:

| first line | what it means |
|---|---|
| `changed  holdout.json is not the file with that hash` | the file was edited, or it is another one |
| `failed  this install makes other tasks than the file names` | another version of Tasks, whose tasks differ; the `install` row names the hashes |
| `failed  the settings files given no longer make it` | a settings file or the tool file changed; the `rebuilt` row names the first key that differs |
| `failed  a task is in two of train, validation and test` | the file was written by hand, or by something other than this command |
| `failed  its lists are not ones holdout writes` | the same, found without the settings files; the `lists` row says what is wrong with them |

What cannot be read at all, such as a tool file that is no longer JSON, exits 1.

**Line ends count.** The file holds the sha256 of your tool file's bytes, and git can change a line end when it checks a file out. One line in `.gitattributes` keeps the tool file as it is:

```text
tools.json -text
```

## Check the training log

Your trainer writes one JSON object a line, for every episode it ran:

<!-- docs-check: run -->
```bash
cat > episodes.jsonl <<'JSON'
{"world": "payments", "arm": "faults:f1", "split": "train", "seed": 12, "trained": true}
{"world": "payments", "arm": "timeouts:o0", "split": "train", "seed": 300, "trained": true}
{"world": "payments", "arm": "faults:f1", "split": "train", "seed": 301, "trained": false}
JSON
poisson-tasks holdout --check holdout.json --hash "$(cat holdout.sha256)" --log episodes.jsonl
```
<!-- docs-check: output -->
```
ok  holdout.json is the file with that hash, and every one of 2 trained episodes in episodes.jsonl is in its train lists
  sha256    …
  tasks     not compared again; give the settings files too, with --train, --validation and --test, to make them and compare
  log       3 episodes, 2 trained on, 0 at a test list's seeds and not trained on
  task ids  none in the log, so what each line names was read, and not which task ran
```

| key | what it holds |
|---|---|
| `world` | the name of the tools in `holdout.json`: your `--own-name`, the tool file's name without its ending when you gave none, or `built-in` |
| `arm` | the arm's id, the dial and its level as in `faults:f1`. A line `generate` wrote calls it `arm_id`; in the log it is `arm` |
| `split` | `eval` or `train` |
| `seed` | the task's seed, a whole number |
| `trained` | `true` when the episode gave a training step, `false` when it only measured |
| `task_id` | not required: the whole id of the task that ran, as `generate` writes it |

**Log the `task_id`, taken from the task itself.** The first five keys are what your trainer says it ran, and without an id the check reads only that. With ids, give the check the settings files too: it makes the task each line names, and fails, exit 4, when the line's id is another task's. Other keys, such as a step or a reward, are ignored. The next log has a training step on a held-out level:

<!-- docs-check: run exit=4 -->
```bash
echo '{"world": "payments", "arm": "faults:f2", "split": "train", "seed": 7, "trained": true}' >> episodes.jsonl
poisson-tasks holdout --check holdout.json --hash "$(cat holdout.sha256)" --log episodes.jsonl
```
<!-- docs-check: output -->
```
failed  1 of 3 trained episodes is outside the train lists
  sha256    …
  tasks     not compared again; give the settings files too, with --train, --validation and --test, to make them and compare
  log       4 episodes, 3 trained on, 0 at a test list's seeds and not trained on
  outside   line 4: arm faults:f2 is not trained on in payments
  task ids  none in the log, so what each line names was read, and not which task ran
```

- An episode that was trained on must be in a train list, by all four of its world, arm, split and seed. Nothing has to be listed as forbidden.
- An episode that was not trained on never fails the check. Those at a test list's seeds are counted, so a look at the test before the end shows.
- A line whose `task_id` is not the id of the task it names fails the check, trained on or not.
- A line that cannot be read is refused by its number, exit 1, and so is an id that is not whole. A trainer that was stopped can leave half a line; take that line out first.

## What the file does not say

The file says which tasks you held out. Its hash says the file has not changed since you wrote the hash down. Five things it cannot say:

- **When it was written.** Commit the hash somewhere others can see, before the first training step.
- **That the log is complete or honest.** The check reads what your trainer wrote.
- **What the model saw before your training.** The built-in tasks and the sixty published seeds are public.
- **That a held-out task is a new kind of work.** Another seed gives the same sentence with other values. On the payments tools, 522 different jobs use four sentences. To test on another kind of work, hold out a level, a dial or a whole tool file. The command names which of these you did.
- **That training used the same settings and tool files.** A log line names a task by its world, arm, split and seed. If a tool file or a settings file changed during training, the same names made other tasks. Run the check with the settings files, on the machine that trains, just before training starts and again after it ends.
