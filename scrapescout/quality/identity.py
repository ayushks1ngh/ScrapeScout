"""Decide whether two lead dicts describe the same person, and say why.

Evidence is combined as independent probabilities (noisy-or): 1 - prod(1 - weight).
No single weak signal reaches THRESHOLD on its own. Signals that are not independent are counted once:
 - a username that is just the name ("johnsmith") adds little to the same name;
 - an office phone, a company website and an info@ address all say "same company", not "same person".
A link counts as proof only between accounts that look alike, so linking to a brand is not being it.
"""

import difflib
import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from scrapescout.lead.detect import detect
from scrapescout.scrapers.emailguess import PUBLISHED_BY_PERSON

THRESHOLD = 0.8
POSSIBLE = 0.6  # not enough to merge, enough to tell the user about

# domains that say nothing about identity: socials and link aggregators
SHARED_DOMAINS = {
    'instagram.com', 'tiktok.com', 'youtube.com', 'linkedin.com', 'github.com', 'twitch.tv',
    'pinterest.com', 'linktr.ee', 'beacons.ai', 'bit.ly', 'facebook.com', 'bsky.app', 'twitter.com', 'x.com',
    'wa.me', 'gmail.com', 'calendly.com', 'stan.store', 'carrd.co',
}
LINK_IN_BIO = {'linktree', 'stan', 'linkr', 'biolink'}
GENERIC_LOCALS = {'info', 'hello', 'contact', 'admin', 'support', 'sales', 'office', 'team', 'mail', 'hi'}

W_SAME_ACCOUNT = 0.99
W_EMAIL, W_PHONE, W_COMPANY = 0.85, 0.85, 0.5
W_CROSS_LINK, W_LINK_UNLIKE = 0.9, 0.4
W_USERNAME_EQ, W_USERNAME_IS_NAME, W_USERNAME_SIM = 0.65, 0.45, 0.35
W_NAME_EQ, W_BIO = 0.45, 0.4
_FANS = re.compile(r'fans|fan(?![a-z])|fanpage|fanclub')


def _fold(s: str) -> str:
    s = unicodedata.normalize('NFKD', s or '')
    return ''.join(c for c in s if not unicodedata.combining(c)).lower()


def _letters(s: str) -> str:
    """Letters and digits of any script (vowel signs are part of the word in many)."""
    return ''.join(c for c in _fold(s) if c.isalnum() or unicodedata.category(c).startswith('M'))


def norm_name(name: str) -> str:
    return _letters(name)


def norm_username(u: str) -> str:
    return _letters(u)


def _account(u: str) -> str:
    """The exact account name: jane.doe and janedoe are different accounts."""
    return (u or '').strip().lstrip('@').lower()


def _name_words(name: str) -> List[str]:
    first_part = re.split(r'[|•·,(/]| [-–—] ', name or '')[0]
    return [w for w in (_letters(re.sub(r"['’]s$", '', p)) for p in first_part.split()) if w]


def _names(a: Dict[str, Any], b: Dict[str, Any]) -> str:
    """'agree' (equal, or "Jane D" and "Jane Doe"), 'differ', or 'unknown' when one is missing."""
    wa, wb = _name_words(a.get('full_name') or ''), _name_words(b.get('full_name') or '')
    if not wa or not wb:
        return 'unknown'
    if ''.join(wa) == ''.join(wb):
        return 'agree'
    short, rest = sorted((wa, wb), key=len)
    full_match = False
    for word in short:
        hit = next((w for w in rest if w == word), None) \
            or next((w for w in rest if 1 in (len(w), len(word)) and w[0] == word[0]), None)
        if hit is None:
            return 'differ'
        full_match = full_match or (hit == word and len(word) > 1)
        rest.remove(hit)
    return 'agree' if full_match else 'unknown'


def _username_is_name(username: str, name: str) -> bool:
    """johnsmith, smithjohn or jsmith for "John Smith": says nothing the name does not."""
    words = _name_words(name)
    if not words:
        return False
    return username in {''.join(words), ''.join(reversed(words)), words[0][0] + words[-1], words[0] + words[-1][0]}


def _alike(ua: str, ub: str) -> bool:
    if ua and ua == ub:
        return True
    short, long = sorted((ua, ub), key=len)
    if len(short) < 5 or short not in long:
        return False
    return not _FANS.search(long.replace(short, ' ', 1))


def _bio_words(lead: Dict[str, Any]) -> set:
    return {w for w in re.findall(r'\w+', _fold(lead.get('bio') or '')) if len(w) >= 4}


def norm_phone(p: str) -> str:
    digits = re.sub(r'\D', '', p or '')
    return digits[-10:] if len(digits) >= 10 else ''


def domain_of(url: str) -> str:
    if not url:
        return ''
    if '://' not in url:
        url = 'https://' + url
    try:
        host = (urlparse(url).hostname or '').lower()
    except ValueError:
        return ''
    host = host[4:] if host.startswith('www.') else host
    return '' if host in SHARED_DOMAINS or not host else host


