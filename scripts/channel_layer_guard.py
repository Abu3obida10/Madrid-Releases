#!/usr/bin/env python3
"""Say out loud when the channel layer is stale, and refuse only when it is too old to trust.

Why: channel_ys_layer.json sat stale from 01:35Z to 08:14Z on 2026-12-06 because the workflow that
refreshed it stopped firing, and nothing in the pipeline noticed - the publish kept going out with
whatever the layer last said. A stale footer is invisible to everyone; a log line is not.

Two stages, because a stale timestamp and a wrong channel are not the same thing:
  * older than --warn-hours (4): one loud warning line naming the age. The build carries on.
    A channel read four hours ago is still the channel; channels do not move during a match.
  * older than --max-hours (12, a full match day): exit 1. Past that the layer is not describing
    today and publishing from it is a guess.

Usage: channel_layer_guard.py [--warn-hours 4] [--max-hours 12] [--path channel_ys_layer.json]
"""
import datetime
import json
import os
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(argv):
    warn_h = 4.0
    max_h = 12.0
    path = os.path.join(ROOT, 'channel_ys_layer.json')
    i = 1
    while i < len(argv):
        if argv[i] == '--warn-hours':
            i += 1
            warn_h = float(argv[i])
        elif argv[i] == '--max-hours':
            i += 1
            max_h = float(argv[i])
        elif argv[i] == '--path':
            i += 1
            path = argv[i]
        i += 1
    try:
        doc = json.load(open(path, encoding='utf-8'))
    except OSError as e:
        print('::error::CHANNELS LANE STALE: %s could not be read (%s)' % (path, e))
        return 1
    updated = doc.get('updated') or ''
    rows = len(doc.get('matches') or [])
    try:
        stamp = datetime.datetime.strptime(updated, '%Y-%m-%dT%H:%M:%SZ')
    except Exception:
        print('::error::CHANNELS LANE STALE: %s carries no readable updated stamp (%r), %d rows'
              % (path, updated, rows))
        return 1
    age_h = (datetime.datetime.utcnow() - stamp).total_seconds() / 3600.0
    print('channel_ys_layer.json updated=%s rows=%d age=%.1f h (warn %.1f h, fail %.1f h)'
          % (updated, rows, age_h, warn_h, max_h))
    if age_h > max_h:
        print('::error::CHANNELS LANE STALE: the layer is %.1f h old, past the %.1f h limit, so it is no longer '
              'describing today. Refusing to publish channels from it.' % (age_h, max_h))
        return 1
    if age_h > warn_h:
        print('::warning::CHANNELS LANE DID NOT RUN: channel_ys_layer.json is %.1f h old (last %s). Channels are '
              'being published from a layer that old - correct for a fixture that has not kicked off, but the '
              'refresh is not happening and that is the thing to fix.' % (age_h, updated))
    else:
        print('CHANNELS LANE: layer is fresh (%.1f h), nothing to flag' % age_h)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
