#!/usr/bin/env python3
"""A row list with one row left in it is a row list, not a file that carries none.

Measured 2026-12-18 on run 50338551235: data/quarantine.json's `cleared` held one row
(`2026-12-20|19:00|ys:101628|ys:102106`, released, its fixture 50 hours away) and the content guard reported
`local_rows: 0` and BOTH base rows missing - one of them still in the file. `cleared` was not one of the known row
names, so the fallback found it, and the fallback only accepts a list of two or more objects.
Run: python3 tests/test_a_one_row_cleared_list_is_still_rows.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import guard_content_not_lost as g  # noqa: E402

BASE = {'schema': 1, 'cleared': [
    {'match_key': '2026-12-18|13:00|ys:550433|ys:1787233', 'state': 'released'},
    {'match_key': '2026-12-20|19:00|ys:101628|ys:102106', 'state': 'released'}]}


def main():
    fails = []
    one = {'schema': 1, 'cleared': [BASE['cleared'][1]]}
    name, rows = g.rows_of(one, 'data/quarantine.json')
    if name != 'cleared' or not rows or len(rows) != 1:
        fails.append('a one-row cleared list was not read as rows: %r %r' % (name, rows))

    res = g.compare('data/quarantine.json', json.dumps(BASE), json.dumps(one))
    counts = res.get('counts') or {}
    if counts.get('local_rows') != 1:
        fails.append('the guard counted %r local row(s), not 1' % (counts.get('local_rows'),))
    if counts.get('missing_rows') != 1:
        fails.append('the guard reported %r missing row(s), not the one that actually left'
                     % (counts.get('missing_rows'),))
    if [g._raw_key(k) for k in res.get('missing') or []] != ['2026-12-18|13:00|ys:550433|ys:1787233']:
        fails.append('the missing row is not the one that left: %r' % (res.get('missing'),))

    empty = {'schema': 1, 'cleared': []}
    res2 = g.compare('data/quarantine.json', json.dumps(BASE), json.dumps(empty))
    if (res2.get('counts') or {}).get('missing_rows') != 2:
        fails.append('an empty cleared list is not reported as both rows gone: %r' % (res2.get('counts'),))

    if fails:
        for f in fails:
            print('FAIL ' + f)
        return 1
    print('OK a one-row cleared list is compared by its rows, and an empty one is still a loss')
    return 0


if __name__ == '__main__':
    sys.exit(main())
