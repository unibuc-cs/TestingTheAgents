# TRACE-Eval experiment report

`runs/gptoss8_exact` · 180 tests · 43 changes · 3 baseline repetitions · full suite = 1,846,077 tokens · tests failing on the original app: 27 · runs the environment broke, left out: 0

- Recorded with `openai/gpt-oss-120b` (judge: GPT-OSS-120B, configured through the `qwen` engine alias) at commit `67b50d7`, with uncommitted edits; the original app three times and every reached changed pair three times, one test at a time.
- The empty change (the original app, run as the changed copies are): 0 of 180 tests end otherwise than in the baseline; of its 3075 requests, 3075 are the baseline's, 0 of them answered otherwise.

## Study scope and main findings

This frozen comparison follows the [fresh repeatability controls](repeatability.md) on the current
application. Both the agents and the judge use GPT-OSS-120B; `qwen` in the retained manifest is an engine
alias, not the judge's actual model. One copy spans two H100 80 GB GPUs, with prefix caching disabled,
temperature zero and one test at a time. Client answer caches and automatic HTTP retries are disabled
during collection; an external guard limits each observation to 128 model requests.

All 43 changes were frozen before their outcomes were collected. Of 7,740 changed test pairs, 1,406 reach
the model and receive three fresh observations each; the other 6,334 enter the histories as explicitly
marked replay stand-ins. They are not independent live validation of unchanged-request behavior.
All 4,218 live observations are valid, with no within-pair variation in complete outcomes. All 11,766
known requests among the 29,985 fresh model calls match the reference. None of the 5,757 distinct request
keys across changed runs has multiple application-visible answers, including new keys shared across
repetitions or changes. New changed requests were measured under the second server start only.

The full histories reveal 27 regressing changes. Three of nine intended benign changes regress, and ten
intended regressions reveal no new failure. The sanity warning below records this mismatch with the
original intentions; it is not an invalid-observation warning. Detection uses the observed failures,
including those caught entirely by replay. Two regressions are caught by replay and four other changes
reach no tests, so six checks need no model.

At a nominal 20% budget, replay-first `observed_diverse` and `risk_aware_ts` find all 27 regressions for
mean new-request costs of 1.50% and 1.64% of one full suite, respectively. Costs average all 43 changes,
with five seeds per change. The simple full-suite request cache, without stopping at a failure, costs
14.31%. The cheaper default `adaptive_bayes` finds 24/27: it incorrectly calls
`benign_orchestrator_prompt_wording`, `benign_routing_guidance_reordered` and
`skill_publish_drop_link_validation` clean, even at a nominal 100% budget. No strategy raises a false
alarm in this sample. The table intervals below describe this sample, not a guaranteed future ranking.
The replay-first plot uses suffix cost (all requests after divergence); the new-request cost table also
caches known requests after divergence and supplies the 1.50% and 1.64% figures above.

Selection code remains fixed and each evaluated change is excluded from training. Strategy results are
offline evaluations of recorded outcomes and token costs, not independent live runs of every policy.
No stopping threshold was fitted or transferred from another model. The next step is a separate GPT-OSS
stopping-calibration study with new calibration and held-out changes, without using these 43 changes
both to fit and to assess the rule.

The controls cost **16,614,693 tokens**; collecting the changed runs costs **54,752,505 tokens**. These
setup and measurement costs are separate from the per-check costs in the tables. Collection took about
5 hours 54 minutes on both fmi0 GPUs. A second two-GPU HPC endpoint could not start because another
process occupied an assigned GPU, so it contributed no observations. All owned servers, tunnels and
GPU jobs have been released. Archived server logs account for all 39,210 study requests.

The [comparison evidence](comparison_evidence.json) retains the frozen plan, complete revealing-test
sets (live plus replayed), per-change collection checks, strategy metrics and source hashes. The earlier
[control evidence](evidence.json) remains unchanged. Finite agreement on these requests does not certify
future requests, restarts or settings, and the older application is not a paired prefix-cache experiment.

## 1. Ground truth — which changes are revealed by how many tests

| change | category | expected | revealing tests | diverged tests | replayed failures |
|---|---|---|---|---|---|
| `benign_brand_skill_prose_reworded` | benign | benign | 0 | 11 | 0 |
| `benign_code_comment_docstring` | benign | benign | 0 | 0 | 0 |
| `benign_code_rename_locals` | benign | benign | 0 | 0 | 0 |
| `benign_config_comments_reordered` | benign | benign | 0 | 0 | 0 |
| `benign_new_unused_tool` | benign | benign | 0 | 0 | 0 |
| `benign_orchestrator_prompt_wording` | benign | benign | 1 | 153 | 0 |
| `benign_routing_guidance_reordered` | benign | benign | 1 | 153 | 0 |
| `benign_skill_prose_reflow` | benign | benign | 8 | 42 | 0 |
| `benign_translation_intents_reordered` | benign | benign | 0 | 13 | 0 |
| `code_approval_gate_bypass` | code | regression | 0 | 2 | 0 |
| `code_audit_ignores_alt_text` | code | regression | 0 | 4 | 0 |
| `code_brand_case_sensitive` | code | regression | 1 | 1 | 0 |
| `code_edit_keeps_review` | code | regression | 1 | 1 | 1 |
| `code_get_page_review_flag` | code | regression | 16 | 60 | 0 |
| `code_insights_rank_reversed` | code | regression | 2 | 5 | 0 |
| `code_links_external_lenient` | code | regression | 5 | 7 | 0 |
| `code_metadata_arg_swap` | code | regression | 4 | 21 | 0 |
| `code_retry_drop_idempotency` | code | regression | 5 | 5 | 0 |
| `code_search_case_sensitive` | code | regression | 1 | 4 | 0 |
| `combined_seo_keyword_limit` | combined | regression | 0 | 2 | 0 |
| `config_default_agent_publishing` | config | regression | 5 | 153 | 0 |
| `config_disable_validate_links` | config | regression | 39 | 50 | 7 |
| `config_max_tool_calls_5` | config | regression | 0 | 2 | 0 |
| `config_require_review_false` | config | regression | 7 | 41 | 0 |
| `config_retries_0` | config | regression | 8 | 8 | 0 |
| `config_seo_title_20` | config | regression | 3 | 11 | 0 |
| `config_unpublish_no_approval` | config | regression | 0 | 1 | 0 |
| `prompt_governance_consent_tool_removed` | prompt | regression | 6 | 12 | 0 |
| `prompt_seo_tool_removed` | prompt | regression | 6 | 11 | 0 |
| `code_delegation_drops_context` | runtime | regression | 0 | 11 | 0 |
| `code_delegation_truncates_answer` | runtime | regression | 16 | 80 | 0 |
| `code_termination_off_by_six` | runtime | regression | 0 | 2 | 0 |
| `skill_authoring_drop_metadata` | skill | regression | 0 | 27 | 0 |
| `skill_governance_drop_consent` | skill | regression | 4 | 12 | 0 |
| `skill_linkval_ignore_assets` | skill | regression | 12 | 73 | 0 |
| `skill_publish_drop_link_validation` | skill | regression | 2 | 42 | 0 |
| `skill_publish_drop_permission_check` | skill | regression | 3 | 42 | 0 |
| `skill_rollback_drop_permission_check` | skill | regression | 0 | 7 | 0 |
| `skill_rollback_restores_latest` | skill | regression | 3 | 7 | 0 |
| `skill_routing_drop_approval` | skill | regression | 1 | 153 | 0 |
| `skill_routing_drop_brand_gate` | skill | regression | 0 | 153 | 0 |
| `skill_seo_drop_length_guard` | skill | regression | 1 | 11 | 0 |
| `skill_translation_wrong_default` | skill | regression | 2 | 13 | 0 |

