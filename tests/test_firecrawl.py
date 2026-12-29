"""Firecrawl's browser: when it is asked, and when it must not be."""
from types import SimpleNamespace as NS

import pytest

from scrapescout import firecrawl
from scrapescout.scrapers import contacts, enrichment
from scrapescout.scrapers import fetch as F
from scrapescout.scrapers.enrichment import LeadEnricher
from scrapescout.scrapers.fetch import FetchResult

SHELL = '<html><title>Acme</title><div id="root"></div><script src="/app.js"></script>' + ' ' * 400
FULL = '<p>' + 'We bake bread every day. ' * 40 + '</p><script></script>'


def page(text, status=200):
    return FetchResult('https://acme.de', status, text, 'http')


@pytest.mark.parametrize('answer,rendered', [
    (page(SHELL), True), (None, True),                       # empty until scripts run; broken certificate chain
    (page(FULL), False), (page(SHELL, 403), False), (page(SHELL, 404), False),      # readable, refused, missing
    (page(SHELL + '<a href="/cdn-cgi/l/email-protection#ab">'), False),              # hides its email from scrapers
])
def test_only_pages_that_need_a_browser_are_rendered(monkeypatch, answer, rendered):
    asked = []
    monkeypatch.setattr(enrichment, 'fetch', lambda url, **kw: answer)
    monkeypatch.setattr(firecrawl, 'render', lambda url: asked.append(url) or '<p>hello@acme.de</p>')
    html = LeadEnricher()._fetch_page('https://acme.de')
    assert bool(asked) is rendered and ('hello@acme.de' in (html or '')) is rendered


def test_guessed_addresses_are_not_worth_a_browser(monkeypatch):
    asked = []
    monkeypatch.setattr(enrichment, 'fetch', lambda url, **kw: page(SHELL))
    monkeypatch.setattr(enrichment, 'random_delay', lambda *a: None)
    monkeypatch.setattr(firecrawl, 'render', lambda url: asked.append(url) or '')
    LeadEnricher()._deep_scrape_website('https://acme.de/shop')
    assert asked == ['https://acme.de/shop']


def _server(monkeypatch, body):
    sent = []
    monkeypatch.setattr(firecrawl, 'saved_url', lambda: 'http://127.0.0.1:3010')
    monkeypatch.setattr(F, 'require_public', lambda url: None)
    monkeypatch.setattr(firecrawl.requests, 'post', lambda url, **kw: sent.append(kw['json']['url']) or NS(json=lambda: body))
    return sent


def test_render_returns_the_page(monkeypatch):
    sent = _server(monkeypatch, {'content': '<p>hi</p>', 'pageStatusCode': 200})
    assert firecrawl.render('https://acme.de') == '<p>hi</p>' and sent == ['https://acme.de']


@pytest.mark.parametrize('body', [
    {'content': 'Forbidden', 'pageStatusCode': 403}, {'error': 'failed'}, [],
    {'content': '<script src="/cdn-cgi/scripts/5c5dd728/cloudflare-static/email-decode.min.js">', 'pageStatusCode': 200}])
def test_refusals_and_hidden_emails_give_nothing(monkeypatch, body):
    _server(monkeypatch, body)
    assert firecrawl.render('https://acme.de') == ''


def test_nothing_is_sent_past_a_proxy_or_to_a_private_address(monkeypatch):
    sent = _server(monkeypatch, {'content': 'x', 'pageStatusCode': 200})

    def private(url):
        raise F.PrivateAddress('no')
    monkeypatch.setattr(F, 'require_public', private)
    assert firecrawl.render('http://192.168.0.1/') == ''
    monkeypatch.setattr(F, 'require_public', lambda url: None)
    monkeypatch.setattr('scrapescout.scrapers.stealth.get_httpx_proxy', lambda: 'http://proxy:1')
    assert firecrawl.render('https://acme.de') == '' and sent == []


def test_not_set_up_means_not_used():
    assert firecrawl.render('https://acme.de') == '' and firecrawl.stop() is False


def test_start_is_local_and_limited(monkeypatch):
    ran = []
    monkeypatch.setattr(firecrawl, '_docker', lambda *a, **k: ran.append(a) or '')
    monkeypatch.setattr(firecrawl, 'healthy', lambda url: True)
    url = firecrawl.start(say=lambda t: None)
    run = ' '.join(next(a for a in ran if a[0] == 'run'))
    assert '-p 127.0.0.1:' in run and '--memory 1500m' in run and '--cap-drop ALL' in run and '@sha256:' in run
    assert firecrawl.start() == url and firecrawl.stop() and firecrawl.saved_url() == ''


def test_forwarding_page_is_followed_on_the_same_site_only():
    page_url = 'https://www.acme.de/'
    assert contacts.forwards_to('<META HTTP-EQUIV="refresh" content="1; URL=home.html">', page_url) == 'https://www.acme.de/home.html'
    assert contacts.forwards_to('<meta http-equiv=refresh content="0;url=https://evil.example/">', page_url) == ''
    assert contacts.forwards_to('<p>refresh</p>', page_url) == ''


def test_placeholders_are_dropped_and_the_branch_is_preferred():
    for fake in ('filler@godaddy.com', 'example@gmail.com', 'maxi.musterfrau@gmail.com', 'deine-daten@acme.de'):
        assert contacts.find_emails(fake) == []
    html = 'info@acme.de marketing@acme.de leeds@acme.de'
    assert contacts.page_emails(html, 'https://acme.de/shops/leeds-road')[0] == 'leeds@acme.de'
    assert contacts.page_emails(html, 'https://acme.de/')[0] == 'info@acme.de'
