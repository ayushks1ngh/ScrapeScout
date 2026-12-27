"""Lead enrichment: find and check an email and phone for a scraped profile.

Order of evidence: bio text, the lead's link-in-bio page, the lead's own website, a company domain inferred from the
headline, the naming convention on that domain, links in the bio and (optionally) Hunter.io.
Every candidate is scored and SMTP-checked. An address the person published wins over one found
elsewhere, and a guessed address is only used when the mail server confirms it.
"""

import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Dict, List, Optional, Tuple

import httpx

from urllib.parse import urlparse

from scrapescout import firecrawl
from scrapescout.scrapers import contacts, emailguess
from scrapescout.scrapers.ai import ai_enabled, ai_enrich_website
from scrapescout.scrapers.fetch import fetch
from scrapescout.scrapers.linktree import PLATFORMS as LINK_PAGE_PLATFORMS
from scrapescout.scrapers.linktree import is_link_page, scrape_link_page
from scrapescout.scrapers.stealth import ProxyUnavailable, random_delay
from scrapescout.scrapers.utils import as_bool, as_int, on_host, own_website

logger = logging.getLogger(__name__)


def norm(text: str) -> str:
    return re.sub(r'[\W_]+', '', text.lower())

# Sites that only ever hold the platform's own contact details.
UNHELPFUL_SITES = ('youtube.com', 'youtu.be', 'instagram.com', 'tiktok.com', 'twitter.com', 'x.com',
                   'facebook.com', 'linktr.ee', 'stan.store', 'beacons.ai', 'bit.ly', 'spotify.com')
SITE_PAGES = ('/contact', '/contact-us', '/about', '/about-us')   # tried when the home page links to none
BIO_KEYWORDS = ('coach', 'consultant', 'ceo', 'founder', 'entrepreneur', 'agency', 'business',
                'owner', 'director', 'manager')


