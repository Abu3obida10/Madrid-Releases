#!/usr/bin/env python3
"""Migration: every published lineup side gets the centre's club id, or an explicit null.

Owner 2026-12-08 (parent): "team_id في ملف التشكيل = id المركز للنادي ... ولو الـmap رجّع ناديين مختلفين،
مايتكتبش". The rule itself lives in lineup_team_ids.py; this is the one-shot pass over the files that are
already on disk, so the fix lands on the published set and not only on the next read.

It keeps the reading source's id as `source_team_id` (nothing is dropped), sets `team_id` to the centre's id
for that side, and withholds the id with `team_id_absent_reason` when the source id is attached to more than
one club. It also reports - and never touches - documents whose teams do not belong to the fixture they are
filed under; moving those is quarantine_orphan_lineups.py's job.

Dry run by default. --write rewrites the files whose ids changed, and only those.
"""
import argparse
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import lineup_team_ids as L  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=os.path.dirname(HERE))
    ap.add_argument('--lineups', default='lineups')
    ap.add_argument('--centre', default='match_center.json')
    ap.add_argument('--write', action='store_true')
    args = ap.parse_args(argv)

    root = os.path.abspath(args.root)
    centre = L.centre_by_key(L.centre_rows_from_repo(root))
    bindings = L.load_bindings(root)
    latin = L.load_latin_names(root)
    paths = sorted(glob.glob(os.path.join(root, args.lineups, '*.json')))
    docs = []
    for p in paths:
        try:
            docs.append((p, L.load_json(p)))
        except (OSError, ValueError):
            continue
    print('documents: %d (centre fixtures: %d)' % (len(docs), len(centre)))
    if not docs:
        return 1

    index, changed = L.apply_all([d for _, d in docs], centre)
    print('corpus index: %d source ids, %d of them attached to more than one club'
          % (len(index), sum(1 for v in index.values() if len(v) > 1)))

    matched = withheld = wrong = outside = 0
    reasons = {}
    wrong_docs = []
    for path, doc in docs:
        row = centre.get(doc.get('match_key'))
        ok, why = L.document_matches_centre(doc, centre, bindings, latin)
        if why == L.NO_CENTRE_MATCH:
            outside += 1
            continue
        if not ok:
            wrong += 1
            wrong_docs.append((os.path.relpath(path, root), doc.get('match_key'), why))
            continue
        for side in L.SIDES:
            s = doc.get(side)
            if not isinstance(s, dict) or not s.get('starters'):
                continue
            if s.get('team_id') in (None, ''):
                withheld += 1
                reasons[s.get('team_id_absent_reason') or 'unknown'] = \
                    reasons.get(s.get('team_id_absent_reason') or 'unknown', 0) + 1
            elif str(s.get('team_id')) == str(row.get(side + '_team_id')):
                matched += 1

    print('sides with an XI: matched the centre %d, withheld %d %s, documents off-fixture %d, '
          'documents outside the centre (untouched) %d'
          % (matched, withheld, reasons or '', wrong, outside))
    for w in wrong_docs:
        print('  off-fixture: %s (%s) %s' % w)
    print('documents whose ids changed: %d' % len(changed))

    if args.write:
        written = 0
        for path, doc in docs:
            if doc.get('match_key') not in changed:
                continue
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(doc, fh, ensure_ascii=False, indent=1)
                fh.write('\n')
            written += 1
        print('wrote %d documents' % written)
    else:
        print('dry run: nothing written (pass --write)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
