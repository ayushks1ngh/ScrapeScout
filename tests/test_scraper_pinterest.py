import json

from scrapescout.scrapers import pinterest


def blob(data):
    return f'<script id="__PWS_INITIAL_PROPS__" type="application/json">{json.dumps(data)}</script>'


def test_the_accounts_full_record_wins_over_previews_and_strangers():
    html = blob({'boards': [{'owner': {'username': 'other', 'full_name': 'Other', 'follower_count': 900}},
                            {'owner': {'username': 'jane', 'full_name': 'Jane', 'follower_count': 5}}],
                 'user': {'username': 'jane', 'full_name': 'Jane Doe', 'follower_count': 1200, 'about': 'Café jane@x.io',
                          'website_url': 'https://jane.io', 'pin_count': 7}})
    p = pinterest._extract_profile_data(html, 'jane')
    assert (p['full_name'], p['follower_count'], p['pin_count']) == ('Jane Doe', 1200, 7)
    assert (p['bio'], p['email'], p['website']) == ('Café jane@x.io', 'jane@x.io', 'https://jane.io')
    assert pinterest._extract_profile_data(html, 'nobody') is None
