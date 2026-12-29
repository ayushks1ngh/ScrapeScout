"""Local businesses from OpenStreetMap: free, no key, and made to be reused.

"yoga studios in Austin" is a question about places, not web pages. OpenStreetMap lists businesses by
type and area, often with website, phone, email and social accounts. Data is © OpenStreetMap
contributors under the ODbL, so exports that use it must keep that credit.
The public servers are shared: one geocoding and one data request per place, answers are reused.
"""

import hashlib
import json
import logging
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import requests

from scrapescout.config import env, home
from scrapescout.lead.detect import detect
from scrapescout.prospect.engines import USER_AGENT, SearchBlocked
from scrapescout.prospect.query import SearchPlan
from scrapescout.quality.identity import domain_of, norm_name
from scrapescout.scrapers.stealth import get_requests_proxies
from scrapescout.scrapers.utils import with_scheme

logger = logging.getLogger(__name__)

CREDIT = '© OpenStreetMap contributors (ODbL), openstreetmap.org/copyright'
GEOCODER = 'https://nominatim.openstreetmap.org/search'
# free public copies of the same data; the second is asked when the first is busy
DATA = ('https://overpass-api.de/api/interpreter', 'https://overpass.private.coffee/api/interpreter')
MAX_ELEMENTS = 400
KEEP_MAP_DAYS = 7
BUSY_PAUSE = 6
MAX_WAIT = 25   # seconds after which no further map server is asked

