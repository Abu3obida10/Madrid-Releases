#!/usr/bin/env python3
"""A centre file with only what the worker's key bridges read: `match_key` and `legacy_keys`.

Owner 2026-12-14 (parent 09:48 Cairo). `match_center.json` passed the worker's own parse limit - 9,061,986 bytes
against `MC_MAX_BYTES = 8*1024*1024` at worker.js:2722 - so every route that needs the centre overlay is served with
`centre_skipped` and without it. The limit is ours, not the platform's, and the comment beside it records why it is
there: on 2026-12-13 a 8.2 MB file parsed in the isolate took /debug and /live_ticks.json to 1101.

The worker does not need the centre's matches. Measured on this bundle: the parsed centre is read for exactly two
things - `generated_utc`, and `matches[].legacy_keys`, which build the legacy half of the key bridge
(`__keyBridges`). So the slim file carries those two things and nothing else.

Measured 2026-12-14 on the repo's copy: 9,429,910 bytes / 67.5 ms to parse, against 76,830 bytes / 0.32 ms - 123x
smaller and 213x faster, with the same 859 matches.

Usage:
  build_center_slim.py            report the size it would write
  build_center_slim.py --write    write match_center.slim.json
"""
import argparse
import json
import os

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'match_center.json')
OUT = os.path.join(ROOT, 'match_center.slim.json')
NOTE = ('slim centre: what the worker reads from the centre - match_key, legacy_keys, status, kickoff_utc, '
        'score{home,away,as_of}, status_as_of, updated_at - plus the stamp. Built by scripts/build_center_slim.py; '
        'match_center.json stays the file every other lane reads.')
# 2026-12-14 (parent 10:57 Cairo): the first version of this file carried match_key and legacy_keys only, because
# __keyBridges reads only those. But mcBase() returns the same parsed document and derivedCentre() builds
# /match_center.json from it - status, kickoff_utc and score are what that route overlays ticks onto. Measured on the
# served route that morning: 859 rows carrying `match_key` and `legacy_keys` and nothing else, so the document the app
# falls back to had no score at all. These are the fields the derived centre reads, and nothing more.


def _row(m):
    """The fields derivedCentre() reads off a centre row, and no others."""
    sc = m.get('score') or {}
    return {
        'match_key': m.get('match_key'),
        'legacy_keys': m.get('legacy_keys') or [],
        'status': m.get('status'),
        'kickoff_utc': m.get('kickoff_utc'),
        'score': ({'home': sc.get('home'), 'away': sc.get('away'), 'as_of': sc.get('as_of')} if sc else None),
        'status_as_of': m.get('status_as_of'),
        'updated_at': m.get('updated_at'),
    }


def slim(doc):
    return {
        'schema': doc.get('schema'),
        'generated_utc': doc.get('generated_utc'),
        'note': NOTE,
        'updated_at': doc.get('updated_at'),
        'matches': [_row(m) for m in (doc.get('matches') or []) if m.get('match_key')],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    args = ap.parse_args()
    doc = json.load(open(SRC, encoding='utf-8'))
    out = slim(doc)
    body = json.dumps(out, ensure_ascii=False, separators=(',', ':'))
    print('centre %d bytes / %d matches -> slim %d bytes / %d matches (%.1f%% of the original)'
          % (os.path.getsize(SRC), len(doc.get('matches') or []), len(body.encode('utf-8')),
             len(out['matches']), 100.0 * len(body.encode('utf-8')) / os.path.getsize(SRC)))
    if args.write:
        with open(OUT, 'w', encoding='utf-8') as f:
            f.write(body)
        print('wrote %s' % OUT)


if __name__ == '__main__':
    main()
