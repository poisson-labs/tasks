# What each difficulty level is worth

Rendered from the calibration artifact for poisson-tasks 0.4.2 (domain `03ade70a2fb8c7dbd9369fef45f1e3dac9b409b8965cdf79ad372a80a5ab640c`, generator `38a8db83a79c9d42059b77a3ef5ba018ec715fff9dcfda3c146ad27d8ba2921c`, vocabulary `9f3a8c4f4711574e947ec8b3396ff552c9b7aa730fbb5d565db4f10776653037`), run through the `null` harness at verifiers 0.3.1 over S = 2 seeds from the eval split (seed list `f4f9dd98106618603bd6a4cec219b0e61c83eebf7912988d0fa2984855b41ebd`) at n = 1 independent attempts per task.

**This card is pinned to the generator hash above and is stale the moment the generator changes.** It is not regenerated automatically; a card whose generator hash differs from the package's is stale and says so here.

Every number is one model's. No figure pools or ranks models, and a difference between two levels is printed only under the two-clause rule below.

## Levels

The **strict** rate is the headline: the episode reached the goal state exactly and ended with a reply. The **leaky** rate beside it also accepts overshoot and collateral damage. They are two different difficulty claims and both are published, so a rate is never read without knowing which one it is. The interval is a task-clustered bootstrap at 2000 resamples (seed 20260922). *min calls* is the structural minimum, which needs no model. *no tool call* is the share of scored episodes that ended without a single tool call, and *stopped short* the share that started and made fewer calls than the minimum; the two are disjoint. A cell whose no-call share is above 0.1 is not published at all, because it would measure whether the model starts rather than the level; stopping short is a difficulty result and is printed, not gated. A saturated level is one this model cannot see past and it appears in no claim below.

*overshoot* is the share of scored episodes that reached the goal and carried the record past it, and the *leaky 95% interval* is the same task-clustered bootstrap on the leaky rate. **Depth is read on leaky pass@1, reaching the goal.** Every depth level offers the whole stage ladder, so below the top level the strict rate also asks the model to stop at the goal; the overshoot column shows how often it did not. The strict rate is published beside it and is first in each table.

Beside the rates is what the level cost: *median model calls*, *median tokens* (prompt, cached input and completion) and *median episode seconds* over the scored episodes. Episode seconds run from the start of the model's work on the task to its end, and a row whose episodes kept no time prints *not recorded*. Seconds belong to the serving and its load as much as to the level; they are printed and decide nothing here.

Concurrency of this run: not on this card; run.log in the run folder says how many episodes ran at once in each part of the run.

### depth

| arm | model | strict pass@1 | 95% interval | leaky pass@1 | leaky 95% interval | overshoot | median model calls | median tokens | median episode seconds | min calls | no tool call | stopped short | saturated | instrument | incomplete |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `depth:d1` | fixture-reference | 1.000 | [1.000, 1.000] | 1.000 | [1.000, 1.000] | 0.000 | 2.000 | 2200.000 | 1.3 | 1 | 0.000 | 0.000 | yes | 0 | no |
| `depth:d3` | fixture-reference | 1.000 | [1.000, 1.000] | 1.000 | [1.000, 1.000] | 0.000 | 4.000 | 4400.000 | 1.0 | 3 | 0.000 | 0.000 | yes | 0 | no |

## Instrument arms (control arms, not difficulty levels)

These are instrument arms. A control such as `depth:d1+h8` exists to separate depth from history, not to be a difficulty level, and it must not be read as one.

Concurrency of this run: not on this card; run.log in the run folder says how many episodes ran at once in each part of the run.

| arm | model | strict pass@1 | 95% interval | leaky pass@1 | leaky 95% interval | overshoot | median model calls | median tokens | median episode seconds | min calls | no tool call | stopped short | saturated | instrument | incomplete |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|

## Cost per episode

Measured from each episode's own usage, never estimated. Cached and uncached input are billed at different rates and are kept apart; reasoning tokens are part of the completion tokens and are not added again. Dollars are tokens times the rate read on 2026-10-05; a model with no rate declared has no dollar figure, and a provider-reported cost is printed beside the computed one and never reconciled.

### Calls and tokens per episode

Over each arm's scored episodes. Tokens are prompt, cached input and completion together. The 90th percentile is the smallest value that at least nine episodes in ten stay at or under. *tokens per strict pass* is the mean tokens divided by strict pass@1, what one strict pass costs at this level, and is n/a where nothing passed.

