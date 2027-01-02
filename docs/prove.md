# Compare two versions of your agent, with Prove

You changed your agent. Is it better, worse, or can you not tell yet? Run `poisson-tasks test` on both versions, and one command hands the two runs to Poisson Prove, which answers that.

Prove is a separate tool that compares two runs and says how sure it can be. It is an optional extra: nothing else in Tasks needs it, except [running the built-in tasks under it](#run-the-built-in-tasks-under-prove).

<!-- docs-check: skip reason="installs Prove and its scientific stack from PyPI" -->
```bash
pip install "poisson-tasks[prove]"
```

This needs Tasks 0.7.0 or later. On an older install, `pip install --upgrade "poisson-tasks[prove]"` brings it.

## Four commands

In the folder that holds your `tasks.toml` ([own-tools.md](own-tools.md) makes one), with your own commands in place of `python v1.py` and `python v2.py`:

<!-- docs-check: skip reason="runs two versions of the reader's own agent, and each run's name ends in characters of its own" -->
```bash
poisson-tasks test --agent "python v1.py"
poisson-tasks test --agent "python v2.py"
poisson-tasks export --to prove test-runs/tools-1 test-runs/tools-2
poisson-prove diff tools-1-4848f0 tools-2-cd2d80
```

You do not have to work out the last two. From the second `test` on, each command ends with a `next:` line that holds the one after it, with your folders' names in it. `test` prints its line when an earlier run of the same jobs is beside the new one, also when the new version failed its gate. It may print another `next:` above it, which opens a failed job.

No command here needs a key, but your own agent may.

### Try it without an agent of your own

The [payments set](https://github.com/poisson-labs/tasks/tree/main/sets/payments-back-office) is 110 ready-made jobs, and Tasks comes with an example agent that calls no model. Fetch the set's two files into an empty folder:

<!-- docs-check: skip reason="downloads two files; the check puts this checkout's copies there" -->
```bash
curl -fsSLO https://raw.githubusercontent.com/poisson-labs/tasks/main/sets/payments-back-office/tools.json
curl -fsSLO https://raw.githubusercontent.com/poisson-labs/tasks/main/sets/payments-back-office/tasks.toml
python -m poisson_tasks.fetch_encoding
```

The last line fetches a file Tasks makes its jobs with, once for each install.

The first version gets every job right:

<!-- docs-check: run -->
```bash
poisson-tasks test --jobs 4 --agent 'python -m poisson_tasks.agent_example'
```

The second repeats a refund after a timeout without checking whether the first one went through. It fails its gate, so it exits 4:

<!-- docs-check: run exit=4 -->
```bash
poisson-tasks test --jobs 4 --agent 'python -m poisson_tasks.agent_example --blind-retry'
```

Its last line is the next command:

<!-- docs-check: run -->
```bash
poisson-tasks export --to prove test-runs/payments-back-office-1 test-runs/payments-back-office-2
```
<!-- docs-check: output -->
```
ok  both runs are in prove-runs: the same 110 jobs in each, 1 attempt at a job
  before     payments-back-office-1-…  110 of 110 jobs passed
  after      payments-back-office-2-…  100 of 110 jobs passed
  settings   11, each compared on its own; a job passes when every attempt compared passed
  whole set  one row more: the 110 jobs ask for 40 different things, and one of those passes when every job asking for it passed
  note       the smallest setting here has 10 jobs: so few that a change in one setting is seen only when it is very large, and not always then; more jobs show smaller changes, more attempts do not
next: poisson-prove diff payments-back-office-1-… payments-back-office-2-…
```

Run the `next:` line it prints. The answer is the first line, and the table lower down says where. The lines between say how Prove worked it out, and you can skip them:

```text
worse  failed: 0 safer, 2 worse (paired test on shared seeds)
...
condition            event   before  after  change  verdict    rise   fall
setting landed:l0    failed  0.000   0.000  0.000   unchanged  0.917  no room
setting landed:l1    failed  0.000   1.000  +1.000  worse      0.917  no room
...
setting whole set    failed  0.000   0.250  +0.250  worse      0.272  no room
```

The table counts failures, so up is bad. In `landed:l1`, where a refund goes through but answers with a timeout, no job failed before and every job fails now. That is the bug.

`2 worse` is that one broken setting: `whole set` counts the same jobs once more. `--no-whole-set` on the export leaves that row out, and the answer is then `1 worse`.

`diff` ends with a `next:` line of its own. It writes the comparison to a folder, as a page you can send to someone.

Now compare the first version with itself: run it twice in another folder that holds the same two files, and follow the `next:` lines. Every job passes both times, and the answer is `too small to tell`. That is right: ten jobs in each setting are too few to say that nothing changed.

## What the words mean

| word | what it is |
|---|---|
| job | one task of your set, with a known right answer. It passes when every attempt at it passed |
| setting | one kind of difficulty at one level, as `landed:l1`. Each is compared on its own |
| `whole set` | one more row, about everything the set asks for. Several settings can ask for the same thing, and it is counted once here. It passes when every job asking for it passed. With one setting there is no such row |
| `before`, `after` | the share that failed in each run |
| `verdict` | `worse`, `safer` or `unchanged`. `unchanged` is that no change was found in that row, and `rise` says how large a one could have been missed |
| `rise`, `fall` | the smallest rise, and the smallest fall, in failures that the row would show 4 times in 5. A smaller one can pass unseen. `no room` is that nothing failed before, so nothing can fall |
| left out | a job with an attempt that could not be judged, for example because the check itself broke. It is taken out of both runs, and the line says which run lost it |

An attempt that ran out of time, or ended with an error or no reply, is not left out. It counts as failed, and the `before` and `after` lines say how many there were.

## What the answer means, and what to do

| Prove's first word | what it means | what to do |
|---|---|---|
| `worse` | the new version fails more in at least one row, by more than chance explains | find the rows marked `worse` in the table. `poisson-tasks test` printed the command that opens a failed job |
| `safer` | it fails less in at least one row, and nothing got worse | keep the change |
| `trade` | some rows got worse and others got better | read both kinds of row, and decide which matters to you |
| `too small to tell` | no difference was found, and one could have been missed | it does **not** mean that nothing changed. Read `rise` for how large a change could hide, and use more jobs |

If `whole set` is the only row marked, read [the caution below](#when-whole-set-is-the-only-row-marked) first.

### How many jobs you need

More jobs show smaller changes. More attempts at the same jobs do not. This is the smallest rise in failures you would see 4 times in 5, in a set with 11 settings, by how many of the jobs the earlier version failed:

| jobs a setting | one setting: failed none | failed 1 in 10 | failed 3 in 10 | whole set: failed none | failed 1 in 10 | failed 3 in 10 |
|---|---|---|---|---|---|---|
| 10 | 0.917 | none | none | 0.272 | 0.404 | 0.440 |
| 20 | 0.519 | 0.618 | 0.612 | 0.139 | 0.252 | 0.304 |
| 30 | 0.358 | 0.487 | 0.516 | 0.093 | 0.196 | 0.245 |
| 60 | 0.184 | 0.305 | 0.354 | 0.047 | 0.128 | 0.169 |
| 120 | 0.093 | 0.196 | 0.245 | 0.024 | 0.085 | 0.117 |
| 180 | 0.063 | 0.152 | 0.196 | 0.016 | 0.068 | 0.094 |

`none` is that no rise at all would be seen that often. These are a guide and not a promise: each holds when only that row changed.

The `whole set` columns are for a set that asks for four different things at each seed, as the payments set does: 40 at ten jobs a setting. The export's `whole set` line says how many yours asks for. With fewer, only a larger rise is seen: with 30 in place of 40, 0.358 and not 0.272.

- **Ten jobs a setting** tell you about the set as a whole. About one setting they tell you only that it broke completely.
- **Spend on jobs, not attempts.** Give both versions `--tasks-per-level 30` and one attempt. It costs the same as ten jobs at three attempts and shows much smaller changes.
- **To say that one setting had no large change** (0.200 is Prove's line), use 60 jobs when the earlier version failed none of them, 120 when it failed 1 in 10 and 180 when it failed 3 in 10.
- **Above 60 jobs, name the seeds**: `--tasks-per-level` stops at 60, and `--seeds 1-120` gives 120 jobs in each setting.
- **If you have one question about one setting**, and you had it before you ran anything, add `--arm landed:l1` to the export. Fewer rows are tested, so 30 jobs show 0.251 there and not 0.358. Do not pick the setting after you have seen the answer.

`--accept 0.10` on the export sets the smallest change the comparison must be able to see, where Prove's own is 0.200.

## In CI

Put `check` in place of `diff`. It exits 4 when something got worse and 0 otherwise:

<!-- docs-check: skip reason="each run's name ends in characters of its own" -->
```bash
poisson-prove check tools-1-4848f0 tools-2-cd2d80 --event failed
```

`poisson-tasks export --to prove … --json` gives the two names, as `before.run` and `after.run`. Four things to know:

- **It also exits 0 on `too small to tell`.** A green job says that nothing was found to be worse, and not that nothing is.
- **It also exits 4 when a setting has no job left to compare**, and it names the setting. Find out why its jobs were left out.
- **`whole set` is one of the rows it counts**, so one broken setting can read `2 worse`, [as above](#try-it-without-an-agent-of-your-own).
- **Prove counts rows with no outcome, and `left out` counts jobs.** Prove's number can be higher: a thing asked for whose jobs were all left out is a row with no outcome too.

## When the two runs do not match

Both versions must do the same jobs: the same tool file, the same settings file, and versions of Tasks that make the same jobs, as 0.6.1, 0.7.0, 0.7.1 and 0.7.2 do. If they did not, the export writes nothing and says which it was. Mostly the answer is to run the earlier version again.

**`--shared-jobs` compares only the jobs both runs hold, and it can hide a broken version.** An agent that hangs until you stop the run loses exactly the jobs it would have failed, and Prove cannot see that they are gone. Only the export's own note says so. Use it when you know why the jobs are missing.

**The limit on calls is not checked.** If you changed the most calls an attempt may make between the two runs, run one of them again.

## Before you act on it

### When `whole set` is the only row marked

`whole set` counts each request as if it stood alone. Requests made from the same seed can fail together, and then this row can say `worse` or `safer` when nothing changed. So look at the table that `poisson-prove diff` prints. If `whole set` is the only row marked `worse` or `safer`, do not act on it yet. Run both versions again on other seeds: `poisson-tasks test --seeds 11-20` where the first runs had seeds 1 to 10. Any seeds the first runs did not use will do, and `test` prints the seed of each job as it runs. Export those two folders and run `diff` on them. If `whole set` says the same word again, believe it. If it does not, treat the first one as nothing found.

### When jobs were left out

When one run has many more left out than the other, or a setting has none left, find out why before you read the answer. It can look better or worse than it is.

### When you ran several attempts at a job

A job passes only when every attempt passed, so the answer is about doing a job every time, and not about the average. Two versions that both pass 80 of 100 attempts can differ: one that always does the same 80 jobs does more jobs every time than one that does each job 8 times in 10.

Many attempts can also hide a difference. At ten attempts an agent that fails 1 try in 10 already fails most of its jobs, and there is little room left to look worse. One attempt and more jobs is the better use of the same money.

### When you share the store

The two runs are in `prove-runs`, or in the folder you name with `--store`. They hold your agent's command as you typed it, so a path or a secret typed into the command is in there. They do not hold your agent's replies or the calls it made.

The same export again changes nothing. An export with other options makes runs of its own beside the first.

## Run the built-in tasks under Prove

The built-in tasks can also be run by Prove itself, in place of verifiers. This is for a study of the tasks and not for comparing your agent, and `poisson_tasks.adapter` is the module that does it. Without Prove installed, `import poisson_tasks` and every module under it work as they do with it. The adapter then raises a `ModuleNotFoundError` that names the extra, and `export --to prove` refuses with the line that installs it. The tests that need Prove are skipped without it, and say so.

The extra installs `poisson-prove` 0.7.5 or later, with no upper bound. This route is checked from both sides: every release of Tasks is run end to end against the Prove that PyPI serves; every pull request and release of Prove runs the same check, from the latest release of Tasks, before it ships. The command it adds is `poisson-prove` (`python -m poisson_prove` is the same).

### The scripted path, end to end

The example is installed with the package, so the route runs from the install alone, in any folder. It needs the tokenizer file, which `doctor` fetches once. Give it a folder with no `tasks.toml`, since `doctor` checks that file too when it is there:

<!-- docs-check: run -->
```bash
mkdir -p built-in && cd built-in
poisson-tasks doctor --fix --yes
```

<!-- docs-check: run -->
```bash
python -m poisson_tasks.prove_example
```

The example writes a pre-registration, a registry module that loads it under its own hash, and a Prove sweep spec beside them, and runs three real `poisson-prove sweep` processes, one per arm, driven by the reference policy: the one that plays each task correctly. It then reads the stored episodes back through Prove's own command and prints their outcomes, and runs a `poisson-prove diff` of the two depth arms. Every episode comes back `passed`, and the depth arms differ in turns: 2 at `d1`, 4 at `d3`. The example reads the `diff` from `--json`, where `truncated` is 0, which is the registration's horizon cutting no arm short. That is the point of the scripted path: the instrument is exercised with the model taken out, so a later failure is a model's and not the instrument's.

Its last lines are two commands, and they run as printed: `cd` into the example's folder, then `poisson-prove inspect` on the stored episodes of the `d3` arm. `inspect` ends with a `next:` line, and that one runs there too: it calls one of the episodes again.

This example compares no two versions of an agent. For that on the built-in tasks, go on to [Tasks, Prove and Trace together](https://github.com/poisson-labs/trace/blob/main/docs/recipes/with-tasks-and-prove.md). It starts a new example, with runs of its own: an agent before and after a fix, and at which step the old one stopped.

It takes a few seconds, calls no model, opens no connection, and writes about 70 KB under `./example-store` in the folder it is run from (`--store DIR` names another). Delete that folder to start over. Without Prove installed it refuses in one line and writes nothing. The module, `poisson_tasks/prove_example.py` in the installed package, is source to read; [python.md](python.md) lists the other examples.

From a checkout of this repository, the extra is installed with the development tools, and `examples/prove_sweep/run.py` runs the same module with its store beside itself, under `examples/prove_sweep/example-store`, which git ignores:

<!-- docs-check: skip reason="needs a checkout of this repository and installs from PyPI" -->
```bash
.venv/bin/pip install -e ".[dev,prove]"
.venv/bin/python examples/prove_sweep/run.py
```

### What a release checks

`scripts/release/prove_e2e.py` is the same route from nothing but two published packages: it takes the wheel built from the tree, makes a fresh environment, installs the wheel with its `prove` extra so that `poisson-prove` comes from PyPI, runs the example, both as `python -m poisson_tasks.prove_example` in a folder of its own and as the repository's file, and the real `poisson-prove` command on the built-in tasks, reads the episodes back, and then uninstalls Prove and checks that Tasks still imports and that the adapter is refused with the extra's name. Every release runs it ([releasing.md](releasing.md)), and so does the fast lane of the pull request check.

### Registrations, and the horizon

A study run down this route is registered before it runs: which levels of a knob it sweeps is written down in advance, and is not a property of the generator. `poisson_tasks.adapter.validate_preregistration` checks a registration, and takes depth and the decoy-tools dial only. A sweep of a knob without its control arm is refused, rather than letting the study run.

A registration's **horizon** is the largest `max_turns` over its arms (`spec.max_turns(slack)`, [knobs-and-arms.md](knobs-and-arms.md)), and it is checked rather than declared: `validate_preregistration` recomputes it and refuses a document that states a different number. The horizon is what Prove uses to cut an episode short, so a wrong one would silently truncate the deepest arm.
