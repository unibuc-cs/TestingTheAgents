# GPT-OSS stopping calibration on new changes

Of 68 held-out changes, 44 caused an observed regression. Replay detected 1, leaving 43 for the stopping policies. With no token cap, fixed 0.05 detected 39, calibrated stopping detected 40, and disabling early clean stopping detected 44. The three policies issued 5, 4, and 0 incorrect clean verdicts, respectively. Their mean live costs per change were 49,887, 52,347, and 55,188 tokens. The budget table below includes all six finite limits.

## Reference compatibility

A later start under the earlier sequential, prefix-cache-off settings failed its fixed-reference audit: 540/540 valid observations, 429 different answers to known requests, 17 pass/fail flips and 24 complete-outcome differences. The earlier two-start controls and 43-change comparison remain finite historical evidence. Their mutation outcomes are not reused in this study. Matching model metadata alone did not establish compatibility. The raw failed audit is retained separately from the original evidence.

## Protocol

The study freezes 160 distinct generated sources before collecting their outcomes: 24 for learning, 68 for stopping calibration and 68 for held-out evaluation. All are distinct from the earlier 43 hand-written sources. Sampling is balanced across operators within text, skill-step, code and configuration strata, with separate comment controls; intended labels never determine regression truth.

Before changed-source live collection, an execution amendment increased concurrency from 4 to 16 client workers because the HPC GPU pair was unavailable. The original plan and source-membership hashes are retained; validation checks that the amendment changes only execution scheduling.

A fresh GPT-OSS-120B reference uses batch-invariant kernels, prefix caching disabled, temperature zero and tensor parallelism two. Reference, same-start and restart phases each make three full sequential passes. Each collection endpoint receives a further three passes, split across its assigned concurrent workers, before any changed source is recorded. The frozen assignment is fmi0: 16 workers (16 total). These finite controls do not certify future requests.

Reached pairs receive two runs behind the fixed baseline cassette, with a third if complete outcomes differ. Baseline-known requests are cached; new requests are sent live on every repetition. Unreached pairs are replay stand-ins. Twenty preselected replayed pairs receive two fully fresh audit runs. Request journals retain paid attempts, invalid observations and unresolved requests.

Only the 24 learning changes fit the method's sensitivities. The existing per-group rule fits its 10% nominal miss-rate threshold on the 68 calibration changes, freezes it, and only then permits live collection of the evaluation changes. CPU replay preparation cannot change the frozen split. A group with fewer than nine eligible calibration regressions gets no early clean stopping. No historical outcomes or thresholds are transferred to the new reference.

All three policies use exact Bayesian ordering, exhaustive fallback, the same coverage floor and failure confirmation. `fixed_0.05` holds the clean threshold at 0.05 under those common settings; it is not a rerun of the earlier shipped-default comparison. `no_early_stop` disables the clean threshold; all other termination rules remain the same. Policy evaluation is offline on the same recorded observations, with selector seed zero. Collection and control costs are separate from policy costs.

## Calibration

| Change group | Eligible calibration regressions | Threshold |
|---|---:|---:|
| a skill's steps | 6 | disabled |
| code | 9 | 0.5 |
| text the model reads | 14 | 0.024727099 |
| the configuration | 9 | 0.45 |

## Completeness amendment

The study recorded approval at 2026-12-02T20:47:28.863018+00:00 before freezing thresholds and before any held-out observations. Two calibration changes had no valid observation for `WF4-01`. This test failed the baseline, same-start, restart and concurrent controls. Each source returned the same server error on three attempts, including one in isolation. Both sources retain their assigned calibration role. The two test outcomes are recorded as missing. [Dated amendment and source hashes](completeness_amendment.json).

| Split | Policy-eligible reached pairs completed / planned | Fresh audit pairs completed / planned |
|---|---:|---:|
| learning | 1,143 / 1,143 | 2 / 2 |
| calibration | 1,860 / 1,860 | 7 / 7 |
| evaluation | 2,391 / 2,391 | 11 / 11 |

The original all-pairs schedule has 3 unavailable reached pairs, 2 in calibration and 1 in held-out evaluation. Every policy-eligible pair and fresh audit met the original observation rule. [Fitting checkpoint and receipts](collection.md).

