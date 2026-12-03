# TODO: the replay-first plan

**Direction.** The paper is built on replay-first testing: after a change, every test is first re-run with the
model answers recorded on the original app. A test that replays to the end has a known outcome for no tokens; a
test that diverges (it makes a request the original app never made) is where the change reaches the model, and only
those tests need the model. `adaptive_bayes` stays as one of the orders compared on the diverged tests.

This file is the plan: what is next, what is open, and one line per finished part with where its results are. The
results themselves are in the README ("Main results") and in `docs/RESEARCH_PLAN.md` §5, with the take-aways in
its §5.9.

## Next, in this order

| | what | state |
|---|---|---|
| 1 | A second application, tau2-bench's airline domain | The pilot is scoped in §4. Installation and execution are pending. |
| 2 | The paper in the venue's format | The venue and its page limit are still to choose (§6). |

The controlled larger-batch calibration study is complete on four GPUs: 48 batches per model, with separate
24-batch calibration and evaluation sets. Exact and grouped inference detect every held-out regression;
calibrated factorized inference misses one Qwen regression. See §9 and
[the report](docs/results/sparse_batches/report.md). The exact method remains the default.
The earlier GPT-OSS comparison uses 4,218 fresh observations and 6,334 marked
replay stand-ins; all fresh answers and repeated outcomes agree. Two replay-first orders find all 27
observed regressions for 1.50% and 1.64% of a suite, but the default clean-stop rule misses three even at
a full budget. The separate frozen study used 24 new learning changes, 68 calibration changes and 68
held-out changes. At 20% of a suite or more, fixed 0.05, calibrated and disabled early clean stopping
found 39, 40 and 44 of 44 regressions. [Held-out results](docs/results/gptoss_stopping/report.md)

## 1. Fair tables (replay only): done

Every strategy runs under the same two rules (`selection/base.py`) and is compared on detection against the tokens
spent, with intervals over the changes, a verdict table and one fault per change in APFD. A batch's members are
held out of what a strategy learns from. Results: `docs/RESEARCH_PLAN.md` §5.6 and §5.5.

## 2. Replay-first in the testbed: done

`traceeval replay-first`, a cassette per recording, the strategies over the diverged tests, a diverged test charged
from its divergence point, and `traceeval check` in two phases. Method and results: `docs/RESEARCH_PLAN.md` §3.3
and §5.2.

## 3. Recording and measurement fixes: done

The recording made after them is `runs/gemma8`. Each fix has a probe in `scripts/analysis/probes/` and a test.

- **The recording:** a manifest of what it was made from and with; the check refuses a recording of another
  version of the app; the empty change; every answer of a changed copy compared with the cassette's; a pair with
  no valid run is missing; the judge's verdict is the first word of its answer.
- **What the model is sent:** the change sets and the dependencies hold it (a skill's text and steps, a tool's
  schema, the agents an orchestrator lists, the tools each agent is offered, the fixture); the cassette counts two
  answers as one when they say the same.
- **The app and the tests:** `_route_only` kept out of the prompt; delegation through the dispatcher's gates; a
  badly typed argument refused instead of a crash; a positive condition for the 22 cases that passed when the
  agent did nothing.

Open:

- [ ] An edited default on a `def` line and an edited continuation line of a statement have no test that executed
      the line, so the change links by function only (`probe_changeset.py`, edits 8 and 9). None of the 43 changes
      is one.
- [ ] Give the generic baseline/mutant recorder the external model-request limit already used by live checks,
      isolation and the GPT-OSS study (128 per observation). The looping generated change
      `g_condnot_llm_openai_9` remains unrecorded by the generic path. Runs stopped by the guard must remain
      invalid observations and receive no regression label.

## 4. More evidence (GPU)

Done, with the results in `docs/RESEARCH_PLAN.md`:

