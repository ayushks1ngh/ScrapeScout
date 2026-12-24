"""Pull emails, phone numbers and links out of free text or raw HTML."""

import re
from typing import Dict, List, Optional
from urllib.parse import urlparse

EMAIL_RE = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b')
# Addresses on these domains are placeholders or tracking noise, never leads.
JUNK_EMAIL_DOMAINS = ('example.com', 'test.com', 'email.com', 'youremail.com', 'sentry.io',
                      'wixpress.com', 'googleapis.com', 'w3.org', 'schema.org', 'gravatar.com',
                      'wordpress.com')
ASSET_SUFFIXES = ('.png', '.jpg', '.gif', '.css', '.js', '.svg', '.webp', '.ico')

_TEL_HREF = re.compile(r'href=["\']tel:([+\d\s\-().]+)')
_WHATSAPP = re.compile(r'(?:wa\.me/|api\.whatsapp\.com/send\?phone=)(\d+)')
_VISIBLE_PHONES = [
    re.compile(r'\+1[-.\s]?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}'),
    re.compile(r'\+?\d{1,3}[-.\s]\(?\d{3}\)[-.\s]?\d{3}[-.\s]?\d{4}'),
    re.compile(r'\(\d{3}\)[-.\s]?\d{3}[-.\s]?\d{4}'),
]
_URL_RE = re.compile(r'https?://[^\s<>"{}|\\^`\[\]]+|'
                     r'(?:linktr\.ee|stan\.store|beacons\.ai)/[^\s<>"{}|\\^`\[\]]+')


def is_valid_email(email: str) -> bool:
    low = email.lower()
    domain = low.rpartition('@')[2]
    junk = any(domain == d or domain.endswith('.' + d) for d in JUNK_EMAIL_DOMAINS)
    return not junk and not low.endswith(ASSET_SUFFIXES)


def find_emails(text: str) -> List[str]:
    """All plausible emails in text, in order of appearance."""
    return [e for e in EMAIL_RE.findall(text or '') if is_valid_email(e)]


def _plausible_digits(number: str) -> bool:
    return 10 <= len(re.sub(r'[^\d+]', '', number)) <= 15


def _visible_text(html: str) -> str:
    html = re.sub(r'<(script|style)[^>]*>.*?</\1>', ' ', html, flags=re.DOTALL)
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', html))


def find_phone(text: str) -> Optional[str]:
    """Best phone number in text/HTML: tel: links, then WhatsApp links, then visible text."""
    for tel in _TEL_HREF.findall(text):
        if _plausible_digits(tel):
            return tel.strip()
    for digits in _WHATSAPP.findall(text):
        if 10 <= len(digits) <= 15:
            return '+' + digits
    visible = _visible_text(text)
    for pattern in _VISIBLE_PHONES:
        for number in pattern.findall(visible):
            if _plausible_digits(number):
                return number.strip()
    return None


def extract_contacts(text: str) -> Dict[str, Optional[str]]:
    emails = find_emails(text)
    return {'email': emails[0] if emails else None, 'phone': find_phone(text) if text else None}


def find_links(text: str) -> List[str]:
    """URLs mentioned in text, with link-in-bio hosts given an https:// scheme."""
    out = []
    for raw in _URL_RE.findall(text or ''):
        raw = raw.rstrip('.,;:!?)')
        out.append(raw if raw.startswith('http') else 'https://' + raw)
    return out


def domain_of(website: str) -> Optional[str]:
    """Bare host for a URL or domain, without a leading www."""
    try:
        if not website.startswith('http'):
            website = 'https://' + website
        host = urlparse(website).netloc or website
        return host.replace('www.', '')
    except Exception:
        return None
