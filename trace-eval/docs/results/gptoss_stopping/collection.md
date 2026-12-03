# GPT-OSS stopping study, fitting checkpoint

On 2 December 2026 the recovered workers completed 3,656 of the 3,658 planned fitting pairs on the qualified GPT-OSS-120B server start. These include all 3,003 reached pairs that a stopping policy could select and all nine fresh replay audits. The 24 learning changes supplied the fitted test sensitivities. Two calibration pairs lack observations. At this checkpoint the original two-observation rule blocked threshold fitting. The decision below records the amendment made before opening the held-out set. [Machine-readable checkpoint](fitting_evidence.json)

| Study split | Changes | Completed / planned reached pairs | Completed / planned fresh audit pairs |
|---|---:|---:|---:|
| Learning | 24 | 1,354 / 1,354 | 2 / 2 |
| Calibration | 68 | 2,293 / 2,295 | 7 / 7 |
| Held-out evaluation | 68 | 0 / 2,883 at this checkpoint | 0 / 11 at this checkpoint |

The 7,294 reached observations and 18 audit observations agreed in pairs. Across those observations, every repeat of a normalized request returned the same application-visible answer (13,318 distinct requests). The fresh audit also reproduced all 74 recorded answers and every replayed outcome. The learning fit records 10 component-bucket reveal ratios and 1,021 per-test, per-bucket observed and expected counts. These estimates use only the 24 learning changes. [Learning coefficients, observations and input hashes](fitting_evidence.json)

## Two missing calibration pairs

On each of `g_setting_default_agent_5` and `g_setting_default_agent_8`, the server returned HTTP 500 while parsing a generated message header during `WF4-01`. The first attempt, its automatic retry and a final retry with the server otherwise idle ended with the same error on each source. Neither source has a usable observation for this test.

`WF4-01` failed on the original application in the baseline, same-start repeat, restart and concurrent controls. Only tests that passed on the original application can reveal a new regression or be selected by the policies. Both affected changes stay in their assigned calibration split. The frozen collection rule also covers baseline-failing tests. Reporting these two pairs as missing and proceeding would require a documented amendment before opening the held-out set. [Reference controls](repeatability.md) · [Failure receipts and isolated retries](fitting_evidence.json)

## Decision before held-out collection

Approval was recorded at 20:47 UTC on 2 December, before threshold fitting and with zero held-out observations. The two calibration pairs remain missing. Both source changes retain their original assignments. Every policy-eligible reached pair and every fresh audit must pass the original observation checks. An additional unavailable pair requires its own reference and failure evidence. The threshold fit uses only the learning and calibration splits. [Prospective amendment and checkpoint hashes](completeness_amendment.json)

Held-out collection subsequently completed all 2,391 selectable reached pairs and all 11 fresh audits. One further `WF4-01` pair remained missing after three terminal errors on `g_paramdesc_route_to_agent_4`. Its source stayed in the comparison. [Final results and accounting](report.md)

## Fitting costs

| Source of usage | Tokens |
|---|---:|
| Valid reached and fresh audit observations | 59,867,218 |
| Four responses returned during the interrupted worker launch | 8,147 |
| Responses returned before the six later workflow errors | 180,738 |
| **Total usage returned to the fitting clients** | **60,056,103** |
| Additional tokens counted by the engine on six HTTP 500 responses | 15,675 |
| **Total fitting tokens in the engine's completed-request counters** | **60,071,778** |

Six attempts were interrupted during the original worker launch. Four model responses returned before interruption and none yielded a valid observation. The workers resumed from checkpoints on the original 16 shard assignments, with staggered starts and one numerical-library thread per process.

The same server start had already spent 10,912,254 tokens on 6,072 reference-control responses. The fitting checkpoints account for 31,990 more successful responses, the interrupted launch for four, and the six invalid workflows for 108. Together they account for every one of the server's 38,174 successful responses.

The server also logged six HTTP 500 responses. Across all finished requests, its counters recorded 70,984,032 tokens. The six errors returned no usage for their final request. The two isolated retries measured 2,610 and 2,615 additional engine tokens respectively. Only the aggregate of 15,675 is measured directly across all six failed responses. Work cancelled before an engine request finished falls outside this accounting. [Cost reconciliation and source hashes](fitting_evidence.json)
