#!/usr/bin/env python3
"""Read a channels-lane file, and say whether the read could be pinned to a commit.

Why this exists
---------------
The lane judges "is this file moving" from the latest commit that touched it, not from the CDN copy of `main` -
`raw.githubusercontent.com/.../main/<file>` lags about 22 minutes, and a lagged copy is indistinguishable from a
stalled lane. That judgement needs `api.github.com/.../commits?path=<file>`, which is limited to 60 calls an hour per
address. When the limit is gone the answer is not "the file is fine": it is **unknown**, and a counter that prints
`ok` because it could not ask is the defect this script exists to prevent (parent 2026-12-18 04:08 EET: «`remaining
= 0` معناه إن أي حارس عندك بيقرا الـAPI هيقول «مش عارف» — و«مش عارف» لازم يبان كده، مش يعدّي كنجاح»).

What it does
------------
* asks the commits API for the newest sha touching the file;
* pinned to that sha, downloads the file and reads its own stamp;
* when the API cannot answer (quota exhausted, no network, an error body), it falls back to `main` with a
  cache-buster and says so: `mode: main_cachebust`, `sha: null`, and `freshness: unknown`;
* `--judge` turns that into an exit code: 0 only when the read was pinned to a sha AND the file is newer than the
  `--newer-than` stamp; 3 when the answer is unknown; 1 when the file is pinned and not newer.

Usage
-----
    python3 lane_read.py match_center.json
    python3 lane_read.py match_center.json --judge --newer-than 2026-12-18T00:43:22Z
    python3 lane_read.py match_center.json --out /tmp/feed/match_center.json
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

REPO = 'Abu3obida10/Madrid-Releases'
API = 'https://api.github.com/repos/%s/commits?path=%%s&per_page=1' % REPO
RAW = 'https://raw.githubusercontent.com/%s/%%s/%%s' % REPO
# 2026-12-18 (parent 16:15 Cairo): feed_built_utc first. On pipeline/channels_freq_feed.json generated_at_utc is
# the CONTENT's stamp (match_center.json's own), so a lane that took it as the file's age read a frozen centre as
# the age of the feed. Only that feed carries feed_built_utc, so every other file keeps the order it had.
STAMP_KEYS = ('feed_built_utc', 'built_utc', 'generated_utc', 'generated_at_utc', 'updated', 'updated_at')
UA = {'User-Agent': 'channels-lane-read'}


def get(url, timeout=45):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def quota_left():
    """(remaining, reset_epoch) - or (None, None) when the answer itself could not be read."""
    try:
        doc = json.loads(get('https://api.github.com/rate_limit', timeout=20))
        rate = doc.get('rate') or {}
        return rate.get('remaining'), rate.get('reset')
    except Exception:                                             # noqa: BLE001 - unreadable is unknown
        return None, None


def latest_sha(path):
    """(sha, reason). `sha` is None when the API could not answer, and `reason` says why."""
    try:
        body = get(API % path)
    except urllib.error.HTTPError as exc:
        return None, 'commits API HTTP %s' % exc.code
    except Exception as exc:                                      # noqa: BLE001
        return None, 'commits API unreachable (%s)' % exc
    try:
        doc = json.loads(body)
    except ValueError:
        return None, 'commits API returned non-JSON'
    if not isinstance(doc, list):
        # a rate-limit body is a dict: {"message": "API rate limit exceeded ..."}
        msg = (doc or {}).get('message') if isinstance(doc, dict) else None
        return None, 'commits API answered with no commit list (%s)' % (msg or type(doc).__name__)
    if not doc:
        return None, 'no commit touches this path'
    return doc[0].get('sha'), None


def stamp_of(doc):
    for key in STAMP_KEYS:
        if isinstance(doc, dict) and doc.get(key):
            return key, doc[key]
    return None, None


def read(path, out=None):
    sha, why = latest_sha(path)
    mode = 'sha' if sha else 'main_cachebust'
    if sha:
        url = RAW % (sha, path)
    else:
        url = (RAW % ('main', path)) + '?cb=%d' % time.time_ns()
    try:
        body = get(url)
    except Exception as exc:                                      # noqa: BLE001
        return {'path': path, 'mode': mode, 'sha': sha, 'error': 'download failed: %s' % exc,
                'freshness': 'unknown', 'why': why}
    if out:
        parent = os.path.dirname(out)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(out, 'wb') as fh:
            fh.write(body)
    key = value = None
    try:
        key, value = stamp_of(json.loads(body))
    except ValueError:
        pass
    return {'path': path, 'mode': mode, 'sha': sha, 'bytes': len(body),
            'stamp_key': key, 'stamp': value,
            'freshness': 'pinned' if sha else 'unknown',
            'why': why, 'out': out}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('path')
    ap.add_argument('--out')
    ap.add_argument('--judge', action='store_true',
                    help='exit 0 only when the read is pinned to a sha and newer than --newer-than')
    ap.add_argument('--newer-than', default='')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    result = read(a.path, a.out)
    if a.json or not a.judge:
        print(json.dumps(result, ensure_ascii=False))
    if not a.judge:
        return 0 if 'error' not in result else 2
    if result.get('freshness') != 'pinned':
        left, reset = quota_left()
        print('::warning::lane read of %s is UNKNOWN, not fresh: %s (api remaining=%s reset=%s)'
              % (a.path, result.get('why') or 'no sha', left, reset))
        return 3
    stamp = str(result.get('stamp') or '')
    if not a.newer_than:
        print('pinned at %s, stamp %s' % (result['sha'][:8], stamp))
        return 0
    if stamp and stamp > a.newer_than:
        print('pinned at %s and moved: %s > %s' % (result['sha'][:8], stamp, a.newer_than))
        return 0
    print('pinned at %s but not newer: %s <= %s' % (result['sha'][:8], stamp or 'no stamp', a.newer_than))
    return 1


if __name__ == '__main__':
    sys.exit(main())
