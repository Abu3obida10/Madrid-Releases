#!/usr/bin/env python3
"""Move lineup files that belong to a different fixture out of `lineups/`, and keep the reason.

Owner 2026-12-08 (parent), on the four files the reviewer's measurement uncovered: the index points at the
right file for those keys, so the app never showed them, but a lineup document for Pescara x Mantova sitting
under a مالي تحت 17 x السنغال تحت 17 key is one glob away from being served. "متمسحهاش - اعزلها، وامنع
تكرارها": they move to lineups_orphan/ with orphan_reason.json, so nothing that walks `lineups/` can pick
them up and the files are still there if anyone needs them back.

A document is moved only when the centre carries its match_key AND the teams do not meet the centre's names
for that fixture. A key the centre does not carry is left alone and listed as unverifiable: an absent fixture
is not evidence of a wrong lineup.

Dry run by default. --write performs the move.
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

REASONS = 'orphan_reason.json'


def side_names(doc, side):
    s = doc.get(side) or {}
    return {'name_ar': s.get('team_name_ar'), 'name_latin': s.get('team_name_latin'),
            'source_team_id': L.source_id(s), 'team_id': s.get('team_id')}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=os.path.dirname(HERE))
    ap.add_argument('--lineups', default='lineups')
    ap.add_argument('--dest', default='lineups_orphan')
    ap.add_argument('--centre', default='match_center.json')
    ap.add_argument('--write', action='store_true')
    args = ap.parse_args(argv)

    root = os.path.abspath(args.root)
    centre = L.centre_by_key(L.centre_rows_from_repo(root))
    bindings = L.load_bindings(root)
    latin = L.load_latin_names(root)
    paths = sorted(glob.glob(os.path.join(root, args.lineups, '*.json')))
    moved, unverifiable = [], []
    for path in paths:
        try:
            doc = L.load_json(path)
        except (OSError, ValueError):
            continue
        ok, why = L.document_matches_centre(doc, centre, bindings, latin)
        if ok:
            continue
        row = centre.get(doc.get('match_key')) or {}
        entry = {
            'file': os.path.relpath(path, root),
            'match_key': doc.get('match_key'),
            'reason': why,
            'fotmob_match_id': doc.get('fotmob_match_id'),
            'read_at_utc': doc.get('read_at_utc'),
            'centre_says': {s: row.get('%s_ar' % s) for s in L.SIDES},
            'file_says': {s: side_names(doc, s) for s in L.SIDES},
            'note': ('the centre does not carry this fixture, so the file is left in place: an absent fixture '
                     'is not evidence of a wrong lineup' if why == L.NO_CENTRE_MATCH else
                     'the teams in this file are not the teams the centre names for this match_key'),
        }
        if why == L.NO_CENTRE_MATCH:
            unverifiable.append(entry)
            continue
        moved.append((path, entry))

    print('documents: %d, off-fixture: %d, unverifiable: %d' % (len(paths), len(moved), len(unverifiable)))
    for path, e in moved:
        print('  move %s | %s | centre %s x %s | file %s x %s'
              % (e['file'], e['match_key'], e['centre_says']['home'], e['centre_says']['away'],
                 e['file_says']['home']['name_ar'] or e['file_says']['home']['name_latin'],
                 e['file_says']['away']['name_ar'] or e['file_says']['away']['name_latin']))
    for e in unverifiable:
        print('  keep %s | %s | no centre fixture' % (e['file'], e['match_key']))

    if not args.write:
        print('dry run: nothing moved (pass --write)')
        return 0
    dest = os.path.join(root, args.dest)
    os.makedirs(dest, exist_ok=True)
    reasons_path = os.path.join(dest, REASONS)
    try:
        reasons = L.load_json(reasons_path)
    except (OSError, ValueError):
        reasons = {'note': 'lineup documents moved out of lineups/ because their teams are not the teams the '
                           'centre names for that match_key. Kept, not deleted; nothing under lineups/ globs '
                           'them any more.', 'moved': {}}
    reasons.setdefault('moved', {})
    for path, e in moved:
        target = os.path.join(dest, os.path.basename(path))
        os.replace(path, target)
        reasons['moved'][e['file']] = e
    with open(reasons_path, 'w', encoding='utf-8') as fh:
        json.dump(reasons, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    print('moved %d documents into %s' % (len(moved), args.dest))
    return 0


if __name__ == '__main__':
    sys.exit(main())
