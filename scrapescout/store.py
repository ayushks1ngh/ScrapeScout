"""Leads kept between runs, and the do-not-contact list. One SQLite file in the data folder."""

import json
import re
import sqlite3
import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple

from scrapescout.config import home, number
from scrapescout.lead.detect import detect
from scrapescout.quality.identity import domain_of, norm_phone

DAY = 86400
_SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    key TEXT PRIMARY KEY, data TEXT NOT NULL, first_seen REAL NOT NULL, last_seen REAL NOT NULL, exported REAL
);
CREATE TABLE IF NOT EXISTS blocked (kind TEXT NOT NULL, value TEXT NOT NULL, added REAL NOT NULL, PRIMARY KEY (kind, value));
"""


def key_of(lead: Dict[str, Any]) -> str:
    """Stable identity of a scraped page: instagram:jane, or its address when it has no username."""
    platform, user = lead.get('platform') or 'web', (lead.get('username') or '').strip().lstrip('@').lower()
    return f'{platform}:{user}' if user else f"{platform}:{(lead.get('profile_url') or '').rstrip('/').lower()}"


def parse_target(text: str) -> Optional[Tuple[str, str]]:
    """What a do-not-contact entry means: an email, a profile, a phone number, a handle or a website."""
    text = text.strip()
    if re.fullmatch(r'[^@\s/]+@[^@\s/]+\.[^@\s/]+', text):
        return 'email', text.lower()
    if re.fullmatch(r'@[\w.-]+', text):
        return 'handle', text[1:].lower()
    found = detect(text) if '/' in text else None
    if found:
        return 'account', f'{found.platform}:{found.identifier.lstrip("@").lower()}'
    if re.fullmatch(r'\+?[\d\s().-]+', text):
        return ('phone', norm_phone(text)) if norm_phone(text) else None
    domain = domain_of(text)
    return ('domain', domain) if '.' in domain else None


def _identities(lead: Dict[str, Any]) -> Iterable[Tuple[str, str]]:
    for page in [lead, *(lead.get('sources') or [])]:
        yield 'account', key_of(page)
        if page.get('username'):
            yield 'handle', page['username'].lstrip('@').lower()
    emails = [lead.get('email')] + (lead['possible_emails'] if isinstance(lead.get('possible_emails'), list) else [])
    hosts = [domain_of(lead.get('website') or '')]
    for email in filter(None, emails):
        yield 'email', email.lower()
        hosts.append(email.lower().rpartition('@')[2])
    for host in filter(None, hosts):
        parts = host.split('.')
        for i in range(len(parts) - 1):      # shop.acme.io is part of acme.io
            yield 'domain', '.'.join(parts[i:])
    if norm_phone(str(lead.get('phone') or '')):
        yield 'phone', norm_phone(str(lead['phone']))


class Store:
    def __init__(self, path: Optional[str] = None):
        file = home() / 'leads.db' if path is None else path
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(file), check_same_thread=False)
        self._db.executescript(_SCHEMA)
        if path is None:
            file.chmod(0o600)                # it holds personal data
        self.purge(number('KEEP_DAYS', 90))

    def close(self) -> None:
        self._db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ---- leads ----
    def save(self, lead: Dict[str, Any], key: Optional[str] = None) -> None:
        now = time.time()
        keys = {key or key_of(lead), key_of(lead)}   # found as channel/UC123, known as @jane
        with self._lock, self._db:
            for key in keys:
                self._db.execute('INSERT INTO leads VALUES (?,?,?,?,NULL) ON CONFLICT(key) DO UPDATE SET data=excluded.data, '
                             'last_seen=excluded.last_seen', (key, json.dumps(lead, ensure_ascii=False), now, now))

    def recent(self, key: str, days: float) -> Optional[Dict[str, Any]]:
        with self._lock:
            row = self._db.execute('SELECT data FROM leads WHERE key=? AND last_seen>?',
                                   (key, time.time() - days * DAY)).fetchone()
        return json.loads(row[0]) if row else None

    def mark_exported(self, leads: Iterable[Dict[str, Any]]) -> None:
        keys = [(time.time(), key_of(page)) for lead in leads for page in (lead.get('sources') or [lead])]
        with self._lock, self._db:
            self._db.executemany('UPDATE leads SET exported=? WHERE key=?', keys)

    def was_exported(self, key: str) -> bool:
        with self._lock:
            row = self._db.execute('SELECT exported, data FROM leads WHERE key=?', (key,)).fetchone()
            if row and not row[0]:
                row = self._db.execute('SELECT exported FROM leads WHERE key=?', (key_of(json.loads(row[1])),)).fetchone()
        return bool(row and row[0])

    def purge(self, days: float) -> int:
        with self._lock, self._db:
            return self._db.execute('DELETE FROM leads WHERE last_seen<?', (time.time() - days * DAY,)).rowcount

    # ---- do not contact ----
    def block(self, text: str) -> Optional[Tuple[str, str]]:
        """Add an entry and delete what is stored about it. None when the text is not understood."""
        target = parse_target(text)
        if target:
            with self._lock, self._db:
                self._db.execute('INSERT OR IGNORE INTO blocked VALUES (?,?,?)', (*target, time.time()))
                rows = self._db.execute('SELECT key, data FROM leads').fetchall()
                gone = [(key,) for key, data in rows if target in set(_identities(json.loads(data)))]
                self._db.executemany('DELETE FROM leads WHERE key=?', gone)
        return target

    def unblock(self, text: str) -> bool:
        with self._lock, self._db:
            return bool(self._db.execute('DELETE FROM blocked WHERE kind=? AND value=?',
                                         parse_target(text) or ('', '')).rowcount)

    def blocked(self) -> List[Tuple[str, str]]:
        with self._lock:
            return self._db.execute('SELECT kind, value FROM blocked ORDER BY kind, value').fetchall()

    def allowed(self, leads: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Leads nobody asked us to leave alone."""
        listed = set(self.blocked())
        return [l for l in leads if not listed.intersection(_identities(l))] if listed else list(leads)


def allowed(leads: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """`Store.allowed` for callers without a store; does not create one."""
    if not (home() / 'leads.db').exists():
        return list(leads)
    with Store() as store:
        return store.allowed(leads)
