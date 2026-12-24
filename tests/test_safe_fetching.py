"""Scraped links stay on the public internet, proxies never fail open, and failures are explained."""
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from scrapescout import netguard
from scrapescout.cli import flows
from scrapescout.scrapers import fetch as F
from scrapescout.scrapers import instagram, twitch
from scrapescout.scrapers.enrichment import LeadEnricher
from scrapescout.scrapers.stealth import ProxyUnavailable

GOOD = '<html>' + 'x' * 500 + '</html>'


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    F._disabled.clear()
    for prefix in ('SCRAPESCOUT_', 'OPENSCRAPPER_', 'SCOUT_'):
        for name in ('ENGINE', 'PROXY', 'PROXY_FILE', 'FREE_PROXY'):
            monkeypatch.delenv(prefix + name, raising=False)


@pytest.mark.parametrize('url', [
    'http://127.0.0.1:9200/', 'http://2130706433/', 'http://192.168.1.1', 'http://10.0.0.5', 'http://[::1]/',
    'http://[::ffff:127.0.0.1]/', 'http://169.254.169.254/latest/meta-data', 'http://100.64.0.1',
    'http://0.0.0.0', 'http://localhost', 'file:///etc/passwd', 'http://', 'http://1.1.1.1:99999/'])
def test_private_addresses_are_refused(url):
    with pytest.raises(netguard.PrivateAddress):
        netguard.require_public(url)


def test_public_addresses_pass_unless_any_answer_is_private(monkeypatch):
    netguard.require_public('http://1.1.1.1/')
    answers = [(2, 1, 6, '', ('1.1.1.1', 443)), (2, 1, 6, '', ('10.0.0.1', 443))]
    monkeypatch.setattr(socket, 'getaddrinfo', lambda *a, **k: answers)
    with pytest.raises(netguard.PrivateAddress):
        netguard.require_public('https://mixed.example')


@pytest.fixture
def server():
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            if self.path == '/redirect':
                self.send_response(302)
                self.send_header('Location', '/secret')
                self.end_headers()
                return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(GOOD.encode())

        def log_message(self, *a):
            pass
    httpd = HTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{httpd.server_port}', hits
    httpd.shutdown()
    httpd.server_close()


def test_link_in_a_bio_never_reaches_this_computer(server):
    base, hits = server
    out = LeadEnricher().enrich_lead({'username': 'a', 'bio': f'see {base}/x', 'website': base})
    assert hits == [] and out['username'] == 'a'
    assert F.fetch(base, mode='legacy').ok and hits == ['/']  # a URL the user typed is still allowed


def test_redirects_are_checked_too(server, monkeypatch):
    base, hits = server

    def only_first(url):
        if '/secret' in url:
            raise netguard.PrivateAddress('private')
    monkeypatch.setattr(F, 'require_public', only_first)
    assert F.fetch(base + '/redirect', mode='legacy', public_only=True) is None
    assert hits == ['/redirect']


def test_public_only_never_opens_a_browser(monkeypatch):
    calls = []

    def runner(name):
        def run(url, timeout, headers, public_only=False):
            calls.append((name, public_only))
            return 403, ''
        return run
    for name in F._RUNNERS:
        monkeypatch.setitem(F._RUNNERS, name, runner(name))
    monkeypatch.setattr(F, 'require_public', lambda url: None)
    F.fetch('https://a.io', public_only=True)
    F.fetch('https://a.io', public_only=True, mode='stealth')
    assert {n for n, _ in calls} <= {'http', 'legacy'} and all(p for _, p in calls)


@pytest.mark.parametrize('status', [401, 429])
def test_login_and_slow_down_are_not_answered_with_a_browser(monkeypatch, status):
    calls = []
    for name in F._RUNNERS:
        monkeypatch.setitem(F._RUNNERS, name, lambda u, t, h, n=name: calls.append(n) or (status, ''))
    r = F.fetch('https://a.io')
    assert r.status == status and r.blocked and set(calls) == {'http'}


def test_missing_proxy_stops_every_route(monkeypatch, tmp_path):
    monkeypatch.setenv('SCRAPESCOUT_PROXY_FILE', str(tmp_path / 'gone.txt'))
    monkeypatch.setattr(twitch.requests, 'post', lambda *a, **k: pytest.fail('went out directly'))
    for call in (lambda: F.fetch('http://127.0.0.1:1/', mode='legacy'), lambda: twitch.scrape_profile('a'),
                 lambda: instagram.scrape_profile_no_login('a')):
        with pytest.raises(ProxyUnavailable):
            call()


def test_failed_proxy_is_not_retried_directly(monkeypatch):
    monkeypatch.setenv('SCRAPESCOUT_PROXY', 'http://p:1')
    used = []

    def post(*a, proxies=None, **k):
        used.append(proxies)
        raise twitch.requests.exceptions.ProxyError('dead')
    monkeypatch.setattr(twitch.requests, 'post', post)
    assert twitch.scrape_profile('a') is None
    assert used == [{'http': 'http://p:1', 'https': 'http://p:1'}]


def test_screen_says_why_a_profile_failed(monkeypatch):
    replies = {'login': (200, '<title>login</title> password' + 'x' * 400), 'busy': (503, ''), 'gone': (404, '')}
    count = []

    def fake(url, **kw):
        count.append(url)
        status, text = replies[url.rstrip('/').split('/')[-1]]
        return F.FetchResult(url=url, status=status, text=text, engine='http')
    monkeypatch.setattr(instagram, 'fetch', fake)
    monkeypatch.setattr(flows, 'random_delay', lambda *a: None)
    monkeypatch.setattr(flows.console, '_width', 200, raising=False)
    with flows.console.capture() as out:
        flows._standard_scrape_loop(instagram.scrape_profile_no_login, ['login', 'busy', 'gone'])
    text = out.get()
    assert 'asked for a login' in text and 'HTTP 503' in text and 'gone — not found' in text
    assert len(count) == 3  # fetch() retries on its own; the scraper does not multiply that


def test_batch_stops_but_keeps_leads_when_rate_limited(monkeypatch):
    monkeypatch.setattr(flows, 'random_delay', lambda *a: None)

    def scrape(name):
        if name == 'b':
            raise RuntimeError('Rate limited (429)')
        return {'username': name}
    assert flows._standard_scrape_loop(scrape, ['a', 'b', 'c']) == [{'username': 'a'}]
