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

# Variants the owner's own instruction settled on 2026-12-07 ("الدوري البرتغالي and الدوري البرتغالي الممتاز are two
# rows for one competition"). The unification patch lists البرتغالي الممتاز as missing from standings, not as a
# duplicate, so the merge is recorded here with its reason rather than inferred from the strings.
OWNER_VARIANTS = [
    {'keys': ['الدوري البرتغالي', 'الدوري البرتغالي الممتاز'], 'canonical': 'الدوري البرتغالي',
     'why': 'owner 2026-12-07: one competition under two spellings; البرتغالي الممتاز has no standings table of its own'},
    {'keys': ['الدوري الأمريكي لكرة القدم', 'الدوري الأمريكي'], 'canonical': 'الدوري الأمريكي لكرة القدم',
     'why': 'MLS; the short form has no standings table of its own'},
    {'keys': ['تشامبيونز شيب', 'دوري الدرجة الأولى الإنجليزي', 'الدوري الإنجليزي | الدرجة الأولى'],
     'canonical': 'دوري الدرجة الأولى الإنجليزي',
     'why': ('owner 2026-12-08 (parent 14:16Z): the published key must be the name a screen can show, and the feed and '
             'the centre both print دوري الدرجة الأولى الإنجليزي - so that is the survivor and the transliteration is '
             'an alias. owner 2026-12-07: data/competition_alias_table.json rule 5 says تشامبيون شيب owns both centre strings '
             '(دوري الدرجة الأولى الإنجليزي and الدوري الإنجليزي | الدرجة الأولى) and neither is preferred. 12 live '
             'matches carry the pipe spelling, and with no entry here the standings and scorers lookups found nothing '
             'under it while the same competition was served under the other two spellings')},
    # Owner 2026-12-08 (the competition-id table he settled): four spellings on his list are competitions already
    # published under another name. They are aliases, not new keys - the id column of that table names one competition
    # for each pair, and a second key would split one competition's table in two.
    {'keys': ['البطولة المغربية الاحترافية إنوي', 'الدوري المغربي'], 'canonical': 'البطولة المغربية الاحترافية إنوي',
     'why': ('owner 2026-12-08: الدوري المغربي is the same competition as البطولة المغربية الاحترافية إنوي - 365 '
             'answers id 557 with that name and 16 rows - so it is an alias, not a new key')},
    {'keys': ['الدوري التركي', 'الدوري التركي الممتاز'], 'canonical': 'الدوري التركي',
     'why': ('owner 2026-12-08: one competition under two spellings, 365 id 78, 18 rows; الممتاز is not a second key')},
    {'keys': ['الرابطة الجزائرية المحترفة لكرة القدم', 'الرابطة المحترفة الجزائرية الأولى'],
     'canonical': 'الرابطة الجزائرية المحترفة لكرة القدم',
     'why': ('owner 2026-12-08: one competition under two spellings, 365 id 560, 16 rows')},
    {'keys': ['دوري أبطال الخليج', 'دوري أبطال الخليج للأندية'], 'canonical': 'دوري أبطال الخليج',
     'why': ('owner 2026-12-08: one competition under two spellings, 365 id 8400, 12 rows in 3 groups; the shorter '
             'spelling is the one his list uses')},
    # The four competitions the same table gave an id to are spelled differently by 365 and by his list. Recording the
    # source's own spelling as an alias is what lets a lane that reads a 365 name resolve it back to this one entry.
    {'keys': ['الدوري السوداني الممتاز', 'الدوري السوداني'], 'canonical': 'الدوري السوداني الممتاز',
     'why': 'owner 2026-12-08: 365 answers id 5481 as الدوري السوداني; his list writes الممتاز'},
    {'keys': ['الدوري الكرواتي الممتاز', 'الدوري الكرواتي - الدرجة الأولى'], 'canonical': 'الدوري الكرواتي الممتاز',
     'why': 'owner 2026-12-08: 365 answers id 158 as الدوري الكرواتي - الدرجة الأولى; his list writes الممتاز'},
    {'keys': ['دوري السوبر الدنماركي', 'الدوري الدنماركي الممتاز'], 'canonical': 'دوري السوبر الدنماركي',
     'why': 'owner 2026-12-08: 365 answers id 119 as الدوري الدنماركي الممتاز; his list writes دوري السوبر الدنماركي'},
]


