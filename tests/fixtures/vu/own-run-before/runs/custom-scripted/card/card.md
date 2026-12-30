# What each difficulty level is worth

Measured on your tools (acme, 5 tools from an MCP tool list), with responses simulated from your schemas. Your backend was never called.

Rendered from the calibration artifact for poisson-tasks 0.7.1 (domain `03ade70a2fb8c7dbd9369fef45f1e3dac9b409b8965cdf79ad372a80a5ab640c`, generator `f01bcf327965f6c8c5351cc7c985b9e1bf6cf5caacbeb8fbba2cc06215886032`, vocabulary `9f3a8c4f4711574e947ec8b3396ff552c9b7aa730fbb5d565db4f10776653037`), run through the `null` harness at verifiers 0.3.1 over S = 2 seeds from the eval split (seed list `f4f9dd98106618603bd6a4cec219b0e61c83eebf7912988d0fa2984855b41ebd`) at n = 2 independent attempts per task.

**This card is pinned to the generator hash above and is stale the moment the generator changes.** It is not regenerated automatically; a card whose generator hash differs from the package's is stale and says so here.

Every number is one model's. No figure pools or ranks models, and a difference between two levels is printed only under the two-clause rule below.

## Levels

The **strict** rate is the headline: the episode reached the goal state exactly and ended with a reply. The **leaky** rate beside it also accepts overshoot and collateral damage. They are two different difficulty claims and both are published, so a rate is never read without knowing which one it is. The interval is a task-clustered bootstrap at 2000 resamples (seed 20260922). *min calls* is the structural minimum, which needs no model. *no tool call* is the share of scored episodes that ended without a single tool call, and *stopped short* the share that started and made fewer calls than the minimum; the two are disjoint. A cell whose no-call share is above 0.1 is not published at all, because it would measure whether the model starts rather than the level; stopping short is a difficulty result and is printed, not gated. A saturated level is one this model cannot see past and it appears in no claim below.

*overshoot* is never reached on your tools: a tool of yours has no stage past its goal, so what the leaky rate accepts beyond the strict one is a side effect. **Every knob here, depth included, is read on strict pass@1 against its first level.** The *leaky 95% interval* is the same task-clustered bootstrap on the leaky rate.

Beside the rates is what the level cost: *median model calls*, *median tokens* (prompt, cached input and completion) and *median episode seconds* over the scored episodes. Episode seconds run from the start of the model's work on the task to its end, and a row whose episodes kept no time prints *not recorded*. Seconds belong to the serving and its load as much as to the level; they are printed and decide nothing here.

Concurrency of this run: not on this card; run.log in the run folder says how many episodes ran at once in each part of the run.

### shape

| arm | model | strict pass@1 | 95% interval | leaky pass@1 | leaky 95% interval | overshoot | strict pass@2 | median model calls | median tokens | median episode seconds | min calls | no tool call | stopped short | saturated | instrument | incomplete | duplicate writes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `shape:w1` | scripted | 1.000 | [1.000, 1.000] | 1.000 | [1.000, 1.000] | 0.000 | 1.000 | 9.000 | 945.000 | 2.8 | n/a | 0.000 | 0.000 | yes | 0 | no | 0.000 |
| `shape:w2` | scripted | 1.000 | [1.000, 1.000] | 1.000 | [1.000, 1.000] | 0.000 | 1.000 | 9.000 | 945.000 | 2.1 | n/a | 0.000 | 0.000 | yes | 0 | no | 0.000 |

## Cost per episode

Measured from each episode's own usage, never estimated. Cached and uncached input are billed at different rates and are kept apart; reasoning tokens are part of the completion tokens and are not added again. Dollars are tokens times the rate read on 2026-09-25; a model with no rate declared has no dollar figure, and a provider-reported cost is printed beside the computed one and never reconciled.

### Calls and tokens per episode

Over each arm's scored episodes. Tokens are prompt, cached input and completion together. The 90th percentile is the smallest value that at least nine episodes in ten stay at or under. *tokens per strict pass* is the mean tokens divided by strict pass@1, what one strict pass costs at this level, and is n/a where nothing passed.

| arm | model | mean model calls | median model calls | mean tool calls | median tool calls | mean tokens | median tokens | 90th percentile tokens | tokens per strict pass | duplicate writes |
|---|---|---|---|---|---|---|---|---|---|---|
| `shape:w1` | scripted | 9.000 | 9.000 | 8.000 | 8.000 | 945.000 | 945.000 | 945 | 945.000 | 0.000 |
| `shape:w2` | scripted | 9.000 | 9.000 | 8.000 | 8.000 | 945.000 | 945.000 | 945 | 945.000 | 0.000 |

### Time per episode

Over each arm's scored episodes that kept time. *episode seconds* run from the start of the model's work on the task to its end; *model seconds* are the part spent waiting on the model and *harness seconds* the rest, the tool calls and the harness between them. *setup seconds* are the tool server's start before the episode: what the instrument costs, not the task. An arm whose episodes kept no time prints *not recorded*; no figure here is a guess or a zero standing in for one.

Time belongs to the serving and its load as much as to the task. It is this run's own, and is not to be compared with another card's unless both were served the same way at the same concurrency.

Concurrency of this run: not on this card; run.log in the run folder says how many episodes ran at once in each part of the run.

