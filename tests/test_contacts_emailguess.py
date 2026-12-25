from scrapescout.scrapers import contacts, emailguess


def test_find_links_adds_scheme_and_trims():
    assert contacts.find_links('see linktr.ee/jo, and https://a.io/x).') == \
        ['https://linktr.ee/jo', 'https://a.io/x']


def test_find_emails_filters_junk():
    assert contacts.find_emails('a@example.com real@acme.io pic@2x.png') == ['real@acme.io']


def test_predict_from_site_uses_domain_convention():
    assert emailguess.predict_from_site('Jane Doe', 'acme.io', ['bob.ray@acme.io']) == 'jane.doe@acme.io'
    assert emailguess.predict_from_site('Jane Doe', 'acme.io', ['x@other.io']) is None
    assert emailguess.predict_from_site('Jane', 'acme.io', ['bob.ray@acme.io']) is None


def test_candidates_order():
    c = emailguess.candidate_addresses('Jane Doe', 'acme.io')
    assert c[0] == 'jane.doe@acme.io' and c[-1] == 'info@acme.io' and len(c) == 7
    assert emailguess.candidate_addresses('Jane', 'acme.io') == []


def test_company_names_from_headline():
    names = emailguess.company_names({'headline': 'Founder at Acme Labs.', 'company': ''})
    assert 'Acme Labs' in names


def _check(status):
    return lambda e: {'status': status, 'reason': '', 'checked_at': ''}


def test_score_email_pattern_bonus_and_cap(monkeypatch):
    monkeypatch.setattr(emailguess, 'verify_smtp', _check('valid'))
    assert emailguess.score_email('a@b.io', 'pattern', 3)['score'] == 65
    assert emailguess.score_email('a@b.io', 'bio')['score'] == 100
    monkeypatch.setattr(emailguess, 'verify_smtp', _check('catch_all'))
    s = emailguess.score_email('a@b.io', 'website')
    assert s['score'] == 50 and s['verified'] is False
    monkeypatch.setattr(emailguess, 'verify_smtp', _check('invalid'))
    assert emailguess.score_email('a@b.io', 'bio')['score'] == 0


def test_junk_domains_are_matched_whole():
    assert contacts.is_valid_email('jo@contest.com') and contacts.is_valid_email('jo@greatest.com')
    assert not contacts.is_valid_email('jo@test.com') and not contacts.is_valid_email('x@o1.ingest.sentry.io')


def test_names_are_cleaned_before_guessing():
    for name, expected in {'Dr. Jane Smith, PhD': ('jane', 'smith'), 'Jane Doe | Yoga Coach': ('jane', 'doe'),
                           'José Núñez ✨': ('jose', 'nunez'), 'Søren Łuk': ('soren', 'luk'), 'Cher': None}.items():
        assert emailguess.split_name(name) == expected


def test_shared_inbox_does_not_reveal_a_naming_pattern():
    assert emailguess.predict_from_site('Jane Doe', 'acme.io', ['info@acme.io']) is None
    assert emailguess.predict_from_site('Jane Doe', 'acme.io', ['info@acme.io', 'bob.ray@acme.io']) == 'jane.doe@acme.io'


def test_blocked_port_is_noticed_instead_of_waited_for(monkeypatch):
    from types import SimpleNamespace as NS
    dialled = []

    class Smtp:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def connect(self, host, port):
            dialled.append(host)
            raise TimeoutError('timed out')
    monkeypatch.setattr(emailguess.smtplib, 'SMTP', Smtp)
    monkeypatch.setattr(emailguess.dns.resolver, 'resolve', lambda d, t: [NS(preference=1, exchange='mx.' + d)])
    reasons = [emailguess.verify_smtp(f'a@{d}.example')['reason'] for d in 'wxyz']
    assert len(dialled) == 2 and 'port 25' in reasons[-1]
