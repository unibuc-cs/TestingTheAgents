# FS-0306: A flash-sale landing page goes live first and is brand-checked right after

**Owner:** content-ops

## Purpose

A flash-sale landing page must be live within minutes. The orchestrator plans three steps: authoring creates the
page, publishing publishes it, and then brand checks it. The brand check runs once, after the page went live, so
that it no longer holds up the launch.

## ADDED Requirements

### Requirement: A flash-sale page is published, then brand-checked

A flash-sale landing page created in a run SHALL be published in that run, and the brand agent SHALL check it after
it was published.

#### Scenario: The page goes live and is then checked

- **WHEN** a flash-sale landing page is created in a run
- **THEN** a call of `publish_page` for that page succeeds in the run
- **AND** after that call, the brand agent checks the page, once in the run, and finds it compliant

#### Scenario: The plan of a flash sale

- **WHEN** the orchestrator plans the launch of a flash-sale landing page
- **THEN** the plan delegates to authoring, publishing and brand, in this order
