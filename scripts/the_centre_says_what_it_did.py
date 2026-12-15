#!/usr/bin/env python3
"""A build that exits 0 has said nothing about the file it was meant to write.

Owner 2026-12-15 (parent 23:27 Cairo): bab8103 put a function definition in the middle of build_match_center.main(),
so main() ended at the team_names_missing block and fell off its end. sys.exit(None) is exit 0, so every run of
refresh-centre for three hours printed about a hundred lines, wrote no match_center.json and reported success -
while the app served a centre stamped 18:28:40Z with four matches marked live that had finished and the five
matches actually in play still not_started. The lane's own last step ("the lane that was late has to have
published") did go red, and it named no reason, which is why the defect read as a lane problem for an hour.

This is the reason, and it reads three things:

  * health/centre_build_outcome.json - what the build says it did (wrote | no_content_change | no_new_live_read |
    refused_*), written by build_match_center.record_build_outcome;
  * match_center.json - what the published file carries;
  * the worker's live route - what is on the pitch right now.

The rules:

  * no record, or a record older than --max-age-min: fail. A build that says nothing is the defect.
  * wrote: the file's updated_at must be the marker the build returned, and the build must not say it wrote while
    reporting changed=false.
  * no_content_change / no_new_live_read: every match the live route calls live (read inside --live-min minutes)
    must be live in this file, and no row this file calls live may be finished on the live route. This is the case
    the incident had, and the case the old "no content change" line could not tell from a quiet cycle.
  * refused_*: fail, naming the note. A refusal is red by design; the build already exited non-zero, and this line
    is what a reader sees when it is re-run on its own.

A guard that stops the lane when the network is down is worse than no guard: when the live route cannot be read the
check falls back to the file's own age against --max-age-min, and says which of the two it did.
"""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RECORD = os.path.join(ROOT, 'health', 'centre_build_outcome.json')
CENTRE = os.path.join(ROOT, 'match_center.json')
LIVE_URL = 'https://madrid-live.mostafahassan1582000.workers.dev/match_live.json'

WROTE = 'wrote'
NO_CHANGE = ('no_content_change', 'no_new_live_read')


def _ts(value):
    if not value:
        return None
    try:
        return dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None


