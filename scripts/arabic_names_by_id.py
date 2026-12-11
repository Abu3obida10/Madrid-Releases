#!/usr/bin/env python3
"""An Arabic name linked to a person by id, taken from the page that stated both.

Owner rule 2026-12-11 (parent): "العربي من نفس الصفحة اللي جابت الماتش، مربوط بالـid مش بالاسم المخمّن ... مفيش
تخمين. اسم مش متأكد منه أخطر من اسم ناقص."

What this step does, and what it refuses to do:

* It reads the documents this tree already holds - the lineup lane's rows, the events lane's rows, and a match
  document's star rows - and keeps the ones that carry **an id and an Arabic name on the same row**, i.e. stated by
  the same read of the same page. That pair is a link, not a match: nothing here compares two spellings to decide
  they are the same person, because that comparison is what put Adolf Hutter's Arabic on Albert Riera on 2026-12-11.
* Ids are kept in the space they came from. A FotMob player id and a 365 athlete id are different numbers for
  different people, so an id is only ever matched inside its own space (`fotmob`, `365`); mixing them is how one
  numeric id came back with two Arabic names on 2026-12-11.
* It never builds an Arabic name from a Latin one, and it never picks between two spellings. An id whose rows state
  two different Arabic names is a conflict: it is counted, left out of the table, and its names keep needing Arabic.
* A name with no id-linked Arabic is counted in `names_still_needing_arabic`. That is the number that has to fall,
  and the count is printed with every run.

The counters this prints, in the owner's words:
    names_linked_by_id N · names_still_needing_arabic N · names_guessed 0

`names_guessed` is not a measurement, it is a property of the design: there is no code path here that writes an
Arabic name it was not handed, so the number is zero by construction and a test pins it.
"""
import argparse
import collections
import json
import os
import re
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import arabic_fields  # noqa: E402  which script a value is written in

ARABIC = re.compile('[\u0600-\u06FF]')
TABLE = os.path.join('data', 'arabic_names_by_id.json')
SCHEMA = 'arabic-names-by-id/1'
# The reads that state an id and an Arabic name together. `name_ar_source` is checked where the row carries one:
# a value marked `generated` is a transliteration of the Latin, not something a page stated.
SOURCES = ('lineups rows', 'events rows', 'match_details star rows')


def _read(path):
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


def _arabic(value):
    return isinstance(value, str) and bool(ARABIC.search(value)) and value.strip()


def _fold(value):
    return re.sub(r'\s+', ' ', str(value or '').strip()).casefold()


def harvest(root=None):
    """Every (id, Arabic name, where it was read) the tree already states together."""
    root = root or ROOT
    seen = collections.defaultdict(list)      # ('player', id) -> [(name_ar, source, source_url, read_at)]
    latin = collections.defaultdict(list)     # ('player', id) -> [name_latin]  for the ones with no Arabic

    def take(kind, space, pid, ar, latin_name, source, url, read_at, source_label):
        if not pid:
            return
        key = (kind, space, str(pid))
        if _arabic(ar):
            seen[key].append({'name_ar': ar.strip(), 'source': source, 'source_url': url,
                              'read_at_utc': read_at, 'read': source_label})
        else:
            # the value is Latin (or absent): that is a name still waiting for its Arabic, counted whether it came
            # in the Latin field or in the Arabic one - a Latin spelling under `_ar` is the same missing name.
            waiting = latin_name if isinstance(latin_name, str) and latin_name.strip() else ar
            if isinstance(waiting, str) and waiting.strip():
                latin[key].append(waiting.strip())

    for f in sorted(os.listdir(os.path.join(root, 'lineups')) if os.path.isdir(os.path.join(root, 'lineups')) else []):
        if not f.endswith('.json'):
            continue
        d = _read(os.path.join(root, 'lineups', f))
        for side in ('home', 'away'):
            s = d.get(side) or {}
            for group in ('starters', 'bench'):
                for p in s.get(group) or []:
                    src = p.get('name_ar_source')
                    # a rule-built spelling is not a read: the row's Latin name is what still needs Arabic, and the
                    # transliteration is not carried in as if a page had stated it
                    take('player', 'fotmob', p.get('player_id'), None if src == 'generated' else p.get('name_ar'),
                         p.get('name_latin'),
                         'lineup page', p.get('source_url') or d.get('source_url'), d.get('read_at_utc'),
                         'lineups rows')
    ev_path = os.path.join(root, 'match_events.json')
    if os.path.exists(ev_path):
        ev = _read(ev_path)
        for m in ev.get('matches') or []:
            for e in m.get('events') or []:
                if str(e.get('player_id_source') or '').startswith('365'):
                    take('player', '365', e.get('player_id'), e.get('player_ar'), None,
                         e.get('source') or '365scores', None, m.get('read_at_utc'), 'events rows')
                take('player', '365', e.get('player_out_id'), e.get('player_out_ar'), None,
                     e.get('source') or '365scores', None, m.get('read_at_utc'), 'events rows')
    md_dir = os.path.join(root, 'match_details')
    if os.path.isdir(md_dir):
        for f in sorted(os.listdir(md_dir)):
            if not f.endswith('.json'):
                continue
            d = _read(os.path.join(md_dir, f))
            for side in ('home', 'away'):
                for s in ((d.get('players') or {}).get(side) or {}).get('stars') or []:
                    src = (s.get('provenance') or {}).get('name_ar') or {}
                    take('player', 'fotmob', s.get('player_id'), s.get('name_ar'), s.get('name_latin'),
                         src.get('source') or 'team block', src.get('source_url'), src.get('read_at_utc'),
                         'match_details star rows')
    return seen, latin


