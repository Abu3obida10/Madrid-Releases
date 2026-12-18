#!/usr/bin/env python3
"""An entry in data/stats_backfill.json that never became a row is a promise the lane did not keep.

Owner 2026-12-18 (parent 09:12 Cairo). `data/stats_backfill.json` is the list of finished fixtures that must be read
once outside the lane's normal read window. An entry buys a read for `BACKFILL_WINDOW_H = 24` hours from its
`added_at` (`scripts/build_match_stats.py:786`, `backfill_eligible`), and after that it is never eligible again.

Measured 2026-12-18T07:11Z: five of the six finished matches with no stats row are in that list, added
`2026-12-07T23:50:00Z` - eleven days of ineligibility - and none of them has a row. The file said the gap was
covered; the served file said it was not. That is worse than an unlisted gap, because anyone reading the list counts
them as handled.

Owner 2026-12-18 (parent 09:16 Cairo): the shape itself was the defect, not the window. A list of entries that says
nothing about what happened to each one reads as «covered». So every entry now records its outcome -
`row_written` / `rejected:<why>` / `source_has_no_statistics` / `never_attempted` - and the guard judges the outcome,
not the age alone:

  * no `outcome` at all            -> red (an entry that says nothing is the defect this guard exists for);
  * `never_attempted` older than N -> red (a promise nobody tried to keep);
  * `source_has_no_statistics`     -> green, whatever its age: the source was asked and answered;
  * `row_written` / `rejected:*`   -> green: the entry did its job or recorded why it could not.

Usage:
  guard_a_backfill_entry_that_never_became_a_row.py                    # repo files, exit 0/1
  guard_a_backfill_entry_that_never_became_a_row.py --stats-url URL    # read the served file instead
  guard_a_backfill_entry_that_never_became_a_row.py --json --days 2
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.request

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKFILL = os.path.join(ROOT, 'data', 'stats_backfill.json')
STATS = os.path.join(ROOT, 'match_stats.json')
STAMP = '%Y-%m-%dT%H:%M:%SZ'


def _load(path=None, url=None):
    if url:
        req = urllib.request.Request(url, headers={'User-Agent': 'madrid-backfill-guard',
                                                   'Cache-Control': 'no-cache'})
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.loads(r.read().decode('utf-8'))
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


def _when(text):
    try:
        return dt.datetime.strptime(str(text), STAMP).replace(tzinfo=dt.timezone.utc)
    except Exception:  # noqa: BLE001 - an unreadable stamp is a measurement that did not happen
        return None


def measure(backfill, stats, now=None, days=2):
    """{verdict, days, entries, over_the_line, unrecorded, unreadable_added_at, stamp} - green/red/not_measured."""
    now = now or dt.datetime.now(dt.timezone.utc)
    entries = (backfill or {}).get('matches') or {}
    rows = (stats or {}).get('matches') or (stats or {}).get('rows') or []
    have = {str(r.get('match_key')) for r in rows if r.get('stats')}
    over, unrecorded, unreadable = [], [], []
    for key, e in entries.items():
        e = e or {}
        added = _when(e.get('added_at') or (backfill or {}).get('added_at'))
        if added is None:
            unreadable.append(key)
            continue
        outcome = str(e.get('outcome') or '')
        age_days = (now - added).total_seconds() / 86400.0
        if not outcome:
            unrecorded.append({'match_key': key, 'added_at': added.strftime(STAMP),
                               'age_days': round(age_days, 1)})
            continue
        if key in have:
            continue
        if outcome == 'never_attempted' and age_days > days:
            over.append({'match_key': key, 'added_at': added.strftime(STAMP),
                         'age_days': round(age_days, 1), 'outcome': outcome,
                         'reason_recorded': e.get('reason')})
    out = {'verdict': 'green' if not (over or unrecorded) else 'red', 'days': days,
           'entries': len(entries), 'rows_with_stats': len(have),
           'over_the_line': over, 'without_an_outcome': unrecorded,
           'unreadable_added_at': unreadable,
           'stats_stamp': (stats or {}).get('generated_utc') or (stats or {}).get('updated_at'),
           'backfill_added_at': (backfill or {}).get('added_at'),
           'read_at_utc': now.strftime(STAMP)}
    if not stats or not entries:
        out['verdict'] = 'not_measured'
        out['reason'] = 'the read did not happen: %s' % (
            'no stats rows' if not stats else 'no backfill entries')
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--backfill', default=BACKFILL)
    ap.add_argument('--stats', default=STATS)
    ap.add_argument('--stats-url')
    ap.add_argument('--days', type=int, default=2)
    ap.add_argument('--record')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    try:
        backfill = _load(a.backfill)
    except Exception as e:  # noqa: BLE001
        print('backfill unreadable: %s: %s' % (type(e).__name__, e))
        return 2
    try:
        stats = _load(a.stats, a.stats_url)
    except Exception as e:  # noqa: BLE001
        print('stats unreadable: %s: %s' % (type(e).__name__, e))
        return 2
    res = measure(backfill, stats, days=a.days)
    if a.record:
        with open(a.record, 'w', encoding='utf-8') as fh:
            json.dump(res, fh, ensure_ascii=False, indent=1)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print('verdict %s' % res['verdict'])
        print('entries %d · rows with stats %d · over %d days %d · without an outcome %d'
              % (res['entries'], res['rows_with_stats'], res['days'], len(res['over_the_line']),
                 len(res['without_an_outcome'])))
        print('stats stamp %s' % res.get('stats_stamp'))
        for row in res['without_an_outcome']:
            print('  %s  added %s (%.1f days)  NO OUTCOME RECORDED'
                  % (row['match_key'], row['added_at'], row['age_days']))
        for row in res['over_the_line']:
            print('  %s  added %s (%.1f days)  %s'
                  % (row['match_key'], row['added_at'], row['age_days'], (row.get('reason_recorded') or '')[:90]))
        if res.get('reason'):
            print('reason %s' % res['reason'])
    return 0 if res['verdict'] == 'green' else (1 if res['verdict'] == 'red' else 2)


if __name__ == '__main__':
    sys.exit(main())