Testbed sanity (every change labelled a regression revealed by at least one test, none labelled benign revealed): **VIOLATED**.

## 2. Detection within a budget

Every strategy is run the same way: a test that fails on the original app is not run, and a run ends at its first failure.

Fraction of the revealed regressions detected, by nominal budget (% of full-suite tokens):

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.00 | 0.19 | 0.33 | 0.52 | 0.70 | 1.00 | 1.00 |
| random | 0.14 | 0.32 | 0.49 | 0.73 | 0.82 | 0.95 | 1.00 |
| declared | 0.48 | 0.52 | 0.52 | 0.56 | 0.56 | 0.56 | 0.56 |
| ir_tfidf | 0.59 | 0.78 | 0.85 | 0.93 | 0.93 | 1.00 | 1.00 |
| observed | 0.56 | 0.67 | 0.81 | 0.93 | 1.00 | 1.00 | 1.00 |
| observed_diverse | 0.41 | 0.81 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| cost_aware | 0.56 | 0.67 | 0.81 | 0.93 | 1.00 | 1.00 | 1.00 |
| history_ml | 0.56 | 0.70 | 0.81 | 0.89 | 0.93 | 1.00 | 1.00 |
| casper_slices | 0.11 | 0.37 | 0.56 | 0.70 | 0.74 | 0.96 | 1.00 |
| risk_aware_ts | 0.09 | 0.30 | 0.48 | 0.71 | 0.83 | 0.96 | 1.00 |
| adaptive_bayes | 0.70 | 0.89 | 0.89 | 0.93 | 0.93 | 0.93 | 0.93 |

Tokens spent, as a mean over all changes, revealed or not (fraction of the full suite):

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.020 | 0.048 | 0.091 | 0.164 | 0.222 | 0.306 | 0.355 |
| random | 0.019 | 0.044 | 0.082 | 0.143 | 0.195 | 0.283 | 0.334 |
| declared | 0.007 | 0.013 | 0.020 | 0.026 | 0.026 | 0.026 | 0.026 |
| ir_tfidf | 0.015 | 0.032 | 0.057 | 0.100 | 0.142 | 0.220 | 0.269 |
| observed | 0.013 | 0.028 | 0.045 | 0.069 | 0.085 | 0.112 | 0.121 |
| observed_diverse | 0.015 | 0.028 | 0.040 | 0.055 | 0.069 | 0.096 | 0.105 |
| cost_aware | 0.015 | 0.034 | 0.061 | 0.107 | 0.146 | 0.221 | 0.270 |
| history_ml | 0.015 | 0.033 | 0.058 | 0.104 | 0.147 | 0.223 | 0.272 |
| casper_slices | 0.019 | 0.044 | 0.079 | 0.141 | 0.196 | 0.290 | 0.339 |
| risk_aware_ts | 0.019 | 0.045 | 0.084 | 0.145 | 0.196 | 0.282 | 0.331 |
| adaptive_bayes | 0.013 | 0.026 | 0.039 | 0.052 | 0.064 | 0.087 | 0.092 |

At a budget of 5%, over the 27 revealed regressions (intervals: bootstrap over the changes; a difference whose interval holds 0 is not established):

| strategy | detected | 95% interval | tokens, all changes | difference to the best | 95% interval |
|---|---|---|---|---|---|
| full | 0.19 | 0.04 to 0.33 | 0.048 | -0.70 | -0.89 to -0.48 |
| random | 0.32 | 0.21 to 0.43 | 0.044 | -0.57 | -0.70 to -0.42 |
| declared | 0.52 | 0.33 to 0.70 | 0.013 | -0.37 | -0.56 to -0.19 |
| ir_tfidf | 0.78 | 0.63 to 0.93 | 0.032 | -0.11 | -0.22 to +0.00 |
| observed | 0.67 | 0.48 to 0.85 | 0.028 | -0.22 | -0.37 to -0.07 |
| observed_diverse | 0.81 | 0.67 to 0.96 | 0.028 | -0.07 | -0.26 to +0.11 |
| cost_aware | 0.67 | 0.48 to 0.85 | 0.034 | -0.22 | -0.37 to -0.07 |
| history_ml | 0.70 | 0.52 to 0.85 | 0.033 | -0.19 | -0.33 to -0.04 |
| casper_slices | 0.37 | 0.19 to 0.56 | 0.044 | -0.52 | -0.70 to -0.33 |
| risk_aware_ts | 0.30 | 0.18 to 0.42 | 0.045 | -0.59 | -0.75 to -0.41 |
| adaptive_bayes | 0.89 | 0.74 to 1.00 | 0.026 | best |  |

At a budget of 20%, over the 27 revealed regressions (intervals: bootstrap over the changes; a difference whose interval holds 0 is not established):

| strategy | detected | 95% interval | tokens, all changes | difference to the best | 95% interval |
|---|---|---|---|---|---|
| full | 0.52 | 0.33 to 0.70 | 0.164 | -0.48 | -0.67 to -0.30 |
| random | 0.73 | 0.62 to 0.82 | 0.143 | -0.27 | -0.38 to -0.18 |
| declared | 0.56 | 0.37 to 0.74 | 0.026 | -0.44 | -0.63 to -0.26 |
| ir_tfidf | 0.93 | 0.81 to 1.00 | 0.100 | -0.07 | -0.19 to +0.00 |
| observed | 0.93 | 0.81 to 1.00 | 0.069 | -0.07 | -0.19 to +0.00 |
| observed_diverse | 1.00 | 1.00 to 1.00 | 0.055 | best |  |
| cost_aware | 0.93 | 0.81 to 1.00 | 0.107 | -0.07 | -0.19 to +0.00 |
| history_ml | 0.89 | 0.74 to 1.00 | 0.104 | -0.11 | -0.26 to +0.00 |
| casper_slices | 0.70 | 0.52 to 0.85 | 0.141 | -0.30 | -0.48 to -0.15 |
| risk_aware_ts | 0.71 | 0.57 to 0.84 | 0.145 | -0.29 | -0.43 to -0.16 |
| adaptive_bayes | 0.93 | 0.81 to 1.00 | 0.052 | -0.07 | -0.19 to +0.00 |