| Split | Change | Test | Valid observations |
|---|---|---|---:|
| calibration | `g_setting_default_agent_5` | `WF4-01` | 0 |
| calibration | `g_setting_default_agent_8` | `WF4-01` | 0 |
| evaluation | `g_paramdesc_route_to_agent_4` | `WF4-01` | 0 |

## Observed changes

The counts below include regressions settled by replay. Only regressions still open after replay can expose an early clean-stop error.

| Split | Changes | Regressions | Detected by replay |
|---|---:|---:|---:|
| learning | 24 | 18 | 0 |
| calibration | 68 | 39 | 1 |
| evaluation | 68 | 44 | 1 |

The 8 comment-only controls were intended to pass. 0 showed an observed regression. In calibration, 4 of 4 controls passed. In evaluation, 4 of 4 controls passed. The other generated changes have no assigned pass/fail label. Their observed labels come from test outcomes on the fresh reference and changed source.

## Held-out comparison

Costs are mean percentages of one full baseline suite, including replay-only decisions. The all-change mean covers all 68 held-out sources; the passing-change mean covers sources with no observed regression. Cached requests cost no live tokens; confirmation costs are included.

Budget exhaustion counts inconclusive checks that ran out of budget or could afford none of the remaining tests under exhaustive fallback. The mean live token count covers all held-out changes.

| Budget | Policy | Regressions detected | Incorrect clean | False alarms | Inconclusive | Budget exhausted | Mean live tokens | Mean suite cost, all / passing |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 2% | fixed_0.05 | 27/44 | 1 | 0 | 29 | 29 | 21,112 | 1.16% / 1.27% |
| 2% | calibrated | 25/44 | 3 | 0 | 28 | 28 | 20,565 | 1.13% / 1.22% |
| 2% | no_early_stop | 28/44 | 0 | 0 | 29 | 29 | 21,343 | 1.17% / 1.27% |
| 5% | fixed_0.05 | 35/44 | 1 | 0 | 12 | 12 | 38,482 | 2.12% / 2.08% |
| 5% | calibrated | 33/44 | 3 | 0 | 12 | 12 | 37,760 | 2.08% / 1.99% |
| 5% | no_early_stop | 36/44 | 0 | 0 | 12 | 12 | 38,772 | 2.13% / 2.08% |
| 10% | fixed_0.05 | 39/44 | 5 | 0 | 4 | 4 | 49,196 | 2.70% / 2.86% |
| 10% | calibrated | 40/44 | 4 | 0 | 4 | 4 | 51,569 | 2.84% / 2.77% |
| 10% | no_early_stop | 43/44 | 0 | 0 | 5 | 5 | 52,582 | 2.89% / 2.86% |
| 20% | fixed_0.05 | 39/44 | 5 | 0 | 0 | 0 | 49,887 | 2.74% / 2.97% |
| 20% | calibrated | 40/44 | 4 | 0 | 0 | 0 | 52,347 | 2.88% / 2.88% |
| 20% | no_early_stop | 44/44 | 0 | 0 | 0 | 0 | 55,188 | 3.03% / 2.97% |
| 50% | fixed_0.05 | 39/44 | 5 | 0 | 0 | 0 | 49,887 | 2.74% / 2.97% |
| 50% | calibrated | 40/44 | 4 | 0 | 0 | 0 | 52,347 | 2.88% / 2.88% |
| 50% | no_early_stop | 44/44 | 0 | 0 | 0 | 0 | 55,188 | 3.03% / 2.97% |
| 100% | fixed_0.05 | 39/44 | 5 | 0 | 0 | 0 | 49,887 | 2.74% / 2.97% |
| 100% | calibrated | 40/44 | 4 | 0 | 0 | 0 | 52,347 | 2.88% / 2.88% |
| 100% | no_early_stop | 44/44 | 0 | 0 | 0 | 0 | 55,188 | 3.03% / 2.97% |
| unlimited | fixed_0.05 | 39/44 | 5 | 0 | 0 | 0 | 49,887 | 2.74% / 2.97% |
| unlimited | calibrated | 40/44 | 4 | 0 | 0 | 0 | 52,347 | 2.88% / 2.88% |
| unlimited | no_early_stop | 44/44 | 0 | 0 | 0 | 0 | 55,188 | 3.03% / 2.97% |

At unlimited budget, these group counts separate stopping errors from budget exhaustion. A group without enough calibration regressions has its calibrated early stop disabled.

