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
