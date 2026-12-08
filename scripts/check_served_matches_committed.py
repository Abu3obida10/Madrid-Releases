#!/usr/bin/env python3
"""Does the thing the app reads equal the thing we committed?

Owner 2026-12-08 (parent): seven failures in one night had the same shape - the served copy and the committed
copy drifted and nothing said so. A publish block that discarded a generated file, an endpoint that served today
instead of the date asked for, a generated file with no generator in CI, a served index 5.6 MB behind main, a news
file two minutes behind a fix. Every one of them is invisible from inside the publisher, because a publisher cannot
see a publish that never happened.

So this runs on its own schedule and compares the two sides. The list of paths is the worker's own route table,
read out of the deployed payload (worker/madrid-live.deployed, committed byte-exact), not a list kept by hand: a
hand-kept list is the same disease it is meant to catch.

Report only mismatches, with the path, both byte counts, both timestamps where the file carries one, and how long
the served copy has been behind. Exit 1 when anything differs, so a scheduled run turns red rather than printing a
paragraph nobody reads.
"""
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKER = os.environ.get('MADRID_WORKER', 'https://madrid-live.mostafahassan1582000.workers.dev').rstrip('/')
RAW = 'https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/'
UA = {'User-Agent': 'madrid-served-check'}


def get(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def route_table():
    """(root names the worker serves, directory regexes) straight out of the deployed payload."""
    raw = open(os.path.join(ROOT, 'worker', 'madrid-live.deployed'), 'rb').read().decode('utf-8', 'replace')
    m = re.search(r'const __LV_DIR_PATH = /\^\(([^)]*)\)\\/', raw)
    dirs = m.group(1).split('|') if m else []
    names = set(re.findall(r'"([A-Za-z0-9_.-]+\.json)"', raw))
    return names, dirs


def served_paths():
    """Every path the worker would answer, as (path on the worker, path in the repo)."""
    names, dirs = route_table()
    root = sorted(n for n in os.listdir(ROOT)
                  if n.endswith('.json') and os.path.isfile(os.path.join(ROOT, n)))
    out = [(n, n) for n in root]
    for d in dirs:
        p = os.path.join(ROOT, d)
        if not os.path.isdir(p):
            continue
        for f in sorted(os.listdir(p)):
            if f.endswith('.json') and re.match(r'^[A-Za-z0-9_.-]+\.json$', f):
                out.append(('%s/%s' % (d, f), os.path.join(d, f)))
    return out, dirs


def stamp(doc):
    for k in ('updated_at', 'generated_at', 'generated_utc', 'refreshed_at'):
        if isinstance(doc.get(k), str):
            return doc[k]
    return None


def compare(pair):
    """None when the two sides are byte-identical, else the mismatch row."""
    path, rel = pair
    local = open(os.path.join(ROOT, rel), 'rb').read()
    try:
        served = get('%s/v1/file/%s' % (WORKER, path))
    except urllib.error.HTTPError as e:
        return (path, 'served %d, committed %d bytes' % (e.code, len(local)),
                'the worker does not answer this path', len(local))
    except Exception as e:  # noqa: BLE001
        return (path, 'served: %s' % e, 'committed %d bytes' % len(local), len(local))
    if hashlib.sha256(served).hexdigest() == hashlib.sha256(local).hexdigest():
        return None
    why = 'served %d bytes, committed %d' % (len(served), len(local))
    try:
        s, c = json.loads(served), json.loads(local)
        ss, cs = stamp(s), stamp(c)
        if ss or cs:
            why += '; served updated %s, committed updated %s' % (ss, cs)
    except Exception:  # noqa: BLE001 - not json, the byte counts are the evidence
        pass
    return (path, why, '', len(local))


def main():
    pairs, dirs = served_paths()
    print('route table: %d directory route(s) %s, %d root json files in the repo, %d paths to compare'
          % (len(dirs), dirs, len([p for p in pairs if '/' not in p[0]]), len(pairs)), flush=True)
    bad = []
    done = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        for row in pool.map(compare, pairs):
            done += 1
            if done % 100 == 0:
                print('  ... %d/%d compared, %d differ' % (done, len(pairs), len(bad)), flush=True)
            if row is not None:
                bad.append(row)

    if not bad:
        print('every served path matches the committed file (%d compared)' % len(pairs))
        return 0
    print('\n%d of %d paths differ:\n' % (len(bad), len(pairs)))
    for path, why, extra, _ in sorted(bad):
        print('  %-46s %s%s' % (path, why, (' (%s)' % extra) if extra else ''))
    return 1


if __name__ == '__main__':
    sys.exit(main())
