# Decision log

Format: ID, date, status, decision, why, alternatives.

## D-007: Rename to ScrapeScout (2026-12-24)
- Status: accepted
- Decision: **ScrapeScout**, joining Scout (the project this grew from) and OpenScrapper. Command and entry point are `scrapescout` / `scrapescout.py`; settings use `SCRAPESCOUT_*`.
- Why: "scrapper" is a common misspelling and "OpenScraper" is a crowded name. On 2026-12-24 `scrapescout` was unused on PyPI and npm. No trademark search was done.
- Compatibility: `OPENSCRAPPER_*` and `SCOUT_*` settings are still read, and an existing `~/.openscrapper` folder keeps being used.
- The GitHub repo was renamed from `OpenScapper` to `ScrapeScout` the same day; GitHub redirects the old links.

## D-010: X only through the user's own Agent Reach (2026-12-28)
- Status: accepted
- X needs a login. Agent Reach (MIT) is called as a separate program the user installs and signs in to; it is not a dependency and none of its code is copied.
- It must be switched on in ScrapeScout too, because its first call downloads a browser and may copy a login from Chrome, and because the user's account is at risk.
- A refusal, rate limit or missing login ends X for that run; it is not retried another way.
- Its Facebook reader (name and follower count only) and LinkedIn reader (jobs only) give no contactable leads, so they are not used.

## D-009: Firecrawl as a separate, optional browser (2026-12-28)
- Status: accepted
- Firecrawl is AGPL-3.0 and ScrapeScout is MIT, so it is run unmodified as its own container and used over HTTP; none of its code is copied. The image is pinned by digest because its request format is internal to Firecrawl.
- Its hosted service is not used: it costs money and would send the visited addresses to a third party.

## D-008: Free sources first (2026-12-25)
- Status: accepted
- `find` must work without paid keys. OpenStreetMap answers "which businesses are there", SearXNG on the user's own computer answers "which profiles match", platforms with their own search are asked directly.
- Robot checks are respected, sites whose robots.txt forbids automated search (Mojeek) are not used, and map answers are cached because those servers are shared.

## D-001: Project name (2026-11-05)
- Status: superseded by D-007
- Decision: **OpenScrapper**. Entry point is `openscrapper.py`; update checker and links point to `ayushks1ngh/OpenScapper`.
- Note: the GitHub repo is spelled `OpenScapper` (one "r" fewer). Rename the repo to `OpenScrapper` on GitHub, then update the URLs (grep `OpenScapper`).
- Follow-up D-005: `SCOUT_*` env vars kept for now to avoid breaking existing `.env` files.

## D-002: Attribution (2026-11-04)
- Status: accepted
- Decision: keep the original MIT copyright notice in `LICENSE`, credit Scout, Scrapling and ScrapeGraphAI in README and `docs/CREDITS.md`. Differentiate through real new functionality, not by hiding lineage.
- Why: MIT requires retaining the notice; honesty; real differentiation is stronger anyway.

## D-003: Selector cache storage (2026-11-05)
- Status: accepted
- Decision: SQLite at `~/.openscrapper/healing.db` (`OPENSCRAPPER_HOME` overrides). Stores learned selectors and per-run tier stats.
- Why: needs queries for the health report and safe concurrent writes from worker threads.

## D-004: LLM is optional (2026-11-04)
- Status: accepted
- Decision: all LLM features stay off unless `SCOUT_LLM` is set; core pipeline works without it.
- Why: cost, privacy, offline use.

## D-006: API-based scrapers stay off fetch() (2026-11-05)
- Status: accepted
- github (REST JSON), twitch (GraphQL POST), linkedin (cookie session) are not HTML scraping and have no anti-bot problem worth a browser tier; `fetch()` is GET-only.
- Revisit if a POST/session mode is added to `fetch()` (likely needed for Phase 1 healing of linkedin).

## D-005: Env var prefix (2026-11-05)
- Status: accepted and implemented
- `OPENSCRAPPER_*` wins, `SCOUT_*` still read as a fallback. Settings screen writes the new names and removes the legacy line. Plan to drop the fallback in v2.
