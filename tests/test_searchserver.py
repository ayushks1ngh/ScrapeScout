import pytest

from scrapescout import searchserver
from scrapescout.prospect import engines


def test_start_saves_the_address_and_stop_forgets_it(monkeypatch):
    ran, exists = [], []

    def docker(*args, **kw):
        ran.append(args)
        if args[0] == 'run':
            exists.append(1)
            assert len(kw['env']['SEARXNG_SECRET']) == 64 and kw['env']['SEARXNG_SECRET'] not in ' '.join(args)
        return searchserver.NAME if args[0] == 'ps' and exists else ''
    monkeypatch.delenv('SCRAPESCOUT_SEARXNG_URL', raising=False)
    monkeypatch.setattr(searchserver, '_docker', docker)
    monkeypatch.setattr(searchserver, '_answers', lambda url: True)
    assert 'searxng' not in engines.configured() and not searchserver.stop()
    url = searchserver.start(say=lambda t: None)
    assert engines.searxng_url() == url and list(engines.configured()) == ['searxng', 'duckduckgo']
    run = next(a for a in ran if a[0] == 'run')
    assert run[run.index('-p') + 1].startswith('127.0.0.1:')      # never open to the network
    count = len(ran)
    assert searchserver.start() == url and len(ran) == count      # already running: nothing to do
    assert searchserver.stop() and searchserver.saved_url() == ''


def test_a_container_someone_else_made_is_left_alone(monkeypatch):
    monkeypatch.setattr(searchserver, '_docker', lambda *a, **k: searchserver.NAME if a[0] == 'ps' else pytest.fail(str(a)))
    with pytest.raises(searchserver.ServerError, match='already exists'):
        searchserver.start(say=lambda t: None)


def test_without_docker_the_message_says_so(monkeypatch):
    monkeypatch.setattr(searchserver.shutil, 'which', lambda name: None)
    with pytest.raises(searchserver.ServerError, match='not installed'):
        searchserver.start(say=lambda t: None)
