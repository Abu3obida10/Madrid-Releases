#!/usr/bin/env python3
"""Every fixture the app serves for today, tomorrow and the day after gets a lineups_index.json entry.

Owner 2026-12-07: the day shards were honest and useless at the same time. 47 of the 68 matches in the next
three days were absent from lineups_index.json, so every one of them read not_indexed: a screen that says "not
indexed" for two thirds of today's matches is the same as no lineup screen at all.

The index is built from the fixture list the app serves (match_center.json), not from whatever was indexed
historically. A fixture with no published XI is indexed with the state that says so, so the three sentences the
app has to draw stay three different sentences:

  unavailable   the XI is not published yet (the honest default for a fixture with no read and no prediction)
  no_starters   the source said announced but carried no starters (published but empty)
  predicted     a predicted XI exists and rides in the shard's own `predicted` object, never in `lineup`

An existing entry is never overwritten: this only fills a gap, and it says which state it filled it with.

Usage: index_lineups_window.py [--window 3] [--write] [--today YYYY-MM-DD]
"""
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENTER = os.path.join(ROOT, 'match_center.json')
INDEX = os.path.join(ROOT, 'lineups_index.json')
PREDICTED = os.path.join(ROOT, 'expected_lineups.json')


def cairo_today():
    return (dt.datetime.utcnow() + dt.timedelta(hours=2)).date()


def has_prediction(row):
    for side in ('home', 'away'):
        if ((row or {}).get(side) or {}).get('starters'):
            return True
    return False


def main(argv):
    write = '--write' in argv
    days = 3
    if '--window' in argv:
        days = int(argv[argv.index('--window') + 1])
    today = (dt.date.fromisoformat(argv[argv.index('--today') + 1]) if '--today' in argv else cairo_today())
    window = [(today + dt.timedelta(days=i)).isoformat() for i in range(days)]

    feed = json.load(open(CENTER, encoding='utf-8'))
    index = json.load(open(INDEX, encoding='utf-8'))
    entries = index['matches']
    orig = json.dumps(index, sort_keys=True)  # the content as it was read, to tell a real change from a rerun
    try:
        pred = {r['match_key']: r for r in (json.load(open(PREDICTED, encoding='utf-8')).get('fixtures') or [])
                if r.get('match_key')}
    except Exception:                      # noqa: BLE001 - no predicted source is not an error
        pred = {}

    # A fixture whose centre key moved keeps its index entry. The centre keeps the old key in legacy_keys, so the
    # entry follows the row instead of being stranded under a key nothing serves any more: a shard built from the
    # new key would otherwise lose the lineup the old entry already knew about. Owner 2026-12-07 (277-row rekey).
    centre_keys = {m.get('match_key') for m in feed.get('matches') or [] if m.get('match_key')}
    moved_from = {}
    for m in feed.get('matches') or []:
        for old in m.get('legacy_keys') or []:
            if old and old not in centre_keys:
                moved_from[old] = m.get('match_key')
    followed = 0
    for old in list(entries):
        if old in centre_keys or old not in moved_from:
            continue
        new = moved_from[old]
        if new in entries:
            del entries[old]
        else:
            entries[new] = entries.pop(old)
        followed += 1
    if followed:
        print('index entries followed a moved centre key: %d' % followed)

    added = {'predicted': 0, 'unavailable': 0}
    per_day = {}
    now = dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')
    for day in window:
        keys = sorted(m.get('match_key') for m in feed.get('matches') or []
                      if (m.get('match_key') or '')[:10] == day)
        with_lineup = predicted = unavailable = empty = 0
        for key in keys:
            if key not in entries:
                if has_prediction(pred.get(key)):
                    entries[key] = {'file': None, 'lineup_type': 'predicted', 'error': None, 'bytes': None,
                                    'note': 'indexed from match_center on %s: a predicted XI exists, no published XI yet' % now}
                    added['predicted'] += 1
                else:
                    entries[key] = {'file': None, 'lineup_type': 'unavailable', 'error': None, 'bytes': None,
                                    'note': 'indexed from match_center on %s: no XI published yet, nothing read' % now}
                    added['unavailable'] += 1
            e = entries[key]
            lt = (e.get('lineup_type') or '')
            if lt == 'standard' and e.get('file'):
                with_lineup += 1
            elif lt == 'predicted':
                predicted += 1
            elif lt == 'no_starters':
                empty += 1
            else:
                unavailable += 1
        per_day[day] = {'fixtures': len(keys), 'indexed': sum(1 for k in keys if k in entries),
                        'with_lineup': with_lineup, 'predicted': predicted, 'published_empty': empty,
                        'not_published': unavailable}
        print('%s fixtures %d | indexed %d | with a lineup %d | predicted %d | published but empty %d | not published yet %d'
              % (day, len(keys), per_day[day]['indexed'], with_lineup, predicted, empty, unavailable))
    print('added entries: %d predicted, %d unavailable' % (added['predicted'], added['unavailable']))
    if write:
        counts = index.setdefault('counts', {})
        counts['matches'] = len(entries)
        counts['indexed_from_center'] = counts.get('indexed_from_center', 0) + added['predicted'] + added['unavailable']
        # Owner 2026-12-07 (parent): the marker is the content, not the clock. This file carried the build second on
        # every run, and the day shard copies it as index_updated_at - so a lane that rebuilds the shard every 15
        # minutes restamped it every quarter of an hour while nothing in it had changed. Nothing added, nothing
        # written, marker untouched.
        # Owner 2026-12-07 (parent): the aggregate fields are computed here, from the entries themselves, so they
        # exist even when the base this lane builds on does not carry them. They were written only by the publisher's
        # merge, so a rebuild on a base without them dropped them and the served file stopped saying when its lineups
        # were read - which is how 407 entries lost their checked_at story.
        stamps = sorted(e.get('checked_at') for e in entries.values()
                        if isinstance(e, dict) and e.get('checked_at'))
        index['entries_with_checked_at'] = len(stamps)
        index['entries_without_checked_at'] = len(entries) - len(stamps)
        index['oldest_checked_at'] = stamps[0] if stamps else None
        index['newest_checked_at'] = stamps[-1] if stamps else None
        if json.dumps(index, sort_keys=True) == orig:
            print('nothing added: lineups_index.json is unchanged, marker kept')
            return 0
        index['updated_at'] = now
        with open(INDEX, 'w', encoding='utf-8') as fh:
            json.dump(index, fh, ensure_ascii=False, indent=1)
            fh.write('\n')
        print('written %s (%d entries)' % (INDEX, len(entries)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
