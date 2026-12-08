# Working in TRACE-Eval

Read the [project overview](README.md) for the question and main results. Check the [roadmap](TODO.md) before changing selection, evaluation or the paper.

## Commands

Use a Python 3.12 environment for recordings. The development extra includes the test and specification-checking dependencies.

```bash
pip install -e ".[dev]"
pytest -q
ruff check traceeval tests
openspec validate --specs --strict
```

The tests use Gemma's committed cassette by default. See [Gotchas](#gotchas) before formatting the application or regenerating the cassette. OpenSpec validation uses the `@fission-ai/openspec` Node CLI.

| Task | Instructions |
|---|---|
| Start a model server, record a baseline or reproduce an experiment | [Experiment guide](docs/EXPERIMENT.md) |
| Check a change, isolate a failing batch or refresh a baseline | [User guide](docs/USER_GUIDE.md) |
| Analyze a recording | [Analysis commands](scripts/analysis/README.md) |
| Run the spec-driven demo or draft a new spec | [SDD guide](docs/SDD_GUIDE.md) |

## Layout (one line each)

- `traceeval/sut/` holds ContentOps. Experiments copy and mutate it. Use relative imports only within this tree.
- `traceeval/catalog/` holds cases, datasets, properties, workflows and features. `tracing/` records dependencies and `scoring/` evaluates outcomes.
- `traceeval/mutation/` defines edits and extracts change sets. `selection/` contains the strategy interface, baselines, exact and factorized methods. The [code map](docs/USER_GUIDE.md#3-where-to-look-in-the-code-in-this-order) gives entry points.
- `traceeval/experiment/` owns recording, evaluation, live checks, isolation and audited refresh. `traceeval/llm/` owns model clients and request-keyed answer caches.
- `traceeval/spec/` expands clauses and runs the checkers. OpenSpec files live in `openspec/specs/` and ship through the `traceeval/specs` symlink. Each application scenario carries one fenced clause. Keep the WHEN/THEN prose consistent with that executable clause.
- The `fs-01*` capabilities are change requests. The `fs-02*` capabilities describe the application as built. Their clauses must accept the baseline and reject their assigned changes in `AS_BUILT`. Cases missing recorded answers can skip. Update the prose `testbed-*` specs when the implementation they describe changes.
- `tests/` contains the offline suite. `runs/` holds ignored local recordings. The [documentation index](docs/README.md) lists published evidence, diagrams, the paper and the summary.

## Conventions

- Every module starts with a short docstring stating its purpose and any essential constraints.
  Put detailed workflows and results in the guides; link to them instead of repeating them in headers.
  Describe measured repeatability as evidence under specific settings, never as a decoding guarantee.
- Component identifiers are shared between change sets and dependencies
  (`code:<file>::<fn>`, `code:<file>`, `line:<file>:<n>`, `tool:<name>`, `tool:<name>#schema`,
  `skill:<name>#procedure|#prose|#meta`, `agent:<name>.<field>`, `config:<key>`, `fixture:<name>`; property
  sources may also cite `spec:<id>`); do not invent parallel schemes.
- A dependency is what a run was sent as well as what it did: `tool:<name>#schema` for every tool an agent was
  offered (`agent.start` lists them), `fixture:<name>` for the starting data. `selection/base.py::matches` is the
  one place that says which component touches which dependency.
- Strategies may use only baseline history, change sets and *other* variants' outcomes (`ctx.train_variants`; a
  variant is a copy of the app with one change applied); never the variant under evaluation, nor, for a batch, its
  members (`History.training_variants`).
- Every strategy's run follows the same two rules (`selection/base.py`): a test that fails on the original app is
  not run, and the run ends at the first failure. A strategy with its own `run` keeps both. A failure can first
  be confirmed by running the test again, which is the oracle's business and not a strategy's
  (`traceeval check --confirm`, `scripts/analysis/confirm_failures.py`). `traceeval check --keep-going` runs the
  other reached tests after the strategy's run, to list every failure; the first failure still gives the verdict.
- Replay-first reaches a strategy through the same two calls: `ctx.runnable(t)` is also false for a test whose
  outcome the replay gave, and `ctx.cost(t)` is what is left of a test after its divergence point. A strategy
  tests `ctx.runnable` and scores with `ctx.cost`; it never reads the replay itself.
- `traceeval check` gives an early clean verdict only with `--miss-rate`; by default a clean verdict needs every
  reached test to pass, and a budget stop is inconclusive.
- A clean verdict's threshold for a miss rate is set per group of changes, and `experiment/stopping.py::group_of`
  is the one place that says which group a change is in: a skill's steps, text the model reads, an agent's tools
  and skills, the configuration, the starting data, code.
- A recording's cassette (`history/cassette.jsonl`) holds the answers of its original app and nothing else.
  `baseline` writes a legacy recording; `refresh` writes a new immutable generation from the accepted final app.
  Neither diagnostics nor audit answers enter it. A missing request means the change reaches the model.
- A generation is promoted only after complete valid observations, no newly failing test and an agreeing fresh
  audit. Never transfer old variants or thresholds across generations. Even with `--miss-rate`, checks use the
  reached set until new compatible training and calibration evidence support an early stop. See USER_GUIDE §9.
- A recording's changed copies are made from its own copy of the original app (`variants/baseline/sut`), and its
  manifest (`history/manifest.json`) says what it was made from and with. The empty change
  (`history/unchanged.jsonl`, `History.unchanged`) is the original app run as the changed copies are: it is never
  among `History.variants`, and a test that fails under it reveals no change.
- A (change, test) pair with no valid run is missing (`History.missing`): `ctx.runnable` is false for it, and it
  reveals nothing. A run whose judge gave no verdict is such a run (`INFRA_INVALID`).
