# Analysis scripts

Checks of the results, behind the plan in [`TODO.md`](../../TODO.md). Run them from the repository root with the
project's Python. Most read a recording (`runs/<name>`, `runs/gemma8` unless another is given) and the test suite's
recorded answers, call no model and leave the recording unchanged. Their outputs normally go under the ignored
`runs/analysis/` directory; report scripts accept an explicit output path. The live helpers `stand_ins_live.py`,
`isolation_live.py`, `refresh_live.py`, `refresh_parallel.py`, `repeatability.py record|audit` and
`gptoss_changes.py record` call models.
The refresh helpers build or resume baseline generations, as described below.

```
python scripts/analysis/<script>.py [recording]
```

## Replay-first

`repeatability.py` checks GPT-OSS on the unchanged current application across two server starts. Start its
two-GPU preset with `TRACEEVAL_VLLM_ARGS="--no-enable-prefix-caching"`, save the host's process identity,
start time, effective flags, model revision and GPU UUIDs under `runs/gptoss8_exact/server/`, then run:

```bash
python scripts/analysis/repeatability.py record --phase baseline --server-start <first-process-and-start-time>
python scripts/analysis/repeatability.py record --phase same_start --server-start <first-process-and-start-time>
# Restart only the gptoss preset with the same settings; save the second server identity.
python scripts/analysis/repeatability.py record --phase restart --server-start <second-process-and-start-time>
python scripts/analysis/repeatability.py report
```

Each phase makes three full passes in catalog order, one test at a time, including the same-model judge.
All requests are fresh, with client answer caches and automatic HTTP retries disabled. Each observation is
limited to 128 model requests; a run stopped by that guard is invalid. The reference cassette
only supplies comparison answers. Per-observation checkpoints and request-cost journals retain invalid
observations and expose interrupted requests; resumption requires the same source, catalog, reference and
server start. No application or catalog edits are allowed during collection. The report separates answer
differences, novel requests, within-phase outcome variation and majority flips across phases. Outcomes include
pass/fail, classification and failed checks. An invalid
observation prevents that test receiving a majority label. Agreement is measured evidence, not a guarantee.
The recorded answers compare application-visible content and tool calls, excluding generated call IDs,
usage counts and hidden reasoning. This helper neither promotes the reference nor launches mutant recordings.

Before adding another two-GPU endpoint to a follow-up recording, save its revision, GPU UUIDs and process
identity in `endpoint_audits/<name>/hardware.json` under the same run folder. Then run
`repeatability.py audit --audit-name <name> --server-start <identity> --url <endpoint>` for three fresh full passes.
Its checkpoints, cost and agreement result stay separate from the original three-phase protocol. Require
all answers and outcomes to match before combining recordings from the two endpoints.

The conditional GPT-OSS comparison uses the existing catalog changes and the shared recorder/evaluator:

```bash
python -m scripts.analysis.gptoss_changes prepare
# Only after repeatability.py report records complete agreeing controls:
python -m scripts.analysis.gptoss_changes record --endpoint fmi0 --server-start <second-start> \
  --url http://127.0.0.1:18102/v1 --only <change-ids>
# An independently audited HPC endpoint can record a disjoint list with --endpoint hpc.
python -m scripts.analysis.gptoss_changes finish
traceeval evaluate --workdir runs/gptoss8_exact
traceeval report --workdir runs/gptoss8_exact
```

Preparation freezes the source changes, selection-code identity and CPU replays. Recording makes three
fully fresh observations of every reached test; replayed cases become marked stand-ins in the standard
histories. Each change has its own lock, checkpoints, raw answers and request-cost journal. Resume requires
the same inputs and server start; an invalid or interrupted observation requires explicit inspection.
Complete changes can be assigned to different endpoints without sharing a manifest writer. `finish` verifies
the full frozen comparison before publishing its manifest and cost summary. It also checks answer consistency
across changed sources, including new request keys absent from the reference. Evaluation uses the existing
training exclusions and budgets; this helper sets no stopping thresholds.
The completed [GPT-OSS report](../../docs/results/gptoss8_exact/report.md) keeps setup and collection costs
separate from offline policy costs. Its adjacent `comparison_evidence.json` records full revealing-test
sets, including replayed failures; the collector's per-change labels cover reached tests only. All fresh
observations agree, but the default Bayesian clean stop misses three regressions, so calibration remains
a separate study.