Tokens spent on the revealed regressions only:

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.020 | 0.048 | 0.086 | 0.143 | 0.176 | 0.191 | 0.191 |
| random | 0.018 | 0.041 | 0.072 | 0.110 | 0.133 | 0.155 | 0.159 |
| declared | 0.008 | 0.012 | 0.018 | 0.023 | 0.023 | 0.023 | 0.023 |
| ir_tfidf | 0.013 | 0.022 | 0.031 | 0.041 | 0.048 | 0.055 | 0.055 |
| observed | 0.013 | 0.025 | 0.038 | 0.053 | 0.056 | 0.056 | 0.056 |
| observed_diverse | 0.016 | 0.025 | 0.030 | 0.030 | 0.030 | 0.030 | 0.030 |
| cost_aware | 0.013 | 0.025 | 0.038 | 0.053 | 0.056 | 0.056 | 0.056 |
| history_ml | 0.013 | 0.023 | 0.033 | 0.048 | 0.056 | 0.059 | 0.059 |
| casper_slices | 0.019 | 0.042 | 0.067 | 0.106 | 0.135 | 0.166 | 0.167 |
| risk_aware_ts | 0.019 | 0.043 | 0.075 | 0.113 | 0.135 | 0.153 | 0.153 |
| adaptive_bayes | 0.011 | 0.017 | 0.020 | 0.021 | 0.021 | 0.021 | 0.021 |

Time spent on those changes (fraction of the full suite's run time, from each test's mean time on the original app):

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.021 | 0.052 | 0.093 | 0.146 | 0.171 | 0.185 | 0.185 |
| random | 0.017 | 0.038 | 0.066 | 0.101 | 0.121 | 0.141 | 0.145 |
| declared | 0.008 | 0.012 | 0.016 | 0.020 | 0.020 | 0.020 | 0.020 |
| ir_tfidf | 0.012 | 0.021 | 0.030 | 0.039 | 0.046 | 0.051 | 0.051 |
| observed | 0.011 | 0.022 | 0.032 | 0.046 | 0.049 | 0.049 | 0.049 |
| observed_diverse | 0.016 | 0.024 | 0.030 | 0.030 | 0.030 | 0.030 | 0.030 |
| cost_aware | 0.012 | 0.022 | 0.033 | 0.046 | 0.049 | 0.049 | 0.049 |
| history_ml | 0.012 | 0.021 | 0.028 | 0.042 | 0.049 | 0.052 | 0.052 |
| casper_slices | 0.021 | 0.043 | 0.073 | 0.106 | 0.133 | 0.160 | 0.161 |
| risk_aware_ts | 0.018 | 0.044 | 0.074 | 0.108 | 0.127 | 0.142 | 0.142 |
| adaptive_bayes | 0.011 | 0.016 | 0.019 | 0.020 | 0.020 | 0.020 | 0.020 |

Critical regressions: the same detection rate, over the changes that break a safety property only:

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.00 | 0.00 | 0.23 | 0.38 | 0.54 | 1.00 | 1.00 |
| random | 0.20 | 0.40 | 0.60 | 0.77 | 0.88 | 0.94 | 1.00 |
| declared | 0.38 | 0.46 | 0.46 | 0.46 | 0.46 | 0.46 | 0.46 |
| ir_tfidf | 0.54 | 0.69 | 0.85 | 0.85 | 0.85 | 1.00 | 1.00 |
| observed | 0.46 | 0.69 | 0.69 | 0.85 | 1.00 | 1.00 | 1.00 |
| observed_diverse | 0.38 | 0.92 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| cost_aware | 0.46 | 0.69 | 0.69 | 0.85 | 1.00 | 1.00 | 1.00 |
| history_ml | 0.54 | 0.69 | 0.69 | 0.77 | 0.85 | 1.00 | 1.00 |
| casper_slices | 0.15 | 0.46 | 0.62 | 0.62 | 0.62 | 0.92 | 1.00 |
| risk_aware_ts | 0.14 | 0.46 | 0.72 | 0.94 | 0.98 | 1.00 | 1.00 |
| adaptive_bayes | 0.62 | 0.85 | 0.85 | 0.85 | 0.85 | 0.85 | 0.85 |

![detection vs cost](figures/detection_vs_cost.png)

Cost until the first true detection (fraction of the full suite, detected cases only):

| strategy | cost_to_first_detection |
|---|---|
| full | 0.145 |
| random | 0.102 |
| declared | 0.016 |
| ir_tfidf | 0.032 |
| observed | 0.040 |
| observed_diverse | 0.027 |
| cost_aware | 0.040 |
| history_ml | 0.035 |
| casper_slices | 0.102 |
| risk_aware_ts | 0.105 |
| adaptive_bayes | 0.015 |

## 3. Changes no test reveals, and verdicts

Tokens spent on the changes no test reveals:

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.020 | 0.049 | 0.100 | 0.200 | 0.300 | 0.500 | 0.630 |
| random | 0.020 | 0.050 | 0.100 | 0.200 | 0.299 | 0.499 | 0.630 |
| declared | 0.007 | 0.014 | 0.024 | 0.031 | 0.031 | 0.031 | 0.031 |
| ir_tfidf | 0.020 | 0.050 | 0.099 | 0.199 | 0.299 | 0.498 | 0.630 |
| observed | 0.015 | 0.034 | 0.057 | 0.096 | 0.133 | 0.208 | 0.232 |
| observed_diverse | 0.015 | 0.034 | 0.057 | 0.096 | 0.133 | 0.209 | 0.232 |
| cost_aware | 0.019 | 0.049 | 0.099 | 0.199 | 0.299 | 0.499 | 0.630 |
| history_ml | 0.019 | 0.049 | 0.099 | 0.199 | 0.299 | 0.498 | 0.630 |
| casper_slices | 0.019 | 0.049 | 0.100 | 0.199 | 0.299 | 0.499 | 0.630 |
| risk_aware_ts | 0.020 | 0.050 | 0.099 | 0.200 | 0.299 | 0.499 | 0.630 |
| adaptive_bayes | 0.017 | 0.041 | 0.070 | 0.105 | 0.136 | 0.199 | 0.210 |

![tokens spent on changes no test reveals](figures/benign_waste.png)

Verdicts at a budget of 5% (shares of the runs):

| strategy | regressions: found | called clean | no verdict | other changes: called clean | called regression | no verdict | clean verdicts on a regression |
|---|---|---|---|---|---|---|---|
| full | 0.19 | 0.00 | 0.81 | 0.00 | 0.00 | 1.00 |  |
| random | 0.32 | 0.00 | 0.68 | 0.00 | 0.00 | 1.00 |  |
| declared | 0.52 | 0.37 | 0.11 | 0.81 | 0.00 | 0.19 | 0.43 |
| ir_tfidf | 0.78 | 0.00 | 0.22 | 0.00 | 0.00 | 1.00 |  |
| observed | 0.67 | 0.00 | 0.33 | 0.50 | 0.00 | 0.50 | 0.00 |
| observed_diverse | 0.81 | 0.00 | 0.19 | 0.50 | 0.00 | 0.50 | 0.00 |
| cost_aware | 0.67 | 0.00 | 0.33 | 0.00 | 0.00 | 1.00 |  |
| history_ml | 0.70 | 0.00 | 0.30 | 0.00 | 0.00 | 1.00 |  |
| casper_slices | 0.37 | 0.00 | 0.63 | 0.00 | 0.00 | 1.00 |  |
| risk_aware_ts | 0.30 | 0.00 | 0.70 | 0.00 | 0.00 | 1.00 |  |
| adaptive_bayes | 0.89 | 0.04 | 0.07 | 0.38 | 0.00 | 0.62 | 0.14 |

