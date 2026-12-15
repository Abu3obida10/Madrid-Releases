#!/usr/bin/env python3
"""Is the news ticker due, or is the published file younger than the lane's own clock?

Owner 2026-12-15 (parent 14:18 Cairo): «بوابة الطازجية بـ١٠ دقايق — لو news.json أحدث من ١٠ دقايق، الران يخرج في
ثواني من غير بناء ولا نشر.» Measured the same hour: 39 runs in 60 minutes, all triggered by a completed
live-lane-mirror run (the mirror completes about every 60-90 seconds) and the cron firing zero times in sixteen hours
(newest `schedule` run 2026-12-14T20:05:46Z). So the trigger cannot be removed without stopping the file, and the
lane needs a cheap way to say "not yet" without building, committing or pushing.

The number the gate is judged by: 39 runs in the hour before 12:15Z, and the target is close to 6 - one run every ten
minutes. This script answers with `due=true` only when the published file is older than `--min-age-minutes`, so the
twenty runs that arrive in between exit in seconds.

A file that cannot be read, has no `updated_at`, or carries a stamp that is not a time is DUE: a gate that cannot
measure must not be the reason the ticker stops.
"""
import argparse
import datetime
import json
import os
import sys


def age_minutes(doc, now=None):
    """Minutes since the file's own `updated_at`, or None when it cannot be measured."""
    stamp = str((doc or {}).get('updated_at') or '').strip()
    if not stamp:
        return None
    try:
        t = datetime.datetime.strptime(stamp[:19], '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return None
    now = now or datetime.datetime.utcnow()
    return (now - t).total_seconds() / 60.0


def due(doc, min_age_minutes, now=None):
    """(True/False, the age in minutes or None) - unmeasurable is due."""
    age = age_minutes(doc, now)
    if age is None:
        return True, None
    return age >= min_age_minutes, age


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--file', default='news.json')
    ap.add_argument('--min-age-minutes', type=float, default=10.0)
    ap.add_argument('--output', default=os.environ.get('GITHUB_OUTPUT'))
    a = ap.parse_args(argv)
    try:
        with open(a.file, encoding='utf-8') as fh:
            doc = json.load(fh)
        readable = True
    except (OSError, ValueError) as e:
        doc, readable = {}, False
        print('news_ticker_due: %s could not be read (%s), so the ticker is due' % (a.file, e))
    is_due, age = due(doc, a.min_age_minutes)
    if readable and age is not None:
        print('news_ticker_due: %s updated_at %s is %.1f min old (gate %.0f min) -> %s'
              % (a.file, doc.get('updated_at'), age, a.min_age_minutes, 'due' if is_due else 'not due'))
    elif readable:
        print('news_ticker_due: %s carries no usable updated_at, so the ticker is due' % a.file)
    if a.output:
        with open(a.output, 'a', encoding='utf-8') as fh:
            fh.write('due=%s\n' % ('true' if is_due else 'false'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
