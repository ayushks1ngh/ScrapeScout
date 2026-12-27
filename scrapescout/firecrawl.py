"""Optional: read pages that need a real browser with Firecrawl's browser service, on this computer.

`scrapescout firecrawl start` runs one container from the open-source Firecrawl project (AGPL-3.0; used
unmodified, over HTTP). It is asked only when a business site cannot be read otherwise: the page is empty
until its scripts run, or its certificate chain is incomplete, which browsers repair and we do not.
Sites that refuse us are not retried. The service itself blocks private addresses, redirects included.
"""

import logging
import re
import time
from urllib.parse import urlparse

import requests

from scrapescout.config import home
from scrapescout.searchserver import ServerError, _docker, _free_port

logger = logging.getLogger(__name__)

NAME = 'scrapescout-firecrawl'
# pinned: this is the version the request format below was tested with
IMAGE = 'ghcr.io/firecrawl/playwright-service@sha256:937fd57c1f093a2117d40ce0493bee4c9743ecc37f79564653b67425750903d6'
PAGES_AT_ONCE = 3
SHELL_TEXT = 300      # a page with less visible text than this, and scripts, is still empty
_PAGE_SECONDS = 20


def _url_file():
    return home() / 'firecrawl' / 'url'


def saved_url() -> str:
    try:
        return _url_file().read_text(encoding='utf-8').strip()
    except OSError:
        return ''


def healthy(url: str) -> bool:
    try:
        return requests.get(url + '/health', timeout=5).status_code == 200
    except requests.exceptions.RequestException:
        return False


def _exists() -> bool:
    return NAME in _docker('ps', '-a', '--filter', f'name=^{NAME}$', '--format', '{{.Names}}').split()


def start(say=print, wait: int = 60) -> str:
    """Start the browser service (downloading it the first time) and return its address."""
    url = saved_url()
    if url and healthy(url):
        return url
    if url and _exists():
        _docker('start', NAME)
    else:
        if _exists():
            raise ServerError(f'A container named {NAME} already exists but was not set up here. '
                              f'Remove it with "docker rm -f {NAME}" and try again.')
        say('Downloading the browser (first time only, this can take a few minutes)...')
        _docker('pull', '-q', IMAGE, timeout=1800)
        port = _free_port(3010)
        # no-aaaa: some networks add 64:ff9b:: addresses to every name, which the service takes for private ones
        _docker('run', '-d', '--name', NAME, '--init', '--restart', 'unless-stopped', '-p', f'127.0.0.1:{port}:3000',
                '-e', 'PORT=3000', '-e', 'BLOCK_MEDIA=TRUE', '-e', f'MAX_CONCURRENT_PAGES={PAGES_AT_ONCE}',
                '-e', 'RES_OPTIONS=no-aaaa', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
                '--memory', '1500m', '--memory-swap', '1500m', '--cpus', '2', '--pids-limit', '1000', IMAGE)
        url = f'http://127.0.0.1:{port}'
        _url_file().parent.mkdir(parents=True, exist_ok=True)
        _url_file().write_text(url, encoding='utf-8')
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if healthy(url):
            return url
        time.sleep(0.5)
    raise ServerError(f'The browser started but does not answer at {url}. See: docker logs {NAME}')


def stop() -> bool:
    """Remove the container this command set up. False when there is none."""
    if not saved_url():
        return False
    if _exists():
        _docker('rm', '-f', NAME)
    _url_file().unlink(missing_ok=True)
    return True


def is_empty_shell(html: str) -> bool:
    """A page that says nothing until its scripts run. Emails a site hides from scrapers stay hidden."""
    from scrapescout.scrapers.contacts import _visible_text, find_emails
    return ('<script' in html.lower() and len(_visible_text(html).strip()) < SHELL_TEXT
            and 'email-protection' not in html and not find_emails(html))


def render(url: str) -> str:
    """HTML of the page after its scripts ran, or '' when that is not possible."""
    from scrapescout.scrapers import fetch
    from scrapescout.scrapers.stealth import get_httpx_proxy
    server = saved_url()
    if not server or fetch.known_unreachable(url) or get_httpx_proxy():   # the container cannot use the proxy
        return ''
    try:
        fetch.require_public(url)
        fetch._throttle.wait(urlparse(url).hostname or '')
        body = requests.post(server + '/scrape', timeout=3 * _PAGE_SECONDS, json={
            'url': url, 'wait_after_load': 500, 'timeout': _PAGE_SECONDS * 1000}).json()
    except (requests.exceptions.RequestException, ValueError) as exc:     # PrivateAddress is a ValueError
        logger.debug('firecrawl could not read %s: %s', url, exc)
        return ''
    html = body.get('content') if isinstance(body, dict) and body.get('pageStatusCode') == 200 else ''
    if not html or re.search(r'cdn-cgi/scripts/[^"\']*email-decode', html):   # the site hides its emails from scrapers
        return ''
    return html
