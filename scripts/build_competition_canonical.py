#!/usr/bin/env python3
"""One canonical id per competition, so a scope list can name a competition once and every spelling of it matches.

Owner 2026-12-07: the owner is angry that his app shows competitions he does not follow, and the filter that will fix
it keys on a competition. match_center carries 48 distinct competition_ar strings, five of which are spellings of a
competition already in the file (the unification patch lists them), and a filter that matched on the string would show
him nothing for a competition it failed to recognise. That failure is silent, which is why this file exists.

Every string resolves to exactly one id or is listed as unresolved with its reason. Nothing is guessed into an id:
  * the id is the competition's 365scores id when competition_standings.json knows the name, because that is an
    external id the source itself uses, not a slug I invented;
  * a name the unification patch names as a variant resolves to its canonical competition;
  * a name with no standings entry and no recorded variant is unresolved, and says why.

the 34-competition filter landed, match_center went from 1,064 rows to 695 and from 48
competition strings to 24, and this build replaced the whole file with those 24 - it built the registry out of
whatever the centre happened to serve that hour. That is the wrong direction for an identity file. A competition that
has an id recorded here keeps it whether or not the centre serves a fixture for it today, because the match keys
already published point at these ids: dropping one, or renumbering it, breaks every key that names it. So the build
is a union, not a replacement:

    the file that is already committed  ∪  the competitions the centre serves now

and nothing leaves the file as a side effect of a change in a source. An entry leaves only through
data/competition_canonical_retired.json, which names the id, the reason and the date, and the build refuses a
retirement the centre still serves. `retired` in the output is the record of that decision, so a later reader can see
what was removed and why instead of finding a smaller file.

Which of the two put an entry here is a fact about match_center at the moment you ask, and it is deliberately not
stored in the file. Measured on 2026-12-10 between 8d0db62 and ec677ed, two minutes apart: three competitions entered
the centre's window (c365:23, c365:6164 and the friendly matches) and three rows flipped. A flag in a committed
registry would be wrong within the hour and would make `test_the_committed_file_is_current` fail on a clock nobody
controls, so the run reports the split instead - `centre_report()` below, printed by every run - and the file carries
only what stays true: the ids, the spellings, the pinned reasons and the retirements.

Usage: build_competition_canonical.py [--write]
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'competition_canonical.json')
CENTER = os.path.join(ROOT, 'match_center.json')
STANDINGS = os.path.join(ROOT, 'competition_standings.json')
CANONICAL = os.path.join(ROOT, 'data', 'competition_canonical.json')
PATCH = os.path.join(ROOT, 'data', 'competition_name_unification.json')
# the only door an entry leaves by. Kept as its own file rather than a flag on the entry, because a removal is a
# decision about the past - the entry it removes is no longer there to carry the sentence that explains it.
RETIRED = os.path.join(ROOT, 'data', 'competition_canonical_retired.json')
SCHEMA = 'competition-canonical/2'

NAME_ONLY_WHY = ('no standings table names it, so its id is its own Arabic name and nothing external confirms the '
                 'identity. It still keys a scope list; it is listed here so nobody mistakes it for an id the source '
                 'verified')
NAME_ONLY_SOURCE = 'the Arabic name only: no standings table names it'

# A name-only entry whose reason is specific to it. NAME_ONLY_WHY says the identity is unconfirmed; this says what was
# checked and why no id exists, so the next reader does not repeat the search. Only a name that is still name-only in
# the built file belongs here: a reason kept after the entry gets an id describes a state that ended.
NAME_ONLY_REASONS = {
    'الدوري العراقي الدرجة الأولى': (
        '365 does not carry this competition at all, measured 2026-12-10: its Iraq catalogue (countries=114) holds '
        'three competitions and none of them is a first division - 6822 الدوري العراقي is the top flight, 7181 is '
        'كأس العراق and 7270 is كأس السوبر العراقي - and none of the 20 clubs in the ten rows filed under this name '
        'plays in the 18-club table 6822 answers. Three Arabic searches returned no competition (الدوري العراقي '
        'الدرجة الأولى, الدوري العراقي, الدرجة الأولى العراقي), and the club search نفط البصرة returned competitor '
        '11675 with one game in 2025 and mainCompetitionId 7181, the cup'),
}

# Variants settled on 2026-12-07 ("الدوري البرتغالي and الدوري البرتغالي الممتاز are two
# rows for one competition"). The unification patch lists البرتغالي الممتاز as missing from standings, not as a
# duplicate, so the merge is recorded here with its reason rather than inferred from the strings.
OWNER_VARIANTS = [
    {'keys': ['الدوري البرتغالي', 'الدوري البرتغالي الممتاز'], 'canonical': 'الدوري البرتغالي',
     'why': 'one competition under two spellings; البرتغالي الممتاز has no standings table of its own'},
    {'keys': ['الدوري الأمريكي لكرة القدم', 'الدوري الأمريكي'], 'canonical': 'الدوري الأمريكي لكرة القدم',
     'why': 'MLS; the short form has no standings table of its own'},
    {'keys': ['تشامبيونز شيب', 'دوري الدرجة الأولى الإنجليزي', 'الدوري الإنجليزي | الدرجة الأولى',
              'تشامبيون شيب'],
     'canonical': 'دوري الدرجة الأولى الإنجليزي',
     'why': ('the published key must be the name a screen can show, and the feed and '
             'the centre both print دوري الدرجة الأولى الإنجليزي - so that is the survivor and the transliteration is '
             'an alias. owner 2026-12-07: data/competition_alias_table.json rule 5 says تشامبيون شيب owns both centre strings '
             '(دوري الدرجة الأولى الإنجليزي and الدوري الإنجليزي | الدرجة الأولى) and neither is preferred. 12 live '
             'matches carry the pipe spelling, and with no entry here the standings and scorers lookups found nothing '
             'under it while the same competition was served under the other two spellings. 2026-12-10: تشامبيون شيب is '
             'the same competition one letter from the source spelling, and the tables lane links the two by name '
             '(HIS_SPELLING) while the canonical map carried the spelling with no registry record naming it')},
    # The competition-id table (2026-12-08): four spellings on the list are competitions already
    # published under another name. They are aliases, not new keys - the id column of that table names one competition
    # for each pair, and a second key would split one competition's table in two.
    {'keys': ['البطولة المغربية الاحترافية إنوي', 'الدوري المغربي'], 'canonical': 'البطولة المغربية الاحترافية إنوي',
     'why': ('الدوري المغربي is the same competition as البطولة المغربية الاحترافية إنوي - 365 '
             'answers id 557 with that name and 16 rows - so it is an alias, not a new key')},
    {'keys': ['الدوري التركي', 'الدوري التركي الممتاز'], 'canonical': 'الدوري التركي',
     'why': ('one competition under two spellings, 365 id 78, 18 rows; الممتاز is not a second key')},
    {'keys': ['الرابطة الجزائرية المحترفة لكرة القدم', 'الرابطة المحترفة الجزائرية الأولى'],
     'canonical': 'الرابطة الجزائرية المحترفة لكرة القدم',
     'why': ('one competition under two spellings, 365 id 560, 16 rows')},
    {'keys': ['دوري أبطال الخليج', 'دوري أبطال الخليج للأندية'], 'canonical': 'دوري أبطال الخليج',
     'why': ('one competition under two spellings, 365 id 8400, 12 rows in 3 groups; the shorter '
             'spelling is the one his list uses')},
    # The four competitions the same table gave an id to are spelled differently by 365 and by his list. Recording the
    # source's own spelling as an alias is what lets a lane that reads a 365 name resolve it back to this one entry.
    {'keys': ['الدوري السوداني الممتاز', 'الدوري السوداني'], 'canonical': 'الدوري السوداني الممتاز',
     'why': '365 answers id 5481 as الدوري السوداني; his list writes الممتاز'},
    {'keys': ['الدوري الكرواتي الممتاز', 'الدوري الكرواتي - الدرجة الأولى'], 'canonical': 'الدوري الكرواتي الممتاز',
     'why': '365 answers id 158 as الدوري الكرواتي - الدرجة الأولى; his list writes الممتاز'},
    # The Argentine top flight: 365 answers id 72 as الدوري الأرجنتيني الممتاز in its own competition record and
    # its standings response (measured 2026-12-12, slug liga-profesional, countryId 10, 30 rows in two groups), while
    # the feed and his list spell it دوري الدرجة الأولى الأرجنتيني. The source's spelling is an alias, not a second
    # key: without it the second spelling published as unreachable with no rows while its table was one request away.
    {'keys': ['دوري الدرجة الأولى الأرجنتيني', 'الدوري الأرجنتيني الممتاز'],
     'canonical': 'دوري الدرجة الأولى الأرجنتيني',
     'why': ('365 answers id 72 as الدوري الأرجنتيني الممتاز; the feed writes دوري الدرجة الأولى الأرجنتيني, so the '
             'source spelling is an alias of the same competition')},
    {'keys': ['دوري السوبر الدنماركي', 'الدوري الدنماركي الممتاز'], 'canonical': 'دوري السوبر الدنماركي',
     'why': '365 answers id 119 as الدوري الدنماركي الممتاز; his list writes دوري السوبر الدنماركي'},
    # 2026-12-10: two names on the followed list are one competition. 365 answers id 7808 with كأس الرابطة المصرية,
    # and all eleven كأس عاصمة مصر fixtures in data/filgoal_match_pages.json carry the same kickoff minute in that
    # competition's game list, so the second name is an alias of the record that already holds the id.
    {'keys': ['كأس الرابطة المصرية', 'كأس عاصمة مصر'], 'canonical': 'كأس الرابطة المصرية',
     'why': ('one competition under two names, both on the followed list: 365 answers id 7808 as كأس الرابطة '
             'المصرية, and its game list carries the same kickoff minute for all eleven fixtures '
             'data/filgoal_match_pages.json files under كأس عاصمة مصر')},
    # 2026-12-10: two more names on the followed list are competitions 365 answers under a spelling of its own. Each
    # has two witnesses that are not the name: 365's game list carries the same kickoff minute for the fixture the feed
    # files under the second spelling, and a second record in this repo names the same 365 competition. The Arabic name
    # on the list stays canonical in both, because it is the name a screen shows and the id already published under it,
    # and this file refuses to retire an entry the centre still serves.
    {'keys': ['كأس السوبر الإماراتي', 'كأس سوبر إعمار'], 'canonical': 'كأس السوبر الإماراتي',
     'why': ('one competition under two names, two witnesses: 365 answers id 5447 as كأس سوبر إعمار (nameForURL '
             'emaar-super-cup, country 124 الإمارات) and its game list carries العين × شباب الاهلي at '
             '2026-11-29T17:45+02:00, the same kickoff minute as the fixture the feed files under كأس السوبر '
             'الإماراتي (2026-11-29T15:45:00Z); and ys_365_crosswalk.json pairs[85] and [86] already record '
             'c365_competition 5447 for that same match key 2026-11-29|15:45|ys:102117|ys:102119')},
    {'keys': ['كأس الإنتركونتيننتال للأندية', 'كأس إنتركونتيننتال'], 'canonical': 'كأس الإنتركونتيننتال للأندية',
     'why': ('one competition under two names, two witnesses: 365 answers id 8268 as كأس إنتركونتيننتال with '
             'nameForURL fifa-intercontinental-cup (country 54, دولي) and its game list carries بالميراس × تولوكا at '
             '2026-12-09T19:00+02:00, the same kickoff minute as the fixture the feed files under كأس '
             'الإنتركونتيننتال للأندية (2026-12-09T17:00:00Z); and the rest of that game list is the FIFA '
             'Intercontinental Cup own set - Cruz Azul/Flamengo, Flamengo/Pyramids, the Paris/Flamengo final on '
             '2025-12-17, Al Ahly/Auckland, Sundowns/Al Ahly and Palmeiras/Sundowns on 2026-12-12 - which no other '
             'competition 365 carries has')},
    # 2026-12-10: the Egyptian league is published as الدوري المصري by the centre and carried as دوري ORA on the
    # followed list, and the scorers and the standings file both key on the second spelling. Without a record here
    # that link lived only in data/competition_alias_table.json and in the canonical map's carried spellings.
    {'keys': ['الدوري المصري', 'دوري ORA'], 'canonical': 'الدوري المصري',
     'why': ('365 answers id 552 as الدوري المصري, and دوري ORA is the spelling the followed list carries for it - '
             'data/competition_alias_table.json maps the centre string to it with 38 rows - so the scorers and the '
             'standings file key on a name the registry did not name')},
]


# Competitions followed here that the centre does not serve, so the centre-string loop can never create them.
# Without an entry here their spellings resolve to nothing and a scorer table stays no_source - silently, which is
# the failure this file exists to prevent. The id is never written here: it comes from data/competition_ids_verified.json
# where it was checked against 365's own competition record, and the build fails if a pinned name has no id there.
# Each entry carries the reason it is pinned and the date, so a later reader can check whether it is still true.
PINNED_COMPETITIONS = [
    {'name_ar': 'دوري الأمم الأوروبية',
     'aliases': ['دوري الأمم الأوروبية - المستوى A', 'دوري الأمم الأوروبية - المستوى B',
                 'دوري الأمم الأوروبية - المستوى C', 'دوري الأمم الأوروبية - المستوى D'],
     'reason': ('the competition is in his followed list and the scorers file serves its four '
                'levels under these spellings, but match_center never carries them, so the centre loop cannot create the '
                'entry and the four level tables stay no_source. Id 7016 was checked against 365 own competition record '
                'and its standings (54 rows in one stage, 14 groups).'),
     'at': '2026-12-07'},
    {'name_ar': 'تصفيات كأس أمم أفريقيا',
     'aliases': ['تصفيات كأس الأمم الأفريقية'],
     'reason': ('one competition under two spellings (365 writes إفريقيا, his list writes '
                'الأفريقية), in his followed list, and match_center never carries either spelling. The canonical name is '
                'the one the source writes and the one competition_standings.json and competition_ids_verified.json both '
                'hold. Id 588 was checked against 365 own competition record (54 rows, 12 groups).'),
     'at': '2026-12-07'},
]


def load(path, default=None):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except Exception:                      # noqa: BLE001
        return default


def entry(name, aliases=None, c365_id=None, identity_source=None, alias_note=None):
    """One row of the registry, in the shape the file has carried since schema 1."""
    return {'name_ar': name,
            'aliases': [a for a in (aliases or []) if a and a != name],
            'c365_id': c365_id,
            'id': 'c365:%s' % c365_id if c365_id else 'name:' + name,
            'identity_source': identity_source or ('365scores standings id' if c365_id else NAME_ONLY_SOURCE),
            'alias_note': alias_note}


def known_aliases():
    """Every name the committed registry already holds, mapped to the name it is an alias of.

    A competition we have recorded under one name and listed a second spelling for is one competition. Reading the
    record we already have is the whole point of keeping it.
    """
    out = {}
    try:
        entries = (load(CANONICAL, {}) or {}).get('competitions') or []
    except (OSError, ValueError):
        return out
    for e in entries:
        name = e.get('name_ar')
        if not name:
            continue
        out.setdefault(name, name)
        for a in e.get('aliases') or []:
            if a:
                out.setdefault(a, name)
    return out


def retirements():
    """The recorded removals, each one a decision with its reason and its date."""
    doc = load(RETIRED, {}) or {}
    return [r for r in (doc.get('retired') or []) if isinstance(r, dict)]


def fold_alias_twins(comps, alias):
    """Fold an entry the registry already holds under a declared alias into the entry that answers for it.

    Declaring الدوري البحريني الممتاز an alias of الدوري البحريني still published two
    entries - the one carrying 365 id 5479 and a name-only twin - so the same string resolved to two ids. This registry
    exists so a scope filter can name a competition once, and two ids behind one name is the failure it is meant to
    prevent, silently. The fold is the fix, and its limits are the point:

      * the id moves only when the surviving entry has none, so a fold can never write over a checked id;
      * when both entries carry an id and the ids differ, the fold refuses. Two different verified ids for one
        competition is a fact someone has to look at, and a cleanup tool is the last place that should pick one.
    """
    folded = []
    for k, canon in list(alias.items()):
        dup = comps.get(k)
        target = comps.get(canon)
        if not dup or not target or k == canon:
            continue
        if dup.get('c365_id') and target.get('c365_id') and str(dup['c365_id']) != str(target['c365_id']):
            raise ValueError(
                'alias fold %r -> %r would merge two different verified ids (%s and %s); refusing to pick one'
                % (k, canon, dup['c365_id'], target['c365_id']))
        for a in [k] + list(dup.get('aliases') or []):
            if a != canon and a not in target['aliases']:
                target['aliases'].append(a)
        if not target.get('c365_id') and dup.get('c365_id'):
            target['c365_id'], target['id'] = dup['c365_id'], dup['id']
        comps.pop(k, None)
        folded.append(k)
    return folded


def build():
    strings = sorted({m.get('competition_ar') for m in (load(CENTER, {}) or {}).get('matches') or []
                      if m.get('competition_ar')})
    centre = set(strings)
    standings = (load(STANDINGS, {}) or {}).get('competitions') or {}
    patch = load(PATCH, {}) or {}
    groups = list(patch.get('duplicate_groups') or []) + OWNER_VARIANTS
    alias = {}                             # string -> canonical string
    why = {}
    group_keys = {}                        # canonical -> every spelling the registry declares for it
    for g in groups:
        for k in g.get('keys') or []:
            if k != g.get('canonical'):
                alias[k] = g['canonical']
                why[k] = g.get('why') or 'listed as a spelling of %s' % g['canonical']
                group_keys.setdefault(g['canonical'], []).append(k)
    _decided = {g.get('canonical') for g in groups if g.get('canonical')}

    # The committed registry is the base, not the output. A competition that carries an id here keeps it when the
    # centre stops serving a fixture for it: the match keys already published point at that id, and an id that
    # disappears takes those keys with it.
    comps, spelling = {}, {}               # name_ar -> entry, spelling -> the name that answers for it
    for e in (load(OUT, {}) or {}).get('competitions') or []:
        name = e.get('name_ar')
        if not name or name in comps:
            continue
        e2 = entry(name, e.get('aliases'), e.get('c365_id'), e.get('identity_source'), e.get('alias_note'))
        if e.get('id') and not e.get('c365_id'):
            e2['id'] = e['id']             # a name-only id is the name itself; keep whatever was recorded
        if e.get('pinned'):
            e2['pinned'] = e['pinned']
        comps[name] = e2
        spelling.setdefault(name, name)
        for a in e2['aliases']:
            spelling.setdefault(a, name)

    # a name is not new until the entries we already hold say so. The alias list exists
    # so a second spelling resolves to the first entry; a matcher that never consults it makes the alias decorative,
    # and a renamed competition then appears twice - once under each spelling - which nobody notices until someone
    # counts. The groups above win over this, so an explicit decision still beats a recorded alias.
    # a name the groups above just decided is the canonical one must not be read
    # back as an alias of the old name from the committed registry - that is how a rejected spelling survived its own
    # fix. The groups are the decision; the registry only fills in what they do not name.
    for k, canon in alias.items():
        owner = spelling.get(k)
        if owner and owner != canon and k in (comps.get(owner) or {}).get('aliases', []):
            comps[owner]['aliases'].remove(k)
        spelling[k] = canon

    fold_alias_twins(comps, alias)

    for s in strings:
        canon = s if s in comps else spelling.get(s, s)
        target = comps.get(canon)
        if target is None:
            sid = (standings.get(canon) or {}).get('competition_id')
            target = entry(canon, [s] if s != canon else [], sid,
                           None if sid else NAME_ONLY_SOURCE, why.get(s))
            comps[canon] = target
        if s != target['name_ar'] and s not in target['aliases']:
            target['aliases'].append(s)
        spelling[s] = target['name_ar']
        # a spelling the registry declares is an alias of a competition stays an alias even when
        # no fixture in today's centre carries it - otherwise the English name of a renamed competition is dropped
        # from the registry the first time a build runs without it, and the next source that spells it that way
        # creates a second entry.
        for k in group_keys.get(target['name_ar'], []):
            if k != target['name_ar'] and k not in target['aliases']:
                target['aliases'].append(k)
    # 2026-12-10: that loop reaches an entry only through a centre string, so a competition the centre serves under
    # neither spelling kept the spellings the registry declares for it only by luck - كأس السوبر الإماراتي and
    # كأس الإنتركونتيننتال للأندية carry fixtures in match_channels and no competition_ar in the centre, and their
    # declared second spellings were dropped. The decision stands on its own: a declared spelling is an alias whether
    # or not the centre happens to carry a fixture for it today.
    for _canon, _keys in group_keys.items():
        _target = comps.get(_canon)
        if _target is None:
            continue
        for _k in _keys:
            if _k != _canon and _k not in _target['aliases']:
                _target['aliases'].append(_k)
    # a competition he follows can be absent from the centre entirely. The centre-string
    # loop above cannot create it, so a spelling the scorers lane serves would resolve to nothing. Pinned entries are
    # merged here, before the id assignment, so their ids still come from the verified file and nothing is guessed.
    for pin in PINNED_COMPETITIONS:
        canon = pin['name_ar']
        e = comps.get(canon)
        if e is None:
            e = entry(canon)
            comps[canon] = e
        for a in pin.get('aliases') or []:
            if a != canon and a not in e['aliases']:
                e['aliases'].append(a)
        e['pinned'] = {'reason': pin['reason'], 'at': pin['at']}

    # the alias target itself may have no standings entry while its variant does
    for name, e in comps.items():
        # this branch tested e['id'], which is always set ('name:...' when there is no standings
        # row), so a competition served under a new name could never borrow the id its alias already holds. The
        # question is whether a 365scores id was found, not whether the id string exists.
        if not e.get('c365_id'):
            for a in [e['name_ar']] + list(e['aliases']):
                sid = (standings.get(a) or {}).get('competition_id')
                if sid:
                    e['c365_id'], e['id'] = sid, 'c365:%s' % sid
                    # this branch gave the entry a standings id and left identity_source
                    # saying no standings table names it, so c365:627 carried a table's id while claiming it had none.
                    # An id and the sentence that explains where it came from are set together or not at all.
                    e['identity_source'] = '365scores standings id'
                    break
    # a name-only competition gets an id only from the hand-verified file, where each id was checked
    # against 365's own competition record and standings response for that id. A competition absent from it stays
    # name-only and stays in `unresolved`, so a missing id never turns into a guess by name similarity.
    try:
        _ver = json.load(open(os.path.join(ROOT, 'data', 'competition_ids_verified.json'), encoding='utf-8'))
    except (IOError, OSError, ValueError):
        _ver = {}
    _by_name = {e['feed_name']: e for e in (_ver.get('entries') or [])}
    for _e in comps.values():
        _v = _by_name.get(_e['name_ar'])
        # a pinned competition takes its id from the hand-verified file even when the
        # standings registry also names one, because that is the record where someone checked 365's own competition
        # page, and the entry has to say so rather than look like a table match.
        if _v and (not _e.get('c365_id') or _e.get('pinned')):
            _e['c365_id'] = str(_v['competition_id'])
            _e['id'] = 'c365:%s' % _e['c365_id']
            # the sentence carries the date the id was checked, read from the entry (or the file)
            # rather than frozen in the code - a row verified today must not claim it was verified on 12-07.
            _when = (_v.get('verified_at') or _ver.get('verified_at') or '2026-12-07T00:00:00Z')[:10]
            _e['identity_source'] = '365scores id verified by hand %s against 365 own competition record' % _when
    # a pinned competition with no id in the verified file would sit in the file as a
    # name-only entry that no source confirmed, which is the one thing this file must never do. Fail the build instead.
    _noid = [e['name_ar'] for e in comps.values() if e.get('pinned') and not e.get('c365_id')]
    if _noid:
        raise ValueError('pinned competition with no verified id in data/competition_ids_verified.json: %s' % ', '.join(_noid))

    # a rebuild must never silently overwrite something a human checked. A competition whose
    # identity_source was verified by hand keeps that wording even once a standings table starts naming an id for it,
    # because the generic string would erase the only record that someone looked at the source.
    try:
        _prev = {e.get('id'): e for e in (json.load(open(OUT, encoding='utf-8')).get('competitions') or [])}
    except (IOError, OSError, ValueError):
        _prev = {}
    for _e in comps.values():
        _hand = ((_prev.get(_e.get('id')) or {}).get('identity_source') or '')
        if _hand.startswith('365scores id verified by hand'):
            _e['identity_source'] = _hand

    # Removal is a decision with a reason, not a side effect of a source that stopped carrying a competition.
    retired = []
    for r in retirements():
        rid = str(r.get('id') or '').strip()
        rname = str(r.get('name_ar') or '').strip()
        reason = str(r.get('reason') or '').strip()
        at = str(r.get('at') or '').strip()
        if not reason or not at:
            raise ValueError('a retirement has to say why it happened and when: %s' % (rid or rname or r))
        victim = rid if rid in comps else (rname if rname in comps else None)
        if victim is None:
            retired.append({'id': rid, 'name_ar': rname, 'reason': reason, 'at': at,
                            'state': 'not in the file: the removal already happened'})
            continue
        e = comps[victim]
        served = [s for s in [e['name_ar']] + e['aliases'] if s in centre]
        if served:
            raise ValueError('retirement %s is refused: the centre still serves %s'
                             % (e['id'], ', '.join(served)))
        del comps[victim]
        for s in [e['name_ar']] + e['aliases']:
            spelling.pop(s, None)
        retired.append({'id': e['id'], 'name_ar': e['name_ar'], 'aliases': e['aliases'],
                        'reason': reason, 'at': at, 'state': 'removed'})

    unresolved = [{'string': e['name_ar'], 'id': e['id'],
                   'why': ' '.join(x for x in (NAME_ONLY_WHY, NAME_ONLY_REASONS.get(e['name_ar'])) if x)}
                  for e in comps.values() if not e.get('c365_id')]
    entries = sorted(comps.values(), key=lambda e: (e['id'].startswith('name:'), e['name_ar']))
    return {'schema': SCHEMA,
            'note': ('One id per competition. Every competition_ar in match_center resolves to exactly one entry here '
                     'or appears in `unresolved` with the reason. A scope list keys on `id`; `aliases` are the '
                     'spellings that mean the same competition. The file is the union of the registry it already held '
                     'and the competitions the centre serves now: a competition that carries an id keeps it when the '
                     'centre stops carrying its fixtures, so the match keys that name that id keep resolving. Which '
                     'competitions the centre serves at this moment is not recorded here on purpose - it changes '
                     'within minutes, and a flag for it in a committed file is a value that goes stale without anyone '
                     'touching it. The build prints that split on every run and `centre_report()` answers it; '
                     'counts.competitions counts the ids, counts.spellings counts every name and alias the file '
                     'answers to, and counts.retired counts the recorded removals. `pinned` marks a competition the '
                     'centre does not serve but he follows, kept with the reason and the date it was pinned. '
                     '`retired` is the recorded removal of an entry: nothing else takes one out of the file, and each '
                     'removal carries why it happened and when.'),
            'counts': {'competitions': len(entries),
                       'spellings': sum(1 + len(e['aliases']) for e in entries),
                       'with_c365_id': sum(1 for e in entries if e.get('c365_id')),
                       'name_only': len(unresolved),
                       'pinned': sum(1 for e in entries if e.get('pinned')),
                       'retired': len(retired)},
            'competitions': entries, 'unresolved': unresolved, 'retired': retired}


def centre_report(doc=None):
    """What the centre serves right now: a report about this run, never a field in the file.

    Kept apart from build() because the two have different lifetimes. The registry is a decision and stays; which
    competitions have a fixture in the centre's window today is a measurement that changes within minutes - on
    2026-12-10 three competitions entered the window between 8d0db62 and ec677ed.
    """
    doc = doc if doc is not None else build()
    strings = sorted({m.get('competition_ar') for m in (load(CENTER, {}) or {}).get('matches') or []
                      if m.get('competition_ar')})
    centre = set(strings)
    served, kept = [], []
    for e in doc['competitions']:
        (served if centre & set([e['name_ar']] + e['aliases']) else kept).append(e)
    return {'strings': len(strings), 'competitions': len(doc['competitions']),
            'served_by_centre': len(served), 'kept_without_matches': len(kept),
            'served': [e['id'] for e in served], 'kept': [e['id'] for e in kept]}


def main(argv):
    doc = build()
    report = centre_report(doc)
    print('competitions: %d (%d served by the centre, %d kept from the registry), %d centre strings, '
          '%d with a 365scores id, %d name-only, %d retired'
          % (doc['counts']['competitions'], report['served_by_centre'], report['kept_without_matches'],
             report['strings'], doc['counts']['with_c365_id'], doc['counts']['name_only'],
             doc['counts']['retired']))
    for e in doc['competitions']:
        if e.get('pinned'):
            print('  PINNED    %-10s %s' % (e['id'], e['name_ar']))
    for e in doc['competitions']:
        if e['aliases']:
            print('  %-10s %s  <= %s' % (e['id'], e['name_ar'], ', '.join(e['aliases'])))
    for e in doc['competitions']:
        if e['id'] in report['kept']:
            print('  KEPT      %-10s %s' % (e['id'], e['name_ar']))
    for u in doc['unresolved']:
        print('  NAME-ONLY %s' % u['string'])
    for r in doc['retired']:
        print('  RETIRED   %-10s %s (%s)' % (r['id'], r.get('name_ar'), r['state']))
    if '--write' in argv:
        with open(OUT, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
            f.write('\n')
        print('written %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
