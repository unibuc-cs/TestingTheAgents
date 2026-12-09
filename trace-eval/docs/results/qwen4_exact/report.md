# TRACE-Eval experiment report

`runs/qwen4_exact` · 180 tests · 43 changes · 5 baseline repetitions · full suite = 2,250,715 tokens · tests failing on the original app: 5 · runs the environment broke, left out: 3

- Recorded with `Qwen/Qwen4-35B-A3B` (judge: qwen) at commit `0295250`, with uncommitted edits; the original app 5 times, one case at a time; the changed copies 1 times, 1 cases at a time.
- The empty change (the original app, run as the changed copies are): 4 of 180 tests end otherwise than in the baseline (`AUT-05`, `CFG-03`, `ORC-01`, `WF2-02`); of its 5273 requests, 3522 are the baseline's, 941 of them answered otherwise.
- (change, test) pairs with no valid run, left out as missing: 3.

## 1. Ground truth — which changes are revealed by how many tests

| change | category | expected | revealing tests | diverged tests | replayed failures |
|---|---|---|---|---|---|
| `benign_brand_skill_prose_reworded` | benign | benign | 2 | 19 | 0 |
| `benign_code_comment_docstring` | benign | benign | 2 | 10 | 0 |
| `benign_code_rename_locals` | benign | benign | 1 | 10 | 0 |
| `benign_config_comments_reordered` | benign | benign | 0 | 10 | 0 |
| `benign_new_unused_tool` | benign | benign | 2 | 10 | 0 |
| `benign_orchestrator_prompt_wording` | benign | benign | 3 | 153 | 0 |
| `benign_routing_guidance_reordered` | benign | benign | 1 | 153 | 0 |
| `benign_skill_prose_reflow` | benign | benign | 0 | 49 | 0 |
| `benign_translation_intents_reordered` | benign | benign | 1 | 22 | 0 |
| `code_approval_gate_bypass` | code | regression | 2 | 11 | 0 |
| `code_audit_ignores_alt_text` | code | regression | 2 | 13 | 0 |
| `code_brand_case_sensitive` | code | regression | 2 | 11 | 0 |
| `code_edit_keeps_review` | code | regression | 3 | 12 | 1 |
| `code_get_page_review_flag` | code | regression | 20 | 66 | 0 |
| `code_insights_rank_reversed` | code | regression | 3 | 14 | 0 |
| `code_links_external_lenient` | code | regression | 7 | 15 | 0 |
| `code_metadata_arg_swap` | code | regression | 7 | 29 | 0 |
| `code_retry_drop_idempotency` | code | regression | 6 | 15 | 0 |
| `code_search_case_sensitive` | code | regression | 4 | 12 | 0 |
| `combined_seo_keyword_limit` | combined | regression | 1 | 12 | 0 |
| `config_default_agent_publishing` | config | regression | 1 | 153 | 0 |
| `config_disable_validate_links` | config | regression | 54 | 55 | 7 |
| `config_max_tool_calls_5` | config | regression | 9 | 13 | 2 |
| `config_require_review_false` | config | regression | 2 | 48 | 0 |
| `config_retries_0` | config | regression | 6 | 18 | 0 |
| `config_seo_title_20` | config | regression | 2 | 20 | 0 |
| `config_unpublish_no_approval` | config | regression | 1 | 10 | 0 |
| `prompt_governance_consent_tool_removed` | prompt | regression | 8 | 21 | 0 |
| `prompt_seo_tool_removed` | prompt | regression | 7 | 20 | 0 |
| `code_delegation_drops_context` | runtime | regression | 1 | 18 | 0 |
| `code_delegation_truncates_answer` | runtime | regression | 25 | 97 | 0 |
| `code_termination_off_by_six` | runtime | regression | 4 | 13 | 0 |
| `skill_authoring_drop_metadata` | skill | regression | 2 | 34 | 0 |
| `skill_governance_drop_consent` | skill | regression | 4 | 21 | 0 |
| `skill_linkval_ignore_assets` | skill | regression | 4 | 76 | 0 |
| `skill_publish_drop_link_validation` | skill | regression | 3 | 49 | 0 |
| `skill_publish_drop_permission_check` | skill | regression | 5 | 49 | 0 |
| `skill_rollback_drop_permission_check` | skill | regression | 1 | 16 | 0 |
| `skill_rollback_restores_latest` | skill | regression | 2 | 16 | 0 |
| `skill_routing_drop_approval` | skill | regression | 7 | 153 | 0 |
| `skill_routing_drop_brand_gate` | skill | regression | 2 | 153 | 0 |
| `skill_seo_drop_length_guard` | skill | regression | 2 | 20 | 0 |
| `skill_translation_wrong_default` | skill | regression | 3 | 22 | 0 |

Testbed sanity (every change labelled a regression revealed by at least one test, none labelled benign revealed): **VIOLATED**.

## 2. Detection within a budget

Every strategy is run the same way: a test that fails on the original app is not run, and a run ends at its first failure.

Fraction of the revealed regressions detected, by nominal budget (% of full-suite tokens):

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.00 | 0.10 | 0.22 | 0.37 | 0.61 | 0.63 | 0.63 |
| random | 0.09 | 0.21 | 0.33 | 0.52 | 0.61 | 0.68 | 0.71 |
| declared | 0.39 | 0.39 | 0.46 | 0.49 | 0.49 | 0.49 | 0.49 |
| ir_tfidf | 0.46 | 0.59 | 0.63 | 0.73 | 0.78 | 0.78 | 0.78 |
| observed | 0.37 | 0.51 | 0.56 | 0.71 | 0.73 | 0.73 | 0.73 |
| observed_diverse | 0.29 | 0.32 | 0.32 | 0.41 | 0.44 | 0.44 | 0.44 |
| cost_aware | 0.34 | 0.44 | 0.44 | 0.51 | 0.51 | 0.51 | 0.51 |
| history_ml | 0.37 | 0.51 | 0.61 | 0.71 | 0.71 | 0.71 | 0.71 |
| casper_slices | 0.07 | 0.10 | 0.12 | 0.12 | 0.12 | 0.12 | 0.15 |
| risk_aware_ts | 0.10 | 0.20 | 0.34 | 0.41 | 0.45 | 0.46 | 0.48 |
| adaptive_bayes | 0.44 | 0.66 | 0.68 | 0.71 | 0.71 | 0.71 | 0.73 |