| Change group | Policy | Regressions detected | Incorrect clean | Inconclusive |
|---|---|---:|---:|---:|
| a skill's steps | fixed_0.05 | 9/9 | 0 | 0 |
| a skill's steps | calibrated | 9/9 | 0 | 0 |
| a skill's steps | no_early_stop | 9/9 | 0 | 0 |
| code | fixed_0.05 | 11/12 | 1 | 0 |
| code | calibrated | 10/12 | 2 | 0 |
| code | no_early_stop | 12/12 | 0 | 0 |
| text the model reads | fixed_0.05 | 8/12 | 4 | 0 |
| text the model reads | calibrated | 11/12 | 1 | 0 |
| text the model reads | no_early_stop | 12/12 | 0 | 0 |
| the configuration | fixed_0.05 | 11/11 | 0 | 0 |
| the configuration | calibrated | 10/11 | 1 | 0 |
| the configuration | no_early_stop | 11/11 | 0 | 0 |

Incorrect clean verdicts at unlimited budget:

- `fixed_0.05`: `g_condnot_links_6`, `g_rewrap_link-validation_1`, `g_rewrap_publishing-workflow_1`, `g_ruledel_routing_3`, `g_ruledel_routing_7`.
- `calibrated`: `g_condnot_links_6`, `g_condnot_repository_17`, `g_ruledel_routing_7`, `g_setting_max_title_length_2`.
- `no_early_stop`: none.

## Excluded serving controls

These HPC runs are excluded from changed-source collection. The sequential and eager diagnostics use three tests selected after the concurrent mismatch; they diagnose serving behavior and do not qualify an endpoint or evaluate stopping policies. Eager mode was tested under a new server start, so this diagnostic does not isolate its causal effect.

| Control | Valid observations | Different known answers | Pass/fail flips |
|---|---:|---:|---:|
| HPC concurrent compatibility audit | 540/540 | 426/1608 | 11 |
| HPC sequential diagnostic | 9/9 | 9/51 | 2 |
| HPC eager diagnostic | 9/9 | 6/51 | 0 |

## Recording and control costs

| Evidence | Observations | Paid tokens |
|---|---:|---:|
| Fresh reference: baseline | 540 | 5,456,127 |
| Fresh reference: same_start | 540 | 5,456,127 |
| Fresh reference: restart | 540 | 5,456,127 |
| Concurrent serving audit: fmi0 | 540 | 5,456,127 |
| HPC concurrent compatibility audit (excluded) | 540 | 5,243,769 |
| HPC sequential diagnostic (excluded) | 9 | 94,221 |
| HPC eager diagnostic (excluded) | 9 | 99,603 |
| Reached-pair collection | 13058 | 112,678,880 |
| Fully fresh replay-pair audits | 40 | 339,830 |
| Earlier-reference compatibility audit (failed) | 540 | 5,142,972 |

The first collection launch stopped during 6 attempts. It returned 4 responses costing 8,147 tokens and produced no valid observations. The original journals and reconciliation are archived. Collection resumed in the original shards on the same server start, with staggered worker launches.

On this start the server logged 65,179 successful HTTP responses and 9 terminal HTTP errors. The two reference controls plus fitting and held-out collection returned 123,930,964 tokens to clients. The engine measured 24,741 additional tokens on failed responses. Completed-request usage totaled 123,955,705. Work cancelled before an engine request finished falls outside these counters.

Collection covers 6,529 reached pairs. Paid retry or recovery tokens: 298,166; unresolved request costs: 0. The concurrent-control logs observed these peak running-request counts: fmi0: 16. The earlier failed audit has complete client journals, but its console-log archive failed before the next start replaced the remote log; no independent server-log request reconciliation is claimed for it.

## Limits

This is one synthetic application and a stratified sample of source edits. The formal rule assumes exchangeable calibration and future regressions within a group; a nominal 10% target is not a measured production guarantee. Passing comment controls and semantically similar edits limit independence beyond the distinct source hashes. Replayed stand-ins are not independent live validation of every changed source. Full per-change labels, false-clean ids, threshold evidence, paid collection costs and audits are retained in the adjacent evidence file.
The earlier 43-change comparison uses another reference and another set of changes. Only the three policies within this new held-out comparison isolate the stopping-rule choice.
