import pytest
from scrapescout.scrapers.utils import extract_email, extract_phone, parse_abbreviated_number


def test_email():
    assert extract_email('mail me: jo.doe+x@sub.example.co.uk!') == 'jo.doe+x@sub.example.co.uk'
    assert extract_email('') == '' and extract_email('no email') == ''


@pytest.mark.parametrize('text,want', [
    ('call +1 (415) 555-2671 now', '+14155552671'),
    ('555-123-4567', '5551234567'),
    ('too short 12345', ''),
])
def test_phone(text, want):
    assert extract_phone(text) == want


@pytest.mark.parametrize('s,want', [('11M', 11_000_000), ('7.5k', 7500), ('1,204', 1204),
                                    ('2B', 2_000_000_000), ('x', 0), ('', 0)])
def test_abbrev(s, want):
    assert parse_abbreviated_number(s) == want