def _profile_refs(lead: Dict[str, Any]) -> set:
    """(platform, account) pairs this lead links out to."""
    refs = set()
    for network, handle in (lead.get('socials') or {}).items():   # Linktree gives handles, not URLs
        if isinstance(handle, str) and handle and '/' not in handle:
            refs.add((network, _account(handle)))
    links = [l.get('url') if isinstance(l, dict) else l for l in lead.get('links') or []]
    for url in links + list((lead.get('socials') or {}).values()) \
            + [lead.get('website') or '']:
        d = detect(url) if isinstance(url, str) else None
        if d:
            refs.add((d.platform, _account(d.identifier)))
    return refs


def _lists_as_own(page: Dict[str, Any], account: Optional[Tuple[str, str]]) -> bool:
    """A link-in-bio page naming exactly one account on a platform is naming its owner's."""
    return bool(account) and page.get('platform') in LINK_IN_BIO \
        and [ref for ref in _profile_refs(page) if ref[0] == account[0]] == [account]


def _domains(lead: Dict[str, Any]) -> set:
    """Sites this lead links to or has an address on."""
    links = [l.get('url') if isinstance(l, dict) else l for l in lead.get('links') or []]
    found = {domain_of(l) for l in links if isinstance(l, str)}
    found.add(domain_of((lead.get('email') or '').rpartition('@')[2]))
    return found - {''}


def _self_ref(lead: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    platform, user = lead.get('platform'), _account(lead.get('username') or '')
    return (platform, user) if platform and user else None


def match(a: Dict[str, Any], b: Dict[str, Any]) -> Tuple[float, List[str]]:
    """Return (probability they are the same person, human-readable reasons)."""
    weights: List[float] = []
    reasons: List[str] = []

    def add(w: float, why: str):
        weights.append(w)
        reasons.append(why)

    sa, sb = _self_ref(a), _self_ref(b)
    if sa and sa == sb:
        return W_SAME_ACCOUNT, [f'same {sa[0]} account']
    # two accounts on one platform are usually two people, so a look-alike username proves nothing there
    one_platform = bool(sa and sb and sa[0] == sb[0])
    names = _names(a, b)
    company: List[str] = []

    ea, eb = (a.get('email') or '').lower(), (b.get('email') or '').lower()
    if ea and ea == eb:
        published = all((x.get('email_source') or 'profile') in PUBLISHED_BY_PERSON for x in (a, b))
        if ea.split('@')[0] not in GENERIC_LOCALS and (published or names == 'agree'):
            add(W_EMAIL, f'same email {ea}')
        else:
            company.append(f'same email {ea}')

    pa, pb = norm_phone(a.get('phone') or ''), norm_phone(b.get('phone') or '')
    if pa and pa == pb:
        from_site = 'website' in (a.get('phone_source'), b.get('phone_source'))
        if names == 'agree' or (names == 'unknown' and not one_platform and not from_site):
            add(W_PHONE, 'same phone number')
        else:
            company.append('same phone number')

    da, db = domain_of(a.get('website') or ''), domain_of(b.get('website') or '')
    if da and da == db:
        company.append(f'same website {da}')
    elif da and da in _domains(b):
        company.append(f'both use {da}')
    elif db and db in _domains(a):
        company.append(f'both use {db}')
    if company:
        add(W_COMPANY, ', '.join(company))

    ua, ub = norm_username(a.get('username') or ''), norm_username(b.get('username') or '')
    if (sb and sb in _profile_refs(a)) or (sa and sa in _profile_refs(b)):
        look_alike = names == 'agree' or _alike(ua, ub) or _lists_as_own(a, sb) or _lists_as_own(b, sa)
        add(W_CROSS_LINK if look_alike else W_LINK_UNLIKE, 'one profile links to the other')

    na, nb = norm_name(a.get('full_name') or ''), norm_name(b.get('full_name') or '')
    same_name = len(na) >= 6 and na == nb
    if same_name:
        add(W_NAME_EQ, 'same full name')

    if len(ua) >= 5 and len(ub) >= 5 and not one_platform:
        if ua == ub:
            plain = same_name and _username_is_name(ua, a.get('full_name') or '')
            add(W_USERNAME_IS_NAME if plain else W_USERNAME_EQ, f'same username "{ua}"')
        elif difflib.SequenceMatcher(None, ua, ub).ratio() >= 0.88:
            add(W_USERNAME_SIM, f'similar usernames "{ua}" / "{ub}"')

    ba, bb = _bio_words(a), _bio_words(b)
    shared = ba & bb
    if len(shared) >= 3 and len(shared) / len(ba | bb) >= 0.3:
        add(W_BIO, 'similar bios')

    p = 1.0
    for w in weights:
        p *= (1 - w)
    return round(1 - p, 3), reasons


def same_person(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    return match(a, b)[0] >= THRESHOLD
