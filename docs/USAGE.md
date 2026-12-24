# Usage guide

## Install
```
pip install .                 # core
pip install ".[browser]"      # real-browser tiers (Cloudflare-style blocks)
pip install ".[ai]"           # LLM extraction fallback
```
Settings live in a `.env` file (see `.env.example`). A source checkout uses its own `.env`; an installed copy uses `./.env` if present, otherwise `~/.scrapescout/.env`. Override with `SCRAPESCOUT_ENV=/path/to/file`.

## Commands
| Command | What it does |
|---|---|
| `scrapescout` | Interactive menu |
| `scrapescout find "<query>" [--limit N]` | Describe the leads you want; writes a ranked `prospects_*.csv` |
| `scrapescout lead <url>` | Normalized lead (JSON) from a profile link or any page |
| `scrapescout check [--json]` | Reads one well-known public account per platform and tries each search engine, so you can see what works from your connection |
| `scrapescout --verbose` | Debug logging to the console and the log file |

### Writing a `find` query
Plain English works: `yoga studio owners in Austin with 5k+ followers on instagram`. More that is understood:

- Follower ranges: `fewer than 10k followers`, `more than 5k but less than 50k`, `5k-50k`, `around 10k followers` (half to double).
- Places: `in Berlin`, `from London`, `London based ...`, `..., Austin TX`, `in New York City or Boston`.
- Platforms to skip: `not on linkedin`, `except tiktok`.

The plan is shown before the search starts. A `note` there names anything that was understood but can't be checked, such as an age (`under 30`).
Recognised parts: platforms (`instagram`, `tiktok`, `youtube`, `linkedin`, `github`, `twitch`, `pinterest`, `linktree`, plus `ig`/`yt`), a location after `in`/`near`/`based in`, and follower ranges (`5k+`, `over 2.5k`, `under 50k`, `between 5k and 50k`, `1m+ subscribers`). Everything else is treated as what to search for. With no platform named, Instagram, TikTok and YouTube are searched.

### Where `find` searches
GitHub leads come from GitHub's own user search and need no setup. The other platforms need a web search:

1. **Brave Search API** (`SCRAPESCOUT_BRAVE_KEY`, or Settings > 9): the dependable choice.
2. **Your own SearXNG server** (`SCRAPESCOUT_SEARXNG_URL`), with `json` listed under `search.formats` in its `settings.yml`.
3. **DuckDuckGo**: used when nothing else is set or the others fail. It often answers with a robot check, which ScrapeScout reports and does not try to get past.

### Reading the CSV
`email_url` and `phone_url` are the exact pages where the address or number was found, so you can check any lead yourself.

`email_status` says what the mail server check proved, and `email_status_reason` says why:

| Status | Meaning |
|---|---|
| `valid` | The server accepts this address and refuses a made-up one |
| `invalid` | The server or DNS says the address cannot receive mail |
| `catch_all` | The domain accepts any address, so nothing is proven |
| `unknown` | The check could not be completed (blocked port, greylisting, policy refusal) |

Guessed addresses the server did not confirm are listed in `possible_emails`, never in `email`.

`quality_score` (0-100) ranks leads; `score_explain` lists every point and why. A lead found on several platforms is merged into one row (`platforms`, `total_reach`), but only on real proof, such as the same published email, a link between the profiles, or a distinctive username plus the same name. A shared office phone, company website or `info@` address is not enough. Likely but unproven matches stay as separate rows that name each other in `possible_duplicate_of`. A `?` or `followers_unknown=True` means the follower count could not be read, so the range filter was not applied to that lead.

## How scraping stays alive
Each platform scraper tries its own parser first. If the page layout changed, the lead is recovered from JSON-LD/OpenGraph data, then from selectors learned earlier, then (if `SCRAPESCOUT_LLM` is set) from an LLM, which also teaches the next run new selectors. Menu item 13 (Scraper Health) shows which tier served each platform.

## Settings
| Variable | Default | Meaning |
|---|---|---|
| `SCRAPESCOUT_PROXY` / `_PROXY_FILE` / `_FREE_PROXY` | none | Proxy options |
| `SCRAPESCOUT_ENGINE` | `auto` | `auto`, `http`, `stealth`, `browser`, `legacy` |
| `SCRAPESCOUT_HOST_DELAY` | `0.3` | Seconds between requests to one host |
| `SCRAPESCOUT_RETRIES` | `2` | Backoff retries on HTTP 429/5xx |
| `SCRAPESCOUT_BRAVE_KEY`, `_SEARXNG_URL` | none | Search for `find` |
| `SCRAPESCOUT_LLM`, `_LLM_KEY`, `_LLM_URL` | off | LLM fallback |
| `SCRAPESCOUT_LOG_JSON` | off | JSON-lines log file |
| `SCRAPESCOUT_HOME` | `~/.scrapescout` | Cache and logs |
Older `OPENSCRAPPER_*` and `SCOUT_*` names still work, and an existing `~/.openscrapper` folder keeps being used.

## Files it writes
`~/.scrapescout/healing.db` (learned selectors, tier stats), `~/.scrapescout/logs/scrapescout.log` (rotating, secrets redacted), `prospects_*.csv` and `*_export_*.csv` in the current directory.

## Limits to know about
- Discovery uses a search engine's HTML results; it can be rate-limited or blocked.
- LinkedIn needs your own `li_at` cookie; GitHub's API allows 60 requests/hour without a token.
- Scraping can break a site's terms of service. Respect them and applicable privacy law when contacting people.
