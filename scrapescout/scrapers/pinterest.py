"""Pinterest profiles, read from the account's record in the page JSON."""

import logging
from typing import Dict, Optional

import requests

from scrapescout.healing.engine import heal
from scrapescout.scrapers.embedded import account_record
from scrapescout.scrapers.fetch import get as fetch_get
from scrapescout.scrapers.stealth import random_user_agent
from scrapescout.scrapers.utils import extract_email

logger = logging.getLogger(__name__)

_MISSING_MARKERS = ('User not found', "This page isn't available")

# lead field -> key in the page's own record of the account
_TEXT_KEYS = {'full_name': 'full_name', 'bio': 'about', 'website': 'website_url'}
_INT_KEYS = {'follower_count': 'follower_count', 'following_count': 'following_count',
             'pin_count': 'pin_count', 'board_count': 'board_count'}


def scrape_profile(username: str) -> Optional[Dict]:
    """Return a lead dict for a Pinterest user, or None."""
    username = username.strip().lower()
    url = f'https://www.pinterest.com/{username}/'
    headers = {'User-Agent': random_user_agent(),
               'Accept': 'text/html,application/xhtml+xml;q=0.9,*/*;q=0.8',
               'Accept-Language': 'en-US,en;q=0.9'}
    try:
        resp = fetch_get(url, headers=headers, timeout=20)
    except requests.exceptions.Timeout:
        logger.error("Timeout fetching Pinterest profile %s", username)
        return None
    except requests.exceptions.RequestException as exc:
        logger.error("Error fetching Pinterest profile %s: %s", username, exc)
        return None

    if resp.status_code != 200:
        logger.error("Pinterest %s for %s", resp.status_code, username)
        return None
    if any(marker in resp.text for marker in _MISSING_MARKERS):
        logger.error("Pinterest user %s not found", username)
        return None
    return heal('pinterest', url, resp.text, account=username,
                primary=lambda html: _extract_profile_data(html, username)).lead


def _extract_profile_data(html: str, username: str) -> Optional[Dict]:
    record = account_record(html, username, having=['follower_count'])
    if not record:
        return None
    out: dict = {field: record.get(key) or '' for field, key in _TEXT_KEYS.items()}
    out.update({field: record.get(key) or 0 for field, key in _INT_KEYS.items()})
    return {
        'platform': 'pinterest',
        'username': username,
        **out,
        'email': extract_email(out['bio']),
        'verified': bool(record.get('is_verified_merchant')),
        'profile_url': f'https://pinterest.com/{username}/',
    }