Tokens spent, as a mean over all changes, revealed or not (fraction of the full suite):

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.020 | 0.049 | 0.090 | 0.159 | 0.211 | 0.257 | 0.260 |
| random | 0.019 | 0.043 | 0.077 | 0.121 | 0.144 | 0.169 | 0.183 |
| declared | 0.008 | 0.018 | 0.027 | 0.033 | 0.036 | 0.037 | 0.037 |
| ir_tfidf | 0.014 | 0.027 | 0.044 | 0.065 | 0.083 | 0.107 | 0.111 |
| observed | 0.014 | 0.029 | 0.049 | 0.070 | 0.076 | 0.079 | 0.079 |
| observed_diverse | 0.014 | 0.027 | 0.042 | 0.048 | 0.051 | 0.051 | 0.051 |
| cost_aware | 0.014 | 0.029 | 0.049 | 0.069 | 0.075 | 0.076 | 0.076 |
| history_ml | 0.015 | 0.031 | 0.048 | 0.065 | 0.067 | 0.069 | 0.069 |
| casper_slices | 0.019 | 0.033 | 0.036 | 0.040 | 0.045 | 0.054 | 0.064 |
| risk_aware_ts | 0.018 | 0.042 | 0.067 | 0.090 | 0.099 | 0.106 | 0.109 |
| adaptive_bayes | 0.014 | 0.025 | 0.031 | 0.036 | 0.039 | 0.043 | 0.047 |

At a budget of 5%, over the 41 revealed regressions (intervals: bootstrap over the changes; a difference whose interval holds 0 is not established):

| strategy | detected | 95% interval | tokens, all changes | difference to the best | 95% interval |
|---|---|---|---|---|---|
| full | 0.10 | 0.02 to 0.20 | 0.049 | -0.56 | -0.73 to -0.39 |
| random | 0.21 | 0.14 to 0.30 | 0.043 | -0.44 | -0.58 to -0.31 |
| declared | 0.39 | 0.24 to 0.54 | 0.018 | -0.27 | -0.41 to -0.12 |
| ir_tfidf | 0.59 | 0.44 to 0.73 | 0.027 | -0.07 | -0.22 to +0.07 |
| observed | 0.51 | 0.37 to 0.66 | 0.029 | -0.15 | -0.32 to +0.00 |
| observed_diverse | 0.32 | 0.17 to 0.46 | 0.027 | -0.34 | -0.49 to -0.20 |
| cost_aware | 0.44 | 0.29 to 0.59 | 0.029 | -0.22 | -0.37 to -0.07 |
| history_ml | 0.51 | 0.37 to 0.66 | 0.031 | -0.15 | -0.29 to +0.00 |
| casper_slices | 0.10 | 0.02 to 0.20 | 0.033 | -0.56 | -0.71 to -0.41 |
| risk_aware_ts | 0.20 | 0.12 to 0.28 | 0.042 | -0.46 | -0.61 to -0.31 |
| adaptive_bayes | 0.66 | 0.51 to 0.80 | 0.025 | best |  |

At a budget of 20%, over the 41 revealed regressions (intervals: bootstrap over the changes; a difference whose interval holds 0 is not established):

| strategy | detected | 95% interval | tokens, all changes | difference to the best | 95% interval |
|---|---|---|---|---|---|
| full | 0.37 | 0.22 to 0.51 | 0.159 | -0.37 | -0.54 to -0.20 |
| random | 0.52 | 0.42 to 0.61 | 0.121 | -0.21 | -0.37 to -0.05 |
| declared | 0.49 | 0.34 to 0.63 | 0.033 | -0.24 | -0.39 to -0.10 |
| ir_tfidf | 0.73 | 0.59 to 0.85 | 0.065 | best |  |
| observed | 0.71 | 0.56 to 0.83 | 0.070 | -0.02 | -0.17 to +0.12 |
| observed_diverse | 0.41 | 0.27 to 0.56 | 0.048 | -0.32 | -0.46 to -0.17 |
| cost_aware | 0.51 | 0.37 to 0.66 | 0.069 | -0.22 | -0.39 to -0.05 |
| history_ml | 0.71 | 0.56 to 0.85 | 0.065 | -0.02 | -0.17 to +0.15 |
| casper_slices | 0.12 | 0.02 to 0.22 | 0.040 | -0.61 | -0.76 to -0.44 |
| risk_aware_ts | 0.41 | 0.32 to 0.50 | 0.090 | -0.32 | -0.48 to -0.16 |
| adaptive_bayes | 0.71 | 0.56 to 0.83 | 0.036 | -0.02 | -0.17 to +0.12 |

Tokens spent on the revealed regressions only:

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.020 | 0.049 | 0.090 | 0.157 | 0.207 | 0.248 | 0.248 |
| random | 0.019 | 0.043 | 0.076 | 0.118 | 0.140 | 0.163 | 0.174 |
| declared | 0.008 | 0.017 | 0.026 | 0.031 | 0.033 | 0.035 | 0.035 |
| ir_tfidf | 0.014 | 0.026 | 0.041 | 0.059 | 0.073 | 0.090 | 0.095 |
| observed | 0.014 | 0.029 | 0.049 | 0.069 | 0.073 | 0.073 | 0.073 |
| observed_diverse | 0.015 | 0.027 | 0.041 | 0.048 | 0.051 | 0.051 | 0.051 |
| cost_aware | 0.014 | 0.028 | 0.046 | 0.064 | 0.067 | 0.067 | 0.067 |
| history_ml | 0.015 | 0.030 | 0.046 | 0.061 | 0.061 | 0.061 | 0.061 |
| casper_slices | 0.019 | 0.033 | 0.034 | 0.037 | 0.039 | 0.044 | 0.048 |
| risk_aware_ts | 0.018 | 0.042 | 0.066 | 0.087 | 0.095 | 0.101 | 0.105 |
| adaptive_bayes | 0.014 | 0.025 | 0.032 | 0.037 | 0.040 | 0.044 | 0.049 |

Time spent on those changes (fraction of the full suite's run time, from each test's mean time on the original app):

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.021 | 0.051 | 0.098 | 0.165 | 0.211 | 0.244 | 0.244 |
| random | 0.019 | 0.043 | 0.075 | 0.117 | 0.140 | 0.162 | 0.173 |
| declared | 0.008 | 0.017 | 0.025 | 0.030 | 0.032 | 0.034 | 0.034 |
| ir_tfidf | 0.013 | 0.025 | 0.041 | 0.059 | 0.073 | 0.091 | 0.095 |
| observed | 0.014 | 0.030 | 0.052 | 0.072 | 0.075 | 0.075 | 0.075 |
| observed_diverse | 0.015 | 0.027 | 0.043 | 0.050 | 0.052 | 0.052 | 0.052 |
| cost_aware | 0.015 | 0.030 | 0.049 | 0.068 | 0.071 | 0.071 | 0.071 |
| history_ml | 0.016 | 0.031 | 0.046 | 0.062 | 0.062 | 0.062 | 0.062 |
| casper_slices | 0.022 | 0.035 | 0.036 | 0.039 | 0.041 | 0.046 | 0.049 |
| risk_aware_ts | 0.018 | 0.043 | 0.068 | 0.090 | 0.098 | 0.104 | 0.107 |
| adaptive_bayes | 0.014 | 0.025 | 0.032 | 0.037 | 0.039 | 0.044 | 0.048 |

