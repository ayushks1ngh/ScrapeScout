"""Where candidate profiles come from.

Free and dependable: your own SearXNG server (`scrapescout search-server start`), GitHub's and Twitch's
own search, and OpenStreetMap for local businesses (places.py). Optional keys: YouTube, Brave Search.
DuckDuckGo's HTML page needs no setup but often answers scripts with a robot check, which we do not
try to get around, so it comes last.
Each engine returns result URLs or raises SearchBlocked with a reason the user can act on.
"""

import html as _html
import logging
import re
from dataclasses import replace
from typing import Callable, Dict, List, Optional
from urllib.parse import parse_qs, quote_plus, unquote, urlparse

import requests

from scrapescout.config import env
from scrapescout.prospect.query import SearchPlan
from scrapescout.scrapers.stealth import get_requests_proxies

logger = logging.getLogger(__name__)

SEARCH_URL = 'https://html.duckduckgo.com/html/?q={q}&s={offset}'
BRAVE_URL = 'https://api.search.brave.com/res/v1/web/search'
GITHUB_URL = 'https://api.github.com/search/users'
PAGE_SIZE = 30
YOUTUBE_URL = 'https://www.googleapis.com/youtube/v3/search'
TIMEOUT = 15
USER_AGENT = env('USER_AGENT', 'ScrapeScout/2')   # public APIs ask programs to say who they are

_CHALLENGE = ('anomaly-modal', 'bots use duckduckgo', 'captcha')
_NO_RESULTS = ('no results', 'no more results')
_HREF = re.compile(r'<a[^>]+href="([^"]+)"', re.IGNORECASE)


class SearchBlocked(Exception):
    """The search engine refused, or sent something that is neither results nor "no results"."""


# ---- DuckDuckGo ------------------------------------------------------------

def _unwrap(href: str) -> str:
    """DuckDuckGo wraps results as //duckduckgo.com/l/?uddg=<encoded-url>."""
    href = _html.unescape(href)
    if 'uddg=' in href:
        qs = parse_qs(urlparse('https:' + href if href.startswith('//') else href).query)
        if qs.get('uddg'):
            return unquote(qs['uddg'][0])
    return href


def parse_results(html: str) -> List[str]:
    urls, seen = [], set()
    for href in _HREF.findall(html or ''):
        url = _unwrap(href)
        if url.startswith('http') and 'duckduckgo.com' not in url and url not in seen:
            seen.add(url)
            urls.append(url)
    return urls


def _why_blocked(res) -> str:
    if res is None:
        return 'DuckDuckGo could not be reached'
    text = (res.text or '').lower()
    if any(sign in text for sign in _CHALLENGE):
        return 'DuckDuckGo asked for a robot check'
    if not res.ok:
        return f'DuckDuckGo refused the request (HTTP {res.status})'
    if not parse_results(res.text) and not any(sign in text for sign in _NO_RESULTS):
        return 'DuckDuckGo sent a page that could not be read'
    return ''


def _no_browser_fetch(url: str):
    from scrapescout.scrapers.fetch import fetch
    return fetch(url, browser=False)   # a robot check is a "no", not something to get past


def duckduckgo(query: str, pages: int = 1, fetcher: Optional[Callable] = None) -> List[str]:
    """Raises SearchBlocked if the first page fails; later pages just end the list."""
    fetcher = fetcher or _no_browser_fetch
    out: List[str] = []
    for i in range(pages):
        res = fetcher(SEARCH_URL.format(q=quote_plus(query), offset=i * PAGE_SIZE))
        problem = _why_blocked(res)
        if problem:
            logger.warning("Search failed for %r (page %d): %s", query, i + 1, problem)
            if i == 0:
                raise SearchBlocked(problem)
            break
        found = parse_results(res.text)
        if not found:
            break
        out.extend(u for u in found if u not in out)
    return out


# ---- APIs ------------------------------------------------------------------

def _get_json(name: str, url: str, reasons: Dict[int, str], **kw) -> dict:
    try:
        resp = requests.get(url, timeout=TIMEOUT, proxies=get_requests_proxies(), **kw)
    except requests.exceptions.RequestException as exc:
        logger.debug("%s search failed: %s", name, type(exc).__name__)
        raise SearchBlocked(f'{name} could not be reached') from None   # the error text can hold the URL
    if resp.status_code != 200:
        raise SearchBlocked(f"{name} {reasons.get(resp.status_code, f'answered HTTP {resp.status_code}')}")
    try:
        body = resp.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise SearchBlocked(f'{name} sent an answer that is not JSON')
    return body


def _urls(items) -> List[str]:
    return [i['url'] for i in items or [] if isinstance(i, dict) and isinstance(i.get('url'), str)]


def brave(query: str, pages: int = 1) -> List[str]:
    out: List[str] = []
    for page in range(min(pages, 10)):
        body = _get_json('Brave Search', BRAVE_URL,
                         {401: 'rejected the key', 403: 'rejected the key', 422: 'rejected the key or the search',
                          429: 'says the limit for this key is reached'},
                         params={'q': query, 'count': 20, 'offset': page},
                         headers={'X-Subscription-Token': env('BRAVE_KEY').strip(), 'Accept': 'application/json'})
        found = _urls((body.get('web') or {}).get('results'))
        out.extend(u for u in found if u not in out)
        if len(found) < 20:
            break
    return out


def searxng_url() -> str:
    from scrapescout.searchserver import saved_url
    return (env('SEARXNG_URL').strip() or saved_url()).rstrip('/')


