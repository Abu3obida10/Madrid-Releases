#!/usr/bin/env python3
"""Mirror the worker's live alerts into the repo, because the repo copy is what the app reads.

The control worker's /config points the app's `alerts` at
raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/match_alerts.json, and nothing in this repo
writes that file. The fresh document is produced by the data worker's own live route
(/v1/file/match_alerts.json), which computes alerts from its event stream and cannot commit anything. So
on 2026-12-08 the app was polling a file frozen at 2026-12-05T23:58:40Z with 50 alerts while the worker
served 283 in window.

This lane reads that route and writes match_alerts.json. Rules, in order of importance:
  * the worker's document is written as it is - no reshaping, no filtering, no invented fields;
  * a read that fails, does not parse, carries no alerts, or has no usable generated_utc writes NOTHING
    and exits non-zero, so the last good file stays where it is. An empty alerts file would blank the
    screen; a stale one only looks quiet;
  * an unchanged document is not rewritten, so the workflow has nothing to commit and the file's stamp
    does not move for no reason.

Usage: mirror_alerts.py [--write] [--check] [--url URL]
"""
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'match_alerts.json')
URL = ('https://madrid-live.mostafahassan1582000.workers.dev/v1/file/match_alerts.json')
ATTEMPTS = 3
TIMEOUT = 25


def fail(msg):
    print('::error::%s' % msg)
    return 1


def read_worker(url):
    last = ''
    for attempt in range(ATTEMPTS):
        try:
            req = urllib.request.Request(quote_url(url), headers={'User-Agent': 'arda-alerts-mirror/1'})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return json.loads(r.read().decode('utf-8')), ''
        except Exception as e:                                  # noqa: BLE001 - network, HTTP, JSON
            last = '%s: %s' % (type(e).__name__, e)
            if attempt + 1 < ATTEMPTS:
                import time
                time.sleep(3 * (attempt + 1))
    return None, last


def validate(doc):
    """Everything the app needs to draw the screen, or a reason not to publish this read."""
    if not isinstance(doc, dict):
        return 'the worker answered %s, not a document' % type(doc).__name__
    if not isinstance(doc.get('alerts'), list) or not doc['alerts']:
        return 'the worker document carries no alerts'
    stamp = str(doc.get('generated_utc') or '')
    if len(stamp) < 19:
        return 'the worker document has no usable generated_utc (%r)' % stamp
    try:
        dt.datetime.strptime(stamp[:19], '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return 'the worker document generated_utc does not parse (%r)' % stamp
    return ''


def main():
    url = URL
    for i, a in enumerate(sys.argv):
        if a == '--url':
            url = sys.argv[i + 1]

    doc, err = read_worker(url)
    if doc is None:
        return fail('could not read the worker alerts route (%s); the last good file stays in place' % err)
    why = validate(doc)
    if why:
        return fail('%s; the last good file stays in place' % why)

    if '--check' in sys.argv:
        print('worker document ok: %d alerts, generated_utc %s'
              % (len(doc['alerts']), doc.get('generated_utc')))
        return 0

    old = None
    if os.path.exists(OUT):
        try:
            with open(OUT, encoding='utf-8') as f:
                old = json.load(f)
        except Exception:                                       # noqa: BLE001 - a broken file is replaced
            old = None
    if old == doc:
        print('no change: the repo copy already matches the worker (%s)' % doc.get('generated_utc'))
        return 0

    print('worker: %d alerts, generated_utc %s, total_in_window %s'
          % (len(doc['alerts']), doc.get('generated_utc'), doc.get('total_in_window')))
    if old is not None:
        print('repo:   %d alerts, generated_utc %s'
              % (len(old.get('alerts') or []), old.get('generated_utc')))
    if '--write' in sys.argv:
        with open(OUT, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        print('wrote match_alerts.json')
    else:
        print('dry run; pass --write to publish')
    return 0


if __name__ == '__main__':
    sys.exit(main())
