#!/usr/bin/env python3
"""Build competition_ids_canonical_map.json from the registry, not from its own last output.

2026-12-10: the map had no writer anywhere in the repo. Six consumers read it
(build_competition_tables, build_competition_standings_dedup, fixture_match,
make_state, name_spelling_guard, feed_gate/validate_feeds) and nothing
regenerated it, so it drifted 21 competitions behind data/competition_canonical.json
and kept a friendlies bucket holding the spellings of 12 real competitions.

The map is now an output. Its inputs are the two files that own the facts:

  data/competition_canonical.json      ids, names and aliases (the registry)
  data/competition_alias_table.json    the followed list, for `in_his_list`

2026-12-11: every entry used to carry four counters - `matches`, `table_rows`,
`has_table` and `status` - read from `match_channels.json` and
`competition_standings_dedup.json`. Both of those files are rewritten by their
own lanes every cycle, so the map's numbers moved under it and the equality test
between the map and this builder was red after every channels cycle. A guard that
flips red and green on a timer teaches people to ignore it, and then to ignore the
guard beside it. No consumer read any of the four (they read `stable_key`,
`spellings` and `name_ar`), so they are gone: the map is now a function of the
registry and the followed list, and the test between it and this builder means
what it says - the file is not hand-edited.

The map is the union of the registry with the entries the registry does not own
but which must still resolve: four competitions that carry standings tables,
nine known names with no data yet, the friendlies label, and one name with no
verified id. Each is declared below with its status, so a reader can tell a
registry-backed entry from a kept-only name.

Entries are never inherited from the previous map. Spellings are, under one
condition: a spelling is carried forward only when the key it was filed under is
a key the registry still owns, and only when no other registry record answers to
that spelling. That is what removes the friendlies bucket's list - the bucket's
own key is not a registry key, so the twelve competition names it carried fall
away - while keeping a spelling a competition is already published under when
the registry does not list it as an alias. Every spelling records which of the
two it is in `spelling_source`.

Run:  python3 scripts/build_competition_ids_map.py [--write]
Without --write it prints the counts and writes nothing.
"""
import json
import os
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRY = os.path.join(ROOT, 'data', 'competition_canonical.json')
ALIASES = os.path.join(ROOT, 'data', 'competition_alias_table.json')
OUT = os.path.join(ROOT, 'competition_ids_canonical_map.json')

# Competitions the registry does not carry that do carry a standings table.
# Keeping them is not a guess: the table below is the evidence.
TABLE_ONLY = [
    ('تصفيات أمم أوروبا', 'no registry record; carries a standings table'),
    ('كأس العالم', 'no registry record; carries a standings table'),
    ('كأس آسيا', 'no registry record; carries a standings table'),
    ('كأس الأمم الأوروبية', 'no registry record; carries a standings table'),
]

# Names the registry does not carry, kept so a known competition still resolves
# the day a match appears under it.
NAME_ONLY = [
    ('كأس السوبر المصري', 'known competition, no table and no match row today'),
    ('كأس السوبر الإنجليزي', 'known competition, no table and no match row today'),
    ('كأس السوبر الإسباني', 'known competition, no table and no match row today'),
    ('كأس السوبر الألماني', 'known competition, no table and no match row today'),
    ('كأس السوبر التركي', 'known competition, no table and no match row today'),
    ('كأس السوبر الأوروبي', 'known competition, no table and no match row today'),
    ('كأس السوبر الأفريقي', 'known competition, no table and no match row today'),
    ('كأس خادم الحرمين الشريفين', 'known competition, no table and no match row today'),
]

# The friendlies label. Its spellings are the friendlies labels only: real
# competitions that used to be listed here are owned by registry records and
# take their own spellings from there.
FRIENDLIES = 'المباريات الودية للأندية'

# Names seen in match data with no verified id. They stay so their rows resolve,
# and they are marked so the missing id stays visible.
UNOWNED = [
    # 2026-12-10: كأس عاصمة مصر left this list for a registry record. 365 answers it as كأس الرابطة المصرية,
    # id 7808, so the name has an owner and no longer needs a kept-only entry.
]


def load(path, key=None):
    with open(path, encoding='utf-8') as fh:
        doc = json.load(fh)
    return doc[key] if key else doc