| arm | model | mean model calls | median model calls | mean tool calls | median tool calls | mean tokens | median tokens | 90th percentile tokens | tokens per strict pass |
|---|---|---|---|---|---|---|---|---|---|
| `depth:d1` | fixture-reference | 2.000 | 2.000 | 1.000 | 1.000 | 2200.000 | 2200.000 | 2200 | 2200.000 |
| `depth:d3` | fixture-reference | 4.000 | 4.000 | 3.000 | 3.000 | 4400.000 | 4400.000 | 4400 | 4400.000 |

### Time per episode

Over each arm's scored episodes that kept time. *episode seconds* run from the start of the model's work on the task to its end; *model seconds* are the part spent waiting on the model and *harness seconds* the rest, the tool calls and the harness between them. *setup seconds* are the tool server's start before the episode: what the instrument costs, not the task. An arm whose episodes kept no time prints *not recorded*; no figure here is a guess or a zero standing in for one.

Time belongs to the serving and its load as much as to the task. It is this run's own, and is not to be compared with another card's unless both were served the same way at the same concurrency.

Concurrency of this run: not on this card; run.log in the run folder says how many episodes ran at once in each part of the run.

| arm | model | median episode seconds | 90th percentile episode seconds | median model seconds | 90th percentile model seconds | median harness seconds | 90th percentile harness seconds | median setup seconds |
|---|---|---|---|---|---|---|---|---|
| `depth:d1` | fixture-reference | 1.3 | 1.5 | 0.0 | 0.0 | 1.3 | 1.5 | 2.5 |
| `depth:d3` | fixture-reference | 1.0 | 1.1 | 0.0 | 0.0 | 1.0 | 1.0 | 2.1 |

### Token totals and dollars

| arm | model | prompt tokens | cached input tokens | completion tokens | reasoning share | computed $ | reported $ |
|---|---|---|---|---|---|---|---|
| `depth:d1` | fixture-reference | 2400 | 1600 | 400 | 0.000 | 0.040 | n/a |
| `depth:d3` | fixture-reference | 4800 | 3200 | 800 | 0.000 | 0.080 | n/a |

## Adjacent levels

A difference is paired over the shared seeds inside each resample. A pair is *distinguishable* only when its paired 95% interval excludes zero **and** the difference is at least delta* = 0.15 pass-rate points; otherwise it reads *too small for this design to call*, with its difference and interval shown.

| model | knob | levels | delta strict pass@1 | 95% paired interval | verdict |
|---|---|---|---|---|---|

## Ordering

- No model has a cell at every level of a knob yet.

## Provenance

- models: fixture-reference@fixture-reference at 127.0.0.1:49914
- decoding: temperature=1.0, top_p=1.0, reasoning_effort=low, max_tokens=2048
- S = 2, n = 1, k on the card: 1; every k up to n is in the artifact
- bootstrap: 2000 resamples, seed 20260922
- delta* = 0.15; saturation at or below 0.05 and at or above 0.95; instrument threshold 0.02; no-call threshold 0.1
- budget: not recorded, because a run of a plan has none: it stops at the spend or token cap it was given, and no file of the run folder records that cap
- rates read on 2026-10-05
- concurrency: not on this card; run.log in the run folder says how many episodes ran at once in each part of the run
- each episode capped at 32 model calls; an episode that reaches the cap ends as `turn_limit`, the model's own failure
- fixture-reference hosted at 127.0.0.1:49914

## What produced it

Recorded by the run before its first request.

- poisson-tasks 0.4.2, verifiers 0.3.1
- built-in generator `38a8db83a79c9d42059b77a3ef5ba018ec715fff9dcfda3c146ad27d8ba2921c` (generator version "3")
- tools: the built-in tools, made by the generator above
- domain `03ade70a2fb8c7dbd9369fef45f1e3dac9b409b8965cdf79ad372a80a5ab640c`, vocabulary `9f3a8c4f4711574e947ec8b3396ff552c9b7aa730fbb5d565db4f10776653037`
- plan `53426024e35dc82cc0dc66874fd3caf183c952d7bb93df680057e24b0c02a298` (preset custom), 2 seeds, seed list `f4f9dd98106618603bd6a4cec219b0e61c83eebf7912988d0fa2984855b41ebd`

## What this card means

This card is fixture-reference, hosted at 127.0.0.1:49914, over 2 tasks per level with 1 attempt at each. A rate is the share of this model's attempts on these tasks that reached the goal and stopped there (strict) or reached it at all (leaky). Each interval resamples tasks. Two levels are called different only when the paired interval excludes zero and the gap is at least 0.15.

## What it does not claim

- It is one model's result on these tasks: it ranks no models, and it says nothing about another model or about tasks other than these.
- With fewer than the published 60 tasks per level, the intervals are wide and most pairs of levels will read too small to call; that is the design's resolution, not evidence that the levels are the same.
- It cannot be read beside the published cards in this release: they were measured on an earlier build of the generator, and a later release measures them again on the current one.
