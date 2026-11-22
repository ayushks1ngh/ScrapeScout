import requests
from app.scrapers import stealth


def test_proxy_priority_and_scheme(monkeypatch, tmp_path):
    for k in ('OPENSCRAPPER_PROXY', 'OPENSCRAPPER_PROXY_FILE', 'OPENSCRAPPER_FREE_PROXY',
              'SCOUT_PROXY', 'SCOUT_PROXY_FILE', 'SCOUT_FREE_PROXY'):
        monkeypatch.delenv(k, raising=False)
    assert stealth.get_proxy() is None and stealth.proxy_status() == 'none'

    f = tmp_path / 'p.txt'
    f.write_text('# c\n\n1.2.3.4:80\n')
    monkeypatch.setenv('OPENSCRAPPER_PROXY_FILE', str(f))
    assert stealth.get_httpx_proxy() == 'http://1.2.3.4:80' and stealth.proxy_status() == 'file'

    monkeypatch.setenv('OPENSCRAPPER_PROXY', 'https://u:p@h:1')
    assert stealth.get_requests_proxies() == {'http': 'https://u:p@h:1', 'https': 'https://u:p@h:1'}
    assert stealth.proxy_status() == 'custom'


def test_retry_request_retries_then_gives_up(monkeypatch):
    monkeypatch.setattr(stealth.time, 'sleep', lambda s: None)
    calls = []

    @stealth.retry_request(max_retries=3, delay=0)
    def flaky():
        calls.append(1)
        raise requests.exceptions.Timeout()

    assert flaky() is None and len(calls) == 3


def test_retry_request_returns_on_success(monkeypatch):
    monkeypatch.setattr(stealth.time, 'sleep', lambda s: None)
    state = {'n': 0}

    @stealth.retry_request(max_retries=3, delay=0)
    def sometimes():
        state['n'] += 1
        if state['n'] < 2:
            raise requests.exceptions.ConnectionError()
        return 'ok'

    assert sometimes() == 'ok'
