# Analysis scripts

Run the commands from the directory containing `pyproject.toml`, using the project interpreter. Most
analysis scripts read an existing recording (usually `runs/gemma8`) without calling the model. Outputs
normally go under `runs/analysis/`; report writers accept an explicit destination. Run shared study
modules as `python -m scripts.analysis.<module>` so package imports resolve. The frozen studies (GPT-OSS,
scalability, sparse batches) refuse to run on any other selection code than the one they were frozen with: run
them at commit `935aa2d`.

| Task | Start here |
|---|---|
| Record or audit GPT-OSS on a new server start | [Reference controls](#reference-controls), then the [43-change comparison](#43-change-comparison) or [held-out stopping study](#held-out-stopping-study) |
| Measure refresh, batch diagnosis or larger adaptive orders | [Refresh](#baseline-refresh), [isolation](#batch-isolation), [scalability and sparse batches](#scalability-and-sparse-batches) |
| Inspect an existing recording | [Replay probes](#replay-probes), [strategy comparisons](#the-comparison-in-the-report), [measurement probes](#probes-of-the-measurement-chain-probes) |
| Compare what an early clean verdict saves and misses | [The stopping studies](#the-stopping-studies) |

Live calls occur during recording, reference and endpoint audits, baseline refresh, isolation and stand-in
checks. Preparing CPU replays and evaluating policies on recorded outcomes can run offline.

## The stopping studies

The early clean verdict has one implementation, `traceeval/experiment/stopping.py`, which `traceeval check
--miss-rate` uses. Each script below measures it on one population for the paper; none is used by a check.
[The studies side by side](../../docs/RESEARCH_PLAN.md#54-stopping-with-a-bounded-miss-rate-and-a-failure-confirmed)

| Script | Question | Report |
|---|---|---|
| `stop_with_guarantee.py` | Does the miss-rate bound hold on Gemma's and Qwen's generated changes, per group, on kinds never seen and on the hand-written changes? What coverage remains at each clean verdict? | [Gemma](../../docs/results/gemma8_gen/stopping.md) · [Qwen](../../docs/results/qwen8_gen/stopping.md) |
| `gptoss_stopping.py` | Does it hold on a third model, GPT-OSS-120B, with every split frozen before any outcome? It compares a fixed threshold, a calibrated one and none. | [Held-out comparison](../../docs/results/gptoss_stopping/report.md) |
| `sparse_evaluate.py` | Does it hold for held-out batches of 12–24 components, passing batches included? | [Sparse batches](../../docs/results/sparse_batches/report.md) |
| `scalability_evaluate.py` | Do the exact, factorized and grouped orders keep their thresholds on held-out small changes? Its larger batches run with no early clean verdict. | [Scalability](../../docs/results/scalability/report.md) |

## Replay-first

### Reference controls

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

### 43-change comparison

Use the audited reference to record the existing catalog changes and compare orders offline.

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
The report includes replayed failures when defining ground truth. The collector's per-change labels cover
only reached tests. [Results and comparison evidence](../../docs/results/gptoss8_exact/report.md)

### Held-out stopping study

Freeze source identities and their roles before collecting outcomes. Exclude the earlier 43 sources and
their aliases. Sample text, skill steps, code and configuration changes across operators and include comment
controls. Regression labels come from observed failures on the changed application.

```mermaid
flowchart TD
    Plan["Freeze 160 source edits and their roles"] --> Train["24 learning edits: fit test sensitivities"]
    Plan --> Cal["68 calibration edits: record outcomes"]
    Train --> Seal["Fit and seal per-group thresholds"]
    Cal --> Seal
    Seal --> Hold["68 held-out edits: collect evaluation outcomes"]
    Hold --> Compare["Compare fixed, calibrated and disabled early clean stopping"]
```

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
The split and policy definitions stayed fixed when an execution amendment raised concurrency from four
workers to sixteen. `plan.initial.json` and the amendment retain the original hashes. The HPC endpoint
pinned the cached revision explicitly because its cache lacked a `main` reference. Its eight-worker
control and two follow-up diagnostics failed qualification. Keep its observations and costs separate.
[Endpoint controls and execution amendments](../../docs/results/gptoss_stopping/report.md)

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
The frozen study allowed a documented exception for missing `WF4-01` pairs after isolated retries.
Verify the checkpoint hashes and terminal-error receipts and include paid attempts. Every selectable pair
and fresh audit must meet the original observation requirement.
[Fitting checkpoint and amendment](../../docs/results/gptoss_stopping/collection.md)

All policies share exact Bayesian ordering, exhaustive fallback, the coverage floor and failure
confirmation. Compare fixed 0.05, calibrated at a nominal 10% miss rate, and disabled early clean stopping.
Groups with fewer than nine eligible calibration regressions disable early clean stopping. The extra controls
distinguish this fixed policy from the earlier shipped default. Report collection costs separately from the
cost of each policy on the same recorded observations. [Held-out results](../../docs/results/gptoss_stopping/report.md)

### Baseline refresh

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

### Batch isolation

`isolation_live.py` measures real batch diagnosis, with and without the replay-derived suspects. It selects one
revealing test per batch and every recorded interaction (`--all` selects every revealing pair), rechecks the
failure live and saves the complete subset evidence. Run one process per GPU endpoint with `--shard` and
`--shards`; each endpoint serves one test at a time. `--history` supplies the model's own baseline and cassette,
while `--reference` selects the cases (default: `runs/gemma8_batches`). It never updates either recording.
`isolation_report.py <shard.jsonl> ... --out <report.md>` audits every result against its saved observations and
writes the comparison plus `isolation_evidence.json`; the four-GPU results are in
[`isolation_live.md`](../../docs/results/gemma8_batches/isolation_live.md).

### Scalability and sparse batches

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

### Replay probes

| Script | Question | Recorded comparison |
|---|---|---|
| `prompt_only_edits.py` | Which tests diverge when an edit reaches the model only through its prompt? | The trace links and replay agreed on all four edits. [Generated and hand-written changes](../../docs/RESEARCH_PLAN.md#53-generated-changes) |
| `two_recordings.py <first> <second>` | How do the unchanged controls, labels, revealing tests and answers differ between recordings? | [Second Gemma recording](../../docs/results/gemma8/second_recording.md) |
| `answered_otherwise.py <recording> ...` | How often does a repeated request get a different answer? Is variation within a test or across runs? | [Serial and batched controls](../../docs/RESEARCH_PLAN.md#52-replay-first) |
| `live_checks.py <recording> <logs> [budget]` | How do live verdicts, tests and tokens compare with the evaluator? | [Live check logs and comparison](../../docs/results/gemma8/live_checks.md) |
| `stop_with_guarantee.py [recording [second-recording]]` | How do six stopping rules compare across groups, held-out kinds and recordings? What coverage remains at each clean verdict? | [Generated changes and held-out comparisons](../../docs/RESEARCH_PLAN.md#54-stopping-with-a-bounded-miss-rate-and-a-failure-confirmed) |
| `confirm_failures.py [recording ...]` | How do three confirmation rules affect false alarms, missed regressions and cost? | [Live checks with confirmation](../../docs/results/gemma8_gen/live_checks_miss_rate.md) |

## The comparison in the report

`traceeval report` compares the strategies under common rules and gives intervals over changes. The
scripts below isolate the source of a difference. Unless otherwise specified, tokens are means over
all changes in `runs/gemma8`. [Main recording and report](../../docs/results/gemma8/report.md)

| Script | What to inspect |
|---|---|
| `stop_rule_frontier.py` | Sweep a finer budget grid and compare the strategies with three orders combining trace and text features. |
| `method_ablations.py` | Change the threshold, remove one ingredient or reduce the available history. Inspect which regressions explain the difference. |
| `test_text.py` | Remove declared metadata from the test text to measure how much it contributes to TF-IDF and adaptive ordering. [Results for these three probes](../../docs/RESEARCH_PLAN.md#56-without-the-replay-the-strategies-over-the-whole-suite) |
| `batch_calibration.py` | Compare member-excluded training with training on singles or all other variants. Inspect detection and component blame. [Batch results](../../docs/RESEARCH_PLAN.md#55-batches-of-changes) |
| `culprits_by_replay.py <recording> [live-checks] [--md out.md]` | Compare member reach, shared tests, tokens, replay suspects and halving estimates with detected culprits. [Batch map and suspects](../../docs/results/gemma8_batches/culprits.md) |
| `stand_ins_live.py <recording> --backend vllm\|llm [--changes 100] [--tests 30]` | Run sampled replay-settled pairs live. Compare outcomes and conversations with their stand-ins. [Gemma](../../docs/results/gemma8_gen/stand_ins_live.md) · [Qwen](../../docs/results/qwen8_gen/stand_ins_live.md) |
| `benchmark_structure.py` | Count revealing tests, hypotheses per change and selective traces. In the main Gemma recording, seven of 28 regressions rested on one test. |
| `other_models_stable_tests.py` | Repeat the comparison after excluding unstable tests from an earlier model recording (default `runs/qwen7`). |
| `model_updates.py` | Count tests that flip between model baselines when there is no source diff. The six ordered pairs on the earlier app had 3–23 regressions. |
| `paper_counts.py` | Recount the current draft's tables, figures, words and citation keys. |

`replaylib.py` supplies the shared recording loader, evaluator loop and method variants.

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
