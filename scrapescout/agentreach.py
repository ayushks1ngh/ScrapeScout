"""X (Twitter) profiles through Agent Reach, a separate open-source program the user installs.

X shows profiles only to signed-in people. Agent Reach reads them in its own browser with the user's
own login, so nothing happens here until the user has set it up there AND switched it on here:
its first call would otherwise download a browser and copy the X login from Chrome.
"""

import json
import logging
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from scrapescout.config import home
from scrapescout.scrapers.utils import as_int, extract_email, own_website

logger = logging.getLogger(__name__)

PROGRAM = 'agent-reach'
CHANNEL = 'twitter'
TIMEOUT = 90    # its browser may have to start first
SETUP = ('Install Agent Reach (https://github.com/Panniantong/Agent-Reach), then run: agent-reach add twitter, '
         'agent-reach login twitter, scrapescout agentreach on')
# after one of these, asking again would only annoy X or fail the same way
_STOP = {'NEED_LOGIN', 'NEED_SETUP', 'PLATFORM_BLOCKED', 'RATE_LIMITED'}

_lock = threading.Lock()    # one profile at a time: it is the user's own account
_stopped = ''


class NotReady(Exception):
    """Why X can't be read; the text is shown to the user."""


def _switch() -> Path:
    return home() / 'agentreach' / 'on'


def _channel_added() -> bool:
    try:
        return CHANNEL in (json.loads((Path.home() / '.agent-reach' / 'state.json').read_text(encoding='utf-8')).get('channels') or {})
    except (OSError, ValueError, AttributeError):
        return False


def check_ready() -> None:
    """Raises NotReady. Only looks at files: never starts Agent Reach."""
    if not _switch().exists():
        raise NotReady(f'X needs your own login. {SETUP}')
    if not shutil.which(PROGRAM):
        raise NotReady(f'Agent Reach is not installed. {SETUP}')
    if not _channel_added():
        raise NotReady('X is not set up in Agent Reach. Run: agent-reach add twitter')
    if _stopped:
        raise NotReady(_stopped)


def turn_on() -> None:
    global _stopped
    if not shutil.which(PROGRAM) or not _channel_added():
        raise NotReady(SETUP)
    _switch().parent.mkdir(parents=True, exist_ok=True)
    _switch().touch()
    _stopped = ''


def turn_off() -> bool:
    was_on = _switch().exists()
    _switch().unlink(missing_ok=True)
    return was_on


def _ask(username: str) -> Dict[str, Any]:
    global _stopped
    with _lock:
        check_ready()
        try:
            done = subprocess.run([PROGRAM, CHANNEL, 'profile', username], capture_output=True, text=True,
                                  encoding='utf-8', errors='replace', timeout=TIMEOUT, stdin=subprocess.DEVNULL)
            answer = json.loads(done.stdout)
        except subprocess.TimeoutExpired:
            raise NotReady('Agent Reach did not answer in time') from None
        except (OSError, ValueError):
            raise NotReady('Agent Reach gave no readable answer; try: agent-reach doctor') from None
        if not isinstance(answer, dict):
            raise NotReady('Agent Reach gave no readable answer; try: agent-reach doctor')
        if not answer.get('ok'):
            error = answer.get('error') or {}
            why = f"Agent Reach could not read X: {error.get('message') or error.get('code') or 'unknown reason'}"
            if error.get('code') in _STOP:
                _stopped = why
            raise NotReady(why)
    items = answer.get('items') or []
    row = items[0].get('raw') if items and isinstance(items[0], dict) else None
    return row if isinstance(row, dict) else {}


def scrape_profile(username: str) -> Optional[Dict[str, Any]]:
    username = username.lstrip('@')
    try:
        row = _ask(username)
    except NotReady as exc:
        logger.warning("%s", exc)
        return None
    name = row.get('screen_name') or ''
    if name.lower() != username.lower():     # nothing, or someone else's profile
        return None
    bio, link = row.get('bio') or '', row.get('url') or ''
    return {
        'platform': 'twitter',
        'username': name,
        'full_name': row.get('name') or '',
        'bio': bio,
        'email': extract_email(bio),
        'location': row.get('location') or '',
        'website': own_website([link]) or link,
        'links': [link] if link else [],
        'follower_count': as_int(row.get('followers')),
        'following_count': as_int(row.get('following')),
        'profile_url': f'https://x.com/{name}',
    }
