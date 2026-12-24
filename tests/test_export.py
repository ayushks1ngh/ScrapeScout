"""Exports and screens must survive real-world data without losing a batch."""
import csv

import pytest

from scrapescout.cli import flows, ui
from scrapescout.export import cell, write_csv
from scrapescout.lead.detect import Detected
from scrapescout.prospect import pipeline
from scrapescout.prospect.query import SearchPlan


def read(path):
    with open(path, encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def test_later_rows_may_add_columns(tmp_path):
    path = write_csv(str(tmp_path / 'o.csv'), [{'username': 'a'}, {'username': 'b', 'phone': '1'}])
    assert read(path) == [{'username': 'a', 'phone': ''}, {'username': 'b', 'phone': '1'}]


@pytest.mark.parametrize('value', ['=HYPERLINK("http://x")', '@SUM(A1)', '+cmd|x', '-1+cmd()', ' =1+1', '\t=1'])
def test_formulas_are_neutralised(value):
    assert cell(value) == "'" + value


@pytest.mark.parametrize('value', ['+1 (555) 123-4567', '-5', 'jane@acme.io', 'a=b', 12, True, ''])
def test_ordinary_values_are_untouched(value):
    assert cell(value) == value


def test_nested_values_are_readable():
    assert cell(['a', 'b']) == 'a, b' and cell([]) == '' and cell(None) == ''
    assert cell([{'url': 'https://a.io'}]) == '[{"url": "https://a.io"}]'


def test_markup_in_a_bio_does_not_end_the_scrape_loop(monkeypatch):
    monkeypatch.setattr(flows, 'random_delay', lambda *a: None)
    people = {'a': {'username': 'a', 'full_name': '[/b] A', 'bio': 'hi [/dim]'}, 'b': {'username': 'b'}}
    assert flows._standard_scrape_loop(people.get, ['a', 'b']) == [people['a'], people['b']]


def test_profile_card_shows_brackets_literally():
    with ui.console.capture() as out:
        ui._profile_card({'username': 'a', 'bio': 'I do [red]things[/b]'})
    assert '[red]things[/b]' in out.get()


def test_enrichment_failure_keeps_the_lead(monkeypatch):
    from scrapescout.scrapers.enrichment import LeadEnricher

    def enrich(self, lead):
        if lead['username'] == 'a':
            raise ValueError('bad data')
        return {**lead, 'phone': '1'}
    monkeypatch.setattr(LeadEnricher, 'enrich_lead', enrich)
    monkeypatch.setattr(flows.Confirm, 'ask', lambda *a, **k: True)
    out = flows.enrich_profiles([{'username': 'a'}, {'username': 'b'}])
    assert out == [{'username': 'a'}, {'username': 'b', 'phone': '1'}]


def test_find_with_linktree_formula_and_markup_exports_every_row(tmp_path):
    pool = {
        'jane': {'platform': 'linktree', 'username': 'jane', 'full_name': '=1+1', 'socials': {'instagram': 'janedoe'},
                 'links': [{'title': 'IG', 'url': 'https://instagram.com/janedoe'}, {'title': 'x', 'url': None}]},
        'janedoe': {'platform': 'instagram', 'username': 'janedoe', 'full_name': 'Jane Doe', 'follower_count': 5},
        'bobsmith': {'platform': 'tiktok', 'username': 'bobsmith', 'full_name': 'Bob [/b]', 'extra': 1},
    }
    found = {'x': [Detected(l['platform'], u, 'https://x.io/' + u) for u, l in pool.items()]}
    out = pipeline.run(SearchPlan(), discover_fn=lambda plan, per_platform: found,
                       scrape_fn=lambda d: dict(pool[d.identifier]), enrich_fn=lambda l: l)
    assert out['stats']['merged'] == 1  # the Linktree page links to the Instagram account
    rows = read(pipeline.export_csv(out['leads'], str(tmp_path / 'o.csv')))
    assert {r['username'] for r in rows} == {'janedoe', 'bobsmith'}
