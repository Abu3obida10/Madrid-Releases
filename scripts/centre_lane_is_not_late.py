#!/usr/bin/env python3
"""The centre lane is not late: the worker's own clock says so, or this fails.

Owner 2026-12-15 (parent 15:18 Cairo). `/debug` already measures every published lane against its ceiling
(`lane_ages.lanes`, each `{stamp, hours, max_h, state}`), and it read `match_center.json` as `LATE` for 1.7 hours
while the lane's own runs were failing. The measurement existed; nothing failed on it. This is the failing.

Two decisions are in the code, both stated here because they are the load-bearing part:

  * the age is measured against the worker's own `lane_ages.at`, not against this runner's clock, so a runner with a
    skewed clock cannot move the verdict;
  * only the file this lane publishes is fatal. A lane that is late is a fact about that lane, and the centre lane
    failing for `match_scorers.json` or `news.json` would make this run red for work it cannot do. Every other lane
    that is late is printed, with its numbers, as a warning - visible, not fatal.

`--url` must be called with a cache-buster by the caller: `/debug` is edge-cached and a guard reading the cache would
stay green on a stale copy, which is worse than no guard.
"""
import argparse
import json
import sys
import urllib.request

OWN = 'match_center.json'


def lanes_of(doc):
    state = doc.get('state') if isinstance(doc.get('state'), dict) else doc
    la = (state or {}).get('lane_ages') or {}
    if not isinstance(la, dict) or not la.get('lanes'):
        raise SystemExit('the document carries no lane_ages.lanes - a guard with nothing to read is not green')
    return la.get('at'), la['lanes']


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', default=None, help='the worker /debug URL, with a cache-buster')
    ap.add_argument('--file', default=None, help='a saved /debug document instead of a fetch')
    ap.add_argument('--own', default=OWN)
    a = ap.parse_args(argv)

    if a.file:
        doc = json.load(open(a.file, encoding='utf-8'))
    elif a.url:
        req = urllib.request.Request(a.url, headers={'User-Agent': 'MadridTV-LiveScores/1.0 (lane guard)'})
        with urllib.request.urlopen(req, timeout=20) as fh:
            doc = json.loads(fh.read().decode('utf-8'))
    else:
        raise SystemExit('one of --url or --file is required')

    at, lanes = lanes_of(doc)
    own = lanes.get(a.own)
    if own is None:
        raise SystemExit('lane_ages carries no %s - the guard cannot judge a file it was not given' % a.own)

    late = [(k, v) for k, v in sorted(lanes.items()) if str((v or {}).get('state')).upper() == 'LATE']
    for k, v in late:
        line = 'lane %-26s stamp %s  %s h of %s  %s' % (k, v.get('stamp'), v.get('hours'), v.get('max_h'),
                                                        v.get('state'))
        if k == a.own:
            print('::error::CENTRE LANE: ' + line)
        else:
            print('::warning::another lane is late, not this one: ' + line)

    print('lane_ages read at %s: %d lane(s), %d late, own %s is %s (%s h of %s)'
          % (at, len(lanes), len(late), a.own, own.get('state'), own.get('hours'), own.get('max_h')))
    if str(own.get('state')).upper() == 'LATE':
        print('::error::CENTRE LANE: %s is %s h old against a %s h ceiling - the file the app reads is late'
              % (a.own, own.get('hours'), own.get('max_h')))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
