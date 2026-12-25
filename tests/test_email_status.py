"""An email is only called valid when the mail server proves it. DNS and SMTP are faked."""
import smtplib
from types import SimpleNamespace

import dns.resolver
import pytest

from scrapescout.quality.merge import merge
from scrapescout.quality.scoring import score
from scrapescout.scrapers import emailguess
from scrapescout.scrapers.enrichment import LeadEnricher

OK = (250, b'2.1.5 OK')
GONE = (550, b'5.1.1 user unknown')


def serve(monkeypatch, real=OK, probe=GONE, helo=OK, connect_error=None, dns_error=None, mx='mx.acme.io.'):
    class FakeSMTP:
        def __init__(self, timeout):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def connect(self, host, port):
            if connect_error:
                raise connect_error

        def helo(self, name):
            return helo

        def mail(self, sender):
            return OK

        def rcpt(self, address):
            answer = probe if address.startswith('zz-') else real
            if isinstance(answer, Exception):
                raise answer
            return answer

    def resolve(domain, kind):
        if dns_error:
            raise dns_error
        return [SimpleNamespace(preference=10, exchange=mx)]
    monkeypatch.setattr(emailguess.dns.resolver, 'resolve', resolve)
    monkeypatch.setattr(emailguess.smtplib, 'SMTP', FakeSMTP)


@pytest.mark.parametrize('server,status', [
    (dict(), 'valid'),
    (dict(probe=OK), 'catch_all'),
    (dict(real=GONE), 'invalid'),
    (dict(real=(550, b'No such user here')), 'invalid'),
    (dict(real=(550, b'5.7.1 Service unavailable, client host blocked using Spamhaus')), 'unknown'),
    (dict(real=(554, b'Transaction failed')), 'unknown'),
    (dict(real=(450, b'4.2.0 greylisted, try later')), 'unknown'),
    (dict(real=smtplib.SMTPServerDisconnected('bye')), 'unknown'),
    (dict(probe=(451, b'4.7.1 slow down')), 'unknown'),
    (dict(probe=smtplib.SMTPServerDisconnected('bye')), 'unknown'),
    (dict(helo=(554, b'go away')), 'unknown'),
    (dict(connect_error=TimeoutError()), 'unknown'),
    (dict(connect_error=ConnectionRefusedError()), 'unknown'),
    (dict(dns_error=dns.resolver.NXDOMAIN()), 'invalid'),
    (dict(dns_error=dns.resolver.NoAnswer()), 'unknown'),
    (dict(dns_error=dns.resolver.LifetimeTimeout(timeout=1, errors=[])), 'unknown'),
    (dict(mx='.'), 'invalid'),
])
def test_status(monkeypatch, server, status):
    serve(monkeypatch, **server)
    check = emailguess.verify_smtp('jane@acme.io')
    assert check['status'] == status and check['reason'] and check['checked_at']


def enrich(monkeypatch, lead, site_emails=()):
    def no_fetch(self, url):
        return None
    monkeypatch.setattr(LeadEnricher, '_fetch_page', no_fetch)
    monkeypatch.setattr(LeadEnricher, '_find_company_domain', lambda self, lead: None)
    monkeypatch.setattr(LeadEnricher, '_deep_scrape_website', lambda self, url: {
        'email': site_emails[0] if site_emails else None, 'phone': None, 'all_emails': list(site_emails)})
    return LeadEnricher().enrich_lead(lead)


def test_guess_on_a_catch_all_domain_is_never_the_email(monkeypatch):
    serve(monkeypatch, probe=OK)
    out = enrich(monkeypatch, {'full_name': 'Jane Doe', 'website': 'https://acme.io'})
    assert 'email' not in out and 'jane.doe@acme.io' in out['possible_emails']


def test_confirmed_guess_is_used_and_labelled(monkeypatch):
    serve(monkeypatch)
    out = enrich(monkeypatch, {'full_name': 'Jane Doe', 'website': 'https://acme.io'})
    assert out['email'] == 'jane.doe@acme.io'
    assert (out['email_source'], out['email_status']) == ('smtp_guess', 'valid')


def test_published_email_beats_a_shared_inbox_from_the_website(monkeypatch):
    serve(monkeypatch, connect_error=TimeoutError())
    out = enrich(monkeypatch, {'full_name': 'Jane Doe', 'website': 'https://acme.io', 'email': 'jane@home.io'},
                 site_emails=['info@acme.io'])
    assert (out['email'], out['email_source'], out['email_status']) == ('jane@home.io', 'profile', 'unknown')
    assert out['email_verified'] is False


def test_lead_reloaded_from_csv_scores_like_the_original(monkeypatch):
    serve(monkeypatch)
    typed = {'follower_count': 6000, 'is_verified': False, 'email_verified': False, 'email': 'a@acme.io'}
    text = {k: str(v) for k, v in typed.items()}
    assert score(text)[0] == score(typed)[0]
    e = LeadEnricher()
    assert e._calculate_lead_score(text) == e._calculate_lead_score(typed)


def test_score_by_status():
    def pts(**kw):
        return score({'email': 'jane@acme.io', **kw})[0]
    assert pts(email_status='valid') > pts(email_status='unknown') > pts(email_status='catch_all') > 0
    assert pts(email_status='invalid') == 0
    assert pts(email_status='valid', email_source='smtp_guess') < pts(email_status='valid')


def test_merge_never_mixes_one_email_with_another_leads_status():
    a = {'platform': 'x', 'follower_count': 9, 'email': 'a@acme.io'}
    b = {'platform': 'y', 'follower_count': 1, 'email': 'b@acme.io', 'email_status': 'invalid'}
    out = merge([a, b])
    assert out['email'] == 'a@acme.io' and 'email_status' not in out
