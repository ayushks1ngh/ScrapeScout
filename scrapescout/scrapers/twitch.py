"""Twitch channels via the public GraphQL endpoint (no login)."""

import logging
from typing import Dict, List, Optional

import requests

from scrapescout.scrapers.stealth import ProxyUnavailable, get_requests_proxies, random_user_agent
from scrapescout.scrapers.utils import extract_email, own_website

logger = logging.getLogger(__name__)

GQL_URL = 'https://gql.twitch.tv/gql'
CLIENT_ID = 'kimne78kx3ncx6brgo4mv6wki5h1ko'

_QUERY = """
query Channel($login: String!) {
  user(login: $login) {
    login displayName description
    followers { totalCount }
    roles { isPartner isAffiliate }
    channel { socialMedias { name url } }
  }
}
"""


def _post(payload: dict, headers: dict) -> requests.Response:
    """POST through the configured proxy. A failing proxy is an error, never a direct call."""
    return requests.post(GQL_URL, headers=headers, json=payload, timeout=20,
                         proxies=get_requests_proxies())


def scrape_profile(username: str) -> Optional[Dict]:
    """Return a lead dict for a Twitch channel, or None."""
    username = username.strip().lower()
    headers = {'Client-ID': CLIENT_ID, 'User-Agent': random_user_agent(),
               'Accept': 'application/json'}
    payload = {'query': _QUERY, 'variables': {'login': username}}

    try:
        resp = _post(payload, headers)
        if resp.status_code != 200:
            logger.error("Twitch API error %s for %s", resp.status_code, username)
            return None
        body = resp.json()
        if 'errors' in body:
            logger.error("Twitch GQL error for %s: %s", username, body['errors'])
            return None
        user = (body.get('data') or {}).get('user')
        if not user:
            logger.error("Twitch user %s not found", username)
            return None
        return _format_profile(user, username)
    except ProxyUnavailable:
        raise
    except requests.exceptions.Timeout:
        logger.error("Timeout fetching Twitch profile %s", username)
    except requests.exceptions.RequestException as exc:
        logger.error("Error fetching Twitch profile %s: %s", username, exc)
    except Exception as exc:  # malformed JSON or unexpected shape
        logger.error("Error parsing Twitch response for %s: %s", username, exc)
    return None


def _format_profile(data: dict, username: str) -> Dict:
    login = data.get('login', username)
    bio = data.get('description') or ''
    roles = data.get('roles') or {}
    socials = (data.get('channel') or {}).get('socialMedias') or []
    links = [s['url'] for s in socials if s.get('url')]
    return {
        'platform': 'twitch',
        'username': login,
        'full_name': data.get('displayName', ''),
        'bio': bio,
        'email': extract_email(bio),
        'follower_count': (data.get('followers') or {}).get('totalCount', 0),
        'is_partner': roles.get('isPartner', False),
        'is_affiliate': roles.get('isAffiliate', False),
        'links': links[:5],
        'website': own_website(links),
        'profile_url': f'https://twitch.tv/{login}',
    }


_SEARCH = """
query Search($text: String!, $first: Int!) {
  searchUsers(userQuery: $text, first: $first) { edges { node { login } } }
}
"""


def search_channels(text: str, limit: int = 10) -> List[str]:
    """Channel names matching the text. Raises requests' RequestException when Twitch does not answer."""
    resp = _post({'query': _SEARCH, 'variables': {'text': text, 'first': min(max(limit, 1), 50)}},
                 {'Client-ID': CLIENT_ID, 'User-Agent': random_user_agent(), 'Accept': 'application/json'})
    resp.raise_for_status()
    edges = ((resp.json().get('data') or {}).get('searchUsers') or {}).get('edges') or []
    return [e['node']['login'] for e in edges if (e.get('node') or {}).get('login')]
