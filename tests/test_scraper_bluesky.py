import pytest
import requests

from scrapescout.prospect import engines
from scrapescout.prospect.query import parse_query
from scrapescout.scrapers import bluesky


def actor(handle, bio='', **kw):
    return {'handle': handle, 'displayName': 'Jane', 'description': bio, **kw}


def test_lead_from_a_profile():
    lead = bluesky.to_lead(actor('jane.bsky.social', 'Illustrator. jane@janedoe.art | linktr.ee/jane, www.janedoe.art.',
                                 followersCount=7))
    assert lead['email'] == 'jane@janedoe.art' and lead['follower_count'] == 7
    assert lead['links'] == ['https://linktr.ee/jane', 'https://www.janedoe.art']
    assert lead['website'] == 'https://www.janedoe.art'


def test_mentions_and_emails_are_not_links():
    assert bluesky.bio_links('Editor of @news.example.com, mail me@site.com') == []


@pytest.mark.parametrize('handle,site', [
    ('janedoe.art', 'https://janedoe.art'), ('jane.bsky.social', ''), ('jane.mastodon.social.ap.brid.gy', '')])
def test_a_handle_that_is_a_domain_is_the_website(handle, site):
    assert bluesky.to_lead(actor(handle))['website'] == site


def test_own_domain_beats_a_link_in_the_bio():
    assert bluesky.to_lead(actor('paper.com', 'App: https://paper.onelink.me/x'))['website'] == 'https://paper.com'
    assert bluesky.to_lead(actor('jane.paper.com', 'https://jane.art'))['website'] == 'https://jane.art'


def test_search_keeps_people_who_mention_every_word(monkeypatch):
    pages = [{'actors': [actor('a.bsky.social', 'Freelance illustrator'), actor('b.bsky.social', 'Loves illustrators'),
                         actor('c.bsky.social', 'freelance ILLUSTRATORS', labels=[{'val': '!no-unauthenticated'}])],
              'cursor': 'next'},
             {'actors': [actor('d.bsky.social', 'Illustrator, freelance'), actor('a.bsky.social', 'Freelance illustrator')]}]
    monkeypatch.setattr(bluesky, '_get', lambda method, **kw: pages[1 if kw.get('cursor') else 0])
    assert bluesky.search_people('freelance illustrators', 10) == ['a.bsky.social', 'd.bsky.social']


def test_members_only_and_missing_profiles_are_not_read(monkeypatch):
    monkeypatch.setattr(bluesky, '_get', lambda *a, **kw: actor('a.b', labels=[{'val': '!no-unauthenticated'}]))
    assert bluesky.scrape_profile('a.b') is None
    monkeypatch.setattr(bluesky, '_get', lambda *a, **kw: None)
    assert bluesky.scrape_profile('a.b') is None


def test_a_failed_search_is_reported(monkeypatch):
    def down(*a, **kw):
        raise requests.exceptions.ConnectionError('x')
    monkeypatch.setattr(bluesky, '_get', down)
    with pytest.raises(engines.SearchBlocked, match='Bluesky could not be searched'):
        engines.native('bluesky')(parse_query('illustrators on bluesky'), 5)
