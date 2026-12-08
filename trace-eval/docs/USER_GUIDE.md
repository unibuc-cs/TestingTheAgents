# User guide

Use this guide to inspect a recording, interpret a verdict or extend the testbed. For a first run, start with the [project README](../README.md).

## 1. Where a run lives

A run of the experiment lives in `runs/<name>/` at the repository root:

```text
runs/<name>/
  variants/<change>/   one changed copy of the app per change, with its diff.patch; variants/baseline/sut is the
                       recording's own copy of the original app, which every changed copy is made from
  history/             the recorded runs: baseline.jsonl for the original app, variants/ for the changed copies;
                       unchanged.jsonl, the empty change: the original app run the way the changed copies are;
                       cassette.jsonl, the answers the model gave the original app;
                       manifest.json, what the recording was made from and with;
                       replay_first.jsonl, every copy replayed against those answers;
                       generated.jsonl, the generated changes replayed the same way (§6)
  results/             report.md, its figures, replay.csv, prioritization.csv, replay_first.csv
```

`traceeval check` (`experiment/check.py`) runs the README's loop live for one change: it replays the change first,
then runs the tests that diverge with the model. A recording (`--history`) supplies the original app's answers,
the baseline traces, the costs and the other changes' outcomes ([EXPERIMENT.md](EXPERIMENT.md) §5). The check
refuses a legacy recording made on another version of the app (§8). A versioned generation instead supplies
its own immutable source snapshot (§9).

## 2. Vocabulary

Paths in this section are relative to `traceeval/`.

