from app.scrapers import twitch


def test_format_profile_pulls_links_roles_and_email():
    data = {'login': 'neo', 'displayName': 'Neo', 'description': 'biz: neo@mx.io',
            'followers': {'totalCount': 42}, 'roles': {'isPartner': True, 'isAffiliate': False},
            'channel': {'socialMedias': [{'url': 'https://x.com/neo'}, {'url': ''}]}}
    p = twitch._format_profile(data, 'neo')
    assert p['email'] == 'neo@mx.io' and p['follower_count'] == 42 and p['is_partner']
    assert p['links'] == ['https://x.com/neo'] and p['website'] == 'https://x.com/neo'


def test_format_profile_tolerates_nulls():
    p = twitch._format_profile({'login': 'a', 'followers': None, 'roles': None, 'channel': None}, 'a')
    assert p['follower_count'] == 0 and p['links'] == [] and p['website'] == ''
