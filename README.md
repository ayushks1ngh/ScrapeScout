# ScrapeScout

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](https://opensource.org/licenses/MIT)

> **Early access**: ScrapeScout is a command-line tool. Testers and feedback are welcome: [open an issue](https://github.com/ayushks1ngh/ScrapeScout/issues).

Lead generation for appointment setters and outbound sales, built around scrapers that repair themselves when sites change. Describe the leads you want in plain English, or paste any URL, and ScrapeScout finds, enriches, verifies, scores and exports them.

## What makes it different

- **Self-healing scrapers**: a tiered engine (primary parser, structured data, learned selectors, optional LLM) that keeps returning correct leads after a layout change and caches the fix.
- **Natural-language prospecting**: `scrapescout find "yoga studio owners in Austin with 5k+ followers on instagram"` plans the search, discovers candidates, scrapes, enriches and ranks them.
- **Any-URL leads**: `scrapescout lead <url>` turns any page into a normalized lead, with platform detection and a generic extractor.
- **Local businesses from the map**: `find "dentists in Pune"` reads OpenStreetMap, visits each website and adds the social profiles it finds.
- **Picks up where it stopped**: finished leads are kept, `--new` skips people you already exported, and a do-not-contact list applies to every export.
- **Lead quality layer**: cross-platform identity matching, de-duplication and confidence scoring.
- **Evidence for every contact**: each email and phone comes with the page it was found on, and emails carry a checked status.
- **Health reporting**: `scrapescout check` tests every platform from your connection; see which scrapers healed and which tier served each lead.

![ScrapeScout CLI](https://raw.githubusercontent.com/ayushks1ngh/ScrapeScout/main/docs/screenshot.svg)

## Install

Needs Python 3.10 or newer.

```
pip install scrapescout
scrapescout                  # interactive menu
scrapescout find "dentists in Pune"
scrapescout lead https://example.com/about
scrapescout check            # which platforms work from your connection
```

Optional: `scrapling install` downloads a browser for sites that need one, and `pip install "scrapescout[ai]"` adds the LLM fallback.

Or run from source:

```bash
git clone https://github.com/ayushks1ngh/ScrapeScout.git
cd ScrapeScout
pip install -r requirements.txt
cp .env.example .env
```

### Free search for `find`
Local businesses (OpenStreetMap), Bluesky, GitHub and Twitch need no setup. For Instagram, TikTok, YouTube and LinkedIn, start your own free search server once (needs Docker):

```
scrapescout search-server start
```

Optional: `scrapescout firecrawl start` runs [Firecrawl](https://github.com/firecrawl/firecrawl)'s open-source browser on your computer for the few business sites that only work in one.

No API keys or paid services are needed. Details: [docs/USAGE.md](https://github.com/ayushks1ngh/ScrapeScout/blob/main/docs/USAGE.md).

## Usage

```bash
scrapescout
scrapescout --verbose   # enable debug logging
scrapescout --version
scrapescout --help
```

Interactive CLI for scraping profiles, enriching leads with contact info, and exporting to CSV.

## Supported Platforms

| Platform | Auth Required | What It Scrapes |
|----------|--------------|-----------------|
| Instagram | None | profile, bio, followers, email, phone, links |
| TikTok | None | profile, bio, followers, likes, email |
| LinkedIn | Session cookie | profile, headline, bio, email |
| GitHub | None | profile, bio, repos, email, website |
| YouTube | None | channel name, description, subscribers, email, links |
| Twitch | None | profile, bio, followers, partner/affiliate status, social links |
| Pinterest | None | profile, bio, followers, pins, website |
| Bluesky | None | profile, bio, followers, email, website |
| X (Twitter) | Your own login, through [Agent Reach](https://github.com/Panniantong/Agent-Reach) | profile, bio, followers, email, website |
| Linktree | None | all link-in-bio platforms (Linktree, Stan, Linkr, Bio.link) |

## Features

- 10 platform scrapers with consistent output format
- Email enrichment with an SMTP check that reports `valid`, `invalid`, `catch_all` or `unknown` (no paid API needed)
- Company domain detection from headline/bio
- Email pattern detection (first.last@company.com patterns)
- Lead scoring (0-100)
- Website deep scraping for contact info
- Bio link scraping (Linktree, WhatsApp, tel: links)
- CSV export with enriched data
- Bulk scraping from username lists (CSV/TXT)
- Proxy rotation and user-agent rotation
- Configurable scrape delay and proxy settings
- Tells you when a newer version is out
- Debug logging with `--verbose` flag

## LinkedIn Setup

1. Log into LinkedIn in Chrome
2. Open DevTools (F12) > Application > Cookies > linkedin.com
3. Copy the value of `li_at`
4. Add to `.env`:

```
LINKEDIN_COOKIE=your_li_at_cookie_value
```

## Proxy Setup

```
# Single proxy
SCRAPESCOUT_PROXY=http://user:pass@host:port

# Rotating proxies from file (one per line)
SCRAPESCOUT_PROXY_FILE=proxies.txt

# Free anonymous proxies (no config needed)
SCRAPESCOUT_FREE_PROXY=true
```

Proxies are optional. All scrapers work without them. If a proxy is configured but cannot be used, scraping stops with a message instead of connecting directly. LinkedIn, Hunter.io, DNS lookups and email checks do not go through the proxy.

## How Enrichment Works

After scraping, ScrapeScout looks for an email address and checks it:

1. Extracts email/phone from bio text
2. Scrapes the lead's website, /contact, and /about pages
3. Detects the company from their headline (e.g. "CEO at CompanyX")
4. Finds the company domain via DNS MX lookup
5. Detects the email pattern from existing emails on the site
6. Generates email candidates (first.last@, first@, etc.)
7. Asks the mail server about each candidate; guesses it does not confirm are kept apart in `possible_emails`
8. Scores confidence 0-100% based on source and verification

No paid API required. Optional Hunter.io support for additional coverage.

## Limitations

- Instagram may require retries depending on region/IP
- TikTok may serve CAPTCHAs depending on region or IP
- LinkedIn cookies expire periodically
- GitHub API is limited to 60 requests/hour without a token
- SMTP verification may be blocked by some mail servers
- Free proxies are unreliable

## Acknowledgements

ScrapeScout (previously OpenScrapper) began as a fork of [kiryano/Scout](https://github.com/kiryano/Scout) (MIT) and has since been substantially reworked and extended. The original copyright notice is kept in `LICENSE`, as the license requires. It also builds on [Scrapling](https://github.com/D4Vinci/Scrapling) for fetching and anti-bot handling and, optionally, [ScrapeGraphAI](https://github.com/ScrapeGraphAI/Scrapegraph-ai) for LLM extraction. See [`docs/CREDITS.md`](https://github.com/ayushks1ngh/ScrapeScout/blob/main/docs/CREDITS.md).

## Docs

[Usage guide](https://github.com/ayushks1ngh/ScrapeScout/blob/main/docs/USAGE.md). Roadmap, architecture and decision log live in [`docs/`](https://github.com/ayushks1ngh/ScrapeScout/blob/main/docs/README.md).

## License

MIT. See `LICENSE`.
