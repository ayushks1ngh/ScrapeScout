"""GitHub profiles via the public REST API (unauthenticated, 60 requests/hour)."""

import logging
from typing import Dict, Optional

import requests

from scrapescout.scrapers.stealth import get_requests_proxies, random_user_agent
from scrapescout.scrapers.utils import extract_email

logger = logging.getLogger(__name__)

API = 'https://api.github.com/users/'
# A profile with none of these filled in is not worth keeping as a lead.
_SIGNAL_FIELDS = ('name', 'bio', 'email', 'blog', 'company', 'twitter_username')


def _fetch_user(username: str) -> Optional[dict]:
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': random_user_agent()}
    try:
        resp = requests.get(API + username, headers=headers, timeout=15,
                            proxies=get_requests_proxies())
    except requests.exceptions.Timeout:
        logger.error("Timeout fetching GitHub profile @%s", username)
        return None
    except requests.exceptions.RequestException as exc:
        logger.error("Error fetching GitHub profile @%s: %s", username, exc)
        return None

    if resp.status_code == 200:
        return resp.json()
    reasons = {404: f"user @{username} not found",
               403: "rate limit exceeded (60/hour without a token)"}
    logger.error("GitHub: %s", reasons.get(resp.status_code, f"HTTP {resp.status_code} for @{username}"))
    return None


def scrape_profile(username: str) -> Optional[Dict]:
    """Return a normalized lead dict for a GitHub user, or None."""
    data = _fetch_user(username)
    if data is None:
        return None
    if not any(data.get(f) for f in _SIGNAL_FIELDS):
        logger.info("GitHub user @%s has no profile data", username)
        return None

    bio = data.get('bio') or ''
    return {
        'platform': 'github',
        'username': data.get('login') or username,
        'full_name': data.get('name') or '',
        'bio': bio,
        'email': data.get('email') or extract_email(bio),
        'company': (data.get('company') or '').lstrip('@'),
        'location': data.get('location') or '',
        'website': data.get('blog') or '',
        'twitter': data.get('twitter_username') or '',
        'follower_count': data.get('followers', 0),
        'following_count': data.get('following', 0),
        'public_repos': data.get('public_repos', 0),
        'is_hireable': bool(data.get('hireable')),
        'profile_url': data.get('html_url') or f'https://github.com/{username}',
    }
