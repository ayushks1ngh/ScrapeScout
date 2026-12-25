"""Request disguise helpers: user agents, pacing and proxy selection."""

import logging
import os
import random
import time
from functools import wraps
from typing import Callable, List, Optional

import requests

from scrapescout.config import env, flag

logger = logging.getLogger(__name__)

USER_AGENTS = [
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0',
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:133.0) Gecko/20100101 Firefox/133.0',
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36',
    'Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0',
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0',
]


class ProxyUnavailable(RuntimeError):
    """A proxy was asked for but none can be used. Requests must not go out directly instead."""


_FREE_PROXY_TTL = 300  # seconds a harvested free-proxy list stays fresh
_free_proxies: List[str] = []
_free_proxies_at = 0.0


def random_user_agent() -> str:
    return random.choice(USER_AGENTS)


def random_delay(min_seconds: float = 1.5, max_seconds: float = 4.5) -> None:
    """Sleep for a random human-ish interval."""
    time.sleep(random.uniform(min_seconds, max_seconds))


def _fetch_free_proxies() -> List[str]:
    """Collect a handful of anonymous free proxies (needs the optional free-proxy package)."""
    global _free_proxies, _free_proxies_at
    if _free_proxies and time.time() - _free_proxies_at < _FREE_PROXY_TTL:
        return _free_proxies
    try:
        from fp.fp import FreeProxy
    except ImportError:
        return []

    found: List[str] = []
    for _ in range(5):
        try:
            candidate = FreeProxy(timeout=1, rand=True, anonym=True).get()
        except Exception as exc:
            logger.debug("Free proxy fetch failed: %s", exc)
            continue
        if candidate:
            found.append(candidate)
    if found:
        _free_proxies, _free_proxies_at = found, time.time()
        logger.info("Fetched %d free proxies", len(found))
    return found


def _proxy_from_file(path: str) -> Optional[str]:
    if not path or not os.path.exists(path):
        return None
    with open(path, 'r') as fh:
        entries = [ln.strip() for ln in fh if ln.strip() and not ln.startswith('#')]
    return random.choice(entries) if entries else None


def get_proxy() -> Optional[str]:
    """Pick a proxy: explicit setting first, then the proxy file, then free proxies.

    None means no proxy is configured. If one is configured but cannot be used, this raises
    ProxyUnavailable, so the user's own address is never exposed by accident.
    """
    explicit = env('PROXY')
    if explicit:
        return explicit
    if env('PROXY_FILE'):
        from_file = _proxy_from_file(env('PROXY_FILE'))
        if from_file:
            return from_file
        raise ProxyUnavailable(f"The proxy file {env('PROXY_FILE')} is missing or empty. "
                               "Fix it or remove the proxy in Settings.")
    if flag('FREE_PROXY'):
        pool = _fetch_free_proxies()
        if pool:
            return random.choice(pool)
        raise ProxyUnavailable('No free proxy is available right now. Try again later or turn free '
                               'proxies off in Settings.')
    return None


def _with_scheme(proxy: str) -> str:
    return proxy if proxy.startswith('http') else f'http://{proxy}'


def get_httpx_proxy() -> Optional[str]:
    proxy = get_proxy()
    return _with_scheme(proxy) if proxy else None


def get_requests_proxies() -> Optional[dict]:
    proxy = get_httpx_proxy()
    return {'http': proxy, 'https': proxy} if proxy else None


def proxy_status() -> str:
    """Which proxy source is configured: custom, file, free or none."""
    if env('PROXY'):
        return 'custom'
    if env('PROXY_FILE'):
        return 'file'
    return 'free' if flag('FREE_PROXY') else 'none'


def test_proxy() -> bool:
    """True when no proxy is set, or the configured one can reach httpbin."""
    try:
        proxies = get_requests_proxies()
        if not proxies:
            return True
        return requests.get('https://httpbin.org/ip', proxies=proxies, timeout=10).status_code == 200
    except Exception:
        return False


test_proxy.__test__ = False  # not a pytest test, despite the name


def retry_request(max_retries: int = 3, delay: float = 2.0):
    """Retry a function on proxy, timeout or connection errors; return None if all attempts fail."""
    retriable = (requests.exceptions.ProxyError, requests.exceptions.Timeout,
                 requests.exceptions.ConnectionError)

    def decorator(func: Callable):
        @wraps(func)
        def wrapper(*args, **kwargs):
            error: Optional[Exception] = None
            for attempt in range(1, max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except retriable as exc:
                    error = exc
                    logger.warning("%s (attempt %d/%d)", type(exc).__name__, attempt, max_retries)
                    if attempt < max_retries:
                        time.sleep(delay)
            logger.error("All %d attempts failed: %s", max_retries, error)
            return None
        return wrapper
    return decorator
