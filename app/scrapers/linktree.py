"""Link-in-bio pages: Linktree, Stan, Linkr and Bio.link."""

import json
import logging
import re
from typing import Dict, List, Optional

import requests

from app.scrapers.fetch import get as fetch_get
from app.scrapers.stealth import random_user_agent
from app.scrapers.utils import extract_email

logger = logging.getLogger(__name__)

PLATFORMS = {
    'linktree': 'https://linktr.ee/{username}',
    'stan': 'https://stan.store/{username}',
    'linkr': 'https://linkr.bio/{username}',
    'biolink': 'https://bio.link/{username}',
}

_SOCIAL_PATTERNS = {
    'instagram': r'instagram\.com/([^/?]+)',
    'twitter': r'(?:twitter|x)\.com/([^/?]+)',
    'tiktok': r'tiktok\.com/@?([^/?]+)',
    'youtube': r'youtube\.com/(?:@|c/|channel/)?([^/?]+)',
    'twitch': r'twitch\.tv/([^/?]+)',
    'github': r'github\.com/([^/?]+)',
    'linkedin': r'linkedin\.com/in/([^/?]+)',
    'discord': r'discord\.(?:gg|com/invite)/([^/?]+)',
    'spotify': r'open\.spotify\.com/(?:artist|user)/([^/?]+)',
    'soundcloud': r'soundcloud\.com/([^/?]+)',
}
# Links to these hosts are not a person's own website.
_NON_WEBSITE_HOSTS = (
    'instagram.com', 'twitter.com', 'x.com', 'tiktok.com', 'youtube.com', 'twitch.tv',
    'github.com', 'linkedin.com', 'discord.gg', 'discord.com', 'spotify.com', 'soundcloud.com',
    'facebook.com', 'pinterest.com', 'snapchat.com', 'reddit.com',
    'stan.store', 'linktr.ee', 'linkr.bio', 'bio.link',
)
_ASSET_HINTS = ('favicon', 'static', 'assets', '.css', '.js')
_HREF_RE = re.compile(r'href="(https?://[^"]+)"')
_NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.DOTALL)


def scrape_linktree(username: str) -> Optional[Dict]:
    return _scrape_profile(username, 'linktree')


def scrape_stan(username: str) -> Optional[Dict]:
    return _scrape_profile(username, 'stan')


def scrape_linkr(username: str) -> Optional[Dict]:
    return _scrape_profile(username, 'linkr')


def scrape_biolink(username: str) -> Optional[Dict]:
    return _scrape_profile(username, 'biolink')


def scrape_all(username: str) -> Optional[Dict]:
    """Try each link-in-bio service in turn and return the first hit."""
    for platform in PLATFORMS:
        lead = _scrape_profile(username, platform)
        if lead:
            return lead
    return None


def _scrape_profile(username: str, platform: str) -> Optional[Dict]:
    if platform not in PLATFORMS:
        logger.error("Unknown platform: %s", platform)
        return None
    username = username.lstrip('@').strip().lower()
    url = PLATFORMS[platform].format(username=username)
    headers = {'User-Agent': random_user_agent(),
               'Accept': 'text/html,application/xhtml+xml;q=0.9,*/*;q=0.8',
               'Accept-Language': 'en-US,en;q=0.9'}
    try:
        resp = fetch_get(url, headers=headers, timeout=20)
    except requests.exceptions.Timeout:
        logger.error("Timeout fetching %s profile %s", platform, username)
        return None
    except requests.exceptions.RequestException as exc:
        logger.error("Error fetching %s profile %s: %s", platform, username, exc)
        return None

    if resp.status_code == 404:
        logger.debug("%s user %s not found", platform, username)
        return None
    if resp.status_code != 200:
        logger.error("%s error %s for %s", platform, resp.status_code, username)
        return None

    parser = {'linktree': _parse_linktree, 'stan': _parse_stan}.get(platform)
    return parser(resp.text, username) if parser else _parse_generic(resp.text, username, platform)


def _lead(platform: str, username: str, name: str, bio: str, links: List[Dict], url: str,
          keep: Optional[int] = None) -> Dict:
    return {
        'platform': platform,
        'username': username,
        'full_name': name,
        'bio': bio,
        'email': _email_from_links(links) or extract_email(bio),
        'follower_count': 0,
        'website': _extract_website(links),
        'links': links if keep is None else links[:keep],
        'link_count': len(links),
        'socials': _extract_socials(links),
        'profile_url': url,
    }


def _parse_linktree(html: str, username: str) -> Optional[Dict]:
    blob = _NEXT_DATA_RE.search(html)
    if not blob:
        return _parse_generic(html, username, 'linktree')
    try:
        account = json.loads(blob.group(1)).get('props', {}).get('pageProps', {}).get('account', {})
    except json.JSONDecodeError:
        return _parse_generic(html, username, 'linktree')
    if not account:
        return None
    links = [{'title': l.get('title', ''), 'url': l['url']}
             for l in account.get('links', []) if l.get('url')]
    return _lead('linktree', username, account.get('pageTitle', ''), account.get('description', ''),
                 links, f'https://linktr.ee/{username}')


def _parse_stan(html: str, username: str) -> Optional[Dict]:
    links = [{'title': '', 'url': u} for u in _HREF_RE.findall(html) if 'stan.store' not in u]
    name = re.search(r'"name":"([^"]+)"', html)
    bio = re.search(r'"description":"([^"]*)"', html)
    full_name = name.group(1) if name else ''
    if not full_name and not links:
        return None
    return _lead('stan', username, full_name, bio.group(1) if bio else '', links,
                 f'https://stan.store/{username}', keep=20)


def _parse_generic(html: str, username: str, platform: str) -> Optional[Dict]:
    seen: set = set()
    links = []
    for u in _HREF_RE.findall(html):
        if u not in seen and not any(h in u for h in _ASSET_HINTS):
            seen.add(u)
            links.append({'title': '', 'url': u})
    if not links:
        return None
    title = re.search(r'<title>([^<]+)</title>', html)
    meta = re.search(r'<meta[^>]*name="description"[^>]*content="([^"]*)"', html)
    return _lead(platform, username, title.group(1).strip() if title else '',
                 meta.group(1) if meta else '', links,
                 PLATFORMS.get(platform, '').format(username=username), keep=20)


def _extract_socials(links: List[Dict]) -> Dict[str, str]:
    """Map each known social network to the first handle found among the links."""
    found: Dict[str, str] = {}
    for link in links:
        for network, pattern in _SOCIAL_PATTERNS.items():
            if network not in found:
                m = re.search(pattern, link.get('url', ''), re.IGNORECASE)
                if m:
                    found[network] = m.group(1)
    return found


def _extract_website(links: List[Dict]) -> str:
    """First link that is neither a social network nor a link-in-bio host."""
    for link in links:
        url = link.get('url', '')
        if url.startswith('http') and not any(h in url.lower() for h in _NON_WEBSITE_HOSTS):
            return url
    return ''


def _email_from_links(links: List[Dict]) -> str:
    for link in links:
        url = link.get('url', '')
        if url.startswith('mailto:'):
            return url[len('mailto:'):].split('?')[0]
    return ''
