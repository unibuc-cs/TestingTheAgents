# TRACE-Eval documentation

For a first read, start with the [project overview](../README.md). The [short illustrated summary](summary/summary.pdf) explains the method. The [full paper](paper/main.pdf) includes the experiments and their limitations.

## Reading order

| What you want to do | Where to start |
|---|---|
| Understand the agents, tools and workflows under test | [ContentOps](CONTENTOPS.md) |
| Check a change, interpret a verdict or extend the testbed | [User guide](USER_GUIDE.md) |
| Set up a model server and make a recording | [Experiment guide](EXPERIMENT.md) |
| Find a research question, method or result | [Research and implementation plan](RESEARCH_PLAN.md) |
| Reproduce an analysis or choose the next experiment | [Analysis scripts](../scripts/analysis/README.md) · [Roadmap](../TODO.md) |
| Relate the prototype to Adobe Experience Manager | [Team requirements](AEM_ALIGNMENT.md) · [Demo walkthrough](DEMO.md) |
| Understand the spec-driven development prototype | [Clause types and evidence](SDD_GUIDE.md) · [Demo cases](SDD_DEMO.md) · [Code walkthrough](STUDY_GUIDE.md) · [Full demo report](sdd/report.md) |
| Try a small property-based testing example | [Discount calculator from request to tests](../kiro-tests/demo_kiro_workflow.md) |
| Trace the method to the literature | [Related work](related_work.md) · [References](REFERENCES.md) |

## Recordings and results

Choose a report by the comparison you want to make. Model, serving conditions and change population matter when interpreting costs and misses.

| Comparison | Reports and supporting evidence |
|---|---|
| Hand-written changes on ContentOps | [Gemma](results/gemma8/report.md) · [Gemma live checks](results/gemma8/live_checks.md) · [Qwen](results/qwen8/report.md) |
| Serving repeatability | [Gemma across server starts](results/gemma8/second_recording.md) · [Gemma exact serving](results/gemma8_exact/report.md) · [Qwen exact serving](results/qwen8_exact/report.md) · [Qwen4 exact serving](results/qwen4_exact/report.md) |
| Generated changes and stop thresholds | [Gemma](results/gemma8_gen/report.md) · [Qwen](results/qwen8_gen/report.md) · [Live checks of replayed outcomes](results/gemma8_gen/stand_ins_live.md) |
| GPT-OSS on 43 hand-written changes | [Reference controls](results/gptoss8_exact/repeatability.md) · [Comparison](results/gptoss8_exact/report.md) · [Evidence](results/gptoss8_exact/comparison_evidence.json) |
| What an early clean verdict saves and misses | [The studies side by side](RESEARCH_PLAN.md#54-stopping-with-a-bounded-miss-rate-and-a-failure-confirmed) · [Gemma](results/gemma8_gen/stopping.md) · [Qwen](results/qwen8_gen/stopping.md) · [Sparse batches](results/sparse_batches/report.md) |
| GPT-OSS stopping on 68 held-out changes | [Policy comparison](results/gptoss_stopping/report.md) · [Evidence](results/gptoss_stopping/evidence.json) · [Fitting checkpoint and amendment](results/gptoss_stopping/collection.md) |
| Serving controls for the held-out study | [Fresh reference](results/gptoss_stopping/repeatability.md) · [Reference evidence](results/gptoss_stopping/reference_evidence.json) · [Serving diagnostics](results/gptoss_stopping/serving_diagnostics.json) |
| Checking a day's batch and isolating a failure | [Batches](results/gemma8_batches/batches.md) · [Replay suspects](results/gemma8_batches/culprits.md) · [Live isolation](results/gemma8_batches/isolation_live.md) |
| Ordering and calibrating larger batches | [All-component and grouped methods](results/scalability/report.md) · [Held-out calibration](results/sparse_batches/report.md) |
| Reusing and auditing the next day's baseline | [Two-day refresh against full fresh recordings](results/refresh_live/report.md) |

The earlier [Gemma](results/gemma7/), [Qwen](results/qwen7/) and [GPT-OSS](results/gptoss7/) recordings predate the measurement fixes in the roadmap. Their directories include follow-up studies of serving variation.

## What else is in this folder

- The [paper source](paper/main.tex) and [summary source](summary/summary.tex) build with LaTeX.
- The [property draft](properties/draft_qwen/) and [specification draft](sdd/draft_example/) include saved model responses for offline replay.
- [Diagram sources](diagrams/) and [rendered figures](figures/) support the guides. [Papers](papers/) holds reference material. [Experiments](experiments/) contains working files.
