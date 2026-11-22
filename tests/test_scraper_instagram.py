from app.scrapers import instagram as ig

PAGE = ('<script>{"username":"jane","full_name":"Jane D","biography":"mail jane@x.io \\u2728",'
        '"follower_count":1200,"following_count":10,"media_count":7,"is_verified":true,'
        '"is_private":false,"external_url":"https:\\/\\/jane.io"}</script>')


def test_parses_json_fields():
    p = ig._extract_profile_from_html(PAGE, 'jane')
    assert (p['full_name'], p['follower_count'], p['following_count'], p['post_count']) == ('Jane D', 1200, 10, 7)
    assert p['email'] == 'jane@x.io' and p['website'] == 'https://jane.io'
    assert p['is_verified'] is True and p['is_private'] is False


def test_meta_line_fills_counts():
    html = '<meta content="1.5K Followers, 20 Following, 3 Posts - see photos">'
    p = ig._extract_profile_from_html(html, 'jane')
    assert (p['follower_count'], p['following_count'], p['post_count']) == (1500, 20, 3)


def test_zero_followers_is_rejected():
    assert ig._extract_profile_from_html('{"follower_count":0}', 'jane') is None


def test_not_found_and_login_wall():
    assert ig._is_page_not_found('<h1>Page Not Found</h1>')
    assert ig._is_login_wall('https://x/accounts/login/', '')