- Change sets hold code only: comments, docstrings, blank lines and formatting add no component and no diff
  line (`mutation/changeset.py`), so no strategy and no probability may depend on them. What the model is sent
  counts as it is sent: a skill's front matter and prose as text, its procedure as the parsed steps in their
  order, a tool's description and parameters (`tool:<name>#schema`), the agents an orchestrator lists
  (`agent:<name>.specialists`).
- Mutation operators assert their anchors; a new mutation labelled a regression must be revealed by ≥ 1 test under
  at least one model, and one labelled benign by none (section 1 of `docs/results/gemma8/report.md` gives the
  counts). A generated change (`g_<kind>_<where>_<n>`) has no label: the recording says whether a test reveals
  it. Its edits name a line and the text expected there, so it applies only to the app it was generated from.
- A copy recorded with `--reached-only` has runs of the tests that diverge in its replay; the others have one
  record each, their replayed run, marked `stand_in`. The copy is not kept.
- A test's `properties` must be ids from `traceeval/catalog/properties.yaml` (the catalog of properties; see
  docs/AEM_ALIGNMENT.md); add a property there before using it.
- A test that runs a multi-agent workflow end to end names it (`workflow: W1`), an id from
  `traceeval/catalog/workflows.yaml`.
- A feature in `traceeval/catalog/features.yaml` lists its parts as component ids; a new tool, skill or setting
  users would see belongs to a feature.
- A case that needs a setting at another value sets it in `config:` (by dotted key).
- Keep the catalog passing on the baseline, apart from Gemma's known mistakes (`KNOWN_MODEL_MISTAKES` in
  `tests/test_sut.py`).
- Derive seeds from names with a stable function of their characters (`experiment/evaluate.py` sums the character
  codes), never `hash()`: str hashes are salted per process, so runs would differ from one process to the next.
  Hypothesis searches run with `derandomize=True` for the same reason. Idempotency keys are derived from the
  operation (request id, tool, arguments, earlier successes of that call; `sut/harness/dispatcher.py`), never
  random.
- A test that expects a tool error declares it (`expect.tool_errors: {tool: code}`); any other unrecovered tool
  error or tool crash fails the test as TOOL_ERROR.
- A test about a refusal has a positive condition, so that an agent that does nothing fails it:
  `tools_required` for the check that must have succeeded, or `tools_attempted` for the call that must have been
  tried (`scripts/analysis/probes/probe_oracles.py` lists the cases without one).
- A context slot that starts with `_` is a switch for the harness (`_route_only`) and is not shown to the model.
  The user, the approval token and those switches are the harness's to carry: a delegation cannot set them
  (`sut/harness/runtime.py::HARNESS_SLOTS`).
- Demo PRs in `traceeval/spec/prs.py` use literal mutation anchors. The SDD report flags every verdict that differs from its expectation. `tests/test_sdd.py` directly asserts a subset of the demo verdicts and exercises the as-built PRs separately.
- A new clause template is an entry in `traceeval/spec/catalog.yaml` and a row in `docs/SDD_GUIDE.md` §3; a new
  kind also needs a checker (`docs/STUDY_GUIDE.md` §4). The checkers only ever see expanded clauses. Specs
  reference the application by name (tools, config keys, functions, cases); `validate_spec` reports names the
  current product model does not have.

## Gotchas

- Reformatting files under `traceeval/sut/` can move the literal text anchors used in
  `traceeval/mutation/catalog.py` (the table is excluded from the formatter); run `pytest` afterwards and re-anchor
  failures.
- Skills' `## Procedure` blocks are shown to the model as numbered steps
  (`sut/harness/skills.py::render_procedure`: included skills written out, settings with their values);
  the YAML in them must stay parseable and its step keys are documented in `sut/harness/skills.py`.
- The tests replay Gemma's recorded answers, keyed by the exact request (`traceeval/llm/cache.py`). Anything a
  prompt is built from (skills, agent definitions, config values, the rendering, tool schemas and results,
  fixtures, case requests) changes the key: replays then miss (`INFRA_INVALID` with `CacheMiss`). Record the
  missing answers with `TRACEEVAL_BACKEND=vllm pytest -q` and commit `tests/cassettes/gemma.jsonl`; to drop
  answers nothing asks for any more, delete the file first and record everything again.
- `runs/*/history/*.jsonl` include line-level coverage and are large; do not commit them. For the same reason a
  history recorded before a change to `traceeval/sut`, a comment included, no longer fits `traceeval check` (lines
  move, requests change): the check refuses it (`experiment/manifest.py::drift`); record or refresh a new one.
  Versioned generations use their own sealed source snapshot instead of the current workspace app. Do not edit
  `traceeval/sut/` or the catalog while a recording runs: its steps read both more than once.
- A Gemma recording made before cassettes were kept gets its cassette from `tests/cassettes/gemma.jsonl` the first
  time it is replayed, which works while that file still holds the answers of the recording's app. Qwen's and
  gpt-oss's recordings have no such source: `traceeval replay-first` refuses them until their baseline is
  recorded again.
- Any edit under `traceeval/selection/`, a comment included, changes `selection_digest()` (`experiment/manifest.py`):
  the frozen studies (`scripts/analysis/gptoss_*.py`, `scalability*.py`, `sparse_*.py`) then refuse to run, and
  cached stop values are recomputed once. Their plans hold the selection code of commit `935aa2d`: run them there.
- Record experiments on Python 3.12: on 3.15 coverage.py uses its sys.monitoring core, which does not support the
  per-test dynamic contexts (warning `no-sysmon-context`), so observed code dependencies may be incomplete.
