"""Guess, verify and score business email addresses."""

import logging
import re
import smtplib
import socket
from typing import Dict, List, Optional

import dns.resolver

logger = logging.getLogger(__name__)

# Starting confidence by where an address was found.
SOURCE_SCORES = {'bio': 90, 'hunter.io': 80, 'website': 70, 'smtp_guess': 70,
                 'bio_link': 65, 'contact_page': 60, 'pattern': 40}
_HELO = 'openscrapper-verify.local'


def split_name(full_name: str) -> Optional[tuple]:
    parts = (full_name or '').lower().strip().split()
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
    own = [e for e in site_emails if e.lower().endswith('@' + domain)]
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


def verify_smtp(email: str) -> Dict:
    """Ask the domain's mail server whether the mailbox exists (and whether it accepts anything)."""
    verdict = {'exists': False, 'accept_all': False, 'score': 0}
    _, _, domain = email.partition('@')
    if not domain or '@' in domain:
        return verdict
    try:
        answers = dns.resolver.resolve(domain, 'MX')
        mx_host = str(min(answers, key=lambda r: r.preference).exchange).rstrip('.')
    except Exception:
        return verdict
    verdict['score'] = 10

    try:
        with smtplib.SMTP(timeout=10) as smtp:
            smtp.connect(mx_host, 25)
            smtp.helo(_HELO)
            smtp.mail('verify@' + _HELO)
            if smtp.rcpt(email)[0] == 250:
                verdict['exists'] = True
                verdict['score'] += 80
            if smtp.rcpt(f'zzznonexistent999@{domain}')[0] == 250:
                verdict['accept_all'] = True
                verdict['score'] = max(verdict['score'] - 40, 30)
    except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError,
            socket.timeout, ConnectionRefusedError, OSError) as exc:
        logger.debug("SMTP verify failed for %s: %s", email, exc)
        verdict['score'] += 20
    return verdict


def score_email(email: str, source: str, site_email_count: int = 0) -> Dict:
    """Combine source confidence with an SMTP check into a 0-100 score."""
    score = SOURCE_SCORES.get(source, 0)
    if source == 'pattern':
        score += 15 if site_email_count >= 3 else 10 if site_email_count >= 1 else 0
    smtp = verify_smtp(email)
    score += 10 if smtp['exists'] else 0
    score -= 20 if smtp['accept_all'] else 0
    return {'email': email, 'score': min(score, 100), 'source': source,
            'verified': smtp['exists'], 'accept_all': smtp['accept_all']}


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
