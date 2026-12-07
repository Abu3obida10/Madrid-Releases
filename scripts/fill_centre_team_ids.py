#!/usr/bin/env python3
"""Put the source team id on every centre side the live lane left null.

Owner 2026-12-06 04:01Z: the app binds a crest to a team id and to nothing else, so a centre row with a null
`home_team_id` can never show a crest however full team_crests.json is. 154 of 394 rows carried null on both sides.
The id is taken from the row's own canon (`ys:<id>`), which is the source's team id for that side, joined to the
matching channels row by match_key, then legacy_keys, then the canon pair. A name is never turned into an id: a
side whose canon is name-only stays null and is logged.
"""
import collections
import json
import os
import re
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CT = os.path.join(ROOT, 'match_center.json')
CH = os.path.join(ROOT, 'match_channels.json')

# Owner 2026-12-07 07:29Z: a side whose canon carries an id that no page supports must stay null, or the fill draws
# a wrong crest automatically. A row marked canon_suspect is held: the canon it would take the id from is named on
# the row with the reason, and the fill skips that side instead of trusting it.


def norm(s):
    s = unicodedata.normalize('NFKC', s or '').strip().lower()
    s = re.sub(r'[\u064b-\u0652\u0640]', '', s).translate(str.maketrans('أإآىةؤئ', 'ااايهوي'))
    return re.sub(r'[^\w]+', '', s)


def build_index(rows):
    """key -> every channels row that answers to it. A list, not one row.

    The old index kept the first row it saw for a key, so two rows sharing a legacy key silently
    resolved to whichever came first in the file. On 2026-12-07 that shape landed entries on rows they
    were not written for, so the ambiguity is now carried to the caller, which refuses it.
    """
    idx = {}
    for m in rows:
        for k in [m.get('match_key') or ''] + list(m.get('legacy_keys') or []):
            if k:
                idx.setdefault(k, []).append(m)
        c = (m.get('canon') or '').split('|')
        if len(c) == 3:
            idx.setdefault('c|%s|%s' % (c[1], c[2]), []).append(m)
    return idx


def resolve(idx, r):
    """(row, None) or (None, reason). The row's own key wins; a legacy key must be unambiguous."""
    own = idx.get(r.get('match_key') or '') or []
    if len(own) == 1:
        return own[0], None
    if len(own) > 1:
        return None, 'two channels rows carry the same match_key %s' % r.get('match_key')
    seen = {}
    for k in list(r.get('legacy_keys') or []):
        for m in idx.get(k) or []:
            seen[m.get('match_key')] = m
    if len(seen) == 1:
        return list(seen.values())[0], None
    if len(seen) > 1:
        return None, ('a retired key resolves to %d rows (%s); refusing to pick one'
                      % (len(seen), ', '.join(sorted(str(x) for x in list(seen)[:3]))))
    c = (r.get('canon') or '').split('|')
    if len(c) == 3:
        pair = idx.get('c|%s|%s' % (c[1], c[2])) or []
        if len(pair) == 1:
            return pair[0], None
        if len(pair) > 1:
            return None, 'the canon pair matches %d channels rows' % len(pair)
    return None, None


def main(argv):
    root = os.environ.get('REPO_ROOT') or ROOT
    if '--root' in argv:
        root = argv[argv.index('--root') + 1]
    write = '--write' in argv
    only = [argv[i + 1] for i, a in enumerate(argv) if a == '--only']
    ct_path = os.path.join(root, 'match_center.json')
    ch_path = os.path.join(root, 'match_channels.json')
    doc = json.load(open(ct_path, encoding='utf-8'))
    rows = doc.get('matches') or []
    idx = build_index(json.load(open(ch_path, encoding='utf-8')).get('matches') or [])
    filled = 0
    left = collections.Counter()
    still = []
    for r in rows:
        if r.get('home_team_id') and r.get('away_team_id'):
            continue
        if only and not any(k in only for k in [r.get('match_key') or ''] + list(r.get('legacy_keys') or [])):
            continue
        cand, why = resolve(idx, r)
        if cand is None and why:
            left['ambiguous: %s' % why.split(' (')[0]] += 1
            still.append((r.get('home_ar'), r.get('away_ar'), 'both', why))
            continue
        c = (cand.get('canon') or '').split('|') if cand else []
        held = r.get('canon_suspect') or (cand or {}).get('canon_suspect')
        for side, pos in (('home', 1), ('away', 2)):
            if r.get(side + '_team_id'):
                continue
            if held:
                left['canon_suspect: the canon names a club no page supports'] += 1
                still.append((r.get('home_ar'), r.get('away_ar'), side, 'held: %s' % str(held)[:60]))
                continue
            cid = c[pos] if len(c) == 3 else ''
            if cid.startswith('ys:'):
                r[side + '_team_id'] = int(cid[3:])
                r[side + '_team_id_source'] = 'canon ' + cid
                filled += 1
            else:
                r[side + '_team_id_source'] = None
                left['no ys id in canon (%s)' % (cid.split(':')[0] or 'no channels row')] += 1
                still.append((r.get('home_ar'), r.get('away_ar'), side, cid or '-'))
    if not filled:
        print('fill_centre_team_ids: nothing to fill')
        return 0
    if not write:
        print('fill_centre_team_ids: DRY RUN, %d side(s) would be filled from canon; %d left %s'
              % (filled, sum(left.values()), dict(left)))
        for s in still[:12]:
            print('   would leave null: %s x %s (%s, canon %s)' % s)
        print('re-run with --write')
        return 0
    json.dump(doc, open(ct_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    sides = sum(1 for r in rows for s in ('home', 'away') if r.get(s + '_team_id'))
    print('fill_centre_team_ids: %d side(s) filled from canon | %d/%d sides now carry an id | %d left %s'
          % (filled, sides, len(rows) * 2, sum(left.values()), dict(left)))
    for s in still[:10]:
        print('   still null: %s x %s (%s, canon %s)' % s)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