def searxng(query: str, pages: int = 1) -> List[str]:
    out: List[str] = []
    for page in range(1, pages + 1):
        body = _get_json('SearXNG', searxng_url() + '/search',
                         {403: 'refused: add "json" to search.formats in its settings.yml',
                          429: 'says there were too many searches'},
                         params={'q': query, 'format': 'json', 'pageno': page})
        found = _urls(body.get('results'))
        if not found:
            break
        out.extend(u for u in found if u not in out)
    return out


def _singular(word: str) -> str:
    return word[:-1] if len(word) > 4 and word.endswith('s') and not word.endswith(('ss', 'us', 'is')) else word


def github_query(plan: SearchPlan) -> str:
    """GitHub matches exact words, so "developers" would miss everyone who writes "developer"."""
    parts = [_singular(w) for w in plan.terms.replace('"', ' ').split() if ':' not in w]
    parts += ['in:bio'] if parts else []
    place = re.split(r',| or ', plan.location)[0].replace('"', '').strip()
    if place:
        parts.append(f'location:"{place}"')
    low, high = plan.min_followers, plan.max_followers
    if low is not None or high is not None:
        parts.append(f'followers:>={low}' if high is None else f'followers:{low or 0}..{high}')
    return ' '.join(parts + ['type:user'])


def github(plan: SearchPlan, limit: int) -> List[str]:
    """Every word must match, so without results the last word ("engineer") is dropped, twice at most."""
    words = plan.terms.split()
    for keep in range(len(words), max(len(words) - 3, 0), -1):
        found = _github_once(replace(plan, terms=' '.join(words[:keep])), limit)
        if found:
            return found
    return [] if words else _github_once(plan, limit)


def _github_once(plan: SearchPlan, limit: int) -> List[str]:
    body = _get_json('GitHub', GITHUB_URL,
                     {403: 'says there were too many searches; wait a minute',
                      429: 'says there were too many searches; wait a minute', 422: 'could not read this search'},
                     params={'q': github_query(plan), 'per_page': min(max(limit, 1), 100)},
                     headers={'Accept': 'application/vnd.github+json', 'User-Agent': USER_AGENT})
    return [i['html_url'] for i in body.get('items') or [] if i.get('html_url')]


def youtube(plan: SearchPlan, limit: int) -> List[str]:
    """YouTube Data API: free daily quota with your own Google API key."""
    body = _get_json('YouTube', YOUTUBE_URL, {400: 'rejected the key', 403: 'rejected the key or its daily quota is used up'},
                     params={'part': 'snippet', 'type': 'channel', 'q': plan.search_text(), 'maxResults': min(max(limit, 1), 50)},
                     headers={'X-Goog-Api-Key': env('YOUTUBE_KEY').strip()})
    ids = [(i.get('id') or {}).get('channelId') for i in body.get('items') or [] if isinstance(i, dict)]
    return [f'https://www.youtube.com/channel/{i}' for i in ids if i]


_FILLER = {'twitch', 'channel', 'channels', 'streamer', 'streamers', 'streams', 'live'}


def twitch(plan: SearchPlan, limit: int) -> List[str]:
    """Twitch matches channel names, so "chess channels" would find people called chess_channel."""
    from scrapescout.scrapers.twitch import search_channels
    words = ' '.join(w for w in plan.terms.split() if w.lower() not in _FILLER)
    try:
        return [f'https://www.twitch.tv/{login}' for login in search_channels(words or plan.search_text(), limit)]
    except requests.exceptions.RequestException as exc:
        raise SearchBlocked(f'Twitch could not be reached ({type(exc).__name__})') from None


def bluesky(plan: SearchPlan, limit: int) -> List[str]:
    from scrapescout.scrapers.bluesky import search_people
    try:
        return [f'https://bsky.app/profile/{handle}' for handle in search_people(plan.search_text(), limit)]
    except (requests.exceptions.RequestException, ValueError) as exc:
        raise SearchBlocked(f'Bluesky could not be searched ({type(exc).__name__})') from None


def native(platform: str) -> Optional[Callable[[SearchPlan, int], List[str]]]:
    """The platform's own search, when it has one we can use."""
    if platform == 'youtube' and not env('YOUTUBE_KEY').strip():
        return None
    return {'github': github, 'twitch': twitch, 'youtube': youtube, 'bluesky': bluesky}.get(platform)


# ---- choice ----------------------------------------------------------------

def configured() -> Dict[str, Callable[..., List[str]]]:
    """Web search engines to try, best first."""
    engines: Dict[str, Callable[..., List[str]]] = {}
    if env('BRAVE_KEY').strip():
        engines['brave'] = brave
    if searxng_url():
        engines['searxng'] = searxng
    engines['duckduckgo'] = duckduckgo
    return engines


class WebSearch:
    """One run's web searches. An engine that refuses once is not asked again in the same run."""

    def __init__(self, engines: Optional[Dict[str, Callable[..., List[str]]]] = None):
        self.engines = dict(engines if engines is not None else configured())
        self.refused: Dict[str, str] = {}

    def __call__(self, query: str, pages: int = 1) -> List[str]:
        for name, engine in self.engines.items():
            if name in self.refused:
                continue
            try:
                return engine(query, pages=pages)
            except SearchBlocked as exc:
                self.refused[name] = str(exc)
        raise SearchBlocked('; '.join(self.refused.values()) or 'no search engine is available')
