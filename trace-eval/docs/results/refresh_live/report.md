# Rolling baseline refresh: live validation

Measured 2026-11-30.

Each model initially used two H100 endpoints: an incremental two-day sequence on fmi0 and a cold
recording on HPC. After the incremental runs finished, the remaining cold cases were shared across
both endpoints for each model. All four GPUs then worked on cold recordings, one test at a time per
GPU; verification and audit remained sequential per model. vLLM 0.31.0, seed 0,
32,768 context, prefix caching off, and the agents' model as judge. Gemma is google/gemma-4-E4B-it;
Qwen is Qwen/Qwen3.8-27B-FP8. Parents: gemma8_exact and qwen8_exact.
Gemma's GPU-memory fraction was 0.85 on fmi0 and 0.70 on HPC; Qwen used 0.85. Both sites disabled
the FlashInfer sampler and DeepGEMM, with max-num-seqs 128. Qwen used qwen3_coder tool parsing and
qwen3 reasoning parsing, with thinking and image/video inputs disabled. The serving identifier is an
operator declaration, not cryptographic attestation of the weight files or the complete host environment.

Day 1 changes a comment and docstring in the links service. Day 2 also rewords the brand skill's prose.
Cold records that identical day-2 source from scratch. Each reached test has three valid repetitions;
a completed replay needs one. The audit samples 20 tests with seed 0 and runs each fully live twice.
Warm audits sample replayed tests; cold audits sample all tests. The policy matches, but the day-2
sample populations can differ. No earlier check receipts are imported in this measurement.

| Model | Run | Status | Replayed / 180 | Record tokens | Audit tokens | Total live tokens | Minutes |
|---|---|---|---:|---:|---:|---:|---:|
| Gemma | warm day1 | complete | 180 | 0 | 346,738 | 346,738 | 6.1 |
| Gemma | warm day2 | complete | 168 | 139,872 | 375,092 | 514,964 | 9.2 |
| Gemma | cold day2 | complete | 0 | 6,308,709 | 346,734 | 6,655,443 | 58.2 |
| Qwen | warm day1 | complete | 180 | 0 | 381,884 | 381,884 | 6.2 |
| Qwen | warm day2 | complete | 168 | 294,669 | 402,714 | 697,383 | 9.3 |
| Qwen | cold day2 | complete | 0 | 7,000,946 | 381,880 | 7,382,826 | 60.5 |

Costs include the fresh audit and any retries within each reported run. Replay and cassette
verification use zero model tokens. Elapsed times include local traversal and checkpointing; GPU
placement and contention are not controlled well enough for a hardware speedup claim. Cold times
include the scheduling handoff and its idle gap. The handoff stopped between model requests,
preserving all known costs and leaving no request with unknown cost.

Gemma cold day2: the total includes 10,326 recording tokens from interrupted or retried observations that did not enter the baseline. The comparison below removes that overhead from the cold denominator, using 6,645,117 tokens for the complete recording and audit.

Qwen cold day2: the total includes 27,701 recording tokens from interrupted or retried observations that did not enter the baseline. The comparison below removes that overhead from the cold denominator, using 7,355,125 tokens for the complete recording and audit.

Gemma: day-2 incremental refresh uses 92.3% fewer tokens than cold recording plus audit of the same source, excluding cold recording recovery overhead. The two-day incremental total, including both audits, is 13.0% of that one cold recording.

Against the day-2 incremental cassette's verified outcomes, 0 of 540 fully fresh cold observations differ in pass/fail, classification or failed checks.

Qwen: day-2 incremental refresh uses 90.5% fewer tokens than cold recording plus audit of the same source, excluding cold recording recovery overhead. The two-day incremental total, including both audits, is 14.7% of that one cold recording.

Against the day-2 incremental cassette's verified outcomes, 0 of 540 fully fresh cold observations differ in pass/fail, classification or failed checks.

| Model | Run | Fresh audit runs | Model requests | Answer differences | Changed outcomes |
|---|---|---:|---:|---:|---:|
| Gemma | warm day1 | 40 | 182 | 0 | 0 |
| Gemma | warm day2 | 40 | 196 | 0 | 0 |
| Gemma | cold day2 | 40 | 182 | 0 | 0 |
| Qwen | warm day1 | 40 | 176 | 0 | 0 |
| Qwen | warm day2 | 40 | 186 | 0 | 0 |
| Qwen | cold day2 | 40 | 176 | 0 | 0 |

The evidence file records the sample, every audit outcome and comparison count, source and parent
fingerprints, serving metadata and cost breakdowns. The report generator verifies published seals,
unchanged parents, journal totals and audit counts before producing these tables.

This is one two-day sequence of two intended benign edits, not a distribution of production days.
A passing sample does not prove repeatability for unsampled requests. The cold recording uses
three repetitions on all tests; the warm recording replaces them with one deterministic replay
where possible. It therefore depends on conditions R and D, which the audit only samples.

An earlier pilot was stopped after a Windows file-sharing violation in checkpoint publication.
It preserved the old baseline but exposed a misclassification of storage failure as an app failure.
Atomic writes now retry transient locks, and persistent journal errors are explicitly unresolved.
The tables use fresh runs after that fix and exclude pilot and server-startup costs. Unit tests
also cover injected answer drift, new failures, budget resume and interrupted publication.

Reproduce with `scripts/analysis/refresh_live.py` (warm and cold on dedicated endpoints), then
`scripts/analysis/refresh_report.py <root> --out docs/results/refresh_live/report.md`.
