import json

from scrapescout.scrapers import instagram as ig

PAGE = ('<script>{"username":"jane","full_name":"Jane D","biography":"mail jane@x.io \\u2728",'
        '"follower_count":1200,"following_count":10,"media_count":7,"is_verified":true,'
        '"is_private":false,"external_url":"https:\\/\\/jane.io"}</script>')


def test_parses_json_fields():
    p = ig._extract_profile_from_html(PAGE, 'jane')
    assert (p['full_name'], p['follower_count'], p['following_count'], p['post_count']) == ('Jane D', 1200, 10, 7)
    assert p['email'] == 'jane@x.io' and p['website'] == 'https://jane.io'
    assert p['is_verified'] is True and p['is_private'] is False


def test_meta_line_fills_counts():
    html = ('<meta property="og:title" content="Jane D (@jane) • Instagram photos and videos">'
            '<meta property="og:description" content="1.5K Followers, 20 Following, 3 Posts - See photos">')
    p = ig._extract_profile_from_html(html, 'jane')
    assert (p['follower_count'], p['following_count'], p['post_count']) == (1500, 20, 3)
    assert p['full_name'] == 'Jane D'


def test_zero_followers_is_rejected():
    assert ig._extract_profile_from_html('{"follower_count":0}', 'jane') is None


def test_not_found_and_login_wall():
    assert ig._is_page_not_found('<h1>Page Not Found</h1>')
    assert ig._is_login_wall('https://x/accounts/login/', '')


def blob(data):
    return f'<script type="application/json">{json.dumps(data)}</script>'


def test_only_the_requested_accounts_data_is_used():
    star = {'username': 'star', 'full_name': 'Big Star', 'follower_count': 9_000_000, 'biography': 'star@x.io'}
    preview = {'username': 'jane', 'follower_count': 1}
    jane = {'username': 'jane', 'full_name': 'Jané', 'follower_count': 1200, 'external_url': None,
            'biography': 'She said "hi" at the Café ✨ mail jane@x.io',
            'bio_links': [{'url': 'linktr.ee/jane'}, {'url': 'https://jane.io', 'title': 'Site'}]}
    html = blob({'suggested': [star, preview], 'user': jane}) + '"url":"https://cdn.example/script.js"'
    p = ig._extract_profile_from_html(html, 'Jane')
    assert (p['full_name'], p['follower_count'], p['email']) == ('Jané', 1200, 'jane@x.io')
    assert p['bio'] == jane['biography'] and p['website'] == 'https://jane.io'
    assert ig._extract_profile_from_html(blob({'suggested': [star]}), 'jane') is None


def test_older_layout_with_nested_counts():
    p = ig._extract_profile_from_html(blob({'user': {'username': 'jane', 'edge_followed_by': {'count': 0},
                                                     'edge_follow': {'count': 4}}}), 'jane')
    assert (p['follower_count'], p['following_count']) == (0, 4)