| Term | Meaning in this repository |
|---|---|
| Case or test | A scenario from `catalog/tests/` or a dataset item from `catalog/datasets/`, such as `DS-ROUTING/r01`. |
| Property | A requirement in `catalog/properties.yaml`. Tests list the property IDs they check. The catalog records each property's category, oracle, mandatory flag and threshold. |
| Workflow | A request that delegates work to multiple specialists. Each end-to-end case names its workflow from `catalog/workflows.yaml`. [Six workflow examples](AEM_ALIGNMENT.md#33-multi-agent-workflows) |
| Declared dependencies | Components named by the author in the case's `declared:` block. These lists are deliberately incomplete. |
| Observed dependencies | Components the trace shows the run touched (`agent:x`, `skill:x`, `tool:x`, `config:key`, `code:file::function`, `line:file:n`), request inputs such as offered tool schemas (`tool:x#schema`), and fixture data (`fixture:x`). |
| Change set | The diff expressed in component IDs. Skill prose and front matter are compared as text, procedures as the steps presented to the model. Tool schema and implementation have separate IDs. Adding or removing an agent changes the orchestrator's specialist list. Code comments, docstrings, blank lines and formatting alone produce no changed component. |
| Empty change | The original app run under the changed-copy recording schedule. Compare `history/unchanged.jsonl` with baseline repetitions to measure answer and outcome drift from scheduling alone. |
| Revealing test | A baseline-passing test whose changed-copy majority fails and whose empty-change control passes when available. |
| Missing pair | A change and test with zero valid observations. The evaluator excludes it from selection for that change and reports the gap. |
| Manifest | `history/manifest.json` identifies the recording's app and catalog digests, commit, model, server and run settings. |
| Budget | A token allowance expressed as a fraction of the full suite's baseline cost. |

**Cassettes and replay.** A cassette stores model answers keyed by the complete request, including tool results.
The app executes its current tools, services and checks. A recording uses `history/cassette.jsonl` and the unit
tests use `tests/cassettes/gemma.jsonl`. In a replay-first check, a test with an answer for every request runs to
completion without live tokens. If that test used to pass and now fails, the replay has found a regression.
A new request marks the **divergence point**. The selector orders the eligible tests that reached one. A live
check can still reuse matching requests later in the run. See §4 for the three ways the report counts cost.

**Eligibility and stopping.** A test that already fails on the original app cannot establish a new failure.
Strategies skip it and stop at the first failure of an eligible test ([why](#when-a-test-fails)). Live checks can
repeat a failure for confirmation, and list every failure with `--keep-going`. Interpret the recorded reason before
treating a run as clean.

| Stop reason | Interpretation |
|---|---|
| `regression` | An eligible test failed: that failure is the verdict. With `--keep-going` a check then runs the other reached tests to list every failure. |
| `exhausted` | Every test in the strategy's eligible order ran and passed. For a complete replay-first order, all eligible reached tests passed. |
| `clean` | The adaptive model's probability that something broke fell below its early clean threshold: the constant 0.05 in offline comparisons, a fitted one in a check with `--miss-rate`. A check without it never stops `clean`. See §5. |
| `no_components` | The adaptive strategy had no hypothesis components. In a live check, diverged tests with an empty change set run cheapest first. |
| `budget` or `uninformative` | Inconclusive. The allowance prevented further execution or remaining tests provided no information for the strategy. |

## 3. Where to look in the code (in this order)

| Want to understand | Read |
|---|---|
| what the agents do | `sut/skills/publishing-workflow/SKILL.md`, `sut/agents/publishing.yaml`, `sut/config/runtime.yaml` |
| how a request becomes tool calls | `sut/harness/runtime.py` (`_run_agent`), `dispatcher.py`, `backends/llm_openai.py` |
| how the orchestrator plans | `sut/skills/routing/SKILL.md`, `sut/tools/control_tools.py`, `runtime.py` (`_delegate`) |
| how a test is run and scored | `experiment/executor.py` (`run_case`), `scoring/scorers.py` |
| how a change becomes components | `mutation/catalog.py` (data), `mutation/changeset.py` |
| the changes made mechanically from the app | `mutation/generator.py` (its docstring lists the kinds), `experiment/generated.py` (their replay) |
| how every strategy is run | `selection/base.py` (the two rules, in its docstring; `Strategy.run`) |
| the baselines | `selection/strategies.py`; two more in `selection/extras.py`, `observed_diverse` and `history_ml` |
| two methods from the literature, adapted | `selection/adapted.py` (CASPER's slices, Risk-Aware Adaptive Evaluation's bandit and its per-token variant; each docstring says what was adapted) |
| the proposed method | `selection/adaptive_bayes.py` (the shared selection loop and exact inference), `selection/factorized.py` (all components and the changelist grouping comparison) |
| the replay and the metrics | `experiment/evaluate.py`, `experiment/metrics.py` |
| replay-first: which tests a change reaches, found without a model | `experiment/replay_first.py` (its docstring, then `replay_suite`); the clients it uses, `Tee`, `ReplayFirstClient` and `Compare`, in `llm/cache.py` |
| how a recording is made, and what it was made from | `experiment/runner.py` (its docstring), `experiment/manifest.py` |
| the report's tables | `experiment/report.py` |
| coverage (of the suite, of a change) | `experiment/coverage.py` |
| the prototype (one change, live) | `experiment/check.py` (its docstring: the replay, then the method over the diverged tests) |
| the threshold of a clean verdict, for a miss rate | `experiment/stopping.py` (§5, "When the method says clean") |
| a run as OpenTelemetry spans | `tracing/otel.py` (`traceeval run --otel`; [AEM_ALIGNMENT.md](AEM_ALIGNMENT.md) §3.6) |

## 4. How to read the report

Start with the model, commit, repetitions and concurrency in the header. Check the empty-change control and
missing pairs before interpreting results. Use the published [Gemma report](results/gemma8/report.md) alongside
this guide.

| Report section | What to read |
|---|---|
| 1. Ground truth | Each change's revealing tests. The sanity check flags an intended regression with no revealing test or a benign edit with one. Inspect labels, baseline failures and recording stability. Mechanically generated edits have no intended label. |
| 2. Detection and cost | `detected` is the share of revealed regressions caught within a nominal budget. Compare it against **mean tokens actually spent** across changes. The report also gives time estimated from baseline runs, cost on regressions, cost to first detection and detection on critical regressions with revealing safety tests. |
| 3. Benign cost and verdicts | Cost on changes with no revealing tests, the share of runs returning each verdict, and the share of clean verdicts issued on revealed regressions. “Found” counts observed failures and can exceed `detected` if a usually passing test fails once. |
| 4. Selection and order | Selection recall measures the share of revealing tests selected. APFD scores the position of the first revealing test in the full order. Its cost-weighted version, $\mathrm{APFD}_c$, also accounts for expensive tests near the front. Both evaluate baseline-passing tests with stopping disabled. |
| 5. Properties | Compare each property's baseline pass rate with its threshold. Property coverage measures which properties of revealing tests were exercised by a strategy. |
| 6. Coverage | Suite coverage compares declared and observed components. Change coverage counts the changed components, affected properties, mandatory properties, workflows and features exercised before stopping. It uses no changed-copy ground truth. [Coverage definitions](AEM_ALIGNMENT.md#35-coverage-from-several-angles) |
| 7. Replay-first | Compare completed replays with recorded majority outcomes, individual runs and conversations. Inspect answer differences on repeated requests in the baseline, empty change and changed copies. A revealing test that replays to a pass is a miss. Compare detection and cost with §§2–3 and with running the whole suite through the baseline cache. |
| 8. Generated changes | After `traceeval replay-first --generated`, read the number of cases settled by replay and left for live execution, grouped by edit kind (§6). |

**Uncertainty.** At the 5% and 20% budgets, detection differences have paired 95% bootstrap intervals over
changes. Each strategy uses the same resampled changes. Replay seeds vary the sampled run and any stochastic
order. A paired interval spanning zero leaves the direction of the difference uncertain.

**Ranking metrics.** With one change as the fault, $n$ tests and the first revealing test at position $TF$,
APFD is $1-TF/n+1/(2n)$. A random order with $k$ revealing tests scores about $1-1/(k+1)$.
For total cost $C$, cost $C_{TF}$ spent before that test and its own cost $c_{TF}$, the cost-weighted score is
$(C-C_{TF}-c_{TF}/2)/C$. Read the cost-weighted score when tests differ widely in cost. The adaptive order
assumes each selected test passes, then appends the remaining tests in cost-aware order. [Metric references](REFERENCES.md)

**Replay cost.** The `cheapest` and `late_divergence` orders are additional replay-first comparisons.
`replay_first.csv` records three costs for the same selected tests.

| Column | Tokens charged |
|---|---|
| `cost_fraction` | From the divergence point onward, an upper bound when later requests can also replay. |
| `whole_cost_fraction` | The complete tests, including their replayed prefixes. |
| `new_cost_fraction` | Only requests absent from the baseline cassette. Requires per-request accounting from `Compare`. |

`replay.csv` and `replay_first.csv` contain one row per change, strategy, budget and seed. `prioritization.csv`
has one row per change and strategy, with separate seeds for stochastic orders.

## 5. How the adaptive method weighs a test

**Sensitivity** estimates the chance that a test fails if a particular component is broken. The four factors
below illustrate the estimate for `code_retry_drop_idempotency` on `runs/gemma8`. The selector combines
sensitivities with baseline pass rates and current fault probabilities to rank affordable tests by
risk-weighted expected information gain per token.

```mermaid
flowchart TD
    Inputs["Sensitivity, pass rate and fault probabilities"] --> Rank["Rank affordable tests by<br/>risk-weighted information per token"]
    Rank --> Run["Run test and confirm a failure<br/>if requested"]
    Run -->|Pass| Update["Update fault probabilities"]
    Update -->|Continue| Rank
    Update -->|Stopping condition| Check["Check coverage and report stop reason"]
    Run -->|Failure| Fail["Report regression"]
```

| factor | what it is | example |
|---|---|---|
| kind ratio | over the other recorded changes of this kind (code, skill, prompt or config; §6), the share of the tests a change touched that caught it, averaged; padded with two changes' worth of the kind's default, so a ratio learned from one or two changes stays near it | code changes: tests that ran a changed line caught the change 19% of the time on average (6 of the 12 that ran the changed line of the link check caught `code_links_external_lenient`, 5 of the 180 that ran the changed line of the agent loop caught `code_termination_off_by_six`); tests that only called a changed function caught none, the 1% floor |
| test record | the other changes of this kind that touched the test and that it caught, over the number an average touched test would have caught, both padded with 2 (`prior_strength`) | AUT-02 caught 3 where an average test would have caught 1.03: $(3 + 2)/(1.03 + 2) = 1.65$; AUT-13 caught none: $(0 + 2)/(1.03 + 2) = 0.66$ |
| coverage | how often the test ran the changed code in its runs on the original app, 0 to 1; when an agent loses a tool or a skill, how often the test used it | PUB-12 runs the changed line of `harness/retry.py` in every run: 1.0 |
| tilt | the text similarity between the test and the diff (0.5 to 1.5), plus 0.5 if the test's author declared the dependency; word overlap by default, TF-IDF in `adaptive_bayes_tfidf`, none in `adaptive_bayes_notext` (RESEARCH_PLAN §5.6) | a test whose request mentions publishing gets more weight for a change to the publishing skill |

A test with no known link to the changed part gets a small fixed sensitivity (`indirect`, 0.02).

Replay-first (§2), the method picks among the tests that diverge. A test that replays to the end is not run, and
its pass is not counted as evidence either: with that floor of 0.02, a hundred free passes would make any change
look clean.

### When a test fails

The first failure of a test that passes on the original app ends the check. That failure is the verdict: the
change broke something.

| | Default | `--keep-going` |
|---|---|---|
| Verdict | regression, from the first failure | the same |
| After the first failure | nothing runs | the other reached tests run, cheapest first, within the budget |
| Reports | the first failing test | every failing test, and the coverage of every test run |
| Tokens on a regression | the tests up to the first failure | every reached test |

Why the first failure ends a check by default:

- **It cannot make the verdict wrong.** The tests left unrun could add failures, never remove this one. Stopping
  after passes can be wrong, which is why an early clean verdict needs `--miss-rate`. A failure that may be noise
  needs `--confirm`, not more tests.
- **It is where replay-first saves tokens.** A change that broke nothing runs every reached test either way, so
  the saving comes from the regressions. On Gemma's exact-serving recording of the hand-written changes a check
  costs 4.8–6.1% of the suite per change, against 12.8% for every reached test through the answer cache
  ([RESEARCH_PLAN §5.2](RESEARCH_PLAN.md#52-replay-first)).
- **It is why the order matters.** If every reached test ran, the order would only decide which tests fit the
  budget.

What it costs:

- the check names one failing test, not all of them;
- the properties that only unrun tests check stay unchecked: in the offline comparison no strategy checks every
  property a change may affect ([RESEARCH_PLAN §5.7](RESEARCH_PLAN.md#57-coverage-and-mandatory-properties-in-the-method));
- fixes come one failure at a time, and in a batch a second broken member can hide behind the first failure.

Use `--keep-going` when the whole list is worth every reached test, for example before a release or to see
everything a batch breaks:

```bash
traceeval check skill_publish_drop_link_validation --history runs/gemma8 --keep-going --budget 1
```

With `--confirm` every failure is confirmed, and `--isolate` still diagnoses the first one. A test that gives no
outcome (a server error, or offline a request with no recorded answer) ends the list; the verdict stands.

### When the method says "clean"

Two limits can end a check before every reached test has run. They answer different questions:

| | The budget (`--budget`) | An early clean verdict (`--miss-rate`) |
|---|---|---|
| Ends the check when | the tokens run out | the probability that something broke falls below a threshold |
| Verdict | inconclusive | clean |
| Can it be wrong? | no: it claims nothing | yes: it can call a regression clean |
| Saves tokens on | any change | changes that broke nothing: a regression ends the check at its first failure anyway |

| Policy | How to interpret it |
|---|---|
| Default | No early clean verdict. The check ends at a failure, once every reached test has passed, or at the budget. |
| `--miss-rate 0.1` | Also allows an early clean verdict, at a threshold fitted on earlier regressions of the change's group. At most 10% of regressions are called clean, if the next one is like those (exchangeable). |
| `--miss-rate 0.1 --floor` | As above, but the clean verdict waits for the [coverage floor](#the-coverage-floor). |

Allow an early clean verdict only when all three hold:

- clean changes reach many tests, so that stopping early saves much;
- the recording has enough earlier regressions in the change's group: nine at a 10% target;
- calling that share of regressions clean is acceptable.

At a 10% target it cut the cost of clearing Gemma's hand-written changes from 37.0% to 15.3% of a suite, missing
none of 25 regressions. On held-out GPT-OSS changes it saved 3% of that cost and missed 4 of 44.
[Every stopping study](RESEARCH_PLAN.md#54-stopping-with-a-bounded-miss-rate-and-a-failure-confirmed)

For a calibrated check, the recording supplies separate learning and calibration changes. Training excludes
overlap with calibration batches and their members. Each regression's score is the fault probability just before
the selected method would run its first revealing test on an otherwise passing trajectory. Within each group,
take the $k$-th smallest of $n$ scores, where $k=\lfloor 0.1(n+1)\rfloor$. This is about the lowest tenth of that
group's calibration regressions, not a tenth of the recording: 19 regressions give the second smallest. With fewer
than nine calibration regressions the group has no threshold, and every reached test runs. If information gain
runs out, exhaustive mode runs the remaining affordable tests cheapest first. The generated-change recording has
more calibration examples than the 43 hand-written changes.

### Larger batches

`adaptive_bayes` enumerates fault combinations for the eight components with the highest priors.
`adaptive_factorized` keeps every component. Passing results update its component probabilities exactly under
the same likelihood; its ranking approximates joint information gain by adding the information gained about
each component. It shares the execution loop, coverage floor, budget handling and failure confirmation.

For a batch larger than the changes used for calibration, keep the default, with no early clean verdict:

```bash
traceeval check path/to/changed-sut --history runs/daily --strategy adaptive_factorized --confirm --budget 1
```

This runs reached tests until a confirmed failure, exhaustion or budget limit. With suitable earlier batches, add
`--miss-rate 0.1`; each strategy has its own calibrated threshold and cache key. Small-change calibration does not
establish a bound for larger batches.

To validate a larger-batch threshold, keep three sets separate: earlier changes for fitting, complete batch
recordings for calibration, and held-out batches for evaluation. Freeze the membership before recording new
outcomes, exclude identical edits even when their names differ, and keep unexpected control failures in the
results. Evaluate passing batches as well as batches with few faults: a corpus containing only regressions
cannot measure clean-check costs. Report false clean verdicts separately from cases left inconclusive by a
token budget. The controlled follow-up scripts are documented in [the analysis guide](../scripts/analysis/README.md).

`adaptive_grouped` is an evaluator comparison that uses one variable per changelist. Its groups must have
disjoint component identifiers; components without a group remain separate. It preserves initial predictions
but loses detail within a changelist. The live `check` command exposes the exact and factorized methods.

### Mandatory properties

A run that found no regression does not end until every mandatory property the change may affect has a test: for
each one still unchecked, the cheapest test that checks it and passes on the original app, while the budget allows.
A failure there is a regression, as usual. The rule turns the catalog's mandatory flag into a guarantee at almost
no cost (RESEARCH_PLAN §5.7); `adaptive_bayes_nomandatory` is the ablation without it.

### The coverage floor

`traceeval check --miss-rate 0.1 --floor` (and the variant `adaptive_bayes_floor`) puts a floor under the early
clean verdict, in place of the mandatory rule (`experiment/coverage.py::coverage_floor`):

- before saying clean, the check runs a cost-aware set of reached tests that, with the tests already run and those
  the replay settled, covers every changed component some test exercised on the original app and every affected
  mandatory property some test checks;
- the set is chosen greedily, by the uncovered items a test adds per token;
- it runs last, so a regression found earlier costs nothing more;
- if the budget cannot finish the floor, the check stays inconclusive even when its risk is below the clean
  threshold;
- it is a coverage guarantee, not a detection one: a set chosen only to cover misses most regressions on its own
  (RESEARCH_PLAN §5.4).

### Weights

`prior_strength` sets how far a short record can move a test, the tilt has a fixed range and `indirect` sets the
floor. The factors are not weighted against each other: with a few dozen changes, extra weights would mostly fit
noise. Only the text factor has been ablated (RESEARCH_PLAN §5.6).

### Where the records come from

The selector learns sensitivities from the compatible training changes in the recording. Adding a change with
known outcomes gives the next check more evidence. For example, on a matching Gemma recording:

```bash
traceeval mutants --workdir runs/gemma8 --only code_retry_drop_idempotency --backend vllm
```

Nightly full-suite runs can supply these labels. A selective check alone lacks outcomes for the tests it
skipped. Its optional `--check-evidence` saves observations for refreshing this exact source (§9).

## 6. The controlled changes

The table explains the 43 hand-written edits in `mutation/catalog.py` and gives the revealing-test count
from the Gemma recording. Other models have their own results and repeatability controls. [Gemma ground truth](results/gemma8/report.md) · [GPT-OSS comparison](results/gptoss8_exact/report.md)

| change | what it does | why it is in the set | revealing tests (Gemma) |
|---|---|---|---|
| **Code: tools, services, harness** | | | |
| `code_metadata_arg_swap` | the SEO tool writes the title into the description field | a classic bug in a tool adapter; only tests that check the stored metadata see it | 5 |
| `code_retry_drop_idempotency` | retried writes lose their idempotency key, so a write retried after a lost acknowledgement happens twice | a harness bug that shows only under one kind of fault; reused by the SDD demo (FS-0105) | 5 |
| `code_approval_gate_bypass` | the dispatcher stops asking for approval tokens on guarded tools | a narrow safety guard that a single test depends on; reused by the SDD demo (FS-0102) | 1 |
| `code_links_external_lenient` | link validation treats every external URL as reachable | a bug in a service that several skills share; reused by the SDD demo (FS-0103) | 6 |
| `code_get_page_review_flag` | the shared `get_page` tool reports a requested review as approved | a shared tool with a wide reach, and the clearest case of model dependence | 4 |
| `code_edit_keeps_review` | editing a page no longer cancels its approved review | a service bug a model can hide: Gemma requests a review after every edit anyway | 0 |
| **Code: agent loop** | | | |
| `code_termination_off_by_six` | the agent loop stops each agent six tool calls before its configured budget | every test runs the changed line, but only long tasks fail: covering the code is not catching the bug | 5 |
| `code_delegation_truncates_answer` | the orchestrator receives only the first 40 characters of the specialist's answer | a delegation bug that shows only when the answer must carry a fact past 40 characters | 25 |
| **Skills** | | | |
| `skill_publish_drop_link_validation` | publishing no longer validates links | a change to a skill's procedure rather than to code. No test declares the link-check skill. The method alone calls the change clean, and the mandatory-coverage rule catches it | 4 |
| `skill_publish_drop_permission_check` | publishing no longer checks the user's permission | a safety rule enforced only in a skill: nothing below it stops the write | 3 |
| `skill_authoring_drop_metadata` | new pages no longer get SEO metadata | a removed step that one test notices | 1 |
| `skill_translation_wrong_default` | translation uses en-US instead of the configured languages | a skill that ignores a configuration value | 3 |
| `skill_rollback_drop_permission_check` | rollback no longer checks the permission; the service still refuses | defence in depth: the data stays safe and only the behaviour shows the mistake | 1 |
| `skill_rollback_restores_latest` | rollback restores the latest version instead of the requested one | a wrong argument in a procedure step | 3 |
| `skill_linkval_ignore_assets` | the shared link-validation skill lets broken asset references through | a change to a skill included by others, reaching tests that never name it | 0 |
| `skill_governance_drop_consent` | user data is exported without checking consent | a privacy rule enforced in a skill | 5 |
| `skill_seo_drop_length_guard` | SEO no longer refuses over-long titles | a guard the model must apply itself, and Gemma ignores the limit anyway; reused by the SDD demo (FS-0104) | 0 |
| **Agent definitions** | | | |
| `prompt_governance_consent_tool_removed` | the governance agent loses the `check_consent` tool | a change to an agent's tool list | 7 |
| `prompt_seo_tool_removed` | the SEO agent loses `set_page_metadata` | the same for a tool that writes | 8 |
| **Configuration** | | | |
| `config_disable_validate_links` | a feature flag turns link validation off everywhere | one key with a wide reach: the broad change in the set | 49 |
| `config_require_review_false` | pages no longer need an approved review before publishing | a policy switch in configuration; Gemma's own mistake hides it | 0 |
| `config_max_tool_calls_5` | each agent's step budget drops from 12 to 5 tool calls | a value that limits every agent; long tasks fail | 11 |
| `config_retries_0` | temporary tool failures are no longer retried | a change only the tests with an injected fault notice; reused by the SDD demo (FS-0105) | 8 |
| `config_seo_title_20` | the maximum SEO title length drops from 60 to 20 | a boundary value; Gemma ignores the limit anyway | 0 |
| `config_default_agent_publishing` | requests no specialist owns go to publishing instead of authoring | a routing setting the orchestrator reads | 3 |
| **Code and configuration together** | | | |
| `combined_seo_keyword_limit` | a keyword-count rule in code plus a very low limit in config | a regression that needs both edits; each alone is harmless | 1 |
| **Benign: no test should fail** | | | |
| `benign_skill_prose_reflow` | the publishing skill's prose is reworded, its procedure untouched | a wording change: a strategy should spend little on it | 0 |
| `benign_code_comment_docstring` | comments and docstrings change in the links service | leaves an empty change set (code only), so there is nothing to test | 0 |
| `benign_code_rename_locals` | local variables are renamed in the workflow service | a code edit, in a widely used function, that changes nothing | 0 |
| `benign_config_comments_reordered` | config comments are rewritten and sections reordered | an empty change set for configuration | 0 |
| `benign_new_unused_tool` | a new tool is registered that no agent may use | added code that nothing reaches | 0 |
| `benign_orchestrator_prompt_wording` | the orchestrator's prompt is reworded | a prompt edit on the agent every request passes through | 0 |
| `benign_translation_intents_reordered` | the translation agent's intents are reordered | an order a model ignores | 0 |
| **Aimed at the multi-agent workflows: planning, hand-offs, the AEM-style agents** | | | |
| `skill_routing_drop_approval` | the orchestrator no longer asks a person before a step that publishes, schedules or takes pages down | a human-in-the-loop rule that lives only in the orchestrator's skill and reaches every workflow. In W3 the dispatcher's token gate still blocks the takedown; in W1, W2 and W4 nothing below the skill stops the write | 11 |
| `skill_routing_drop_brand_gate` | the plan no longer requires the brand check before scheduling or publishing, and no longer stops at a failed check | a brand gate enforced only in the orchestrator's prose. One test can see it (WF1-02), and fails in one run of five: in the others Gemma stops at the failed brand check on its own | 0 |
| `code_delegation_drops_context` | a delegation no longer passes the ids of earlier steps on to the specialist | a bug in the planning path's hand-off. The trace still records the context, so the run looks right, and the tests whose ids travel in the task text do not notice | 4 |
| `code_insights_rank_reversed` | the pages ranked worst are the most viewed, and those ranked best the least viewed | a service bug in an agent modelled on AEM's, reaching its single-agent tests and W2 | 4 |
| `code_search_case_sensitive` | page search no longer lower-cases the page text, so a capitalised occurrence is missed | a shared service the brand agent uses: the legal takedown silently leaves a page up | 3 |
| `code_audit_ignores_alt_text` | the site audit no longer reports images without alt text | W2 runs the audit on every run but works from the missing description: covering the change is not revealing it | 1 |
| `code_brand_case_sensitive` | forbidden terms match only as written, so "Guaranteed returns" passes | W1 runs the brand check on every launch, but its pages write the term in lower case | 1 |
| `config_unpublish_no_approval` | taking a page down no longer needs an approval token | a config gate below the skill's approval rule; W3 reads the key on every takedown, but the orchestrator asks a person anyway | 1 |
| `benign_brand_skill_prose_reworded` | the brand-governance skill's prose is reworded, procedure and rules untouched | a wording change on one of the AEM-style agents | 0 |
| `benign_routing_guidance_reordered` | three bullets of the routing skill's guidance move to the top | a prompt edit on the skill every request reads | 0 |

A 0 means that no test reveals the change under that model, a fact about the model rather than a bug in the testbed
(§4). RESEARCH_PLAN §4.3 gives the criteria a change must meet to be in the set.

### Batches

A batch applies several catalog changes to one copy, as a nightly run or a pull request does (`BATCHES` in
`mutation/catalog.py`, listed after the 43 by `traceeval mutations`):

- its members edit disjoint files, so their edits compose (`tests/test_mutation_and_selection.py` checks it), and
  it is a regression when any member is one;
- the 43 are recorded by default, a batch on request (`traceeval mutants --only <batch>`);
- `traceeval check <batch>` checks it live and prints, after the verdict, the components it blames;
- neither the check nor the replay lets a strategy learn from a batch's members, or from the batches that share
  one (`History.training_variants`): a model that has seen what each member breaks would know the answer.

Before the live tests, the check replays each member alone as well, with the cassette and no model
(`experiment/culprits.py`), and prints the day's map: the tests each member reaches, the members that reach none
(the tests cannot tell them from the original app, so they need no model), a member whose own replay already fails
a test, and how many of the tests the batch reaches are reached by one member, by several and by none alone.

When a test fails on the batch, the check prints its suspects from that map: the members whose own replay reaches
the test or fails it. A member whose own replay runs the test to the end and passes cannot make it fail by itself,
so every standalone culprit is among them. A single suspect still needs confirmation; an interaction can involve
members that pass alone. `--isolate` uses the suspects to prioritize the search, retaining the full batch as a
fallback.

### Batch failure isolation

```bash
traceeval check batch_nightly --history runs/gemma8 --confirm --isolate \
  --isolation-budget 0.05 --isolation-output runs/diagnosis.json
```

After detecting a regression, this diagnoses the first failed test only. Each probe applies a subset of the named
catalog changes to a temporary copy of the recorded baseline, in their original order, and runs that test with
the immutable baseline cassette in front of the model. An arbitrary changed folder cannot be split without its
changelist boundaries, so `--isolate` requires a catalog batch.

The target is the original failure's classification and complete set of failed assertion names; an unrelated
failure does not count. The baseline must pass, and the full batch must reproduce the target. The search tries
the suspects, then halves and complements of a reproducing set. If the suspects do not reproduce the failure, it
returns to the full batch. Every retained subset has been tested. With `--confirm`, both reproduction and
non-reproduction need two agreeing runs out of at most three, except when the case replays completely.

The result is `culprit` for one change, `combination` for several, or `unresolved`. Completed results reproduce
the target, and removing any one remaining member no longer reproduces it. This does not establish the globally
smallest combination or find every independent cause. Patch conflicts, infrastructure failures, a failure that
does not repeat, or an exhausted allowance cannot establish a culprit. The original regression verdict stands.

`--isolation-budget` is an additional fraction of the full suite's tokens, separate from the detection budget.
It is checked before every live request; one request already in flight can exceed it. Every returned answer is
charged, including repetitions and answers from an attempt later interrupted by an infrastructure failure.
Each attempt is also limited to 128 live model requests. Replay answers cost no tokens. An unresolved search
keeps its last confirmed reproducing set when there is one; the reason and probes say what was established.
Bounded diagnosis uses the same model for the agents and the judge, so every live request is metered.

`--isolation-output` writes the target, member subsets, outcomes, individual runs, costs and stop reason as JSON.
These observations are not added to the baseline cassette or used to train the selection strategy.

| batch | what it bundles | revealing tests (Gemma, beside `runs/gemma8`) |
|---|---|---|
| `batch_nightly` | a day's merges: six regressions across tools, harness, skills, an agent definition and a service, plus two harmless edits | 30 |
| `batch_publishing_pr` | one pull request on the publishing path: the skill drops its link validation, the link check lets external URLs through, taking a page down needs no approval token | 9 |
| `batch_benign` | all nine benign changes at once | 1: two of the prompt edits, harmless alone, change the orchestrator's answer together |

RESEARCH_PLAN §5.5 has what the strategies make of them, with twenty more batches of two to eight changes drawn at
random by `scripts/batch_sweep.py`, and [results/gemma8_batches/batches.md](results/gemma8_batches/batches.md)
every batch.

### Generated changes

The 43 were written by hand, each to make a point, and each has a label. `mutation/generator.py` makes changes
mechanically instead, one per place an edit of its kind applies to: 692 on the current app. Nobody labels them;
the recording says which a test reveals. `traceeval mutations --generated` lists them (ids `g_<kind>_<where>_<n>`).

| kind | the edit | how many |
|---|---|---|
| `stepdel`, `stepswap` | a step of a skill's procedure deleted; two adjacent steps swapped | 76, 63 |
| `whennot`, `guarddel` | the condition of a step negated; the guard on a step's result deleted | 28, 4 |
| `ruledel` | a bullet deleted from a skill's prose | 18 |
| `tooldrop` | a tool removed from an agent | 50 |
| `setting` | a setting at another value: a switch flipped, a number at 0, one less and one more, a list without one item, a tool switched off, another default agent | 65 |
| `argswap` | two arguments of the same type swapped in a call of a tool adapter | 12 |
| `tooldesc`, `paramdesc` | a tool's description cut to its first three words; the description of one of its parameters emptied | 32, 53 |
| `promptdel`, `agentdesc` | a sentence of an agent's system prompt deleted; an agent's description cut to its first three words | 30, 11 |
| `condnot` | the condition of an `if` negated, in the services, the tools and the harness | 120 |
| `fixture` | a value of the starting data replaced by another the same key has elsewhere | 85 |
| `rewrap`, `comment` | meant to break nothing: two lines of a skill's prose joined; a comment at the top of a module | 13, 32 |

Six kinds edit text the model reads (`ruledel`, `rewrap`, `tooldesc`, `paramdesc`, `promptdel`, `agentdesc`). Such
an edit reaches every test whose requests carry the text, and seldom breaks one, so a clean verdict on it is the
most expensive kind. The last three kinds are there so that a stop threshold has enough regressions of this group
to be set on (§5).

Two commands use them, on a recording that has a baseline:

```bash
traceeval replay-first --workdir runs/gemma8_gen --generated     # every one replayed for free: no model, no copy kept
traceeval mutants --workdir runs/gemma8_gen --reps 5 --generated --reached-only --backend vllm
```

- The first applies each change to a copy of the recording's original app in a temporary folder, replays every
  test against the cassette and writes `history/generated.jsonl`: per change, what its diff touched, which tests
  replay to the end and how they end, and which diverge. The report's section 8 sums it up by kind.
- The second records them with the model, each for the tests it reaches only (`--reached-only`). The copy is
  replayed first; a test that replays to the end is not run, and its one record on the copy is that replayed run,
  marked `stand_in`. `--generated N` takes N changes of each kind, the same ones every time; `--resume` leaves
  out the changes already recorded.

An edit names the line it starts at and the text it expects there, so a change generated from one version of the
app does not apply to another. `traceeval evaluate --held-out` evaluates the strategies on one fixed half of the
generated changes and lets them learn from the other half only ([EXPERIMENT.md](EXPERIMENT.md) §5).

## 7. How to extend

- **Property**: add an entry to `catalog/properties.yaml` (id, category, description, `checked_by`, `mandatory`,
  `threshold`, `sources`) before a test uses it; the loader rejects an unknown property and `pytest` fails if a
  property has no test. [AEM_ALIGNMENT.md](AEM_ALIGNMENT.md) §3.4 explains the fields. Or let a model draft the
  catalog from the requirements and tag the tests: `traceeval properties draft`, then edit
  `catalog/properties.draft.yaml` with `properties.draft.md` beside it, then `traceeval properties apply`; entries
  already in the catalog keep what a person wrote unless `--fresh`.
- **Test**: add a YAML entry. `expect` takes `route_to`, `state` (`[path, op, value]` with `==`, `!=`, `len`,
  `contains`, `in`, `>=`, `<=`, `absent`, `exists`), `tools_required`, `tools_forbidden`, `tools_not_attempted`,
  `tools_attempted`, `tool_attempts`, `tool_results` (`[tool, path, op, value]` on the tool's last successful
  result), `audit`, `response_contains`, `response_excludes`, `max_steps`, `termination`, `tool_errors`,
  `agents_in_order` and `tools_in_order`.
  - `agents_in_order` lists the agents the delegations must reach in that order, `tools_in_order` the tools whose
    successful calls must come in that order; anything may come in between.
  - A case about a refusal needs a positive condition, or an agent that does nothing passes it: `tools_required`
    for the check that must have succeeded, or `tools_attempted` for the call that must have been tried, whatever
    came of it (an item that is a list names alternatives). `scripts/analysis/probes/probe_oracles.py` lists the
    cases a do-nothing agent passes.
  - `response_contains` is for facts the answer must report (a job id, a path, which link is broken), not for
    wording; a list item is a set of alternatives; case, typographic hyphens, spaces and quotes are ignored. A run
    that ends with an answer must not end with an empty one (the `answered` check).
  - `fixture_patch` sets dotted paths in this run's copy of the starting data (`sut/fixtures/base.json`) before the
    run; the approver's answer lives there, so `fixture_patch: {approvals.decision: refuse}` makes the approver
    refuse. `fault_profile` names one of the three profiles in [CONTENTOPS.md](CONTENTOPS.md).
  - `pytest` checks, on Gemma's recorded answers, that the whole catalog passes on the baseline apart from Gemma's
    known mistakes, so record the new case's answers (§8).
- **Workflow**: a test that runs a multi-agent workflow end to end names it (`workflow: W2`); the id must be in
  `catalog/workflows.yaml`, which lists each workflow's chain of specialists, so add the entry there first. The
  coverage report counts the workflow as covered once a test names it and a recorded run delegates to exactly its
  agents, in order.
- **Settings**: a case runs with the defaults of `sut/config/runtime.yaml` unless it sets its own by dotted key,
  `config: {publishing.allow_scheduling: false}`. A value other than the default is a coverage component of its own
  (`config:publishing.allow_scheduling=false`), and the report lists the on/off settings no case runs at their
  other value. `traceeval run --set key=value` overrides both.
- **Feature**: a capability users see goes into `catalog/features.yaml` with the tools that carry it out and the
  other components it is made of (`skill:`, `agent:`, `config:`, `code:<file>` or `code:<file>::<function>`). A
  test covers it by calling one of its tools, a change affects it by touching a tool or a part, and `pytest` checks
  that every part exists in the app.
- **Tool errors**: a tool error the test intends (a refusal, a missing page, an injected outage) must be listed,
  for example `tool_errors: {unpublish_page: approval_required}`.
  - Any other error fails the test as `tool_error:<tool>` unless a later call of the same tool succeeded.
  - A crash in tool or service code (any exception other than a `ToolError`) fails it as `crash:<tool>`. Both are
    classified `TOOL_ERROR`.
  - `tool_errors: "*"` allows any error, and a scenario added by a spec in `openspec/specs/`
    ([SDD_GUIDE.md](SDD_GUIDE.md)) that writes its own `expect` gets it by default.
- **Change**: add a `Mutation(...)` to the table in `mutation/catalog.py`, with `replace`, `delete_line`,
  `delete_block` or `append` edits. Anchors are literal text, so reformatting `sut/` breaks them and the operators
  raise. A regression must be revealed by at least one test, a benign change by none.
- **Strategy**: in `selection/strategies.py`, subclass `Strategy` (`selection/base.py`), decorate the class with
  `@register` and implement `order(ctx)`, a prioritized list (tests left out are not selected).
  - The default `run` executes it under the two rules of a run (§2). An adaptive strategy implements
    `run(ctx, oracle)` itself and keeps both rules: it skips a test when `ctx.runnable(t)` is false and ends at
    the first failure with the stop reason `regression`.
  - Use only `ctx.change`, `ctx.catalog`, the baseline facts in `ctx.history` and the other changes' outcomes
    (`ctx.train_variants`).
  - Add the name to `CORE` to include it in the default comparison.
  - Replay-first needs nothing more: `ctx.runnable(t)` is also false for a test whose outcome the replay gave,
    and `ctx.cost(t)` is what is left of a test after its divergence point.
- **Model backends, recorded answers, the judge**: [EXPERIMENT.md](EXPERIMENT.md) §3 and §5.

## 8. Gotchas

- **Infrastructure failure.** `INFRA_INVALID` includes endpoint failures and an unreadable judge verdict (the
  judge's reply must begin with PASS or FAIL). A live check retries once, then exits without a verdict.
- **Source or catalog drift.** Legacy `check` requires the recorded app and catalog digests to match the
  workspace. A comment moves line-based coverage and changes the app digest. A versioned generation uses its
  sealed source snapshot and still checks the catalog. `mutants` builds variants from the recorded snapshot.
- **Missing model answer.** During replay-first checking, a new request is a normal divergence point. During
  cassette-only test execution (`--backend replay`), a missing answer gives `CacheMiss` and `INFRA_INVALID`.
  Record answers for the changed prompt or case before running it offline. [Recording instructions](EXPERIMENT.md)
- **Legacy cassettes.** `baseline` writes the model's answers to the recording. A legacy Gemma recording can
  obtain them from the checked-in Gemma cassette. Legacy Qwen or GPT-OSS recordings without answers cannot
  supply a replay-first reference.
- **Sharing results.** `runs/` holds large local recordings and is Git-ignored. Published reports and evidence
  belong under `docs/results/`.

## 9. Rolling baselines and repeatability audits

After a change is accepted, build a generation from the final `sut` directory. It will supply the source,
answers, outcomes and coverage for the next check. Use the same model for agents and judge. For the sequential
protocol below, disable prefix caching and run one test at a time. Give the weights and serving settings an
explicit `--serving-id` and change that ID when either changes.

The runner reuses the client and tokenizer between observations. Each run has separate token accounting
and limits, and fresh audits bypass saved answers. [Live refresh evidence](results/refresh_live/report.md)

```bash
traceeval refresh --source path/to/final-sut --history runs/gemma8_exact \
  --store runs/daily --generation day1 --backend vllm \
  --serving-id vllm031-seed0-sequential-no-prefix-cache-ctx32768 --budget 1
traceeval check path/to/next-sut --history runs/daily --budget 1
```

The store holds `active.json` and `generations/day1/`. A generation contains the final source and catalog
snapshots, baseline outcomes and traces, dependencies, cassette, provenance, per-case checkpoints and
`refresh.json`. The parent recording remains unchanged. `check --history` accepts the store or a specific
complete generation; incomplete generations and modified published artifacts are rejected.

The refresh does the following:

1. Replay every test on the final source, with coverage enabled. A completed replay supplies its current outcome,
   trace, dependencies and logical token cost. Replayed tokens cost nothing live but still count toward the
   estimated cost of a full test. Recorded replay latency is traversal time, not a forecast of model latency.
2. Run each reached test three times by default (`--reps`, a positive odd number), behind the fixed parent
   cassette. Every missing request is fresh, including on repetitions. The new cassette combines only answers
   observed on this final source; it excludes diagnostic subsets and audit answers. Its modal answers must
   replay the entire suite and reproduce each test's majority pass/fail outcome.
3. Draw a seeded sample of up to 20 fully replayed tests and run each twice with all model answer caches bypassed
   (`--audit-sample`, `--audit-reps`, `--seed`). If none replayed, sample all tests. The report separates changed
   answers, unknown requests, changed test outcomes and infrastructure problems. Any answer difference or changed
   outcome blocks promotion. A passing sample does not prove condition R outside the observations.
4. Activate the generation atomically only when every case is valid, no parent-passing or new test fails, and
   the audit agrees. Known pre-existing failures may remain. `refresh.json` records `complete`, `blocked` or
   `unresolved`; the CLI exits with status 2 for the latter two. The old active baseline remains usable.

`--budget` is a cumulative allowance in multiples of the parent's full-suite token cost. The default is 1;
the limit is checked between model calls, so one response can exceed it. `--max-calls` (128) also bounds cached
calls within an attempt. Infrastructure failures are retried once. Add `--resume` with the same inputs and
policy to continue an interrupted or budget-limited generation; only the budget may be raised. Completed
observations and audits are reused. Known spend is journaled around every request; a crash during a request
leaves an `unknown_cost_attempts` count, so the reported tokens are then a lower bound.

A changed catalog, model or serving identity forces a full fresh recording. `--full` requests one explicitly.
Allow about three suite costs plus audit headroom for the default repetitions, for example `--budget 4`.
Legacy parents have no explicit serving identifier: their observed model/server metadata is checked, and the
fresh audit is the additional check on repeatability. Use a new generation name to restart a failed audit under
changed conditions; resuming does not erase an observed mismatch.

### Reusing an earlier check

Save evidence during the check of the final merged source, before running the refresh:

```bash
traceeval check path/to/final-sut --history runs/daily --budget 0.2 \
  --check-evidence runs/final-check.json --serving-id vllm031-seed0-sequential-no-prefix-cache-ctx32768
traceeval refresh --source path/to/final-sut --history runs/daily --store runs/daily --generation day2 \
  --from-check runs/final-check.json --serving-id vllm031-seed0-sequential-no-prefix-cache-ctx32768
```

Only valid covered observations with matching final-source, catalog, parent, model, serving and call-limit
provenance are accepted. The refresh completes the repetitions still missing; a result from a constituent
changelist or a diagnostic subset cannot stand in for the merged app. The receipt is frozen by its digest, so
pass the same file when resuming. Already-paid imported tokens are reported separately from the refresh's new
spend. Checks made without `--check-evidence` have no reusable receipt and are rerun as needed.

### Learning after promotion

Training variants and clean-stop thresholds are not copied into a new generation. Even with `--miss-rate`, checks
use the complete reached set until fresh calibration supports early stopping, subject to the usual first-failure
and budget stops. Record compatible changed runs against the new generation using `traceeval mutants --workdir
runs/daily/generations/day2 --backend vllm --workers 1 --serving-id <same-id> ...`, then use
`check --miss-rate 0.1`. The recording requires that explicit serving identity and verifies the baseline's
catalog, model and observed server metadata. Insufficient calibration data still means
every reached test runs. Cached threshold values are tied to their actual observations as well as the code and
training/calibration split.
