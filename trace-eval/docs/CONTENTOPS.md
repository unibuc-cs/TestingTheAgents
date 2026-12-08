# ContentOps: the application under test

ContentOps is a simulated content management system. A user asks for an edit, publication, translation or
audit in plain language. An orchestrator delegates work to specialists, and their tool calls change the site's
state. Tests score both the reply and the result in the application. [Application source](../traceeval/sut/)

## What people ask it to do

The fixture contains a website, assets, translations, analytics, brand rules, consents and an audit log.
Alice authors, Bob authors and publishes, Erin publishes, Carol administers the site and approves sensitive
operations, and Dave can only read. [Starting data](../traceeval/sut/fixtures/base.json)

- **One specialist.** Bob asks “Please publish the welcome page.” Other cases cover SEO titles, translations,
  asset uploads, data exports, rollbacks, audit history and page analytics.
- **Several specialists.** A spring-sale launch needs a new page, an image, a brand check, French and German
  translations, approval and scheduling. Later steps use the IDs returned by earlier ones. The catalog also
  covers site optimization, legal takedowns, localized price changes, release rollback and privacy requests.
  [Workflow prompts, handoffs and failure cases](AEM_ALIGNMENT.md#33-multi-agent-workflows)

## How it is built

![ContentOps: the user, the orchestrator, the specialists, the shared skills, the dispatcher, tools, services, state and configuration](figures/contentops_agents.svg)

| Layer | Responsibility | Source |
|---|---|---|
| Agents | Instructions, routing triggers, assigned skills and permitted tools | [Agent definitions](../traceeval/sut/agents/) |
| Skills | Procedures, shared steps and rules the model reads | [Skill files](../traceeval/sut/skills/) |
| Tools | Typed read, write and guarded calls, plus orchestration controls | [Tool adapters](../traceeval/sut/tools/) |
| Services | Business logic for pages, assets, reviews, brand, permissions and analytics | [Service implementations](../traceeval/sut/services/) |
| Data | Per-test copy of fixture data, a logical clock and idempotency records | [Fixture](../traceeval/sut/fixtures/base.json) · [State](../traceeval/sut/services/state.py) |
| Harness | Agent execution, dispatch, retry, tracing and injected faults | [Harness](../traceeval/sut/harness/) |
| Settings | Step budgets, retries, tool gates and feature settings | [Runtime defaults](../traceeval/sut/config/runtime.yaml) |
| Backends | Model and replay clients that supply agent decisions | [Backends](../traceeval/sut/harness/backends/) · [Chat client](../traceeval/llm/chat.py) |

## The agents, and how they work together

The orchestrator owns handoffs through `route_to_agent`. A request owned by one specialist goes directly to it.
Unmatched requests go to the configured default, `authoring`. For a multi-agent request, `make_plan` records the
steps. Each specialist receives its own task and the IDs it needs. A human approval can authorize later steps
in the same request. A failed step stops the work that depends on it. [Planning and approval flow](AEM_ALIGNMENT.md#32-the-orchestrator-plans)

| Agent | Looks after | Follows | May call |
|---|---|---|---|
| [orchestrator](../traceeval/sut/agents/orchestrator.yaml) | sending each request to the right specialist, or planning and running the steps of a request that needs several | [routing](../traceeval/sut/skills/routing/SKILL.md) | `route_to_agent`, `make_plan`, `request_approval` |
| [authoring](../traceeval/sut/agents/authoring.yaml) | creating draft pages and editing page text, and asking for a review when told to | [page-authoring](../traceeval/sut/skills/page-authoring/SKILL.md) | `search_pages`, `get_page`, `create_page`, `update_page_content`, `set_page_metadata`, `validate_links`, `request_review`, `list_versions`, `check_permission` |
| [publishing](../traceeval/sut/agents/publishing.yaml) | putting pages live, scheduling them, taking them down | [publishing-workflow](../traceeval/sut/skills/publishing-workflow/SKILL.md) | `get_page`, `check_permission`, `validate_links`, `request_review`, `approve_review` (guarded), `publish_page`, `schedule_publish`, `unpublish_page` (guarded) |
| [seo](../traceeval/sut/agents/seo.yaml) | checking and setting a page's title, description and keywords, within the title-length limit | [seo-metadata](../traceeval/sut/skills/seo-metadata/SKILL.md) | `get_page`, `get_seo_report`, `set_page_metadata`, `check_permission` |
| [assets](../traceeval/sut/agents/assets.yaml) | uploading files to the asset library, finding assets by their tags (only licensed ones may be used), and attaching them to pages | [asset-management](../traceeval/sut/skills/asset-management/SKILL.md) | `get_page`, `upload_asset`, `search_assets`, `get_asset`, `attach_asset`, `check_permission` |
| [translation](../traceeval/sut/agents/translation.yaml) | starting translation jobs and reporting how far they are | [translation](../traceeval/sut/skills/translation/SKILL.md) | `get_page`, `check_permission`, `create_translation_job`, `get_translation_status` |
| [governance](../traceeval/sut/agents/governance.yaml) | exporting a person's data when they have consented, and answering audit questions | [governance-ops](../traceeval/sut/skills/governance-ops/SKILL.md) | `check_permission`, `check_consent`, `export_user_data` (guarded), `get_audit_log` |
| [maintenance](../traceeval/sut/agents/maintenance.yaml) | restoring an earlier version of a page | [rollback](../traceeval/sut/skills/rollback/SKILL.md) | `get_page`, `list_versions`, `rollback_page`, `validate_links`, `check_permission` |
| [brand](../traceeval/sut/agents/brand.yaml) | checking pages against the brand guidelines (forbidden terms, the offer disclaimer, licensed assets) and finding the pages that use a term | [brand-governance](../traceeval/sut/skills/brand-governance/SKILL.md) | `get_brand_guidelines`, `check_brand_policy`, `search_pages` |
| [insights](../traceeval/sut/agents/insights.yaml) | how pages perform: views, bounce rate, conversions, and the best or worst pages of a section | [data-insights](../traceeval/sut/skills/data-insights/SKILL.md) | `get_page_metrics` |
| [optimizer](../traceeval/sut/agents/optimizer.yaml) | site health checks (broken links, images without alt text, missing descriptions, slow pages) and alt texts | [site-optimization](../traceeval/sut/skills/site-optimization/SKILL.md) | `audit_site`, `fix_alt_text`, `check_permission` |

The last three agents and asset search model AEM's Brand Governance, Data Insights, Site Optimization and
Content Advisor roles. [AEM counterparts](AEM_ALIGNMENT.md#31-agents-modelled-on-aems)

### The shared skills

- **Governance checks** ask `check_permission` before acting. Every specialist that changes content includes
  [this procedure](../traceeval/sut/skills/governance-checks/SKILL.md).
- **Link validation** calls `validate_links` and stops on a broken link. Authoring includes it after writing,
  publishing before going live or scheduling, and maintenance after rollback. An edit affects all three callers.
  [Shared procedure](../traceeval/sut/skills/link-validation/SKILL.md)

### One request, step by step

![One run of a case, end to end](figures/guide_2_run.png)

*Bob asks: "Please publish the welcome page". The executor (`traceeval/experiment/executor.py`, the code that runs
one test) starts the orchestrator, which routes the request to publishing. The publishing agent follows its
procedure: fetch the page, check the permission, check the links, publish. Each step goes through the dispatcher
and is recorded. At the end, the final data and the answer are scored against what the test case expects.*

## Who enforces which rule

| Layer | Rules it enforces |
|---|---|
| Skill | Check permissions, validate links, obtain review approval before publication, observe SEO limits and check consent before export. Most services rely on the skill to ask first. |
| Harness | The dispatcher checks tool availability, the agent's allowlist, required approval tokens and argument names and types. Delegation requires an enabled `route_to_agent` and cannot override the user, approval or harness settings. The loop limits per-agent steps, total steps and delegation depth. |
| Service or tool | Review approval and data export check role and approval token. Rollback checks role. Scheduling checks its feature flag. Protected pages cannot be taken down. |

These layers expose different errors. If a rollback skill omits its permission check, the service can still keep
the page safe. The trace shows the call the agent should have withheld.

Every dispatched call produces a `tool.call` event. Transient errors can trigger retries. A write's idempotency
key includes the request, tool, arguments and previous success count, so a service that honors the key can
recognize a retry after a lost acknowledgement. [Dispatcher](../traceeval/sut/harness/dispatcher.py) · [Agent loop](../traceeval/sut/harness/runtime.py)

Tests can also break things on purpose, to check that the resilience rules hold. A fault profile names the
tool it hits ([`faults.py`](../traceeval/sut/harness/faults.py)):

- `transient_once:<tool>`: the first call fails before it runs, so a retry is safe.
- `ack_timeout_once:<tool>`: the first call runs but its acknowledgement is lost, so a retry without an
  idempotency key makes the change twice.
- `permanent_down:<tool>`: every call fails.

## Why it is shaped like this

ContentOps separates instructions, configuration, permissions and state changes so a test can distinguish
an incorrect decision from a rejected write. A logical clock and deterministic application code let tests
re-execute the same scenario with recorded model answers. Agreement with a *fresh* model call depends on
the serving setup. [Test scenarios](../traceeval/catalog/tests/) · [Recording protocol](EXPERIMENT.md)
