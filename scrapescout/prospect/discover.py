"""Find candidate profile URLs for a SearchPlan."""

from functools import partial
from typing import Any, Callable, Dict, List, Optional

from scrapescout.lead.detect import Detected, detect
from scrapescout import agentreach
from scrapescout.prospect import engines, places
from scrapescout.prospect.engines import SearchBlocked, WebSearch, parse_results  # noqa: F401  (public names)
from scrapescout.prospect.query import SearchPlan

# site: filter per platform, narrowed to profile-shaped paths where the site allows it
SITE_FILTERS = {
    'instagram': 'site:instagram.com',
    'tiktok': 'site:tiktok.com/@',
    'youtube': 'site:youtube.com/@',
    'linkedin': 'site:linkedin.com/in',
    'github': 'site:github.com',
    'twitch': 'site:twitch.tv',
    'pinterest': 'site:pinterest.com',
    'linktree': 'site:linktr.ee',
    'bluesky': 'site:bsky.app/profile',
    'twitter': 'site:x.com',
}
search = engines.duckduckgo


class Found(Dict[str, List[Detected]]):
    """{platform: [Detected...]}, plus `businesses` (leads from the map) and `problems` ({source: why it failed})."""

    def __init__(self):
        super().__init__()
        self.problems: Dict[str, str] = {}
        self.businesses: List[Dict[str, Any]] = []


def build_query(plan: SearchPlan, platform: str) -> str:
    return f"{SITE_FILTERS.get(platform, '')} {plan.search_text()}".strip()


def _candidates(plan: SearchPlan, platform: str, limit: int, pages: int, web: WebSearch, native: bool) -> List[str]:
    own_search = engines.native(platform) if native else None
    if own_search:
        try:
            urls = own_search(plan, limit)
            if urls:
                return urls
        except SearchBlocked as exc:
            try:
                return web(build_query(plan, platform), pages=pages)
            except SearchBlocked as also:
                raise SearchBlocked(f'{exc}; {also}') from None
    return web(build_query(plan, platform), pages=pages)


def discover(plan: SearchPlan, per_platform: int = 10, pages: int = 0,
             fetcher: Optional[Callable] = None) -> Found:
    """Only URLs that look like real profiles, deduped. Failed searches are listed in `.problems`.

    `fetcher` replaces the network: only DuckDuckGo is then used, through it."""
    pages = pages or 1 + (per_platform - 1) // 20      # a page holds about 20 results
    result = Found()
    web = WebSearch({'duckduckgo': partial(engines.duckduckgo, fetcher=fetcher)} if fetcher else None)
    if fetcher is None and places.applies(plan):
        try:
            result.businesses = places.find(plan, limit=per_platform * 2)
        except SearchBlocked as exc:
            result.problems['openstreetmap'] = str(exc)
    for platform in plan.platforms:
        seen, picked = set(), []
        try:
            if platform == 'twitter':
                agentreach.check_ready()     # no use finding profiles we can't open
            urls = _candidates(plan, platform, per_platform, pages, web, native=fetcher is None)
        except (SearchBlocked, agentreach.NotReady) as exc:
            result.problems[platform] = str(exc)
            urls = []
        for url in urls:
            d = detect(url)
            if not d or d.platform != platform:
                continue
            key = (d.platform, d.identifier.lower())
            if key in seen:
                continue
            seen.add(key)
            picked.append(d)
            if len(picked) >= per_platform:
                break
        result[platform] = picked
    return result
