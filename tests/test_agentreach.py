import json
import subprocess

import pytest

from scrapescout import agentreach
from scrapescout.lead.any_url import lead_from_url
from scrapescout.prospect.discover import discover
from scrapescout.prospect.query import parse_query

# the shape Agent Reach 1.6.3 prints for `agent-reach twitter profile JaneDoe`
ROW = {'screen_name': 'JaneDoe', 'name': 'Jane Doe', 'bio': 'Illustrator jane@janedoe.art', 'location': 'Leeds',
       'url': 'https://janedoe.art', 'followers': 12345, 'following': 10}


@pytest.fixture
def calls(monkeypatch, tmp_path):
    """Agent Reach installed with X added; returns the commands run and lets a test set the answer."""
    monkeypatch.setenv('HOME', str(tmp_path))
    (tmp_path / '.agent-reach').mkdir()
    (tmp_path / '.agent-reach' / 'state.json').write_text(json.dumps({'channels': {'twitter': {}}}))
    monkeypatch.setattr(agentreach.shutil, 'which', lambda name: '/bin/' + name)
    monkeypatch.setattr(agentreach, '_stopped', '')
    ran = []

    def run(args, **kw):
        ran.append(args)
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(run.answer))
    run.answer = {'ok': True, 'items': [{'raw': ROW}]}
    monkeypatch.setattr(agentreach.subprocess, 'run', run)
    ran_with = type('Calls', (), {'ran': ran, 'run': run})
    return ran_with


def test_nothing_runs_until_the_user_turns_it_on(calls):
    assert lead_from_url('https://x.com/JaneDoe').lead is None
    found = discover(parse_query('illustrators on x'))
    assert 'your own login' in found.problems['twitter'] and calls.ran == []


def test_profile_becomes_a_lead(calls):
    agentreach.turn_on()
    lead = lead_from_url('https://twitter.com/janedoe').lead
    assert calls.ran == [['agent-reach', 'twitter', 'profile', 'janedoe']]
    assert (lead['email'], lead['website'], lead['follower_count']) == ('jane@janedoe.art', 'https://janedoe.art', 12345)
    assert agentreach.turn_off() and not agentreach.turn_off()
    assert agentreach.scrape_profile('janedoe') is None and len(calls.ran) == 1


def test_someone_elses_profile_is_not_used(calls):
    agentreach.turn_on()
    assert agentreach.scrape_profile('other') is None


@pytest.mark.parametrize('code,asked', [('RATE_LIMITED', 1), ('PLATFORM_BLOCKED', 1), ('NEED_LOGIN', 1), ('NOT_FOUND', 2)])
def test_a_refusal_stops_further_questions(calls, code, asked):
    agentreach.turn_on()
    calls.run.answer = {'ok': False, 'items': [], 'error': {'code': code, 'message': 'no'}}
    assert agentreach.scrape_profile('a') is None and agentreach.scrape_profile('b') is None
    assert len(calls.ran) == asked


def test_it_must_be_set_up_before_it_can_be_turned_on(calls, monkeypatch, tmp_path):
    (tmp_path / '.agent-reach' / 'state.json').write_text('not json')
    with pytest.raises(agentreach.NotReady):
        agentreach.turn_on()
    monkeypatch.setattr(agentreach.shutil, 'which', lambda name: None)
    with pytest.raises(agentreach.NotReady):
        agentreach.turn_on()
