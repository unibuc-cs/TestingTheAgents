# GPT-OSS repeatability across server starts

The unchanged current application is recorded in three phases: a reference, a same-start control, and a control after restarting the server. Each phase makes three sequential passes over all 180 tests. Every request is fresh; client answer caches, prefix caching and automatic HTTP retries are disabled. One GPT-OSS-120B copy spans fmi0 GPUs 0 and 1, with vLLM 0.31.0, tensor parallelism 2, seed 0, 32,768-token context and a 4,096-token response limit. The agents and judge use the same model.

Answer comparison uses application-visible text and tool names/arguments. Generated tool-call IDs are normalized in request keys and excluded from answer equality; usage and hidden reasoning are not compared. Unknown requests after conversation divergence are counted separately. Invalid runs are retained, and a test missing any planned valid observation receives no majority label.

| Phase | Valid runs | Majority failing tests | Tests with varying outcomes | Requests | Known / different answers | Novel requests | Paid tokens |
|---|---:|---:|---:|---:|---:|---:|---:|
| baseline | 540 / 540 | 27 | 0 | 3075 | n/a | n/a | 5,538,231 |
| same_start | 540 / 540 | 27 | 0 | 3075 | 3075 / 0 | 0 | 5,538,231 |
| restart | 540 / 540 | 27 | 0 | 3075 | 3075 / 0 | 0 | 5,538,231 |

**baseline:** 0 of 913 distinct request keys receive multiple answers within this phase. Majority flips against the reference: 0 (none). Differences in pass/fail, classification or failed checks: 0. Tests with invalid observations: none.

**same_start:** 0 of 913 distinct request keys receive multiple answers within this phase. Majority flips against the reference: 0 (none). Differences in pass/fail, classification or failed checks: 0. Tests with invalid observations: none.

**restart:** 0 of 913 distinct request keys receive multiple answers within this phase. Majority flips against the reference: 0 (none). Differences in pass/fail, classification or failed checks: 0. Tests with invalid observations: none.

**Assessment:** All planned observations agree on application-visible answers and test outcomes. The frozen 43-change comparison can proceed under these measured settings.

Agreement is evidence for this application, request set and serving configuration, not a guarantee for future requests. Any observed answer variation violates the exact-replay assumption on those requests even when test outcomes agree. The previous GPT-OSS study used an older application and different serving settings; this is a fresh comparison, not a paired attribution of the effect of prefix caching. Raw observations, answer alternatives, costs and phase identities remain under `runs/gptoss8_exact`.
