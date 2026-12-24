from urllib.parse import quote

import pytest

from scrapescout.prospect import engines
from scrapescout.prospect.discover import SearchBlocked, build_query, discover, parse_results, search
from scrapescout.prospect.query import SearchPlan
from scrapescout.scrapers.fetch import FetchResult


def ddg(*urls):
    links = ''.join(f'<a class="result__a" href="//duckduckgo.com/l/?uddg={quote(u, safe="")}&amp;rut=abc">x</a>'
                    for u in urls)
    return f'<html><body>{links}<a href="/html/?q=next">more</a>' + 'x' * 300 + '</body></html>'


def fake_fetcher(html, calls=None):
    def f(url, **kw):
        if calls is not None:
            calls.append(url)
        return FetchResult(url=url, status=200, text=html, engine='http')
    return f


def test_parse_results_unwraps_and_dedupes():
    html = ddg('https://www.instagram.com/janedoe/', 'https://www.instagram.com/janedoe/',
               'https://example.com/a?b=1')
    assert parse_results(html) == ['https://www.instagram.com/janedoe/', 'https://example.com/a?b=1']


def test_parse_results_ignores_internal_links_and_empty():
    assert parse_results('<a href="/html/?q=x">n</a>') == []
    assert parse_results('') == []


def test_build_query():
    plan = SearchPlan(terms='yoga studio owners', location='Austin')
    assert build_query(plan, 'instagram') == 'site:instagram.com yoga studio owners Austin'
    assert build_query(plan, 'tiktok').startswith('site:tiktok.com/@')


def page(status, text):
    return lambda url, **kw: FetchResult(url=url, status=status, text=text, engine='http')


@pytest.mark.parametrize('fetcher,why', [
    (page(403, ''), 'HTTP 403'),
    (page(202, '<div class="anomaly-modal">'), 'robot check'),
    (page(200, '<p>something new</p>'), 'could not be read'),
    (lambda url, **kw: None, 'could not be reached'),
])
def test_a_failed_search_is_not_an_empty_one(fetcher, why):
    with pytest.raises(SearchBlocked, match=why):
        search('x', pages=3, fetcher=fetcher)
    out = discover(SearchPlan(platforms=['tiktok']), fetcher=fetcher)
    assert out == {'tiktok': []} and why in out.problems['tiktok']


def test_no_results_is_not_a_failure():
    out = discover(SearchPlan(platforms=['tiktok']), fetcher=page(200, '<b>No results.</b>'))
    assert out == {'tiktok': []} and out.problems == {}


def test_a_block_on_a_later_page_keeps_earlier_results():
    pages = iter([page(200, ddg('https://a.com/1')), page(403, '')])
    assert search('x', pages=2, fetcher=lambda url, **kw: next(pages)(url)) == ['https://a.com/1']


def test_search_paginates():
    calls = []
    search('yoga austin', pages=2, fetcher=fake_fetcher(ddg('https://a.com/1'), calls))
    assert len(calls) == 2 and 's=0' in calls[0] and 's=30' in calls[1]
    assert 'yoga+austin' in calls[0]


def test_discover_keeps_only_profiles_of_the_requested_platform():
    html = ddg('https://www.instagram.com/janedoe/', 'https://www.instagram.com/p/Cabc/',
               'https://www.instagram.com/JANEDOE', 'https://www.instagram.com/bob/',
               'https://www.tiktok.com/@jane', 'https://blog.example.com/best-yoga')
    plan = SearchPlan(terms='yoga', platforms=['instagram'])
    out = discover(plan, per_platform=10, fetcher=fake_fetcher(html))
    assert [d.identifier for d in out['instagram']] == ['janedoe', 'bob']


def test_discover_respects_limit_per_platform():
    html = ddg(*[f'https://www.instagram.com/user{i}/' for i in range(10)])
    out = discover(SearchPlan(platforms=['instagram']), per_platform=3, fetcher=fake_fetcher(html))
    assert len(out['instagram']) == 3


# ---- choice of search engine ----------------------------------------------

class Reply:
    def __init__(self, body, status=200):
        self.status_code, self.body = status, body

    def json(self):
        if self.body is None:
            raise ValueError('not json')
        return self.body