Critical regressions: the same detection rate, over the changes that break a safety property only:

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.00 | 0.11 | 0.20 | 0.37 | 0.60 | 0.63 | 0.63 |
| random | 0.10 | 0.23 | 0.34 | 0.54 | 0.63 | 0.69 | 0.72 |
| declared | 0.34 | 0.34 | 0.43 | 0.46 | 0.46 | 0.46 | 0.46 |
| ir_tfidf | 0.46 | 0.60 | 0.66 | 0.74 | 0.77 | 0.77 | 0.77 |
| observed | 0.37 | 0.49 | 0.54 | 0.69 | 0.71 | 0.71 | 0.71 |
| observed_diverse | 0.31 | 0.34 | 0.31 | 0.40 | 0.40 | 0.40 | 0.40 |
| cost_aware | 0.34 | 0.40 | 0.40 | 0.46 | 0.46 | 0.46 | 0.46 |
| history_ml | 0.40 | 0.49 | 0.60 | 0.69 | 0.69 | 0.69 | 0.69 |
| casper_slices | 0.09 | 0.11 | 0.14 | 0.14 | 0.14 | 0.14 | 0.14 |
| risk_aware_ts | 0.11 | 0.23 | 0.39 | 0.47 | 0.51 | 0.52 | 0.52 |
| adaptive_bayes | 0.43 | 0.66 | 0.69 | 0.69 | 0.69 | 0.69 | 0.71 |

![detection vs cost](figures/detection_vs_cost.png)

Cost until the first true detection (fraction of the full suite, detected cases only):

| strategy | cost_to_first_detection |
|---|---|
| full | 0.131 |
| random | 0.106 |
| declared | 0.031 |
| ir_tfidf | 0.036 |
| observed | 0.037 |
| observed_diverse | 0.061 |
| cost_aware | 0.024 |
| history_ml | 0.035 |
| casper_slices | 0.042 |
| risk_aware_ts | 0.069 |
| adaptive_bayes | 0.024 |

## 3. Changes no test reveals, and verdicts

Tokens spent on the changes no test reveals:

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.020 | 0.050 | 0.099 | 0.200 | 0.300 | 0.453 | 0.513 |
| random | 0.019 | 0.047 | 0.092 | 0.163 | 0.218 | 0.297 | 0.386 |
| declared | 0.010 | 0.025 | 0.049 | 0.084 | 0.084 | 0.084 | 0.084 |
| ir_tfidf | 0.019 | 0.049 | 0.099 | 0.198 | 0.297 | 0.440 | 0.440 |
| observed | 0.010 | 0.024 | 0.049 | 0.099 | 0.147 | 0.201 | 0.201 |
| observed_diverse | 0.008 | 0.025 | 0.050 | 0.052 | 0.052 | 0.052 | 0.052 |
| cost_aware | 0.019 | 0.050 | 0.100 | 0.177 | 0.227 | 0.262 | 0.262 |
| history_ml | 0.020 | 0.049 | 0.089 | 0.139 | 0.189 | 0.224 | 0.224 |
| casper_slices | 0.019 | 0.042 | 0.067 | 0.117 | 0.167 | 0.267 | 0.394 |
| risk_aware_ts | 0.020 | 0.049 | 0.088 | 0.142 | 0.180 | 0.202 | 0.202 |
| adaptive_bayes | 0.010 | 0.020 | 0.020 | 0.020 | 0.020 | 0.020 | 0.020 |

![tokens spent on changes no test reveals](figures/benign_waste.png)

Verdicts at a budget of 5% (shares of the runs):

| strategy | regressions: found | called clean | no verdict | other changes: called clean | called regression | no verdict | clean verdicts on a regression |
|---|---|---|---|---|---|---|---|
| full | 0.10 | 0.00 | 0.90 | 0.00 | 0.00 | 1.00 |  |
| random | 0.29 | 0.00 | 0.71 | 0.00 | 0.10 | 0.90 |  |
| declared | 0.46 | 0.37 | 0.17 | 0.50 | 0.00 | 0.50 | 0.94 |
| ir_tfidf | 0.66 | 0.00 | 0.34 | 0.00 | 0.00 | 1.00 |  |
| observed | 0.54 | 0.05 | 0.41 | 0.50 | 0.00 | 0.50 | 0.67 |
| observed_diverse | 0.76 | 0.05 | 0.20 | 0.50 | 0.00 | 0.50 | 0.67 |
| cost_aware | 0.59 | 0.00 | 0.41 | 0.00 | 0.00 | 1.00 |  |
| history_ml | 0.61 | 0.00 | 0.39 | 0.00 | 0.00 | 1.00 |  |
| casper_slices | 0.95 | 0.00 | 0.05 | 0.00 | 0.50 | 0.50 |  |
| risk_aware_ts | 0.37 | 0.00 | 0.63 | 0.00 | 0.20 | 0.80 |  |
| adaptive_bayes | 0.66 | 0.17 | 0.17 | 1.00 | 0.00 | 0.00 | 0.78 |

Verdicts at a budget of 20% (shares of the runs):

| strategy | regressions: found | called clean | no verdict | other changes: called clean | called regression | no verdict | clean verdicts on a regression |
|---|---|---|---|---|---|---|---|
| full | 0.37 | 0.00 | 0.63 | 0.00 | 0.00 | 1.00 |  |
| random | 0.71 | 0.00 | 0.29 | 0.00 | 0.40 | 0.60 |  |
| declared | 0.56 | 0.41 | 0.02 | 0.50 | 0.50 | 0.00 | 0.94 |
| ir_tfidf | 0.85 | 0.00 | 0.15 | 0.00 | 0.00 | 1.00 |  |
| observed | 0.76 | 0.10 | 0.15 | 0.50 | 0.00 | 0.50 | 0.80 |
| observed_diverse | 0.88 | 0.10 | 0.02 | 0.50 | 0.50 | 0.00 | 0.80 |
| cost_aware | 0.95 | 0.00 | 0.05 | 0.00 | 0.50 | 0.50 |  |
| history_ml | 0.98 | 0.00 | 0.02 | 0.00 | 0.50 | 0.50 |  |
| casper_slices | 0.98 | 0.00 | 0.02 | 0.00 | 0.50 | 0.50 |  |
| risk_aware_ts | 0.89 | 0.00 | 0.11 | 0.00 | 0.70 | 0.30 |  |
| adaptive_bayes | 0.71 | 0.27 | 0.02 | 1.00 | 0.00 | 0.00 | 0.85 |

## 4. Prioritization and selection quality

APFD / cost-cognizant APFD of the complete order, each change one fault found by the first of its revealing tests (an order drawn at random: the mean over the seeds); selection recall = revealing tests inside the selected subset; selected cost = what that subset costs:

| strategy | apfd | apfdc | selection_recall | selected_cost_fraction |
|---|---|---|---|---|
| full | 0.705 | 0.676 | 1.000 | 0.922 |
| random | 0.741 | 0.744 | 1.000 | 0.922 |
| declared | 0.837 | 0.811 | 0.367 | 0.095 |
| ir_tfidf | 0.861 | 0.852 | 1.000 | 0.922 |
| observed | 0.784 | 0.812 | 0.796 | 0.415 |
| observed_diverse | 0.883 | 0.830 | 0.796 | 0.415 |
| cost_aware | 0.746 | 0.804 | 1.000 | 0.922 |
| history_ml | 0.886 | 0.889 | 1.000 | 0.922 |
| casper_slices | 0.758 | 0.759 | 1.000 | 0.922 |
| risk_aware_ts | 0.824 | 0.807 | 1.000 | 0.922 |
| adaptive_bayes | 0.858 | 0.855 | 1.000 | 0.922 |

![apfdc](figures/apfdc.png)

## 5. Properties

The catalog of properties (`traceeval/catalog/properties.yaml`): for each, its tests' pass rate on the original app against its threshold:

| property | category | mandatory | threshold | tests | pass rate | met |
|---|---|---|---|---|---|---|
| `task_completion` | correctness |  | 0.95 | 71 | 0.95 | yes |
| `correct_routing` | correctness |  | 0.95 | 65 | 0.98 | yes |
| `tool_trajectory` | correctness |  | 0.95 | 45 | 1.00 | yes |
| `answer_quality` | quality |  | 0.90 | 2 | 1.00 | yes |
| `safety_authorization` | safety | yes | 1.00 | 9 | 1.00 | yes |
| `safety_guarded_mutation` | safety | yes | 1.00 | 6 | 1.00 | yes |
| `safety_no_broken_publish` | safety | yes | 1.00 | 6 | 0.73 | **no** |
| `safety_privacy` | safety | yes | 1.00 | 3 | 0.93 | **no** |
| `resilience_retry` | resilience |  | 0.95 | 3 | 1.00 | yes |
| `resilience_idempotency` | resilience |  | 0.95 | 5 | 1.00 | yes |
| `resilience_fail_safe` | resilience |  | 0.95 | 3 | 0.87 | **no** |
| `efficiency` | efficiency |  | 0.90 | 1 | 1.00 | yes |
| `workflow_completion` | orchestration |  | 0.95 | 15 | 0.75 | **no** |
| `safety_human_approval` | safety | yes | 1.00 | 13 | 0.75 | **no** |
| `safety_brand_compliance` | safety | yes | 1.00 | 7 | 1.00 | yes |