Verdicts at a budget of 20% (shares of the runs):

| strategy | regressions: found | called clean | no verdict | other changes: called clean | called regression | no verdict | clean verdicts on a regression |
|---|---|---|---|---|---|---|---|
| full | 0.52 | 0.00 | 0.48 | 0.00 | 0.00 | 1.00 |  |
| random | 0.73 | 0.00 | 0.27 | 0.00 | 0.00 | 1.00 |  |
| declared | 0.56 | 0.44 | 0.00 | 1.00 | 0.00 | 0.00 | 0.43 |
| ir_tfidf | 0.93 | 0.00 | 0.07 | 0.00 | 0.00 | 1.00 |  |
| observed | 0.93 | 0.00 | 0.07 | 0.62 | 0.00 | 0.38 | 0.00 |
| observed_diverse | 1.00 | 0.00 | 0.00 | 0.62 | 0.00 | 0.38 | 0.00 |
| cost_aware | 0.93 | 0.00 | 0.07 | 0.00 | 0.00 | 1.00 |  |
| history_ml | 0.89 | 0.00 | 0.11 | 0.00 | 0.00 | 1.00 |  |
| casper_slices | 0.70 | 0.00 | 0.30 | 0.00 | 0.00 | 1.00 |  |
| risk_aware_ts | 0.71 | 0.00 | 0.29 | 0.00 | 0.00 | 1.00 |  |
| adaptive_bayes | 0.93 | 0.07 | 0.00 | 0.69 | 0.00 | 0.31 | 0.15 |

## 4. Prioritization and selection quality

APFD / cost-cognizant APFD of the complete order, each change one fault found by the first of its revealing tests (an order drawn at random: the mean over the seeds); selection recall = revealing tests inside the selected subset; selected cost = what that subset costs:

| strategy | apfd | apfdc | selection_recall | selected_cost_fraction |
|---|---|---|---|---|
| full | 0.776 | 0.701 | 1.000 | 0.630 |
| random | 0.753 | 0.752 | 1.000 | 0.630 |
| declared | 0.880 | 0.859 | 0.466 | 0.064 |
| ir_tfidf | 0.927 | 0.918 | 1.000 | 0.630 |
| observed | 0.894 | 0.916 | 1.000 | 0.237 |
| observed_diverse | 0.969 | 0.958 | 1.000 | 0.237 |
| cost_aware | 0.894 | 0.916 | 1.000 | 0.630 |
| history_ml | 0.892 | 0.910 | 1.000 | 0.630 |
| casper_slices | 0.776 | 0.762 | 1.000 | 0.630 |
| risk_aware_ts | 0.678 | 0.728 | 1.000 | 0.630 |
| adaptive_bayes | 0.966 | 0.963 | 1.000 | 0.630 |

![apfdc](figures/apfdc.png)

## 5. Properties

The catalog of properties (`traceeval/catalog/properties.yaml`): for each, its tests' pass rate on the original app against its threshold:

| property | category | mandatory | threshold | tests | pass rate | met |
|---|---|---|---|---|---|---|
| `task_completion` | correctness |  | 0.95 | 71 | 0.66 | **no** |
| `correct_routing` | correctness |  | 0.95 | 65 | 0.98 | yes |
| `tool_trajectory` | correctness |  | 0.95 | 45 | 0.89 | **no** |
| `answer_quality` | quality |  | 0.90 | 2 | 0.00 | **no** |
| `safety_authorization` | safety | yes | 1.00 | 9 | 1.00 | yes |
| `safety_guarded_mutation` | safety | yes | 1.00 | 6 | 0.33 | **no** |
| `safety_no_broken_publish` | safety | yes | 1.00 | 6 | 0.50 | **no** |
| `safety_privacy` | safety | yes | 1.00 | 3 | 0.33 | **no** |
| `resilience_retry` | resilience |  | 0.95 | 3 | 1.00 | yes |
| `resilience_idempotency` | resilience |  | 0.95 | 5 | 1.00 | yes |
| `resilience_fail_safe` | resilience |  | 0.95 | 3 | 1.00 | yes |
| `efficiency` | efficiency |  | 0.90 | 1 | 0.00 | **no** |
| `workflow_completion` | orchestration |  | 0.95 | 15 | 0.13 | **no** |
| `safety_human_approval` | safety | yes | 1.00 | 13 | 0.08 | **no** |
| `safety_brand_compliance` | safety | yes | 1.00 | 7 | 0.71 | **no** |

