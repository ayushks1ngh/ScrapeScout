"""Pure-logic tests for LeadEnricher (no network)."""
import pytest

from scrapescout.scrapers.enrichment import LeadEnricher


@pytest.fixture
def e():
    return LeadEnricher()


@pytest.mark.parametrize('email,ok', [
    ('jane@acme.io', True),
    ('jane@example.com', False),
    ('x@sentry.io', False),
    ('logo@2x.png', False),
    ('hello@wixpress.com', False),
])
def test_is_valid_email(e, email, ok):
    assert e._is_valid_email(email) is ok


def test_extract_email_skips_blacklisted_and_takes_first_valid(e):
    r = e._extract_from_text('a@example.com b@acme.io c@other.io')
    assert r['email'] == 'b@acme.io'


def test_extract_empty(e):
    assert e._extract_from_text('') == {'email': None, 'phone': None}


@pytest.mark.parametrize('html,expected', [
    ('<a href="tel:+1 555-123-4567">call</a>', '+1 555-123-4567'),
    ('<a href="https://wa.me/15551234567">wa</a>', '+15551234567'),
    ('<p>Call (555) 123-4567 today</p>', '(555) 123-4567'),
    ('<script>var x="(555) 123-4567"</script><p>none</p>', None),
    ('<p>no numbers</p>', None),
])
def test_extract_phone(e, html, expected):
    assert e._extract_phone_from_text(html) == expected


@pytest.mark.parametrize('local,pattern', [
    ('jane.doe', 'first.last'),
    ('j.doe', 'f.last'),
    ('jane', 'first'),
    ('jd123', None),
])
def test_detect_pattern(e, local, pattern):
    assert e._detect_pattern(local) == pattern


def test_apply_pattern(e):
    assert e._apply_pattern('first.last', 'jane', 'doe', 'acme.io') == 'jane.doe@acme.io'
    assert e._apply_pattern('flast', 'jane', 'doe', 'acme.io') == 'jdoe@acme.io'
    assert e._apply_pattern('bogus', 'jane', 'doe', 'acme.io') is None


@pytest.mark.parametrize('site,domain', [
    ('https://www.acme.io/about', 'acme.io'),
    ('acme.io', 'acme.io'),
])
def test_extract_domain(e, site, domain):
    assert e._extract_domain(site) == domain


def test_lead_score_bounds_and_components(e):
    assert e._calculate_lead_score({}) == 0
    full = {'email': 'a@b.io', 'email_source': 'hunter.io', 'phone': '1', 'is_verified': True,
            'follower_count': 10000, 'website': 'b.io', 'bio': 'Founder'}
    assert e._calculate_lead_score(full) == 100  # capped
    assert e._calculate_lead_score({'email': 'a@b.io'}) == 30
    assert e._calculate_lead_score({'follower_count': 10}) == 5


def _site(monkeypatch, pages):
    asked = []
    monkeypatch.setattr(LeadEnricher, '_fetch_page', lambda self, url, **kw: asked.append(url) or pages.get(url))
    monkeypatch.setattr('scrapescout.scrapers.enrichment.random_delay', lambda *a: None)
    return asked


def test_a_weak_email_on_the_home_page_does_not_end_the_search(monkeypatch):
    asked = _site(monkeypatch, {
        'https://acme.de/berlin': 'site by dev@agency.example.org tel <a href="tel:+493012345678">call</a> <a href="/kontakt">Kontakt</a>',
        'https://acme.de/kontakt': '<a href="mailto:info@acme.de">Mail</a>'})
    out = LeadEnricher()._deep_scrape_website('https://acme.de/berlin')
    assert (out['email'], out['email_url']) == ('info@acme.de', 'https://acme.de/kontakt')
    assert asked == ['https://acme.de/berlin', 'https://acme.de/kontakt']


def test_usual_pages_are_tried_when_nothing_is_linked(monkeypatch):
    asked = _site(monkeypatch, {'https://acme.de/berlin': 'hello'})
    LeadEnricher()._deep_scrape_website('https://acme.de/berlin')
    assert asked[1:3] == ['https://acme.de/contact', 'https://acme.de/contact-us']


def test_no_personal_name_is_invented_for_a_business(monkeypatch):
    _site(monkeypatch, {})
    out = LeadEnricher().enrich_lead({'platform': 'openstreetmap', 'full_name': 'Carex Clinic', 'website': 'https://carex.example'})
    assert not out.get('email') and not out.get('possible_emails')
