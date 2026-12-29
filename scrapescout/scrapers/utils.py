"""Small text helpers shared by the platform scrapers."""

import json
import re
from urllib.parse import urlparse

_EMAIL_RE = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}')
_PHONE_RE = re.compile(r'\+?\(?\d[\d\s().-]{8,}\d')
_SUFFIX = {'k': 10**3, 'm': 10**6, 'b': 10**9}


def extract_email(text: str) -> str:
    """Return the first email address found in text, or ''."""
    m = _EMAIL_RE.search(text or '')
    return m.group(0) if m else ''


def extract_phone(text: str) -> str:
    """Return the first phone-like number with at least 10 digits, digits and a leading + only."""
    for m in _PHONE_RE.finditer(text or ''):
        cleaned = ('+' if m.group(0).lstrip('(').startswith('+') else '') + re.sub(r'\D', '', m.group(0))
        if len(re.sub(r'\D', '', cleaned)) >= 10:
            return cleaned
    return ''


def parse_abbreviated_number(value: str) -> int:
    """Turn '11M', '7.5k', '1,204' into an int. Unparseable input gives 0."""
    s = (value or '').strip().replace(',', '').lower()
    if not s:
        return 0
    factor = _SUFFIX.get(s[-1], 1)
    if factor != 1:
        s = s[:-1]
    try:
        return int(float(s) * factor)
    except ValueError:
        return 0


def as_int(value) -> int:
    """A count from any source: 12, '1,204', '1.2M', '12.5K followers'. Unreadable or negative gives 0."""
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, (int, float)):
        return max(int(value), 0) if value == value and abs(value) != float('inf') else 0
    m = re.match(r'\s*(\d[\d,\s]*(?:\.\d+)?)\s*([kmb])?(?![a-z])', str(value), re.IGNORECASE)
    return parse_abbreviated_number(re.sub(r'\s', '', m.group(1)) + (m.group(2) or '')) if m else 0


def as_bool(value) -> bool:
    """Truth of a value that may have been through a CSV, where False comes back as 'False'."""
    if isinstance(value, str):
        return value.strip().lower() in ('1', 'true', 'yes', 'on')
    return bool(value)


def json_text(raw: str) -> str:
    """Decode the inside of a JSON string literal without breaking accents or emoji."""
    try:
        return json.loads(f'"{raw}"', strict=False)
    except ValueError:
        return raw


def on_host(url: str, hosts) -> bool:
    """True when the URL is on one of these sites. netflix.com is not on x.com."""
    if '://' not in (url or ''):
        url = 'https://' + (url or '')
    try:
        host = (urlparse(url).hostname or '').lower()
    except ValueError:
        return False
    return any(host == h or host.endswith('.' + h) for h in hosts)


LINK_IN_BIO_HOSTS = ('linktr.ee', 'stan.store', 'linkr.bio', 'bio.link')
# Links to these hosts are not a person's own website.
_NOT_A_WEBSITE = LINK_IN_BIO_HOSTS + (
    'beacons.ai', 'bit.ly', 'instagram.com', 'threads.net', 'threads.com', 'twitter.com', 'x.com', 'tiktok.com',
    'youtube.com', 'youtu.be', 'twitch.tv', 'github.com', 'linkedin.com', 'discord.gg', 'discord.com',
    'spotify.com', 'soundcloud.com', 'facebook.com', 'fb.com', 'pinterest.com', 'snapchat.com', 'reddit.com', 'bsky.app',
    'wa.me', 't.me', 'goo.gl', 'maps.google.com', 'patreon.com', 'apps.apple.com', 'play.google.com', 'amazon.com', 'amzn.to',
)


def with_scheme(url: str) -> str:
    """'linktr.ee/jane' -> 'https://linktr.ee/jane'. mailto:, tel: and full URLs stay as they are."""
    url = (url or '').strip()
    return 'https://' + url if url and not re.match(r'[a-z][a-z0-9+-]*:', url, re.IGNORECASE) else url


def own_website(links) -> str:
    """First link that is neither a social network, a shop listing nor a link-in-bio page."""
    return next((u for u in links if u.startswith('http') and not on_host(u, _NOT_A_WEBSITE)), '')
