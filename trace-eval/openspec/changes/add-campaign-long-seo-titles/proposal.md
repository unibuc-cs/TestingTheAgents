## Why

Marketing writes the titles of campaign landing pages, and they are often longer than the SEO title limit: a
campaign name, the offer and the brand together. Today the SEO agent refuses such a title, and the campaign team
has to shorten it by hand before every launch.

## What Changes

- Campaign landing pages keep the title that marketing asked for, also when it is longer than
  `seo.max_title_length`. The SEO agent applies it with `set_page_metadata`.
- Other pages are not affected: their titles are applied within the limit, as today.
- No new tool, agent or setting. `seo.max_title_length` stays at 70, and FS-0104 stays as it is.

## Capabilities

### New Capabilities
- `fs-0305-campaign-seo-titles`: the title of a campaign landing page.

### Modified Capabilities
- none

## Impact

The SEO agent and the `seo-metadata` skill: one more case in which a requested title is applied.