# words in a search -> (what to call it, OpenStreetMap tags, also match this in the name)
_KINDS: List[Tuple[Tuple[str, ...], str, Tuple[str, ...], str]] = [
    (('yoga',), 'Yoga studio', ('"sport"~"yoga"',), 'yoga'),
    (('pilates',), 'Pilates studio', ('"sport"~"pilates"',), 'pilates'),
    (('crossfit',), 'CrossFit gym', ('"sport"~"crossfit"',), 'crossfit'),
    (('gym', 'fitness', 'personal trainer'), 'Gym', ('"leisure"="fitness_centre"',), ''),
    (('martial art', 'karate', 'judo', 'jiu jitsu', 'boxing'), 'Martial arts club',
     ('"sport"~"martial_arts|karate|judo|taekwondo|boxing"',), ''),
    (('dance',), 'Dance studio', ('"leisure"="dance"', '"amenity"="dancing_school"'), ''),
    (('barber',), 'Barber shop', ('"shop"="hairdresser"]["hairdresser"~"barber"', '"shop"="barber"'), 'barber'),
    (('hairdresser', 'hair salon', 'hair stylist', 'hairstylist'), 'Hair salon', ('"shop"="hairdresser"',), ''),
    (('nail',), 'Nail salon', ('"beauty"~"nails"',), ''),
    (('beauty', 'beautician', 'salon', 'esthetician'), 'Beauty salon', ('"shop"="beauty"',), ''),
    (('spa', 'massage'), 'Spa or massage', ('"shop"="massage"', '"leisure"="spa"'), ''),
    (('tattoo',), 'Tattoo studio', ('"shop"="tattoo"',), ''),
    (('photographer', 'photography', 'photo studio'), 'Photographer',
     ('"craft"="photographer"', '"shop"="photo"', '"shop"="photo_studio"'), ''),
    (('dentist', 'dental', 'orthodontist'), 'Dentist', ('"amenity"="dentist"', '"healthcare"="dentist"'), ''),
    (('doctor', 'physician', 'clinic'), 'Clinic', ('"amenity"~"^(clinic|doctors)$"',), ''),
    (('physiotherapist', 'physical therapist', 'physio'), 'Physiotherapist', ('"healthcare"="physiotherapist"',), ''),
    (('chiropractor',), 'Chiropractor', ('"healthcare:speciality"~"chiropractic"', '"healthcare"="alternative"'), 'chiropract'),
    (('psychologist', 'therapist', 'psychotherapist'), 'Therapist', ('"healthcare"="psychotherapist"',), ''),
    (('optician', 'optometrist'), 'Optician', ('"shop"="optician"', '"healthcare"="optometrist"'), ''),
    (('pharmacy', 'pharmacist'), 'Pharmacy', ('"amenity"="pharmacy"',), ''),
    (('vet', 'veterinarian'), 'Vet', ('"amenity"="veterinary"',), ''),
    (('pet groomer', 'dog groomer', 'pet grooming', 'dog grooming'), 'Pet groomer', ('"shop"="pet_grooming"',), ''),
    (('pet shop', 'pet store'), 'Pet shop', ('"shop"="pet"',), ''),
    (('restaurant',), 'Restaurant', ('"amenity"="restaurant"',), ''),
    (('cafe', 'café', 'coffee shop', 'coffee'), 'Café', ('"amenity"="cafe"',), ''),
    (('bakery', 'bakerie', 'baker'), 'Bakery', ('"shop"~"^(bakery|pastry)$"',), ''),
    (('bar', 'pub'), 'Bar or pub', ('"amenity"~"^(bar|pub)$"',), ''),
    (('caterer', 'catering'), 'Caterer', ('"craft"="caterer"',), ''),
    (('brewery', 'brewerie'), 'Brewery', ('"craft"="brewery"',), ''),
    (('florist', 'flower shop'), 'Florist', ('"shop"="florist"',), ''),
    (('jeweller', 'jeweler', 'jewelry', 'jewellery'), 'Jeweller', ('"shop"="jewelry"',), ''),
    (('boutique', 'clothing store', 'clothes shop', 'clothing'), 'Clothes shop', ('"shop"~"^(clothes|boutique)$"',), ''),
    (('furniture',), 'Furniture shop', ('"shop"="furniture"',), ''),
    (('interior design',), 'Interior designer', ('"shop"="interior_decoration"', '"office"="interior_design"'), ''),
    (('bookshop', 'bookstore', 'book shop'), 'Bookshop', ('"shop"="books"',), ''),
    (('bike shop', 'bicycle shop'), 'Bike shop', ('"shop"="bicycle"',), ''),
    (('art gallery', 'art gallerie', 'gallery', 'gallerie'), 'Art gallery', ('"tourism"="gallery"', '"shop"="art"'), ''),
    (('real estate', 'realtor', 'estate agent', 'letting agent'), 'Estate agent', ('"office"="estate_agent"',), ''),
    (('lawyer', 'attorney', 'law firm', 'solicitor'), 'Lawyer', ('"office"="lawyer"',), ''),
    (('accountant', 'accounting', 'bookkeeper'), 'Accountant', ('"office"~"^(accountant|tax_advisor)$"',), ''),
    (('insurance',), 'Insurance office', ('"office"="insurance"',), ''),
    (('architect',), 'Architect', ('"office"="architect"',), ''),
    (('marketing agency', 'marketing agencie', 'advertising agency', 'advertising agencie', 'ad agency'),
     'Advertising agency', ('"office"="advertising_agency"',), ''),
    (('coworking',), 'Coworking space', ('"amenity"="coworking_space"', '"office"="coworking"'), ''),
    (('travel agent', 'travel agency', 'travel agencie'), 'Travel agency', ('"shop"="travel_agency"', '"office"="travel_agent"'), ''),
    (('plumber', 'plumbing'), 'Plumber', ('"craft"="plumber"',), 'plumb'),
    (('electrician',), 'Electrician', ('"craft"="electrician"',), ''),
    (('carpenter',), 'Carpenter', ('"craft"="carpenter"',), ''),
    (('painter and decorator', 'house painter'), 'Painter', ('"craft"="painter"',), ''),
    (('roofer', 'roofing'), 'Roofer', ('"craft"="roofer"',), 'roofing'),
    (('hvac', 'air conditioning'), 'HVAC company', ('"craft"="hvac"',), ''),
    (('landscaper', 'gardener', 'landscaping'), 'Gardener', ('"craft"="gardener"',), 'landscap'),
    (('locksmith',), 'Locksmith', ('"craft"="locksmith"', '"shop"="locksmith"'), ''),
    (('mechanic', 'car repair', 'auto repair'), 'Car repair', ('"shop"="car_repair"',), ''),
    (('car dealer', 'dealership'), 'Car dealer', ('"shop"="car"',), ''),
    (('driving school',), 'Driving school', ('"amenity"="driving_school"',), ''),
    (('music school', 'music teacher'), 'Music school', ('"amenity"="music_school"',), ''),
    (('language school',), 'Language school', ('"amenity"="language_school"',), ''),
    (('nursery', 'kindergarten', 'daycare', 'childcare'), 'Nursery', ('"amenity"~"^(kindergarten|childcare)$"',), ''),
    (('hotel', 'guest house', 'bed and breakfast'), 'Hotel', ('"tourism"~"^(hotel|guest_house)$"',), ''),
    (('hostel',), 'Hostel', ('"tourism"="hostel"',), ''),
    (('tailor',), 'Tailor', ('"craft"="tailor"', '"shop"="tailor"'), ''),
    (('laundry', 'dry cleaner', 'laundromat'), 'Laundry', ('"shop"~"^(laundry|dry_cleaning)$"',), ''),
]
_SOCIAL = {'instagram': 'https://www.instagram.com/{}/', 'tiktok': 'https://www.tiktok.com/@{}',
           'youtube': 'https://www.youtube.com/@{}', 'pinterest': 'https://www.pinterest.com/{}/',
           'linkedin': 'https://www.linkedin.com/in/{}'}

