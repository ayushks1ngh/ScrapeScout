"""Pull emails, phone numbers and links out of free text or raw HTML."""

import re
from html import unescape
from typing import Dict, List, Optional
from urllib.parse import unquote, urldefrag, urljoin, urlparse

EMAIL_RE = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b')
# Addresses on these domains are placeholders or tracking noise, never leads.
JUNK_EMAIL_DOMAINS = ('example.com', 'test.com', 'email.com', 'youremail.com', 'sentry.io',
                      'wixpress.com', 'googleapis.com', 'w3.org', 'schema.org', 'gravatar.com',
                      'wordpress.com', 'domain.com', 'yourdomain.com', 'mysite.com', 'yoursite.com', 'website.com',
                      'company.com', 'mustermann.de', 'musterfirma.de')
_ROBOT_LOCAL = re.compile(r'[0-9a-f]{24,}|example|filler|placeholder|your-?(?:name|e?mail)|(?:max|maxi|erika)[._-]?muster(?:mann|frau)|'
                          r'(?:deine?|ihre?)-?(?:name|e?mail|adresse|daten)|no-?reply|do-?not-?reply|mailer-daemon', re.I)
# Real inboxes, but not where a business reads its enquiries.
_DEPARTMENT = re.compile(r'privacy|datenschutz|dataprotection|gdpr|dsgvo|dpo|legal|compliance|accessibility|abuse|'
                         r'webmaster|jobs?|careers?|karriere|bewerbung|recruit|press|presse|media|billing|invoice|'
                         r'rechnung|newsletter|marketing|loyalty|club|investor', re.I)
FREE_MAIL = {'gmail.com', 'googlemail.com', 'yahoo.com', 'yahoo.co.uk', 'yahoo.in', 'yahoo.co.in', 'hotmail.com',
             'hotmail.co.uk', 'outlook.com', 'live.com', 'icloud.com', 'aol.com', 'btinternet.com', 'gmx.de', 'gmx.net',
             'web.de', 't-online.de', 'freenet.de', 'posteo.de', 'mailbox.org', 'proton.me', 'protonmail.com',
             'rediffmail.com', 'orange.fr', 'wanadoo.fr', 'free.fr', 'libero.it'}
_MAILTO = re.compile(r'href\s*=\s*["\']?\s*mailto:([^"\'>?\s]+)', re.I)
_REFRESH = re.compile(r'<meta[^>]*http-equiv\s*=\s*["\']?refresh[^>]*?url\s*=\s*["\']?([^"\'>]+)', re.I)
_ANCHOR = re.compile(r'<a\b[^>]*?href\s*=\s*["\']([^"\']+)["\'][^>]*>(.*?)</a>', re.I | re.S)
_CONTACT = re.compile(r'contact|kontakt|impressum|imprint|contatt|get[ -]in[ -]touch|reach[ -]us|find[ -]us', re.I)
_POLICY = re.compile(r'cookie|privacy|polic(?:y|ies)|terms', re.I)
_ABOUT = re.compile(r'about|ueber[ -]?uns|über[ -]?uns|chi[ -]siamo|a[ -]propos|our[ -]team', re.I)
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
    return not junk and not low.endswith(ASSET_SUFFIXES) and not _ROBOT_LOCAL.fullmatch(low.partition('@')[0])


def find_emails(text: str) -> List[str]:
    """All plausible emails in text, in order of appearance."""
    return [e for e in EMAIL_RE.findall(text or '') if is_valid_email(e)]


def fit(email: str, site: str) -> int:
    """How likely this is the inbox for enquiries to the business behind `site`. 2 or more is a good answer."""
    local, _, domain = email.lower().partition('@')
    host = (domain_of(site) or '').lower()
    own = domain == host or host.endswith('.' + domain) or domain.endswith('.' + host)
    # acme.com/leeds is the Leeds branch, so leeds@ beats info@
    branch = own and any(word in local for word in re.findall(r'[^\W\d_]{4,}', unquote(urlparse(site).path).lower()))
    return (3 if own else 2 if domain in FREE_MAIL else 0) + branch - (3 if _DEPARTMENT.search(local) else 0)


def page_emails(html: str, site: str) -> List[str]:
    """Emails on a page, best first: by `fit`, then clickable ones, then in order of appearance."""
    linked = [unquote(m) for m in _MAILTO.findall(unescape(html or ''))]
    linked = [e for m in linked for e in find_emails(m)]
    unique = list({e.lower(): e for e in reversed(linked + find_emails(unescape(html or '')))}.values())[::-1]
    clickable = {e.lower() for e in linked}
    unique = [e for e in unique if fit(e, site) >= 0]       # another company's privacy desk is no lead
    return sorted(unique, key=lambda e: (-fit(e, site), e.lower() not in clickable))


def forwards_to(html: str, page_url: str) -> str:
    """Where a page with <meta http-equiv="refresh"> sends its visitors, when that is on the same site."""
    tag = _REFRESH.search(html or '')
    target = urljoin(page_url, unescape(tag.group(1)).strip()) if tag else ''
    same = domain_of(target) == domain_of(page_url) if target.startswith('http') else False
    return target if same and target.rstrip('/') != page_url.rstrip('/') else ''


def contact_pages(html: str, page_url: str, limit: int = 3) -> List[str]:
    """The site's own contact, imprint and about pages, as linked from this page. Contact pages come first."""
    host, found = domain_of(page_url), {}
    for href, label in _ANCHOR.findall(html or ''):
        words = unquote(urlparse(unescape(href)).path) + ' ' + re.sub(r'<[^>]+>', ' ', unescape(label))
        rank = 0 if _CONTACT.search(words) else 1 if _ABOUT.search(words) else None
        try:
            url = urldefrag(urljoin(page_url, unescape(href).strip()))[0]
        except ValueError:
            continue
        if _POLICY.search(words):
            continue
        if rank is None or not url.startswith('http') or domain_of(url) != host or url.lower().endswith('.pdf'):
            continue
        key = url.rstrip('/').partition('://')[2]           # /kontakt and /kontakt/ are one page
        if key != page_url.rstrip('/').partition('://')[2] and rank < found.get(key, (9,))[0]:
            found[key] = (rank, url)
    return [url for _, url in sorted(found.values(), key=lambda f: f[0])][:limit]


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
