"""TikTok profiles, read from the page's embedded rehydration JSON."""

import json
import logging
import re
from typing import Dict, Optional

import requests

from scrapescout.healing.engine import heal
from scrapescout.scrapers.fetch import get as fetch_get
from scrapescout.scrapers.stealth import random_user_agent
from scrapescout.scrapers.utils import extract_email

logger = logging.getLogger(__name__)

_STATE_RE = re.compile(
    r'<script\s+id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', re.DOTALL)


def _headers() -> dict:
    return {
        'User-Agent': random_user_agent(),
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.9',
        'Sec-Fetch-Mode': 'navigate',
        'Sec-Fetch-Dest': 'document',
    }


def scrape_tiktok_profile(username: str) -> Optional[Dict]:
    """Return a lead dict for @username, or None."""
    url = f'https://www.tiktok.com/@{username}'
    logger.info("Scraping TikTok profile: %s", url)
    try:
        resp = fetch_get(url, headers=_headers())
    except requests.exceptions.RequestException as exc:
        logger.error("Request error for @%s: %s", username, exc)
        return None
    if resp.status != 200:
        logger.error("HTTP %s for @%s", resp.status, username)
        return None

    lead = heal('tiktok', url, resp.text, account=username,
                primary=lambda html: _parse_profile(html, username, url)).lead
    if lead:
        logger.info("Scraped @%s: %s | %s followers", username,
                    lead.get('full_name', ''), lead.get('follower_count', 0))
    return lead


def _parse_profile(html: str, username: str, url: str) -> Optional[Dict]:
    """Primary parser: pull user and stats out of the rehydration blob."""
    blob = _STATE_RE.search(html)
    if not blob:
        logger.warning("No rehydration data for @%s", username)
        return None
    try:
        info = json.loads(blob.group(1))['__DEFAULT_SCOPE__']['webapp.user-detail']['userInfo']
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        logger.error("Unreadable rehydration data for @%s: %s", username, exc)
        return None

    user, stats = info.get('user') or {}, info.get('stats') or {}
    if str(user.get('uniqueId') or '').lower() != username.lower():
        logger.warning("TikTok's page data is not about @%s", username)
        return None
    bio = user.get('signature') or ''
    website = (user.get('bioLink') or {}).get('link') or ''
    if website and '://' not in website:
        website = 'https://' + website
    return {
        'platform': 'tiktok',
        'username': user.get('uniqueId', username),
        'full_name': user.get('nickname', ''),
        'bio': bio,
        'email': extract_email(bio),
        'website': website,
        'profile_url': url,
        'is_verified': user.get('verified', False),
        'follower_count': stats.get('followerCount', 0),
        'following_count': stats.get('followingCount', 0),
        'likes_count': stats.get('heartCount', 0),
        'video_count': stats.get('videoCount', 0),
    }
