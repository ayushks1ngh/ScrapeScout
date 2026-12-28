"""Bluesky profiles and people search through its open public API (no key, no login)."""

import logging
import re
from typing import Any, Dict, List, Optional

import requests

from scrapescout.scrapers.stealth import get_requests_proxies
from scrapescout.scrapers.utils import extract_email, own_website, with_scheme

logger = logging.getLogger(__name__)

API = 'https://public.api.bsky.app/xrpc/app.bsky.actor.'
MAX_PAGES = 3    # of 100 people each
_LINK = re.compile(r'(?<![@\w.-])(?:https?://[^\s<>()|,]+|(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s<>()|,]*)?)(?![\w@])', re.I)
_WORDS = re.compile(r'\w+')


def _get(method: str, **params) -> Optional[dict]:
    """None when there is no such account. Connection errors and other refusals are raised."""
    resp = requests.get(API + method, params=params, timeout=15, proxies=get_requests_proxies(),
                        headers={'Accept': 'application/json'})
    if resp.status_code in (400, 404):
        return None
    resp.raise_for_status()
    body = resp.json()
    return body if isinstance(body, dict) else None


def _members_only(actor: Dict[str, Any]) -> bool:
    """The person asked not to be shown to people who are not signed in."""
    return any(isinstance(l, dict) and l.get('val') == '!no-unauthenticated' for l in actor.get('labels') or [])


def bio_links(bio: str) -> List[str]:
    return list(dict.fromkeys(with_scheme(m.rstrip('.;:!?\'"')) for m in _LINK.findall(bio or '')))


def _own_domain(handle: str) -> str:
    """A handle such as jane.com can only be used by whoever controls that domain."""
    hosted = handle.endswith(('.bsky.social', '.brid.gy')) or '.' not in handle
    return '' if hosted else f'https://{handle}'


def to_lead(actor: Dict[str, Any]) -> Dict[str, Any]:
    handle, bio = actor.get('handle') or '', actor.get('description') or ''
    links = bio_links(bio)
    if actor.get('website'):
        links.insert(0, with_scheme(actor['website']))
    own = _own_domain(handle)
    whole_domain = own if handle.count('.') == 1 else ''     # jane.newspaper.com is often no real site
    return {
        'platform': 'bluesky',
        'username': handle,
        'full_name': actor.get('displayName') or '',
        'bio': bio,
        'email': extract_email(bio),
        'website': whole_domain or own_website(links) or own or (links[0] if links else ''),
        'links': links,
        'follower_count': actor.get('followersCount') or 0,
        'following_count': actor.get('followsCount') or 0,
        'profile_url': f'https://bsky.app/profile/{handle}',
    }


def scrape_profile(handle: str) -> Optional[Dict[str, Any]]:
    try:
        actor = _get('getProfile', actor=handle)
    except (requests.exceptions.RequestException, ValueError) as exc:
        logger.error("Bluesky could not be read: %s", type(exc).__name__)
        return None
    if not actor:
        logger.error("Bluesky: user @%s not found", handle)
        return None
    if _members_only(actor):
        logger.warning("Bluesky: @%s is only shown to signed-in people", handle)
        return None
    return to_lead(actor)


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith('s') and not word.endswith('ss') else word


def _mentions(actor: Dict[str, Any], words: List[str]) -> bool:
    text = ' '.join(str(actor.get(k) or '') for k in ('handle', 'displayName', 'description')).lower()
    return all(_stem(w) in text for w in words)


def search_people(text: str, limit: int) -> List[str]:
    """Handles of people whose profile has every word searched for. Bluesky itself also returns loose matches."""
    words, found, cursor = _WORDS.findall(text.lower()), [], ''
    for _ in range(MAX_PAGES):
        body = _get('searchActors', q=text, limit=100, **({'cursor': cursor} if cursor else {})) or {}
        found += [a['handle'] for a in body.get('actors') or []
                  if a.get('handle') and not _members_only(a) and _mentions(a, words)]
        cursor = body.get('cursor')
        if len(found) >= limit or not cursor:
            break
    return list(dict.fromkeys(found))[:limit]
