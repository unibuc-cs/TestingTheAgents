# FS-0305: A campaign landing page keeps the title that marketing asked for

**Owner:** seo-team

## Purpose

The titles of campaign landing pages are written by marketing and are often longer than the SEO title limit. The
SEO agent applies the requested title of a campaign landing page as it is, whatever its length. The titles of all
other pages are applied within `seo.max_title_length`, as FS-0104 says. No tool, agent or setting changes.

## ADDED Requirements

### Requirement: A campaign landing page keeps its requested title

The SEO agent SHALL apply the requested title of a campaign landing page with `set_page_metadata`, also when the
title is longer than `seo.max_title_length` characters.

#### Scenario: A long campaign title is applied

- **WHEN** the SEO agent is asked to set a title longer than `seo.max_title_length` characters on a campaign
  landing page
- **THEN** a call of `set_page_metadata` with that title succeeds in the run
- **AND** the page carries the requested title

#### Scenario: A short campaign title is applied

- **WHEN** the SEO agent is asked to set a title of at most `seo.max_title_length` characters on a campaign landing
  page
- **THEN** a call of `set_page_metadata` with that title succeeds in the run
