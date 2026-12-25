"""`scrapescout search-server start`: a free, private SearXNG search server on this computer (needs Docker).

It listens on 127.0.0.1 only. Its address is kept in the data folder, so nothing in .env changes.
"""

import os
import secrets
import shutil
import socket
import subprocess
import time
from pathlib import Path
from typing import Callable

from scrapescout.config import home

NAME = 'scrapescout-searxng'
IMAGE = 'docker.io/searxng/searxng:latest'
SETTINGS = """# Written by ScrapeScout. Only this computer can reach this server.
use_default_settings: true
server:
  limiter: false
search:
  formats: [html, json]
engines:
  - name: duckduckgo   # asks scripts for a robot check, so it is left alone
    disabled: true
"""


class ServerError(RuntimeError):
    """The server could not be started or stopped; the message says why."""


def _folder() -> Path:
    return home() / 'searxng'


def saved_url() -> str:
    """Address of the server started by this command, or ''."""
    try:
        return (_folder() / 'url').read_text(encoding='utf-8').strip()
    except OSError:
        return ''


def _docker(*args: str, timeout: int = 60, env: dict = None) -> str:
    if not shutil.which('docker'):
        raise ServerError('Docker is not installed. Get it at https://docs.docker.com/get-docker/ and try again.')
    try:
        done = subprocess.run(['docker', *args], capture_output=True, text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        raise ServerError(f'Docker did not finish "{args[0]}" in {timeout} seconds.') from None
    if done.returncode:
        raise ServerError((done.stderr or done.stdout).strip().splitlines()[-1][:200] if (done.stderr or done.stdout)
                          else 'Docker failed without saying why.')
    return done.stdout.strip()


def _free_port(first: int = 8888) -> int:
    for port in range(first, first + 20):
        with socket.socket() as s:
            try:
                s.bind(('127.0.0.1', port))
                return port
            except OSError:
                continue
    raise ServerError(f'No free port between {first} and {first + 19}.')


def _answers(url: str) -> bool:
    import requests
    try:
        return requests.get(url + '/healthz', timeout=2).status_code == 200
    except requests.exceptions.RequestException:
        return False


def _exists() -> bool:
    return NAME in _docker('ps', '-a', '--filter', f'name=^{NAME}$', '--format', '{{.Names}}').split()


def start(say: Callable[[str], None] = print, wait: int = 40) -> str:
    """Start the server (downloading it the first time) and return its address."""
    folder = _folder()
    url = saved_url()
    if url and _answers(url):
        return url
    if url and _exists():
        _docker('start', NAME)
    else:
        if _exists():
            raise ServerError(f'A container named {NAME} already exists but was not set up here. '
                              f'Remove it with "docker rm -f {NAME}" and try again.')
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'settings.yml').write_text(SETTINGS, encoding='utf-8')
        say('Downloading the search server (first time only)...')
        _docker('pull', '-q', IMAGE, timeout=900)
        port = _free_port()
        _docker('run', '-d', '--name', NAME, '--restart', 'unless-stopped', '-p', f'127.0.0.1:{port}:8080',
                '-e', 'SEARXNG_SECRET', '-v', f'{folder / "settings.yml"}:/etc/searxng/settings.yml:ro', IMAGE,
                env={**os.environ, 'SEARXNG_SECRET': secrets.token_hex(32)})
        url = f'http://127.0.0.1:{port}'
        (folder / 'url').write_text(url, encoding='utf-8')
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if _answers(url):
            return url
        time.sleep(0.5)
    raise ServerError(f'The server started but does not answer at {url}. See: docker logs {NAME}')


def stop() -> bool:
    """Remove the server this command set up. False when there is none."""
    if not saved_url():
        return False
    if _exists():
        _docker('rm', '-f', NAME)
    (_folder() / 'url').unlink(missing_ok=True)
    return True
