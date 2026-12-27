"""A creator's only link is often a Linktree: its email and website belong to the lead."""
import pytest

from scrapescout.scrapers import enrichment, linktree
from scrapescout.scrapers.enrichment import LeadEnricher
from scrapescout.scrapers.utils import own_website, with_scheme

PAGE = {'platform': 'linktree', 'username': 'jane', 'email': 'jane@x.io', 'phone': '', 'website': 'https://jane.io',
        'links': [{'title': 'Site', 'url': 'https://jane.io'}, {'title': 'YT', 'url': 'https://youtube.com/@jane'}],
        'socials': {'youtube': 'jane'}, 'profile_url': 'https://linktr.ee/jane'}


@pytest.fixture
def offline(monkeypatch):
    opened = []
    monkeypatch.setattr(enrichment, 'scrape_link_page', lambda url: opened.append(url) or dict(PAGE))
    monkeypatch.setattr(enrichment, 'random_delay', lambda *a: None)
    monkeypatch.setattr(enrichment, 'ai_enabled', lambda: False)
    monkeypatch.setattr(LeadEnricher, '_fetch_page', lambda self, url, **kw: None)
    monkeypatch.setattr(LeadEnricher, '_find_company_domain', lambda self, lead: None)
    monkeypatch.setattr(enrichment.emailguess, 'verify_smtp',
                        lambda email: {'status': 'unknown', 'reason': 'not checked', 'checked_at': 'now'})
    return opened


@pytest.mark.parametrize('lead', [
    {'website': 'https://linktr.ee/jane'},
    {'website': '', 'links': ['https://linktr.ee/jane']},
    {'website': '', 'bio': 'all my links: linktr.ee/jane'},
])
def test_link_page_fills_email_website_and_socials(offline, lead):
    out = LeadEnricher().enrich_lead({'platform': 'instagram', 'username': 'jane', **lead})
    assert (out['email'], out['email_source'], out['email_url']) == ('jane@x.io', 'link_page', 'https://linktr.ee/jane')
    assert out['website'] == 'https://jane.io' and out['socials'] == {'youtube': 'jane'}
    assert 'https://youtube.com/@jane' in out['links'] and offline == ['https://linktr.ee/jane']


def test_an_own_website_is_kept_and_a_link_page_is_not_reopened(offline):
    out = LeadEnricher().enrich_lead({'platform': 'instagram', 'website': 'https://mine.io', 'links': ['https://linktr.ee/jane']})
    assert out['website'] == 'https://mine.io'
    offline.clear()
    LeadEnricher().enrich_lead(dict(PAGE))
    assert offline == []


def test_where_a_website_email_was_found(offline, monkeypatch):
    pages = {'https://acme.io/contact': 'write to hi@acme.io or (555) 123-4567'}
    monkeypatch.setattr(LeadEnricher, '_fetch_page', lambda self, url, **kw: pages.get(url))
    out = LeadEnricher().enrich_lead({'platform': 'youtube', 'website': 'https://acme.io'})
    assert out['email_url'] == out['phone_url'] == 'https://acme.io/contact'


def test_which_urls_are_link_pages(monkeypatch):
    asked = []
    monkeypatch.setattr(linktree, '_scrape_profile', lambda user, platform: asked.append((platform, user)))
    for url in ('https://linktr.ee/jane?x=1', 'stan.store/jo', 'https://bio.link/al/shop', 'https://linktr.ee/', 'https://a.com/b'):
        linktree.scrape_link_page(url)
    assert asked == [('linktree', 'jane'), ('stan', 'jo'), ('biolink', 'al')]


def test_own_website_and_scheme():
    assert own_website(['http://twitter.com/a', 'https://linktr.ee/a', 'mailto:a@b.c', 'https://a.io']) == 'https://a.io'
    assert own_website(['https://twitch.tv/a']) == ''
    assert with_scheme('linktr.ee/a') == 'https://linktr.ee/a' and with_scheme('mailto:a@b.c') == 'mailto:a@b.c'


@pytest.mark.parametrize('title,used', [('Acme Corp - Tools', True), ('Domain for sale', False)])
def test_guessed_company_site_must_name_the_company(offline, monkeypatch, title, used):
    monkeypatch.setattr(LeadEnricher, '_find_company_domain', lambda self, lead: 'acme.com')
    monkeypatch.setattr(LeadEnricher, '_fetch_page', lambda self, url, **kw: f'<title>{title}</title> sales@acme.com')
    out = LeadEnricher().enrich_lead({'platform': 'linkedin', 'headline': 'CEO at Acme', 'website': ''})
    assert (out.get('email') == 'sales@acme.com') is used
