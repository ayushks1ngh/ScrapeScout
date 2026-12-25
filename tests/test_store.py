"""Leads kept between runs, and the do-not-contact list."""
import csv
import os
import stat
import time

import pytest

from scrapescout.config import home
from scrapescout.export import write_csv
from scrapescout.lead.detect import Detected
from scrapescout.prospect import pipeline
from scrapescout.prospect.query import SearchPlan
from scrapescout.store import Store, parse_target


@pytest.fixture
def store():
    with Store() as s:
        yield s


def det(name):
    return Detected('instagram', name, f'https://instagram.com/{name}')


def run(store, names, scraped, **kw):
    def scrape(d):
        scraped.append(d.identifier)
        return {'platform': 'instagram', 'username': d.identifier, 'follower_count': 10}
    return pipeline.run(kw.pop('plan', SearchPlan()), discover_fn=lambda p, per_platform: {'instagram': [det(n) for n in names]},
                        scrape_fn=scrape, enrich_fn=lambda l: {**l, 'email': f"{l['username']}@{l['username']}.example"},
                        store=store, workers=1, **kw)


def test_second_run_continues_instead_of_starting_over(store):
    scraped = []
    run(store, ['a', 'b'], scraped)
    out = run(store, ['a', 'b', 'c'], scraped)
    assert scraped == ['a', 'b', 'c'] and out['stats']['reused'] == 2
    assert {l['email'] for l in out['leads']} == {'a@a.example', 'b@b.example', 'c@c.example'}


def test_reused_leads_still_obey_the_follower_range(store):
    run(store, ['a'], [])
    out = run(store, ['a'], [], plan=SearchPlan(min_followers=500))
    assert out['leads'] == [] and out['stats']['filtered_out'] == 1


def test_new_only_skips_exported_leads(store):
    store.mark_exported(run(store, ['a'], [])['leads'])
    out = run(store, ['a', 'b'], [], new_only=True)
    assert [l['username'] for l in out['leads']] == ['b'] and out['stats']['already_exported'] == 1


def test_lead_found_under_another_address_is_recognised(store):
    store.save({'platform': 'youtube', 'username': 'jane'}, 'youtube:uc123')
    store.mark_exported([{'platform': 'youtube', 'username': 'jane'}])
    assert store.was_exported('youtube:uc123') and store.recent('youtube:uc123', 1)


@pytest.mark.parametrize('text,expected', [
    ('Jane@Acme.io', ('email', 'jane@acme.io')), ('@Jane.Doe', ('handle', 'jane.doe')),
    ('https://www.instagram.com/Jane/', ('account', 'instagram:jane')), ('www.acme.io/contact', ('domain', 'acme.io')),
    ('+1 (555) 123-4567', ('phone', '5551234567')), ('123', None), ('hello there', None), ('instagram.com', None),
])
def test_what_an_entry_means(text, expected):
    assert parse_target(text) == expected


@pytest.mark.parametrize('entry', ['jane@acme.io', 'acme.io', '@jane', 'instagram.com/jane', '555-123-4567'])
def test_blocked_leads_are_never_exported(store, tmp_path, entry):
    jane = {'platform': 'instagram', 'username': 'Jane', 'email': 'jane@acme.io', 'phone': '+1 555 123 4567',
            'website': 'https://shop.acme.io', 'full_name': 'Jane'}
    bob = {'platform': 'instagram', 'username': 'bob', 'email': 'bob@notacme.io', 'full_name': 'Bob'}
    store.save(jane)
    store.block(entry)
    assert store.recent('instagram:jane', 1) is None      # what we knew is deleted
    path = write_csv(str(tmp_path / 'o.csv'), [jane, bob])
    assert [r['full_name'] for r in csv.DictReader(open(path, encoding='utf-8'))] == ['Bob']
    assert store.unblock(entry) and store.allowed([jane, bob]) == [jane, bob]


def test_blocked_profile_is_not_even_opened(store):
    store.block('@a')
    scraped = []
    out = run(store, ['a', 'b'], scraped)
    assert scraped == ['b'] and out['stats']['do_not_contact'] == 1
    store.block('b.example')      # known only after enrichment
    assert run(store, ['b'], scraped)['leads'] == []


def test_old_leads_are_deleted_and_the_file_is_private(store):
    store.save({'platform': 'x', 'username': 'a'})
    assert store.purge(1) == 0
    store._db.execute('UPDATE leads SET last_seen=?', (time.time() - 100 * 86400,))
    assert store.purge(90) == 1
    if os.name == 'posix':
        assert stat.S_IMODE((home() / 'leads.db').stat().st_mode) == 0o600


def test_new_only_looks_further_to_fill_the_list(store):
    people = [f'p{i}' for i in range(30)]
    asked = []

    def discover(plan, per_platform):
        asked.append(per_platform)
        return {'instagram': [det(n) for n in people[:per_platform]]}

    def go():
        out = pipeline.run(SearchPlan(), per_platform=3, discover_fn=discover, store=store, new_only=True, workers=1,
                           scrape_fn=lambda d: {'platform': 'instagram', 'username': d.identifier}, enrich_fn=lambda l: l)
        store.mark_exported(out['leads'])
        return sorted(l['username'] for l in out['leads']), out['stats']['already_exported']
    assert go() == (['p0', 'p1', 'p2'], 0)
    assert go() == (['p3', 'p4', 'p5'], 3)
    assert asked == [15, 15]
