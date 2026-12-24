"""The CLI is split into scrapescout.cli modules; importing them catches broken cross-module names."""
import importlib

import pytest


@pytest.mark.parametrize('mod', ['ui', 'updates', 'flows', 'settings', 'smart'])
def test_cli_modules_import(mod):
    importlib.import_module(f'scrapescout.cli.{mod}')


def test_update_check_compares_versions(monkeypatch):
    from scrapescout.cli import updates
    monkeypatch.setattr(updates, '_update_cache', {'checked': True, 'latest': '9.9.9'})
    assert updates._check_for_updates() == '9.9.9'


def test_banner_renders():
    from scrapescout.cli import ui
    assert len(ui._render_logo('SCRAPESCOUT')) == 5
