"""Guess, verify and score business email addresses."""

import logging
import re
import secrets
import smtplib
import unicodedata
from datetime import datetime, timezone
from typing import Dict, List, Optional

import dns.resolver

logger = logging.getLogger(__name__)

# Starting confidence by where an address was found.
SOURCE_SCORES = {'profile': 90, 'bio': 90, 'link_page': 90, 'openstreetmap': 80, 'hunter.io': 80, 'website': 70, 'smtp_guess': 70,
                 'bio_link': 65, 'contact_page': 60, 'pattern': 40}
PUBLISHED_BY_PERSON = ('profile', 'bio', 'link_page')   # the person put it there themselves
GUESSED = ('pattern', 'smtp_guess')        # built from a name, never seen anywhere
# Mail servers that did not pick up. Most home networks block port 25: after two different servers,
# stop waiting ten seconds for every address.
_no_answer: set = set()
_HELO = 'scrapescout-verify.local'
_NO_MAILBOX = re.compile(
    r'\b5\.1\.(?:1|10)\b|no such (?:user|recipient|mailbox)|(?:user|recipient|mailbox|address)\S* (?:is )?'
    r'(?:unknown|not found|not exist|does not exist|doesn.t exist)|unknown (?:user|recipient|mailbox)', re.I)
_POLICY = re.compile(r'\b5\.7\.\d+|spamhaus|blocked|block ?list|blacklist|reputation|policy|denied|banned', re.I)


_TITLES = {'dr', 'mr', 'mrs', 'ms', 'miss', 'prof', 'sir', 'phd', 'md', 'mba', 'jr', 'sr', 'ii', 'iii', 'coach'}
_LETTERS = str.maketrans({'ø': 'o', 'Ø': 'O', 'ß': 'ss', 'ł': 'l', 'Ł': 'L', 'æ': 'ae', 'Æ': 'Ae', 'đ': 'd', 'ı': 'i'})
_SHARED = {'info', 'hello', 'contact', 'admin', 'support', 'sales', 'office', 'team', 'mail', 'hi', 'press', 'jobs',
           'careers', 'help', 'billing', 'enquiries', 'inquiries', 'marketing', 'booking', 'bookings', 'reception'}


def split_name(full_name: str) -> Optional[tuple]:
    """(first, last) as they would appear in an address: no titles, taglines, emoji or accents."""
    name = re.split(r'[|•·,(/]| [-–—] ', full_name or '')[0]
    plain = unicodedata.normalize('NFKD', name.translate(_LETTERS)).encode('ascii', 'ignore').decode().lower()
    parts = [p for p in (re.sub(r'[^a-z-]', '', w) for w in plain.split()) if p and p not in _TITLES]
    return (parts[0], parts[-1]) if len(parts) >= 2 else None


def detect_pattern(local_part: str) -> Optional[str]:
    """Name the local-part convention: first.last, f.last or first."""
    if '.' in local_part:
        pieces = local_part.split('.')
        if len(pieces) == 2:
            return 'f.last' if len(pieces[0]) == 1 else 'first.last'
    if re.fullmatch(r'[a-z]{2,}', local_part):
        return 'first'
    if re.fullmatch(r'[a-z]\.[a-z]+', local_part):
        return 'f.last'
    return None


def apply_pattern(pattern: str, first: str, last: str, domain: str) -> Optional[str]:
    local = {'first.last': f'{first}.{last}', 'first': first, 'f.last': f'{first[0]}.{last}',
             'flast': f'{first[0]}{last}', 'firstlast': f'{first}{last}'}.get(pattern)
    return f'{local}@{domain}' if local else None


def predict_from_site(full_name: str, domain: str, site_emails: List[str]) -> Optional[str]:
    """Apply the naming convention seen on the company's own addresses to this person."""
    names = split_name(full_name)
    own = [e for e in site_emails if e.lower().endswith('@' + domain) and e.lower().split('@')[0] not in _SHARED]
    if not names or not own:
        return None
    pattern = detect_pattern(own[0].lower().split('@')[0])
    return apply_pattern(pattern, names[0], names[1], domain) if pattern else None


def candidate_addresses(full_name: str, domain: str) -> List[str]:
    names = split_name(full_name)
    if not names or not domain:
        return []
    first, last = names
    return [f'{first}.{last}@{domain}', f'{first}@{domain}', f'{first}{last}@{domain}',
            f'{first[0]}{last}@{domain}', f'{first[0]}.{last}@{domain}',
            f'contact@{domain}', f'info@{domain}']


def _reply(answer) -> str:
    code, text = answer
    text = text.decode('utf-8', 'replace') if isinstance(text, bytes) else str(text)
    return f'{code} {text}'.strip()[:200]


def _says_no_mailbox(answer) -> bool:
    """True only for a permanent refusal that names the mailbox, not a policy or reputation block."""
    text = _reply(answer)
    return 500 <= answer[0] < 600 and not _POLICY.search(text) and bool(_NO_MAILBOX.search(text))