# Competitions the owner follows that the centre does not serve, so the centre-string loop can never create them.
# Without an entry here their spellings resolve to nothing and a scorer table stays no_source - silently, which is
# the failure this file exists to prevent. The id is never written here: it comes from data/competition_ids_verified.json
# where it was checked against 365's own competition record, and the build fails if a pinned name has no id there.
# Each entry carries the reason it is pinned and the date, so a later reader can check whether it is still true.
PINNED_COMPETITIONS = [
    {'name_ar': 'دوري الأمم الأوروبية',
     'aliases': ['دوري الأمم الأوروبية - المستوى A', 'دوري الأمم الأوروبية - المستوى B',
                 'دوري الأمم الأوروبية - المستوى C', 'دوري الأمم الأوروبية - المستوى D'],
     'reason': ('owner 2026-12-07 (parent): the competition is in his followed list and the scorers file serves its four '
                'levels under these spellings, but match_center never carries them, so the centre loop cannot create the '
                'entry and the four level tables stay no_source. Id 7016 was checked against 365 own competition record '
                'and its standings (54 rows in one stage, 14 groups).'),
     'at': '2026-12-07'},
    {'name_ar': 'تصفيات كأس أمم أفريقيا',
     'aliases': ['تصفيات كأس الأمم الأفريقية'],
     'reason': ('owner 2026-12-07 (parent): one competition under two spellings (365 writes إفريقيا, his list writes '
                'الأفريقية), in his followed list, and match_center never carries either spelling. The canonical name is '
                'the one the source writes and the one competition_standings.json and competition_ids_verified.json both '
                'hold. Id 588 was checked against 365 own competition record (54 rows, 12 groups).'),
     'at': '2026-12-07'},
]


def load(path, default=None):
    try:
        return json.load(open(path, encoding='utf-8'))
    except Exception:                      # noqa: BLE001
        return default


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


