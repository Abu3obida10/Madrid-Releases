"""The fixtures whose kickoff time nobody has re-read yet, oldest deadline first.

Owner 2026-12-07: four round-13 fixtures sat at exactly 15:00Z for eighteen days. Nothing in the cycle re-reads a
fixture that far out, so a single seed time survived every rebuild until a human noticed, and the app showed a time
nobody plays at. This script does not read a source and does not write a time: it decides WHICH fixtures are overdue
for a re-read and by when, so the lane that does the reading has a queue instead of a memory.

A row is overdue when its kickoff is 2..18 days out and it is not corroborated by two sources. `due_in_days` is the
day it must be read by: 2 days before kickoff, because inside that window the time is already being published.

A correction found by that read lands through scripts/apply_match_channels_patch.py, which re-keys the row in place.
usage: kickoff_reread_queue.py [--root DIR] [--write] [--days-ahead 18] [--days-floor 2] [--now ISO]
"""
import argparse
import datetime as dt
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import match_identity  # noqa: E402  the one scope rule


def _iso(s):
    s = str(s or '')
    if not s:
        return None
    try:
        return dt.datetime.strptime(s[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def _why(row):
    """Why this row is not settled. Empty string means it is."""
    state = str(row.get('kickoff_state') or '')
    try:
        count = int(row.get('kickoff_source_count') or 0)
    except (TypeError, ValueError):
        count = 0
    if state == 'corroborated' and count >= 2:
        return ''
    if not row.get('kickoff_utc'):
        return 'no kickoff time claimed'
    if not row.get('kickoff_source') and not count:
        return 'no source recorded for the time'
    if count < 2:
        return '%d source%s on the time' % (count, '' if count == 1 else 's')
    return 'state is %r' % state


READS = os.path.join('data', 'kickoff_reread_worker.json')


def _join_reads(rows, path=None):
    """Fill read_at / read_by / outcome / read_why on each row from the worker's own record.

    A row the worker never touched keeps nulls: the deadline it carries is not a reading, and writing the deadline
    into a field called `read_at` would be the same lie the field exists to end.
    """
    try:
        state = json.load(open(path or os.path.join(os.path.dirname(HERE), READS), encoding='utf-8'))
    except (IOError, OSError, ValueError):
        return 0
    reads = state.get('reads') or {}
    filled = 0
    for r in rows:
        got = reads.get(r.get('match_key'))
        if not got:
            continue
        r['read_at'] = got.get('at')
        r['read_by'] = got.get('by')
        r['outcome'] = got.get('outcome')
        r['read_why'] = got.get('why')
        filled += 1
    return filled


def build(feed, now, days_floor=2, days_ahead=18):
    """The rows a re-read is owed for, and which of them may only be recorded, not applied.

    Pipeline parent 2026-12-10 (0227): the floor used to be written on the queue itself - `lo = now + days_floor`,
    and a fixture inside it was not queued at all. So a match kicking off today was never read: the rule that says
    "the time is already published, do not change it" was also saying "do not look at it", and those are different
    things. Today's matches are the ones whose time moves most. A row inside the window is queued now with
    `window: 'published'`: the worker records the read and keeps the published time, and a disagreement is written
    as a conflict on the row instead of being applied or thrown away.
    """
    lo = now + dt.timedelta(days=days_floor)
    hi = now + dt.timedelta(days=days_ahead)
    rows = []
    for m in match_identity.visible_rows(feed.get('matches') or []):
        ko = _iso(m.get('kickoff_utc'))
        if ko is None or ko > hi or ko < now:
            continue
        why = _why(m)
        if not why:
            continue
        deadline = ko - dt.timedelta(days=days_floor)
        rows.append({
            'match_key': m.get('match_key'), 'date': m.get('date'), 'kickoff_utc': m.get('kickoff_utc'),
            'home_ar': m.get('home_name_ar') or m.get('home'), 'away_ar': m.get('away_name_ar') or m.get('away'),
            'competition': m.get('competition'), 'competition_ar': m.get('competition'), 'ys_match_id': m.get('ys_match_id'),
            'kickoff_state': m.get('kickoff_state'), 'kickoff_source_count': m.get('kickoff_source_count'),
            'kickoff_source': m.get('kickoff_source'), 'why': why,
            'read_by_utc': deadline.strftime('%Y-%m-%dT%H:%M:%SZ'),
            'due_in_days': max(0, (deadline - now).days),
            # inside the 48h window the time is already published: the read is still owed, the change is not
            'window': 'published' if ko < lo else 'ahead',
            # Owner 2026-12-12 (parent): the queue carried the deadline a row had to be read by and never whether it
            # was read, so "no read was recorded" and "no read happened" looked the same - and they did, for two days,
            # while 29 rows sat past their deadline. These four fields are joined from the worker's own record below;
            # a row nothing was read for carries null rather than dropping the key, because a missing key is a
            # different statement from "no read yet".
            'read_at': None, 'read_by': None, 'outcome': None, 'read_why': None,
        })
    _join_reads(rows)
    rows.sort(key=lambda r: (r['read_by_utc'], r['match_key'] or ''))
    by_day = {}
    for r in rows:
        by_day[r['date'] or 'none'] = by_day.get(r['date'] or 'none', 0) + 1
    return {'schema': 'kickoff-reread/1',
            'generated_at': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
            # Owner 2026-12-15: the queue carried its own stamp and nothing about the file it was derived from, so a
            # list rebuilt this second from a thirteen-hour-old feed read as a fresh list - the same lie as a serve
            # clock standing in for a read clock. `generated_at` says when this list was built; `built_from` says what
            # it was built on. A feed that carries no stamp gives null here, never this run's clock: the queue must not
            # invent a stamp its input does not have.
            'built_from': {'file': 'match_channels.json', 'generated_utc': feed.get('generated_utc') or None},
            'rule': 'a fixture up to 18 days out whose kickoff is not corroborated by two sources is re-read. '
                    'Outside 48h a correction lands through apply_match_channels_patch.py; inside 48h '
                    '(window: published) the read is recorded and the published time is kept, with a '
                    'disagreement written on the row as kickoff_conflict',
            'window_days': [days_floor, days_ahead],
            'counts': {'rows': len(rows), 'due_now': sum(1 for r in rows if r['due_in_days'] == 0),
                       'by_date': by_day},
            'rows': rows}


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=os.path.dirname(HERE))
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--out', default=None)
    ap.add_argument('--now', default=None)
    ap.add_argument('--days-ahead', type=int, default=18)
    ap.add_argument('--days-floor', type=int, default=2)
    a = ap.parse_args(argv)
    now = _iso(a.now) or dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    feed = json.load(open(os.path.join(a.root, 'match_channels.json'), encoding='utf-8'))
    doc = build(feed, now, a.days_floor, a.days_ahead)
    print(json.dumps(doc['counts'], ensure_ascii=False))
    fed = _iso(doc['built_from']['generated_utc'])
    print('built from match_channels.json generated %s (%s)'
          % (doc['built_from']['generated_utc'],
             'age %.1f h' % ((now - fed).total_seconds() / 3600.0) if fed else 'no stamp in the feed'))
    for r in doc['rows'][:10]:
        print('  by %s (%+dd) %s | %s v %s | %s' % (r['read_by_utc'], r['due_in_days'], r['kickoff_utc'],
                                                    r['home_ar'], r['away_ar'], r['why']))
    if a.write:
        p = a.out or os.path.join(a.root, 'data', 'kickoff_reread_queue.json')
        os.makedirs(os.path.dirname(p), exist_ok=True)
        json.dump(doc, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('written:', p)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(None if len(sys.argv) < 2 else sys.argv[1:]))
