# TRACE-Eval roadmap

## Next, in this order

1. **Run the tau2-bench airline pilot.** First reproduce one unchanged task's agent and user conversations and reward. The pilot design and open measurement questions are in [§4](#4-more-evidence-gpu).
2. **Prepare the paper for submission.** Choose the venue and page limit, then trim the draft and prepare the appropriate author and partner disclosures. See [§6](#6-the-paper-and-the-documents).

The completed GPT-OSS study supports disabling early clean stopping, and `traceeval check` now has none unless `--miss-rate` is set. The [stopping studies side by side](docs/RESEARCH_PLAN.md#54-stopping-with-a-bounded-miss-rate-and-a-failure-confirmed) give the cost and detection trade-off. The [study index](docs/README.md#recordings-and-results) links the reports and evidence.

## 1. Fair tables (replay only): done

Strategies share the same eligibility and first-failure rules. The evaluation reports detection against tokens spent, intervals over changes, stop reasons and one fault per change for APFD. Training excludes the change being evaluated and its batch members. [Evaluation protocol](docs/RESEARCH_PLAN.md#44-protocol-and-metrics)

## 2. Replay-first in the testbed: done

Each recording has its own cassette. `traceeval replay-first` identifies which tests diverge and how much of each test replays. `traceeval check` uses that information to run the reached tests live within budget. [Replay-first method](docs/RESEARCH_PLAN.md#33-replay-first)

## 3. Recording and measurement fixes: done

The `gemma8` recording incorporates manifest and empty-change controls, model-visible dependencies, explicit missing observations and positive checks for refusals. [Measurement probes](scripts/analysis/probes/) · [Gemma report](docs/results/gemma8/report.md)

Two measurement issues remain open.

- [ ] Improve line attribution for an edited function default or a continuation line. These edits currently link by function only. Examples 8 and 9 in `probe_changeset.py` reproduce the gap. None of the 43 hand-written changes exercises it.
- [ ] Give the generic baseline and mutant recorder the external model-request limit already used by live checks, isolation and the GPT-OSS study (128 per observation). A looping change, `g_condnot_llm_openai_9`, remains unrecorded. Hitting the guard must leave the observation invalid.

## 4. More evidence (GPU)

### Airline pilot

The second application is tau2-bench's 50-task airline domain. The pilot is scoped and has yet to run.

1. Pin the version. Record the agent and simulated user through `tau2.utils.llm_utils._generate_once` using the local model for both roles. Normalize server-generated tool-call IDs and check repeatability under the chosen prefix-cache settings.
2. Start with one unchanged task that passes. Repeat it with fresh model calls, then replay both conversations and compare the reward. Use the original tools to build the expected database state, and `--communicate-scorer substring` to evaluate the agent's answer. Verify both checks before collecting changed runs.
3. Try one policy edit, one change to tool behavior and a benign control. The policy and all 14 tool schemas appear in every agent request, so editing that text should cause first-call divergence throughout the suite. A tool implementation edit can reach only the tasks that exercise it.
4. If the pilot reproduces the controls, expand to the planned 12 changes (six policy edits, four tool-code edits and two benign controls). Include the unchanged-agent baseline in the comparison. In the scoped benchmark, 24 of 50 tasks already pass when the agent takes no action. The local model's pass rate still needs measurement.

### Other open experiments

- [ ] Evaluate model updates as changes without a source diff. The three recorded baselines give six directed comparisons in `model_updates.py`.
- [ ] Complete the live batch demo for all three models. The demo cassettes lack answers for some selected tests.
- [ ] Evaluate real skill revisions alongside generated changes.
- [ ] Record Qwen4 in the exact setup again once vLLM's batch-invariant mode serves its linear-attention (GDN) layers. Until then its answers vary from run to run ([experiment guide §3](docs/EXPERIMENT.md#3-where-the-models-run)), and the replay-first results keep Qwen3.8.

Completed runs cover hand-written and generated changes on Gemma and Qwen, restarts and exact serving, live checks and sampled replay audits, batches, both GPT-OSS comparisons and Qwen4 in the exact setup. [Recordings and results](docs/README.md#recordings-and-results)

## 5. The method: stopping on the diverged tests

The method fits a stopping threshold per change group and supports live failure confirmation. A live check uses the threshold only with `--miss-rate`: by default it gives no early clean verdict. Using posterior odds relative to the prior did not improve group calibration. Training only on reached tests made clean verdicts more expensive. Replayed passes stay out of the posterior because the sensitivity floor would let enough free passes trigger an early stop. [Stopping study and ablations](docs/RESEARCH_PLAN.md#54-stopping-with-a-bounded-miss-rate-and-a-failure-confirmed)

- [ ] For serving setups with varying answers, test whether a case's pass rate has fallen relative to the noise floor measured on the unchanged application.

## 6. The paper and the documents

The [paper](docs/paper/main.pdf) reports the experiments. The [short summary](docs/summary/summary.pdf) explains the method for colleagues.

- [ ] Select the venue and page limit. Decide which strategy details and constants belong in the appendix.
- [ ] Obtain the Adobe Team's agreement to being named and prepare an anonymous version for double-blind review if needed.

## 7. With the Adobe Team

- [ ] Establish whether their nightly history includes replayable model and tool answers, what miss rate they can accept for a clean verdict, whether to count model updates as changes, and how often a change touches a prompt shared by every test. Ask whether the evaluation can run on aggregated history.
- The prototype covers budgeted selection, workflows, mandatory properties and batches. Re-planning (branch `replanning`), the eleven-dimension coverage report, detailed OpenTelemetry events and model-drafted properties are outside the paper. [Requirements and open decisions](docs/AEM_ALIGNMENT.md)

## 8. Housekeeping

- [ ] Add a `LICENSE` file consistent with `pyproject.toml` and a CI job for `pytest` and `ruff`.
- [ ] Move the GPU server address and login out of the experiment guide and `scripts/gpu_remote.sh`.
- [ ] When the application next needs new recordings, update the two “selectors” comments in `harness/dispatcher.py` to “strategies”. Preserve `# edits invalidate approvals` in `services/repository.py`, which the `code_edit_keeps_review` mutation uses as an anchor.

## 9. A day of changelists

The daily workflow is implemented for catalog batches. Each step has a guide or a measured comparison.

| Step | What it establishes |
|---|---|
| 1. Replay each changelist and the merged day | The [member-to-test map](docs/results/gemma8_batches/culprits.md) identifies the tests reached by each member and the members that replay completely. |
| 2. Choose a coverage floor | A [greedy cover](docs/USER_GUIDE.md#the-coverage-floor) uses tests already settled by replay and picks reached tests for the remaining changed components and affected mandatory properties. |
| 3. Check the batch | `--miss-rate 0.1 --floor` combines the adaptive order with a compatible threshold. If the budget prevents the floor from being met, the check is inconclusive. |
| 4. Isolate a failure | `--isolate --confirm` uses the replay suspects to prioritize probes. A diagnosis needs a reproducing member or combination, verified under individual removals. The isolation budget is separate. [Live isolation study](docs/results/gemma8_batches/isolation_live.md) |
| 5. Refresh overnight | Replay the final accepted source, record missing answers and audit a sample with fresh calls. A qualifying generation becomes active atomically. The previous baseline stays available if the audit fails. [Refresh guide](docs/USER_GUIDE.md#9-rolling-baselines-and-repeatability-audits) · [Two-day comparison](docs/results/refresh_live/report.md) |

The [larger-batch comparison](docs/results/scalability/report.md) tests exact, factorized and changelist-grouped inference. The [controlled calibration study](docs/results/sparse_batches/report.md) adds held-out batches with passing controls. The exact eight-component method remains the default.

- [ ] Supply a member manifest for arbitrary Git changelists so their failures can be isolated.
- [ ] Validate stopping on representative production batches and on compatible evidence after baseline refresh. Keep learning, calibration and evaluation separate. The synthetic held-out batches include a shift in prose families, so their nominal 10% target does not establish a production bound.

## Parked: the spec-driven development layer

The [probes](scripts/analysis/sdd/) identify four limits to address before extending assurance claims. Solver translation handles only comparisons and conjunctions soundly. A proof can cover a function the application never calls. Placement checks can accept unused code, and a trace clause can pass without an observed run.