def build_table(root=None):
    """The table, plus the counters the owner asked for. Nothing is guessed and nothing is picked between."""
    seen, latin = harvest(root)
    entries, conflicts = {}, []
    for key, rows in seen.items():
        names = collections.Counter(_fold(r['name_ar']) for r in rows)
        if len(names) > 1:
            # two Arabic names for one id: one of the two reads is wrong and this step cannot tell which. Left out
            # and counted, so the name keeps needing Arabic instead of being decided by a majority.
            conflicts.append({'kind': key[0], 'space': key[1], 'id': key[2],
                              'names': sorted({r['name_ar'] for r in rows}),
                              'reads': len(rows)})
            continue
        best = max(rows, key=lambda r: (bool(r.get('source_url')), r.get('read_at_utc') or ''))
        entries['%s:%s:%s' % key] = {'kind': key[0], 'space': key[1], 'id': key[2], 'name_ar': best['name_ar'],
                                  'source': best['source'], 'source_url': best.get('source_url'),
                                  'read_at_utc': best.get('read_at_utc'), 'read': best.get('read'),
                                  'matched_by': 'id'}
    still = sorted({name for key, names in latin.items() if key not in seen for name in names})
    by_space = collections.Counter(e['space'] for e in entries.values())
    counts = {
        'names_linked_by_id': len(entries),
        'linked_by_space': dict(by_space),
        'names_still_needing_arabic': len(still),
        'names_guessed': 0,
        'conflicts': len(conflicts),
        'rows_read': {s: sum(1 for rows in seen.values() for r in rows if r['read'] == s) for s in SOURCES},
    }
    return {'schema': SCHEMA, 'note': ('One Arabic name per id, from a read that stated the id and the name together. '
                                       'No name is built from Latin and no two spellings are decided between: an id '
                                       'with two spellings is a conflict, left out and counted.'),
            'counts': counts, 'conflicts': conflicts, 'entries': entries,
            'names_still_needing_arabic': still[:2000]}


def lookup(pid, kind='player', space='fotmob'):
    """The Arabic name this table states for an id in its own id space, or None. Never a guess."""
    if not pid:
        return None
    path = os.path.join(ROOT, TABLE)
    if not os.path.exists(path):
        return None
    entry = (_read(path).get('entries') or {}).get('%s:%s:%s' % (kind, space, pid))
    return entry.get('name_ar') if entry else None


def report(counts):
    print('names_linked_by_id %d | names_still_needing_arabic %d | names_guessed %d | conflicts %d'
          % (counts['names_linked_by_id'], counts['names_still_needing_arabic'], counts['names_guessed'],
             counts['conflicts']))
    print('rows read: %s' % ', '.join('%s %d' % (k, v) for k, v in counts['rows_read'].items()))
    return counts


def main(argv=None):
    ap = argparse.ArgumentParser(description='Link an Arabic name to a person by id, from the read that stated both.')
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--out', default=os.path.join(ROOT, TABLE))
    ap.add_argument('--dry-run', action='store_true', help='print the counters and write nothing')
    a = ap.parse_args(argv)
    doc = build_table(a.root)
    report(doc['counts'])
    if a.dry_run:
        print('dry run: nothing written')
        return 0
    os.makedirs(os.path.dirname(a.out) or '.', exist_ok=True)
    with open(a.out, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
    print('wrote %s' % a.out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