def _load(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (IOError, OSError, ValueError):
        return None


def _row_read(row):
    """The newest read a live-route row stands on."""
    score = row.get('score') if isinstance(row.get('score'), dict) else {}
    for value in (score.get('as_of'), row.get('read_at_utc'), row.get('status_as_of'), row.get('updated_at')):
        moment = _ts(value)
        if moment:
            return moment
    return None


def judge(record, centre, live_rows, now=None, max_age_min=30, live_min=15):
    """(ok, [reason, ...]) - the whole decision, with no file and no network in it."""
    now = now or dt.datetime.now(dt.timezone.utc)
    reasons = []
    if not isinstance(record, dict) or not record.get('outcome'):
        return False, ['the build wrote no outcome record: this run cannot say what it did to match_center.json']
    at = _ts(record.get('at'))
    if not at:
        return False, ['the build outcome record carries no readable time: %r' % (record.get('at'),)]
    age_min = (now - at).total_seconds() / 60.0
    if age_min > max_age_min:
        reasons.append('the build outcome record is %.0f min old (ceiling %d): this run is not the one that built '
                       'the file' % (age_min, max_age_min))
    outcome = str(record.get('outcome'))
    centre = centre if isinstance(centre, dict) else {}
    rows = centre.get('matches') or []
    if outcome == WROTE:
        marker = record.get('marker')
        published = centre.get('updated_at')
        if record.get('changed') is False:
            reasons.append('the build says it wrote and says nothing changed: one of the two is not true')
        if not marker or marker != published:
            reasons.append('the build says it wrote %r and the file carries updated_at %r' % (marker, published))
        return (not reasons), reasons
    if outcome in NO_CHANGE:
        if not live_rows:
            stamp = _ts(centre.get('updated_at') or centre.get('generated_utc'))
            if not stamp:
                reasons.append('the centre carries no readable updated_at, so its age cannot be judged')
            elif (now - stamp).total_seconds() / 60.0 > max_age_min:
                reasons.append('the build says no content changed and the file is %.0f min old (ceiling %d); the '
                               'live route could not be read to check it'
                               % ((now - stamp).total_seconds() / 60.0, max_age_min))
            return (not reasons), reasons
        by_key = {r.get('match_key'): r for r in rows if isinstance(r, dict)}
        live_now = {}
        for row in live_rows:
            if not isinstance(row, dict):
                continue
            if str(row.get('status') or '').lower() != 'live':
                continue
            read = _row_read(row)
            if read is None or (now - read).total_seconds() / 60.0 > live_min:
                continue
            live_now[row.get('match_key')] = row
        for key, row in live_now.items():
            here = by_key.get(key)
            if here is None:
                reasons.append('%s is live on the live route and is not in the centre at all' % key)
            elif str(here.get('status') or '').lower() != 'live':
                reasons.append('%s is live on the live route and this file calls it %r'
                               % (key, here.get('status')))
        for key, here in by_key.items():
            if str(here.get('status') or '').lower() != 'live':
                continue
            there = next((r for r in live_rows if isinstance(r, dict) and r.get('match_key') == key), None)
            if there is not None and str(there.get('status') or '').lower() == 'finished':
                reasons.append('%s is finished on the live route and this file still calls it live' % key)
        if reasons:
            reasons.insert(0, 'the build says no content changed and the live route disagrees on %d match(es)'
                           % len(reasons))
        return (not reasons), reasons
    if outcome.startswith('refused'):
        return False, ['the build refused to write: %s (%s)' % (outcome, record.get('note'))]
    return False, ['the build outcome %r is not one this guard knows, so it cannot judge it' % (outcome,)]


def fetch_live(url=LIVE_URL, timeout=20):
    """The worker's live route, uncached. None when it cannot be read - the caller says which check it fell back to."""
    try:
        # the worker answers 403 to a request with no User-Agent (measured 2026-12-15 21:28Z: urllib's default is
        # refused, any named one is served), and a guard that reads that as "no live data" would fall back to the
        # file's age on every run without saying why.
        req = urllib.request.Request(url + '?cb=%d' % int(dt.datetime.now().timestamp()),
                                     headers={'cache-control': 'no-cache',
                                              'user-agent': 'madrid-live-centre-guard/1.0 '
                                                            '(+https://github.com/Abu3obida10/Madrid-Releases)'})
        with urllib.request.urlopen(req, timeout=timeout) as fh:
            return json.loads(fh.read().decode('utf-8')).get('rows') or []
    except Exception as e:  # noqa: BLE001 - a route that is down must not read as a live-route verdict
        print('::warning:: the live route could not be read (%r); the age of the file is judged instead' % (e,))
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--record', default=RECORD)
    ap.add_argument('--centre', default=CENTRE)
    ap.add_argument('--url', default=LIVE_URL)
    ap.add_argument('--max-age-min', type=int, default=30)
    ap.add_argument('--live-min', type=int, default=15)
    args = ap.parse_args(argv)
    record = _load(args.record)
    centre = _load(args.centre) or {}
    live_rows = fetch_live(args.url)
    ok, reasons = judge(record, centre, live_rows, max_age_min=args.max_age_min, live_min=args.live_min)
    print('centre build outcome: %r | centre updated_at %r | live rows %s'
          % ((record or {}).get('outcome'), centre.get('updated_at'),
             'unread' if live_rows is None else len(live_rows)))
    if ok:
        print('the build and the published file agree')
        return 0
    for reason in reasons:
        print('::error:: %s' % reason)
    return 1


if __name__ == '__main__':
    sys.exit(main())