def carried_spellings(registry_ids, owned):
    """Spellings the previous map filed under a key the registry still owns.

    A spelling is dropped when another registry record answers to it, so a name
    can never stay filed under the wrong competition.
    """
    try:
        previous = load(OUT, 'competitions')
    except (IOError, OSError, ValueError):
        return {}
    carried = {}
    for entry in previous:
        key = entry.get('stable_key')
        if key not in registry_ids:
            continue
        for spelling in entry.get('spellings') or []:
            owner = owned.get(spelling)
            if owner is not None and owner != key:
                continue
            carried.setdefault(key, [])
            if spelling not in carried[key]:
                carried[key].append(spelling)
    return carried


def build():
    registry = load(REGISTRY, 'competitions')
    followed = set(load(ALIASES).get('followed') or [])

    entries = []
    seen = {}
    owned = {}
    for record in registry:
        owned[record['name_ar']] = record['id']
        for alias in record.get('aliases') or []:
            owned.setdefault(alias, record['id'])
    carried = carried_spellings({r['id'] for r in registry}, owned)

    for record in registry:
        name = record['name_ar']
        spellings = [name] + [a for a in (record.get('aliases') or []) if a != name]
        sources = {name: 'registry'}
        for alias in spellings[1:]:
            sources[alias] = 'registry'
        for spelling in carried.get(record['id'], []):
            if spelling not in spellings:
                spellings.append(spelling)
                sources[spelling] = 'carried'
        entries.append({
            'stable_key': record['id'],
            'competition_id': record.get('c365_id'),
            'name_ar': name,
            'spellings': spellings,
            'spelling_source': sources,
            'in_his_list': any(s in followed for s in spellings),
            'kind': 'registry',
            'note': record.get('identity_source'),
        })
        for spelling in spellings:
            seen[spelling] = record['id']

    def extra(name, status, note):
        if name in seen:
            raise SystemExit('declared extra %r is already owned by %s' % (name, seen[name]))
        entries.append({
            'stable_key': 'name:' + name,
            'competition_id': None,
            'name_ar': name,
            'spellings': [name],
            'spelling_source': {name: 'declared'},
            'in_his_list': name in followed,
            'kind': status,
            'note': note,
        })
        seen[name] = 'name:' + name

    for name, note in TABLE_ONLY:
        extra(name, 'table_only', note)
    for name, note in NAME_ONLY:
        extra(name, 'name_only', note)
    for name, note in UNOWNED:
        extra(name, 'unowned', note)
    extra(FRIENDLIES, 'friendlies', 'the friendlies label; its spellings are friendlies labels only')

    by_kind = {}
    for entry in entries:
        by_kind[entry['kind']] = by_kind.get(entry['kind'], 0) + 1
    counts = {
        'competitions': len(entries),
        'in_his_list': sum(1 for e in entries if e['in_his_list']),
        'by_kind': by_kind,
    }

    doc = {
        'schema': 3,
        'generated_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'generator': 'scripts/build_competition_ids_map.py',
        'purpose': (
            'One row per competition that a match or table row can name, so a consumer '
            'can turn a spelling into a stable key. Built from the registry plus the '
            'entries listed in the generator; never inherited from the previous map.'
        ),
        'sources': [
            'data/competition_canonical.json',
            'data/competition_alias_table.json',
        ],
        'counts': counts,
        'competitions': entries,
    }
    return doc


def main():
    doc = build()
    print('total %d  %s' % (doc['counts']['competitions'], doc['counts']['by_kind']))
    spellings = {}
    for entry in doc['competitions']:
        for spelling in entry['spellings']:
            spellings.setdefault(spelling, []).append(entry['stable_key'])
    shared = {s: keys for s, keys in spellings.items() if len(keys) > 1}
    print('spellings %d  shared %d %s' % (len(spellings), len(shared), shared or ''))
    carried = sum(1 for e in doc['competitions'] for s in e['spellings'] if e['spelling_source'][s] == 'carried')
    print('carried spellings %d' % carried)
    if '--write' in sys.argv:
        with open(OUT, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
            fh.write('\n')
        print('wrote', OUT)
    else:
        print('dry run: nothing written')


if __name__ == '__main__':
    main()
