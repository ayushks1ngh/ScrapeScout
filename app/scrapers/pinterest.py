"""Pinterest profiles, read from embedded page JSON with regex fallbacks."""

import json
import logging
import re
from typing import Dict, Optional

import requests

from app.healing.engine import heal
from app.scrapers.fetch import get as fetch_get
from app.scrapers.stealth import random_user_agent
from app.scrapers.utils import extract_email

logger = logging.getLogger(__name__)

_PWS_RE = re.compile(r'<script[^>]*id="__PWS_DATA__"[^>]*>(.*?)</script>', re.DOTALL)
_MISSING_MARKERS = ('User not found', "This page isn't available")

# lead field -> (json key, regex used when the structured blob has nothing)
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
    return heal('pinterest', url, resp.text,
                primary=lambda html: _extract_profile_data(html, username)).lead


def _unescape(text: str) -> str:
    try:
        return text.encode('utf-8').decode('unicode_escape')
    except (UnicodeDecodeError, UnicodeEncodeError):
        return text


def _find_user(node, username: str, depth: int = 0) -> Optional[dict]:
    """Walk nested JSON for the user object that matches username."""
    if depth > 15:
        return None
    if isinstance(node, dict):
        if str(node.get('username', '')).lower() == username.lower() and 'follower_count' in node:
            return node
        children = node.values()
    elif isinstance(node, list):
        children = node
    else:
        return None
    for child in children:
        found = _find_user(child, username, depth + 1)
        if found:
            return found
    return None


def _from_blob(html: str, username: str) -> dict:
    m = _PWS_RE.search(html)
    if not m:
        return {}
    try:
        return _find_user(json.loads(m.group(1)), username) or {}
    except json.JSONDecodeError:
        return {}


def _regex_value(html: str, key: str, numeric: bool):
    pattern = rf'"{key}":(\d+)' if numeric else rf'"{key}":"([^"]*)"'
    m = re.search(pattern, html)
    if not m:
        return None
    if numeric:
        return int(m.group(1))
    return m.group(1).replace('\\/', '/') if key == 'website_url' else _unescape(m.group(1))


def _extract_profile_data(html: str, username: str) -> Optional[Dict]:
    blob = _from_blob(html, username)
    out: dict = {}
    for field, key in {**_TEXT_KEYS, **_INT_KEYS}.items():
        numeric = field in _INT_KEYS
        value = blob.get(key)
        if value in (None, ''):
            value = _regex_value(html, key, numeric)
        out[field] = value if value is not None else (0 if numeric else '')

    if not out['full_name'] and not out['follower_count']:
        return None
    return {
        'platform': 'pinterest',
        'username': username,
        **out,
        'email': extract_email(out['bio']),
        'verified': '"is_verified_merchant":true' in html,
        'profile_url': f'https://pinterest.com/{username}/',
    }
