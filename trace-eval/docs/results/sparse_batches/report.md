# Calibration on larger batches with sparse faults

The frozen study has 48 batches per model: 24 for calibration and 24 held out for evaluation. Each split has 16 earlier-recorded fault candidates and eight intended-clean candidates, balanced between 12 and 24 changed components. Every batch contains a broad return-expression refactor and one prose rewrapping; fault candidates add one generated mutation. These are two or three changelists per batch, not a sampled production day. All new outcomes are retained.

Earlier generated outcomes select candidate faults and previously passing prose edits only. The models fit on 42 exact-serving parent changes; they never fit on these new batches or their member outcomes. The duplicate-source alias `config_retries_0` is excluded as well as named members. Calibration and evaluation have disjoint fault and prose members. The held-out prose families create a distribution shift; a nominal 10% calibration target is not a validated production miss-rate bound.

Each method gets its own threshold from calibration regressions; insufficient evidence disables early stopping. Thresholds are saved separately before evaluation. All policies use the coverage floor and failure confirmation on the same recorded outcomes. A risk threshold cannot yield a clean verdict when the budget leaves attainable coverage unfinished. Infinite allowance isolates stopping errors from budget exhaustion. Finite budgets gate estimated next-test cost; actual cost and confirmation can overrun them. A replayed case uses no model tokens.

## Calibration

| Model | Method | Regression scores | Threshold |
|---|---|---|---|
| gemma | adaptive_bayes | 16 | 0.288645 |
| gemma | adaptive_factorized | 16 | 0.378056 |
| gemma | adaptive_grouped | 16 | 0.022726 |
| qwen | adaptive_bayes | 16 | 0.0211321 |
| qwen | adaptive_factorized | 16 | 0.405606 |
| qwen | adaptive_grouped | 16 | 0.00194072 |

## Intended candidates and observed outcomes

Candidate labels come from earlier recordings; the new recordings determine the outcomes below. A passing control that now fails remains in its original split and counts as a regression.

| Model | Split | Components | Intended-clean: observed clean / total | One-fault candidates: observed regressions / total |
|---|---|---|---|---|
| gemma | calibration | 12 | 4 / 4 | 8 / 8 |
| gemma | calibration | 24 | 4 / 4 | 8 / 8 |
| gemma | evaluation | 12 | 4 / 4 | 6 / 8 |
| gemma | evaluation | 24 | 4 / 4 | 6 / 8 |
| qwen | calibration | 12 | 4 / 4 | 8 / 8 |
| qwen | calibration | 24 | 4 / 4 | 8 / 8 |
| qwen | evaluation | 12 | 4 / 4 | 8 / 8 |
| qwen | evaluation | 24 | 4 / 4 | 8 / 8 |

## Held-out evaluation without a token limit

Costs are means as percentages of one baseline suite. The clean-cost column includes only batches with no observed regression; it does not use the candidates' intended labels.

| Model | Method | Policy | Detected / regressions | False clean | False alarms | Inconclusive | Mean cost | Clean mean cost |
|---|---|---|---|---|---|---|---|---|
| gemma | adaptive_bayes | calibrated | 12 / 12 | 0 | 0 | 0 | 5.74% | 8.68% |
| gemma | adaptive_bayes | no_early_stop | 12 / 12 | 0 | 0 | 0 | 11.71% | 20.63% |
| gemma | adaptive_factorized | calibrated | 12 / 12 | 0 | 0 | 0 | 9.28% | 16.95% |
| gemma | adaptive_factorized | no_early_stop | 12 / 12 | 0 | 0 | 0 | 11.12% | 20.63% |
| gemma | adaptive_grouped | calibrated | 12 / 12 | 0 | 0 | 0 | 7.55% | 12.07% |
| gemma | adaptive_grouped | no_early_stop | 12 / 12 | 0 | 0 | 0 | 11.83% | 20.63% |
| qwen | adaptive_bayes | calibrated | 16 / 16 | 0 | 0 | 0 | 10.24% | 6.28% |
| qwen | adaptive_bayes | no_early_stop | 16 / 16 | 0 | 0 | 0 | 10.24% | 6.28% |
| qwen | adaptive_factorized | calibrated | 15 / 16 | 1 | 0 | 0 | 9.96% | 6.28% |
| qwen | adaptive_factorized | no_early_stop | 16 / 16 | 0 | 0 | 0 | 10.56% | 6.28% |
| qwen | adaptive_grouped | calibrated | 16 / 16 | 0 | 0 | 0 | 9.14% | 3.29% |
| qwen | adaptive_grouped | no_early_stop | 16 / 16 | 0 | 0 | 0 | 10.14% | 6.28% |