def build():
    strings = sorted({m.get('competition_ar') for m in (load(CENTER, {}) or {}).get('matches') or []
                      if m.get('competition_ar')})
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
    # Owner 2026-12-07 (parent): a name is not new until the entries we already hold say so. The alias list exists
    # so a second spelling resolves to the first entry; a matcher that never consults it makes the alias decorative,
    # and a renamed competition then appears twice - once under each spelling - which nobody notices until someone
    # counts. The groups above win over this, so an explicit decision still beats a recorded alias.
    # Owner 2026-12-08 (parent 14:16Z): a name the groups above just decided is the canonical one must not be read
    # back as an alias of the old name from the committed registry - that is how a rejected spelling survived its own
    # fix. The groups are the decision; the registry only fills in what they do not name.
    _decided = {g.get('canonical') for g in groups if g.get('canonical')}
    for n, canon in known_aliases().items():
        if n in _decided:
            continue
        alias.setdefault(n, canon)

    comps, unresolved = {}, []
    for s in strings:
        canon = alias.get(s, s)
        if canon in comps:
            if s != canon and s not in comps[canon]['aliases']:
                comps[canon]['aliases'].append(s)
            continue
        sid = (standings.get(canon) or {}).get('competition_id')
        entry = {'name_ar': canon, 'aliases': [s] if s != canon else [],
                 'c365_id': sid, 'id': 'c365:%s' % sid if sid else 'name:' + canon,
                 'identity_source': '365scores standings id' if sid else 'the Arabic name only: no standings table names it',
                 'alias_note': why.get(s)}
        if not sid:
            unresolved.append({'string': s, 'id': 'name:' + canon,
                               'why': 'no standings table names it, so its id is its own Arabic name and nothing '
                                      'external confirms the identity. It still keys a scope list; it is listed here '
                                      'so nobody mistakes it for an id the source verified'})
        # Owner 2026-12-07: a spelling the registry declares is an alias of a competition stays an alias even when
        # no fixture in today's centre carries it - otherwise the English name of a renamed competition is dropped
        # from the registry the first time a build runs without it, and the next source that spells it that way
        # creates a second entry.
        for k in group_keys.get(canon, []):
            if k != canon and k not in entry['aliases']:
                entry['aliases'].append(k)
        comps[canon] = entry
    # Owner 2026-12-07 (parent): a competition he follows can be absent from the centre entirely. The centre-string
    # loop above cannot create it, so a spelling the scorers lane serves would resolve to nothing. Pinned entries are
    # merged here, before the id assignment, so their ids still come from the verified file and nothing is guessed.
    for pin in PINNED_COMPETITIONS:
        canon = pin['name_ar']
        e = comps.get(canon)
        if e is None:
            e = {'name_ar': canon, 'aliases': [], 'c365_id': None, 'id': 'name:' + canon,
                 'identity_source': 'the Arabic name only: no standings table names it', 'alias_note': None}
            comps[canon] = e
        for a in pin.get('aliases') or []:
            if a != canon and a not in e['aliases']:
                e['aliases'].append(a)
        e['pinned'] = {'reason': pin['reason'], 'at': pin['at']}

    # the alias target itself may have no standings entry while its variant does
    for name, e in comps.items():
        # Owner 2026-12-07: this branch tested e['id'], which is always set ('name:...' when there is no standings
        # row), so a competition served under a new name could never borrow the id its alias already holds. The
        # question is whether a 365scores id was found, not whether the id string exists.
        if not e.get('c365_id'):
            for a in [e['name_ar']] + list(e['aliases']):
                sid = (standings.get(a) or {}).get('competition_id')
                if sid:
                    e['c365_id'], e['id'] = sid, 'c365:%s' % sid
                    # Owner 2026-12-07 (parent): this branch gave the entry a standings id and left identity_source
                    # saying no standings table names it, so c365:627 carried a table's id while claiming it had none.
                    # An id and the sentence that explains where it came from are set together or not at all.
                    e['identity_source'] = '365scores standings id'
                    break
    # Owner 2026-12-07: a name-only competition gets an id only from the hand-verified file, where each id was checked
    # against 365's own competition record and standings response for that id. A competition absent from it stays
    # name-only and stays in `unresolved`, so a missing id never turns into a guess by name similarity.
    try:
        _ver = json.load(open(os.path.join(ROOT, 'data', 'competition_ids_verified.json'), encoding='utf-8'))
    except (IOError, OSError, ValueError):
        _ver = {}
    _by_name = {e['feed_name']: e for e in (_ver.get('entries') or [])}
    for _e in comps.values():
        _v = _by_name.get(_e['name_ar'])
        # Owner 2026-12-07 (parent): a pinned competition takes its id from the hand-verified file even when the
        # standings registry also names one, because that is the record where someone checked 365's own competition
        # page, and the entry has to say so rather than look like a table match.
        if _v and (not _e.get('c365_id') or _e.get('pinned')):
            _e['c365_id'] = str(_v['competition_id'])
            _e['id'] = 'c365:%s' % _e['c365_id']
            # Owner 2026-12-08: the sentence carries the date the id was checked, read from the entry (or the file)
            # rather than frozen in the code - a row verified today must not claim it was verified on 12-07.
            _when = (_v.get('verified_at') or _ver.get('verified_at') or '2026-12-07T00:00:00Z')[:10]
            _e['identity_source'] = '365scores id verified by hand %s against 365 own competition record' % _when
    # Owner 2026-12-07 (parent): a pinned competition with no id in the verified file would sit in the file as a
    # name-only entry that no source confirmed, which is the one thing this file must never do. Fail the build instead.
    _noid = [e['name_ar'] for e in comps.values() if e.get('pinned') and not e.get('c365_id')]
    if _noid:
        raise ValueError('pinned competition with no verified id in data/competition_ids_verified.json: %s' % ', '.join(_noid))

    # Owner 2026-12-07: a rebuild must never silently overwrite something a human checked. A competition whose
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
    _resolved = {_e['name_ar'] for _e in comps.values() if _e.get('c365_id')}
    unresolved = [u for u in unresolved
                  if not (u['id'].startswith('name:') and u['id'][5:] in _resolved)]
    comps = sorted(comps.values(), key=lambda e: (e['id'].startswith('name:'), e['name_ar']))
    return {'schema': 'competition-canonical/1',
            'note': ('One id per competition. Every competition_ar in match_center resolves to exactly one entry here '
                     'or appears in `unresolved` with the reason. A scope list keys on `id`; `aliases` are the '
                     'spellings that mean the same competition. `pinned` marks a competition the centre does not serve '
                     'but he follows, kept with the reason and the date it was pinned; counts.pinned says how many of '
                     'these entries the centre never named, so `counts.strings` is not read as the whole file.'),
            'counts': {'strings': len(strings), 'competitions': len(comps), 'with_c365_id': sum(1 for e in comps if e.get('c365_id')),
                       'name_only': len(unresolved), 'pinned': sum(1 for e in comps if e.get('pinned'))},
            'competitions': comps, 'unresolved': unresolved}


def main(argv):
    doc = build()
    print('competitions: %d from %d strings, %d with a 365scores id, %d name-only'
          % (doc['counts']['competitions'], doc['counts']['strings'], doc['counts']['with_c365_id'],
             doc['counts']['name_only']))
    for e in doc['competitions']:
        if e.get('pinned'):
            print('  PINNED    %-10s %s' % (e['id'], e['name_ar']))
    for e in doc['competitions']:
        if e['aliases']:
            print('  %-10s %s  <= %s' % (e['id'], e['name_ar'], ', '.join(e['aliases'])))
    for u in doc['unresolved']:
        print('  NAME-ONLY %s' % u['string'])
    if '--write' in argv:
        with open(OUT, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
            f.write('\n')
        print('written %s' % OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
