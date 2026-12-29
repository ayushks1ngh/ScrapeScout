# Usage guide

## Install
```
pip install scrapescout       # or `pip install .` in a checkout
scrapling install            # optional: downloads a browser for sites that need one
pip install "scrapescout[ai]" # LLM extraction fallback
```
Settings live in a `.env` file (see `.env.example`). A source checkout uses its own `.env`; an installed copy uses `./.env` if present, otherwise `~/.scrapescout/.env`. Override with `SCRAPESCOUT_ENV=/path/to/file`.

## Commands
| Command | What it does |
|---|---|
| `scrapescout` | Interactive menu |
| `scrapescout find "<query>" [--limit N] [--new]` | Describe the leads you want; writes a ranked `prospects_*.csv` |
| `scrapescout search-server start\|stop` | Free private web search for `find` (needs Docker) |
| `scrapescout firecrawl start\|stop` | Real browser for sites that need one (needs Docker) |
| `scrapescout block\|unblock <who>`, `blocked` | Do-not-contact list |
| `scrapescout lead <url>` | Normalized lead (JSON) from a profile link or any page |
| `scrapescout check [--json]` | Reads one well-known public account per platform and tries each search engine, so you can see what works from your connection |
| `scrapescout --verbose` | Debug logging to the console and the log file |

### Writing a `find` query
Plain English works: `yoga studio owners in Austin with 5k+ followers on instagram`. More that is understood:

- Follower ranges: `fewer than 10k followers`, `more than 5k but less than 50k`, `5k-50k`, `around 10k followers` (half to double).
- Places: `in Berlin`, `from London`, `London based ...`, `..., Austin TX`, `in New York City or Boston`.
- Platforms to skip: `not on linkedin`, `except tiktok`.

The plan is shown before the search starts. A `note` there names anything that was understood but can't be checked, such as an age (`under 30`).
Recognised parts: platforms (`instagram`, `tiktok`, `youtube`, `linkedin`, `github`, `twitch`, `pinterest`, `linktree`, `bluesky`, `twitter`, plus `ig`/`yt`/`on x`), a location after `in`/`near`/`based in`, and follower ranges (`5k+`, `over 2.5k`, `under 50k`, `between 5k and 50k`, `1m+ subscribers`). Everything else is treated as what to search for. With no platform named, Instagram, TikTok and YouTube are searched.

### Where `find` searches (all free)
| Source | Used for | Setup |
|---|---|---|
| OpenStreetMap | Local businesses: `dentists in Pune`, `yoga studios in Austin` | none |
| Your own search server | Instagram, TikTok, YouTube, LinkedIn, Pinterest, Linktree | `scrapescout search-server start` (needs Docker) |
| GitHub, Twitch, Bluesky | Leads on those platforms, through their own search. Bluesky is good for creative and online work, weak for local businesses | none |
| DuckDuckGo | Used last; it often answers with a robot check, which ScrapeScout reports and does not try to get past | none |

The search server is [SearXNG](https://docs.searxng.org/). It runs in Docker, only your computer can reach it, and it starts again with Docker until you run `scrapescout search-server stop`. It passes your searches to public search engines from your own connection, so those may slow you down if you search a lot.

Optional: `SCRAPESCOUT_YOUTUBE_KEY` (YouTube Data API, free daily quota), `SCRAPESCOUT_BRAVE_KEY` (Brave Search, paid beyond its free allowance) or `SCRAPESCOUT_SEARXNG_URL` (a SearXNG server you already run).

Business listings are © OpenStreetMap contributors under the [ODbL](https://www.openstreetmap.org/copyright). Keep the `data_credit` column when you share them.

### Sites that need a real browser (optional)
```
scrapescout firecrawl start      # free, needs Docker; `stop` removes it
```
This runs the browser service of the open-source [Firecrawl](https://github.com/firecrawl/firecrawl) project on your computer (one container, at most 1.5 GB of memory, reachable only from your computer). ScrapeScout asks it only for business sites that are empty until their scripts run or whose certificate chain is incomplete. Expect a small gain: in a test it found the email for 2 of 38 sites that had given none, and for none in a second test of 76 businesses. Sites that refuse access or hide their email from scrapers are still left alone, and it is not used when a proxy is set.

### X (Twitter), with your own login (optional)
X shows profiles only to signed-in people. [Agent Reach](https://github.com/Panniantong/Agent-Reach), a separate free program, can read them with your login:
1. Install it by following its own [guide](https://github.com/Panniantong/Agent-Reach/blob/main/docs/install.md). The package called `agent-reach` on PyPI is a different project.
2. `agent-reach add twitter`, then `agent-reach login twitter` and sign in yourself.
3. `scrapescout agentreach on`, then for example `scrapescout find "illustrators on x"`. Finding X profiles also needs the search server. `scrapescout agentreach off` stops it.

**Risk:** X does not allow automated reading and may limit or close the account used. Use a second account and small searches. Agent Reach uses a modified browser made to look like an ordinary one, and may copy an existing X login from Chrome if you use its Chrome extension. ScrapeScout never sees your password or login, reads one profile at a time, and stops when X refuses or limits it.

Facebook is not included: Agent Reach returns only a name and follower count there, nothing to contact.

### Continuing a search
Finished leads are kept in `leads.db`. If a search stops, run it again: leads from the last 7 days are reused, not scraped again. `--new` leaves out everyone who was in an earlier export. Stored leads are deleted after 90 days (`SCRAPESCOUT_REUSE_DAYS`, `SCRAPESCOUT_KEEP_DAYS`).

### Do not contact
```
scrapescout block jane@acme.io        # also: acme.io, @jane, a profile link or a phone number
scrapescout unblock jane@acme.io
scrapescout blocked                   # show the list
```
Anyone on the list is left out of every CSV, and what was stored about them is deleted. Use it when someone asks you to stop or to delete their data.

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
`~/.scrapescout/healing.db` (learned selectors, tier stats), `leads.db` (stored leads and the do-not-contact list, readable only by you), `places.json` and `map/` (map answers), `searxng/` (search server settings), `~/.scrapescout/logs/scrapescout.log` (rotating, secrets redacted), `prospects_*.csv` and `*_export_*.csv` in the current directory.

## Limits to know about
- Discovery uses a search engine's HTML results; it can be rate-limited or blocked.
- LinkedIn needs your own `li_at` cookie; GitHub's API allows 60 requests/hour without a token.
- Scraping can break a site's terms of service. Respect them and applicable privacy law when contacting people.

### Releasing a new version (maintainer)
1. Once only: create a PyPI API token and save it with `gh secret set PYPI_API_TOKEN -R ayushks1ngh/ScrapeScout`. It asks for the token without showing it.
2. Set the version in `scrapescout/version.py` and merge it.
3. Publish a GitHub release with the tag `v` + version, for example `v2.0.0`. The workflow tests, builds and uploads it.
