"""YouTube channels, read from the ytInitialData JSON embedded in the page (no API key)."""

import logging
import re
from typing import Dict, Optional
from urllib.parse import unquote

import requests

from app.healing.engine import heal
from app.scrapers.fetch import get as fetch_get
from app.scrapers.stealth import random_user_agent
from app.scrapers.utils import extract_email, parse_abbreviated_number

logger = logging.getLogger(__name__)

_NAME_RE = re.compile(r'"channelMetadataRenderer":\{"title":"([^"]+)"')
_DESC_RE = re.compile(r'"description":"([^"]*)"')
_SUBS_RES = [
    re.compile(r'"subscriberCountText":\{"simpleText":"([\d.,]+[KMB]?) subscribers?"', re.I),
    re.compile(r'"subscriberCountText":\{"accessibility":\{"accessibilityData":'
               r'\{"label":"([\d.,]+[KMB]?) subscribers?"', re.I),
]
_HANDLE_RE = re.compile(r'"canonicalChannelUrl":"https://www\.youtube\.com/@([^"]+)"')
_ID_RE = re.compile(r'"channelId":"(UC[a-zA-Z0-9_-]{22})"')
_BIZ_MAIL_RE = re.compile(r'"businessEmailLabel":\{"content":"([^"]+)"')
_LINK_RE = re.compile(r'"urlEndpoint":\{"url":"(https?://[^"]+)"')
_INTERNAL_HOSTS = ('youtube.com', 'google.com')


def _channel_url(ident: str) -> str:
    if ident.startswith('@'):
        return f'https://www.youtube.com/{ident}'
    if ident.startswith('UC') and len(ident) == 24:
        return f'https://www.youtube.com/channel/{ident}'
    return f'https://www.youtube.com/@{ident}'


def scrape_channel(channel_identifier: str) -> Optional[Dict]:
    """Return a lead dict for a channel given a @handle, UC... id or bare name."""
    url = _channel_url(channel_identifier)
    headers = {'User-Agent': random_user_agent(), 'Accept-Language': 'en-US,en;q=0.9',
               'Accept': 'text/html,application/xhtml+xml'}
    cookies = {'CONSENT': 'PENDING+999'}  # skips the EU consent interstitial

    try:
        resp = fetch_get(url, headers=headers, cookies=cookies, timeout=20)
        if resp.status_code != 200:
            level = "not found" if resp.status_code == 404 else f"error {resp.status_code}"
            logger.error("YouTube channel %s: %s", channel_identifier, level)
            return None

        lead = heal('youtube', url, resp.text,
                    primary=lambda html: _extract_channel_data(html, channel_identifier)).lead
        if lead:
            return lead

        # One more try with a fresh user agent before giving up.
        headers['User-Agent'] = random_user_agent()
        retry = fetch_get(url, headers=headers, cookies=cookies, timeout=20)
        return _extract_channel_data(retry.text, channel_identifier) if retry.status_code == 200 else None
    except requests.exceptions.Timeout:
        logger.error("Timeout fetching YouTube channel %s", channel_identifier)
    except requests.exceptions.RequestException as exc:
        logger.error("Error fetching YouTube channel %s: %s", channel_identifier, exc)
    return None


def _first(pattern: 're.Pattern', html: str) -> str:
    m = pattern.search(html)
    return m.group(1) if m else ''


def _unescape(text: str) -> str:
    try:
        return text.encode('utf-8').decode('unicode_escape')
    except (UnicodeDecodeError, UnicodeEncodeError):
        return text


def _clean_redirect_url(url: str) -> str:
    """Unwrap youtube.com/redirect?q=... links to the real destination."""
    if 'youtube.com/redirect' in url:
        m = re.search(r'[?&]q=([^&]+)', url)
        if m:
            return unquote(m.group(1))
    return url


def _external_links(html: str) -> list:
    links: list = []
    for m in _LINK_RE.finditer(html):
        clean = _clean_redirect_url(m.group(1))  # unwrap first: redirects live on youtube.com
        if any(host in clean for host in _INTERNAL_HOSTS):
            continue
        if clean not in links:
            links.append(clean)
    return links[:5]


def _extract_channel_data(html: str, identifier: str) -> Optional[Dict]:
    name = _first(_NAME_RE, html)
    if not name:
        return None

    bio = _unescape(_first(_DESC_RE, html))
    subs_text = next((s for s in (_first(p, html) for p in _SUBS_RES) if s), '')
    handle = _first(_HANDLE_RE, html) or identifier.lstrip('@')
    links = _external_links(html)
    return {
        'platform': 'youtube',
        'username': handle,
        'full_name': name,
        'bio': bio,
        'email': _first(_BIZ_MAIL_RE, html) or extract_email(bio),
        'follower_count': parse_abbreviated_number(subs_text) if subs_text else 0,
        'website': links[0] if links else '',
        'links': links,
        'channel_id': _first(_ID_RE, html),
        'profile_url': f'https://www.youtube.com/@{handle}',
    }