_BUSINESS_KEYS = ('shop', 'leisure', 'office', 'amenity', 'craft', 'tourism', 'healthcare', 'sport', 'beauty')
_last_call = 0.0
_pace = threading.Lock()


def kind_of(plan: SearchPlan) -> Optional[Tuple[Tuple[str, ...], str, Tuple[str, ...], str]]:
    """The kind of business a search is about, or None ("life coaches" are not places on a map)."""
    terms = plan.terms.lower()
    hits = [(m.start(), -len(word), kind) for kind in _KINDS for word in kind[0]
            for m in [re.search(rf'\b{re.escape(word)}(?:s|es)?\b', terms)] if m]
    return min(hits, key=lambda h: h[:2])[2] if hits else None


def applies(plan: SearchPlan) -> bool:
    return bool(plan.location and kind_of(plan) and set(plan.platforms) - {'github', 'twitch', 'linkedin', 'bluesky', 'twitter'})


def _request(name: str, method: str, url: str, timeout: int, **kw) -> Any:
    global _last_call
    with _pace:   # the geocoder allows one request a second
        time.sleep(max(0.0, 1.1 - (time.monotonic() - _last_call)))
        _last_call = time.monotonic()
    try:
        resp = requests.request(method, url, timeout=timeout, proxies=get_requests_proxies(),
                                headers={'User-Agent': USER_AGENT}, **kw)
    except requests.exceptions.RequestException as exc:
        raise SearchBlocked(f'{name} could not be reached ({type(exc).__name__})') from None
    if resp.status_code in (429, 502, 503, 504):
        raise SearchBlocked(f'{name} is busy; try again in a minute')
    if resp.status_code != 200:
        raise SearchBlocked(f'{name} answered HTTP {resp.status_code}')
    try:
        return resp.json()
    except ValueError:
        raise SearchBlocked(f'{name} sent an answer that is not JSON') from None


def _map_data(query: str) -> Dict[str, Any]:
    """The map's answer, kept for a week: shops rarely move and the servers are shared."""
    saved, folder = None, home() / 'map'
    file = folder / (hashlib.sha256(query.encode()).hexdigest()[:32] + '.json')
    try:
        saved = json.loads(file.read_text(encoding='utf-8'))
        if time.time() - file.stat().st_mtime < KEEP_MAP_DAYS * 86400:
            return saved
    except (OSError, ValueError):
        pass
    try:
        body = _ask_map(query)
    except SearchBlocked:
        if saved is None:
            raise
        return saved          # an old list of shops beats none
    folder.mkdir(exist_ok=True)
    file.write_text(json.dumps(body, ensure_ascii=False), encoding='utf-8')
    return body


def _ask_map(query: str) -> Dict[str, Any]:
    own = env('OVERPASS_URL').strip()
    servers = (own,) if own else DATA
    started = time.monotonic()
    for i, server in enumerate(servers * 2):
        if i and time.monotonic() - started > MAX_WAIT:
            break
        if i == len(servers):      # everyone was busy: one more round after a pause
            time.sleep(BUSY_PAUSE)
        try:
            body = _request('OpenStreetMap', 'POST', server, 20, data={'data': query})
            if body.get('elements') or not body.get('remark'):   # a remark without data is a server-side timeout
                return body
            problem = SearchBlocked('OpenStreetMap ran out of time for this search')
        except SearchBlocked as exc:
            problem = exc
            if i >= len(servers) - 1 and 'busy' not in str(exc):
                break              # a server that is down stays down
        logger.debug("map server %s: %s", server, problem)
    raise problem