| what | recording | results |
|---|---|---|
| the generated changes, replayed for no tokens and recorded for the tests they reach | `runs/gemma8_gen` | §5.3 |
| a second recording, under another start of the server | `runs/gemma8_restart` | §5.2 |
| exact serving, no prefix cache and one test at a time, for Gemma and Qwen | `runs/gemma8_exact`, `runs/qwen8_exact` | §5.2 |
| a second model, with its own cassette | `runs/qwen8` | §5.2 |
| the second model's 43 changes with every answer repeating, its generated changes, its stop thresholds and their live checks | `runs/qwen8_exact`, `runs/qwen8_gen` | §5.2, §5.3, §5.4 |
| the batches on the current app: replayed, evaluated, checked live | `runs/gemma8_batches` | §5.5 |
| `traceeval check` live on the 43 changes | `docs/results/gemma8/live_checks.md` | §5.2 |
| the replay's stand-ins checked live: a sample of the pairs a recording took from the replay, run with the model, for Gemma and Qwen | `docs/results/gemma8_gen/stand_ins_live.md`, `docs/results/qwen8_gen/stand_ins_live.md` | §5.3 |
| GPT-OSS's fresh controls and frozen 43-change comparison | `runs/gptoss8_exact`, [report](docs/results/gptoss8_exact/report.md) and separate control/comparison evidence | §5.8 |

Open:

- [ ] Model updates as changes without a diff: the three baselines already give six (`model_updates.py`).
- [x] GPT-OSS's current baseline and two fresh controls, with prefix caching disabled: all 6,150 control requests
      and all outcomes agree across two server starts; `docs/results/gptoss8_exact/repeatability.md`.
- [x] Complete the frozen 43-change GPT-OSS comparison on this baseline, keeping setup/audit costs separate:
      27 observed regressions, all reached pairs recorded three times, no answer or outcome variation.
- [x] Calibrate GPT-OSS stopping on a fresh reference with disjoint learning, calibration and evaluation
      changes. All 5,394 selectable reached pairs and 20 fresh audits are complete. Three pairs on one
      baseline-failing workflow are missing under the prospective amendment. All eight intended comment
      controls passed. The [report](docs/results/gptoss_stopping/report.md) separates false clean verdicts,
      budget exhaustion and token costs across all seven budgets.
- [ ] The demo's batch check for the three models, whose cassettes (`tests/cassettes/`) lack the tests the check
      now picks.
- [ ] Real changes beside the generated ones (skill revision histories).
- [ ] A second application not built here: tau2-bench's airline domain (50 tasks, MIT licence). Scoped from its
      source; nothing of it has been run:
      - every model call passes through one function (`tau2.utils.llm_utils._generate_once`), where a recording
        and replaying client goes; the endpoint and the model are set per role, so the local model can play both
        the agent and the user;
      - the policy and the 14 tool schemas are in every agent request. An edit to the policy or to a tool's
        description makes all 50 tasks diverge at their first call; only a change to what a tool does reaches
        some of the tasks, so the replay prunes for that kind alone;
      - its evaluator builds the expected database with the tools of the copy under test, so a changed tool can
        hide itself: the expected state has to come from the original tools;
      - an outcome without a model judge needs its substring check of the answer (`--communicate-scorer
        substring`), which is not the default;
      - 24 of the 50 tasks pass when the agent changes nothing, and how many an open model passes is not known;
      - to check before recording: the ids the server makes up for tool calls (number them, as the `llm` backend
        does), and a report that prefix caching on the server breaks repeatability on these tasks.

## 5. The method: stopping on the diverged tests

Done: a clean verdict with a bounded miss rate (`traceeval check --miss-rate`, a threshold per group of changes set
on past changes), a failure confirmed by running the test again (`--confirm`), and which order of the diverged
tests finds a regression soonest. Method and results: `docs/RESEARCH_PLAN.md` §3.4 and §5.4; live:
`docs/results/gemma8_gen/live_checks_miss_rate.md`.

Tried and not kept:

- the threshold set on the evidence the passing tests have given (the method's odds that something broke, over its
  odds before any test) instead of on its probability. Per group it changes nothing on the generated changes and
  is worse on the hand-written ones (one of 25 missed at a 10% target for 28% of the suite, against none for 15%).
  With one threshold it still misses 21% of the regressions among edits to text;
- replayed outcomes as evidence in `adaptive_bayes`. Teaching it on the tests each past change reaches, instead of
  every test whose traces touch the change, makes its clean verdicts more expensive
  (`docs/RESEARCH_PLAN.md` §5.4). A replayed pass stays out of its posterior: the floor on every test's sensitivity
  would let a hundred free passes call any change clean.

Open:

