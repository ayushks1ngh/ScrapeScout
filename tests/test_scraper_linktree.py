import json
from app.scrapers import linktree as lt


def test_linktree_next_data():
    data = {'props': {'pageProps': {'account': {'pageTitle': 'Jo', 'description': 'hi',
            'links': [{'title': 'IG', 'url': 'https://instagram.com/jo'},
                      {'title': 'Mail', 'url': 'mailto:jo@x.io?subject=a'},
                      {'title': 'Site', 'url': 'https://jo.dev'}]}}}}
    html = f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script>'
    p = lt._parse_linktree(html, 'jo')
    assert p['email'] == 'jo@x.io' and p['website'] == 'https://jo.dev'
    assert p['socials'] == {'instagram': 'jo'} and p['link_count'] == 3


def test_generic_skips_assets_and_caps_links():
    html = '<title> T </title>' + ''.join(f'<a href="https://s{i}.io">' for i in range(30)) \
        + '<a href="https://cdn/x.css">'
    p = lt._parse_generic(html, 'a', 'linkr')
    assert len(p['links']) == 20 and p['link_count'] == 30 and p['full_name'] == 'T'
    assert p['profile_url'] == 'https://linkr.bio/a'


def test_stan_requires_something():
    assert lt._parse_stan('<html></html>', 'a') is None


def test_unknown_platform():
    assert lt._scrape_profile('a', 'nope') is None
