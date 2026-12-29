"""lead_from_url(): known profile URLs use the platform scraper; any other page gets generic extraction."""

import html as _html
import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

from scrapescout.healing import generic
from scrapescout.healing.engine import default_llm, heal
from scrapescout.healing.schema import is_valid
from scrapescout.lead.detect import detect

_HREF = re.compile(r'href=["\'](https?://[^"\'#\s]+)["\']', re.IGNORECASE)
_TITLE = re.compile(r'<title[^>]*>([^<]+)</title>', re.IGNORECASE)
_H1 = re.compile(r'<h1[^>]*>(.*?)</h1>', re.IGNORECASE | re.DOTALL)
_MAILTO = re.compile(r'href=["\']mailto:([^"\'?\s]+)', re.IGNORECASE)

_SITE_BUILDERS = {'wix', 'squarespace', 'wordpress', 'wordpressdotcom', 'shopify', 'godaddy', 'weebly', 'webflow'}
# scrapers that run the whole extraction ladder themselves
SELF_HEALING = {'instagram', 'tiktok', 'youtube', 'pinterest'}
# read through an API or a login: their web page has nothing for a visitor
NO_PAGE = {'bluesky', 'twitter'}


@dataclass
class LeadResult:
    lead: Optional[Dict[str, Any]]
    source: str  # platform name, or 'web'
    tier: str    # primary | generic | learned | llm | none


def _platform_scraper(platform: str) -> Optional[Callable[[str], Optional[Dict]]]:
    from scrapescout import agentreach, scrapers as s
    return {
        'instagram': s.scrape_instagram, 'tiktok': s.scrape_tiktok, 'linkedin': s.scrape_linkedin,
        'github': s.scrape_github, 'youtube': s.scrape_youtube, 'twitch': s.scrape_twitch,
        'linktree': s.scrape_linktree, 'pinterest': s.scrape_pinterest,
        'bluesky': s.scrape_bluesky, 'twitter': agentreach.scrape_profile,
    }.get(platform)


def social_links(html: str) -> Dict[str, str]:
    """{platform: url} for every recognised profile link on the page (first one per platform)."""
    found: Dict[str, str] = {}
    for url in _HREF.findall(html or ''):
        d = detect(url)
        if d and d.platform not in found and d.identifier.lstrip('@').lower() not in _SITE_BUILDERS:
            found[d.platform] = url
    return found


def _page_name(html: str, lead: Dict[str, Any]) -> str:
    """Who the page belongs to. An article's headline is not a name; the site it is on is."""
    meta = generic.meta_tags(html)
    if meta.get('og:type', '').lower() == 'article':
        return meta.get('og:site_name', '').strip()
    if lead.get('full_name'):
        return lead['full_name']
    title = _TITLE.search(html or '')
    h1 = _H1.search(html or '')
    options = [meta.get('og:site_name', ''),
               re.split(r'\s+[|•–—-]\s+', _html.unescape(title.group(1)))[0] if title else '',
               _html.unescape(re.sub(r'<[^>]+>', ' ', h1.group(1))) if h1 else '']
    for option in options:
        name = re.sub(r'\s+', ' ', option).strip()
        if name and len(name) <= 80 and not generic.is_generic_title(name):
            return name
    return ''


def is_contactable(lead: Optional[Dict[str, Any]]) -> bool:
    """A web page is only a lead when it names someone and gives a way to reach them."""
    return bool(is_valid(lead) and (lead.get('email') or lead.get('phone') or lead.get('socials')))


def web_primary(html: str, url: str) -> Optional[Dict[str, Any]]:
    """Parser for arbitrary pages: structured data + contact details found in the markup."""
    from scrapescout.scrapers.enrichment import LeadEnricher
    lead = generic.extract(html, 'web', url)
    lead['full_name'] = _page_name(html, lead)
    contact = LeadEnricher()._extract_from_text(html)
    mailto = _MAILTO.findall(html or '')
    lead['email'] = lead['email'] or (mailto[0].lower() if mailto else '') or contact['email'] or ''
    lead['phone'] = lead['phone'] or contact['phone'] or ''
    socials = social_links(html)
    lead['socials'] = socials
    for link in socials.values():
        if link not in lead['links']:
            lead['links'].append(link)
    return lead if is_contactable(lead) else None


def lead_from_url(url: str, llm: Optional[Callable] = default_llm,
                  fetcher: Optional[Callable] = None) -> LeadResult:
    url = url.strip()
    if '://' not in url:
        url = 'https://' + url

    d = detect(url)
    if d:
        scraper = _platform_scraper(d.platform)
        lead = scraper(d.identifier) if scraper else None
        if lead:
            lead.setdefault('profile_url', d.url)
            return LeadResult(lead, d.platform, 'primary')
        if scraper and d.platform in SELF_HEALING | NO_PAGE:
            return LeadResult(None, d.platform, 'none')   # it already tried everything there is

    if fetcher is None:
        from scrapescout.scrapers.fetch import fetch as fetcher
    res = fetcher(url)
    if not res or not res.ok:
        return LeadResult(None, d.platform if d else 'web', 'none')

    if d:   # a platform page: generic data, but only if the page is about this account
        healed = heal(d.platform, url, res.text, llm=llm, account=d.identifier)
    else:
        healed = heal('web', url, res.text, primary=lambda h: web_primary(h, url), llm=llm, accept=is_contactable)
    lead = healed.lead
    if lead is not None:
        lead = {**lead, 'socials': lead.get('socials') or social_links(res.text)}
        lead.setdefault('profile_url', url)
        lead['profile_url'] = lead['profile_url'] or url
    return LeadResult(lead, d.platform if d else 'web', healed.tier)
