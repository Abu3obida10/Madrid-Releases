#!/usr/bin/env python3
"""Fail the build when the channel layer is too old to publish from.

Why: channel_ys_layer.json sat stale from 01:35Z to 08:14Z on 2026-12-06 because the workflow that
refreshed it stopped firing, and nothing in the pipeline noticed - the publish kept going out with
whatever the layer last said. A stale footer is invisible to everyone; a red build is not.

Usage: channel_layer_guard.py [--max-hours 4] [--path channel_ys_layer.json]
Exit 1 (with the age printed) when the layer is undated or older than the limit.
"""
import datetime
import json
import os
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(argv):
    max_h = 4.0
    path = os.path.join(ROOT, 'channel_ys_layer.json')
    i = 1
    while i < len(argv):
        if argv[i] == '--max-hours':
            i += 1
            max_h = float(argv[i])
        elif argv[i] == '--path':
            i += 1
            path = argv[i]
        i += 1
    try:
        doc = json.load(open(path, encoding='utf-8'))
    except OSError as e:
        print('STALE CHANNEL LAYER: %s could not be read (%s)' % (path, e))
        return 1
    updated = doc.get('updated') or ''
    rows = len(doc.get('matches') or [])
    try:
        stamp = datetime.datetime.strptime(updated, '%Y-%m-%dT%H:%M:%SZ')
    except Exception:
        print('STALE CHANNEL LAYER: %s carries no readable updated stamp (%r), %d rows' % (path, updated, rows))
        return 1
    age_h = (datetime.datetime.utcnow() - stamp).total_seconds() / 3600.0
    print('channel_ys_layer.json updated=%s rows=%d age=%.1f h (limit %.1f h)' % (updated, rows, age_h, max_h))
    if age_h > max_h:
        print('STALE CHANNEL LAYER: the layer is %.1f h old, so any channel it would publish is a guess about '
              'today. Refresh it before publishing channels.' % age_h)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
