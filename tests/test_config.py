import os

import pytest

from scrapescout import config


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for k in list(os.environ):
        if k.startswith(('SCRAPESCOUT_', 'OPENSCRAPPER_', 'SCOUT_')) or k == 'LINKEDIN_COOKIE':
            monkeypatch.delenv(k)


def test_new_prefix_wins_then_legacy_then_default(monkeypatch):
    assert config.env('PROXY', 'none') == 'none'
    monkeypatch.setenv('SCOUT_PROXY', 'old')
    assert config.env('PROXY') == 'old'
    monkeypatch.setenv('SCRAPESCOUT_PROXY', 'new')
    assert config.env('PROXY') == 'new'


def test_empty_value_counts_as_unset(monkeypatch):
    monkeypatch.setenv('SCRAPESCOUT_PROXY', '')
    monkeypatch.setenv('SCOUT_PROXY', 'legacy')
    assert config.env('PROXY') == 'legacy'


def test_flag_and_number(monkeypatch):
    assert not config.flag('FREE_PROXY')
    monkeypatch.setenv('SCOUT_FREE_PROXY', 'Yes')
    assert config.flag('FREE_PROXY')
    assert config.number('DELAY_MIN', 1.5) == 1.5
    monkeypatch.setenv('SCRAPESCOUT_DELAY_MIN', '2.25')
    assert config.number('DELAY_MIN', 1.5) == 2.25
    monkeypatch.setenv('SCRAPESCOUT_DELAY_MIN', 'abc')
    assert config.number('DELAY_MIN', 1.5) == 1.5


def test_load_dotenv_does_not_override(tmp_path, monkeypatch):
    f = tmp_path / '.env'
    f.write_text('# c\nSCRAPESCOUT_A=1\nSCRAPESCOUT_B = two \n\nbad line\n')
    monkeypatch.setenv('SCRAPESCOUT_A', 'keep')
    config.load_dotenv(f)
    assert os.environ['SCRAPESCOUT_A'] == 'keep'
    assert os.environ['SCRAPESCOUT_B'] == 'two'
    config.load_dotenv(tmp_path / 'missing')  # no error


def test_update_env_file_migrates_legacy_key(tmp_path, monkeypatch):
    f = tmp_path / '.env'
    f.write_text('# keep me\nSCOUT_PROXY=http://old\nOTHER=1')
    monkeypatch.setenv('SCOUT_PROXY', 'http://old')
    config.update_env_file(f, 'PROXY', 'http://new')
    text = f.read_text()
    assert 'SCRAPESCOUT_PROXY=http://new' in text
    assert '\nSCOUT_PROXY' not in text and '# keep me' in text and 'OTHER=1' in text
    assert config.env('PROXY') == 'http://new' and 'SCOUT_PROXY' not in os.environ
    config.update_env_file(f, 'PROXY', '')          # clearing replaces, never duplicates
    assert f.read_text().count('SCRAPESCOUT_PROXY=') == 1
    assert config.env('PROXY', 'unset') == 'unset'


def test_names_from_before_the_rename_still_work(tmp_path, monkeypatch):
    monkeypatch.setenv('SCOUT_PROXY', 'oldest')
    monkeypatch.setenv('OPENSCRAPPER_PROXY', 'older')
    assert config.env('PROXY') == 'older'
    f = tmp_path / '.env'
    f.write_text('OPENSCRAPPER_PROXY=older\n')
    config.update_env_file(f, 'PROXY', 'new')
    assert f.read_text() == 'SCRAPESCOUT_PROXY=new\n'
    assert config.env('PROXY') == 'new' and 'OPENSCRAPPER_PROXY' not in os.environ


def test_home_keeps_using_the_old_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(config.Path, 'home', lambda: tmp_path)
    (tmp_path / '.openscrapper').mkdir()
    assert config.home() == tmp_path / '.openscrapper'
    (tmp_path / '.scrapescout').mkdir()
    assert config.home() == tmp_path / '.scrapescout'


@pytest.mark.skipif(os.name == 'nt', reason='POSIX permissions')
def test_env_file_is_private(tmp_path):
    f = tmp_path / 'new' / '.env'
    config.update_env_file(f, 'PROXY', 'x')
    assert f.stat().st_mode & 0o777 == 0o600
    f.chmod(0o644)
    config.update_env_file(f, 'PROXY', 'y')
    assert f.stat().st_mode & 0o777 == 0o600


def test_linkedin_cookie_saved_in_settings_is_used(tmp_path, monkeypatch):
    from scrapescout.scrapers.linkedin import _get_li_cookie
    monkeypatch.setenv('LINKEDIN_COOKIE', 'h' * 60)
    assert _get_li_cookie() == 'h' * 60
    monkeypatch.setitem(os.environ, 'SCRAPESCOUT_LINKEDIN_COOKIE', '')
    config.update_env_file(tmp_path / '.env', 'LINKEDIN_COOKIE', 's' * 60)
    assert _get_li_cookie() == 's' * 60


def test_home_respects_override(tmp_path, monkeypatch):
    monkeypatch.setenv('SCRAPESCOUT_HOME', str(tmp_path / 'h'))
    assert config.home() == tmp_path / 'h' and (tmp_path / 'h').is_dir()


def test_env_path_override_and_checkout(tmp_path, monkeypatch):
    monkeypatch.setenv('SCRAPESCOUT_ENV', str(tmp_path / 'custom.env'))
    assert config.env_path() == tmp_path / 'custom.env'
    monkeypatch.delenv('SCRAPESCOUT_ENV')
    assert config.env_path().name == '.env'   # this repo is a git checkout, so it keeps its own .env
