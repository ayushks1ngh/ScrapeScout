import pytest

from scrapescout.quality.identity import POSSIBLE, _names, domain_of, match, norm_name, norm_phone, same_person


def L(**kw):
    return kw


def test_normalizers():
    assert norm_name('  José  García ') == 'josegarcia'
    assert norm_phone('+1 (555) 123-4567') == '5551234567'
    assert norm_phone('12345') == ''
    assert domain_of('https://www.janedoe.com/about') == 'janedoe.com'
    assert domain_of('https://instagram.com/jane') == ''   # socials say nothing about identity
    assert domain_of('') == ''


def test_shared_email_merges():
    a = L(platform='instagram', username='jane', email='jane@acme.io')
    b = L(platform='youtube', username='janedoe_yt', email='JANE@acme.io')
    p, why = match(a, b)
    assert p >= 0.8 and any('email' in w for w in why)


def test_generic_email_alone_is_not_enough():
    a = L(email='info@acme.io', platform='instagram', username='acmestudio')
    b = L(email='info@acme.io', platform='tiktok', username='someoneelse')
    assert not same_person(a, b)


def test_shared_phone_merges():
    assert same_person(L(phone='+1 555-123-4567'), L(phone='(555) 123 4567'))


def test_profile_link_between_leads_merges():
    a = L(platform='instagram', username='janedoe', links=['https://www.youtube.com/@JaneDoeStudio'])
    b = L(platform='youtube', username='JaneDoeStudio')
    p, why = match(a, b)
    assert p >= 0.9 and 'links' in why[0]


def test_same_username_and_name_merge_but_neither_alone():
    a = L(platform='instagram', username='janebakes', full_name='Jane Doe')
    b = L(platform='tiktok', username='jane.bakes', full_name='Jane Doe')
    assert same_person(a, b)
    assert not same_person(L(username='janedoe', full_name='X Y'), L(username='janedoe', full_name='P Q'))
    assert not same_person(L(username='a1', full_name='Jane Doe'), L(username='b2', full_name='Jane Doe'))


def test_same_website_plus_username_merge_website_alone_does_not():
    a = L(website='https://janedoe.com', username='janedoe')
    assert same_person(a, L(website='http://www.janedoe.com/x', username='janedoe'))
    assert not same_person(L(website='https://janedoe.com'), L(website='https://janedoe.com/'))


def test_strangers_with_short_common_usernames_do_not_merge():
    assert not same_person(L(username='john', full_name='John'), L(username='john', full_name='John'))


def test_empty_leads():
    assert match({}, {}) == (0.0, [])


@pytest.mark.parametrize('a,b', [
    (L(website='https://linktr.ee/jane'), L(website='https://linktr.ee/jane')),
    (L(website='https://gmail.com'), L(website='https://gmail.com')),
])
def test_aggregator_domains_ignored(a, b):
    assert match(a, b)[0] == 0.0


# ---- strangers, coworkers and brands stay apart ----------------------------

def test_a_username_that_is_just_the_name_is_not_extra_proof():
    a = L(platform='instagram', username='johnsmith', full_name='John Smith')
    b = L(platform='tiktok', username='johnsmith', full_name='John Smith')
    assert POSSIBLE <= match(a, b)[0] < 0.8
    bio = 'Wedding photographer covering Leeds and Yorkshire'
    assert same_person({**a, 'bio': bio}, {**b, 'bio': bio + ', bookings open'})
    assert same_person({**a, 'website': 'https://jsmith.photo'}, {**b, 'links': [{'url': 'https://jsmith.photo/shop'}]})


@pytest.mark.parametrize('platform', ['instagram', 'tiktok'])
def test_coworkers_sharing_phone_site_and_inbox_do_not_merge(platform):
    office = dict(phone='+1 555-123-4567', website='https://acme.io', email='info@acme.io')
    a = L(platform='instagram', username='amy_wu', full_name='Amy Wu', **office)
    b = L(platform=platform, username='rajpatel', full_name='Raj Patel', **office)
    assert match(a, b)[0] < POSSIBLE


def test_one_company_address_put_on_two_leads_by_enrichment_does_not_merge_them():
    a = L(platform='instagram', username='amy_wu', full_name='Amy Wu', email='amy@acme.io', email_source='website')
    b = L(platform='tiktok', username='rajpatel', full_name='Raj Patel', email='amy@acme.io', email_source='website')
    assert not same_person(a, b)


def test_linking_to_a_brand_or_an_idol_is_not_being_them():
    brand = L(platform='instagram', username='gymshark', full_name='Gymshark')
    fan_target = L(platform='instagram', username='lunapark', full_name='Luna Park')
    assert not same_person(L(platform='tiktok', username='janelifts', full_name='Jane Doe',
                             links=['https://instagram.com/gymshark']), brand)
    assert not same_person(L(platform='tiktok', username='lunaparkfans', full_name='Luna Updates',
                             links=['https://instagram.com/lunapark']), fan_target)


def test_linktree_handles_count_as_links():
    page = L(platform='linktree', username='janedoe', full_name='Jane Doe', socials={'instagram': 'jane.doe'})
    assert same_person(page, L(platform='instagram', username='jane.doe', full_name='Jane Doe'))
    # a dot makes it another account
    assert not any('links' in w for w in match(page, L(platform='instagram', username='janedoe'))[1])


def test_two_accounts_on_one_platform_need_real_proof():
    a = L(platform='instagram', username='janebakes', full_name='Jane Doe')
    b = L(platform='instagram', username='jane.bakes', full_name='Jane Doe')
    assert not same_person(a, b)
    assert same_person({**a, 'email': 'jane@doe.io'}, {**b, 'email': 'jane@doe.io'})
    assert same_person(a, dict(a))


@pytest.mark.parametrize('one,two,expected', [
    ('Jane Doe', 'Jane D', 'agree'), ('Mike Ross', 'M Ross', 'agree'), ('Jane Doe | Coach', 'jane doe', 'agree'),
    ('Lily Fox', 'Lily Foster', 'differ'), ('Amy Wu', 'Raj Patel', 'differ'), ('', 'Jane', 'unknown'),
    ('J D', 'John Doe', 'unknown'), ('प्रिया शर्मा', 'प्रिया शर्मा', 'agree'), ('प्रिया शर्मा', 'राज पटेल', 'differ'),
])
def test_name_comparison(one, two, expected):
    assert _names(L(full_name=one), L(full_name=two)) == _names(L(full_name=two), L(full_name=one)) == expected


def test_link_in_bio_page_owns_the_only_account_it_lists_on_a_platform():
    insta = L(platform='instagram', username='doughlab', full_name='The Dough Lab')
    page = L(platform='linktree', username='jd', full_name='Jane', links=[{'url': 'https://instagram.com/doughlab'}])
    assert same_person(page, insta)
    page['links'].append({'url': 'https://instagram.com/someoneelse'})
    assert not same_person(page, insta)
