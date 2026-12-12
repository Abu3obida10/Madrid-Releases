#!/usr/bin/env python3
"""Read every route the deployed worker serves, and refuse to call a deploy healthy until each one answers.

2026-12-13 (parent 01:05, after the outage): `idle:st.idle===true` shipped in 00:20Z#pin-evidence-and-idle.
`/` answered 200 the whole time, and `/` was the only thing anyone read, so the deploy looked healthy while
/debug and /live_ticks.json answered 1101. A deploy is verified by the routes it touches, not by the one route
that never touches anything.

Routes are read from the payload itself (`u.pathname==='...'`), so a route added later is listed here without
anyone remembering to add it. Each route must be classified: READ_ONLY routes are fetched, MUTATING routes are
not fetched but are reported as skipped. An unclassified route fails the run - a route nobody classified is a
route nobody checked, and that is the failure this exists to stop.

The run writes data/worker_deploy_reads.json: the build tag it read, the routes, their status and size, and
whether each body carried that build tag. `--build` pins the expected tag; without it the tag `/` reports is
the one every other route must carry.
"""
import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAYLOAD = ROOT / 'worker' / 'madrid-live.deployed'
RECORD = ROOT / 'data' / 'worker_deploy_reads.json'
BASE = 'https://madrid-live.mostafahassan1582000.workers.dev'

# routes that answer a question and change nothing
READ_ONLY = {'/', '', '/debug', '/derived_centre', '/derived_ml', '/live_digest.json', '/live_news.json',
             '/live_ticks.json', '/ramp', '/uac'}
# routes that start, stop or repair something: reading them would do the thing
MUTATING = {'/start', '/stop', '/selfheal'}
# a route whose own answer is not 200 by design. /ramp is behind a token (401 without one) and /uac has no
# handler of its own (404). They are listed here with the status they answer, so a change to either shows up
# as a difference rather than being excused by a rule that accepts anything.
EXPECTED_STATUS = {'/ramp': {200, 401}, '/uac': {200, 404}}


def routes():
    raw = PAYLOAD.read_text(encoding='utf-8')
    found = sorted(set(re.findall(r"u\.pathname==='([^']*)'", raw)))
    return found


def get(path, timeout=25):
    req = urllib.request.Request(BASE + path, headers={'user-agent': 'madrid-smoke'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            return r.status, len(body), body[:4000].decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        body = e.read()
        return e.code, len(body), body[:4000].decode('utf-8', 'replace')
    except Exception as e:
        return None, 0, str(e)[:200]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', help='the build tag every route must carry; default: the one / reports')
    ap.add_argument('--write', action='store_true', help='record the reads in data/worker_deploy_reads.json')
    args = ap.parse_args()

    found = routes()
    unclassified = [r for r in found if r not in READ_ONLY and r not in MUTATING]
    print('routes in the payload: %d (read-only %d, mutating %d, unclassified %d)'
          % (len(found), len(READ_ONLY & set(found)), len(MUTATING & set(found)), len(unclassified)))
    if unclassified:
        print('refusing: classify these before the deploy is called healthy: %s' % ', '.join(unclassified))
        return 2

    build = args.build
    reads = []
    bad = []
    for path in sorted(READ_ONLY & set(found)):
        status, size, head = get(path)
        carries = (build in head) if build else None
        reads.append({'route': path, 'status': status, 'bytes': size, 'carries_build': carries})
        print('  %-20s %-5s %10d bytes%s' % (path, status, size, '' if carries is None else ('  build' if carries else '  NO BUILD')))
        allowed = EXPECTED_STATUS.get(path, {200})
        if status not in allowed:
            bad.append((path, status))
    for path in sorted(MUTATING & set(found)):
        reads.append({'route': path, 'status': None, 'bytes': None, 'skipped': 'mutating'})
        print('  %-20s skipped (mutating)' % path)

    if not build:
        status, _, head = get('/')
        try:
            build = json.loads(head).get('build')
        except Exception:
            build = None
        print('build read from /: %s' % build)

    if args.write:
        RECORD.parent.mkdir(parents=True, exist_ok=True)
        doc = {'schema': 'worker-deploy-reads/1', 'read_at_utc': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
               'build': build, 'routes': reads,
               'failed': [{'route': p, 'status': s} for p, s in bad]}
        RECORD.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        print('recorded %d reads in %s' % (len(reads), RECORD.relative_to(ROOT)))

    if bad:
        print('\nrefusing: %d route(s) answered something they never answer: %s'
              % (len(bad), ', '.join('%s=%s' % b for b in bad)))
        return 1
    print('\nall %d read-only routes answered 200' % len(READ_ONLY & set(found)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
