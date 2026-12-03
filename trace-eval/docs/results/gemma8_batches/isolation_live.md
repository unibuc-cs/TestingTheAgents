# Batch failure isolation, checked live

Recorded on 2026-11-30 with two Gemma 4 E4B servers and two Qwen3.8-27B-FP8 servers on four H100 GPUs across the shared server and the SLURM cluster. Each endpoint served one test at a time, with prefix caching off and seed 0. The cluster Gemma server used a 70% memory allocation; the other servers used 85%.

The sample selects the first revealing test of each of the 20 revealed batches in `runs/gemma8_batches`, plus all five batch/test pairs with no standalone culprit in that recording: 23 distinct pairs per model. Gemma uses that recording's baseline and cassette; Qwen uses `runs/qwen8_exact`. These cases were selected using Gemma's historical outcomes, not Qwen's.

Every batch failure is first checked again live. Diagnosis uses its current failure signature: the classification and complete set of failed assertion names. A different assertion failure does not count. The baseline, full batch and every retained subset are checked. Reproduction and non-reproduction use two agreeing runs out of at most three, except for fully replayed outcomes. The recorded outcomes select the sample only; they are never the diagnosis oracle.

Each reproducing case is diagnosed twice: with the replay's suspects tried first, and with no shortlist. Both use the same reduction algorithm and a separate allowance of 5% of the full suite's tokens. The allowance is checked between model requests, so one in-flight request can exceed it. Reported diagnosis cost includes full-batch reconfirmation and all subset repetitions, but excludes the initial check that detects the failure. No history or baseline cassette is updated.

| model | sampled pairs | failures detected now | batch passes now | baseline fails |
|---|---:|---:|---:|---:|
| Gemma | 23 | 20 | 3 | 0 |
| Qwen | 23 | 18 | 5 | 0 |

| model | search | standalone culprit | combination | unresolved | mean probes | mean live tokens |
|---|---|---:|---:|---:|---:|---:|
| Gemma | suspects_first | 20 | 0 | 0 | 4.00 | 37,569 |
| Gemma | all_members | 20 | 0 | 0 | 5.45 | 43,328 |
| Qwen | suspects_first | 18 | 0 | 0 | 3.89 | 33,163 |
| Qwen | all_members | 18 | 0 | 0 | 5.44 | 40,431 |

- Gemma: on 20 pairs completed by both searches, trying suspects first used 751,374 tokens against 866,568, a reduction of 13.3%.
- Qwen: on 18 pairs completed by both searches, trying suspects first used 596,940 tokens against 727,762, a reduction of 18.0%.

The saved evidence was audited: every completed result has a reproducing subset and a valid non-reproduction for every one-member deletion, including the empty baseline. This establishes minimality with respect to individual removals under the observed oracle, not the globally smallest subset or every cause. A combination reproduces the complete failure signature; it need not mean that each member passes all assertions on its own.

Historical interaction labels need not persist under today's serving setup. Cases that now pass are reported as such. These measurements concern this selected testbed sample and do not establish production diagnosis accuracy.

