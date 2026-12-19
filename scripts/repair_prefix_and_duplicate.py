#!/usr/bin/env python3
# archived in place 2026-12-19: nothing calls this; a test imports it, so it stays where the test finds it. Kept, not deleted. See scripts/README.md.
"""Repair the two rows the measurement named: one key with the wrong source prefix, one duplicate of it.

Owner 2026-12-09 (parent 10:33 and 10:36): «عدد الترميم الأول اللي أنا موافق عليه: صفين مش صف» - the row keyed
`2026-12-06|16:00|fm:1799393|fm:101668` and the `centre_fill` row the filler added beside it for the same fixture.

What it does, and only this:

  1. A row whose key is `fm:` but whose two numbers the centre publishes as `ys:` ids for the same fixture gets the
     key and the canon rewritten to `ys:`. The old key goes to `legacy_keys` so a reader that still holds it resolves.
     The `fotmob_home_id`/`fotmob_away_id` fields are cleared on exactly those rows: the numbers are ys ids, and a
     fotmob field carrying a ys id is the thing that made the tag lie in the first place.
  2. A row whose `origin` is `centre_fill` and whose fixture (same date, same two ys ids) is already carried by
     another row is removed. A `centre_fill` row is a row added because the centre had a fixture the file did not;
     when the file does carry it, the added row is the duplicate.

It is idempotent: a second run finds nothing and writes nothing. It prints the count before and after and refuses to
write when it would touch more rows than MAX_ROWS - a repair that suddenly reaches the whole file is a bug, not a
repair.
"""
import argparse
import json
import feed_stamp
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import match_identity as M  # noqa: E402

CH = os.path.join(ROOT, 'match_channels.json')
CT = os.path.join(ROOT, 'match_center.json')
MAX_ROWS = 5


def _parts(value):
    bits = str(value or '').split('|')
    return bits if len(bits) == 4 else None


def _num(part):
    bits = str(part or '').split(':', 1)
    return bits[1] if len(bits) == 2 and bits[0] in ('ys', 'fm') else ''


def centre_ys_ids(centre_rows):
    out = set()
    for m in centre_rows or []:
        for side in ('home_team_id', 'away_team_id'):
            v = m.get(side)
            if v not in (None, ''):
                out.add(str(v))
    return out


def repair(rows, centre_rows):
    """(rows_after, report). Mutates copies, never the input list."""
    ys = centre_ys_ids(centre_rows)
    relabelled, removed = [], []
    out = []
    seen = {}
    for r in rows:
        parts = _parts(r.get('match_key'))
        if parts and parts[2].startswith('fm:') and _num(parts[2]) in ys and _num(parts[3]) in ys:
            old = r['match_key']
            new = '|'.join([parts[0], parts[1], 'ys:' + _num(parts[2]), 'ys:' + _num(parts[3])])
            r = dict(r)
            r['match_key'] = new
            canon = str(r.get('canon') or '').split('|')
            if len(canon) == 3:
                r['canon'] = '|'.join([canon[0], 'ys:' + _num(parts[2]), 'ys:' + _num(parts[3])])
            legacy = list(r.get('legacy_keys') or [])
            if old not in legacy:
                legacy.append(old)
            r['legacy_keys'] = legacy
            r['fotmob_home_id'] = None
            r['fotmob_away_id'] = None
            relabelled.append({'from': old, 'to': new})
        ident = (str(r.get('date') or '')[:10], _num((_parts(r.get('match_key')) or ['', '', '', ''])[2]),
                 _num((_parts(r.get('match_key')) or ['', '', '', ''])[3]))
        if r.get('origin') == 'centre_fill' and ident in seen:
            removed.append({'match_key': r.get('match_key'), 'kept': seen[ident]})
            continue
        seen.setdefault(ident, r.get('match_key'))
        out.append(r)
    return out, {'relabelled': relabelled, 'removed': removed}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--channels', default=CH)
    ap.add_argument('--centre', default=CT)
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args(argv)
    doc = json.load(open(a.channels, encoding='utf-8'))
    rows = doc.get('matches') or []
    centre = json.load(open(a.centre, encoding='utf-8')).get('matches') or []
    out, report = repair(rows, centre)
    touched = len(report['relabelled']) + len(report['removed'])
    print('repair: %d row(s) relabelled, %d duplicate(s) removed, %d row(s) before, %d after'
          % (len(report['relabelled']), len(report['removed']), len(rows), len(out)))
    for x in report['relabelled']:
        print('   ~ %s -> %s' % (x['from'], x['to']))
    for x in report['removed']:
        print('   - %s (kept %s)' % (x['match_key'], x['kept']))
    if not touched:
        print('nothing to repair')
        return 0
    if touched > MAX_ROWS:
        print('REFUSED: %d row(s) is more than the %d this repair was approved for. Nothing written.' % (touched, MAX_ROWS))
        return 1
    if not a.write:
        print('dry run: nothing written')
        return 0
    doc['matches'] = out
    feed_stamp.save_feed(a.channels, doc, scope={'merged': False, 'by': 'repair_prefix_and_duplicate'})
    print('written %s' % a.channels)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
