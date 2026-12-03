# By what you want to do

| you want to                                                                                                                                              | read |
|----------------------------------------------------------------------------------------------------------------------------------------------------------|---|
| understand the goals, the pieces and the main results                                                                                                    | [README](../README.md) |
| a short summary for colleagues: replay-first, scalable ordering, batch isolation and audited refresh, without results                                     | [summary/summary.pdf](summary/summary.pdf) |
| the full paper, including the 43-change GPT-OSS comparison, the held-out stopping study, scalable ordering, live isolation and rolling baselines | [paper/main.pdf](paper/main.pdf) |
| see the application the tests exercise: its users, agents, skills, tools and rules                                                                       | [CONTENTOPS.md](CONTENTOPS.md) |
| Adobe's platform, what the Adobe Team asked for, the features built for it, the next steps                                                                 | [AEM_ALIGNMENT.md](AEM_ALIGNMENT.md) |
| the research: the problem, the abstractions, the methods, the results, the take-aways, the roadmap                                                       | [RESEARCH_PLAN.md](RESEARCH_PLAN.md) |
| work in the repository: the vocabulary, how to read a report, how the method weighs a test, the controlled changes, how to add a test, a change or a strategy | [USER_GUIDE.md](USER_GUIDE.md) |
| record with a model: a local GPU server, the commands, recording and replay, what the recordings show, what the models get wrong                         | [EXPERIMENT.md](EXPERIMENT.md) |
| give or follow the demo for the Adobe Team, command by command                                                                                             | [DEMO.md](DEMO.md) |
| the full results of a recording: tables and figures                                                                                                      | [Gemma](results/gemma8/report.md), the main results the README quotes; [Qwen with exact serving](results/qwen8_exact/report.md); [GPT-OSS](results/gptoss8_exact/report.md) |
| GPT-OSS's original current-application controls across two server starts | [results/gptoss8_exact/repeatability.md](results/gptoss8_exact/repeatability.md) and its adjacent `evidence.json`; the later incompatible-start audit is described in [RESEARCH_PLAN.md](RESEARCH_PLAN.md) §5.8 |
| GPT-OSS's frozen 43-change comparison, including the default clean-stop misses | [report](results/gptoss8_exact/report.md) and [comparison evidence](results/gptoss8_exact/comparison_evidence.json) |
| the fresh reference for GPT-OSS stopping calibration and the excluded second-endpoint controls | [reference controls](results/gptoss_stopping/repeatability.md), [reference evidence](results/gptoss_stopping/reference_evidence.json) and [serving diagnostics](results/gptoss_stopping/serving_diagnostics.json) |
| the three GPT-OSS stopping policies on 68 held-out changes, including false clean verdicts, budget exhaustion and live tokens | [held-out comparison](results/gptoss_stopping/report.md), [policy evidence](results/gptoss_stopping/evidence.json) and [fitting checkpoint and amendment](results/gptoss_stopping/collection.md) |
| spec-driven development: what a spec is, how a pull request is judged against it, the assurance rungs                                                    | [SDD_GUIDE.md](SDD_GUIDE.md), then [SDD_DEMO.md](SDD_DEMO.md) for the results and [sdd/report.md](sdd/report.md) for the full report |
| read the code of the spec-driven development layer, with diagrams, in two to three hours                                                                 | [STUDY_GUIDE.md](STUDY_GUIDE.md) |
| the literature, the references and the paper                                                                                                             | [related_work.md](related_work.md), [REFERENCES.md](REFERENCES.md), `paper/main.tex` (build with `latexmk -pdf main`) |
| the plan the work follows, and the offline checks of the results behind it                                                                               | [TODO.md](../TODO.md), [scripts/analysis/README.md](../scripts/analysis/README.md) |

## Reading order

Each document uses only what the ones before it define, so a first reading goes top to bottom. The spec-driven
development documents and the literature branch off the main line.

```mermaid
flowchart TD
    R["README<br/>the question, the pieces, the results"] --> A["CONTENTOPS.md<br/>the application under test"]
    A --> U["USER_GUIDE.md<br/>vocabulary, the report, the method's weights,<br/>the changes, how to extend"]
    U --> X["EXPERIMENT.md<br/>the models, a local GPU server, recording and replay"]
    X --> P["RESEARCH_PLAN.md<br/>problem, abstractions, methods, results,<br/>take-aways, roadmap"]
    P --> M["AEM_ALIGNMENT.md<br/>what the Adobe Team asked for,<br/>and the features built for it"]
    M --> D["DEMO.md<br/>the walkthrough for the Adobe Team"]
    X --> S["SDD_GUIDE.md, SDD_DEMO.md, STUDY_GUIDE.md<br/>spec-driven development, the add-on"]
    P --> W["related_work.md, REFERENCES.md, paper/<br/>the literature and the paper"]
```

