# Adaptive ordering beyond eight components

The exact eight-component reference, the all-component factorized selector and the changelist-grouped comparison share replay, coverage and first-failure execution. The original method remains the default.

## Protocol

Seven batches were frozen before their new outcomes were recorded: two seeded, disjoint-file catalog batches at each target size (8, 16, 32 semantic components), plus one intended-benign control. Actual sizes are 8–33 components. Each reached case has two valid observations, with a third when outcomes disagree. Four H100 endpoints serve one case at a time, two per model, with prefix caching disabled. This is a common GPU-recorded outcome pool, evaluated offline for each strategy; the strategies were not each rerun independently on the GPUs.
These recordings preceded the runner's uncached-client reuse optimization. Repeated local tokenizer initialization can leave gaps between Gemma requests; these timings are not used for a GPU throughput claim.

Larger-batch training uses only earlier single changes, excluding batch members. Early clean stopping is disabled; a 10% miss-rate threshold fitted on small changes is not transferred. Failures incur confirmation cost: a first failure is rerun, with a third result breaking a pass/fail tie. A first pass uses one observation. Every replayed test costs zero in the strategy comparison.

The separate small-change study uses 178 learning, 171 calibration and 342 held-out changes per model. Each ranking gets its own threshold at a 10% target, with the coverage floor enabled. These historical recordings provide majority outcomes and mean uncached costs; they do not supply confirmation for every case, so this study does not assume it. Thresholds require exchangeability within change groups.

## Capacity

median of 7 repetitions of one decision, 180 tests; traced Python/NumPy allocation, not process RSS; timings include tracing overhead. End-to-end model construction and GPU serving are not timed.
CPU environment: AMD Ryzen 9 7900X3D 12-Core Processor; Python 3.12.15; NumPy 2.5.4; Windows-11-10.0.26300-SP0.

| Components | Method | Latent variables | Score (ms) | Peak traced MiB |
|---|---|---|---|---|
| 8 | exact_cap8 | 8 | 1.08 | 1.84 |
| 8 | factorized | 8 | 0.18 | 0.11 |
| 8 | grouped | 2 | 0.28 | 0.03 |
| 8 | exact_all | 8 | 1.17 | 1.84 |
| 16 | exact_cap8 | 8 | 1.19 | 1.84 |
| 16 | factorized | 16 | 0.39 | 0.21 |
| 16 | grouped | 4 | 0.29 | 0.06 |
| 16 | exact_all | 16 | 338.33 | 470.60 |
| 32 | exact_cap8 | 8 | 0.82 | 1.84 |
| 32 | factorized | 32 | 0.28 | 0.40 |
| 32 | grouped | 8 | 0.28 | 0.11 |
| 256 | exact_cap8 | 8 | 1.08 | 1.84 |
| 256 | factorized | 256 | 2.64 | 3.18 |
| 256 | grouped | 64 | 0.66 | 0.80 |

Allocation includes synthetic model assembly and one score; score time excludes assembly. The capped exact method's flat resource use comes from discarding components above eight. The full exact reference is measured only through 16 components.

## Detection and token cost

Cost is the mean over all evaluated changes, as a percentage of one baseline suite. Budgets and charged outcomes are identical for the three methods within each study. A nominal budget gates the estimated next-test cost; that test's actual cost and failure confirmation can overrun it.

| Study | Model | Budget | Method | Detected / regressions | False clean | Mean tokens (% suite) |
|---|---|---|---|---|---|---|
| heldout | gemma | 2% | adaptive_bayes | 129 / 164 | 8 | 0.90 |
| heldout | gemma | 2% | adaptive_factorized | 129 / 164 | 8 | 0.90 |
| heldout | gemma | 2% | adaptive_grouped | 129 / 164 | 8 | 0.90 |
| heldout | gemma | 5% | adaptive_bayes | 147 / 164 | 6 | 2.04 |
| heldout | gemma | 5% | adaptive_factorized | 147 / 164 | 6 | 2.04 |
| heldout | gemma | 5% | adaptive_grouped | 147 / 164 | 6 | 2.04 |
| heldout | gemma | 100% | adaptive_bayes | 158 / 164 | 6 | 7.65 |
| heldout | gemma | 100% | adaptive_factorized | 158 / 164 | 6 | 7.65 |
| heldout | gemma | 100% | adaptive_grouped | 158 / 164 | 6 | 7.65 |
| live | gemma | 2% | adaptive_bayes | 6 / 7 | 0 | 0.77 |
| live | gemma | 2% | adaptive_factorized | 6 / 7 | 0 | 0.71 |
| live | gemma | 2% | adaptive_grouped | 6 / 7 | 0 | 0.70 |
| live | gemma | 5% | adaptive_bayes | 6 / 7 | 0 | 1.19 |
| live | gemma | 5% | adaptive_factorized | 6 / 7 | 0 | 1.14 |
| live | gemma | 5% | adaptive_grouped | 6 / 7 | 0 | 1.12 |
| live | gemma | 100% | adaptive_bayes | 7 / 7 | 0 | 3.39 |
| live | gemma | 100% | adaptive_factorized | 7 / 7 | 0 | 3.33 |
| live | gemma | 100% | adaptive_grouped | 7 / 7 | 0 | 3.31 |
| heldout | qwen | 2% | adaptive_bayes | 135 / 184 | 0 | 0.87 |
| heldout | qwen | 2% | adaptive_factorized | 135 / 184 | 0 | 0.87 |
| heldout | qwen | 2% | adaptive_grouped | 135 / 184 | 0 | 0.87 |
| heldout | qwen | 5% | adaptive_bayes | 146 / 184 | 3 | 1.67 |
| heldout | qwen | 5% | adaptive_factorized | 146 / 184 | 3 | 1.67 |
| heldout | qwen | 5% | adaptive_grouped | 145 / 184 | 3 | 1.67 |
| heldout | qwen | 100% | adaptive_bayes | 172 / 184 | 12 | 4.29 |
| heldout | qwen | 100% | adaptive_factorized | 172 / 184 | 12 | 4.29 |
| heldout | qwen | 100% | adaptive_grouped | 172 / 184 | 12 | 4.29 |
| live | qwen | 2% | adaptive_bayes | 6 / 7 | 0 | 0.97 |
| live | qwen | 2% | adaptive_factorized | 6 / 7 | 0 | 0.80 |
| live | qwen | 2% | adaptive_grouped | 6 / 7 | 0 | 0.80 |
| live | qwen | 5% | adaptive_bayes | 6 / 7 | 0 | 1.40 |
| live | qwen | 5% | adaptive_factorized | 6 / 7 | 0 | 1.25 |
| live | qwen | 5% | adaptive_grouped | 6 / 7 | 0 | 1.23 |
| live | qwen | 100% | adaptive_bayes | 7 / 7 | 0 | 4.31 |
| live | qwen | 100% | adaptive_factorized | 7 / 7 | 0 | 4.14 |
| live | qwen | 100% | adaptive_grouped | 7 / 7 | 0 | 4.14 |