class LeadEnricher:

    def __init__(self, hunter_api_key: Optional[str] = None):
        self.hunter_api_key = hunter_api_key
        self._domain_pattern_cache: Dict[str, Optional[str]] = {}
        self._cache_lock = threading.Lock()

    # ---- main entry points -------------------------------------------------

    def enrich_lead(self, lead_data: Dict) -> Dict:
        lead = lead_data.copy()
        name = lead_data.get('full_name')
        website = lead_data.get('website') or ''
        candidates: List[Tuple[str, str]] = []  # (email, source)
        seen_on: Dict[str, str] = {}             # email -> the page it was read from
        profile_url = lead_data.get('profile_url') or ''

        def absorb(info: Dict, source: str, page: str = '') -> None:
            if info.get('email') and self._is_valid_email(info['email']):
                candidates.append((info['email'], source))
                seen_on.setdefault(info['email'].lower(), info.get('email_url') or page)
            if info.get('phone') and not lead.get('phone'):
                lead['phone'], lead['phone_source'] = info['phone'], source
                lead['phone_url'] = info.get('phone_url') or page

        if lead_data.get('email') and self._is_valid_email(lead_data['email']):
            listed = lead_data.get('email_source') == 'openstreetmap'
            candidates.append((lead_data['email'], 'openstreetmap' if listed else 'profile'))
            seen_on[lead_data['email'].lower()] = profile_url

        bio = lead_data.get('bio') or ''
        found = self._extract_from_text(bio)
        if found['email']:
            candidates.append((found['email'], 'bio'))
            seen_on.setdefault(found['email'].lower(), profile_url)
        if found['phone']:
            lead['phone'], lead['phone_source'], lead['phone_url'] = found['phone'], 'bio', profile_url

        opened = self._open_link_pages(lead, absorb)
        website = lead.get('website') or ''

        site_emails: List[str] = []
        site_ok = bool(website) and not on_host(website, UNHELPFUL_SITES)
        if site_ok:
            info = self._deep_scrape_website(website)
            site_emails = info.get('all_emails', [])
            absorb(info, 'website')
            if info.get('socials'):
                lead['socials'] = {**info['socials'], **(lead.get('socials') or {})}

        company_domain = None
        if not site_ok or not site_emails:
            company_domain = self._find_company_domain(lead_data)
            if company_domain and not self._names_the_company(company_domain, lead_data):
                company_domain = None
            if company_domain:
                lead['company_domain'] = company_domain
                if not site_ok:
                    info = self._deep_scrape_website('https://' + company_domain)
                    site_emails = info.get('all_emails', [])
                    absorb(info, 'website')

        work_domain = company_domain or (self._extract_domain(website) if site_ok else None)
        work_site = 'https://' + work_domain if work_domain else None

        is_person = lead_data.get('platform') != 'openstreetmap'     # "Carex Clinic" has no first and last name
        if name and work_site and is_person:
            predicted = self._predict_email_from_pattern(name, work_site, site_emails)
            if predicted:
                candidates.append((predicted, 'pattern'))
            if not candidates:
                for guess in self._generate_email_candidates(name, work_site)[:5]:
                    check = self._verify_email_smtp(guess)
                    if check['status'] == 'valid':
                        candidates.append((guess, 'smtp_guess'))
                        break

        if self.hunter_api_key and name and website:
            hunted = self._find_with_hunter(name, website)
            if hunted:
                candidates.append((hunted, 'hunter.io'))

        for link in [l for l in self._extract_bio_links(bio) if l not in opened][:3]:
            absorb(self._scrape_link_page(link), 'bio_link', link)

        best = self._best_candidate(candidates, len(site_emails))
        if best:
            lead.update(email=best['email'], email_score=best['score'],
                        email_source=best['source'], email_verified=best['verified'],
                        email_status=best['status'], email_status_reason=best['reason'],
                        email_checked_at=best['checked_at'],
                        email_url=seen_on.get(best['email'].lower(), ''))
        elif name and work_site and is_person:
            guesses = [email for email, source in candidates if source in emailguess.GUESSED]
            guesses += self._generate_email_candidates(name, work_site)
            lead['possible_emails'] = list(dict.fromkeys(guesses))

        lead['lead_score'] = self._calculate_lead_score(lead)
        return lead

    def enrich_bulk(self, leads: List[Dict], max_workers: int = 3) -> List[Dict]:
        results = []
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {pool.submit(self.enrich_lead, lead): lead for lead in leads}
            for fut in as_completed(futures):
                try:
                    results.append(fut.result())
                except Exception as exc:
                    logger.error("Enrichment error: %s", exc)
                    results.append(futures[fut])
        return results

    # ---- steps -------------------------------------------------------------

    def _best_candidate(self, candidates: List[Tuple[str, str]], site_email_count: int) -> Optional[Dict]:
        def rank(c: Dict) -> tuple:
            return (c['status'] != 'invalid', c['source'] in emailguess.PUBLISHED_BY_PERSON, c['score'])

        seen, best = set(), None
        for email, source in candidates:
            if email.lower() in seen:
                continue
            seen.add(email.lower())
            scored = emailguess.score_email(email, source, site_email_count)
            if source in emailguess.GUESSED and scored['status'] != 'valid':
                continue
            if best is None or rank(scored) > rank(best):
                best = scored
        return best

    def _open_link_pages(self, lead: Dict, absorb: Callable) -> List[str]:
        """Read the person's own link-in-bio page: it often holds the only email and the real website."""
        listed = [l.get('url') if isinstance(l, dict) else l for l in lead.get('links') or []]
        bio_links = self._extract_bio_links(lead.get('bio') or '')
        pages = [u for u in dict.fromkeys([lead.get('website'), *listed, *bio_links]) if u and is_link_page(u)][:2]
        if lead.get('platform') in LINK_PAGE_PLATFORMS:
            return []                                      # this lead already is such a page
        for url in pages:
            page = scrape_link_page(url)
            if not page:
                continue
            absorb(page, 'link_page', page['profile_url'])
            if page.get('website') and not own_website([lead.get('website') or '']):
                lead['website'] = page['website']
            known = {l.get('url') if isinstance(l, dict) else l for l in lead.get('links') or []}
            lead['links'] = (lead.get('links') or []) + [l['url'] for l in page['links'] if l['url'] not in known]
            lead['socials'] = {**page['socials'], **(lead.get('socials') or {})}
        return pages

    def _names_the_company(self, domain: str, lead: Dict) -> bool:
        """acme.com is a guess until its own home page says "Acme": the name may belong to someone else."""
        from scrapescout.healing.generic import meta_tags
        html = self._fetch_page('https://' + domain) or ''
        title = re.search(r'<title[^>]*>([^<]+)', html, re.IGNORECASE)
        meta = meta_tags(html)
        heard = norm(' '.join([title.group(1) if title else '', meta.get('og:site_name', ''), meta.get('og:title', '')]))
        slug = norm(domain.split('.')[0])
        about = norm(lead.get('company') or lead.get('headline') or '')
        return len(slug) >= 4 and slug in heard and slug in about

    def _fetch_page(self, url: str, render: bool = True) -> Optional[str]:
        """The page's HTML. `render=False` for addresses we only guess exist: not worth a browser."""
        try:
            res = fetch(url, timeout=15, public_only=True)  # the link came from a stranger's profile
            if res is None:
                return (render and firecrawl.render(url)) or None
            if res.ok:
                target = contacts.forwards_to(res.text, url)
                if target:
                    res = fetch(target, timeout=15, public_only=True) or res
                if render and res.ok and firecrawl.is_empty_shell(res.text):
                    return firecrawl.render(target or url) or res.text
                return res.text if res.ok else None
        except ProxyUnavailable:
            raise
        except Exception as exc:
            logger.debug("Error fetching %s: %s", url, exc)
        return None

    def _deep_scrape_website(self, website: str) -> Dict:
        """Read the given page, then the contact pages it links to, until a good email and a phone are in hand."""
        if not website.startswith('http'):
            website = 'https://' + website
        out: Dict = {'email': None, 'phone': None, 'all_emails': []}
        from scrapescout.lead.any_url import social_links      # that module needs this one
        everything: List[str] = []

        parts = urlparse(website)
        root = f'{parts.scheme}://{parts.netloc}'
        queue, seen, linked = [website], set(), []
        while queue:
            page_url = queue.pop(0)
            seen.add(page_url.rstrip('/'))
            html = self._fetch_page(page_url) if page_url == website or linked else self._fetch_page(page_url, render=False)
            if page_url == website:
                linked = contacts.contact_pages(html or '', website)
                queue = linked or [root + suffix for suffix in SITE_PAGES]
                queue = [u for u in queue if u.rstrip('/') not in seen]
            if not html:
                continue
            out['socials'] = {**social_links(html), **out.get('socials', {})}
            emails = contacts.page_emails(html, website)
            everything.extend(emails)
            phone = contacts.find_phone(html)
            if emails and (not out['email'] or contacts.fit(emails[0], website) > contacts.fit(out['email'], website)):
                out['email'], out['email_url'] = emails[0], page_url
            if phone and not out['phone']:
                out['phone'], out['phone_url'] = phone, page_url
            if out['email'] and out['phone'] and contacts.fit(out['email'], website) >= 2:
                break
            if queue:
                random_delay(0.3, 0.8)

        if not out['email'] and ai_enabled():  # last resort: let the LLM read the site
            ai = ai_enrich_website(website)
            if ai.get('email') and self._is_valid_email(ai['email']):
                out['email'] = ai['email']
                everything.append(ai['email'])
            out['phone'] = out['phone'] or ai.get('phone')

        out['all_emails'] = list(set(everything))
        return out

    def _scrape_link_page(self, url: str) -> Dict[str, Optional[str]]:
        html = self._fetch_page(url)
        return self._extract_from_text(html) if html else {'email': None, 'phone': None}

    def _find_with_hunter(self, full_name: Optional[str], website: Optional[str]) -> Optional[str]:
        names = emailguess.split_name(full_name or '')
        domain = self._extract_domain(website) if website else None
        if not (self.hunter_api_key and names and domain):
            return None
        try:
            resp = httpx.get('https://api.hunter.io/v2/email-finder', timeout=10, params={
                'domain': domain, 'first_name': names[0], 'last_name': names[1],
                'api_key': self.hunter_api_key})
            return (resp.json().get('data') or {}).get('email')
        except Exception as exc:
            logger.debug("Hunter.io error: %s", exc)
            return None

    def _calculate_lead_score(self, lead: Dict) -> int:
        score = 0
        if lead.get('email') and lead.get('email_status') != 'invalid':
            score += 30 + (5 if lead.get('email_source') == 'hunter.io' else 0)
        if lead.get('phone'):
            score += 30
        if as_bool(lead.get('is_verified')):
            score += 10
        if lead.get('website'):
            score += 10

        followers = as_int(lead.get('follower_count'))
        if 5000 <= followers <= 50000:
            score += 15
        elif 1000 <= followers <= 100000:
            score += 10
        elif followers > 0:
            score += 5

        if any(k in (lead.get('bio') or '').lower() for k in BIO_KEYWORDS):
            score += 5
        return min(score, 100)

    # ---- thin wrappers over the helper modules (kept for existing callers) --

    def _extract_from_text(self, text: str) -> Dict[str, Optional[str]]:
        return contacts.extract_contacts(text)

    def _is_valid_email(self, email: str) -> bool:
        return contacts.is_valid_email(email)

    def _extract_phone_from_text(self, text: str) -> Optional[str]:
        return contacts.find_phone(text)

    def _extract_domain(self, website: str) -> Optional[str]:
        return contacts.domain_of(website)

    def _extract_bio_links(self, bio: str) -> List[str]:
        return contacts.find_links(bio)

    def _detect_pattern(self, local_part: str) -> Optional[str]:
        return emailguess.detect_pattern(local_part)

    def _apply_pattern(self, pattern: str, first: str, last: str, domain: str) -> Optional[str]:
        return emailguess.apply_pattern(pattern, first, last, domain)

    def _predict_email_from_pattern(self, full_name: str, website: str,
                                    site_emails: List[str]) -> Optional[str]:
        domain = self._extract_domain(website)
        return emailguess.predict_from_site(full_name, domain, site_emails) if domain else None

    def _generate_email_candidates(self, full_name: str, website: str) -> List[str]:
        return emailguess.candidate_addresses(full_name, self._extract_domain(website) or '')

    def _verify_email_smtp(self, email: str) -> Dict:
        return emailguess.verify_smtp(email)

    def _find_company_domain(self, lead: Dict) -> Optional[str]:
        return emailguess.find_company_domain(lead)


def enrich_lead(lead_data: Dict, hunter_api_key: Optional[str] = None) -> Dict:
    return LeadEnricher(hunter_api_key=hunter_api_key).enrich_lead(lead_data)