- [ ] For serving setups with measured answer variation (the earlier batched Qwen and gpt-oss runs): a sequential test of "this test's pass rate
      dropped" against the noise floor of the empty change.

## 6. The paper and the documents

Done: `docs/paper/main.tex`, `README.md` and `docs/RESEARCH_PLAN.md` are written around replay-first, with the
related work verified at its sources (`docs/related_work.md` §8) and selection costs compared with the whole suite
re-run through an exact-match cache. The paper and the method-only summary (`docs/summary/summary.tex`) now
describe live batch isolation, its confirmation and budget, one-removal minimality, and unresolved outcomes.
The paper also reports the four-GPU comparison against the same diagnosis search without suspects, including its
sample and limits (`docs/results/gemma8_batches/isolation_live.md`).

Open:

- [ ] Venue format: the draft includes the main text, references and an appendix with the strategies' algorithms
      and constants. What to cut depends on the venue and its page limit.
- [ ] The Adobe Team's agreement to being named; an anonymous version for a double-blind venue.

## 7. With the Adobe Team

- Keep: selection, ordering and stopping under a budget; multi-agent workflows; mandatory properties; batches.
- [ ] Ask: test runs that replay from recorded model and tool answers; a target miss rate for "clean"; model
      updates as a kind of change; a replay of the selection on their nightly history, aggregated if need be; how
      often their changes touch a prompt every test reads.
- Parked, out of the paper: re-planning (branch `replanning`), the eleven-dimension coverage report, the
  OpenTelemetry event detail, the model-drafted catalog of properties.

## 8. Housekeeping

- [ ] A `LICENSE` file (`pyproject.toml` says MIT) and a CI job for `pytest` and `ruff`.
- [ ] The GPU server's address and login out of `docs/EXPERIMENT.md` and `scripts/gpu_remote.sh`.
- [ ] `CLAUDE.md` says every demo PR's verdict is checked by `tests/test_sdd.py`; 14 of 25 are.
- [ ] With the next change to `traceeval/sut` that needs new recordings anyway: "selectors" becomes "strategies" in
      the two comments of `harness/dispatcher.py` (lines 31 and 133). Any edit there, a comment included, makes
      `traceeval check` refuse every recording made before it, so it waits; the rest of the app's comments read
      well. The inline comment `# edits invalidate approvals` in `services/repository.py` stays as it is: it is
      part of the anchor of the change `code_edit_keeps_review`.

## 9. A day of changelists

The Adobe Team submits a set of changelists (CLs) every day. The day's testing must be prioritized, and a minimal
set of tests must reach coverage.

- Already there: per change, the replay, an order of the reached tests and a stop with a bounded miss rate; a batch
  tested as one change, live failure isolation, and versioned refresh of the final merged baseline with fresh
  repeatability audits.
- The all-component adaptive method and its four-GPU comparison are complete. A sampled audit can
  only watch condition R; stop thresholds need compatible past changes in every group after a baseline refresh.

The daily pipeline:

1. [x] Replay each CL alone and the merged day, without the model: which tests each CL reaches (the CL x test map),
       and the CLs settled for free (`culprits.py::day_map`, printed by `traceeval check <batch>`). Results:
       `docs/RESEARCH_PLAN.md` §5.5.
2. [x] A coverage floor: a cost-aware greedy set of reached tests that, with the tests the replay settles, covers every
       changed component and every affected mandatory property; no clean verdict before the floor has run
       (`coverage.py::coverage_floor`, `traceeval check --floor`). Results: `docs/RESEARCH_PLAN.md` §5.4.
3. [x] The floor with the adaptive order, until the calibrated threshold:
       `traceeval check --miss-rate 0.1 --floor`.
4. [x] On a failure of the merged day, the suspects are the CLs whose own replay reaches the failing test or fails
       it (`experiment/culprits.py`, printed by `traceeval check <batch>`). Results: `docs/RESEARCH_PLAN.md` §5.5.
   - [x] Live isolation: `traceeval check --isolate --confirm`, with a separate token allowance and JSON evidence.
         Reduces to a confirmed standalone culprit or a combination minimal under individual removals; falls back
         to the full batch for interactions and reports unresolved cases. Validated on four GPUs with Gemma and
         Qwen: `docs/results/gemma8_batches/isolation_live.md`. Arbitrary Git changelists still need a member manifest.
