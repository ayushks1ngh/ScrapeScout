"""Instagram profiles from the public profile page (no login)."""

import logging
import re
import time
from typing import Dict, List, Optional

import requests

from scrapescout.healing.engine import heal
from scrapescout.healing.generic import meta_tags
from scrapescout.scrapers.embedded import account_record
from scrapescout.scrapers.fetch import fetch
from scrapescout.scrapers.utils import extract_email, extract_phone, own_website, parse_abbreviated_number, with_scheme

logger = logging.getLogger(__name__)

RATE_LIMIT_MSG = "Rate limited by Instagram (429). Wait a few minutes before scraping again."
_NOT_FOUND_SIGNALS = ("Page Not Found", "Sorry, this page isn", "The link you followed may be broken",
                      "Profile isn\\'t available", "profile may have been removed", '"HttpErrorPage"')

# "1.2M Followers, 300 Following, 45 Posts" as shown in the meta description
_COUNTS_LINE = re.compile(r'([\d.,]+[KMB]?)\s*Followers?\s*[,·]\s*([\d.,]+[KMB]?)\s*Following\s*[,·]\s*'
                          r'([\d.,]+[KMB]?)\s*Posts?', re.IGNORECASE)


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
        # no made-up phone identity: Instagram leaves the profile's links out of its mobile page
        headers = {'Accept-Language': 'en-US,en;q=0.9'}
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
                # asking again would return the same page, so there is no retry here
                return heal('instagram', url, resp.text, account=username,
                            primary=lambda html: _extract_profile_from_html(html, username)).lead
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


def _count(record: Dict, *keys: str) -> Optional[int]:
    """A count stored as a number or as {"count": n}. None when the page does not say."""
    for key in keys:
        value = record.get(key)
        value = value.get('count') if isinstance(value, dict) else value
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return None


def _links(record: Dict) -> List[str]:
    urls = [record.get('external_url')] + [l.get('url') for l in record.get('bio_links') or [] if isinstance(l, dict)]
    urls = [with_scheme(u) for u in urls if isinstance(u, str)]
    return list(dict.fromkeys(u for u in urls if u.startswith('http')))


def _extract_profile_from_html(html: str, username: str) -> Optional[Dict]:
    """The profile of `username` only: nobody else's numbers, even when the page has them."""
    record = account_record(html, username, having=['follower_count', 'edge_followed_by']) or {}
    meta = meta_tags(html)
    tag = f'(@{username.lower()})'
    title, description = meta.get('og:title', ''), meta.get('og:description', '')
    own_meta = tag in title.lower() or tag in description.lower()
    if not record and not own_meta:
        return None

    counts = _COUNTS_LINE.search(description) if own_meta else None
    shown = [parse_abbreviated_number(n) for n in counts.groups()] if counts else [None, None, None]
    followers = _count(record, 'follower_count', 'edge_followed_by')
    following = _count(record, 'following_count', 'edge_follow')
    posts = _count(record, 'media_count', 'all_media_count', 'edge_owner_to_timeline_media')
    followers = shown[0] if followers is None else followers
    if followers is None:
        return None

    name = record.get('full_name')
    if name is None and own_meta:
        name = title[:title.lower().find(tag)] if tag in title.lower() else ''
    bio = record.get('biography') or ''
    links = _links(record)
    return {
        'platform': 'instagram',
        'username': record.get('username') or username,
        'full_name': (name or '').strip(),
        'bio': bio,
        'follower_count': followers,
        'following_count': (shown[1] if following is None else following) or 0,
        'post_count': (shown[2] if posts is None else posts) or 0,
        'is_verified': bool(record.get('is_verified')),
        'is_private': bool(record.get('is_private')),
        'is_business': bool(record.get('is_business_account') or record.get('is_business')),
        'website': own_website(links) or (links[0] if links else ''),   # often a link-in-bio page
        'links': links,
        'email': record.get('business_email') or record.get('public_email') or extract_email(bio),
        'phone': record.get('business_phone_number') or extract_phone(bio),
        'profile_url': f'https://www.instagram.com/{username}/',
    }