| arm | model | median episode seconds | 90th percentile episode seconds | median model seconds | 90th percentile model seconds | median harness seconds | 90th percentile harness seconds | median setup seconds | duplicate writes |
|---|---|---|---|---|---|---|---|---|---|
| `shape:w1` | scripted | 2.8 | 3.4 | 0.1 | 0.1 | 2.7 | 3.3 | 4.2 | 0.000 |
| `shape:w2` | scripted | 2.1 | 2.7 | 0.1 | 0.1 | 2.0 | 2.5 | 3.1 | 0.000 |

### Token totals and dollars

| arm | model | prompt tokens | cached input tokens | completion tokens | reasoning share | computed $ | reported $ | duplicate writes |
|---|---|---|---|---|---|---|---|---|
| `shape:w1` | scripted | 3600 | 0 | 180 | 0.000 | 0.040 | n/a | 0.000 |
| `shape:w2` | scripted | 3600 | 0 | 180 | 0.000 | 0.040 | n/a | 0.000 |

## Each level against the first

On your tools each knob is read against its own first level: the difference is paired over the shared seeds inside each resample, on strict pass@1. A level is *distinguishable* from the first only when its paired 95% interval excludes zero **and** the difference is at least delta* = 0.15 pass-rate points; otherwise it reads *too small for this design to call*, with its difference and interval shown; a pair saturated on the same side is *excluded*.

| model | knob | level vs first | delta strict pass@1 | 95% paired interval | verdict |
|---|---|---|---|---|---|
| scripted | shape | 2 vs 1 | n/a | n/a | excluded: saturated on the same side |

### What each knob did, in words

- shape did not show that it made your tasks harder for this model at this sample size: no level read lower than the first under the two-clause rule.

### What the knob probe measured on the built-in tasks

The probe's statuses below come from the built-in tasks on two models, not from your tools; the table above is measured on your own tools, and the two are not the same measurement.

- shape: does not bite on gpt-5-nano; bites on Qwen3-8B.

## Ordering

- scripted, shape: strict pass@1 across levels [1, 2] is 1.000, 1.000; non-increasing: yes.
  - leaky pass@1 across levels [1, 2] is 1.000, 1.000; non-increasing: yes.

## Provenance

- models: scripted@scripted at 127.0.0.1:21571
- decoding: temperature=1.0, top_p=1.0, reasoning_effort=low, max_tokens=2048
- S = 2, n = 2, k on the card: 1, 2; every k up to n is in the artifact
- bootstrap: 2000 resamples, seed 20260922
- delta* = 0.15; saturation at or below 0.05 and at or above 0.95; instrument threshold 0.02; no-call threshold 0.1
- budget: not recorded, because a run of a plan has none: it stops at the spend or token cap it was given, and no file of the run folder records that cap
- rates read on 2026-09-25
- concurrency: not on this card; run.log in the run folder says how many episodes ran at once in each part of the run
- each episode capped at 32 model calls; an episode that reaches the cap ends as `turn_limit`, the model's own failure
- scripted hosted at 127.0.0.1:21571

## What produced it

Recorded by the run before its first request.

- poisson-tasks 0.7.1, verifiers 0.3.1
- built-in generator `98cbd21dc912bed4dbde5398748b832aae4711c2096f0092c296eab77b52eac3` (generator version "4")
- own-tools generator `f01bcf327965f6c8c5351cc7c985b9e1bf6cf5caacbeb8fbba2cc06215886032` (generator version "own-4")
- tool spec `1777970454047542102d901ddc5d1025a9fb258a621ce77855d82cee22d815f6`: the canonical JSON of your tool file, an MCP tool list; the file's own bytes hash to `0de506261513f27acb6672ce74a25b7ce1967e97d49cf174c53068d00d5243e7`
- domain `03ade70a2fb8c7dbd9369fef45f1e3dac9b409b8965cdf79ad372a80a5ab640c`, vocabulary `9f3a8c4f4711574e947ec8b3396ff552c9b7aa730fbb5d565db4f10776653037`
- plan `5c852b4bd1059861c0e484c108263c98dbb30f26bfa9e0b75c4842cef731571e` (preset custom), 2 seeds, seed list `f4f9dd98106618603bd6a4cec219b0e61c83eebf7912988d0fa2984855b41ebd`

## What this card means

This card is scripted, hosted at 127.0.0.1:21571, on your tools (acme, 5 tools) with responses simulated from your schemas, over 2 tasks per level with 2 attempts at each. A rate is the share of this model's attempts on these tasks that reached the goal with no other change and ended with a reply (strict) or reached it at all (leaky). Each interval resamples tasks. A level is called different from its knob's first level only when the paired interval excludes zero and the gap is at least 0.15.

## What it does not claim

- It says nothing about your real tools' outputs, errors or latency, or about your app: every response in these episodes was simulated from your schemas.
- It is not comparable with the published cards or with built-in runs: the tasks differ, so none of its figures reads against theirs.
- Within this card, levels compare with each other; across two cards, only when the tool file, the `[own]` settings and the seeds are the same.
- Without an intent for every tool (an intent is the line you write for a tool in `[own.intents]` for requests to say in place of its description), choosing a tool was partly a word match with its description.
- A knob that shows no effect here may still matter in your app, and the reverse.
