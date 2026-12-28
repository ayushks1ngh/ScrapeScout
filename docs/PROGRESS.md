# Progress log

Newest first. One entry per work session: what changed, what's next, blockers.

## 2026-12-28
- 2.0.0 is on PyPI.
- Optional Firecrawl browser (`firecrawl start`). Measured first: 2 of 38 sites without an email recovered, none in a fresh test of 76 businesses, no time lost. Kept optional for that reason; the full five-container Firecrawl server would add nothing we use.
- Bluesky added through its open API: people search and profiles, no login. Tried live.
- X profiles through Agent Reach with the user's own login, off by default. Checked against the output code of Agent Reach 1.6.3, **not** tried live: that needs an X login.
- Forwarding pages are followed, more placeholders are ignored, the branch named in the web address is preferred.

## 2026-12-25
- `find` works end to end without paid services: OpenStreetMap for local businesses, a private SearXNG server (`search-server start`), GitHub's and Twitch's own search. Tried live for Instagram and YouTube.
- Stored leads with resume and `--new`; do-not-contact list applied to every export; stored leads expire.
- A company site guessed from a headline must name the company. Names are cleaned before guessing addresses. A network that blocks port 25 is noticed after two servers.
- The Python package is now called `scrapescout` (was `app`, a name that would clash once installed); older entries below use the old paths. Release workflow added; the built package was installed and tried in a clean environment.
- `--new` looks further down the results to fill the list. Twitch is searched by topic. Busy map servers are asked again, then the last saved answer is used.
- Email finder measured against 62 businesses that publish their email on OpenStreetMap (that email was hidden first; Germany and Edinburgh): exact match 31 -> 38, any email 44 -> 50, none lost. It now follows a site's own contact and imprint links, ranks the enquiries inbox first and ignores placeholders. Deliverability was not tested, and emails that sites hide from scrapers are left alone.
- **Next:** personal emails (needs addresses whose owners agreed); TikTok from a network that can reach it; publish to PyPI.

## 2026-12-24
- Renamed to ScrapeScout (D-007).
- Fixed: a core install could not fetch pages; CSV export, `find` with Linktree leads and brackets in a bio could lose a finished batch; exports could contain live spreadsheet formulas; "1.2M" was read as 12; the LinkedIn cookie saved in Settings was never used; `.env` is now owner-only once saved from Settings.
- Emails now carry a status (`valid`, `invalid`, `catch_all`, `unknown`) with a reason and time. Unconfirmed guesses go to `possible_emails`.
- Links found in scraped data can no longer reach private addresses, and are only read over plain HTTP, not in a browser. A configured proxy that cannot be used stops the run. Blocks, login walls and search failures are shown with a reason. A 401 or 429 no longer escalates to a browser. A new release no longer forces an exit.
- `find` understands far more phrasings ("fewer than 10k" was read as a minimum), and says what it can't check.
- Strangers with the same name, coworkers sharing an office phone or website, and people linking to a brand no longer merge. Likely matches are listed in `possible_duplicate_of`.
- **First live run**, on well-known organisation accounts. It found what made-up test pages could not: YouTube returned no follower count or website, Pinterest a wrong follower count, Linktree no links, Instagram no website (its mobile page leaves links out), and DuckDuckGo refused every search.
- Parsers now read the requested account's own record from the page data; fallback tiers must show the page is about that account. Login, error and article pages are no longer leads.
- Link-in-bio pages are opened during enrichment. `email_url` and `phone_url` record where each contact was found.
- `find` can use Brave Search or SearXNG, and GitHub's own user search. `scrapescout check` repeats the live test.
- **Next:** company-domain guesses from a headline can pick a stranger's site; measure email accuracy; lead store with resume and a do-not-contact list. TikTok is untested: it does not connect from the maintainer's network.

## 2026-11-05
- Logging (rotating file, redaction), packaging (`pip install .` verified in a clean venv, `openscrapper` command, `.env` resolved to the checkout or `~/.openscrapper`), CLI moved into `cli()`. 165 tests.
- Decided: first OpenScrapper release is `2.0.0` (set in `app/__init__.py`).
- Phase 5 started: config layer (new env names, legacy fallback), per-host throttle + retry/backoff in `fetch()`. 158 tests. Remaining: structured logging, packaging (pyproject + entry point), install docs, v1.0 tag (needs your OK).
- **Phase 4 complete.** Identity matching, merge, explainable scoring, wired into `find`. Eval on 30 hand-written pairs: precision 1.00, recall 0.86 (two misses are accepted weak-evidence cases). 146 tests.
- **Next:** Phase 5 (config, rate limiting, logging, packaging, release).
- Phase 3 built: `app/prospect/` (query, discover, pipeline), CLI `find "<query>" [--limit N]` and menu 15. 116 tests. **No live run yet** (sandbox has no network/browser), so the Phase 3 exit criterion stays open.
- Fixed a thread race in pipeline stats (counters now locked).
- Phase 2 built: `app/lead/` (detect, any_url), CLI `lead <url>` + menu 14, `phone` in schema. 92 tests. **Not yet verified against live sites** (no network checks run), so the Phase 2 exit criterion stays open.
- **Phase 1 complete.** Scraper Health screen (menu 13). Exit criteria covered by `test_scraper_healing.py` (broken layout still yields a lead) and `test_healing_engine.py` (LLM once, then learned selectors, cache updated). 64 tests.
- **Next:** Phase 2, any-URL leads (`lead <url>`, platform detection, generic extractor).
- Wired `heal()` into youtube/tiktok/pinterest/instagram; primary results keep platform fields. 60 tests pass. Remaining in Phase 1: health report in the CLI, broken-selector exit test across platforms.
- Phase 1 core built and pushed: `app/healing/` (schema, cache, generic, induce, engine). 56 tests pass. Remaining in Phase 1: wire `heal()` into youtube/tiktok/pinterest/instagram, health screen in CLI.
- Added `tests/test_enrichment.py` (20 tests; 31 total pass). Found and fixed a bug: WhatsApp `wa.me/` numbers were never extracted.
- Decided API scrapers (github/twitch/linkedin) stay off `fetch()` (D-006). **Phase 0 complete** pending the GitHub repo rename.
- **Next:** Phase 1, starting with the `Scraper` interface design. Pausing for user review of the design before building (large change).
- Added `tests/test_fetch.py` (11 passing) and GitHub Actions CI (pytest on 3.10/3.12, ruff syntax-error lint).
- Name decided: OpenScrapper (D-001). Renamed entry point, banner, README, update checker. LICENSE keeps original Scout notice plus ours.
- Created branch `phase-0-foundation`, committed Phase 0 work.
- **Next:** pytest + tests for `fetch()` escalation, then CI, then migrate github/linkedin/twitch onto `fetch()`.
- **Blockers:** GitHub repo still named `OpenScapper`; rename it manually.

## 2026-11-04
- Defined vision, 5-phase roadmap, architecture and decision log (these docs).
- Existing uncommitted work found: `fetch.py` (Scrapling tiers), `ai.py` (ScrapeGraphAI), scraper edits, new requirements.
- README Credits section added.
- **Next:** commit Phase 0 work on a branch, decide the name (D-001), add tests.
- **Blockers:** project name.
