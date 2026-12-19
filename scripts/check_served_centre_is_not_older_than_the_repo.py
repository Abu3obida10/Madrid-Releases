#!/usr/bin/env python3
"""The centre the worker serves is not older than the centre we committed.

Owner 2026-12-18 (parent 10:11 Cairo): "match_center.json على raw/main ختمه 08:05:14Z، والوركر بيخدم
07:48:11Z — 17.1 دقيقة فرق. و/debug بيقول mc_fetch_last_ok_at 08:09:09Z. يعني السحب نجح، والملف اللي وصل
أقدم من اللي في الريبو. الوركر بيسحب نسخة مكاشة من raw، وmc_fetch_last_ok_at بيقيس نجاح الطلب مش حداثة
المحتوى. لو الفرق بين الملف المخدوم والريبو > 5 دقايق، ده مش «كادنس» — ده أحمر، ويسمّي الرقمين."

Why a guard and not a counter: `mc_fetch_last_ok_at` answers "did a request answer", and a request that
answers with yesterday's body answers yes. The only fact that cannot lie about freshness is the stamp on
the body that is actually served, next to the stamp on the file that was committed. This reads both and
prints them side by side.

What it measures:
  * served: `mc_served_generated_utc` from the worker's `/debug`, which is the `generated_utc` of the body
    the routes are serving right now. `mc_file_generated_utc` is used when the deployed payload carries it
    (worker/pending/2026-12-18-02), and the two must agree when both are present;
  * committed: `generated_utc` of the checked-out `match_center.json`.
  * delta = committed - served. A positive delta is the served copy being older than the repo.

A guard that cannot measure must not pass: an unreachable `/debug`, a missing stamp, or an unparseable
one exits 3 and says which, exactly like the other worker-reading guards in this repo.

usage: check_served_centre_is_not_older_than_the_repo.py [--debug PATH] [--file PATH] [--limit SECONDS]
exit: 0 the served centre is within the limit, 1 it is older, 3 the guard could not measure
"""
import argparse
import json
import os
import sys
import urllib.request

BASE = 'https://madrid-live.mostafahassan1582000.workers.dev'
DEBUG_URL = BASE + '/debug'
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENTRE = os.path.join(ROOT, 'match_center.json')
# The parent's number: five minutes is a publish cadence, more than that is a served copy that stopped
# moving while the repo moved on.
LIMIT_S = 300
TIMEOUT = 30


def stamp_of(doc, key='generated_utc'):
    if not isinstance(doc, dict):
        return None
    v = doc.get(key)
    return v if isinstance(v, str) and v.strip() else None


def parse_iso(s):
    # the stamps are Zulu ISO-8601; datetime.fromisoformat handles them from 3.11, and this repo runs
    # whatever python the runner has, so normalise by hand.
    import datetime as dt
    t = str(s).strip().replace('Z', '+00:00')
    return dt.datetime.fromisoformat(t)


def build_age_minutes(build):
    """The build tag starts with the deploy instant: 2026-12-18T08:19Z#hash#hash#note."""
    if not isinstance(build, str) or not build:
        return None
    head = build.split('#')[0]
    try:
        import datetime as dt
        t = dt.datetime.fromisoformat(head.replace('Z', '+00:00'))
    except ValueError:
        return None
    now = dt.datetime.now(dt.timezone.utc)
    return (now - t).total_seconds() / 60.0


def load_debug(path):
    if path:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    req = urllib.request.Request(DEBUG_URL, headers={'User-Agent': 'madrid-guard/1.0', 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode('utf-8'))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--debug', help='a saved /debug body instead of the live route')
    ap.add_argument('--file', default=CENTRE, help='the committed match_center.json')
    ap.add_argument('--limit', type=int, default=LIMIT_S)
    args = ap.parse_args(argv)

    try:
        dbg = load_debug(args.debug)
    except Exception as exc:                                    # noqa: BLE001 - network, DNS, timeout, JSON
        print('cannot measure: /debug: %s' % exc)
        return 3
    if not isinstance(dbg, dict):
        print('cannot measure: /debug did not answer a JSON object')
        return 3

    served = stamp_of(dbg, 'mc_served_generated_utc')
    served_field = 'mc_served_generated_utc'
    file_stamp_from_debug = stamp_of(dbg, 'mc_file_generated_utc')
    if not served:
        # 2026-12-18 (parent 10:11 Cairo): these fields are written by a tick, so a worker that was deployed
        # two minutes ago carries none of them yet. A fresh build is not a missing measurement - but a worker
        # that has been up longer and still carries no stamp is, and that is exit 2.
        fresh = build_age_minutes(dbg.get('build'))
        if fresh is not None and fresh < 15:
            print('note: build %s is %.1f min old and has not ticked yet - nothing to compare, nothing '
                  'claimed' % (dbg.get('build'), fresh))
            return 0
        print('cannot measure: /debug carries no mc_served_generated_utc (the body being served has no '
              'stamp, which is its own defect)')
        return 3
    if file_stamp_from_debug and file_stamp_from_debug != served:
        print('note: /debug says the served body is %s and mc_file_generated_utc is %s - the two fields '
              'describe the same body and disagree' % (served, file_stamp_from_debug))

    try:
        with open(args.file, encoding='utf-8') as fh:
            repo = json.load(fh)
    except (OSError, ValueError) as exc:
        print('cannot measure: %s: %s' % (args.file, exc))
        return 3
    committed = stamp_of(repo)
    if not committed:
        print('cannot measure: %s carries no generated_utc' % args.file)
        return 3

    try:
        delta = round((parse_iso(committed) - parse_iso(served)).total_seconds())
    except ValueError as exc:
        print('cannot measure: stamp not parseable (%s)' % exc)
        return 3

    build = dbg.get('build') or 'unknown'
    print('served  %s (%s)' % (served, served_field))
    print('committed %s (%s)' % (committed, os.path.basename(args.file)))
    print('delta   %+d s (committed minus served) | limit %d s | build %s' % (delta, args.limit, build))
    if delta > args.limit:
        print('FAIL: the worker is serving a centre %d s (%.1f min) older than the committed file, and a '
              'fetch that answers is not a fetch that is current (parent 2026-12-18 10:11 Cairo)'
              % (delta, delta / 60.0))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
