"""Small text helpers shared by the platform scrapers."""

import re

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
