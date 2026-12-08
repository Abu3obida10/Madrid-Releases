#!/usr/bin/env python3
"""A reader that has not read its source is not healthy.

docs/reader-freshness.md states the rule: every reader writes the time it last read its source, and health fails when
that time is older than a number in scripts/feed_gate/limits.json. This checks the day listing
(pipeline/ys_day_layer.json) against that number.

Why it exists (2026-12-08): the day-listing step failed at its fetch on the runner for a day while the workflow treated
it as a warning, so the lane looked green and its layer stayed eighteen hours old. A number in a file can be tested;
"looks fresh" is what let that through.

Usage: check_layer_freshness.py [--now ISO8601] [--layer PATH] [--limits PATH]
Exit 0 when fresh or when no number is configured for the file, 1 when stale or unreadable.
"""
import argparse
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_LAYER = os.path.join(ROOT, 'pipeline', 'ys_day_layer.json')
DEFAULT_LIMITS = os.path.join(ROOT, 'scripts', 'feed_gate', 'limits.json')


def stale_after_hours(limits_path, key):
    with open(limits_path, encoding='utf-8') as fh:
        limits = json.load(fh) or {}
    table = limits.get('source_read_stale_after_hours') or {}
    value = table.get(key)
    return float(value) if value is not None else None


def check(layer_path, limits_path, now=None):
    """(ok, message). ok is True when fresh, unconfigured or unreadable-by-design is never True."""
    now = now or dt.datetime.now(dt.timezone.utc)
    key = os.path.relpath(layer_path, ROOT).replace(os.sep, '/')
    limit = stale_after_hours(limits_path, key)
    if limit is None:
        return True, '%s: no source_read_stale_after_hours configured, not judged' % key
    try:
        with open(layer_path, encoding='utf-8') as fh:
            doc = json.load(fh) or {}
    except Exception as e:  # noqa: BLE001 - an unreadable layer is not fresh, it is unknown
        return False, '%s: unreadable (%s)' % (key, e)
    stamp = str(doc.get('source_read_at') or doc.get('generated_at') or '')
    if not stamp.strip() and isinstance(doc.get('competitions'), dict):
        # competition_standings.json: updated_at is a content stamp and does not move when nothing changed, so the
        # read time is the newest per-competition fetched_at (2026-12-08, parent: it sat dead for six hours behind a
        # green gate because the gate judged shape, not age).
        stamp = max((str(v.get('fetched_at') or '') for v in doc['competitions'].values() if isinstance(v, dict)),
                    default='')
    try:
        at = dt.datetime.strptime(stamp[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return False, '%s: no readable source_read_at (%r)' % (key, stamp)
    age = (now - at).total_seconds() / 3600.0
    if age > limit:
        return False, ('%s: its source was last read %s, %.1f hours ago, over the %.1f hour limit - the lane is not '
                       'reading its source' % (key, stamp, age, limit))
    return True, '%s: source read %s, %.1f hours ago, inside the %.1f hour limit' % (key, stamp, age, limit)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--layer', default=DEFAULT_LAYER)
    ap.add_argument('--limits', default=DEFAULT_LIMITS)
    ap.add_argument('--now')
    a = ap.parse_args(argv)
    now = None
    if a.now:
        now = dt.datetime.strptime(a.now[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
    ok, message = check(a.layer, a.limits, now)
    print(message)
    if not ok:
        print('::error::' + message)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
