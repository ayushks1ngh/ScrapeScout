"""discover -> scrape -> enrich -> filter -> rank -> export."""

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List, Optional

from scrapescout.export import write_csv
from scrapescout.config import number
from scrapescout.lead.detect import Detected, detect
from scrapescout.prospect.discover import discover as _discover
from scrapescout.prospect.query import SearchPlan
from scrapescout.quality import scoring
from scrapescout.quality.merge import dedupe, merge
from scrapescout.store import Store, key_of

logger = logging.getLogger(__name__)

MAX_PROFILES = 2   # social profiles opened per business

CSV_FIELDS = ['quality_score', 'score_explain', 'platform', 'platforms', 'username', 'full_name', 'email',
              'email_status', 'email_status_reason', 'email_source', 'email_url', 'email_checked_at', 'email_verified',
              'possible_emails', 'phone', 'phone_source', 'phone_url', 'follower_count', 'total_reach', 'website', 'address', 'socials', 'bio', 'profile_url',
              'followers_unknown', 'lead_score', 'possible_duplicate_of', 'data_credit']


def _default_scrape(d: Detected) -> Optional[Dict[str, Any]]:
    from scrapescout.lead.any_url import lead_from_url
    return lead_from_url(d.url).lead


def _default_enrich(lead: Dict[str, Any]) -> Dict[str, Any]:
    from scrapescout.scrapers.enrichment import enrich_lead
    return enrich_lead(lead)


def in_range(lead: Dict[str, Any], plan: SearchPlan) -> bool:
    """Out-of-range counts are dropped; an unknown count (0) is kept and flagged by the caller."""
    n = lead.get('follower_count') or 0
    if n == 0:
        return True
    if plan.min_followers is not None and n < plan.min_followers:
        return False
    if plan.max_followers is not None and n > plan.max_followers:
        return False
    return True


def rank(leads: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(leads, key=lambda l: (-(l.get('quality_score', l.get('lead_score')) or 0),
                                        -(l.get('follower_count') or 0), l.get('username') or ''))


def _with_profiles(business: Dict[str, Any], plan: SearchPlan, scrape_fn) -> Dict[str, Any]:
    """Add the social profiles a business lists on the map or its own website."""
    group = [business]
    for platform, url in (business.get('socials') or {}).items():
        d = detect(url) if platform in plan.platforms and isinstance(url, str) else None
        if d and len(group) <= MAX_PROFILES:
            try:
                profile = scrape_fn(d)
            except Exception as e:
                logger.debug(f"scrape failed for {d.url}: {e}")
                continue
            if profile:
                group.append({**profile, 'platform': profile.get('platform') or d.platform})
    if len(group) == 1:
        return business
    joined = merge(group)
    joined['full_name'] = business.get('full_name') or joined.get('full_name')
    joined['website'] = business.get('website') or joined.get('website')
    return joined


def _ref(d: Detected) -> Dict[str, Any]:
    return {'platform': d.platform, 'username': d.identifier, 'profile_url': d.url}


def _drop_exported(found: Dict[str, List[Detected]], store: Store, per_platform: int) -> int:
    """Keep the first `per_platform` nobody exported yet. Returns how many known ones were passed over."""
    known = 0

    def fresh(items: List[Any], limit: int) -> List[Any]:
        nonlocal known
        kept = []
        for item in items:
            if len(kept) >= limit:
                break
            if store.was_exported(key_of(item if isinstance(item, dict) else _ref(item))):
                known += 1
            else:
                kept.append(item)
        return kept
    for platform in found:
        found[platform] = fresh(found[platform], per_platform)
    if getattr(found, 'businesses', None):
        found.businesses = fresh(found.businesses, per_platform * 2)
    return known


def run(plan: SearchPlan, per_platform: int = 10, workers: int = 3,
        discover_fn: Callable[..., Dict[str, List[Detected]]] = _discover,
        scrape_fn: Callable[[Detected], Optional[Dict[str, Any]]] = _default_scrape,
        enrich_fn: Callable[[Dict[str, Any]], Dict[str, Any]] = _default_enrich,
        on_progress: Optional[Callable[[str, int, int], None]] = None,
        store: Optional[Store] = None, new_only: bool = False) -> Dict[str, Any]:
    """Returns {'leads': ranked list, 'stats': {...}, 'search_problems': {source: why}}. Individual failures never abort the run.

    With a `store`, finished leads are saved one by one: running the same search again after a stop
    continues where it left off. `new_only` leaves out leads that were already in an earlier export."""
    skip_known = bool(store and new_only)
    # known people take up places in the results, so look further down the list
    found = discover_fn(plan, per_platform=max(per_platform, min(per_platform * 5, 50)) if skip_known else per_platform)
    known = _drop_exported(found, store, per_platform) if skip_known else 0
    candidates: List[Any] = list(getattr(found, 'businesses', [])) + [d for ds in found.values() for d in ds]
    stats = {'discovered': len(candidates), 'scraped': 0, 'enriched': 0, 'filtered_out': 0, 'failed': 0,
             'merged': 0}
    if store:
        stats.update(reused=0, already_exported=known, do_not_contact=0)
    if on_progress:
        on_progress('discovered', 0, len(candidates))

    lock = threading.Lock()
    dropped = {'_dropped': True}
    fresh_days = number('REUSE_DAYS', 7)

    def bump(key: str):
        with lock:
            stats[key] += 1

    def finish(c: Any, is_business: bool) -> Optional[Dict[str, Any]]:
        if is_business:
            lead = dict(c)
        else:
            try:
                lead = scrape_fn(c)
            except Exception as e:
                logger.debug(f"scrape failed for {c.url}: {e}")
                return None
            if not lead:
                return None
        bump('scraped')
        if not in_range(lead, plan):
            bump('filtered_out')
            return dropped
        try:
            lead = enrich_fn(dict(lead))
            bump('enriched')
        except Exception as e:
            logger.debug(f"enrich failed for {lead.get('profile_url') or lead.get('username')}: {e}")
        return _with_profiles(lead, plan, scrape_fn) if is_business else lead

    def work(c: Any) -> Optional[Dict[str, Any]]:
        is_business = isinstance(c, dict)
        ref = c if is_business else _ref(c)
        key = key_of(ref)
        if store:
            if not store.allowed([ref]):
                bump('do_not_contact')
                return dropped
        lead = store.recent(key, fresh_days) if store else None
        if lead:
            bump('reused')
        else:
            lead = finish(c, is_business)
            if not lead or lead is dropped:
                return lead
            lead.setdefault('platform', ref['platform'])
            if store:
                store.save(lead, key)
        if not in_range(lead, plan):
            bump('filtered_out')
            return dropped
        if store and not store.allowed([lead]):   # the email or website found on the way is on the list
            bump('do_not_contact')
            return dropped
        lead['followers_unknown'] = not (lead.get('follower_count') or 0)
        return lead

    leads: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for i, res in enumerate(pool.map(work, candidates), 1):
            if res is None:
                stats['failed'] += 1
            elif not res.get('_dropped'):
                leads.append(res)
            if on_progress:
                on_progress('scraping', i, len(candidates))

    unique = dedupe(leads)
    stats['merged'] = len(leads) - len(unique)
    return {'leads': rank([scoring.apply(l) for l in unique]), 'stats': stats,
            'search_problems': getattr(found, 'problems', {})}


def export_csv(leads: List[Dict[str, Any]], path: Optional[str] = None) -> str:
    path = path or f"prospects_{time.strftime('%Y%m%d_%H%M%S')}.csv"
    return write_csv(path, leads, CSV_FIELDS)