**Early-stop miss:** qwen / `adaptive_factorized` calls `sparse_evaluation_12_02` clean after 56 tests and 29.91% of a suite, leaving 104 runnable tests untested. The attainable coverage floor is complete. With early stopping disabled, it detects the regression on `WF4-02` after 71 tests and 44.32% of a suite.

Every other held-out check for this method has unchanged execution and cost. Its entire mean-cost reduction therefore comes from the missed regression, not cheaper successful checks. The threshold is retained as frozen; this result does not justify changing the default.

## Finite-budget comparison

At a 10% nominal suite budget, inconclusive outcomes remain distinct from false clean verdicts. All six finite budgets, from 2% through 100%, are retained in the evidence file.

| Model | Method | Policy | Detected / regressions | False clean | Inconclusive | Mean cost |
|---|---|---|---|---|---|---|
| gemma | adaptive_bayes | calibrated | 11 / 12 | 0 | 3 | 3.28% |
| gemma | adaptive_bayes | no_early_stop | 11 / 12 | 0 | 6 | 3.62% |
| gemma | adaptive_factorized | calibrated | 12 / 12 | 0 | 5 | 3.27% |
| gemma | adaptive_factorized | no_early_stop | 12 / 12 | 0 | 5 | 3.27% |
| gemma | adaptive_grouped | calibrated | 10 / 12 | 0 | 6 | 3.61% |
| gemma | adaptive_grouped | no_early_stop | 10 / 12 | 0 | 7 | 3.70% |
| qwen | adaptive_bayes | calibrated | 9 / 16 | 0 | 8 | 4.08% |
| qwen | adaptive_bayes | no_early_stop | 9 / 16 | 0 | 8 | 4.08% |
| qwen | adaptive_factorized | calibrated | 9 / 16 | 0 | 8 | 4.09% |
| qwen | adaptive_factorized | no_early_stop | 9 / 16 | 0 | 8 | 4.09% |
| qwen | adaptive_grouped | calibrated | 10 / 16 | 0 | 7 | 3.78% |
| qwen | adaptive_grouped | no_early_stop | 10 / 16 | 0 | 7 | 3.78% |

## Recording and fresh audit

| Model | Reached pairs / valid observations | Paid collection tokens | Planned audit requests / different answers | Changed planned audit outcomes |
|---|---|---|---|---|
| gemma | 3247 / 6494 | 52,192,658 | 246 / 0 | 0 / 40 |
| qwen | 3254 / 6508 | 78,725,172 | 224 / 0 | 0 / 40 |

After Gemma finished, Qwen's HPC worker resumed on fmi0's freed GPU, avoiding the HPC time limit. Its checkpoint had no in-flight request or unknown cost; sources, sharding, serving metadata and settings remained the same. The same three preselected replay pairs were each audited twice before and after the move: all 28 fresh answers matched, with no changed outcome across 12 observations. These extra checks cost 65,012 tokens, included in the paid total above. The planned Qwen end audits were collected after all scheduling changes. Hardware transitions and the separate audit evidence are retained in the evidence file.

The longer Qwen evaluation later resumed on all four GPUs: 1701 completed cases stayed in their original folders, and the remaining 1573 cases were assigned once each to four disjoint queues. Both original workers stopped between complete cases with known costs. The source plan and calibration hash remained unchanged. Before either added HPC endpoint recorded evaluation cases, three preselected replay pairs were each audited twice there: all 28 fresh answers matched, with no changed outcome across 12 observations. The extra 65,012 audit tokens are included above; the frozen assignments and checkpoint evidence are retained alongside the results.

Four H100 GPUs initially hosted two endpoints per model, each recording one case at a time with prefix caching disabled, two valid observations per reached case and a third on outcome disagreement. Twenty replayed pairs per model were audited twice using fresh calls. The bare client/tokenizer is reused, while requests, token meters and budgets remain separate. Collection totals include repetitions, audits and retries; they are separate from policy costs. No unknown request cost is accepted.

## Interpretation and reproduction

This controlled sample separates sparse faults from the earlier many-fault combinations. It does not establish performance on real changelist histories or other applications. A prose edit that passed previously can fail in a new batch, so intended-clean and observed-clean counts can differ. Repeated observations support the recorded oracle; sampled audits do not prove all future answers repeat. The original exact selector remains the default.

`scripts/analysis/sparse_batches.py` freezes sources and splits; `scalability_live.py` prepares replays and records; `sparse_evaluate.py calibrate`, `evaluate`, and `report` freeze thresholds, evaluate the held-out split, and validate publication. Adjacent `evidence.json` retains all members, source identities, threshold scores, trajectories, budget comparisons and compact audits. Raw observations and request-cost journals are under `runs/sparse_batches/`.
