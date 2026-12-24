"""LinkedIn profiles through the logged-in Voyager API (needs an li_at session cookie)."""

import logging
from typing import Dict, Optional, Tuple

import httpx

from scrapescout.config import linkedin_cookie
from scrapescout.scrapers.utils import extract_email

logger = logging.getLogger(__name__)

FEED_URL = 'https://www.linkedin.com/feed/'
PROFILE_API = 'https://www.linkedin.com/voyager/api/identity/dash/profiles'

_session: Dict[str, object] = {}  # holds 'client' and 'csrf' once logged in


def _get_li_cookie() -> Optional[str]:
    cookie = linkedin_cookie()
    if cookie and len(cookie) < 50:
        logger.warning("LinkedIn cookie looks too short; it may be invalid")
    return cookie or None


def _new_client(timeout: int) -> Optional[httpx.Client]:
    cookie = _get_li_cookie()
    if not cookie:
        return None
    client = httpx.Client(follow_redirects=True, timeout=timeout)
    client.cookies.set('li_at', cookie, domain='.linkedin.com')
    return client


def validate_cookie() -> dict:
    """Report whether the configured cookie still opens the LinkedIn feed."""
    client = _new_client(15)
    if client is None:
        return {'valid': False, 'message': 'No cookie set'}
    try:
        resp = client.get(FEED_URL)
    except Exception as exc:
        return {'valid': False, 'message': f'Connection error: {exc}'}
    final = str(resp.url)
    if resp.status_code == 200 and 'feed' in final:
        return {'valid': True, 'message': 'Cookie is valid'}
    if 'login' in final or 'authwall' in final:
        return {'valid': False, 'message': 'Cookie expired - please re-export'}
    return {'valid': False, 'message': f'Unexpected response: {resp.status_code}'}


def _get_session() -> Tuple[Optional[httpx.Client], Optional[str]]:
    if _session.get('client') and _session.get('csrf'):
        return _session['client'], _session['csrf']
    client = _new_client(20)
    if client is None:
        return None, None
    client.get(FEED_URL)  # sets JSESSIONID, which doubles as the CSRF token
    csrf = next((c.value.strip('"') for c in client.cookies.jar if c.name == 'JSESSIONID'), None)
    if not csrf:
        logger.error("Could not extract CSRF token from LinkedIn")
        return None, None
    _session.update(client=client, csrf=csrf)
    return client, csrf


def _summary(person: dict) -> str:
    if person.get('summary'):
        return person['summary']
    multi = person.get('multiLocaleSummary')
    return multi.get('en_US', '') if isinstance(multi, dict) else ''


def scrape_linkedin_profile(username: str) -> Optional[Dict]:
    """Return a lead dict for a LinkedIn member, or None."""
    if not _get_li_cookie():
        logger.error("LINKEDIN_COOKIE not set in .env")
        return None
    client, csrf = _get_session()
    if not client:
        logger.error("Failed to start a LinkedIn session; the cookie may be expired")
        return None

    logger.info("Scraping LinkedIn profile: %s", username)
    headers = {'csrf-token': csrf,
               'Accept': 'application/vnd.linkedin.normalized+json+2.1',
               'x-li-lang': 'en_US', 'x-restli-protocol-version': '2.0.0'}
    try:
        resp = client.get(PROFILE_API, params={'q': 'memberIdentity', 'memberIdentity': username},
                          headers=headers)
    except httpx.RequestError as exc:
        logger.error("Request error for %s: %s", username, exc)
        return None

    if resp.status_code == 401:
        _session.clear()
        logger.error("LinkedIn cookie expired. Re-export your li_at cookie.")
        return None
    if resp.status_code == 403:
        logger.error("Profile %s is restricted or not accessible", username)
        return None
    if resp.status_code != 200:
        logger.error("HTTP %s for %s", resp.status_code, username)
        return None
    try:
        included = resp.json().get('included', [])
    except ValueError:
        logger.error("Invalid response for %s", username)
        return None

    person = next((i for i in included if 'firstName' in i and 'lastName' in i), None)
    if not person:
        logger.error("No profile data found for %s", username)
        return None

    handle = person.get('publicIdentifier', username)
    bio = _summary(person)
    sites = [w['url'] for w in person.get('websites') or [] if isinstance(w, dict) and w.get('url')]
    lead = {
        'platform': 'linkedin',
        'username': handle,
        'full_name': f"{person.get('firstName', '')} {person.get('lastName', '')}".strip(),
        'headline': person.get('headline', ''),
        'bio': bio,
        'profile_url': f'https://www.linkedin.com/in/{handle}/',
        'is_verified': person.get('showVerificationBadge', False),
        'is_premium': person.get('premium', False),
        'is_influencer': person.get('influencer', False),
        'website': sites[0] if sites else '',
        'email': extract_email(bio),
    }
    logger.info("Scraped %s: %s | %s", username, lead['full_name'], lead['headline'][:50])
    return lead
