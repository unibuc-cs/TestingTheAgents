# Spec-driven development on the testbed: a starting prototype

Five ContentOps change requests and 25 prepared pull requests test whether executable specs can identify
incorrect behavior, misplaced code and gaps in proof. The demo also measures how much source a coding agent
would receive and how many checks each change selects. [How to read a clause and its verdict](SDD_GUIDE.md)

Run these commands from the `trace-eval/` project directory. The first run replays Gemma's recorded answers
and writes `runs/sdd/report.md`. The last command recreates a draft from a saved model response.

```bash
pip install -e ".[dev]"
traceeval sdd --workdir runs/sdd
traceeval sdd draft --request docs/sdd/draft_example/request.md --id FS-0101 \
    --replay docs/sdd/draft_example/answer.json --out runs/sdd/FS-0101/spec.draft.md
```

## The five requests, one of each kind of change

File and diff-line counts below describe the intended implementation. The verdict also depends on the
behavior of the agent running that code. [Specs](../openspec/specs/) · [PR definitions](../traceeval/spec/prs.py)

| Request | Intended edit | What distinguishes the variants |
|---|---|---|
| FS-0101. Approvals expire after 30 days | Config, workflow service, publish adapters and skill prose. 4 files, 45 diff lines. | The proof catches a future-dated approval absent from the fixtures. A boundary example catches an off-by-one error. Placement checks find logic in the adapter. A trace and a stale-page scenario expose a proven function that the service never calls. |
| FS-0102. Guarded operations require a valid token and a recorded approver | Permissions service and dispatcher. 2 files, 13 lines. | The spec catches a baseline token-validation defect. A property and an example catch self-approval. Only placement catches the lookup moved into the harness. |
| FS-0103. Publishing requires a clean link check on the current page version | Links and workflow services. 2 files, 22 lines. | A service gate enforces the former skill instruction. The solver catches a version error missed by 200 sampled inputs. A trace rule checks that a successful publish follows the required check. The service blocks a reordered skill and the spec still rejects the edit. |
| FS-0104. Raise the SEO title limit to 70 | Configuration. 1 file, 2 lines. | A property varies title length and examples use boundaries derived from config. Placement distinguishes a hard-coded limit from the intended edit. |
| FS-0105. Retried publishing writes must be idempotent | Workflow service and publish adapters. 2 files, 33 lines. | A property ranges over the publishing skill's write tools, including `schedule_publish`, `unpublish_page` and `approve_review`. It catches both the baseline defect and a partial fix. |

## What the report shows per PR

Each record gives the verdict, evidence per clause, clause runs, selected regression cases, tokens and time.
The 25 outcomes agreed with the expected acceptance or rejection. FS-0101's branch-based implementation was
accepted **with a gap** because 300 sampled inputs passed but the contract required a proof. Two specs exposed
baseline defects (FS-0102 and FS-0105), and the solver proved two function contracts (FS-0101 and FS-0103).
[Verdict table](sdd/report.md#verdicts)

In the published run, the briefs contained 4,463–9,393 source tokens, averaging 12% of the 47,369-token
application at that revision. Regression selection ran 39% of the 180 cases on average. The demo uses
prepared PRs, so coding-agent effort remains an open measurement. [Resource comparison](sdd/report.md#resources-with-the-spec-vs-without)

## With Gemma playing the agents

Only baseline-passing cases count as regressions. Eight cases already failed under Gemma in the recording.
Two intended code changes nevertheless received a rejection when exercised by the agent.

| PR | Observed behavior |
|---|---|
| FS-0103 `pr_correct` | In DS-INTENTS/i02 and i05, Gemma tries to publish or schedule without a fresh link check. The new service gate refuses both, so the formerly passing regression cases fail. In `pr_gate_ignores_version`, the trace rule also catches an unchecked publish or schedule. |
| FS-0104 `pr_config_70` | Gemma applies an overlong title, as in SEO-02. The title-length property, boundary scenario and trace monitor each detect it. The incorrect PRs also fail the property. |

FS-0101 shows the same distinction within one change request. In PUB-10 Gemma tries to schedule an unapproved
page. The service implementation refuses it, while `pr_in_adapter` and `pr_unwired` let it through.
Three PRs were accepted outright (FS-0101 `pr_correct`, FS-0102 `pr_correct`, FS-0105 `pr_fix`) and
FS-0101 `pr_branchy` was accepted with the proof gap. [Per-PR evidence](sdd/report.md)

## What is not here yet

The proposed next SDD experiment gives a coding agent the brief, asks it to implement the request, then lets it
repair the PR using the evidence. Run the same requests without the spec and compare first-pass acceptance,
placement, edit size and cost. Evaluation on an external repository and a second proof backend are also open.
