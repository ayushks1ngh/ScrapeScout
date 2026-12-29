import pytest

from scrapescout.prospect.query import DEFAULT_PLATFORMS, parse_query


def test_full_sentence():
    p = parse_query('Find yoga studio owners in Austin with 5k+ followers on instagram')
    assert p.terms == 'yoga studio owners'
    assert p.location == 'Austin'
    assert p.platforms == ['instagram']
    assert p.min_followers == 5000 and p.max_followers is None


def test_default_platforms_and_no_location():
    p = parse_query('fitness coaches')
    assert p.terms == 'fitness coaches'
    assert p.platforms == DEFAULT_PLATFORMS
    assert p.location == '' and p.min_followers is None


def test_multiple_platforms_and_aliases():
    assert parse_query('chefs on ig and tiktok').platforms == ['instagram', 'tiktok']


@pytest.mark.parametrize('text,lo,hi', [
    ('barbers with 10k followers', 10000, None),
    ('barbers over 2.5k followers', 2500, None),
    ('barbers under 50k followers', None, 50000),
    ('barbers between 5k and 50k followers', 5000, 50000),
    ('barbers 5k-50k followers', 5000, 50000),
    ('barbers at least 1,200 followers', 1200, None),
    ('creators with 1m+ subscribers', 1_000_000, None),
])
def test_follower_ranges(text, lo, hi):
    p = parse_query(text)
    assert (p.min_followers, p.max_followers) == (lo, hi)
    assert p.terms == 'barbers' or p.terms == 'creators'


def test_multiword_location():
    p = parse_query('dentists in San Francisco with over 3k followers')
    assert p.location == 'San Francisco' and p.terms == 'dentists' and p.min_followers == 3000


def test_location_with_country_and_search_text():
    p = parse_query('photographers based in Berlin, Germany')
    assert p.location.startswith('Berlin')
    assert 'photographers' in p.search_text() and 'Berlin' in p.search_text()


def test_empty():
    p = parse_query('')
    assert p.terms == '' and p.platforms == DEFAULT_PLATFORMS


@pytest.mark.parametrize('text,lo,hi', [
    ('barbers with fewer than 10k followers', None, 10000),
    ('barbers with no more than 2,000 followers', None, 2000),
    ('barbers with 10k followers or less', None, 10000),
    ('barbers with not less than 10k followers', 10000, None),
    ('barbers with more than 5k but less than 50k followers', 5000, 50000),
    ('barbers with more than 500 but less than 5000 followers', 500, 5000),
    ('barbers with 5k or more followers', 5000, None),
    ('barbers with at least 5 thousand followers', 5000, None),
    ('barbers with around 10k followers', 5000, 20000),
    ('barbers with 5-50k followers', 5000, 50000),
    ('barbers from 5k to 20k followers', 5000, 20000),
    ('barbers with 5k+', 5000, None),
    ('barbers 10k-50k', 10000, 50000),
    ('barbers over 5k', 5000, None),
])
def test_more_ways_to_say_a_follower_range(text, lo, hi):
    p = parse_query(text)
    assert (p.min_followers, p.max_followers, p.terms, p.notes) == (lo, hi, 'barbers', [])


@pytest.mark.parametrize('text,terms', [
    ('photographers under 30', 'photographers'),
    ('mums between 25 and 40 years old', 'mums'),
    ('agencies with over 50 employees', 'agencies'),
    ('founders with $1m+ revenue', 'founders'),
])
def test_other_numbers_are_not_followers_and_the_user_is_told(text, terms):
    p = parse_query(text)
    assert (p.min_followers, p.max_followers, p.terms) == (None, None, terms)
    assert len(p.notes) == 1


def test_age_next_to_a_follower_range():
    p = parse_query('founders over 10k followers and under 30')
    assert (p.min_followers, p.max_followers, p.terms) == (10000, None, 'founders') and 'under 30' in p.notes[0]


@pytest.mark.parametrize('text', ['10k race coaches', 'forbes 30 under 30 founders', '500 startups founders'])
def test_numbers_that_are_part_of_the_topic_stay(text):
    p = parse_query(text)
    assert p.terms == text and p.min_followers is None and p.max_followers is None


@pytest.mark.parametrize('text,terms,location', [
    ('women in tech in Berlin', 'women tech', 'Berlin'),
    ('experts in marketing', 'experts marketing', ''),
    ('people who invest in real estate in Miami', 'invest real estate', 'Miami'),
    ('coaches from London', 'coaches', 'London'),
    ('London based coaches', 'coaches', 'London'),
    ('Find London-based coaches', 'coaches', 'London'),
    ('plant-based chefs in Lisbon', 'plant-based chefs', 'Lisbon'),
    ('yoga coaches, Austin TX', 'yoga coaches', 'Austin TX'),
    ('bakers in San Francisco, CA with 3k followers', 'bakers', 'San Francisco, CA'),
    ('in Austin yoga teachers', 'yoga teachers', 'Austin'),
    ('yoga teachers in austin', 'yoga teachers', 'austin'),
    ('chefs in Rio de Janeiro', 'chefs', 'Rio de Janeiro'),
    ('chefs in New York City or Boston', 'chefs', 'New York City or Boston'),
    ('cafés in Köln', 'cafés', 'Köln'),
    ('योग शिक्षक in दिल्ली', 'योग शिक्षक', 'दिल्ली'),
])
def test_places_and_topics(text, terms, location):
    p = parse_query(text)
    assert (p.terms, p.location) == (terms, location)


def test_near_me_is_not_a_place():
    p = parse_query('agency owners near me')
    assert p.location == '' and p.terms == 'agency owners' and 'near me' in p.notes[0]


@pytest.mark.parametrize('text,platforms,terms', [
    ('founders not on linkedin', DEFAULT_PLATFORMS, 'founders'),
    ('founders except tiktok or youtube', ['instagram'], 'founders'),
    ('chefs on instagram, not tiktok', ['instagram'], 'chefs'),
    ('linkedin ghostwriters', ['linkedin'], 'linkedin ghostwriters'),
    ('linkedin ghostwriters on instagram', ['instagram'], 'linkedin ghostwriters'),
    ('chefs with 5k+ instagram followers', ['instagram'], 'chefs'),
    ('nurses on twitter', ['twitter'], 'nurses'),
    ('nurses on x with 5k+ followers', ['twitter'], 'nurses'),
    ('nurses on x-ray teams', DEFAULT_PLATFORMS, 'nurses x-ray teams'),
    ('illustrators on bluesky', ['bluesky'], 'illustrators'),
    ('nurses on reddit', DEFAULT_PLATFORMS, 'nurses'),
])
def test_platforms_left_out_or_part_of_the_topic(text, platforms, terms):
    p = parse_query(text)
    assert (p.platforms, p.terms) == (platforms, terms)


def test_absurd_input_does_not_crash():
    assert parse_query('chefs over ' + '9' * 5000).min_followers is None
    parse_query('1,' * 500)