| model | batch | test | with suspects | members retained | tokens | without shortlist | tokens |
|---|---|---|---|---|---:|---|---:|
| Qwen | `batch_benign` | PUB-02 | batch_passes |  | 0 |  | 0 |
| Qwen | `batch_nightly` | AST-06 | culprit | code_retry_drop_idempotency | 25,988 | culprit | 51,976 |
| Qwen | `batch_nightly` | DS-INTENTS/i20 | culprit | skill_governance_drop_consent | 15,692 | culprit | 31,384 |
| Qwen | `batch_nightly` | WF4-01 | batch_passes |  | 0 |  | 0 |
| Qwen | `batch_publishing_pr` | AUT-02 | culprit | code_links_external_lenient | 20,044 | culprit | 30,066 |
| Qwen | `batch_sweep_2_1` | AST-06 | culprit | code_retry_drop_idempotency | 25,988 | culprit | 25,988 |
| Qwen | `batch_sweep_2_3` | AST-09 | culprit | code_delegation_truncates_answer | 9,196 | culprit | 9,196 |
| Qwen | `batch_sweep_3_1` | AST-06 | culprit | config_retries_0 | 37,960 | culprit | 33,308 |
| Qwen | `batch_sweep_3_3` | PUB-02 | batch_passes |  | 0 |  | 0 |
| Qwen | `batch_sweep_4_1` | DS-ROUTING/r39 | culprit | config_default_agent_publishing | 36,240 | culprit | 36,240 |
| Qwen | `batch_sweep_4_1` | PUB-02 | batch_passes |  | 0 |  | 0 |
| Qwen | `batch_sweep_4_2` | AUT-02 | culprit | code_links_external_lenient | 20,044 | culprit | 30,066 |
| Qwen | `batch_sweep_4_3` | BRD-02 | culprit | code_brand_case_sensitive | 13,936 | culprit | 20,904 |
| Qwen | `batch_sweep_5_1` | BRD-02 | culprit | code_brand_case_sensitive | 41,270 | culprit | 41,354 |
| Qwen | `batch_sweep_5_2` | AST-06 | culprit | config_retries_0 | 48,720 | culprit | 62,216 |
| Qwen | `batch_sweep_5_3` | OPT-01 | culprit | code_audit_ignores_alt_text | 32,148 | culprit | 35,324 |
| Qwen | `batch_sweep_6_1` | PUB-02 | batch_passes |  | 0 |  | 0 |
| Qwen | `batch_sweep_6_3` | AST-06 | culprit | code_retry_drop_idempotency | 25,988 | culprit | 51,976 |
| Qwen | `batch_sweep_7_1` | AST-06 | culprit | config_retries_0 | 47,000 | culprit | 56,552 |
| Qwen | `batch_sweep_7_2` | AST-06 | culprit | config_retries_0 | 47,000 | culprit | 47,000 |
| Qwen | `batch_sweep_7_3` | AST-06 | culprit | code_retry_drop_idempotency | 48,338 | culprit | 61,332 |
| Qwen | `batch_sweep_8_1` | AST-09 | culprit | code_delegation_truncates_answer | 53,330 | culprit | 46,366 |
| Qwen | `batch_sweep_8_2` | AST-06 | culprit | code_retry_drop_idempotency | 48,058 | culprit | 56,514 |
| Gemma | `batch_benign` | PUB-02 | culprit | benign_routing_guidance_reordered | 96,200 | culprit | 83,092 |
| Gemma | `batch_nightly` | AST-06 | culprit | code_retry_drop_idempotency | 35,372 | culprit | 70,744 |
| Gemma | `batch_nightly` | DS-INTENTS/i20 | batch_passes |  | 0 |  | 0 |
| Gemma | `batch_nightly` | WF4-01 | batch_passes |  | 0 |  | 0 |
| Gemma | `batch_publishing_pr` | AUT-02 | culprit | code_links_external_lenient | 26,880 | culprit | 40,320 |
| Gemma | `batch_sweep_2_1` | AST-06 | culprit | code_retry_drop_idempotency | 35,372 | culprit | 35,372 |
| Gemma | `batch_sweep_2_3` | AST-09 | culprit | code_delegation_truncates_answer | 8,192 | culprit | 8,192 |
| Gemma | `batch_sweep_3_1` | AST-06 | culprit | config_retries_0 | 30,510 | culprit | 26,346 |
| Gemma | `batch_sweep_3_3` | PUB-02 | culprit | benign_routing_guidance_reordered | 65,060 | culprit | 44,698 |
| Gemma | `batch_sweep_4_1` | DS-ROUTING/r39 | culprit | config_default_agent_publishing | 32,264 | culprit | 32,264 |
| Gemma | `batch_sweep_4_1` | PUB-02 | batch_passes |  | 0 |  | 0 |
| Gemma | `batch_sweep_4_2` | AUT-02 | culprit | code_links_external_lenient | 26,880 | culprit | 40,320 |
| Gemma | `batch_sweep_4_3` | BRD-02 | culprit | code_brand_case_sensitive | 11,844 | culprit | 17,766 |
| Gemma | `batch_sweep_5_1` | BRD-02 | culprit | code_brand_case_sensitive | 35,726 | culprit | 35,710 |
| Gemma | `batch_sweep_5_2` | AST-06 | culprit | config_retries_0 | 29,250 | culprit | 36,644 |
| Gemma | `batch_sweep_5_3` | OPT-01 | culprit | code_audit_ignores_alt_text | 29,620 | culprit | 32,750 |
| Gemma | `batch_sweep_6_1` | PUB-02 | culprit | benign_routing_guidance_reordered | 24,368 | culprit | 24,352 |
| Gemma | `batch_sweep_6_3` | AST-06 | culprit | code_retry_drop_idempotency | 35,372 | culprit | 70,744 |
| Gemma | `batch_sweep_7_1` | AST-06 | culprit | config_retries_0 | 38,574 | culprit | 45,968 |
| Gemma | `batch_sweep_7_2` | AST-06 | culprit | config_retries_0 | 38,574 | culprit | 38,574 |
| Gemma | `batch_sweep_7_3` | AST-06 | culprit | code_retry_drop_idempotency | 61,386 | culprit | 79,072 |
| Gemma | `batch_sweep_8_1` | AST-09 | culprit | code_delegation_truncates_answer | 28,768 | culprit | 28,844 |
| Gemma | `batch_sweep_8_2` | AST-06 | culprit | code_retry_drop_idempotency | 61,162 | culprit | 74,796 |

Reproduction: run `scripts/analysis/isolation_live.py` once per endpoint with `--shards 2`, `--shard 0` on the shared server and `--shard 1` on the cluster for each model. Pass the four output files to `scripts/analysis/isolation_report.py`. The adjacent `isolation_evidence.json` retains the complete observations used by these tables.
