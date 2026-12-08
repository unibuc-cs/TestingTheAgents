# TRACE-Eval

TRACE-Eval tests changes to LLM agent systems. It replays the original model answers on the changed application, then spends model tokens on tests that encounter a new request. The research question is how much that saves and which regressions an early stop can miss.

## How replay-first works

Suppose a publishing tool starts writing the wrong page status. If the agent never reads that status, every model request can still match the recording. The replay runs the **changed** tool and checks the final page, so it can catch the regression without calling the model. If the tool returns a different message to the agent, the next request changes. That test now needs a live answer.

```mermaid
flowchart TD
    A["Run one test on the changed app"] --> B{"Next event?"}
    B -->|Known request| C["Use the recorded answer"]
    C --> B
    B -->|New request| D["Mark the test as reached"]
    B -->|Test finishes| E["Score the changed state and trace"]
```

A test reveals a regression when it passed on the original app and fails on the changed copy. A failure found in replay can settle the check immediately. Otherwise, the selector orders the eligible reached tests. Running out of budget before reaching a verdict leaves the check inconclusive.

The recording keys a model answer by the full request, including the conversation, tool results, offered tools and decoding settings. A replayed outcome can stand in for a live run when the serving setup repeats answers to identical requests (**R**) and the application behaves deterministically given those answers (**D**). Serving controls and fresh audits check these assumptions on observed runs. [Method and controls](docs/RESEARCH_PLAN.md#33-replay-first)

## The pieces, and how they fit

The application, ContentOps, has an orchestrator and ten specialist agents. Its catalog covers 180 tests, from an individual tool call to a multi-agent publishing workflow. A baseline recording keeps model answers, traces, pass rates and token costs. For each change, the selector can use that baseline, the diff and compatible past changes. The changed copy's recorded outcomes are reserved for scoring the selection offline. The same selection logic drives a live check. [Application](docs/CONTENTOPS.md) · [Test catalog](traceeval/catalog/) · [Strategies](traceeval/selection/)

## Run it

In a Python 3.12 environment, install the development dependencies and run the offline suite. It uses the committed Gemma recording. Cases that need additional model answers may skip.

```bash
pip install -e ".[dev]"
pytest -q
```

To check a change live, first record the original application with the chosen model and serving settings. Here `runs/gemma8` is that recording and `0.2` allows a fifth of the full suite's token cost.

```bash
traceeval check skill_routing_drop_approval --history runs/gemma8 --budget 0.2
```

The same command accepts a path to an edited copy of the app. The check ends at the first failure, once every reached test has passed, or at the budget, which leaves it inconclusive. `--miss-rate 0.1` also allows an earlier clean verdict, at a threshold fitted on the recording's past regressions; `--floor` then requires coverage first. Use `--confirm` to repeat a live failure and `--keep-going` to list every failure, not only the first. [When a test fails](docs/USER_GUIDE.md#when-a-test-fails) · [Stopping options](docs/USER_GUIDE.md#when-the-method-says-clean) · [Recording instructions](docs/EXPERIMENT.md) · [Batch failure isolation](docs/USER_GUIDE.md#batch-failure-isolation) · [Refreshing a baseline](docs/USER_GUIDE.md#9-rolling-baselines-and-repeatability-audits)

## Main results

On the 43 hand-written changes in Gemma's exact-serving recording, **30 changes caused a regression**. With no budget limit, ordering the reached tests and stopping at the first failure caught all 30 for **4.8–6.1%** of full-suite tokens per change. Running the whole suite through the answer cache cost **12.8%** on the same recording. [Comparison across serving setups](docs/RESEARCH_PLAN.md#52-replay-first)

An early clean verdict is off by default because it can call a regression clean. On the held-out **GPT-OSS workload**, only checks without one caught every regression. Of 68 held-out changes, 44 regressed. The figures below apply at every tested budget from 20% of a suite through unlimited.

| Early clean stopping | Regressions caught | Mean live tokens per change |
|---|---:|---:|
| Disabled (the default) | 44 / 44 | 55,188 |
| Calibrated by change group | 40 / 44 | 52,347 |
| Fixed threshold of 0.05 | 39 / 44 | 49,887 |

Every policy-eligible pair and fresh audit had valid observations. Three pairs on the baseline-failing `WF4-01` workflow are documented as missing. [Held-out comparison](docs/results/gptoss_stopping/report.md) · [Completeness amendment](docs/results/gptoss_stopping/collection.md)

Across the stopping studies, an early clean verdict paid off where a clean change reaches many tests: it cut the cost of clearing Gemma's hand-written changes from 37.0% to 15.3% of a suite, missing none of 25 regressions. On the GPT-OSS changes it saved 3% of that cost. [All stopping studies](docs/RESEARCH_PLAN.md#54-stopping-with-a-bounded-miss-rate-and-a-failure-confirmed)

For Qwen, generated changes, larger batches and the cost of refreshing the next day's baseline, see the [study index](docs/README.md#recordings-and-results). The [paper](docs/paper/main.pdf) covers the findings and limitations. The [roadmap](TODO.md) gives the next experiment.

## Built for the Adobe Team

The ContentOps workflows exercise requirements from the Adobe Experience Manager team, including release-blocking properties, multi-agent approvals and matching a limited test budget to a day's changes. [Requirements and implementation](docs/AEM_ALIGNMENT.md) · [Walkthrough](docs/DEMO.md)

## Spec-driven development on the same testbed

`traceeval sdd --workdir runs/sdd` checks 25 example pull requests against five change specifications and reports which clauses passed, failed or lacked the required evidence. [SDD guide](docs/SDD_GUIDE.md) · [Worked examples](docs/SDD_DEMO.md) · [Documentation index](docs/README.md)
