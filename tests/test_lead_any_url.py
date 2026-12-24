import pytest

from scrapescout.healing import engine
from scrapescout.lead import any_url
from scrapescout.scrapers.fetch import FetchResult

PAGE = '''<html><head><title>Acme Studio</title>
<meta property="og:title" content="Jane Doe | Acme Studio">
<meta property="og:description" content="Brand coach in Austin">
<script type="application/ld+json">{"@type":"Person","name":"Jane Doe","email":"hello@acme.io"}</script>
</head><body><a href="mailto:book@acme.io">Book</a> Call (555) 123-4567
<a href="https://www.instagram.com/janedoe/">IG</a>
<a href="https://github.com/janedoe/repo">repo</a>
<a href="https://www.youtube.com/@JaneDoe">YT</a> ''' + 'x' * 300 + '</body></html>'


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv('SCRAPESCOUT_HOME', str(tmp_path))
    monkeypatch.setattr(engine, '_cache', None)
    yield
    if engine._cache:
        engine._cache.close()


def fetcher_for(html, status=200):
    return lambda url, **kw: FetchResult(url=url, status=status, text=html, engine='http')


def test_social_links_skip_non_profiles():
    s = any_url.social_links(PAGE)
    assert set(s) == {'instagram', 'youtube'}  # the github repo link is not a profile


def test_unknown_site_becomes_a_lead():
    r = any_url.lead_from_url('https://acme.io/about', llm=None, fetcher=fetcher_for(PAGE))
    assert r.source == 'web' and r.tier == 'primary'
    lead = r.lead
    assert lead['full_name'] == 'Jane Doe'
    assert lead['email'] == 'hello@acme.io'  # structured data beats mailto
    assert lead['phone'] == '(555) 123-4567'
    assert lead['socials']['instagram'].endswith('/janedoe/')
    assert lead['profile_url']


def test_mailto_used_when_no_structured_email():
    page = PAGE.replace('"email":"hello@acme.io"', '"x":1')
    r = any_url.lead_from_url('acme.io', llm=None, fetcher=fetcher_for(page))
    assert r.lead['email'] == 'book@acme.io'


def test_known_platform_uses_its_scraper(monkeypatch):
    monkeypatch.setattr(any_url, '_platform_scraper',
                        lambda p: (lambda ident: {'username': ident, 'platform': p, 'full_name': 'J'}))
    r = any_url.lead_from_url('https://www.tiktok.com/@jane', llm=None)
    assert r.source == 'tiktok' and r.lead['username'] == 'jane'
    assert r.lead['profile_url'] == 'https://www.tiktok.com/@jane'


def test_platform_scraper_failure_falls_back_to_page(monkeypatch):
    monkeypatch.setattr(any_url, '_platform_scraper', lambda p: (lambda ident: None))
    own = PAGE.replace('<head>', '<head><link rel="canonical" href="https://www.linkedin.com/in/jane">')
    r = any_url.lead_from_url('https://www.linkedin.com/in/jane', llm=None, fetcher=fetcher_for(own))
    assert r.source == 'linkedin' and r.lead['full_name'] == 'Jane Doe' and r.lead['username'] == 'jane'
    # a page that never mentions the account (login wall, redirect home) is not that person
    assert any_url.lead_from_url('https://www.linkedin.com/in/jane', llm=None, fetcher=fetcher_for(PAGE)).lead is None


def test_a_scraper_that_tried_everything_is_not_followed_by_a_second_download(monkeypatch):
    monkeypatch.setattr(any_url, '_platform_scraper', lambda p: (lambda ident: None))
    calls = []
    r = any_url.lead_from_url('https://www.tiktok.com/@jane', llm=None, fetcher=lambda u, **k: calls.append(u))
    assert r.lead is None and calls == []


def web(html):
    return any_url.lead_from_url('https://acme.io', llm=None, fetcher=fetcher_for(html + 'x' * 300)).lead


def test_plain_business_page_becomes_a_lead():
    lead = web('<title>Acme Plumbing | Leeds &amp; York</title><h1>Welcome</h1><a href="mailto:jo@acme.io">mail</a>')
    assert lead['full_name'] == 'Acme Plumbing' and lead['email'] == 'jo@acme.io'


def test_article_headline_is_not_a_person():
    page = ('<meta property="og:type" content="article"><meta property="og:title" content="10 Best Yoga Studios">'
            '%s<a href="mailto:tips@news.io">tips</a>')
    assert web(page % '<meta property="og:site_name" content="Daily News">')['full_name'] == 'Daily News'
    assert web(page % '') is None


def test_page_with_a_name_but_no_way_to_reach_anyone_is_not_a_lead():
    assert web('<meta property="og:title" content="Our Story">') is None


@pytest.mark.parametrize('title', ['Log in to continue', 'Sign in | Acme', '404 Not Found', 'Just a moment...',
                                   'Access denied', 'Attention Required! | Cloudflare'])
def test_login_and_error_pages_are_not_leads(title):
    assert web(f'<title>{title}</title><a href="mailto:help@acme.io">help</a>') is None


def test_blocked_or_empty_page_gives_none():
    r = any_url.lead_from_url('https://acme.io', llm=None, fetcher=fetcher_for('', status=403))
    assert r.lead is None and r.tier == 'none'
    r = any_url.lead_from_url('https://acme.io', llm=None, fetcher=lambda u, **k: None)
    assert r.lead is None


def test_page_without_any_person_data_is_rejected():
    r = any_url.lead_from_url('https://acme.io', llm=None,
                              fetcher=fetcher_for('<html><body>' + 'lorem ' * 100 + '</body></html>'))
    assert r.lead is None