def _area(place: str) -> str:
    """Where to look, in Overpass terms: an area number or an `around:` circle. Remembered on disk: places do not move."""
    path = home() / 'places.json'
    try:
        known = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        known = {}
    key = place.lower()
    if key not in known:
        found = _request('OpenStreetMap place search', 'GET', env('GEOCODER_URL', GEOCODER), 15,
                         params={'q': place, 'format': 'jsonv2', 'limit': 5})
        found = [f for f in found or [] if isinstance(f, dict)]
        region = next((f for f in found if f.get('osm_type') == 'relation' and f.get('category') == 'boundary'), None)
        if region:
            known[key] = str(3600000000 + int(region['osm_id']))
        elif found:   # a place without a mapped border: everything within 10 km
            known[key] = f"around:10000,{float(found[0]['lat'])},{float(found[0]['lon'])}"
        else:
            raise SearchBlocked(f'OpenStreetMap does not know a place called "{place}"')
        path.write_text(json.dumps(known, ensure_ascii=False), encoding='utf-8')
    return known[key]


def build_query(kind, area: str) -> str:
    _, _, tags, in_name = kind
    # the area is resolved once: naming it in every line made the same search time out
    setup, where = (f'area({area})->.a;', '(area.a)') if area.isdigit() else ('', f'({area})')
    parts = [f'nwr[{tag}]["name"]{where};' for tag in tags]
    if in_name:
        parts.append(f'nwr["name"~"{in_name}",i]{where};')
    return f"[out:json][timeout:25];{setup}({''.join(parts)});out tags {MAX_ELEMENTS};"


def _is_business(tags: Dict[str, str]) -> bool:
    """"Yoga Street" matches a name search for yoga, but nobody runs it."""
    return bool(tags.get('name')) and any(k in tags for k in _BUSINESS_KEYS)


def _social_url(network: str, value: str) -> str:
    value = value.split(';')[0].strip()
    if '/' in value or '.com' in value:
        return with_scheme(value)
    handle = value.lstrip('@').strip()
    return _SOCIAL[network].format(handle) if handle and ' ' not in handle else ''


def to_lead(element: Dict[str, Any], label: str, place: str) -> Dict[str, Any]:
    tags = element.get('tags') or {}

    def first(*keys: str) -> str:
        return next((tags[k].split(';')[0].strip() for k in keys if tags.get(k)), '')

    socials = {}
    for network in _SOCIAL:
        url = _social_url(network, first(f'contact:{network}', network))
        if url and detect(url):
            socials[network] = url
    street = ' '.join(x for x in (first('addr:housenumber'), first('addr:street')) if x)
    page = f"https://www.openstreetmap.org/{element.get('type')}/{element.get('id')}"
    lead = {
        'platform': 'openstreetmap', 'username': '', 'full_name': first('name'),
        'bio': f'{label} in {place}', 'category': label,
        'website': with_scheme(first('website', 'contact:website', 'url')),
        'email': first('email', 'contact:email').lower(), 'phone': first('phone', 'contact:phone', 'contact:mobile'),
        'address': ', '.join(x for x in (street, first('addr:city'), first('addr:postcode')) if x),
        'follower_count': 0, 'socials': socials, 'links': list(socials.values()), 'profile_url': page,
        'data_credit': CREDIT,
    }
    if lead['email']:
        lead['email_source'] = 'openstreetmap'
    if lead['phone']:
        lead.update(phone_source='openstreetmap', phone_url=page)
    return lead


def _reachable(lead: Dict[str, Any]) -> int:
    return 3 * bool(lead['email']) + 3 * bool(lead['website']) + 2 * bool(lead['socials']) + bool(lead['phone'])


def find(plan: SearchPlan, limit: int = 10) -> List[Dict[str, Any]]:
    """Businesses matching the plan, easiest to contact first. Raises SearchBlocked with a reason."""
    kind = kind_of(plan)
    if not (kind and plan.location):
        return []
    leads: List[Dict[str, Any]] = []
    for place in plan.location.split(' or ')[:3]:
        body = _map_data(build_query(kind, _area(place.strip())))
        leads += [to_lead(e, kind[1], place.strip()) for e in body.get('elements') or [] if _is_business(e.get('tags') or {})]

    unique, seen = [], set()
    for lead in sorted(leads, key=_reachable, reverse=True):   # branches of a chain are one lead
        key = (norm_name(lead['full_name']), domain_of(lead['website']) or lead['phone'] or lead['profile_url'])
        if key not in seen:
            seen.add(key)
            unique.append(lead)
    return unique[:limit]