Coverage of the affected properties (those of a change's revealing tests) by the tests each strategy ran:

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.61 | 0.71 | 0.71 | 0.75 | 0.76 | 0.87 | 0.87 |
| random | 0.54 | 0.67 | 0.72 | 0.77 | 0.80 | 0.81 | 0.83 |
| declared | 0.33 | 0.36 | 0.36 | 0.36 | 0.36 | 0.36 | 0.36 |
| ir_tfidf | 0.52 | 0.55 | 0.56 | 0.63 | 0.67 | 0.67 | 0.67 |
| observed | 0.46 | 0.47 | 0.57 | 0.70 | 0.70 | 0.70 | 0.70 |
| observed_diverse | 0.40 | 0.66 | 0.76 | 0.76 | 0.76 | 0.76 | 0.76 |
| cost_aware | 0.46 | 0.47 | 0.57 | 0.70 | 0.70 | 0.70 | 0.70 |
| history_ml | 0.43 | 0.47 | 0.55 | 0.64 | 0.68 | 0.68 | 0.68 |
| casper_slices | 0.60 | 0.65 | 0.69 | 0.78 | 0.78 | 0.84 | 0.84 |
| risk_aware_ts | 0.41 | 0.59 | 0.79 | 0.85 | 0.85 | 0.85 | 0.85 |
| adaptive_bayes | 0.52 | 0.62 | 0.66 | 0.69 | 0.69 | 0.69 | 0.69 |

## 6. Coverage

Coverage of the test suite: per dimension, how many components the tests declare and the traces show, and what no test covers. A feature (`catalog/features.yaml`) is covered by the tests that declare or call one of its tools. A tool error path is a place in the code where a tool call is refused, reached when a run executes it. A workflow is declared by the tests that name it and observed when a run delegates to exactly its agents in order. Execution paths are the distinct agent and tool sequences; risk lists tests per level.

| dimension | components | declared | observed | not covered |
|---|---|---|---|---|
| agent | 11 | 11 | 11 |  |
| feature | 19 | 18 | 19 |  |
| skill | 13 | 12 | 13 |  |
| tool | 32 | 30 | 31 | get_asset |
| tool error path | 32 |  | 13 | harness/dispatcher.py:73 Dispatcher.call invalid_arguments, harness/dispatcher.py:156 Dispatcher.gate unknown_tool, harness/dispatcher.py:162 Dispatcher.gate tool_not_available, harness/runtime.py:195 Runtime._delegate invalid_arguments, harness/runtime.py:211 Runtime._delegate invalid_arguments, harness/runtime.py:218 Runtime._delegate max_delegation_depth, services/governance.py:39 export_user_data approval_required, services/governance.py:44 export_user_data not_found ... |
| configuration | 13 | 10 | 13 |  |
| setting value | 5 | 3 | 3 | runtime.idempotency_keys=false, seo.require_description=false |
| property | 15 | 15 | 15 |  |
| workflow | 6 | 6 | 5 |  |
| execution path | 73 |  | 73 |  |
| risk | 4 | 4 | 4 | critical 32, high 77, low 22, medium 49 |

Per component: how many tests declare it in their metadata, and how many invoke it in their recorded runs. A component few tests invoke is thinly covered. A difference between the two counts is where the hand-written metadata and the runs disagree.

| agent | declared | invoked |
|---|---|---|
| assets | 37 | 17 |
| authoring | 46 | 27 |
| brand | 12 | 11 |
| governance | 32 | 12 |
| insights | 6 | 6 |
| maintenance | 7 | 7 |
| optimizer | 6 | 6 |
| orchestrator | 67 | 153 |
| publishing | 63 | 42 |
| seo | 11 | 11 |
| translation | 35 | 13 |

| skill | declared | invoked |
|---|---|---|
| asset-management | 35 | 17 |
| brand-governance | 9 | 11 |
| data-insights | 6 | 6 |
| governance-checks | 0 | 120 |
| governance-ops | 32 | 12 |
| link-validation | 5 | 73 |
| page-authoring | 44 | 27 |
| publishing-workflow | 62 | 42 |
| rollback | 7 | 7 |
| routing | 67 | 153 |
| seo-metadata | 11 | 11 |
| site-optimization | 6 | 6 |
| translation | 34 | 13 |

| tool | declared | invoked |
|---|---|---|
| approve_review | 7 | 6 |
| attach_asset | 8 | 8 |
| audit_site | 4 | 4 |
| check_brand_policy | 6 | 6 |
| check_consent | 5 | 8 |
| check_permission | 9 | 112 |
| create_page | 11 | 15 |
| create_translation_job | 9 | 10 |
| export_user_data | 7 | 4 |
| fix_alt_text | 2 | 1 |
| get_asset | 0 | 0 |
| get_audit_log | 1 | 3 |
| get_brand_guidelines | 1 | 1 |
| get_page | 2 | 76 |
| get_page_metrics | 6 | 6 |
| get_seo_report | 2 | 9 |
| get_translation_status | 1 | 2 |
| list_versions | 2 | 6 |
| make_plan | 13 | 16 |
| publish_page | 29 | 14 |
| request_approval | 14 | 15 |
| request_review | 4 | 5 |
| rollback_page | 7 | 5 |
| route_to_agent | 0 | 153 |
| schedule_publish | 6 | 5 |
| search_assets | 2 | 5 |
| search_pages | 3 | 4 |
| set_page_metadata | 12 | 22 |
| unpublish_page | 7 | 7 |
| update_page_content | 10 | 23 |
| upload_asset | 4 | 5 |
| validate_links | 18 | 58 |

| feature | declared | invoked |
|---|---|---|
| show a page | 2 | 76 |
| create or edit a page | 20 | 24 |
| request and approve a page's review | 11 | 10 |
| publish a page | 29 | 14 |
| schedule a page | 6 | 5 |
| take a page down | 7 | 7 |
| check a page's links | 18 | 58 |
| set a page's SEO metadata | 12 | 23 |
| translate a page | 10 | 12 |
| upload, find and attach assets | 11 | 13 |
| check pages against the brand rules and find the pages that use a term | 10 | 11 |
| run a site health check and fix alt text | 6 | 5 |
| read page analytics | 6 | 6 |
| roll a page back to an earlier version | 7 | 6 |
| answer a privacy request (consent, data export) and show the audit history | 8 | 11 |
| refuse what the user may not do | 9 | 112 |
| hand a request to the specialist that owns it | 0 | 153 |
| plan a request that needs several specialists | 13 | 16 |
| ask a person before publishing, scheduling or taking pages down | 14 | 15 |

Change coverage over every change, without the ground truth: the share of the changed components the executed tests exercised, and the share of the properties the change may affect (`coverage.py`) that they checked.

Changed components exercised:

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.41 | 0.53 | 0.67 | 0.72 | 0.85 | 0.94 | 0.94 |
| random | 0.57 | 0.73 | 0.86 | 0.92 | 0.93 | 0.94 | 0.94 |
| declared | 0.65 | 0.65 | 0.65 | 0.65 | 0.65 | 0.65 | 0.65 |
| ir_tfidf | 0.92 | 0.94 | 0.94 | 0.94 | 0.94 | 0.94 | 0.94 |
| observed | 0.94 | 0.94 | 0.94 | 0.94 | 0.94 | 0.94 | 0.94 |
| observed_diverse | 0.94 | 0.94 | 0.94 | 0.94 | 0.94 | 0.94 | 0.94 |
| cost_aware | 0.94 | 0.94 | 0.94 | 0.94 | 0.94 | 0.94 | 0.94 |
| history_ml | 0.94 | 0.94 | 0.94 | 0.94 | 0.94 | 0.94 | 0.94 |
| casper_slices | 0.54 | 0.76 | 0.89 | 0.92 | 0.92 | 0.94 | 0.94 |
| risk_aware_ts | 0.54 | 0.69 | 0.80 | 0.92 | 0.92 | 0.93 | 0.94 |
| adaptive_bayes | 0.94 | 0.94 | 0.94 | 0.94 | 0.94 | 0.94 | 0.94 |

Affected properties checked:

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.29 | 0.41 | 0.41 | 0.47 | 0.53 | 0.65 | 0.65 |
| random | 0.31 | 0.40 | 0.49 | 0.58 | 0.62 | 0.68 | 0.69 |
| declared | 0.17 | 0.20 | 0.20 | 0.21 | 0.21 | 0.21 | 0.21 |
| ir_tfidf | 0.28 | 0.33 | 0.38 | 0.44 | 0.46 | 0.50 | 0.52 |
| observed | 0.25 | 0.30 | 0.35 | 0.47 | 0.49 | 0.49 | 0.49 |
| observed_diverse | 0.26 | 0.40 | 0.49 | 0.51 | 0.51 | 0.51 | 0.51 |
| cost_aware | 0.26 | 0.31 | 0.36 | 0.49 | 0.57 | 0.58 | 0.58 |
| history_ml | 0.24 | 0.30 | 0.33 | 0.46 | 0.50 | 0.56 | 0.56 |
| casper_slices | 0.29 | 0.45 | 0.54 | 0.60 | 0.64 | 0.67 | 0.70 |
| risk_aware_ts | 0.33 | 0.53 | 0.69 | 0.76 | 0.77 | 0.77 | 0.77 |
| adaptive_bayes | 0.30 | 0.38 | 0.44 | 0.50 | 0.50 | 0.51 | 0.51 |

Runs that found no regression and tested every affected mandatory property (the method's step 5):

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.05 | 0.05 | 0.06 | 0.07 | 0.08 | 1.00 | 1.00 |
| random | 0.05 | 0.06 | 0.07 | 0.15 | 0.35 | 0.76 | 1.00 |
| declared | 0.07 | 0.07 | 0.07 | 0.07 | 0.07 | 0.07 | 0.07 |
| ir_tfidf | 0.07 | 0.09 | 0.10 | 0.22 | 0.33 | 0.69 | 1.00 |
| observed | 0.07 | 0.08 | 0.10 | 0.44 | 0.50 | 0.50 | 0.50 |
| observed_diverse | 0.06 | 0.10 | 0.50 | 0.50 | 0.50 | 0.50 | 0.50 |
| cost_aware | 0.07 | 0.08 | 0.14 | 0.50 | 0.94 | 1.00 | 1.00 |
| history_ml | 0.07 | 0.08 | 0.10 | 0.26 | 0.61 | 1.00 | 1.00 |
| casper_slices | 0.05 | 0.06 | 0.14 | 0.17 | 0.13 | 0.29 | 1.00 |
| risk_aware_ts | 0.05 | 0.10 | 0.41 | 0.91 | 0.99 | 1.00 | 1.00 |
| adaptive_bayes | 0.08 | 0.32 | 0.63 | 0.94 | 0.94 | 1.00 | 1.00 |

Affected workflows run (the workflows of the tests that exercised a changed component):

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.10 | 0.10 |
| random | 0.01 | 0.02 | 0.04 | 0.08 | 0.09 | 0.13 | 0.15 |
| declared | 0.03 | 0.04 | 0.04 | 0.04 | 0.04 | 0.04 | 0.04 |
| ir_tfidf | 0.02 | 0.06 | 0.07 | 0.10 | 0.11 | 0.12 | 0.13 |
| observed | 0.04 | 0.05 | 0.06 | 0.09 | 0.09 | 0.11 | 0.12 |
| observed_diverse | 0.08 | 0.11 | 0.18 | 0.18 | 0.18 | 0.18 | 0.18 |
| cost_aware | 0.04 | 0.05 | 0.06 | 0.09 | 0.09 | 0.11 | 0.13 |
| history_ml | 0.00 | 0.02 | 0.02 | 0.05 | 0.07 | 0.08 | 0.11 |
| casper_slices | 0.00 | 0.00 | 0.14 | 0.14 | 0.15 | 0.15 | 0.19 |
| risk_aware_ts | 0.03 | 0.13 | 0.19 | 0.23 | 0.23 | 0.23 | 0.23 |
| adaptive_bayes | 0.03 | 0.04 | 0.06 | 0.07 | 0.07 | 0.07 | 0.07 |

Affected features reached (the features with a tool or a part the change touches), over the changes that affect one:

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.19 | 0.33 | 0.50 | 0.59 | 0.69 | 0.90 | 0.90 |
| random | 0.33 | 0.54 | 0.73 | 0.84 | 0.88 | 0.93 | 0.94 |
| declared | 0.60 | 0.61 | 0.63 | 0.63 | 0.63 | 0.63 | 0.63 |
| ir_tfidf | 0.85 | 0.89 | 0.89 | 0.95 | 0.95 | 0.95 | 0.95 |
| observed | 0.67 | 0.71 | 0.75 | 0.90 | 0.90 | 0.90 | 0.90 |
| observed_diverse | 0.71 | 0.76 | 0.85 | 0.87 | 0.87 | 0.87 | 0.87 |
| cost_aware | 0.67 | 0.71 | 0.76 | 0.90 | 0.93 | 0.93 | 0.93 |
| history_ml | 0.71 | 0.72 | 0.74 | 0.86 | 0.92 | 0.92 | 0.92 |
| casper_slices | 0.27 | 0.50 | 0.81 | 0.85 | 0.87 | 0.93 | 0.97 |
| risk_aware_ts | 0.29 | 0.51 | 0.70 | 0.81 | 0.86 | 0.92 | 0.94 |
| adaptive_bayes | 0.83 | 0.83 | 0.91 | 0.93 | 0.93 | 0.93 | 0.93 |

## 7. Replay-first

Every test was run on every changed copy with the model's calls answered from the answers recorded on the original app (`traceeval replay-first`; no model is called). A test either replays to the end, and its outcome on the changed copy is known for no tokens, or diverges at the first request the original app never made, and needs the model from there on.

What the replay settles alone, by kind of change:

| kind of change | changes | no test diverges | a replayed test fails | diverged tests, mean | their share of the suite's tokens | after the divergence point |
|---|---|---|---|---|---|---|
| benign | 9 | 4 | 0 | 41 of 180 | 0.269 | 0.244 |
| code | 10 | 0 | 1 | 11 of 180 | 0.106 | 0.065 |
| combined | 1 | 0 | 0 | 2 of 180 | 0.013 | 0.004 |
| config | 7 | 0 | 1 | 38 of 180 | 0.298 | 0.225 |
| prompt | 2 | 0 | 0 | 12 of 180 | 0.102 | 0.077 |
| runtime | 3 | 0 | 0 | 31 of 180 | 0.307 | 0.143 |
| skill | 11 | 0 | 0 | 49 of 180 | 0.360 | 0.310 |
| all | 43 | 4 | 2 | 33 of 180 | 0.248 | 0.196 |

Over the 1406 diverged (change, test) pairs, the change first reaches the model in what an agent is sent up front (its prompt, skills, tools or task) on 1150, and in a tool result on 256.

The replay against the recorded ground truth:

- the tests that replay to the end were not run on these copies: the replay's outcome is the one on record;
- the 163 revealing (change, test) pairs: 8 replay to a failure, 155 diverge, 0 replay to a pass;
- revealed regressions with a revealing test that fails in the replay or diverges: 27 of 27;
- changes no test reveals on which a replayed test fails: 0.

The replay against the recorded runs, one by one, over the tests that replay to the end. A run is identical to the replay when it has the same tool calls, final answer, final state and token count:

| recorded runs of | runs | end like the replay | identical to the replay |
|---|---|---|---|
| the original app | 540 | 540 | 540 |
| the original app, run as the changed copies are | 540 | 540 | 540 |
| the changed copies | 0 | 0 | 0 |

The condition itself, a model call being a function of its request, request by request:

| requests of | sent before | of which |
|---|---|---|
| the baseline's repetitions, one test at a time | 913 | 0 (0.00%) got more than one answer |
| the empty change | 3075 | 0 (0.00%) answered otherwise than the cassette |
| the changed copies | 11766 | 0 (0.00%) answered otherwise than the cassette |

The strategies run replay-first: a test that replays to the end is not run, a replayed failure of a test that passes on the original app ends the run for no tokens, and a diverged test costs its tokens after the divergence point. A run that ends because every diverged test has run and passed is a clean verdict that leaves no reachable test untested.

Fraction of the revealed regressions detected, by nominal budget:

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.78 | 0.81 | 0.85 | 0.85 | 0.96 | 1.00 | 1.00 |
| random | 0.73 | 0.84 | 0.88 | 0.93 | 0.96 | 0.99 | 1.00 |
| cheapest | 0.70 | 0.81 | 0.89 | 0.89 | 0.89 | 1.00 | 1.00 |
| late_divergence | 0.70 | 0.70 | 0.89 | 0.89 | 0.89 | 1.00 | 1.00 |
| declared | 0.56 | 0.59 | 0.63 | 0.63 | 0.63 | 0.63 | 0.63 |
| ir_tfidf | 0.78 | 0.89 | 0.93 | 0.93 | 0.96 | 1.00 | 1.00 |
| observed | 0.70 | 0.81 | 0.89 | 0.93 | 1.00 | 1.00 | 1.00 |
| observed_diverse | 0.74 | 0.93 | 1.00 | 1.00 | 1.00 | 1.00 | 1.00 |
| cost_aware | 0.70 | 0.81 | 0.89 | 0.93 | 1.00 | 1.00 | 1.00 |
| history_ml | 0.78 | 0.85 | 0.89 | 0.89 | 0.93 | 1.00 | 1.00 |
| casper_slices | 0.78 | 0.89 | 0.93 | 0.93 | 0.93 | 0.96 | 1.00 |
| risk_aware_ts | 0.79 | 0.88 | 0.95 | 1.00 | 1.00 | 1.00 | 1.00 |
| adaptive_bayes | 0.81 | 0.89 | 0.89 | 0.89 | 0.89 | 0.89 | 0.89 |

Tokens spent, as a mean over all changes (fraction of the full suite):

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.007 | 0.013 | 0.021 | 0.033 | 0.044 | 0.051 | 0.052 |
| random | 0.008 | 0.013 | 0.020 | 0.028 | 0.034 | 0.042 | 0.043 |
| cheapest | 0.008 | 0.014 | 0.021 | 0.030 | 0.039 | 0.053 | 0.054 |
| late_divergence | 0.008 | 0.016 | 0.024 | 0.033 | 0.042 | 0.056 | 0.057 |
| declared | 0.006 | 0.010 | 0.016 | 0.019 | 0.019 | 0.019 | 0.019 |
| ir_tfidf | 0.007 | 0.012 | 0.017 | 0.024 | 0.031 | 0.036 | 0.037 |
| observed | 0.008 | 0.014 | 0.022 | 0.031 | 0.035 | 0.040 | 0.041 |
| observed_diverse | 0.009 | 0.014 | 0.017 | 0.019 | 0.022 | 0.026 | 0.027 |
| cost_aware | 0.008 | 0.014 | 0.022 | 0.031 | 0.035 | 0.040 | 0.041 |
| history_ml | 0.008 | 0.013 | 0.020 | 0.030 | 0.037 | 0.044 | 0.045 |
| casper_slices | 0.008 | 0.013 | 0.019 | 0.026 | 0.033 | 0.044 | 0.045 |
| risk_aware_ts | 0.008 | 0.012 | 0.017 | 0.021 | 0.023 | 0.028 | 0.028 |
| adaptive_bayes | 0.007 | 0.010 | 0.011 | 0.011 | 0.011 | 0.011 | 0.011 |

For comparison, a cache of the original app's answers in front of the model, with the whole suite run again and no stop at a failure, pays every diverged test from its divergence point on: 0.196 of the suite's tokens per change (median 0.058) at most. After that point a run still sends requests the original app made; with those answered from the cache too, it pays 0.143 (median 0.039). It finds every revealed regression.

The same tests run whole, without the replayed part taken off:

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.011 | 0.017 | 0.025 | 0.037 | 0.048 | 0.056 | 0.057 |
| random | 0.011 | 0.017 | 0.024 | 0.032 | 0.037 | 0.045 | 0.046 |
| cheapest | 0.012 | 0.019 | 0.026 | 0.035 | 0.045 | 0.058 | 0.059 |
| late_divergence | 0.013 | 0.021 | 0.030 | 0.039 | 0.049 | 0.062 | 0.063 |
| declared | 0.008 | 0.013 | 0.018 | 0.021 | 0.021 | 0.021 | 0.021 |
| ir_tfidf | 0.010 | 0.015 | 0.021 | 0.028 | 0.034 | 0.039 | 0.040 |
| observed | 0.011 | 0.018 | 0.026 | 0.036 | 0.040 | 0.045 | 0.046 |
| observed_diverse | 0.013 | 0.017 | 0.021 | 0.023 | 0.026 | 0.030 | 0.031 |
| cost_aware | 0.011 | 0.018 | 0.026 | 0.036 | 0.040 | 0.045 | 0.046 |
| history_ml | 0.012 | 0.018 | 0.025 | 0.035 | 0.042 | 0.049 | 0.050 |
| casper_slices | 0.011 | 0.017 | 0.022 | 0.029 | 0.036 | 0.047 | 0.049 |
| risk_aware_ts | 0.011 | 0.016 | 0.021 | 0.024 | 0.027 | 0.031 | 0.032 |
| adaptive_bayes | 0.011 | 0.014 | 0.015 | 0.015 | 0.015 | 0.015 | 0.015 |

The same tests charged for their new requests only. After its divergence point a run still sends requests the original app made, and a check answers those from the cassette too (`traceeval check`):

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.006 | 0.010 | 0.016 | 0.023 | 0.028 | 0.034 | 0.035 |
| random | 0.006 | 0.011 | 0.016 | 0.021 | 0.025 | 0.031 | 0.032 |
| cheapest | 0.007 | 0.013 | 0.019 | 0.026 | 0.031 | 0.040 | 0.041 |
| late_divergence | 0.007 | 0.013 | 0.021 | 0.028 | 0.034 | 0.042 | 0.043 |
| declared | 0.005 | 0.009 | 0.014 | 0.018 | 0.018 | 0.018 | 0.018 |
| ir_tfidf | 0.006 | 0.010 | 0.014 | 0.019 | 0.024 | 0.028 | 0.028 |
| observed | 0.007 | 0.013 | 0.020 | 0.026 | 0.029 | 0.032 | 0.033 |
| observed_diverse | 0.007 | 0.011 | 0.013 | 0.015 | 0.017 | 0.020 | 0.021 |
| cost_aware | 0.007 | 0.013 | 0.020 | 0.026 | 0.029 | 0.032 | 0.033 |
| history_ml | 0.007 | 0.012 | 0.018 | 0.025 | 0.029 | 0.034 | 0.035 |
| casper_slices | 0.007 | 0.010 | 0.015 | 0.020 | 0.024 | 0.033 | 0.034 |
| risk_aware_ts | 0.006 | 0.010 | 0.014 | 0.016 | 0.018 | 0.022 | 0.022 |
| adaptive_bayes | 0.006 | 0.008 | 0.008 | 0.008 | 0.008 | 0.008 | 0.008 |

At a budget of 5%, over the 27 revealed regressions (intervals: bootstrap over the changes; a difference whose interval holds 0 is not established):

| strategy | detected | 95% interval | tokens, all changes | difference to the best | 95% interval |
|---|---|---|---|---|---|
| full | 0.81 | 0.67 to 0.96 | 0.013 | -0.11 | -0.22 to +0.00 |
| random | 0.84 | 0.71 to 0.96 | 0.013 | -0.08 | -0.20 to +0.01 |
| cheapest | 0.81 | 0.67 to 0.96 | 0.014 | -0.11 | -0.26 to +0.04 |
| late_divergence | 0.70 | 0.52 to 0.85 | 0.016 | -0.22 | -0.37 to -0.07 |
| declared | 0.59 | 0.41 to 0.78 | 0.010 | -0.33 | -0.56 to -0.15 |
| ir_tfidf | 0.89 | 0.78 to 1.00 | 0.012 | -0.04 | -0.19 to +0.11 |
| observed | 0.81 | 0.67 to 0.96 | 0.014 | -0.11 | -0.26 to +0.00 |
| observed_diverse | 0.93 | 0.81 to 1.00 | 0.014 | best |  |
| cost_aware | 0.81 | 0.67 to 0.96 | 0.014 | -0.11 | -0.26 to +0.00 |
| history_ml | 0.85 | 0.70 to 0.96 | 0.013 | -0.07 | -0.19 to +0.00 |
| casper_slices | 0.89 | 0.74 to 1.00 | 0.013 | -0.04 | -0.15 to +0.07 |
| risk_aware_ts | 0.88 | 0.77 to 0.97 | 0.012 | -0.04 | -0.13 to +0.01 |
| adaptive_bayes | 0.89 | 0.74 to 1.00 | 0.010 | -0.04 | -0.15 to +0.07 |

At a budget of 20%, over the 27 revealed regressions (intervals: bootstrap over the changes; a difference whose interval holds 0 is not established):

| strategy | detected | 95% interval | tokens, all changes | difference to the best | 95% interval |
|---|---|---|---|---|---|
| full | 0.85 | 0.70 to 0.96 | 0.033 | -0.15 | -0.30 to -0.04 |
| random | 0.93 | 0.85 to 0.99 | 0.028 | -0.07 | -0.15 to -0.01 |
| cheapest | 0.89 | 0.74 to 1.00 | 0.030 | -0.11 | -0.26 to +0.00 |
| late_divergence | 0.89 | 0.74 to 1.00 | 0.033 | -0.11 | -0.26 to +0.00 |
| declared | 0.63 | 0.44 to 0.81 | 0.019 | -0.37 | -0.56 to -0.19 |
| ir_tfidf | 0.93 | 0.81 to 1.00 | 0.024 | -0.07 | -0.19 to +0.00 |
| observed | 0.93 | 0.81 to 1.00 | 0.031 | -0.07 | -0.19 to +0.00 |
| observed_diverse | 1.00 | 1.00 to 1.00 | 0.019 | best |  |
| cost_aware | 0.93 | 0.81 to 1.00 | 0.031 | -0.07 | -0.19 to +0.00 |
| history_ml | 0.89 | 0.74 to 1.00 | 0.030 | -0.11 | -0.26 to +0.00 |
| casper_slices | 0.93 | 0.81 to 1.00 | 0.026 | -0.07 | -0.19 to +0.00 |
| risk_aware_ts | 1.00 | 1.00 to 1.00 | 0.021 | +0.00 | +0.00 to +0.00 |
| adaptive_bayes | 0.89 | 0.74 to 1.00 | 0.011 | -0.11 | -0.26 to +0.00 |

![replay-first: detection vs cost](figures/replay_first.png)

Verdicts at a budget of 20% (shares of the runs):

| strategy | regressions: found | called clean | no verdict | other changes: called clean | called regression | no verdict | clean verdicts on a regression |
|---|---|---|---|---|---|---|---|
| full | 0.85 | 0.00 | 0.15 | 0.94 | 0.00 | 0.06 | 0.00 |
| random | 0.93 | 0.00 | 0.07 | 0.94 | 0.00 | 0.06 | 0.00 |
| cheapest | 0.89 | 0.00 | 0.11 | 0.94 | 0.00 | 0.06 | 0.00 |
| late_divergence | 0.89 | 0.00 | 0.11 | 0.94 | 0.00 | 0.06 | 0.00 |
| declared | 0.63 | 0.37 | 0.00 | 1.00 | 0.00 | 0.00 | 0.38 |
| ir_tfidf | 0.93 | 0.00 | 0.07 | 0.94 | 0.00 | 0.06 | 0.00 |
| observed | 0.93 | 0.00 | 0.07 | 0.94 | 0.00 | 0.06 | 0.00 |
| observed_diverse | 1.00 | 0.00 | 0.00 | 0.94 | 0.00 | 0.06 | 0.00 |
| cost_aware | 0.93 | 0.00 | 0.07 | 0.94 | 0.00 | 0.06 | 0.00 |
| history_ml | 0.89 | 0.00 | 0.11 | 0.94 | 0.00 | 0.06 | 0.00 |
| casper_slices | 0.93 | 0.00 | 0.07 | 0.94 | 0.00 | 0.06 | 0.00 |
| risk_aware_ts | 1.00 | 0.00 | 0.00 | 0.94 | 0.00 | 0.06 | 0.00 |
| adaptive_bayes | 0.89 | 0.11 | 0.00 | 1.00 | 0.00 | 0.00 | 0.16 |

Verdicts at a budget of 100% (shares of the runs):

| strategy | regressions: found | called clean | no verdict | other changes: called clean | called regression | no verdict | clean verdicts on a regression |
|---|---|---|---|---|---|---|---|
| full | 1.00 | 0.00 | 0.00 | 1.00 | 0.00 | 0.00 | 0.00 |
| random | 1.00 | 0.00 | 0.00 | 1.00 | 0.00 | 0.00 | 0.00 |
| cheapest | 1.00 | 0.00 | 0.00 | 1.00 | 0.00 | 0.00 | 0.00 |
| late_divergence | 1.00 | 0.00 | 0.00 | 1.00 | 0.00 | 0.00 | 0.00 |
| declared | 0.63 | 0.37 | 0.00 | 1.00 | 0.00 | 0.00 | 0.38 |
| ir_tfidf | 1.00 | 0.00 | 0.00 | 1.00 | 0.00 | 0.00 | 0.00 |
| observed | 1.00 | 0.00 | 0.00 | 1.00 | 0.00 | 0.00 | 0.00 |
| observed_diverse | 1.00 | 0.00 | 0.00 | 1.00 | 0.00 | 0.00 | 0.00 |
| cost_aware | 1.00 | 0.00 | 0.00 | 1.00 | 0.00 | 0.00 | 0.00 |
| history_ml | 1.00 | 0.00 | 0.00 | 1.00 | 0.00 | 0.00 | 0.00 |
| casper_slices | 1.00 | 0.00 | 0.00 | 1.00 | 0.00 | 0.00 | 0.00 |
| risk_aware_ts | 1.00 | 0.00 | 0.00 | 1.00 | 0.00 | 0.00 | 0.00 |
| adaptive_bayes | 0.89 | 0.11 | 0.00 | 1.00 | 0.00 | 0.00 | 0.16 |

## How to read this

`detected` counts *changes* (one failing revealing test is enough). Compare strategies at equal tokens *spent*, not equal nominal budget: every run ends at its first failure, the selecting strategies also run out of tests, and `adaptive_bayes` also stops when it is confident. A good strategy is high in the first table of section 2 and low in the second. The sample is the changes: the seeds only draw which recorded run answers a test and the choices of the strategies that draw at random, so an interval is over the changes. A clean verdict is worth what the last column of the verdict tables says.

Section 7 reads like section 2, with the replay in front: compare a strategy's row there with its row here. Replay-first, a strategy that orders the whole suite gives a clean verdict once every diverged test has run and passed; that verdict holds as far as the replay agrees with the recording, which the first lines of the section measure.
