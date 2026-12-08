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

Owner 2026-12-08 (parent, second pass): bytes alone cry wolf. live_ticks.json is served compact and committed
pretty-printed, so a byte comparison fails on 541 KB of indentation on every run, forever, and a check that always
fails teaches everyone to ignore the one that matters. So the verdict is about content:

  match             the two sides carry the same document
  formatting only   the same document, different whitespace (not a failure)
  stamp only        the same document apart from its own updated_at (not a failure)
  content differs   same volume of values, different values - a live snapshot, a newer build (warning)
  content lost      the served body carries fewer values than the committed one (failure)
  unparseable       one side is not JSON, so nothing can be compared (failure)
  not measured      the worker did not answer (429, timeout, any transport failure), so nothing was compared

Owner 2026-12-08 (parent): `not measured` is a third state and it is not `content lost`. The run of 2026-12-08
printed "1434 of 1434 paths differ, 1434 of them a failure" while every one of those lines said `served 429 ...
the worker does not answer this path` - a red verdict about a comparison that never happened. That is the lying
green in reverse: a guard that always fails for a reason that is not the file teaches everyone to ignore it, and
then the day it says a file really lost content nobody believes it. Exit 1 means a file failed, exit 2 means the
check could not measure, and the two are printed in different words.

Byte counts are printed as context, never as the verdict. Exit 1 only on a failure, so the run turns red for a
served file that lost content, and stays quiet about a file that is merely newer.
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
UA = {'User-Agent': 'madrid-served-check'}
STAMPS = ('updated_at', 'generated_at', 'generated_utc', 'refreshed_at', 'updated')
FAILING = ('content lost', 'unparseable')
UNMEASURED = 'not measured'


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
    if not isinstance(doc, dict):
        return None
    for k in STAMPS:
        if isinstance(doc.get(k), str):
            return doc[k]
    return None


def canon(doc, drop_stamps=False):
    if drop_stamps and isinstance(doc, dict):
        doc = {k: v for k, v in doc.items() if k not in STAMPS}
    return json.dumps(doc, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def values(doc):
    """How many values the document carries. A served body that carries fewer has lost content, whatever it says."""
    if isinstance(doc, dict):
        return sum(values(v) for v in doc.values())
    if isinstance(doc, list):
        return sum(values(v) for v in doc)
    return 1


def compare(pair):
    """None when the two sides agree, else (path, verdict, detail)."""
    path, rel = pair
    local = open(os.path.join(ROOT, rel), 'rb').read()
    try:
        served = get('%s/v1/file/%s' % (WORKER, path))
    except urllib.error.HTTPError as e:
        return (path, UNMEASURED, 'served HTTP %d; nothing was compared, committed %d bytes'
                % (e.code, len(local)))
    except Exception as e:  # noqa: BLE001
        return (path, UNMEASURED, 'served: %s; nothing was compared, committed %d bytes' % (e, len(local)))
    sizes = 'served %d, committed %d bytes' % (len(served), len(local))
    if hashlib.sha256(served).hexdigest() == hashlib.sha256(local).hexdigest():
        return None
    try:
        s = json.loads(served)
    except Exception as e:  # noqa: BLE001
        return (path, 'unparseable', '%s; the served body is not JSON (%s)' % (sizes, e))
    try:
        c = json.loads(local)
    except Exception as e:  # noqa: BLE001
        return (path, 'unparseable', '%s; the committed file is not JSON (%s)' % (sizes, e))
    if canon(s) == canon(c):
        return (path, 'formatting only', sizes)
    if canon(s, True) == canon(c, True):
        return (path, 'stamp only', '%s; served updated %s, committed updated %s'
                % (sizes, stamp(s), stamp(c)))
    vs, vc = values(s), values(c)
    detail = '%s; served updated %s, committed updated %s; values served %d, committed %d' % (
        sizes, stamp(s), stamp(c), vs, vc)
    if vs < vc:
        return (path, 'content lost', detail)
    return (path, 'content differs', detail)


def main():
    pairs, dirs = served_paths()
    print('route table: %d directory route(s) %s, %d root json files in the repo, %d paths to compare'
          % (len(dirs), dirs, len([p for p in pairs if '/' not in p[0]]), len(pairs)), flush=True)
    rows = []
    done = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        for row in pool.map(compare, pairs):
            done += 1
            if done % 200 == 0:
                print('  ... %d/%d compared, %d differ' % (done, len(pairs), len(rows)), flush=True)
            if row is not None:
                rows.append(row)
    if not rows:
        print('every served path matches the committed file (%d compared)' % len(pairs))
        return 0
    failing = [r for r in rows if r[1] in FAILING]
    unmeasured = [r for r in rows if r[1] == UNMEASURED]
    for path, verdict, detail in sorted(rows):
        print('  %-46s %-16s %s' % (path, verdict, detail))
    compared = len(pairs) - len(unmeasured)
    print('\n%d of %d paths compared: %d differ, %d of them a failure; %d path(s) could not be read and were not '
          'compared' % (compared, len(pairs), len(rows) - len(unmeasured), len(failing), len(unmeasured)))
    if failing:
        return 1
    if unmeasured:
        print('not a pass: %d path(s) were never compared because the worker did not answer - the files may be '
              'fine, this run has no opinion' % len(unmeasured))
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