## What else is in this folder

- `results/`: one folder per recording, each with the report and its figures. `gemma8` is the recording of the
  current app, with the replay-first section ([RESEARCH_PLAN.md](RESEARCH_PLAN.md) §5.2), and beside its report:
  - `gemma8/second_recording.md`: its changed copies recorded again under another start of the server, and what
    a reached test costs when the cassette answers every request it knows;
  - `gemma8/live_checks.md`: `traceeval check` live on each of the 43 changes, against the evaluator.

  `gemma8_exact` is the same app and changes recorded with the server set so that every answer repeats, and
  `qwen8` is Qwen's recording of them, one test at a time ([RESEARCH_PLAN.md](RESEARCH_PLAN.md) §5.2).
  `qwen8_exact` is Qwen's with every answer repeating, and `qwen8_gen` its generated changes, with
  `stopping.md`, `live_checks_miss_rate.md` and `stand_ins_live.md` as for Gemma (§5.3, §5.4).
  `gptoss8_exact/repeatability.md` reports three full passes for a reference, a same-start control and a restart
  control on the current application. All 1,620 observations agree on answers and outcomes. Its separate
  `report.md` and `comparison_evidence.json` complete the 43-change comparison: 4,218 fresh observations,
  6,334 replay stand-ins, 27 observed regressions and three incorrect clean verdicts from default Bayesian
  stopping. GPT-OSS-specific stopping calibration remains open (§5.8).
  `gemma8_batches` adds 23 batches of changes beside them, with `batches.md`: every batch, replayed, evaluated and
  checked live, and `culprits.md`: the members' own replays, which tests each reaches and the suspects of each
  batch failure among them (§5.5).

  `refresh_live/report.md` measures two accepted baseline versions for Gemma and Qwen against full fresh
  recordings, including the cost of repeatability audits, with the audited observations in `evidence.json`.

  `scalability/report.md` compares exact, all-component and changelist-grouped inference, with held-out
  calibration, capacity measurements and the larger-batch GPU recording in adjacent `evidence.json`.

  `sparse_batches/report.md` follows with 48 controlled batches per model, including passing controls and
  single-fault candidates. It reports separately fitted thresholds, held-out detection and clean-check costs,
  the Qwen factorized early-stop miss, and fresh audits; `evidence.json` retains the validated observations.

  `gemma8_gen` is the recording of the changes generated from the app ([RESEARCH_PLAN.md](RESEARCH_PLAN.md) §5.3),
  evaluated on the half the strategies did not learn from, and beside its report:
  - `gemma8_gen/stopping.md`: the full tables of the stopping rule with a bounded miss rate (§5.4);
  - `gemma8_gen/live_checks_miss_rate.md`: `traceeval check --miss-rate` live on each of the 43 changes;
  - `gemma8_gen/stand_ins_live.md`: a sample of the pairs the recording took from the replay, run live.

  `gemma7`, `qwen7` and `gptoss7` are of the app before the fixes of [TODO.md](../TODO.md) §3, with their
  follow-up experiments:
  - `gemma7/live_vs_replay.md`: the method run live, without the replay phase, against the evaluator;
  - `gemma7/false_alarm_one_at_a_time.md`: the change behind the one live false alarm, recorded one test at a time;
  - `gemma7/noise_floor.md`: the empty change recorded fifteen times, against the number of runs;
  - `gemma7/batch_invariant.md`: why Gemma 4 cannot be served in vLLM's batch-invariant mode;
  - `gemma7/second_recording.md`: the whole experiment recorded a second time, on other GPUs, against
    `runs/gemma7`;
  - `qwen7/one_at_a_time.md`: Qwen's empty change recorded one test at a time, against its batched recording;
  - `qwen7/noise_floor.md`: the same change recorded fifteen times in batches, against the number of runs;
  - `gptoss7/one_at_a_time.md`: gpt-oss's empty change recorded one test at a time, against its baseline and its
    batched recording.
- `sdd/`: the spec-driven development report, its figures, and a spec drafted by Qwen from a change request, with
  its answer.
- `properties/draft_qwen/`: the catalog of properties as Qwen drafted it from the requirements, with the model's
  answers, so the draft can be replayed without a GPU.
- `diagrams/` and `figures/`: the Mermaid sources and the rendered images the guides use.
- `paper/`: the LaTeX paper, its bibliography and the overview figure; includes scalable ordering and its calibration study, live isolation and rolling baselines.
- `summary/`: replay-first, scalable ordering, batch isolation and audited baseline refresh in LaTeX and PDF, general and without results.
- `papers/`: a copy of a paper the related work cites (SABER, arXiv 2512.07850).
- `experiments/`: the author's working files, not part of the testbed.
