"""YouTube channels, read from the ytInitialData JSON embedded in the page (no API key)."""

import logging
import re
from typing import Dict, Optional
from urllib.parse import unquote

import requests

from scrapescout.healing.engine import heal
from scrapescout.scrapers.embedded import assigned_json, objects, strings
from scrapescout.scrapers.fetch import get as fetch_get
from scrapescout.scrapers.stealth import random_user_agent
from scrapescout.scrapers.utils import extract_email, on_host, own_website, parse_abbreviated_number

logger = logging.getLogger(__name__)

_SUBSCRIBERS = re.compile(r'([\d.,]+)\s*(K|M|B|thousand|million|billion)?\s+subscribers?\b', re.I)
_INTERNAL_HOSTS = ('youtube.com', 'google.com', 'youtu.be')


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

        # a YouTube page names one channel, and old handles redirect to the new one
        account = None if channel_identifier.startswith('UC') else channel_identifier
        return heal('youtube', url, resp.text, account=account,
                    primary=lambda html: _extract_channel_data(html, channel_identifier)).lead
    except requests.exceptions.Timeout:
        logger.error("Timeout fetching YouTube channel %s", channel_identifier)
    except requests.exceptions.RequestException as exc:
        logger.error("Error fetching YouTube channel %s: %s", channel_identifier, exc)
    return None


def _clean_redirect_url(url: str) -> str:
    """Unwrap youtube.com/redirect?q=... links to the real destination."""
    if 'youtube.com/redirect' in url:
        m = re.search(r'[?&]q=([^&]+)', url)
        if m:
            return unquote(m.group(1))
    return url


def _external_links(header) -> list:
    """Links the channel shows in its own header, not ones from videos or recommended channels."""
    links: list = []
    for obj in objects(header):
        endpoint = obj.get('urlEndpoint')
        url = _clean_redirect_url(endpoint.get('url') or '') if isinstance(endpoint, dict) else ''
        if url.startswith('http') and not on_host(url, _INTERNAL_HOSTS) and url not in links:
            links.append(url)
    return links[:5]


def _subscribers(header) -> int:
    for text in strings(header):
        m = _SUBSCRIBERS.search(text)
        if m:
            return parse_abbreviated_number(m.group(1) + (m.group(2) or '')[:1].replace('t', 'k').replace('T', 'k'))
    return 0


def _extract_channel_data(html: str, identifier: str) -> Optional[Dict]:
    data = assigned_json(html, 'ytInitialData')
    if not isinstance(data, dict):
        return None
    meta = (data.get('metadata') or {}).get('channelMetadataRenderer') or {}
    name = meta.get('title')
    if not name:
        return None

    header = data.get('header') or {}
    bio = (meta.get('description') or '').strip()
    own_urls = [meta.get('vanityChannelUrl') or '', *(meta.get('ownerUrls') or [])]
    handle = next((unquote(u.split('/@', 1)[1]) for u in own_urls if '/@' in u), '')
    channel_id = meta.get('externalId') or ''
    links = _external_links(header)
    if not handle and not identifier.startswith('UC'):
        handle = identifier.lstrip('@')
    return {
        'platform': 'youtube',
        'username': handle or channel_id,
        'full_name': name,
        'bio': bio,
        'email': extract_email(bio),
        'follower_count': _subscribers(header),
        'website': own_website(links),
        'links': links,
        'channel_id': channel_id,
        'profile_url': f'https://www.youtube.com/@{handle}' if handle else _channel_url(channel_id),
    }
