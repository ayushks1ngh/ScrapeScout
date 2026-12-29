"""`scrapescout check`: which platforms and searches work from this connection, right now.

Each platform is asked for one well-known organisation account and must return the fields that make
a lead useful. Unit tests cannot show that a site changed its pages; this can.
"""

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from scrapescout.logsetup import captured_problems

# platform -> (account, fields that must not be empty)
ACCOUNTS = {
    'instagram': ('unicef', ('full_name', 'bio', 'follower_count', 'links')),
    'tiktok': ('nba', ('full_name', 'follower_count')),
    'youtube': ('@TED', ('full_name', 'bio', 'follower_count', 'website', 'channel_id')),
    'pinterest': ('etsy', ('full_name', 'bio', 'follower_count', 'website')),
    'github': ('python', ('full_name', 'follower_count', 'website')),
    'twitch': ('twitch', ('full_name', 'bio', 'follower_count', 'links')),
    'bluesky': ('bsky.app', ('full_name', 'bio', 'follower_count')),
    'linktree': ('linktr.ee', ('full_name', 'links')),
}


@dataclass
class Check:
    name: str
    status: str      # working | incomplete | failed
    detail: str
    seconds: float


def check_platform(platform: str, scraper: Optional[Callable[[str], Optional[dict]]] = None) -> Check:
    from scrapescout.lead.any_url import _platform_scraper
    account, needed = ACCOUNTS[platform]
    scraper = scraper or _platform_scraper(platform)
    start = time.monotonic()
    try:
        lead, error = scraper(account), ''
    except Exception as exc:
        lead, error = None, str(exc)
    took = time.monotonic() - start
    if not lead:
        return Check(platform, 'failed', error or f'nothing could be read for {account}', took)
    missing = [f for f in needed if not lead.get(f)]
    if missing:
        return Check(platform, 'incomplete', 'missing ' + ', '.join(missing), took)
    return Check(platform, 'working', f"{lead['full_name']}, {lead.get('follower_count') or 0:,} followers", took)


def check_search() -> List[Check]:
    from scrapescout import firecrawl
    from scrapescout.prospect import engines, places
    from scrapescout.prospect.query import parse_query
    out = []
    for name, engine in engines.configured().items():
        start = time.monotonic()
        try:
            found = engine('site:instagram.com yoga studio')
            status, detail = ('working', f'{len(found)} results') if found else ('incomplete', 'no results')
        except engines.SearchBlocked as exc:
            status, detail = 'failed', str(exc)
        out.append(Check(f'search: {name}', status, detail, time.monotonic() - start))
    if firecrawl.saved_url():
        start = time.monotonic()
        text = firecrawl.render('https://example.com/')
        out.append(Check('firecrawl browser', 'working' if 'Example Domain' in text else 'failed',
                         f'{len(text)} characters read' if text else 'no page came back; try: scrapescout firecrawl start',
                         time.monotonic() - start))
    start = time.monotonic()
    try:
        found = places.find(parse_query('yoga studios in Austin'), limit=50)
        status, detail = 'working', f"{len(found)} businesses, {sum(bool(b['website']) for b in found)} with a website"
    except engines.SearchBlocked as exc:
        status, detail = 'failed', str(exc)
    out.append(Check('openstreetmap', status, detail, time.monotonic() - start))
    return out


def run() -> List[Check]:
    with captured_problems() as problems:      # shown in the table instead of as log lines
        with ThreadPoolExecutor(max_workers=4) as pool:
            searches = pool.submit(check_search)
            checks = list(pool.map(check_platform, ACCOUNTS))
            found = searches.result()
    for c in checks:
        why = next((p for p in problems if c.name in p.lower()), '')
        if c.status == 'failed' and why:
            c.detail = why
    return checks + found


def as_json(checks: List[Check]) -> Dict[str, dict]:
    return {c.name: {'status': c.status, 'detail': c.detail, 'seconds': round(c.seconds, 1)} for c in checks}
