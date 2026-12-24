"""Cluster leads that are the same person and merge each cluster into one lead."""

from typing import Any, Dict, List

from scrapescout.quality.identity import POSSIBLE, match, same_person
from scrapescout.scrapers.utils import as_bool


class _DSU:
    def __init__(self, n: int):
        self.p = list(range(n))

    def find(self, x: int) -> int:
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a: int, b: int):
        self.p[self.find(a)] = self.find(b)


def cluster(leads: List[Dict[str, Any]]) -> List[List[int]]:
    """Index groups; leads are linked when `same_person` holds pairwise (transitive)."""
    dsu = _DSU(len(leads))
    for i in range(len(leads)):
        for j in range(i + 1, len(leads)):
            if same_person(leads[i], leads[j]):
                dsu.union(i, j)
    groups: Dict[int, List[int]] = {}
    for i in range(len(leads)):
        groups.setdefault(dsu.find(i), []).append(i)
    return sorted(groups.values(), key=lambda g: g[0])


def _source(lead: Dict[str, Any]) -> Dict[str, Any]:
    return {'platform': lead.get('platform', ''), 'username': lead.get('username', ''),
            'profile_url': lead.get('profile_url', ''), 'follower_count': lead.get('follower_count', 0) or 0}


def _sources(lead: Dict[str, Any]) -> List[Dict[str, Any]]:
    return lead.get('sources') or [_source(lead)]      # a lead can already be a merged one


def _reach(lead: Dict[str, Any]) -> int:
    return lead.get('total_reach') or lead.get('follower_count') or 0


def _email_rank(lead: Dict[str, Any]) -> int:
    status = lead.get('email_status') or ('valid' if as_bool(lead.get('email_verified')) else 'unknown')
    return {'valid': 2, 'invalid': 0}.get(status, 1)


def merge(group: List[Dict[str, Any]]) -> Dict[str, Any]:
    """One lead from several. The biggest audience is the primary record; gaps are filled from the rest."""
    ordered = sorted(group, key=lambda l: -(l.get('follower_count') or 0))
    out = dict(ordered[0])

    for other in ordered[1:]:
        for key, value in other.items():
            if key in ('links', 'socials') or key in out and out[key] not in (None, '', 0, False, [], {}):
                continue
            if value not in (None, '', [], {}):
                out[key] = value

    with_email = [l for l in ordered if l.get('email')]
    if with_email:  # take the address and its evidence from the same lead, never mixed
        best = max(with_email, key=_email_rank)
        out = {k: v for k, v in out.items() if k != 'email' and not k.startswith('email_')}
        out.update({k: v for k, v in best.items() if k == 'email' or k.startswith('email_')})

    with_phone = [l for l in ordered if l.get('phone')]
    if with_phone:
        out = {k: v for k, v in out.items() if k != 'phone' and not k.startswith('phone_')}
        out.update({k: with_phone[0][k] for k in with_phone[0] if k == 'phone' or k.startswith('phone_')})

    bios = [l.get('bio') or '' for l in ordered]
    out['bio'] = max(bios, key=len)

    links: List[str] = []
    for l in ordered:
        for link in l.get('links') or []:
            if link and link not in links:
                links.append(link)
    out['links'] = links
    socials: Dict[str, Any] = {}
    for l in reversed(ordered):
        socials.update(l.get('socials') or {})
    out['socials'] = socials

    out['follower_count'] = max((l.get('follower_count') or 0) for l in ordered)
    out['total_reach'] = sum(_reach(l) for l in ordered)
    out['sources'] = [s for l in ordered for s in _sources(l)]
    out['platforms'] = sorted({s['platform'] for s in out['sources'] if s.get('platform')})
    return out


def dedupe(leads: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Merge the certain matches; likely ones stay separate and name each other in `possible_duplicate_of`."""
    groups = cluster(leads)
    out = [merge([leads[i] for i in g]) if len(g) > 1 else _single(leads[g[0]]) for g in groups]
    for x in range(len(groups)):
        for y in range(x + 1, len(groups)):
            if any(match(leads[i], leads[j])[0] >= POSSIBLE for i in groups[x] for j in groups[y]):
                for this, other in ((out[x], out[y]), (out[y], out[x])):
                    this.setdefault('possible_duplicate_of', []).append(
                        other.get('profile_url') or f"{other.get('platform', '')}:{other.get('username', '')}")
    return out


def _single(lead: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(lead)
    out['sources'] = _sources(lead)
    out['platforms'] = sorted({s['platform'] for s in out['sources'] if s.get('platform')})
    out['total_reach'] = _reach(lead)
    return out
