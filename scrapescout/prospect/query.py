"""Turn "yoga studio owners in Austin with 5k+ followers on instagram" into a SearchPlan.

Rule based, so it works offline and is predictable. Anything it can't read is left in `terms`;
anything it understood but can't act on (an age, a platform we don't support) is listed in `notes`.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

PLATFORM_WORDS = {
    'instagram': 'instagram', 'insta': 'instagram', 'ig': 'instagram',
    'tiktok': 'tiktok', 'youtube': 'youtube', 'yt': 'youtube', 'linkedin': 'linkedin',
    'github': 'github', 'twitch': 'twitch', 'pinterest': 'pinterest', 'linktree': 'linktree',
    'bluesky': 'bluesky', 'bsky': 'bluesky', 'twitter': 'twitter',
}
DEFAULT_PLATFORMS = ['instagram', 'tiktok', 'youtube']

# ---- numbers ---------------------------------------------------------------

_NUM = r'(\d[\d,]{0,14}(?:\.\d{1,6})?)\s*(k|m|thousand|million|mil)?(?![^\W_])'
_MAX_WORDS = (r'no more than|not more than|under|less than|fewer than|lower than|smaller than|below|'
              r'max(?:imum)?(?: of)?|at most|up to|<=?')
_MIN_WORDS = (r'no less than|no fewer than|not less than|not fewer than|over|more than|greater than|above|'
              r'at least|min(?:imum)?(?: of)?|>=?')
_ABOUT_WORDS = r'about|around|roughly|approximately|approx\.?|~'
_MAX_AFTER = r'or (?:less|fewer|under|below)|and (?:under|below)|max(?:imum)?\b'
_MIN_AFTER = r'\+|plus\b|or (?:more|above|higher|over|greater)|and (?:up|above|over)|min(?:imum)?\b'
_AFTER = rf'(?:{_MAX_AFTER}|{_MIN_AFTER})(?!\s*[$€£₹]?\d)'   # not the "and under" of "and under 30"
_UNIT = r'(?:followers?|subscribers?|subs|following|audience)\b'
_PLATFORM = '|'.join(sorted(PLATFORM_WORDS, key=len, reverse=True))
# quantities that are not an audience size
_OTHER_UNIT = (r'(?:years?|yrs?|y/?o|employees|staff|km|kms|kilomet(?:er|re)s?|miles?|usd|dollars|euros|rupees|'
               r'(?:in |of )?(?:revenue|sales|funding|mrr|arr)|views|likes|posts|videos|customers|clients|reviews|'
               r'stars|repos|repositories|%)(?!\w)(?:[ -](?:old|of age|of experience|experience)\b)?')

_CLAUSE = re.compile(
    rf'(?P<unit_before>\b{_UNIT}\s+(?:count\s+)?(?:of\s+)?)?'
    rf'(?P<age>\bage[ds]?\s+)?'
    rf'(?:(?<![\w.])(?:(?P<max>{_MAX_WORDS})|(?P<min>{_MIN_WORDS})|(?P<about>{_ABOUT_WORDS})|'
    rf'(?P<between>between|from)|(?P<has>with|has|have|having))\s*)?'
    rf'(?P<money>[$€£₹]\s*)?(?<![\w.]){_NUM}'
    rf'(?:\s*(?:and|to|-|–|—)\s*[$€£₹]?{_NUM})?'
    rf'\s*(?P<after>{_AFTER})?'
    rf'(?:\s*(?P<unit>(?:(?:{_PLATFORM}|real|active|total)\s+)?{_UNIT})|[\s-]*(?P<other>{_OTHER_UNIT}))?'
    rf'\s*(?P<after2>{_AFTER})?', re.I)

_BARE_END = re.compile(r'\s*(?:$|[,.;]|(?:on|in|and|near|from|based|who|that)\b)', re.I)

# ---- places ----------------------------------------------------------------

_LOC_STOP = {'with', 'who', 'that', 'and', 'on', 'having', 'has', 'have', 'over', 'under', 'above', 'below',
             'at', 'for', 'using', 'by', 'from', 'than', 'between', 'more', 'less', 'in', 'near', 'around', 'or',
             'but', 'not', 'without', 'except', 'excluding', 'whose', 'which', 'only', 'via', 'to', 'based',
             'located', 'fewer'}
_NAME_PARTICLES = {'de', 'del', 'della', 'di', 'da', 'do', 'dos', 'das', 'la', 'las', 'le', 'los', 'el',
                   'of', 'upon', 'am', 'an', 'der', 'den', 'al', 'y', 'e'}
# "in X" where X is a subject, a language or a figure of speech, not a place
_NOT_PLACES = set('''tech technology marketing sales finance fintech fashion fitness wellness health healthcare
    beauty estate business ecommerce e-commerce crypto web3 blockchain ai ml saas software design education media
    music film photography gaming sports sport food hospitality travel tourism law legal medicine consulting
    coaching hr recruiting recruitment advertising branding seo content engineering science data learning
    analytics security cybersecurity cooking baking nutrition yoga pilates art arts crafts writing publishing
    journalism politics research psychology therapy parenting construction architecture agriculture farming
    logistics retail insurance investing investment stocks trading startups stem robotics development
    programming coding devops industry space field niche sector person need charge general english spanish hindi
    french german arabic portuguese scratch home house demand common transition public private bulk'''.split())
_NOT_PLACE_STARTS = {'my', 'their', 'his', 'her', 'our', 'your', 'this', 'these', 'those', 'a', 'both', 'all'}
_REGION_CODE = re.compile(r'[A-Z]{2,3}$')

# ---- platforms -------------------------------------------------------------

_PLATFORM_LIST = rf'(?:{_PLATFORM})\b(?:\s*(?:,\s*(?:or|and)?|or|and|&|/)\s*(?:{_PLATFORM})\b)*'
_EXCLUDED = re.compile(rf'\b(?:but\s+)?(?:not\s+(?:(?:on|from|using)\s+)?|except\s+(?:(?:for|on)\s+)?|excluding\s+|'
                       rf'without\s+|no\s+)({_PLATFORM_LIST})', re.I)
_ON_PLATFORMS = re.compile(rf'\b(?:on|from|via|using|across)\s+(?:both\s+)?({_PLATFORM_LIST})', re.I)
_ON_X = re.compile(r'\b(on|from|via|using|except|not)\s+x(?:\.com)?(?![\w.-])', re.I)   # a lone "x" elsewhere is just a letter
_UNSUPPORTED = re.compile(r'\b(?:on|from|via)\s+(facebook|snapchat|threads|reddit)\b(?![\w-])', re.I)
# "linkedin ghostwriters": the platform is what they work on, so it stays in the search words
_PLATFORM_JOB = re.compile(
    rf'\b({_PLATFORM})(?=\s+(?:ads?|seo|shop|growth|marketing|automation|ghostwrit\w*|editors?|managers?|marketers?|'
    rf'experts?|consultants?|coach(?:es)?|strategists?|specialists?|agenc(?:y|ies)|thumbnail\w*|sellers?)\b)', re.I)

_FILLER = {'find', 'me', 'get', 'give', 'show', 'list', 'of', 'a', 'an', 'the', 'some', 'all', 'any',
           'leads', 'lead', 'profiles', 'profile', 'accounts', 'account', 'people', 'who', 'are', 'is',
           'with', 'on', 'for', 'please', 'looking', 'i', 'want', 'need', 'to', 'and', 'that', 'have', 'has',
           'having', 'but', 'followers', 'follower', 'subs', 'subscribers', 'in', 'near', 'from', 'based'}


@dataclass
class SearchPlan:
    terms: str = ''
    location: str = ''
    platforms: List[str] = field(default_factory=lambda: list(DEFAULT_PLATFORMS))
    min_followers: Optional[int] = None
    max_followers: Optional[int] = None
    raw: str = ''
    notes: List[str] = field(default_factory=list)

    def search_text(self) -> str:
        place = re.sub(r'\s+or\s+', ' ', self.location)
        return ' '.join(x for x in (self.terms, place) if x)


def _to_int(num: str, suffix: Optional[str]) -> int:
    mult = {'k': 1_000, 't': 1_000, 'm': 1_000_000}.get((suffix or '')[:1].lower(), 1)
    return int(round(float(num.replace(',', '')) * mult))


@dataclass
class _Clause:
    start: int
    end: int
    text: str
    low: Optional[int]
    high: Optional[int]
    audience: bool       # certainly about followers
    other: bool          # certainly about something else, or too vague to use
    bounded: bool        # has a comparison, so it can join a neighbouring follower clause


def _read_clause(m: 're.Match', text: str) -> Optional[_Clause]:
    g = m.groupdict()
    num1, suf1, num2, suf2 = _numbers(m)
    after = (g['after'] or g['after2'] or '').lower()
    is_max = bool(g['max'] or (after and re.fullmatch(_MAX_AFTER, after)))
    is_min = bool(g['min'] or (after and re.fullmatch(_MIN_AFTER, after)))
    unit = bool(g['unit'] or g['unit_before'])
    foreign = bool(g['other'] or g['money'] or g['age'])

    if num2:
        if suf2 and not suf1 and float(num1.replace(',', '')) < float(num2.replace(',', '')):
            suf1 = suf2                                        # "5-50k" means 5k-50k
        low, high = sorted((_to_int(num1, suf1), _to_int(num2, suf2)))
        cue = bool(suf1 or suf2) or bool(g['between'] and low >= 1000 and not _looks_like_years(num1, num2))
        bounded = bool(g['between'])
    else:
        n = _to_int(num1, suf1)
        low, high = (None, n) if is_max else (n, None)
        if g['about'] and not (is_max or is_min):
            low, high = n // 2, n * 2
        bounded = bool(is_max or is_min or g['about'])
        cue = bounded and bool(suf1 or n >= 1000)
        if g['has'] and suf1 and _BARE_END.match(text, m.end()):
            cue = True

    if foreign and not unit:
        if not (bounded or num2 or g['age']):
            return None                                        # "24 videos": ordinary words
        return _Clause(m.start(), m.end(), m.group(0).strip(), None, None, False, True, True)
    if unit or cue:
        return _Clause(m.start(), m.end(), m.group(0).strip(), low, high, True, False, True)
    if not bounded or re.search(r'\d\s+$', text[:m.start()]):  # "30 under 30" is a title
        return None
    return _Clause(m.start(), m.end(), m.group(0).strip(), low, high, False, True, True)


def _numbers(m: 're.Match') -> Tuple[Optional[str], ...]:
    named = set(m.re.groupindex.values())
    return tuple(m.group(i) for i in range(1, m.re.groups + 1) if i not in named)


def _looks_like_years(*nums: str) -> bool:
    return all(re.fullmatch(r'(?:19|20)\d\d', n) for n in nums)


def _followers(text: str) -> Tuple[Optional[int], Optional[int], str, List[str]]:
    """Returns (min, max, text without the number clauses, notes)."""
    clauses = [c for c in (_read_clause(m, text) for m in _CLAUSE.finditer(text)) if c]
    foreign = re.compile(rf'[$€£₹]|\bage|(?:{_OTHER_UNIT})', re.I)
    for this, other in list(zip(clauses, clauses[1:])) + list(zip(clauses[1:], clauses)):
        # "more than 500 but less than 5000 followers": the unit is said once
        between = text[min(this.end, other.end):max(this.start, other.start)]
        if this.audience or not other.audience or foreign.search(this.text) \
                or not re.fullmatch(r'\s*(?:,|but|and)*\s*', between, re.I):
            continue
        low = this.low if this.low is not None else other.low
        high = this.high if this.high is not None else other.high
        if low is not None and high is not None and low < high:
            this.audience, this.other = True, False

    lows = [c.low for c in clauses if c.audience and c.low is not None]
    highs = [c.high for c in clauses if c.audience and c.high is not None]
    low, high = (max(lows) if lows else None), (min(highs) if highs else None)
    if low is not None and high is not None and low > high:
        low, high = high, low
    notes = [f'"{c.text}" is not a follower count, so it can\'t be checked' for c in clauses if c.other]
    for c in reversed(clauses):
        named = _platform_names(c.text) if c.audience else []      # "5k+ instagram followers"
        text = text[:c.start] + (f' on {named[0]} ' if named else ' ') + text[c.end:]
    return low, high, text, notes


def _bare(token: str) -> str:
    return token.strip('.,;:!?()"“”').lower()


def _is_place(words: List[str]) -> bool:
    low = [_bare(w) for w in words]
    return bool(low) and low[-1] not in _NOT_PLACES and low[0] not in _NOT_PLACE_STARTS


def _read_place(tokens: List[str], i: int) -> Tuple[List[str], int]:
    """Place words starting at tokens[i] -> (words, index after them)."""
    words: List[str] = []
    named = False
    while i < len(tokens) and len(words) < 4:
        token, low = tokens[i], _bare(tokens[i])
        if not low or low in _LOC_STOP or low in PLATFORM_WORDS or low[0].isdigit():
            break
        capital = not low_first(token)
        if words and named and not capital and low not in _NAME_PARTICLES:
            break                                              # "in Austin yoga teachers"
        named = named or capital
        words.append(token.strip('.,;:!?()"“”') if not re.fullmatch(r'(?:\w\.)+\w?', token) else token)
        i += 1
        if token.endswith((',', ';', '.')) and not re.fullmatch(r'(?:\w\.)+|St\.', token):
            break
    return words, i


def low_first(token: str) -> bool:
    """True when the first letter is lower case (scripts without case count as names)."""
    first = next((c for c in token if c.isalpha()), '')
    return first.islower()


def _location(text: str) -> Tuple[str, str, List[str]]:
    """The place in the text. Returns (location, text without it, notes)."""
    tokens, notes = text.split(), []

    for i in range(len(tokens) - 1, -1, -1):                   # the last "in X" is usually the place
        if _bare(tokens[i]) not in ('in', 'near', 'from', 'around') or tokens[i].endswith(','):
            continue
        start = i + 1
        if start < len(tokens) and _bare(tokens[start]) == 'me' and _bare(tokens[i]) in ('near', 'around'):
            notes.append('"near me" needs a place name, such as "near Austin"')
            tokens[i:start + 1] = []
            continue
        if start < len(tokens) and _bare(tokens[start]) == 'the':
            start += 1
        words, end = _read_place(tokens, start)
        if not _is_place(words):
            continue
        place = ' '.join(words)
        if tokens[end - 1].endswith(','):                      # "Berlin, Germany"
            more, more_end = _read_place(tokens, end)
            closes = more_end == len(tokens) or _bare(tokens[more_end]) in _LOC_STOP | set(PLATFORM_WORDS)
            if more and _is_place(more) and closes and (len(more) == 1 or not low_first(more[0])):
                place, end = f"{place}, {' '.join(more)}", more_end
        if end < len(tokens) and _bare(tokens[end]) == 'or':   # "New York City or Boston"
            more, more_end = _read_place(tokens, end + 1)
            if _is_place(more):
                place, end = f"{place} or {' '.join(more)}", more_end
        begin = i - 1 if i and _bare(tokens[i - 1]) in ('based', 'located', 'living') else i
        return place, ' '.join(tokens[:begin] + tokens[end:]), notes

    joined = ' '.join(tokens)
    m = re.search(r'((?:[^\s,]+\s+){0,2}[^\s,]+?)[\s-]based\b', joined, re.I)      # "London based founders"
    if m:
        words = m.group(1).split()
        while words and (low_first(words[0]) or _bare(words[0]) in _FILLER):
            words.pop(0)
        if words and _is_place(words) and not any(low_first(w) for w in words) \
                and not any(_bare(w) in _NOT_PLACES for w in words):
            place = ' '.join(words)
            return place, joined[:m.end(1) - len(place)] + ' ' + joined[m.end():], notes

    m = re.search(r',\s*([^\s,]+(?:\s+[^\s,]+){0,2}?,?\s+([A-Z]{2,3}))(?=\s*$|\s+(?:with|on|who|that)\b)', joined)
    if m and _REGION_CODE.match(m.group(2)) and not low_first(m.group(1)) \
            and not any(_bare(w) in PLATFORM_WORDS for w in m.group(1).split()):   # "yoga coaches, Austin TX"
        return m.group(1), joined[:m.start()] + ' ' + joined[m.end():], notes
    return '', joined, notes


def _platform_names(text: str) -> List[str]:
    found = [PLATFORM_WORDS[w.lower()] for w in re.findall(rf'\b(?:{_PLATFORM})\b', text, re.I)]
    return list(dict.fromkeys(found))


def _platforms(text: str) -> Tuple[List[str], str, List[str]]:
    """Returns (platforms to search, text without the platform phrases, notes)."""
    notes: List[str] = []
    text = _ON_X.sub(r'\1 twitter', text)
    excluded = [p for m in _EXCLUDED.finditer(text) for p in _platform_names(m.group(1))]
    text = _EXCLUDED.sub(' ', text)
    if excluded:
        notes.append(f"{', '.join(excluded)} won't be searched; whether someone also has an account there isn't checked")

    for m in _UNSUPPORTED.finditer(text):
        notes.append(f"{m.group(1)} can't be searched")
    text = _UNSUPPORTED.sub(' ', text)

    wanted = [p for m in _ON_PLATFORMS.finditer(text) for p in _platform_names(m.group(1))]
    text = _ON_PLATFORMS.sub(' ', text)
    jobs = [m.group(1) for m in _PLATFORM_JOB.finditer(text)]
    if not wanted:
        wanted = _platform_names(text)
    elif not jobs:
        wanted += _platform_names(text)
    text = _PLATFORM_JOB.sub(lambda m: '\0' + m.group(1), text)            # mark the ones to keep
    text = re.sub(rf'(?<!\0)\b(?:{_PLATFORM})\b', ' ', text, flags=re.I).replace('\0', '')

    wanted = [p for p in dict.fromkeys(wanted) if p not in excluded]
    if not wanted:
        wanted = [p for p in DEFAULT_PLATFORMS if p not in excluded] \
            or [p for p in dict.fromkeys(PLATFORM_WORDS.values()) if p not in excluded]
    return wanted, text, notes


def parse_query(text: str) -> SearchPlan:
    plan = SearchPlan(raw=unicodedata.normalize('NFC', text).strip())
    plan.min_followers, plan.max_followers, work, number_notes = _followers(plan.raw)
    plan.platforms, work, platform_notes = _platforms(work)
    plan.location, work, place_notes = _location(work)
    plan.notes = number_notes + platform_notes + place_notes

    kept = []
    for token in re.split(r'[\s,;:!?()"“”]+', work):
        token = token.strip(".-–—/'’&|")
        if token and token.lower() not in _FILLER:
            kept.append(token)
    plan.terms = ' '.join(kept)
    return plan
