# TRACE-Eval and the SDD layer: a study guide

Follow one publishing request from its recorded trace to a verdict on a code change. The walk-through
ends at the implementation files you would modify to add a checker. If *clause*, *template* or *rung* is
unfamiliar, start with the [SDD reference](SDD_GUIDE.md).

## 1. What is in the repository

ContentOps is the application. The testbed runs and changes copies of it. Test selection and spec-driven
development both use the same recorded traces and controlled changes. [Application overview](CONTENTOPS.md)

### 1.1 One run, end to end

Replay PUB-01 from the `trace-eval/` directory and save its trace.

```bash
traceeval run --test PUB-01 --backend replay --otel trace.json
```

Open the three inputs in order. The [case](../traceeval/catalog/tests/publishing.yaml) names the user,
page and expected outcome. The [publishing skill](../traceeval/sut/skills/publishing-workflow/SKILL.md)
sets out the procedure the model reads. The [dispatcher](../traceeval/sut/harness/dispatcher.py) governs and
records the tool calls it actually makes. Compare the procedure with the spans in `trace.json`.

![Sequence of calls and recorded events in the PUB-01 publishing run.](figures/guide_2_run.png)

### 1.2 What the SDD layer reuses

The executor and catalog supply test runs. The recorder and coverage data identify which agents, skills,
tools, settings and functions each run touched. For a PR, the mutation machinery edits a copy of the
application. Its change set and the baseline traces select the regression cases.

## 2. How SDD connects to it

### 2.1 Conceptually

The product model combines facts from source with observed dependencies. Given a tool, it can locate an
adapter and its services or find cases that called it. Other queries find page-status transitions and the
write tools a skill uses. The same model helps prepare a coding brief and resolve clauses about the PR.
The demo supplies the edits a coding agent would otherwise have to generate. [Product model](../traceeval/spec/product.py)

### 2.2 What happens when `traceeval sdd` runs

![The reviewed OpenSpec file and baseline inform the agent brief. Clause checks and regression cases on the changed application determine the reported verdict.](figures/guide_4_pipeline.png)

Each changed copy is loaded under a fresh module name. Compare `evaluate_pr`, which derives the verdict
from checks, with `run_demo`, which compares it with the expectation stored for that PR.
[Runner](../traceeval/spec/runner.py) · [Diagram source](diagrams/guide_4_pipeline.mmd)

### 2.3 Design decisions you will be asked about

A clause kind determines what counts as evidence. A proof covers the function's stated input domain.
A trace rule checks whether a recorded call obeyed the same requirement. Reusing the monitor on
other traces requires the event fields, run state and scope its expressions read. The worked example below
shows why those checks can disagree for the same edit.

## 3. The five examples

The [demo](SDD_DEMO.md#the-five-requests-one-of-each-kind-of-change) covers approval expiry, guarded
operations, link validation, SEO title length and idempotent retries. Use approval expiry to follow a
single requirement across several kinds of evidence.

### 3.1 FS-0101 in detail

The [spec](../openspec/specs/fs-0101-approval-validity/spec.md) requires an approval aged exactly 30 days
to remain valid. Compare the six edits in the [PR definitions](../traceeval/spec/prs.py) with their outcomes.

| Edit | Evidence that determines the verdict |
|---|---|
| `pr_correct` | `review_age_ok` reaches L5. All other checks pass. |
| `pr_no_lower_bound` | A future-dated approval yields a counterexample at age −1. |
| `pr_off_by_one` | The proof finds a counterexample at the upper bound. The 30-day PUB-01 example also fails. |
| `pr_in_adapter` | The contract cannot find the function in the service. Placement checks flag the edit and the monitor records an unapproved schedule in PUB-10. |
| `pr_unwired` | The function reaches L5. The monitor flags PUB-10 and the 45-day stale-approval scenario still publishes. |
| `pr_branchy` | The function passes its sampled tests. The proof backend cannot translate the branch, leaving an L2/L5 gap. |

All six pass their change-selected regression tests. The contract, examples, placement and trace clauses
explain the different verdicts. [Recorded evidence](sdd/report.md#fs-0101-an-editorial-approval-is-valid-for-30-days)

To follow the proof, open [the contract checker](../traceeval/spec/checks/contracts.py). It translates the
straight-line function into symbolic operations and asks Z3 for an input where `assume` holds and
`ensures` fails. For `review_age_ok`, the assumption is `max_age_days >= 1` and the desired result is
`0 <= age_days <= max_age_days`. An unsatisfiable query proves the contract within that domain.
A satisfying model supplies the failing input.

## 4. The code, in reading order

| Open | Look for |
|---|---|
| [Templates](../traceeval/spec/catalog.yaml) and [loader](../traceeval/spec/model.py) | How `use` and `with` become a `Clause` with an ID, text and required rung. |
| [Drafting](../traceeval/spec/draft.py) | How the command builds its prompt, validates the answer and writes a single OpenSpec Markdown draft. |
| [Product model](../traceeval/spec/product.py) and [check context](../traceeval/spec/context.py) | How queries use static facts and runs, and how the context supplies cases, expression helpers and cost accounting to checkers. |
| [Settings](../traceeval/spec/checks/settings.py), [examples](../traceeval/spec/checks/examples.py) and [placement](../traceeval/spec/checks/placement.py) | Config schema and values, scenario expectations (including `=expr`), and structural checks on functions, imports, literals and skills. |
| [Traces](../traceeval/spec/checks/traces.py) and [contracts](../traceeval/spec/checks/contracts.py) | `cases_in_scope`, ordering and coverage of events, Hypothesis counterexamples, symbolic proof, and behavioral properties over a set of cases. |
| [PR definitions](../traceeval/spec/prs.py), [runner](../traceeval/spec/runner.py) and [report](../traceeval/spec/report.py) | The edits made to a variant, the separate brief and evidence outputs, and how the report renders verdicts and costs. |
| [CLI](../traceeval/cli.py) and [tests](../tests/test_sdd.py) | The command entry point, expected demo verdicts and stronger requirement for an as-built spec to catch a changed behavior in its own clauses. |

To add a template of an existing kind, edit the catalog. For a new kind, also register it in `model.KINDS`
and [the checker registry](../traceeval/spec/checks/__init__.py). Add product queries to `ProductModel` and
expose expression helpers through `CheckContext.env` and the drafter's `HELPERS`. The current proof backend
enters through `contracts._prove`.

## 5. Suggested two to three hours

1. **30 min** — Replay PUB-01 (§1.1) and match the trace to the skill and dispatcher.
2. **30 min** — Read the [demo results](SDD_DEMO.md) and follow the six FS-0101 records (§3.1).
3. **60 min** — Follow §4 through the code. Then open the [retry spec](../openspec/specs/fs-0105-idempotent-retries/spec.md)
   next to the contract checker's behavioral `forall` implementation.
4. **30 min** — Trace one verdict from the clause through the checker to the report. Compare its
   evidence with the [prototype's open questions](SDD_DEMO.md#what-is-not-here-yet).
