"""Local businesses from OpenStreetMap, with canned answers."""
import pytest

from scrapescout.prospect import discover as D
from scrapescout.prospect import pipeline, places
from scrapescout.prospect.engines import SearchBlocked
from scrapescout.prospect.query import SearchPlan, parse_query

AUSTIN = [{'osm_type': 'node', 'osm_id': 5, 'category': 'place', 'lat': '1', 'lon': '2'},
          {'osm_type': 'relation', 'osm_id': 113314, 'category': 'boundary', 'lat': '30.2', 'lon': '-97.7'}]


def shop(n, **tags):
    return {'type': 'node', 'id': n, 'tags': {k.replace('__', ':'): v for k, v in tags.items()}}


@pytest.fixture
def osm(monkeypatch):
    calls, replies = [], []
    monkeypatch.setattr(places, '_request', lambda name, method, url, timeout, **kw: calls.append((method, kw)) or replies.pop(0))
    return calls, replies


@pytest.mark.parametrize('text,label', [
    ('yoga studio owners in Austin', 'Yoga studio'), ('barbers in Leeds', 'Barber shop'), ('cafés in Köln', 'Café'),
    ('bakeries in Rome', 'Bakery'), ('dog groomers in York', 'Pet groomer'), ('real estate agents in Miami', 'Estate agent'),
    ('dentists in Pune', 'Dentist'), ('law firms in Delhi', 'Lawyer'),
])
def test_kinds_of_business(text, label):
    plan = parse_query(text)
    assert places.applies(plan) and places.kind_of(plan)[1] == label


@pytest.mark.parametrize('text', ['life coaches in Austin', 'yoga studios', 'yoga teachers in Austin on github', 'spanish barista in Rome'])
def test_searches_that_are_not_about_places(text):
    assert not places.applies(parse_query(text))


def test_find_prefers_contactable_and_joins_branches(osm):
    calls, replies = osm
    replies += [AUSTIN, {'elements': [
        shop(1, name='Quiet Yoga', leisure='fitness_centre'), shop(9, name='Yoga Street', highway='residential'),
        shop(2, name='Flow Yoga', sport='yoga', website='flow.example', contact__instagram='@flowyoga', phone='+1 512 555 0100;+1 512 555 0101'),
        shop(3, name='Flow Yoga', shop='yes', website='https://www.flow.example/north'),
        shop(4, sport='yoga')]}]
    leads = places.find(parse_query('yoga studios in Austin'))
    assert [l['full_name'] for l in leads] == ['Flow Yoga', 'Quiet Yoga']
    top = leads[0]
    assert top['website'] == 'https://flow.example' and top['phone'] == '+1 512 555 0100'
    assert top['socials'] == {'instagram': 'https://www.instagram.com/flowyoga/'}
    assert top['profile_url'] == 'https://www.openstreetmap.org/node/2' and 'OpenStreetMap' in top['data_credit']
    assert 'area(3600113314)->.a;' in calls[1][1]['data']['data']


def test_place_is_looked_up_once(osm):
    calls, replies = osm
    replies += [AUSTIN, {'elements': []}, {'elements': []}]
    for kind in ('cafes', 'cafes', 'bakeries'):     # the same search again needs no request at all
        places.find(parse_query(kind + ' in Austin'))
    assert [m for m, _ in calls] == ['GET', 'POST', 'POST']


def test_unknown_place_and_unmapped_border(osm):
    osm[1].append([])
    with pytest.raises(SearchBlocked, match='does not know'):
        places.find(parse_query('cafes in Zzyzxville'))
    osm[1].append(AUSTIN[:1])
    assert places._area('Smallville') == 'around:10000,1.0,2.0'


def test_user_text_never_reaches_the_query_language(osm):
    calls, replies = osm
    replies += [AUSTIN, {'elements': []}]
    places.find(SearchPlan(terms='yoga"];out;', location='Austin"](x)'))
    assert 'out;"' not in calls[1][1]['data']['data'] and '(x)' not in calls[1][1]['data']['data']


def test_map_failure_does_not_stop_the_web_search(monkeypatch):
    def busy(plan, limit):
        raise SearchBlocked('OpenStreetMap is busy')
    monkeypatch.setattr(places, 'find', busy)
    monkeypatch.setattr(D, 'WebSearch', lambda engines=None: lambda q, pages=1: ['https://www.instagram.com/jane/'])
    out = D.discover(parse_query('yoga studios in Austin on instagram'))
    assert out.problems == {'openstreetmap': 'OpenStreetMap is busy'} and len(out['instagram']) == 1


def test_business_is_joined_with_its_own_profile():
    found = D.Found()
    found.businesses = [{'platform': 'openstreetmap', 'username': '', 'full_name': 'Flow Yoga', 'profile_url': 'https://osm/1',
                         'website': 'https://flow.example', 'socials': {'instagram': 'https://instagram.com/flowyoga',
                                                                        'youtube': 'https://youtube.com/@flow'}}]
    asked = []

    def scrape(d):
        asked.append(d.platform)
        return {'platform': d.platform, 'username': d.identifier, 'full_name': 'Flow 🧘', 'follower_count': 7000}

    def run(**limits):
        return pipeline.run(SearchPlan(platforms=['instagram'], **limits), discover_fn=lambda p, per_platform: found,
                            scrape_fn=scrape, enrich_fn=lambda l: {**l, 'email': 'hi@flow.example'})
    lead, = run(min_followers=5000)['leads']
    assert asked == ['instagram']   # only the platform that was asked for
    assert (lead['full_name'], lead['follower_count'], lead['email']) == ('Flow Yoga', 7000, 'hi@flow.example')
    assert lead['platforms'] == ['instagram', 'openstreetmap'] and len(lead['sources']) == 2
    out = run(max_followers=100)
    assert out['leads'] == [] and out['stats']['filtered_out'] == 1


def test_second_map_server_is_asked_when_the_first_is_busy(monkeypatch):
    monkeypatch.setattr(places, 'BUSY_PAUSE', 0)
    asked = []

    def request(name, method, url, timeout, **kw):
        asked.append(url)
        if len(asked) == 1:
            raise SearchBlocked('busy')
        return {'elements': []}
    monkeypatch.setattr(places, '_request', request)
    assert places._map_data('q') == {'elements': []} and asked == list(places.DATA)
    monkeypatch.setattr(places, '_request', lambda *a, **k: {'elements': [], 'remark': 'runtime error: Query timed out'})
    with pytest.raises(SearchBlocked, match='ran out of time'):
        places._map_data('other')


def test_old_map_answer_is_used_when_the_servers_are_busy(monkeypatch):
    import os
    monkeypatch.setattr(places, '_ask_map', lambda q: {'elements': [1]})
    places._map_data('q')
    file, = (places.home() / 'map').iterdir()
    os.utime(file, (0, 0))

    def busy(q):
        raise SearchBlocked('busy')
    monkeypatch.setattr(places, '_ask_map', busy)
    assert places._map_data('q') == {'elements': [1]}
    with pytest.raises(SearchBlocked):
        places._map_data('never asked before')