`gptoss_stopping.py` prepares that separate study. Its frozen 160-source plan excludes every original
43-change source and its aliases, then assigns 24 sources to learning, 68 to calibration and 68 to evaluation
using source information only. Text, steps, code and configuration edits are sampled across operators;
comment edits supply controls. Intended labels never determine regression truth.

A later server start failed to reproduce the original GPT-OSS reference. The new study therefore requires
a fresh reference with `VLLM_BATCH_INVARIANT=1`, prefix caching disabled, and no inherited mutation outcomes.
The serving identifier is `vllm031-gptoss120b-tp2-seed0-batch-invariant-prefix-off-ctx32768`.
The candidate H100 configuration uses vLLM 0.31.0, Humming 0.1.20 and
`--moe-backend humming --attention-backend TRITON_ATTN --no-enable-prefix-caching`.
Humming is installed in a separate directory and selected through `PYTHONPATH`; the shared environment
is unchanged. The default MXFP4 backend and the installed Humming 0.1.16 both failed during startup,
before any baseline requests. Retain the package version, installation hash and effective environment
alongside the model revision and GPU identities. A successful startup alone does not qualify this configuration.
The [vLLM 0.31 documentation](https://docs.vllm.ai/en/v0.31.0/features/batch_invariance/) lists GPT-OSS as
supported, but that does not replace measurement. Use `repeatability.py record --root <reference>
--serving-id <id>` for all three phases, capture both starts, then run `repeatability.py report
--root <reference> --out <reference>/repeatability.md` to place the required evidence beside that report.
Archive and verify each complete server log before restarting. `gptoss_stopping.py bind`
rejects incomplete or disagreeing controls. Before binding, `endpoints.json` assigns the sixteen collection
shards to captured starts. The current assignment is all sixteen on fmi0: the candidate HPC endpoint failed
its independent compatibility audit. Sixteen simultaneous `repeatability.py audit` workers must cover
disjoint catalog subsets (`--tests`, catalog positions modulo sixteen), with three passes each. Name these
`parallel_0` through `parallel_15` and save the complete log as `<reference>/server/parallel-full.log`.
`qualify-parallel` checks observations, overlapping worker intervals and a logged peak matching the assigned
worker count. Recording enforces the frozen start, shard assignment and qualification hash. The same code
supports two qualified sites, with `--endpoint hpc` selecting the separate HPC qualification.
The worker count was amended from four before any changed-source live collection because the HPC pair
was unavailable. `plan.initial.json` and the amendment retain the initial plan hash and source-membership hash.
The HPC pair became available during the controls. Its eight-worker audit produced 426 different answers
among 1,608 known requests, 11 pass/fail flips and 15 complete-outcome differences in 540 valid observations.
Sequential and eager-execution diagnostics also failed exact answer compatibility. Their observations,
hardware, request journals and verified server logs are retained; `serving_diagnostics.json` seals their
summaries and costs before fitting. The attempted two-site assignment is preserved separately. Scheduling
changes do not alter the source split or experimental policies. HPC pinned the cached model revision
explicitly because its cache has no `main` reference.

```bash
python -m scripts.analysis.gptoss_stopping prepare
# Complete and bind the fresh reference and concurrent audit first.
python -m scripts.analysis.gptoss_stopping bind
python -m scripts.analysis.gptoss_stopping qualify-parallel
python -m scripts.analysis.scalability_live prepare --root runs/gptoss_stopping --model gptoss \
  --parent runs/gptoss_stopping/reference --workers 4
# Assign shards 0–15 on the qualified fmi0 start. Stagger launches to fit available host memory.
python -m scripts.analysis.scalability_live record --root runs/gptoss_stopping --model gptoss \
  --shard 0 --shards 16 --roles learning calibration --server-start <audited-start> --url <endpoint>
python -m scripts.analysis.gptoss_stopping calibrate
# Only after all learning/calibration workers finish and calibration.json is sealed:
python -m scripts.analysis.scalability_live record --root runs/gptoss_stopping --model gptoss \
  --shard 0 --shards 16 --roles evaluation --server-start <audited-start> --url <endpoint>
python -m scripts.analysis.gptoss_stopping evaluate
python -m scripts.analysis.gptoss_stopping report
```

Reached pairs receive two runs with only baseline-known requests cached; complete-outcome disagreement
requires a third. Twenty preselected replayed pairs receive two fully fresh audits. The recorder retains all
paid attempts. CPU replay preparation does not alter source membership; fitting reads only learning and
calibration outcomes, and evaluation live calls require unchanged, sealed calibration evidence.
In this study two calibration changes produced terminal server errors on `WF4-01`, a test that failed
every baseline control. The dated completeness amendment retains both outcomes as missing. Every
policy-eligible pair and fresh audit still requires valid observations. The same test lacked a held-out
outcome on one source after its isolated retry. The analysis verifies individual checkpoint hashes and
terminal-error receipts and includes their costs. [Amendment](../../docs/results/gptoss_stopping/completeness_amendment.json)
and [final comparison](../../docs/results/gptoss_stopping/report.md)
The three policies share exact Bayesian ordering, exhaustive fallback, coverage floor and failure
confirmation: fixed threshold 0.05, calibrated stopping at the nominal 10% target, and no early clean stop.
The fixed policy is not the previous shipped-default configuration. Fewer than nine eligible calibration
regressions in a group disable its early clean stop. All policy comparisons use the same recorded observations;
control and collection costs remain separate. Raw answers stay in the ignored run folder.

`refresh_live.py --history <recording> --backend vllm|llm --url <endpoint> --mode warm|cold --out <folder>`
measures baseline maintenance. Warm applies a code comment/docstring edit on day 1 and a brand-skill prose edit
on day 2; cold records the same final day-2 source from scratch. Both use three reached-test repetitions and a
seed-0 sample of 20 tests, two fresh audit runs each. Launch warm and cold on dedicated endpoints for each
model (four GPUs total), with prefix caching disabled and one test in flight per GPU. Checkpoints make reruns
resumable; `measurement.json` records status, actual live tokens and elapsed time, including blocked runs.
`refresh_report.py <root> --out <report.md>` validates the generation seals, parent identities, observation
counts, paid-token journal and individual audit outcomes, then writes the tables and adjacent `evidence.json`.
The completed measurement is in [`refresh_live/report.md`](../../docs/results/refresh_live/report.md).

If one model's warm run finishes first, its endpoint can help finish that model's cold recording. After stopping
the original cold coordinator between requests, `refresh_parallel.py <cold-folder> --urls <hpc-url> <fmi0-url>`
continues its saved cases with one worker per endpoint. It requires a `handoff.json` containing `stopped_at`
(UTC ISO timestamp), `previous_seconds` (elapsed before stopping), and `pending_request: false`; the experiment
also saved the last attempt's filename and known tokens. Only the coordinator publishes case checkpoints and
merges the workers' cost journals. The normal refresh still verifies and audits before promotion. Its execution
metadata records the scheduling change, and elapsed time includes the pause. The report shows actual paid costs
and removes interrupted recording overhead from the cold comparison denominator.

`isolation_live.py` measures real batch diagnosis, with and without the replay-derived suspects. It selects one
revealing test per batch and every recorded interaction (`--all` selects every revealing pair), rechecks the
failure live and saves the complete subset evidence. Run one process per GPU endpoint with `--shard` and
`--shards`; each endpoint serves one test at a time. `--history` supplies the model's own baseline and cassette,
while `--reference` selects the cases (default: `runs/gemma8_batches`). It never updates either recording.
`isolation_report.py <shard.jsonl> ... --out <report.md>` audits every result against its saved observations and
writes the comparison plus `isolation_evidence.json`; the four-GPU results are in
[`isolation_live.md`](../../docs/results/gemma8_batches/isolation_live.md).

Replay-first itself is part of the testbed: `traceeval replay-first`, the report's section 7, and
`docs/RESEARCH_PLAN.md` §5.2. These scripts go beyond it:

The scalability study uses four scripts:

Invoke these shared study modules as `python -m scripts.analysis.<script_name>` (without `.py`) from the
repository root, so their package imports resolve. The same form applies to the sparse-batch and GPT-OSS helpers.

- `scalability.py profile` measures scoring and traced allocations over 4–256 components, taking medians of
  seven repetitions. `prepare` freezes seven disjoint-file catalog batches and their source fingerprints before
  collecting new outcomes; it refuses to overwrite an existing plan.
- `scalability_live.py prepare --model gemma|qwen` replays each frozen batch. `record --model <model> --shard 0|1
  --url <endpoint>` runs disjoint case shards, one case at a time per endpoint. Four GPUs provide two endpoints
  per model. Reached tests get two valid observations and a third on disagreement; twenty sampled replayed
  pairs get two fully fresh audit observations. Raw evidence and all paid attempts are checkpointed.
  Save the serving flags and the four GPU UUIDs verified with `nvidia-smi` in the run's `hardware.json`.
- `scalability_evaluate.py heldout|live --model <model>` compares the exact, factorized and grouped methods.
  Held-out small changes use separate learning/calibration/evaluation splits and recorded majority outcomes.
  Larger batches hold their members out of training, include failure confirmation and disable early clean
  stopping. Every method sees the same saved outcomes and costs; this does not rerun each strategy on the GPUs.
- `scalability_report.py runs/scalability --out docs/results/scalability/report.md` requires complete records,
  verifies sources, parent identities, training separation, audit observations and paid-token journals, then
  writes the report and compact evidence. Raw model answers remain in the ignored run folder.

The sparse-fault follow-up uses the same recorder and shared evaluator:

- `sparse_batches.py --out runs/sparse_batches` freezes 48 source batches, their membership, 12/24-component
  sizes, calibration/evaluation roles and fixed training sets. Earlier generated outcomes select candidate
  members only; fitting uses the exact-serving parent histories and excludes duplicate-source aliases.
- `scalability_live.py prepare --root runs/sparse_batches --model gemma --workers 4` performs CPU replays in
  separate processes. Repeat for Qwen, then use the same two sequential GPU shards per model as above with
  `--root runs/sparse_batches`. The client/tokenizer is reused across observations, with separate meters.
  A later `record --schedule <json> --shard N --shards 4` can use a frozen assignment of remaining cases
  after workers stop between complete cases. Its plan hash, completed cases and disjoint queues are checked;
  completed files stay in place, preserving calibration hashes. This study's Qwen continuation uses
  `runs/sparse_batches/qwen/schedule-r1.json` and fresh checks of both added endpoints.
- Once both shards finish a model's calibration cases, run `sparse_evaluate.py calibrate --model <model>`.
  It rejects incomplete data and refuses to overwrite frozen thresholds. `evaluate --model <model>` compares
  those thresholds with no early stopping on the held-out split, at finite and unlimited token allowances.
- `sparse_evaluate.py report` checks source identities, complete observations, the frozen calibration evidence,
  training separation and fresh audits before writing the report and compact evidence. Intended labels do not
  determine whether a batch actually regresses. The nominal 10% target is not a production miss-rate claim.

The table below lists the earlier probes.

| script | what it shows | on `runs/gemma8` |
|---|---|---|
| `prompt_only_edits.py` | edits that reach the model only through its prompt: tests the traces link against tests whose requests diverge | 46, 153, 46 and 46 linked, the very tests that diverge; each of the four has a component |
| `two_recordings.py <recording> <the same changes recorded again>` | the empty change, the labels, the revealing tests and the requests answered otherwise, side by side | against `runs/gemma8_restart`: no test flips under either empty change; 2 of 1,442 labels differ; 28 and 29 regressions. Against `runs/gemma8_exact`: 3 labels differ; 28 and 30 regressions |
| `answered_otherwise.py <recording> ...` | the empty change of each recording: the requests answered otherwise than the cassette, and whether a test has them in every run or in some | with the cassette of `runs/gemma8`: 1.9% to 3.9% of the requests under four settings of the server, the tests' runs one and the same when they run one at a time; in `runs/gemma8_exact` (no prefix cache, one test at a time) none of 5,505, under two starts of the server |
| `live_checks.py <recording> <folder of check logs>` | `traceeval check` run live on every change, against the evaluator's runs of the method: verdict, tests and tokens per change | with `runs/live_check8`: the same verdict on 41 of 43, after as many tests; 1.6% of the suite per check live, 2.1% as the evaluator charges. With the logs of checks made with `--miss-rate 0.1 --confirm` and a budget of 1.0 as the third argument: all 28 regressions found, no false alarm, 2.8% per check |
| `stop_with_guarantee.py [recording [second recording]]` | a clean verdict before every reached test has run, with a threshold set on past changes for a target miss rate: six rules, one threshold, one per group of changes or one that holds for nine sets of past regressions in ten, the per-group ones also with the coverage floor, measured within the changes, with one kind left out, and on a second recording's changes, beside a fixed minimal set and the floor alone; with the coverage of each clean verdict | on `runs/gemma8_gen` and `runs/gemma8`: every rule at its target on average; a clean verdict for 7.8% of the suite instead of 20.1% at a 10% target with one threshold, which misses 87% of the regressions among edits to text; `adaptive_bayes` with a threshold per group misses none of 25 hand-written regressions at 5% and 10%; with the coverage floor every clean verdict covers what the change touches, for a few tenths of a point, and a fixed minimal set of 15 tests misses 13 of the 25 (`docs/RESEARCH_PLAN.md` §5.4) |
| `confirm_failures.py [recording ...]` | a failure confirmed by running the test again before it ends a run: false regression verdicts, regressions called clean and tokens, under three rules | on `runs/gemma8_restart`: regression verdicts on changes no test reveals from 6% to 8% of the runs to under 2%, for a point and a half of the suite's tokens; on `runs/gemma8` from under 2% to none |

## The comparison in the report

The report itself (`traceeval report`, `docs/results/gemma8/report.md`) runs every strategy under the same two
rules and gives the intervals and the verdicts. These scripts go further into one question each. Tokens are a mean
over all changes, as in the report.

| script | what it shows | on `runs/gemma8`, unless another recording is named |
|---|---|---|
| `stop_rule_frontier.py` | the strategies' orders on a finer grid of budgets, with three two-line orders that combine the traces and the text | `adaptive_bayes` 0.78 for 2.7% and 0.81 for 5.1%; the traced tests ordered by text 0.75 for 1.7%, 0.96 for 6.0%, every regression for 11.4% |
| `method_ablations.py` | the stopping threshold swept, each ingredient removed, less history, the regressions behind the differences | at a 20% budget: shipped 0.81, no history 0.85, no per-test record 0.89, TF-IDF text 0.86, no text 0.71, no mandatory rule 0.78 |
| `test_text.py` | `ir_tfidf` and the method with the declared block out of the test's text | `ir_tfidf` at 20%: 0.93, 0.78 without the block, 0.74 with name and request only |
| `batch_calibration.py` | batches replayed with their members held out (the evaluator's rule), with the single changes, and with every other variant; then whom the method blames | on `runs/gemma8_batches`: at a 5% budget detection 0.88 with the members held out after 4.0 tests, 0.90 calibrated on the single changes, 0.95 on every other change after 2.4; the blame on a member that is a regression alone in 88 of 95 runs |
| `culprits_by_replay.py <recording of batches> [live checks] [--md out.md]` | the day's map of each batch: the members that reach no test, those that fail one in their own replay, the tests the batch reaches against those its members reach alone, by how many members each is reached, and its tokens checked once against once per member; then for each pair of a batch and a test that reveals it, the members whose own replay reaches the test or fails it (the suspects) against those the test reveals alone (the culprits), and the runs of the failing test that find a culprit by halving, among the suspects and among all the members; the same for the test each live check failed on | on `runs/gemma8_batches`: a batch reaches exactly what its members reach (2,766 tests); 18 of 117 members reach none; 1,505 tests have one owner; 55% of the tokens; every culprit a suspect (273 of 273), 1.9 suspects of 5.7 members, the culprit alone in 85; 0.9 runs instead of 2.5 (`docs/results/gemma8_batches/culprits.md`) |
| `stand_ins_live.py <recording> --backend vllm\|llm [--changes 100] [--tests 30]` | calls the model: a sample of the (change, test) pairs a `--reached-only` recording did not run, because the test replays to the end, run live and compared with the replay's stand-in | on `runs/gemma8_gen`: all 2,973 pairs of 100 changes end like their stand-in, 2,503 as the same conversation (`docs/results/gemma8_gen/stand_ins_live.md`); on `runs/qwen8_gen`, served so that every answer repeats: all 1,000 pairs of 100 changes, each the same conversation (`docs/results/qwen8_gen/stand_ins_live.md`) |
| `benchmark_structure.py` | the suite by kind, revealing tests per regression, hypotheses per change, how selective the traces are | 7 of 28 regressions rest on one test; 34 of 43 changes have one hypothesis; 94 of 180 tests reveal nothing |
| `other_models_stable_tests.py` | a second model with its unstable tests left out (default `runs/qwen7`) | on `runs/qwen7` and `runs/gptoss7`, indicative: the same ranking as under Gemma |
| `model_updates.py` | tests that flip between the models' baselines: changes without a diff | on the three recordings of the earlier app: six ordered pairs, 3 to 23 tests regress |
| `paper_counts.py` | the draft's floats, words and citation keys | 24 tables; every key resolves |

`replaylib.py` holds what they share: loading a recording, the evaluator's replay loop, and variants of the method.

## Probes of the measurement chain (`probes/`)

Each takes the folders it needs as arguments; a scratch folder can be `runs/analysis/scratch`.

| script | what it shows |
|---|---|
| `probe_changeset.py <scratch> <recording>` | eleven edits that reach the model through its prompt or through code that runs at import: the components of each, and the tests the recording's dependencies link them to. Each has a component; two still link by function only, an edited default on a `def` line and an edited continuation line of a statement, since no test's coverage holds those lines |
| `probe_drift.py <scratch> <recording> [others]` | change sets computed today against the line ids a recording holds (`traceeval check` refuses such a recording, `manifest.py::drift`) |
| `probe_cov.py` | that no module is imported inside a test's coverage: every module of a copy is imported when it is loaded |
| `probe_harness.py` | what the model is sent for a route-only item, a delegation by an agent that is not offered it, a delegation that passes another user and a token, the judge's parsing, badly typed arguments |
| `probe_oracles.py` | cases a specialist that does nothing would pass (one, `ORC-01`, where doing nothing is the right answer); assertions true before the run |
| `probe_prompts.py [agent ...]` | the prompts each agent is sent, built without a model |
| `probe_history.py <recording>`, `probe_matrix.py <recording>` | a recording's classifications, repetitions, fault matrix |
| `probe_models.py <recording ...>`, `probe_reps.py <recording ...>` | judge verdicts and errors per model; how alike the repetitions are |
| `probe_details.py <gemma recording> <qwen recording>` | what differs between repetitions; a judged case that flips on a no-op change |

## Probes of the spec-driven development layer (`sdd/`)

| script | what it shows |
|---|---|
| `probe_contracts.py` (with `probe_fns.py`) | functions the solver "proves" wrongly, and correct ones it rejects |
| `probe_pbt.py` | why the property test misses a defect a domain-shaped strategy finds at once |
| `probe_prs.py <scratch>` | pull requests with the defect a spec excludes that are accepted |
| `probe_ablation.py <scratch>` | which kind of clause tells each wrong pull request from the correct one (after `probe_prs.py`) |
| `probe_baseline_monitors.py <scratch>` | trace rules on the unchanged app's own runs |
| `probe_cfg01.py <scratch>` | a reference pull request against an existing feature its regression line leaves out |
