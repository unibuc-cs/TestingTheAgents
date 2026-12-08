# Spec-driven development in TRACE-Eval

Use this reference to write a ContentOps spec and interpret the evidence for a pull request.
For observed results, read the [five-request demo](SDD_DEMO.md). For implementation details, use the
[code walk-through](STUDY_GUIDE.md).

## 1. The idea

“An approval expires after 30 days” expresses intent. To check a proposed implementation, the owner also
specifies what the age function must return, which service owns it, and what should happen when a stale page
is published. Each of these statements is a **clause**. Its kind selects a checker. The checker returns evidence,
such as a counterexample, a misplaced function or a trace of a publish that should have been refused.

![A person reviews the model's draft, then the runner checks the confirmed spec against a changed application and writes the evidence.](figures/sdd_1_loop.svg)

## 2. A spec file

Feature specs live in `openspec/specs/<capability>/spec.md`. Each has an `FS` identifier, a purpose,
requirements and scenarios. Each executable scenario contains exactly one fenced `yaml clause` block.
For example, the SEO title request checks both the allowed range and the new value of a setting.
[Complete FS-0104 spec](../openspec/specs/fs-0104-seo-title-limit/spec.md)

````markdown
#### Scenario: The configured limit is valid

- **WHEN** the platform configuration is checked
- **THEN** `seo.max_title_length` is an integer between 10 and 120 with the value 70

```yaml clause
use: setting_in_range
with: {key: seo.max_title_length, min: 10, max: 120, value: 70}
```
````

`openspec validate --specs --strict` checks the document structure. The TRACE-Eval loader reads the title,
purpose and clause blocks in document order. It expands `use` and `with` through the catalog, generates an ID
(here `setting_in_range:seo.max_title_length`) and selects the checker. The owner reviews the WHEN/THEN prose
against the clause. An optional `require` field overrides the template's default evidence level.
[Loader](../traceeval/spec/model.py) · [Required and achieved levels](#5-rungs-achieved-vs-required)

## 3. The catalog of clause templates

Choose a template by the question the PR needs to answer. The catalog specifies each template's slots, types,
expansion, plain-language reading and default rung. Keep it open when authoring a clause.
[Template definitions](../traceeval/spec/catalog.yaml)

| Kind | What to check | Templates |
|---|---|---|
| Setting | A config value's range, exact value or required members | `setting_in_range`, `setting_equals`, `setting_contains` |
| Contract | A function's postcondition under stated assumptions, or an outcome across a set or range | `function_contract`, `property_over_set`, `property_over_range` |
| Trace | Successful or prohibited calls, audit entries, or a required earlier event for the same object | `always_on_calls`, `never_on_calls`, `always_in_audit`, `precedes_in_audit` |
| Example | One case with a specified outcome, optionally with a different context, starting fixture or fault profile | `scenario` |
| Placement | The location of a function, import, name or literal, the order of skill steps, or wording in skill prose | `function_in_layer`, `forbid_import_in`, `forbid_name_in`, `forbid_literal_in`, `skill_step_order`, `skill_states` |

The **product model** connects clause slots to actual files, functions, tools, skills, configuration and recorded
cases. Identify a function as `file.py::name`. A case can be a catalog ID or an inline request with an agent
and context. A set can be a literal list, `write_tools`, `catalog_cases` or `{skill_write_tools: <skill>}`.
For trace rules, `must_cover_except` can expose paths missing from the rule's coverage.
[Product-model queries](../traceeval/spec/product.py)

In `where` or `ensures`, use `event` for the current call or audit entry and `run` for its run.
For instance, `approval_age(run, event.args.page_id)` can be compared with a bound read by `config(...)`.
Other helpers cover audit counts, token ownership, case selection, fixture data and baseline runs.
[Expression helpers](../traceeval/spec/context.py) · [Worked function contract](figures/sdd_2_clause.svg)

## 4. How a spec gets written: model drafts, person confirms

The drafting command gives the model the request, clause catalog and a product-model extract. It includes
registered tools and their services, configuration values, skills and their tools, page-status transitions and
catalog cases. The answer supplies the title, intent and template choices with their slot values.

```bash
traceeval sdd draft --request request.md --id FS-0106 --save-response answer.json
traceeval sdd draft --request request.md --id FS-0106 --replay answer.json
```

The first command calls the configured model and saves its response. The second reproduces the draft offline.
The writer expands the clauses and records dropped or invalid entries. A request may introduce a new function
or key, so its absence from today's application is a note. An unknown tool or a malformed slot is an error.

In the saved Qwen example, the proposed config key and function both earn notes. The contract's input
declaration earns an error because it must map names to types. Review these messages, fix the clauses,
edit the prose and required rungs, then rename the reviewed `spec.draft.md` to `spec.md`.
[Request](sdd/draft_example/request.md) · [Saved response](sdd/draft_example/answer.json) · [Draft with validation messages](sdd/draft_example/spec.draft.md)

## 5. Rungs: achieved vs required

The **required rung** is the level of assurance the owner asks for. The **achieved rung** records what
a checker established for this change.

| Rung | Evidence |
|---|---|
| L0 reviewed | A person reviewed the intent. |
| L1 example-tested | One scenario ended as expected. |
| L2 property-tested | A property held on sampled inputs or across the enumerated set. |
| L3 monitored | The rule held on the recorded runs in scope. |
| L4 statically checked | A configuration or structural check held on the artifact. |
| L5 proven | Z3 found no input in the contract's stated domain that violates the postcondition. |

For FS-0101, an implementation with an `if` passed 300 examples. The proof backend handles straight-line
arithmetic, so that implementation reached L2 against a requirement of L5. This is a **gap**. An input
that produces a wrong result is a **failure**. [FS-0101 verdicts](sdd/report.md#verdicts)

## 6. How a PR is judged

By default, `traceeval sdd` evaluates the five change requests in the demo. For each request, its agent brief
lists relevant files, functions and planned checks. The brief includes validation messages from the baseline
product model and estimates the share of source tokens the suggested files contain.

1. Copy the application, apply the PR edits and compute the changed components.
2. Build the checkers' product model from the changed code and the recorded baseline runs and dependencies.
3. Check each clause. Record its status, achieved and required rungs, and details of any failure or gap.
4. Run baseline-passing regression cases whose recorded dependencies touch the change.
5. Reject the PR if any clause or selected regression fails. If all checks avoid failure but a clause falls
   short of its required rung, leaves a quantified value unexercised or leaves a required path uncovered,
   record **accepted with gaps**. Otherwise record **accepted**.

The runner writes a JSON evidence record per PR and a Markdown report for the run.
[Evaluation code](../traceeval/spec/runner.py) · [Recorded demo report](sdd/report.md)

## 7. Related tools, and what each lacks

| Approach | How it relates to these checks |
|---|---|
| nl2spec | A person reviews the translation from prose to temporal logic. Here the trace templates bind rules to calls and audit events. |
| SpecGen and AutoSpec | Generate contracts for existing Java or C code. The function contract here expresses a requested Python behavior. |
| Hypothesis ghostwriter | Generates property-test skeletons. TRACE-Eval's contract templates specify which requirement those tests exercise. |
| ArchUnit, import-linter and Semgrep | Express structural rules comparable to the placement checks. |
| Dafny, Verus, F*, Lean, Alloy and TLA+ | Specify properties of programs or models. This prototype uses Z3 to prove contracts for pure, straight-line functions. |
| Spec Kit and Kiro-style workflows | Use a spec to guide implementation. This demo evaluates prepared edits and attaches evidence to individual clauses. |

## 8. The specs beyond the demo

| Capability directory | Purpose | How to check it |
|---|---|---|
| `fs-01*` | Five proposed changes | Run `traceeval sdd` for the 25 prepared PRs. |
| `fs-02*` | As-built ContentOps behavior, including the six multi-agent workflows FS-0212–FS-0217 | Run one with `traceeval sdd --specs FS-0203`. Its clauses are checked against the baseline and the changes listed in `AS_BUILT`. |
| `testbed-*` | Human-maintained descriptions of the testbed, including selection, recording, replay and tracing | OpenSpec validates their structure. Maintainers check the descriptions against the implementation. |

An as-built spec should allow the corresponding change request. For example, FS-0208 bounds the title limit
and reads its current value from config. To demonstrate that an as-built spec detects a defect,
the test requires a failure from the spec's own clauses. A failure from regression selection alone
cannot identify which requirement the spec enforces. [As-built cases](../traceeval/spec/prs.py) · [Verdict assertions](../tests/test_sdd.py)

The baseline uses Gemma's recorded behavior, including known deviations in PUB-10, SEO-02 and DS-INTENTS/i08.
Specs can check the service guard, ordering of skill steps or wording in the prompt when the model's observed
actions differ from the instruction. A `skill_states` pass establishes the presence of the wording.
[Known model mistakes](../tests/test_sut.py)

If a change produces a request missing from the recordings, replay marks the affected run `INFRA_INVALID`.
A decisive clause failure must either use valid runs or be a monitor violation observed before replay stopped.
Otherwise the mutation test skips until the missing answers are recorded.

## 9. Questions people ask

**Who can change what a PR is judged against?** Each demo PR edits a copy of the application. The owner reviews
the feature spec separately under `openspec/specs/`.

**What does a proof establish about the running agent?** The proof covers the named function for the inputs
in its contract. A trace or scenario can show whether the application calls it. FS-0101's unwired variant
passes the function proof and fails the publishing monitor. [Worked example](STUDY_GUIDE.md#31-fs-0101-in-detail)
