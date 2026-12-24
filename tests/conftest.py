import pytest

from scrapescout import ratelimit
from scrapescout.scrapers import emailguess


@pytest.fixture(autouse=True)
def fast_network_politeness(monkeypatch, tmp_path_factory):
    """Tests never sleep: no host throttle, and backoff sleeps are recorded instead of waited."""
    monkeypatch.setenv('SCRAPESCOUT_HOST_DELAY', '0')
    monkeypatch.setenv('SCRAPESCOUT_HOME', str(tmp_path_factory.mktemp('home')))   # never the real data folder
    emailguess._no_answer.clear()
    slept = []
    monkeypatch.setattr(ratelimit, 'sleep', slept.append)
    return slept