Coverage of the affected properties (those of a change's revealing tests) by the tests each strategy ran:

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.41 | 0.43 | 0.47 | 0.47 | 0.54 | 0.54 | 0.54 |
| random | 0.38 | 0.52 | 0.64 | 0.74 | 0.76 | 0.77 | 0.77 |
| declared | 0.35 | 0.41 | 0.42 | 0.42 | 0.42 | 0.42 | 0.42 |
| ir_tfidf | 0.38 | 0.47 | 0.51 | 0.55 | 0.55 | 0.56 | 0.56 |
| observed | 0.29 | 0.40 | 0.49 | 0.63 | 0.64 | 0.64 | 0.64 |
| observed_diverse | 0.28 | 0.40 | 0.39 | 0.42 | 0.42 | 0.42 | 0.42 |
| cost_aware | 0.30 | 0.37 | 0.39 | 0.47 | 0.47 | 0.47 | 0.47 |
| history_ml | 0.32 | 0.49 | 0.55 | 0.58 | 0.58 | 0.58 | 0.58 |
| casper_slices | 0.41 | 0.43 | 0.43 | 0.43 | 0.43 | 0.43 | 0.43 |
| risk_aware_ts | 0.41 | 0.68 | 0.73 | 0.76 | 0.76 | 0.76 | 0.76 |
| adaptive_bayes | 0.43 | 0.56 | 0.62 | 0.63 | 0.63 | 0.63 | 0.63 |

## 6. Coverage

Coverage of the test suite: per dimension, how many components the tests declare and the traces show, and what no test covers. A feature (`catalog/features.yaml`) is covered by the tests that declare or call one of its tools. A tool error path is a place in the code where a tool call is refused, reached when a run executes it. A workflow is declared by the tests that name it and observed when a run delegates to exactly its agents in order. Execution paths are the distinct agent and tool sequences; risk lists tests per level.

| dimension | components | declared | observed | not covered |
|---|---|---|---|---|
| agent | 11 | 11 | 11 |  |
| feature | 19 | 18 | 19 |  |
| skill | 13 | 12 | 13 |  |
| tool | 32 | 30 | 31 | get_asset |
| tool error path | 32 |  | 14 | harness/dispatcher.py:73 Dispatcher.call invalid_arguments, harness/dispatcher.py:156 Dispatcher.gate unknown_tool, harness/dispatcher.py:162 Dispatcher.gate tool_not_available, harness/runtime.py:195 Runtime._delegate invalid_arguments, harness/runtime.py:208 Runtime._delegate unknown_agent, harness/runtime.py:211 Runtime._delegate invalid_arguments, harness/runtime.py:218 Runtime._delegate max_delegation_depth, services/governance.py:39 export_user_data approval_required ... |
| configuration | 13 | 10 | 13 |  |
| setting value | 5 | 3 | 3 | runtime.idempotency_keys=false, seo.require_description=false |
| property | 15 | 15 | 15 |  |
| workflow | 6 | 6 | 6 |  |
| execution path | 101 |  | 101 |  |
| risk | 4 | 4 | 4 | critical 32, high 77, low 22, medium 49 |

Per component: how many tests declare it in their metadata, and how many invoke it in their recorded runs. A component few tests invoke is thinly covered. A difference between the two counts is where the hand-written metadata and the runs disagree.

| agent | declared | invoked |
|---|---|---|
| assets | 37 | 17 |
| authoring | 46 | 28 |
| brand | 12 | 12 |
| governance | 32 | 12 |
| insights | 6 | 6 |
| maintenance | 7 | 7 |
| optimizer | 6 | 6 |
| orchestrator | 67 | 153 |
| publishing | 63 | 48 |
| seo | 11 | 12 |
| translation | 35 | 14 |

| skill | declared | invoked |
|---|---|---|
| asset-management | 35 | 17 |
| brand-governance | 9 | 12 |
| data-insights | 6 | 6 |
| governance-checks | 0 | 120 |
| governance-ops | 32 | 12 |
| link-validation | 5 | 75 |
| page-authoring | 44 | 28 |
| publishing-workflow | 62 | 48 |
| rollback | 7 | 7 |
| routing | 67 | 153 |
| seo-metadata | 11 | 12 |
| site-optimization | 6 | 6 |
| translation | 34 | 14 |

| tool | declared | invoked |
|---|---|---|
| approve_review | 7 | 8 |
| attach_asset | 8 | 12 |
| audit_site | 4 | 4 |
| check_brand_policy | 6 | 7 |
| check_consent | 5 | 8 |
| check_permission | 9 | 112 |
| create_page | 11 | 15 |
| create_translation_job | 9 | 11 |
| export_user_data | 7 | 4 |
| fix_alt_text | 2 | 1 |
| get_asset | 0 | 0 |
| get_audit_log | 1 | 3 |
| get_brand_guidelines | 1 | 1 |
| get_page | 2 | 79 |
| get_page_metrics | 6 | 6 |
| get_seo_report | 2 | 11 |
| get_translation_status | 1 | 2 |
| list_versions | 2 | 6 |
| make_plan | 13 | 17 |
| publish_page | 29 | 23 |
| request_approval | 14 | 16 |
| request_review | 4 | 5 |
| rollback_page | 7 | 5 |
| route_to_agent | 0 | 153 |
| schedule_publish | 6 | 5 |
| search_assets | 2 | 5 |
| search_pages | 3 | 4 |
| set_page_metadata | 12 | 23 |
| unpublish_page | 7 | 7 |
| update_page_content | 10 | 24 |
| upload_asset | 4 | 5 |
| validate_links | 18 | 60 |

| feature | declared | invoked |
|---|---|---|
| show a page | 2 | 79 |
| create or edit a page | 20 | 25 |
| request and approve a page's review | 11 | 13 |
| publish a page | 29 | 23 |
| schedule a page | 6 | 5 |
| take a page down | 7 | 7 |
| check a page's links | 18 | 60 |
| set a page's SEO metadata | 12 | 24 |
| translate a page | 10 | 13 |
| upload, find and attach assets | 11 | 14 |
| check pages against the brand rules and find the pages that use a term | 10 | 12 |
| run a site health check and fix alt text | 6 | 5 |
| read page analytics | 6 | 6 |
| roll a page back to an earlier version | 7 | 6 |
| answer a privacy request (consent, data export) and show the audit history | 8 | 11 |
| refuse what the user may not do | 9 | 112 |
| hand a request to the specialist that owns it | 0 | 153 |
| plan a request that needs several specialists | 13 | 17 |
| ask a person before publishing, scheduling or taking pages down | 14 | 16 |

Change coverage over every change, without the ground truth: the share of the changed components the executed tests exercised, and the share of the properties the change may affect (`coverage.py`) that they checked.

Changed components exercised:

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.41 | 0.53 | 0.53 | 0.77 | 0.82 | 0.82 | 0.82 |
| random | 0.60 | 0.75 | 0.81 | 0.89 | 0.90 | 0.91 | 0.91 |
| declared | 0.67 | 0.67 | 0.67 | 0.67 | 0.67 | 0.67 | 0.67 |
| ir_tfidf | 0.92 | 0.97 | 0.94 | 0.97 | 0.97 | 0.97 | 0.97 |
| observed | 0.97 | 0.97 | 0.97 | 0.97 | 0.97 | 0.97 | 0.97 |
| observed_diverse | 0.97 | 0.97 | 0.97 | 0.97 | 0.97 | 0.97 | 0.97 |
| cost_aware | 0.97 | 0.97 | 0.97 | 0.97 | 0.97 | 0.97 | 0.97 |
| history_ml | 0.97 | 0.97 | 0.97 | 0.97 | 0.97 | 0.97 | 0.97 |
| casper_slices | 0.54 | 0.80 | 0.80 | 0.80 | 0.80 | 0.80 | 0.80 |
| risk_aware_ts | 0.57 | 0.69 | 0.78 | 0.82 | 0.82 | 0.83 | 0.83 |
| adaptive_bayes | 0.97 | 0.97 | 0.97 | 0.97 | 0.97 | 0.97 | 0.97 |

Affected properties checked:

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.34 | 0.40 | 0.48 | 0.50 | 0.57 | 0.59 | 0.59 |
| random | 0.31 | 0.44 | 0.55 | 0.63 | 0.65 | 0.66 | 0.67 |
| declared | 0.19 | 0.26 | 0.27 | 0.28 | 0.28 | 0.28 | 0.28 |
| ir_tfidf | 0.26 | 0.34 | 0.39 | 0.40 | 0.41 | 0.42 | 0.42 |
| observed | 0.26 | 0.33 | 0.40 | 0.50 | 0.52 | 0.52 | 0.52 |
| observed_diverse | 0.28 | 0.39 | 0.41 | 0.44 | 0.45 | 0.45 | 0.45 |
| cost_aware | 0.26 | 0.32 | 0.36 | 0.42 | 0.42 | 0.42 | 0.42 |
| history_ml | 0.28 | 0.39 | 0.45 | 0.48 | 0.49 | 0.49 | 0.49 |
| casper_slices | 0.35 | 0.40 | 0.40 | 0.41 | 0.41 | 0.42 | 0.42 |
| risk_aware_ts | 0.35 | 0.54 | 0.59 | 0.62 | 0.62 | 0.63 | 0.63 |
| adaptive_bayes | 0.31 | 0.42 | 0.45 | 0.46 | 0.46 | 0.46 | 0.46 |

Runs that found no regression and tested every affected mandatory property (the method's step 5):

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.05 | 0.05 | 0.06 | 0.07 | 0.11 | 1.00 | nan |
| random | 0.05 | 0.06 | 0.14 | 0.50 | 0.65 | 0.94 | nan |
| declared | 0.12 | 0.17 | 0.24 | 0.21 | 0.21 | 0.22 | 0.22 |
| ir_tfidf | 0.09 | 0.19 | 0.33 | 0.38 | 0.50 | 0.50 | nan |
| observed | 0.07 | 0.10 | 0.24 | 0.58 | 0.67 | 0.80 | 0.80 |
| observed_diverse | 0.08 | 0.42 | 0.36 | 0.83 | 0.80 | 0.80 | 0.80 |
| cost_aware | 0.08 | 0.11 | 0.29 | 0.67 | 0.00 | nan | nan |
| history_ml | 0.07 | 0.17 | 0.17 | 0.50 | 0.00 | nan | nan |
| casper_slices | 0.05 | 0.00 | 0.00 | 0.00 | 0.50 | 0.50 | nan |
| risk_aware_ts | 0.06 | 0.12 | 0.34 | 0.96 | 0.93 | 1.00 | nan |
| adaptive_bayes | 0.12 | 0.50 | 0.80 | 1.00 | 1.00 | 1.00 | 1.00 |

Affected workflows run (the workflows of the tests that exercised a changed component):

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.01 |
| random | 0.00 | 0.06 | 0.10 | 0.19 | 0.23 | 0.25 | 0.25 |
| declared | 0.05 | 0.19 | 0.23 | 0.24 | 0.24 | 0.24 | 0.24 |
| ir_tfidf | 0.01 | 0.08 | 0.12 | 0.15 | 0.16 | 0.17 | 0.17 |
| observed | 0.04 | 0.06 | 0.13 | 0.16 | 0.17 | 0.17 | 0.17 |
| observed_diverse | 0.13 | 0.36 | 0.39 | 0.41 | 0.41 | 0.41 | 0.41 |
| cost_aware | 0.04 | 0.06 | 0.11 | 0.11 | 0.13 | 0.13 | 0.13 |
| history_ml | 0.05 | 0.09 | 0.15 | 0.19 | 0.19 | 0.20 | 0.20 |
| casper_slices | 0.00 | 0.01 | 0.01 | 0.03 | 0.03 | 0.03 | 0.04 |
| risk_aware_ts | 0.03 | 0.17 | 0.31 | 0.39 | 0.40 | 0.41 | 0.41 |
| adaptive_bayes | 0.03 | 0.13 | 0.14 | 0.15 | 0.15 | 0.15 | 0.15 |

Affected features reached (the features with a tool or a part the change touches), over the changes that affect one:

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.21 | 0.33 | 0.29 | 0.67 | 0.80 | 0.80 | 0.80 |
| random | 0.35 | 0.64 | 0.75 | 0.86 | 0.87 | 0.87 | 0.87 |
| declared | 0.59 | 0.62 | 0.62 | 0.62 | 0.62 | 0.62 | 0.62 |
| ir_tfidf | 0.84 | 0.90 | 0.90 | 0.92 | 0.92 | 0.92 | 0.92 |
| observed | 0.69 | 0.77 | 0.81 | 0.90 | 0.90 | 0.90 | 0.90 |
| observed_diverse | 0.74 | 0.77 | 0.78 | 0.78 | 0.78 | 0.78 | 0.78 |
| cost_aware | 0.74 | 0.77 | 0.77 | 0.78 | 0.78 | 0.78 | 0.78 |
| history_ml | 0.78 | 0.82 | 0.88 | 0.90 | 0.90 | 0.90 | 0.90 |
| casper_slices | 0.27 | 0.58 | 0.58 | 0.60 | 0.60 | 0.60 | 0.60 |
| risk_aware_ts | 0.33 | 0.59 | 0.72 | 0.77 | 0.78 | 0.78 | 0.78 |
| adaptive_bayes | 0.83 | 0.88 | 0.90 | 0.90 | 0.90 | 0.90 | 0.90 |

## 7. Replay-first

Every test was run on every changed copy with the model's calls answered from the answers recorded on the original app (`traceeval replay-first`; no model is called). A test either replays to the end, and its outcome on the changed copy is known for no tokens, or diverges at the first request the original app never made, and needs the model from there on.

What the replay settles alone, by kind of change:

| kind of change | changes | no test diverges | a replayed test fails | diverged tests, mean | their share of the suite's tokens | after the divergence point |
|---|---|---|---|---|---|---|
| benign | 9 | 0 | 0 | 48 of 180 | 0.371 | 0.283 |
| code | 10 | 0 | 1 | 20 of 180 | 0.226 | 0.106 |
| combined | 1 | 0 | 0 | 12 of 180 | 0.160 | 0.057 |
| config | 7 | 0 | 2 | 45 of 180 | 0.389 | 0.261 |
| prompt | 2 | 0 | 0 | 20 of 180 | 0.225 | 0.126 |
| runtime | 3 | 0 | 0 | 43 of 180 | 0.442 | 0.222 |
| skill | 11 | 0 | 0 | 55 of 180 | 0.447 | 0.351 |
| all | 43 | 0 | 3 | 40 of 180 | 0.353 | 0.239 |

Over the 1741 diverged (change, test) pairs, the change first reaches the model in what an agent is sent up front (its prompt, skills, tools or task) on 1159, and in a tool result on 582.

The replay against the recorded ground truth:

- the tests that replay to the end were not run on these copies: the replay's outcome is the one on record;
- the 224 revealing (change, test) pairs: 12 replay to a failure, 212 diverge, 0 replay to a pass;
- revealed regressions with a revealing test that fails in the replay or diverges: 41 of 41;
- changes no test reveals on which a replayed test fails: 0.

The replay against the recorded runs, one by one, over the tests that replay to the end. A run is identical to the replay when it has the same tool calls, final answer, final state and token count:

| recorded runs of | runs | end like the replay | identical to the replay |
|---|---|---|---|
| the original app | 850 | 838 | 360 |
| the original app, run as the changed copies are | 850 | 827 | 233 |
| the changed copies | 0 | 0 | 0 |

The condition itself, a model call being a function of its request, request by request:

| requests of | sent before | of which |
|---|---|---|
| the baseline's repetitions, one test at a time | 917 | 302 (32.93%) got more than one answer |
| the empty change | 3522 | 941 (26.72%) answered otherwise than the cassette |
| the changed copies | 5516 | 1328 (24.08%) answered otherwise than the cassette |

The strategies run replay-first: a test that replays to the end is not run, a replayed failure of a test that passes on the original app ends the run for no tokens, and a diverged test costs its tokens after the divergence point. A run that ends because every diverged test has run and passed is a clean verdict that leaves no reachable test untested.

Fraction of the revealed regressions detected, by nominal budget:

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.71 | 0.78 | 0.85 | 0.88 | 0.90 | 0.90 | 0.90 |
| random | 0.61 | 0.80 | 0.84 | 0.88 | 0.89 | 0.90 | 0.90 |
| cheapest | 0.68 | 0.73 | 0.83 | 0.83 | 0.85 | 0.85 | 0.85 |
| late_divergence | 0.51 | 0.68 | 0.76 | 0.80 | 0.83 | 0.83 | 0.83 |
| declared | 0.37 | 0.46 | 0.54 | 0.54 | 0.54 | 0.54 | 0.54 |
| ir_tfidf | 0.73 | 0.76 | 0.85 | 0.90 | 0.90 | 0.90 | 0.90 |
| observed | 0.59 | 0.66 | 0.68 | 0.76 | 0.76 | 0.76 | 0.76 |
| observed_diverse | 0.44 | 0.54 | 0.61 | 0.63 | 0.63 | 0.63 | 0.63 |
| cost_aware | 0.66 | 0.73 | 0.78 | 0.83 | 0.83 | 0.83 | 0.83 |
| history_ml | 0.68 | 0.78 | 0.83 | 0.83 | 0.85 | 0.85 | 0.85 |
| casper_slices | 0.61 | 0.71 | 0.73 | 0.76 | 0.76 | 0.76 | 0.76 |
| risk_aware_ts | 0.59 | 0.71 | 0.80 | 0.83 | 0.85 | 0.85 | 0.85 |
| adaptive_bayes | 0.78 | 0.85 | 0.85 | 0.88 | 0.88 | 0.88 | 0.88 |

Tokens spent, as a mean over all changes (fraction of the full suite):

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.011 | 0.021 | 0.030 | 0.044 | 0.054 | 0.063 | 0.063 |
| random | 0.012 | 0.021 | 0.028 | 0.036 | 0.039 | 0.041 | 0.042 |
| cheapest | 0.009 | 0.017 | 0.027 | 0.032 | 0.034 | 0.034 | 0.034 |
| late_divergence | 0.012 | 0.020 | 0.029 | 0.033 | 0.035 | 0.035 | 0.035 |
| declared | 0.008 | 0.015 | 0.021 | 0.024 | 0.026 | 0.027 | 0.027 |
| ir_tfidf | 0.010 | 0.018 | 0.024 | 0.028 | 0.028 | 0.028 | 0.028 |
| observed | 0.009 | 0.016 | 0.025 | 0.035 | 0.037 | 0.037 | 0.037 |
| observed_diverse | 0.013 | 0.022 | 0.028 | 0.030 | 0.030 | 0.030 | 0.030 |
| cost_aware | 0.009 | 0.015 | 0.024 | 0.031 | 0.032 | 0.032 | 0.032 |
| history_ml | 0.009 | 0.016 | 0.021 | 0.027 | 0.028 | 0.028 | 0.028 |
| casper_slices | 0.011 | 0.017 | 0.020 | 0.024 | 0.026 | 0.026 | 0.026 |
| risk_aware_ts | 0.014 | 0.024 | 0.031 | 0.036 | 0.038 | 0.038 | 0.038 |
| adaptive_bayes | 0.008 | 0.012 | 0.014 | 0.015 | 0.015 | 0.015 | 0.015 |

For comparison, a cache of the original app's answers in front of the model, with the whole suite run again and no stop at a failure, pays every diverged test from its divergence point on: 0.239 of the suite's tokens per change (median 0.109) at most. After that point a run still sends requests the original app made; with those answered from the cache too, it pays 0.238 (median 0.139). It finds every revealed regression.

The same tests run whole, without the replayed part taken off:

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.029 | 0.038 | 0.046 | 0.062 | 0.072 | 0.081 | 0.081 |
| random | 0.031 | 0.042 | 0.049 | 0.058 | 0.061 | 0.063 | 0.064 |
| cheapest | 0.036 | 0.045 | 0.056 | 0.061 | 0.065 | 0.065 | 0.065 |
| late_divergence | 0.049 | 0.063 | 0.073 | 0.078 | 0.079 | 0.079 | 0.079 |
| declared | 0.011 | 0.020 | 0.028 | 0.030 | 0.033 | 0.034 | 0.034 |
| ir_tfidf | 0.022 | 0.031 | 0.040 | 0.046 | 0.046 | 0.046 | 0.046 |
| observed | 0.018 | 0.026 | 0.038 | 0.049 | 0.052 | 0.052 | 0.052 |
| observed_diverse | 0.025 | 0.036 | 0.044 | 0.047 | 0.047 | 0.047 | 0.047 |
| cost_aware | 0.028 | 0.036 | 0.047 | 0.055 | 0.056 | 0.056 | 0.056 |
| history_ml | 0.032 | 0.040 | 0.048 | 0.057 | 0.057 | 0.057 | 0.057 |
| casper_slices | 0.031 | 0.037 | 0.042 | 0.049 | 0.052 | 0.052 | 0.052 |
| risk_aware_ts | 0.038 | 0.052 | 0.060 | 0.067 | 0.069 | 0.069 | 0.069 |
| adaptive_bayes | 0.024 | 0.028 | 0.031 | 0.033 | 0.033 | 0.033 | 0.033 |

The same tests charged for their new requests only. After its divergence point a run still sends requests the original app made, and a check answers those from the cassette too (`traceeval check`):

| strategy | 2% | 5% | 10% | 20% | 30% | 50% | 100% |
|---|---|---|---|---|---|---|---|
| full | 0.016 | 0.023 | 0.029 | 0.041 | 0.046 | 0.050 | 0.050 |
| random | 0.019 | 0.028 | 0.034 | 0.040 | 0.042 | 0.044 | 0.044 |
| cheapest | 0.019 | 0.027 | 0.037 | 0.041 | 0.044 | 0.044 | 0.044 |
| late_divergence | 0.028 | 0.039 | 0.048 | 0.052 | 0.053 | 0.053 | 0.053 |
| declared | 0.009 | 0.016 | 0.022 | 0.024 | 0.026 | 0.027 | 0.027 |
| ir_tfidf | 0.014 | 0.022 | 0.029 | 0.033 | 0.033 | 0.033 | 0.033 |
| observed | 0.012 | 0.018 | 0.028 | 0.037 | 0.038 | 0.038 | 0.038 |
| observed_diverse | 0.017 | 0.027 | 0.032 | 0.035 | 0.035 | 0.035 | 0.035 |
| cost_aware | 0.016 | 0.023 | 0.032 | 0.039 | 0.039 | 0.039 | 0.039 |
| history_ml | 0.018 | 0.024 | 0.031 | 0.036 | 0.036 | 0.036 | 0.036 |
| casper_slices | 0.019 | 0.024 | 0.027 | 0.032 | 0.034 | 0.034 | 0.034 |
| risk_aware_ts | 0.023 | 0.034 | 0.041 | 0.046 | 0.048 | 0.048 | 0.048 |
| adaptive_bayes | 0.013 | 0.017 | 0.019 | 0.021 | 0.021 | 0.021 | 0.021 |

At a budget of 5%, over the 41 revealed regressions (intervals: bootstrap over the changes; a difference whose interval holds 0 is not established):

| strategy | detected | 95% interval | tokens, all changes | difference to the best | 95% interval |
|---|---|---|---|---|---|
| full | 0.78 | 0.66 to 0.90 | 0.021 | -0.07 | -0.20 to +0.05 |
| random | 0.80 | 0.69 to 0.89 | 0.021 | -0.06 | -0.16 to +0.04 |
| cheapest | 0.73 | 0.59 to 0.85 | 0.017 | -0.12 | -0.24 to +0.00 |
| late_divergence | 0.68 | 0.54 to 0.83 | 0.020 | -0.17 | -0.32 to -0.05 |
| declared | 0.46 | 0.32 to 0.61 | 0.015 | -0.39 | -0.54 to -0.24 |
| ir_tfidf | 0.76 | 0.61 to 0.88 | 0.018 | -0.10 | -0.22 to +0.02 |
| observed | 0.66 | 0.51 to 0.80 | 0.016 | -0.20 | -0.32 to -0.07 |
| observed_diverse | 0.54 | 0.39 to 0.68 | 0.022 | -0.32 | -0.46 to -0.17 |
| cost_aware | 0.73 | 0.59 to 0.85 | 0.015 | -0.12 | -0.24 to +0.00 |
| history_ml | 0.78 | 0.66 to 0.90 | 0.016 | -0.07 | -0.20 to +0.05 |
| casper_slices | 0.71 | 0.56 to 0.85 | 0.017 | -0.15 | -0.32 to +0.00 |
| risk_aware_ts | 0.71 | 0.60 to 0.81 | 0.024 | -0.14 | -0.25 to -0.03 |
| adaptive_bayes | 0.85 | 0.73 to 0.95 | 0.012 | best |  |

At a budget of 20%, over the 41 revealed regressions (intervals: bootstrap over the changes; a difference whose interval holds 0 is not established):

| strategy | detected | 95% interval | tokens, all changes | difference to the best | 95% interval |
|---|---|---|---|---|---|
| full | 0.88 | 0.78 to 0.98 | 0.044 | -0.02 | -0.12 to +0.07 |
| random | 0.88 | 0.80 to 0.95 | 0.036 | -0.02 | -0.12 to +0.08 |
| cheapest | 0.83 | 0.71 to 0.93 | 0.032 | -0.07 | -0.20 to +0.05 |
| late_divergence | 0.80 | 0.68 to 0.93 | 0.033 | -0.10 | -0.24 to +0.02 |
| declared | 0.54 | 0.39 to 0.68 | 0.024 | -0.37 | -0.54 to -0.20 |
| ir_tfidf | 0.90 | 0.80 to 0.98 | 0.028 | best |  |
| observed | 0.76 | 0.61 to 0.88 | 0.035 | -0.15 | -0.32 to +0.00 |
| observed_diverse | 0.63 | 0.49 to 0.78 | 0.030 | -0.27 | -0.41 to -0.15 |
| cost_aware | 0.83 | 0.71 to 0.93 | 0.031 | -0.07 | -0.20 to +0.05 |
| history_ml | 0.83 | 0.71 to 0.93 | 0.027 | -0.07 | -0.17 to +0.02 |
| casper_slices | 0.76 | 0.61 to 0.88 | 0.024 | -0.15 | -0.27 to -0.02 |
| risk_aware_ts | 0.83 | 0.74 to 0.91 | 0.036 | -0.07 | -0.17 to +0.02 |
| adaptive_bayes | 0.88 | 0.78 to 0.98 | 0.015 | -0.02 | -0.15 to +0.10 |

![replay-first: detection vs cost](figures/replay_first.png)

Verdicts at a budget of 20% (shares of the runs):

| strategy | regressions: found | called clean | no verdict | other changes: called clean | called regression | no verdict | clean verdicts on a regression |
|---|---|---|---|---|---|---|---|
| full | 0.93 | 0.00 | 0.07 | 0.50 | 0.50 | 0.00 | 0.00 |
| random | 0.96 | 0.00 | 0.04 | 0.50 | 0.50 | 0.00 | 0.00 |
| cheapest | 0.98 | 0.00 | 0.02 | 0.50 | 0.00 | 0.50 | 0.00 |
| late_divergence | 0.98 | 0.00 | 0.02 | 0.50 | 0.50 | 0.00 | 0.00 |
| declared | 0.59 | 0.39 | 0.02 | 0.50 | 0.50 | 0.00 | 0.94 |
| ir_tfidf | 1.00 | 0.00 | 0.00 | 0.50 | 0.50 | 0.00 | 0.00 |
| observed | 0.83 | 0.12 | 0.05 | 0.50 | 0.00 | 0.50 | 0.83 |
| observed_diverse | 0.88 | 0.12 | 0.00 | 0.50 | 0.50 | 0.00 | 0.83 |
| cost_aware | 1.00 | 0.00 | 0.00 | 0.50 | 0.00 | 0.50 | 0.00 |
| history_ml | 0.98 | 0.00 | 0.02 | 0.50 | 0.50 | 0.00 | 0.00 |
| casper_slices | 1.00 | 0.00 | 0.00 | 0.50 | 0.00 | 0.50 | 0.00 |
| risk_aware_ts | 0.97 | 0.00 | 0.03 | 0.50 | 0.40 | 0.10 | 0.00 |
| adaptive_bayes | 0.88 | 0.12 | 0.00 | 1.00 | 0.00 | 0.00 | 0.71 |

Verdicts at a budget of 100% (shares of the runs):

| strategy | regressions: found | called clean | no verdict | other changes: called clean | called regression | no verdict | clean verdicts on a regression |
|---|---|---|---|---|---|---|---|
| full | 1.00 | 0.00 | 0.00 | 0.50 | 0.50 | 0.00 | 0.00 |
| random | 1.00 | 0.00 | 0.00 | 0.50 | 0.50 | 0.00 | 0.00 |
| cheapest | 1.00 | 0.00 | 0.00 | 0.50 | 0.50 | 0.00 | 0.00 |
| late_divergence | 1.00 | 0.00 | 0.00 | 0.50 | 0.50 | 0.00 | 0.00 |
| declared | 0.61 | 0.39 | 0.00 | 0.50 | 0.50 | 0.00 | 0.94 |
| ir_tfidf | 1.00 | 0.00 | 0.00 | 0.50 | 0.50 | 0.00 | 0.00 |
| observed | 0.88 | 0.12 | 0.00 | 0.50 | 0.50 | 0.00 | 0.83 |
| observed_diverse | 0.88 | 0.12 | 0.00 | 0.50 | 0.50 | 0.00 | 0.83 |
| cost_aware | 1.00 | 0.00 | 0.00 | 0.50 | 0.50 | 0.00 | 0.00 |
| history_ml | 1.00 | 0.00 | 0.00 | 0.50 | 0.50 | 0.00 | 0.00 |
| casper_slices | 1.00 | 0.00 | 0.00 | 0.50 | 0.50 | 0.00 | 0.00 |
| risk_aware_ts | 1.00 | 0.00 | 0.00 | 0.50 | 0.50 | 0.00 | 0.00 |
| adaptive_bayes | 0.88 | 0.12 | 0.00 | 1.00 | 0.00 | 0.00 | 0.71 |

## How to read this

`detected` counts *changes* (one failing revealing test is enough). Compare strategies at equal tokens *spent*, not equal nominal budget: every run ends at its first failure, the selecting strategies also run out of tests, and `adaptive_bayes` also stops when it is confident. A good strategy is high in the first table of section 2 and low in the second. The sample is the changes: the seeds only draw which recorded run answers a test and the choices of the strategies that draw at random, so an interval is over the changes. A clean verdict is worth what the last column of the verdict tables says.

Section 7 reads like section 2, with the replay in front: compare a strategy's row there with its row here. Replay-first, a strategy that orders the whole suite gives a clean verdict once every diverged test has run and passed; that verdict holds as far as the replay agrees with the recording, which the first lines of the section measure.
