from scrapescout import livecheck
from scrapescout.livecheck import check_platform
from scrapescout.prospect import engines


def test_working_incomplete_and_failed():
    good = {'full_name': 'Python', 'follower_count': 5, 'website': 'https://python.org'}
    assert check_platform('github', lambda a: good).status == 'working'
    c = check_platform('github', lambda a: {**good, 'website': '', 'follower_count': 0})
    assert c.status == 'incomplete' and c.detail == 'missing follower_count, website'
    assert check_platform('github', lambda a: None).status == 'failed'

    def limited(account):
        raise RuntimeError('Rate limited')
    assert check_platform('instagram', limited).detail == 'Rate limited'


def test_search_engines_are_checked_one_by_one(monkeypatch):
    def refuse(q):
        raise engines.SearchBlocked('robot check')
    monkeypatch.setattr(engines, 'configured', lambda: {'brave': lambda q: ['https://a.com'], 'duckduckgo': refuse})
    from scrapescout.prospect import places
    monkeypatch.setattr(places, 'find', lambda plan, limit: [{'website': 'https://a.com'}, {'website': ''}])
    checks = livecheck.check_search()
    assert [(c.name, c.status) for c in checks] == [('search: brave', 'working'), ('search: duckduckgo', 'failed'),
                                                    ('openstreetmap', 'working')]
    assert checks[-1].detail == '2 businesses, 1 with a website'


def test_every_account_has_a_scraper():
    from scrapescout.lead.any_url import _platform_scraper
    assert all(_platform_scraper(p) for p in livecheck.ACCOUNTS)


def test_the_reason_for_a_failure_is_shown(monkeypatch):
    import logging

    def check(platform):
        if platform == 'tiktok':
            logging.getLogger('scrapescout.scrapers.fetch').warning('Could not connect to www.tiktok.com.')
        return livecheck.Check(platform, 'failed' if platform == 'tiktok' else 'working', 'x', 0)
    monkeypatch.setattr(livecheck, 'check_platform', check)
    monkeypatch.setattr(livecheck, 'check_search', lambda: [])
    assert {c.name: c.detail for c in livecheck.run()}['tiktok'] == 'Could not connect to www.tiktok.com.'
