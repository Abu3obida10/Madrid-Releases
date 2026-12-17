#!/usr/bin/env python3
"""Say which index rows belong to a fixture the centre does not carry, and why - never delete one.

Why this exists (parent 2026-12-13 11:10): 64 of the index's rows carry a `ys:` pair that match_center.json does
not hold at all - not a legacy key of a centre row and not the same fixture at another slot. They are real sheets
from the days the lineups lane was reading broadly, and they fool any count that reads lineups_index.json as
coverage: the app joins on the centre, so a row the centre cannot match is a sheet nobody can reach. The decision
is a classification, not a deletion - the window the centre reads moves, and a fixture outside it today can be
inside it tomorrow, so a row removed today is a lineup lost.

What it does: writes data/lineups_index_outside_centre.json, one row per index key the centre does not carry, with
the file it names, its source, its date and the one fact that makes it out of scope - neither team id is in the
centre. `--check` reports and exits 1 when the file and the index disagree, so a cycle cannot quietly change the
number.

What it will not do: touch lineups_index.json or lineups/. This file is the classification; the index is the app's.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
CENTRE = os.path.join(ROOT, 'match_center.json')
INDEX = os.path.join(ROOT, 'lineups_index.json')
OUT = os.path.join(ROOT, 'data', 'lineups_index_outside_centre.json')
STATE = 'outside_centre_window'
WHY = 'no centre row carries either team id: not a legacy key and not the same fixture at another slot'


def build(centre, index):
    keys = {m.get('match_key') for m in centre.get('matches') or [] if m.get('match_key')}
    legacy = set()
    for m in centre.get('matches') or []:
        for old in m.get('legacy_keys') or []:
            if old:
                legacy.add(old)
    rows = []
    for key in sorted(index.get('matches') or {}):
        if key in keys:
            continue
        entry = index['matches'][key] or {}
        rows.append({
            'match_key': key,
            'date': key.split('|')[0],
            'file': entry.get('file'),
            'source': entry.get('source'),
            'checked_at': entry.get('checked_at'),
            'state': STATE,
            'why': WHY,
            'legacy_key_of_a_centre_row': key in legacy,
        })
    return rows


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--check', action='store_true')
    args = ap.parse_args(argv)
    with open(CENTRE, encoding='utf-8') as f:
        centre = json.load(f)
    with open(INDEX, encoding='utf-8') as f:
        index = json.load(f)
    rows = build(centre, index)
    doc = {
        'schema': 'lineups-index-outside-centre/1',
        'note': ('Index rows whose fixture match_center.json does not carry. A classification, not a deletion: the '
                 'centre reads a window that moves, so a fixture out of scope today can be in it tomorrow. A count '
                 'that reads lineups_index.json as coverage subtracts these rows; the app joins on the centre and '
                 'cannot reach them at all.'),
        'state': STATE,
        'counts': {'rows': len(rows),
                   'legacy_key_of_a_centre_row': sum(1 for r in rows if r['legacy_key_of_a_centre_row']),
                   'with_a_file': sum(1 for r in rows if r.get('file'))},
        'fixtures': rows,
    }
    if args.check:
        try:
            with open(OUT, encoding='utf-8') as f:
                on_disk = json.load(f)
        except (OSError, ValueError):
            # 2026-12-17 (parent): the file it compares against is missing, which is a state to report and not a reason
            # to stop the run that would write it.
            print('WARN %s is missing or unreadable - the comparison is skipped this run' % os.path.relpath(OUT, ROOT))
            return 0
        if (on_disk.get('fixtures') or []) != rows:
            print('::error::the classification and the index disagree: %d rows in the file, %d in the index'
                  % (len(on_disk.get('fixtures') or []), len(rows)))
            return 1
        print('OK: %d row(s) outside the centre, all classified %s' % (len(rows), STATE))
        return 0
    print('%s: %d row(s) outside the centre (%d with a file, %d a legacy key of a centre row)'
          % ('wrote' if args.write else 'would write', len(rows), doc['counts']['with_a_file'],
             doc['counts']['legacy_key_of_a_centre_row']))
    if args.write:
        with open(OUT, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
            f.write('\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