def verify_smtp(email: str) -> Dict:
    """Ask the domain's mail server about a mailbox.

    status is one of:
      valid      the server accepts this address and refuses a made-up one
      invalid    the server (or DNS) says the address cannot receive mail
      catch_all  the server accepts any address, so nothing is proven
      unknown    the check could not be completed; `reason` says why
    """
    def verdict(status: str, reason: str) -> Dict:
        return {'status': status, 'reason': reason,
                'checked_at': datetime.now(timezone.utc).isoformat(timespec='seconds')}

    local, _, domain = email.partition('@')
    if not local or not domain or '@' in domain:
        return verdict('invalid', 'not an email address')
    try:
        answers = dns.resolver.resolve(domain, 'MX')
        mx_host = str(min(answers, key=lambda r: r.preference).exchange).rstrip('.')
    except dns.resolver.NXDOMAIN:
        return verdict('invalid', 'domain does not exist')
    except Exception as exc:
        return verdict('unknown', f'no mail server found ({type(exc).__name__})')
    if not mx_host:
        return verdict('invalid', 'domain does not accept mail')

    if len(_no_answer) >= 2:
        return verdict('unknown', 'this network seems to block mail checks (port 25)')
    try:
        with smtplib.SMTP(timeout=10) as smtp:
            smtp.connect(mx_host, 25)
            _no_answer.clear()
            for greeting in (smtp.helo(_HELO), smtp.mail('verify@' + _HELO)):
                if greeting[0] != 250:
                    return verdict('unknown', f'mail server refused the check: {_reply(greeting)}')
            answer = smtp.rcpt(email)
            if answer[0] not in (250, 251):
                if _says_no_mailbox(answer):
                    return verdict('invalid', f'mailbox refused: {_reply(answer)}')
                return verdict('unknown', f'mail server gave no clear answer: {_reply(answer)}')
            probe = smtp.rcpt(f'zz-{secrets.token_hex(8)}@{domain}')
            if probe[0] in (250, 251):
                return verdict('catch_all', 'domain accepts any address')
            if _says_no_mailbox(probe):
                return verdict('valid', 'mailbox accepted, made-up address refused')
            return verdict('unknown', f'could not rule out a catch-all domain: {_reply(probe)}')
    except (smtplib.SMTPException, OSError) as exc:
        if isinstance(exc, (TimeoutError, ConnectionRefusedError)) or 'unreachable' in str(exc).lower():
            _no_answer.add(mx_host)
        logger.debug("SMTP verify failed for %s: %s", email, exc)
        return verdict('unknown', f'could not reach the mail server ({type(exc).__name__})')


def score_email(email: str, source: str, site_email_count: int = 0) -> Dict:
    """Combine source confidence with an SMTP check into a 0-100 score."""
    score = SOURCE_SCORES.get(source, 0)
    if source == 'pattern':
        score += 15 if site_email_count >= 3 else 10 if site_email_count >= 1 else 0
    check = verify_smtp(email)
    score += {'valid': 10, 'catch_all': -20}.get(check['status'], 0)
    if check['status'] == 'invalid':
        score = 0
    return {'email': email, 'score': max(0, min(score, 100)), 'source': source, 'status': check['status'],
            'reason': check['reason'], 'checked_at': check['checked_at'],
            'verified': check['status'] == 'valid'}


def guess_domain(company_name: str) -> Optional[str]:
    """Find a domain for a company name by probing common TLDs for MX records."""
    clean = re.sub(r'\s+(inc|llc|ltd|co|corp|group|holdings)\.?$', '', company_name.lower().strip(),
                   flags=re.IGNORECASE)
    slug = re.sub(r'[^a-z0-9]', '', clean)
    guesses = [f'{slug}.com', f'{slug}.io', f'{slug}.co']
    words = clean.split()
    if len(words) == 2:
        guesses.append(f'{words[0]}{words[1]}.com')
    for domain in guesses:
        try:
            dns.resolver.resolve(domain, 'MX')
            return domain
        except Exception:
            continue
    return None


_ROLE = r'(?:CEO|CTO|COO|CFO|Founder|Owner|Director|President|Partner)'


def company_names(lead: Dict) -> List[str]:
    """Candidate company names from the company field and the headline, deduplicated."""
    names = [lead.get('company', '')]
    headline = lead.get('headline', '')
    for marker in (' at ', ' @ ', ' - '):
        if marker in headline:
            names.append(headline.split(marker)[-1].strip().rstrip('.'))
    for pat in (rf'{_ROLE}\s+(?:of|at|@|-)\s+(.+?)(?:\s*[|,.]|$)', r'(?:at|@)\s+(.+?)(?:\s*[|,.]|$)'):
        m = re.search(pat, headline, re.IGNORECASE)
        if m:
            names.append(m.group(1).strip())

    seen, unique = set(), []
    for name in names:
        clean = re.sub(r'[^\w\s]', '', name).strip()
        if len(clean) > 2 and clean.lower() not in seen:
            seen.add(clean.lower())
            unique.append(clean)
    return unique


def find_company_domain(lead: Dict) -> Optional[str]:
    for name in company_names(lead)[:3]:
        domain = guess_domain(name)
        if domain:
            return domain
    return None
