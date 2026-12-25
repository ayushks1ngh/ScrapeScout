# Architecture

## Current state
```
scrapescout.py           launcher for a source checkout
scrapescout/__main__.py  entry point: argv handling, main loop, subcommands
scrapescout/version.py   the one place the version is written
scrapescout/cli/
  ui.py                   console, theme, banner, menu, shared display helpers
  flows.py                per-platform interactive flows, scrape -> enrich -> export loop
  settings.py             settings screen, export browser
  smart.py                smart scrape, find, any-URL lead, health report
  updates.py              background release check
scrapescout/scrapers/
  fetch.py                tiered fetch: http -> stealth -> browser (Scrapling), legacy httpx
  ai.py                   optional LLM extraction (ScrapeGraphAI), uses fetch() for pages
  stealth.py, utils.py    proxy / UA / text helpers
  instagram|tiktok|pinterest|youtube|linktree   platform scrapers (on fetch() + healing)
  github|linkedin|twitch  platform scrapers (direct API clients)
  contacts.py             emails, phones, links out of text/HTML
  emailguess.py           naming patterns, SMTP verification, source scoring, company domains
  enrichment.py           LeadEnricher: orchestrates the evidence into one scored lead
```

## Target design
```
CLI / (later) API
      |
  Pipeline  discover -> scrape -> enrich -> score -> export
      |
  Scraper (per platform or generic)
      |  Tier 1 selectors -> Tier 2 Scrapling adaptive -> Tier 3 LLM  (+ selector cache)
      |
  fetch()   http -> stealth -> browser
```

Principles:
- Everything fetches through `fetch()`; no scraper talks to the network directly.
- LLM use is optional and last-resort, to control cost and keep the tool usable offline.
- One lead schema shared by all scrapers and the exporter.

## Phase 3-4 modules
- `scrapescout/lead/`: `detect.py` (URL -> platform/account), `any_url.py` (`lead_from_url`)
- `scrapescout/prospect/`: `query.py` (text -> SearchPlan), `discover.py` (search-engine profile discovery), `pipeline.py` (scrape -> enrich -> filter -> dedupe -> score -> rank -> CSV)
- `scrapescout/quality/`: `identity.py` (same-person evidence, noisy-or, threshold 0.8), `merge.py` (clusters + merged lead), `scoring.py` (0-100 with reasons)

## Open design questions
- Where the selector cache lives (SQLite vs JSON) -> D-003
- How discovery finds candidates without official search APIs -> Phase 3

## Phase 1 design: self-healing extraction (`scrapescout/healing/`)

Each platform keeps its existing parser (tier 1). When it returns nothing or an invalid lead, `heal()` walks the ladder and stops at the first valid result:

| Tier | Source | Cost |
|---|---|---|
| 1 `primary` | the platform's own parser (regex / embedded JSON) | free |
| 2 `generic` | structured data on the page: JSON-LD, OpenGraph, `<meta>` | free |
| 3 `learned` | CSS selectors previously learned for this platform (SQLite) | free |
| 4 `llm` | ScrapeGraphAI extraction (`ai.py`), only if `SCRAPESCOUT_LLM` is set | paid/slow |

Learning: when tier 4 succeeds, `induce` locates each returned value in the DOM and derives a CSS selector for it. Selectors are stored per `(platform, field)` and become tier 3 on the next run, so the LLM is paid for once per layout change, not once per lead.

Modules:
- `schema.py`: `Lead` fields, `normalize()`, `is_valid()`
- `cache.py`: SQLite store (selectors + per-run tier stats), default `~/.scrapescout/healing.db` (override `SCRAPESCOUT_HOME`)
- `generic.py`: tier 2 extractors (stdlib only)
- `induce.py`: value -> CSS selector
- `engine.py`: `heal()` orchestration and stats
- CLI: a "Scraper health" screen showing which tier served each platform recently

Validity rule: a lead is valid if it has a username or full name, `follower_count` is a non-negative int, and any email is well formed.
