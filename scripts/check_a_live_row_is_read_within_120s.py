#!/usr/bin/env python3
"""No live row on the served document is older than the 120 s gate the app draws it through.

2026-12-13 (parent 22:48): "أي صف حي عدّى ١٢٠ ثانية يتسمّى". A live row read 145 s ago is a score two and a half
minutes behind the match, and it is the number the owner judges the whole pipeline by. The worker's own pace is
what sets that age (`gap = 60 s / live rows read in the last hour`), so this guard is the outside check on it: it
reads the served document, not the builder.

The age measured is `score_read_age_s` on the row, which is the worker's own clock for "when this score was read".
A row with no age is counted and named separately - it cannot be judged - and does not fail the guard on its own.
"""
import argparse
import json
import sys
import urllib.request

BASE = 'https://madrid-live.mostafahassan1582000.workers.dev'
GATE = 120
LIVE = ('LIVE', 'HT')


def _get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'madrid-guard/1.0'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode('utf-8'))


def check(ticks, gate=GATE):
    rows = ticks.get('matches') or {}
    if not isinstance(rows, dict):
        rows = {r.get('match_key'): r for r in rows if isinstance(r, dict)}
    live, over, no_age, worst = 0, [], [], None
    for key, rec in rows.items():
        if not isinstance(rec, dict):
            continue
        if str(rec.get('status') or '').strip().upper() not in LIVE:
            continue
        live += 1
        age = rec.get('score_read_age_s')
        if not isinstance(age, (int, float)):
            no_age.append(key)
            continue
        if worst is None or age > worst[1]:
            worst = (key, age)
        if age > gate:
            over.append('%s %ss' % (key, int(age)))
    print('live=%d | over_%ds=%d | no_age=%d | worst=%s'
          % (live, gate, len(over), len(no_age), ('%s %ss' % (worst[0], int(worst[1]))) if worst else 'none'))
    if over:
        return ('%d live row(s) older than the %d s gate: %s' % (len(over), gate, '; '.join(over[:8])))
    return None


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--base-url', default=BASE)
    ap.add_argument('--ticks')
    ap.add_argument('--gate', type=int, default=GATE)
    a = ap.parse_args()
    doc = json.load(open(a.ticks, encoding='utf-8')) if a.ticks else _get(a.base_url.rstrip('/') + '/live_ticks.json')
    err = check(doc, a.gate)
    if err:
        print('::error title=a live row is read within 120s::' + err)
    sys.exit(1 if err else 0)
