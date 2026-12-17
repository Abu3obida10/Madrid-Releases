#!/usr/bin/env python3
"""The daily score check is not a report: a row it finds differing becomes a correction waiting for a page.

Owner 2026-12-17 (parent 20:30 Cairo): "differ في الفحص يبقى مدخل لـscore_corrections.json - تلقائي أو بقائمة تنتظر
تأكيد، مش تقرير بيتقرا ويترمي. الفحص اللي مالوش مسار إصلاح بيبقى ديكور." Measured the same evening:
live_history/check-2026-12-17.json had `checked 178 | same 174 | differ 4 | unmatched 113`, the four were
Trabzonspor, Dortmund, Lecce and Lazio, and the rows were still published as they were twelve hours later.

What this does, and what it refuses to do. It reads the newest check file and writes every differing row that no
correction covers into data/score_corrections_pending.json. It does not write the correction itself: the check
compares the product against one source, and a correction in this repo needs the page the value was read from, a read
time and what it replaces (scripts/score_corrections.py refuses the rest). A record with no page behind it is a guess
with a form around it, so the queue carries the evidence it has - both numbers, the game id, the check time - and says
what it is missing.
"""
import argparse
import datetime as dt
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HISTORY = os.path.join(ROOT, 'live_history')
CORRECTIONS = os.path.join(ROOT, 'data', 'score_corrections.json')
PENDING = os.path.join(ROOT, 'data', 'score_corrections_pending.json')
SCHEMA = 'score-corrections-pending/1'


def newest_check(root=HISTORY):
    files = sorted(glob.glob(os.path.join(root, 'check-*.json')))
    return files[-1] if files else None


def applied_keys(path=CORRECTIONS):
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
    except Exception:  # noqa: BLE001 - no corrections file corrects nothing
        return set()
    return {r.get('match_key') for r in (doc.get('corrections') or []) if isinstance(r, dict)}


def rows_to_queue(check, applied):
    out = []
    for d in (check.get('differ') or []):
        key = d.get('match_key')
        if not key or key in applied:
            continue
        out.append({
            'match_key': key,
            'product': d.get('product'),
            'source': d.get('source'),
            'game_id': d.get('game_id'),
            'minutes_off': d.get('minutes_off'),
            'checked_utc': check.get('checked_utc'),
            'check_file': 'live_history/check-%s.json' % (check.get('date') or 'unknown'),
            'needs': ('a page that states the source score, its read time, and the values it replaces - the check '
                      'alone is not a page'),
        })
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--check', help='a check file; default is the newest in live_history/')
    ap.add_argument('--out', default=PENDING)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    path = a.check or newest_check()
    if not path or not os.path.exists(path):
        print('no score check file: nothing to queue')
        return 0
    with open(path, encoding='utf-8') as fh:
        check = json.load(fh)
    applied = applied_keys()
    queued = rows_to_queue(check, applied)
    doc = {
        'schema': SCHEMA,
        'generated_at': dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'from_check': os.path.relpath(path, ROOT),
        'rule': ('every row the daily check found differing and that no correction covers. A record leaves this file '
                 'when data/score_corrections.json carries its match_key with a page behind it.'),
        'counts': {'differ_in_check': len(check.get('differ') or []),
                   'already_corrected': len(check.get('differ') or []) - len(queued),
                   'queued': len(queued), 'unmatched': check.get('unmatched')},
        'rows': queued,
    }
    with open(a.out, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)
        fh.write('\n')
    if a.json:
        print(json.dumps(doc['counts'], ensure_ascii=False))
    else:
        print('score check -> corrections queue: %(queued)d queued, %(already_corrected)d already corrected '
              '(%(differ_in_check)d differing, %(unmatched)s unmatched)' % doc['counts'])
        for r in queued:
            print('  QUEUED %(match_key)s | product %(product)s | source %(source)s | gameId %(game_id)s' % r)
    return 0


if __name__ == '__main__':
    sys.exit(main())
