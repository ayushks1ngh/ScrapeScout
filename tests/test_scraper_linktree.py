import json
from scrapescout.scrapers import linktree as lt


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


def test_links_stored_next_to_the_account():
    data = {'props': {'pageProps': {'account': {'pageTitle': 'Jo', 'description': None, 'socialLinks': []},
            'links': [{'title': 'Shop', 'url': 'https://jo.dev'}, {'title': 'No url', 'url': None}],
            'socialLinks': [{'type': 'INSTAGRAM', 'url': 'https://instagram.com/jo'},
                            {'type': 'EMAIL_ADDRESS', 'url': 'mailto:jo@x.io'}]}}}
    p = lt._parse_linktree(f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script>', 'jo')
    assert [l['title'] for l in p['links']] == ['Shop', 'Instagram', 'Email Address']
    assert (p['bio'], p['email'], p['website'], p['socials']) == ('', 'jo@x.io', 'https://jo.dev', {'instagram': 'jo'})


def test_stan_text_keeps_quotes_and_accents():
    p = lt._parse_stan('"name":"Jo \\"Café\\" \\u00c9" "description":"é ok" ', 'jo')
    assert p['full_name'] == 'Jo "Café" É' and p['bio'] == 'é ok'


def test_a_site_whose_name_contains_a_platform_name_is_a_website():
    assert lt._extract_website([{'url': 'https://x.com/a'}, {'url': 'https://netflix.com/a'}]) == 'https://netflix.com/a'
