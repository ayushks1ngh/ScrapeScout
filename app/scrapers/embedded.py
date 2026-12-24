"""Find an account's own record in the JSON that profile pages carry.

A profile page also holds data about other people (suggested accounts, board owners, tagged users).
Taking the first "follower_count" on the page can therefore return a stranger's number, so every
lookup here is tied to the account that was asked for.
"""

import json
import re
from typing import Any, Dict, Iterator, List, Optional

_SCRIPT = re.compile(r'<script\b[^>]*>(.*?)</script>', re.DOTALL | re.IGNORECASE)
_MAX_DEPTH = 80


def json_blobs(html: str, containing: str = '') -> Iterator[Any]:
    """Every <script> body that is JSON. `containing` skips blobs without that text (case-insensitive)."""
    needle = containing.lower()
    for body in _SCRIPT.findall(html or ''):
        body = body.strip()
        if body[:1] not in ('{', '[') or (needle and needle not in body.lower()):
            continue
        try:
            yield json.loads(body)
        except (ValueError, RecursionError):
            continue


def assigned_json(html: str, variable: str) -> Any:
    """The object in `var <variable> = {...};`, or None."""
    m = re.search(rf'\b{re.escape(variable)}["\']?\]?\s*=\s*(?=[{{\[])', html or '')
    if not m:
        return None
    try:
        return json.JSONDecoder().raw_decode(html, m.end())[0]
    except (ValueError, RecursionError):
        return None


def objects(node: Any, depth: int = 0) -> Iterator[Dict[str, Any]]:
    if depth > _MAX_DEPTH:
        return
    if isinstance(node, dict):
        yield node
        node = list(node.values())
    if isinstance(node, list):
        for child in node:
            if isinstance(child, (dict, list)):
                yield from objects(child, depth + 1)


def strings(node: Any) -> Iterator[str]:
    for obj in objects(node):
        for value in obj.values():
            for item in value if isinstance(value, list) else [value]:
                if isinstance(item, str):
                    yield item


def account_record(html: str, username: str, having: List[str], key: str = 'username') -> Optional[Dict[str, Any]]:
    """The fullest object whose `key` is this username and which has one of the `having` fields.

    The same account usually appears several times, mostly as short previews with older numbers."""
    wanted, best = username.lstrip('@').lower(), None
    for blob in json_blobs(html, containing=wanted):
        for obj in objects(blob):
            if str(obj.get(key) or '').lower() == wanted and any(h in obj for h in having) \
                    and (best is None or len(obj) > len(best)):
                best = obj
    return best
