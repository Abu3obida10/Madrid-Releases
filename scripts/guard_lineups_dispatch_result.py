#!/usr/bin/env python3
"""The dispatch record has to say what the lane DID, and a failure has to be red - not a counter in a log.

Owner 2026-12-16 (parent 15:32 Cairo): "الحارس يبقى أحمر على النتيجة مش على الطلب... `dispatched: 5 · skipped: 49`
وهو أخضر مش حارس، ده عدّاد في لوج."

Measured today: five dispatches went out between 12:22Z and 13:22Z, every one of them failed at its unit-test step
(`ModuleNotFoundError: No module named 'prune_lineups_index'`), and `health/lineups_dispatch.json` said
`decision: dispatched, reason: ""` for all four hours while `expected_lineups.json` sat at 09:28:37Z with a fixture
kicking off at 14:30Z. The counter was right about the request and silent about the result, so the run was green and
the file was frozen - the same shape as `map_ran_n` counting a start and `every served path compared matches the
committed file (0 compared)` returning zero.

What this guard reads, and the state each rule refuses to stay quiet about:
  * no `last_dispatch_result` at all  -> the record cannot tell a request from a result, which is today's silence
  * `last_dispatch_result == failure` -> the lane ran and did not publish; the counters will not say so
  * a kickoff inside the window and no successful run inside the hour -> the file the screen reads is frozen while
    a match is about to start
  * a published file older than the hour while a kickoff is in the window -> the same freeze, seen from the file
A run that is queued or in progress is green: it is answering, and it has the hour to do it.

usage:
    guard_lineups_dispatch_result.py
    guard_lineups_dispatch_result.py --record health/lineups_dispatch.json --expected expected_lineups.json --now ...
"""
import argparse
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MAX_SUCCESS_AGE_HOURS = 1.0   # a kickoff inside the 3-hour window and no successful publish for an hour is a frozen
                              # feed: the lane's own builds run every few minutes when it is healthy


def parse_utc(s):
    try:
        v = dt.datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None
    return v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)


def hours_since(stamp, now):
    at = parse_utc(stamp)
    if at is None:
        return None
    return (now - at).total_seconds() / 3600.0


def judge(rec, expected, now):
    """(ok, code, message) - what the record says about the lane, in the order that matters."""
    rec = rec or {}
    expected = expected or {}
    if not rec.get('result_checked_at_utc'):
        return (False, 'result_not_recorded',
                'the record has no result field: it counts what the centre asked for and cannot say what came back')
    result = rec.get('last_dispatch_result')
    run = rec.get('last_run_number')
    # Owner 2026-12-17 (parent 06:58 EET): the window is asked FIRST. Measured on refresh-centre #3640-#3643: four
    # consecutive runs went red on `last_run_failed` while the record said `0 kickoff(s) inside 3.0 h` - a guard red
    # every cycle in a period with no work turns red into wallpaper, and the failure it pointed at is a different
    # question. No work in the window is a logged skip, not a verdict.
    window = rec.get('kickoffs_in_window') or 0
    if window <= 0:
        return (True, 'no_kickoff_in_window',
                'no fixture kicks off inside %.1f h, so the lane has nothing to publish for' % (rec.get('window_hours') or 0))
    if result == 'failure':
        return (False, 'last_run_failed',
                'the last lineups run failed (run %s, %s); the dispatch counters do not move when it does'
                % (run, rec.get('last_run_conclusion')))
    if result == 'in_progress':
        return (True, 'a_run_is_answering', 'run %s is queued or in progress' % run)
    age = hours_since(rec.get('last_success_at_utc'), now)
    if age is None:
        return (False, 'no_success_recorded',
                'a kickoff is inside the window and no successful lineups run is recorded')
    if age > MAX_SUCCESS_AGE_HOURS:
        return (False, 'no_success_in_hour',
                'a kickoff is inside the window and the last successful lineups run was %.1f h ago (%s)'
                % (age, rec.get('last_success_at_utc')))
    file_age = hours_since(expected.get('generated_at'), now)
    if file_age is None:
        return (False, 'published_file_never_written',
                'expected_lineups.json carries no generated_at, so nothing says when it last published')
    if file_age > MAX_SUCCESS_AGE_HOURS:
        return (False, 'published_file_stale',
                'expected_lineups.json was written %.1f h ago (%s) with a kickoff inside the window'
                % (file_age, expected.get('generated_at')))
    return (True, 'published',
            'the last run succeeded (%s), the last success was %.1f h ago and the file was written %.1f h ago'
            % (rec.get('last_success_at_utc'), age, file_age))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--record', default=os.path.join(ROOT, 'health', 'lineups_dispatch.json'))
    ap.add_argument('--expected', default=os.path.join(ROOT, 'expected_lineups.json'))
    ap.add_argument('--now', default=None)
    args = ap.parse_args(argv)
    now = (dt.datetime.strptime(args.now.replace('Z', '+0000'), '%Y-%m-%dT%H:%M:%S%z') if args.now
           else dt.datetime.now(dt.timezone.utc))
    rec, expected = {}, {}
    for path, target in ((args.record, rec), (args.expected, expected)):
        try:
            with open(path, encoding='utf-8') as f:
                target.update(json.load(f) or {})
        except (OSError, ValueError) as e:
            print("WARN guard_lineups_dispatch_result: an input could not be read; nothing measured here, and the run continues")
            print('::warning::lineups dispatch result: cannot read %s (%s)' % (path, e))
    ok, code, message = judge(rec, expected, now)
    if ok:
        print('lineups dispatch result: ok (%s) - %s' % (code, message))
        return 0
    print('::error::lineups dispatch result: %s - %s' % (code, message))
    return 1


if __name__ == '__main__':
    sys.exit(main())