@pytest.fixture
def api(monkeypatch):
    calls, replies = [], []
    monkeypatch.delenv('SCRAPESCOUT_BRAVE_KEY', raising=False)
    monkeypatch.delenv('SCRAPESCOUT_SEARXNG_URL', raising=False)
    monkeypatch.setattr(engines, 'get_requests_proxies', lambda: None)
    monkeypatch.setattr(engines.requests, 'get', lambda url, **kw: calls.append((url, kw)) or replies.pop(0))
    return calls, replies


def test_brave_and_searxng_results(api, monkeypatch):
    calls, replies = api
    monkeypatch.setenv('SCRAPESCOUT_BRAVE_KEY', 'k')
    replies.append(Reply({'web': {'results': [{'url': 'https://a.com'}, {'title': 'no url'}]}}))
    assert engines.brave('yoga') == ['https://a.com']
    assert calls[0][1]['headers']['X-Subscription-Token'] == 'k' and calls[0][1]['params']['q'] == 'yoga'
    monkeypatch.setenv('SCRAPESCOUT_SEARXNG_URL', 'http://localhost:8080/')
    replies.append(Reply({'results': [{'url': 'https://b.com'}]}))
    assert engines.searxng('yoga') == ['https://b.com'] and calls[1][0] == 'http://localhost:8080/search'
    assert list(engines.configured()) == ['brave', 'searxng', 'duckduckgo']


@pytest.mark.parametrize('reply,why', [(Reply({}, 401), 'rejected the key'), (Reply({}, 429), 'limit'),
                                       (Reply({}, 500), 'HTTP 500'), (Reply(None), 'not JSON'), (Reply([]), 'not JSON')])
def test_api_failures_are_explained(api, monkeypatch, reply, why):
    monkeypatch.setenv('SCRAPESCOUT_BRAVE_KEY', 'k')
    api[1].append(reply)
    with pytest.raises(SearchBlocked, match=why):
        engines.brave('x')


def test_next_engine_is_tried_and_a_refusal_is_not_repeated():
    asked = []

    def refuses(query, pages=1):
        asked.append(query)
        raise SearchBlocked('robot check')
    web = engines.WebSearch({'one': refuses, 'two': lambda q, pages=1: ['https://a.com/' + q]})
    assert web('x') == ['https://a.com/x'] and web('y') == ['https://a.com/y'] and asked == ['x']
    web = engines.WebSearch({'one': refuses})
    for _ in range(3):
        with pytest.raises(SearchBlocked, match='robot check'):
            web('z')
    assert asked == ['x', 'z']


def test_github_uses_its_own_search(api):
    calls, replies = api
    replies.append(Reply({'items': [{'login': 'jane', 'html_url': 'https://github.com/jane'}]}))
    plan = SearchPlan(terms='python developers', location='Berlin, Germany', platforms=['github'], min_followers=100)
    assert [d.identifier for d in discover(plan, per_platform=5)['github']] == ['jane']
    assert calls[0][1]['params'] == {'per_page': 5, 'q': 'python developer in:bio location:"Berlin" '
                                                        'followers:>=100 type:user'}


def test_github_falls_back_to_web_search_and_reports_both(api, monkeypatch):
    api[1].append(Reply({}, 403))
    monkeypatch.setattr(engines, '_no_browser_fetch', page(202, 'captcha'))
    out = discover(SearchPlan(terms='x', platforms=['github']))
    assert 'GitHub says' in out.problems['github'] and 'robot check' in out.problems['github']


def test_github_loosens_a_search_that_finds_nobody(api):
    calls, replies = api
    replies += [Reply({'items': []}), Reply({'items': [{'html_url': 'https://github.com/jane'}]})]
    assert engines.github(SearchPlan(terms='machine learning engineers', max_followers=50), 5) == ['https://github.com/jane']
    assert [c[1]['params']['q'] for c in calls] == ['machine learning engineer in:bio followers:0..50 type:user',
                                                    'machine learning in:bio followers:0..50 type:user']


def test_twitch_is_asked_for_the_topic_only(monkeypatch):
    from scrapescout.scrapers import twitch
    asked = []
    monkeypatch.setattr(twitch, 'search_channels', lambda text, limit: asked.append(text) or ['gothamchess'])
    assert engines.twitch(SearchPlan(terms='chess channels'), 5) == ['https://www.twitch.tv/gothamchess']
    engines.twitch(SearchPlan(terms='streamers', location='Berlin'), 5)
    assert asked == ['chess', 'streamers Berlin']
