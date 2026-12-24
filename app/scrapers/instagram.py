"""Instagram profiles from the public profile page (no login, mobile user agents)."""

import logging
import random
import re
import time
from typing import Dict, Iterable, Optional

import requests

from app.healing.engine import heal
from app.scrapers.fetch import fetch
from app.scrapers.utils import extract_email, extract_phone, parse_abbreviated_number

logger = logging.getLogger(__name__)

MOBILE_USER_AGENTS = [
    'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1',
    'Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1',
    'Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36',
    'Mozilla/5.0 (Linux; Android 12; Pixel 6) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36',
]

RATE_LIMIT_MSG = "Rate limited by Instagram (429). Wait a few minutes before scraping again."
_NOT_FOUND_SIGNALS = ("Page Not Found", "Sorry, this page isn", "The link you followed may be broken",
                      "Profile isn\\'t available", "profile may have been removed", '"HttpErrorPage"')

# Each field lists patterns in priority order; the first that matches wins.
_FOLLOWERS = [r'"follower_count":(\d+)', r'"edge_followed_by":\{"count":(\d+)\}',
              r'"userInteractionCount":"?(\d+)"?.*?[Ff]ollow', r'followers["\s:]+(\d+)']
_FOLLOWING = [r'"following_count":(\d+)', r'"edge_follow":\{"count":(\d+)\}']
_POSTS = [r'"media_count":(\d+)', r'"edge_owner_to_timeline_media":\{"count":(\d+)\}']
_BIO = [r'"biography":"([^"]*)"', r'"bio":"([^"]*)"', r'"description":"([^"]*)"']
_WEBSITE = [r'"external_url":"([^"]+)"', r'"website":"([^"]+)"', r'"url":"(https?://[^"]+)"']
_VERIFIED = [r'"is_verified":(true|false)', r'"verified":(true|false)']
# "1.2M Followers, 300 Following, 45 Posts" as shown in meta tags / page text
_COUNTS_LINE = [
    r'content="([\d.,]+[KMB]?)\s*Followers?,\s*([\d.,]+[KMB]?)\s*Following,\s*([\d.,]+[KMB]?)\s*Posts?',
    r'([\d.,]+[KMB]?)\s*Followers?\s*[,·]\s*([\d.,]+[KMB]?)\s*Following\s*[,·]\s*([\d.,]+[KMB]?)\s*Posts?',
]


def _is_page_not_found(html: str) -> bool:
    head = html[:10000]
    return any(sig in head for sig in _NOT_FOUND_SIGNALS)


def _is_login_wall(final_url: str, html: str) -> bool:
    head = html[:5000].lower()
    return '/accounts/login' in final_url or ('login' in head and 'password' in head)


def scrape_profile_no_login(username: str, max_retries: int = 3) -> Optional[Dict]:
    """Return a lead dict for an Instagram user. Raises RuntimeError on a 429."""
    url = f'https://www.instagram.com/{username}/'

    for attempt in range(1, max_retries + 1):
        last = attempt == max_retries
        headers = {'User-Agent': random.choice(MOBILE_USER_AGENTS),
                   'Accept': 'text/html,application/xhtml+xml;q=0.9,*/*;q=0.8',
                   'Accept-Language': 'en-US,en;q=0.9'}
        try:
            resp = fetch(url, headers=headers, timeout=20)
            if resp is None:
                raise requests.exceptions.Timeout()
            if resp.status == 404:
                return None
            if resp.status == 429:
                raise RuntimeError(RATE_LIMIT_MSG)
            if resp.status != 200:
                logger.error("Instagram refused the request for @%s (HTTP %s)", username, resp.status)
                return None  # fetch() has already retried
            elif _is_page_not_found(resp.text):
                return None
            elif _is_login_wall(resp.url, resp.text):
                logger.error("Instagram asked for a login instead of showing @%s", username)
                return None
            else:
                lead = heal('instagram', url, resp.text,
                            primary=lambda html: _extract_profile_from_html(html, username)).lead
                if lead:
                    return lead
                logger.debug("Extraction failed for @%s (attempt %s/%s)", username, attempt, max_retries)
        except RuntimeError:
            raise
        except requests.exceptions.Timeout:
            logger.debug("Timeout for @%s (attempt %s/%s)", username, attempt, max_retries)
        except Exception as exc:
            if '429' in str(exc):
                raise RuntimeError(RATE_LIMIT_MSG)
            logger.debug("Error scraping @%s: %s (attempt %s/%s)", username, exc, attempt, max_retries)
        if not last:
            time.sleep(1)
    return None


def _search(patterns: Iterable[str], html: str, flags: int = 0):
    """Return the first regex match among patterns, or None."""
    for pat in patterns:
        m = re.search(pat, html, flags)
        if m:
            return m
    return None


def _decode(raw: str, unwrap_slashes: bool = False) -> str:
    """Resolve JSON-style escapes (\\uXXXX, \\/) in a captured string."""
    text = raw.replace('\\/', '/') if unwrap_slashes else raw
    try:
        return text.encode('utf-8').decode('unicode_escape').encode('utf-16', 'surrogatepass').decode('utf-16')
    except (UnicodeDecodeError, UnicodeEncodeError):
        return text if unwrap_slashes else text.replace('\\u', '')


def _flag(name: str, html: str) -> Optional[bool]:
    m = re.search(rf'"{name}":(true|false)', html)
    return m.group(1) == 'true' if m else None


def _extract_profile_from_html(html: str, username: str) -> Optional[Dict]:
    handle = username
    for pat in (r'"username":"([^"]+)"', r'"owner":\{"username":"([^"]+)"',
                r'instagram\.com/([a-zA-Z0-9_.]+)/"\s*>'):
        m = re.search(pat, html)
        if m and m.group(1).lower() == username.lower():
            handle = m.group(1)
            break

    m = _search([r'"full_name":"([^"]*)"', r'"name":"([^"]*)"',
                 r'<title>([^(<]+)\s*\(@' + re.escape(username) + r'\)'], html, re.IGNORECASE)
    full_name = m.group(1).strip() if m else ''

    m = _search(_BIO, html)
    bio = _decode(m.group(1)) if m else ''
    m = _search(_WEBSITE, html)
    website = _decode(m.group(1), unwrap_slashes=True) if m else ''

    def number(patterns) -> Optional[int]:
        m = _search(patterns, html)
        return int(m.group(1)) if m else None

    followers, following, posts = number(_FOLLOWERS), number(_FOLLOWING), number(_POSTS)
    counts = _search(_COUNTS_LINE, html, re.IGNORECASE)
    if counts:
        followers = followers if followers is not None else parse_abbreviated_number(counts.group(1))
        following = following if following is not None else parse_abbreviated_number(counts.group(2))
        posts = posts if posts is not None else parse_abbreviated_number(counts.group(3))

    if not followers:
        return None

    verified = _search(_VERIFIED, html)
    return {
        'platform': 'instagram',
        'username': handle,
        'full_name': full_name,
        'bio': bio,
        'follower_count': followers,
        'following_count': following or 0,
        'post_count': posts or 0,
        'is_verified': bool(verified and verified.group(1) == 'true'),
        'is_private': bool(_flag('is_private', html)),
        'is_business': bool(_flag('is_business_account', html)),
        'website': website,
        'email': extract_email(bio),
        'phone': extract_phone(bio),
        'profile_url': f'https://www.instagram.com/{username}/',
    }
