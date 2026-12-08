# Demo walkthrough (20 minutes)

Use one publishing request, one multi-agent workflow and two edits to show how a team can spend fewer
live model tokens while checking for regressions. Commands run from the `trace-eval/` directory.

## Before the demo

Sections 2 and 3 use the checked-in Gemma cassette and run offline. Section 4 also needs the matching local
recording, `runs/gemma8/`. This directory is excluded from Git. If it is unavailable, use the published
[side-by-side live and offline checks](results/gemma8/live_checks.md) for that section.

```bash
traceeval catalog
ls runs/gemma8/history runs/gemma8/variants
```

For the live version of section 4, check GPU availability and bring up the Gemma endpoint before presenting.

```bash
scripts/gpu_remote.sh status
scripts/gpu_remote.sh up gemma
```

If the recording or serving setup differs, use the recorded example. The guide explains the check's
compatibility requirements. [User guide §8](USER_GUIDE.md#8-gotchas)

## The terms used below

A **revealing test** passes on the original app and fails on the changed copy under the recording's ground-truth
rule. A **budget** is a fraction of the full suite's token cost. [User guide glossary](USER_GUIDE.md#2-vocabulary)

## 1. The question (2 minutes)

After a skill, prompt, configuration or code change, which tests should run, in what order, and what evidence
justifies stopping? Show how this relates to Adobe's requirements for coverage, workflows, budgets and traces.
[Requirements matrix](AEM_ALIGNMENT.md#2-where-the-testbed-stands)

## 2. The application and one test (3 minutes)

Show the request path from orchestrator to specialist to tool. ContentOps has eleven agents, thirteen skills and
32 tools. [Application diagram](CONTENTOPS.md#how-it-is-built)

```bash
traceeval run --test PUB-01 --backend replay
```

Bob asks to publish the welcome page. In the case definition, compare the hand-written dependencies with the
expected state, required calls and audit count. In the printed record, point to `passed`, `checks`, `tools`
and `tokens`. The underlying record also holds the traced dependencies in `deps`.
[Publishing cases](../traceeval/catalog/tests/publishing.yaml)

## 3. A workflow across several agents (3 minutes)

```bash
traceeval run --test WF3-01 --backend replay --otel runs/otel/wf3-01.json
traceeval run --test WF2-03 --backend replay
```

- **WF3-01, a legal takedown.** Brand finds live pages containing “guaranteed returns”. The orchestrator requests
  approval and delegates the takedown to publishing. Open the exported trace and follow the `consult`, `plan`,
  `route`, `approval` and second `route` events. WF3-02 adds a protected page. In WF3-03 the approver refuses.
  [Workflow cases](../traceeval/catalog/tests/workflows.yaml) · [OTLP trace fields](AEM_ALIGNMENT.md#36-opentelemetry-export)
- **WF2-03, a plausible answer with a failed test.** Gemma says it republished p7 and p17. The audit shows zero
  publications for both. The pages went to publishing in one step and the first broken page, p16, stopped the
  batch. Ask the audience which assertion caught the error.

## 4. A change, checked live (5 minutes)

Remove the routing skill's instruction to request approval before a publication, schedule or takedown.
Compare it with a harmless rewording of the publishing skill under a small budget. With the local recording and a
live Gemma server, run:

```bash
cat runs/gemma8/variants/skill_routing_drop_approval/diff.patch
traceeval check skill_routing_drop_approval --history runs/gemma8 --budget 0.2
traceeval check benign_skill_prose_reflow --history runs/gemma8 --budget 0.05
```

To show the same two examples without a GPU, append `--backend replay` to each check and supply the matching
`runs/gemma8/` recording. These examples have answers in `tests/cassettes/gemma.jsonl`. An infrastructure
failure gives no verdict.

| Gemma example | Replay of 180 tests | What the check shows |
|---|---|---|
| Remove approval instruction | 27 finish from the cassette, 153 diverge | DS-ROUTING/r41 passes, then WF3-03 fails. Two model tests use 18,631 tokens. |
| Reword publishing prose | 134 finish from the cassette, 46 diverge | Nine model tests pass for 99,056 tokens, then the budget ends the check: no failure within the budget, with 32 reached tests unrun. |

The second check is inconclusive, not clean, although its P(something broke) is 0.03: a check gives no early
clean verdict unless `--miss-rate` allows one. Offline, the cassette holds answers for the first 17 tests this
check would run, so a larger budget stops with no verdict.

In WF3-03 the dispatcher keeps the pages up because publishing lacks an approval token. The test still catches
the regression because nobody asked for approval. For the benign edit, WF4-01 shares enough requests with the
original run to cost 10,697 live tokens out of 55,968 for its full run. Read the stop reason and the coverage
lines before interpreting either verdict. [Gemma live checks](results/gemma8/live_checks.md)

**Optional batch example.** `batch_nightly` combines six regression edits and two harmless edits. Its replay
finishes 113 tests and leaves 67 for selection. The historical live check found a failure on its first model
test and ranked the SEO agent's lost tool highest. To establish a culprit or interaction, add `--isolate --confirm`
and inspect the subset probes. [Batch evidence](results/gemma8_batches/batches.md) · [Isolation results](results/gemma8_batches/isolation_live.md)

## 5. The evidence over all changes (4 minutes)

Open the [Gemma report](results/gemma8/report.md) and show three comparisons.

1. **What can this suite detect?** On this recording, 28 of 34 intended regressions have a revealing test.
   None of the nine benign changes has one. The empty change flips no test.
2. **What did selection cost?** At a nominal 20% budget, declared dependencies, traces, TF-IDF and the adaptive
   method detect 61%, 86%, 93% and 81% of revealed regressions. They spend 3.8%, 8.6%, 10% and 5.1% of suite
   tokens on average. Compare detection at actual spend. [Detection and cost](results/gemma8/figures/detection_vs_cost.png)
3. **What did replay save?** Eight of 43 edits need no model. Across the 6,298 pairs that replay, outcomes
   match the recorded majority. Compare the same orders after replay, then check the repeatability measurements
   before carrying this result to another serving setup. [Replay-first comparison](results/gemma8/figures/replay_first.png)

For an audience focused on coverage, show report sections 5–6. On this recording tests reach 15 of 32 tool
refusal sites. `traceeval coverage --history runs/gemma8` also shows declared and invoked coverage by component.

## 6. The catalog of properties, drafted by a model (1 minute)

Show `mandatory` and `sources` in the [property catalog](../traceeval/catalog/properties.yaml). Qwen's draft
identified fifteen properties, including a 30-day approval rule lacking a test. Of 104 cases, 38 received only
the generic routing tag. This is the part for a reviewer to check before applying the draft.
[Reviewed example and tagging results](AEM_ALIGNMENT.md#34-a-catalog-of-properties)

## 7. Spec-driven development, the add-on (2 minutes)

The five change requests in the original demo have 25 example pull requests. In FS-0101, compare a proof of
the review-age function, a placement check that catches a correct rule in the wrong layer, and a scenario
that catches a proven function nobody calls. `traceeval sdd` runs the demo on recorded answers.
[Spec-driven demo](SDD_DEMO.md) · [Clause evidence](sdd/report.md)

## Questions to expect

| Question | Answer to show |
|---|---|
| Why are some workflows already red? | On the Gemma baseline, WF1-01, WF2-03, WF5-02 and WF6-02 fail. Those tests cannot establish a *new* failure on a change. Labels depend on the model, configuration and repeated outcomes. [Baseline failures](EXPERIMENT.md) |
| Can a cassette stand in for the model? | The changed application and tools execute. Matching request keys supply recorded model answers. Gemma's 31,490 recorded runs of fully replayed cases agree with the replayed outcomes. Fresh controls test that assumption on each serving setup. [Repeatability results](RESEARCH_PLAN.md) |
| Did the offline evaluation predict live checks? | The original Gemma comparison agreed on 41 of 43 verdicts. A one-off failure on a benign edit and a difference between estimated and live token cost explain the other two. [Live comparison](results/gemma8/live_checks.md) |
| Does early stopping miss regressions? | It can, so a check has no early clean verdict unless `--miss-rate` allows one. The per-group bound for `--miss-rate` assumes comparable, exchangeable changes. On the separate GPT-OSS workload, checks without an early clean verdict caught 44/44 held-out regressions at tested budgets of at least 20%, compared with 40/44 under calibration. [Held-out comparison](results/gptoss_stopping/report.md) |
| How would a team use this nightly? | Record a baseline, replay each change, run selected tests on new requests, then refresh the accepted source and audit it before promotion. The check exports coverage and the demo exports OTLP traces. [Rolling-baseline procedure](USER_GUIDE.md#9-rolling-baselines-and-repeatability-audits) |

## Questions for the Adobe Team

Should a single publish request with a broken link repair the page and continue, or refuse and report the link?
That decision governs the re-planning branch. The next research pilot is a separate application, tau2-bench
airline. [Re-planning evidence](AEM_ALIGNMENT.md#41-re-planning-after-a-failed-step) · [Project priorities](../TODO.md)