## Recording and repeatability audit

Paid recording tokens cover collection of the common outcome pool, including repetitions, retries and audits. They are separate from the per-strategy costs above. The audit samples 20 replayed batch/test pairs per model, twice each, with fresh model calls whose answers never enter the cassette.

| Model | Reached pairs / valid runs | Paid tokens | Audit requests / known / different | Changed audit outcomes |
|---|---|---|---|---|
| gemma | 1001 / 2002 | 19,395,646 | 154 / 154 / 0 | 0 / 40 |
| qwen | 1002 / 2004 | 22,169,850 | 154 / 154 / 0 | 0 / 40 |

| Model | Batch | Changelists | Components | Replayed tests | Revealing tests | New failures relative to members |
|---|---|---|---|---|---|---|
| gemma | scale_8_0 | 8 | 9 | 58 | 36 | 1 |
| gemma | scale_8_1 | 6 | 9 | 167 | 7 | 0 |
| gemma | scale_16_0 | 15 | 16 | 4 | 69 | 0 |
| gemma | scale_16_1 | 13 | 16 | 7 | 28 | 0 |
| gemma | scale_32_0 | 22 | 32 | 4 | 38 | 0 |
| gemma | scale_32_1 | 23 | 33 | 4 | 40 | 0 |
| gemma | scale_benign | 7 | 8 | 15 | 1 | 0 |
| qwen | scale_8_0 | 8 | 9 | 57 | 40 | 1 |
| qwen | scale_8_1 | 6 | 9 | 167 | 5 | 0 |
| qwen | scale_16_0 | 15 | 16 | 4 | 72 | 0 |
| qwen | scale_16_1 | 13 | 16 | 7 | 29 | 0 |
| qwen | scale_32_0 | 22 | 32 | 4 | 39 | 0 |
| qwen | scale_32_1 | 23 | 33 | 4 | 41 | 1 |
| qwen | scale_benign | 7 | 8 | 15 | 2 | 1 |

The intended-benign control is labeled by its observed result (gemma: revealing tests = 1; qwen: revealing tests = 2). There are 0 non-regressing model/batch cases in this larger-batch sample. With no passing batch, this sample cannot assess false alarms or clean-change stopping costs.

A new batch failure relative to its members is an interaction candidate: the batch fails where every member's earlier majority outcome passed. Cross-recording model variation can also cause that pattern; this comparison alone does not establish a causal interaction.

A separate check of the uncached-client reuse optimization made two fresh Gemma runs of DS-ROUTING/r03, costing 8,154 additional tokens. Both retained exact known answers while using the same bare client. Each observation had separate token accounting; no audit answer was reused. Client construction measured about 2.9 seconds after startup on this host, which reuse avoids between observations. This is not a GPU throughput benchmark.

## Limits and reproduction

The probability updates are exact within the independent noisy-OR model until the first failure; ranking approximates joint information gain. Neither factorization nor changelist grouping models arbitrary interactions. Controlled tests additionally cover a joint-only failure beyond the original cap. Seven batches in one application do not establish a production miss-rate bound or superiority of one ranking. Combining many mutants can make failures easier to expose than a day with one faulty changelist. The repeatability audit is a sample, not a proof for every reused answer. Hardware timing is not a comparison of model throughput. The saved live rows also retain model-assembly and selection-loop times; fitting on historical changes and model serving are excluded from those timings.

The scripts are `scripts/analysis/scalability.py` (profile and freeze), `scalability_live.py` (replay and record), `scalability_evaluate.py` (held-out and larger-batch evaluation), and `scalability_report.py` (validate and publish). `evidence.json` retains source/selection fingerprints, members, calibrated values, every strategy trajectory and compact audit evidence. Raw observations and request-cost journals remain under `runs/scalability/`.