5. [x] Overnight: the reached tests the stop skipped, to refresh the cassette for the next day, and a random sample
       of replayed tests run live, to watch condition R.
   - [x] Record the final accepted merged version as a new, immutable baseline generation, with its parent,
         application and catalog fingerprints, model and serving settings. Keep diagnostic subsets out of it.
   - [x] Replay every test on that final version. Refresh its outcomes, traces, dependency information and cost
         estimates as well as its cassette. Run the reached tests still missing a valid result for that exact
         version; reuse earlier check results only when their version and serving provenance match. Preserve
         the old generation and make interrupted refreshes resumable.
   - [x] Audit a seeded random sample of replayed tests with fresh model calls, bypassing all answer caches.
         Report outcome changes separately from answer differences and infrastructure failures, with the sample
         size and token cost. A sample watches R; it does not prove R for the entire suite.
   - [x] Promote only a complete generation that passes the audit and has no newly failing baseline test.
         Keep the previous generation active when refresh or audit is unresolved. Mark incompatible history and
         stop thresholds stale; use the complete reached set until recalibration supports early stopping again.
   - [x] Validate a two-day sequence live, with interrupted refresh and deliberately injected model drift covered
         by controlled tests. Four-GPU comparison against a full three-repetition recording, including fresh
         audits: day-two refresh saves 92.3% of tokens for Gemma and 90.5% for Qwen. All 540 fresh outcomes per
         model agree with the refreshed baseline. The live cold runs also resume after a scheduling handoff;
         its known overhead is reported separately: `docs/results/refresh_live/report.md`.
   - Implementation: `traceeval refresh`; `check --check-evidence` / `refresh --from-check`; USER_GUIDE §9.
     Deterministic tests cover two days, budget and publication interruption, incompatible evidence, model drift,
     new failures, stale thresholds and Windows checkpoint-lock failures. Paper §4.6 and summary §9 document it.

- [x] The adaptive method for a day's many components: one hypothesis per CL, or components taken as independent.
      Implemented as `adaptive_factorized` and `adaptive_grouped`, sharing the original execution loop.
      The exact eight-component method remains the reference. Calibration is separate per method, with training
      purged of overlap with calibration batches and their members. Held-out small-change comparison and capacity
      measurements through 256 components are complete. Four GPUs recorded seven batches of 8–33 components
      per model; every method detects all seven regressions with enough budget. Factorized mean cost is 3.33%
      of a suite for Gemma and 4.14% for Qwen; all 308 fresh audit answers match. Early clean stopping is disabled,
      while replay, coverage and confirmation remain enabled. A controlled joint-only failure beyond the original
      cap is covered by tests. Results: `docs/results/scalability/report.md`; paper §6.7 and the method summary
      are updated. The exact method remains the default.
- [x] Calibrate early clean stopping on controlled larger batches with passing controls and single-fault
      candidates. Four GPUs recorded 48 batches per model at 12 and 24 components, split equally into calibration
      and held-out evaluation. Learning uses 42 earlier exact-serving changes, excluding source-equivalent aliases
      as well as named members; calibration and evaluation have disjoint fault and prose members. All new outcomes
      are retained. The held-out sets contain 12 Gemma regressions and 16 Qwen regressions. Exact and grouped
      inference detect all of them; calibrated factorized inference detects 12/12 and 15/16. Disabling early
      stopping detects all regressions for every method. Factorized inference's entire Qwen cost reduction comes
      from its missed regression. All 526 fresh audit answers match. Results, fixed thresholds and limitations:
      `docs/results/sparse_batches/report.md`; paper §6.7 and the method summary are updated.
- [ ] Validate early stopping on representative production batches and compatible evidence after a baseline
      refresh. The controlled study uses synthetic refactors, prose edits and selected fault candidates;
      its held-out prose families also introduce distribution shift. Its nominal 10% calibration target is not
      a validated production miss-rate bound. Keep training, calibration and evaluation separate in that study.

## Parked: the spec-driven development layer

Out of the paper. Its probes (`scripts/analysis/sdd/`) show what a fix would start from: the solver translation is
unsound outside comparisons and `and`, a proven function need not be the one the code calls, placement clauses
accept unused decoys, and trace clauses pass on runs that did not happen.
