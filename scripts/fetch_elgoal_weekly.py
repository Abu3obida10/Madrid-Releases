#!/usr/bin/env python3
"""Fetch the weekly commentator table and write the snapshot the centre lane reads.

Owner 2026-12-10 (parent): `elgoal_weekly.py` is a complete reader - `parse_page`, `match`, `apply`, `load` - and
`build_match_center.py` calls `elgoal_weekly.apply(...)` on every build. Nothing fetched the page. The module has no
network code and no `__main__`, no workflow named it, and `pipeline/elgoal_weekly.json` sat at 2026-12-09T22:16:00Z
while every centre build reported success: a reader reading a memory nobody refreshed.

This is the missing half, and it fails loudly. A fetch that cannot happen does not leave the old snapshot looking
current: the previous rows stand (they are still the last thing the page said) and the file carries `fetch_failed`
with the time, the attempt count and the error, which `channels_age_guard.py` turns into a red run once the
snapshot is older than its cadence.

One GET per run. `--page` replays a saved page instead, so the parse path is testable without the network.
"""
import datetime as dt
import json
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import elgoal_weekly  # noqa: E402  (the reader that already exists; this file only supplies the page)
from net_url import quote_url  # noqa: E402  a url that carries text is quoted before it reaches the network

SNAPSHOT = elgoal_weekly.SNAPSHOT
SOURCE_URL = elgoal_weekly.SOURCE_URL
UA = 'madrid-live-bot/1.0 (+https://github.com/Abu3obida10/Madrid-Releases; one request per run)'


def arg(argv, name, default=None):
    for i, a in enumerate(argv):
        if a == name and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith(name + '='):
            return a.split('=', 1)[1]
    return default


def stamp():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def get(url, timeout=45):
    # 2026-12-12 (parent): `SOURCE_URL` carries the page's Arabic path, and `Request(url)` encodes the request line
    # as ascii before any connection is made - so every run since this file landed failed with
    # `UnicodeEncodeError: 'ascii' codec can't encode characters in position 5-10`, the snapshot never moved off
    # 2026-12-09T22:16:00Z, and it read like elgoal not answering. `net_url.quote_url` is the documented fix and is
    # safe on an already-encoded url.
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept-Language': 'ar,en'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    return raw.decode('utf-8', 'replace')


def build_doc(html, previous=None, at=None):
    """The snapshot as the reader wants it: the rows the page states, plus when they were read."""
    at = at or stamp()
    rows = elgoal_weekly.parse_page(html)
    doc = dict(previous or {})
    doc.setdefault('schema', 1)
    if previous and previous.get('rule'):
        doc['rule'] = previous['rule']
    doc['source'] = 'elgoal.net'
    doc['source_url'] = SOURCE_URL
    doc['read_at_utc'] = at
    doc['rows'] = rows
    doc['covers_dates'] = sorted({r.get('date') for r in rows if r.get('date')})
    doc.pop('fetch_failed', None)
    doc['last_fetch'] = {'at': at, 'rows': len(rows)}
    return doc


def fail(previous, error, at=None):
    """The snapshot that stands, marked with the fetch that did not happen. Never a silent fallback."""
    at = at or stamp()
    doc = dict(previous or {})
    prev = (doc.get('fetch_failed') or {})
    doc['fetch_failed'] = {'at': at, 'attempts': int(prev.get('attempts') or 0) + 1,
                           'error': '%s: %s' % (type(error).__name__, error),
                           'first_failed_at': prev.get('first_failed_at') or at,
                           'note': ('the rows below are the last table the page stated, and read_at_utc is when '
                                    'that read happened - not this run')}
    return doc


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    write = '--dry-run' not in argv
    page_path = arg(argv, '--page')
    previous = {}
    try:
        with open(SNAPSHOT, encoding='utf-8') as f:
            previous = json.load(f)
    except (OSError, ValueError):
        previous = {}
    try:
        html = open(page_path, encoding='utf-8', errors='replace').read() if page_path else get(SOURCE_URL)
    except Exception as e:  # noqa: BLE001 - a source having a bad day must not look like a quiet one
        doc = fail(previous, e)
        print('elgoal fetch FAILED: %s | attempts %d | the snapshot stands at %s with %d row(s)'
              % (doc['fetch_failed']['error'], doc['fetch_failed']['attempts'],
                 previous.get('read_at_utc') or 'never', len(previous.get('rows') or [])))
        if write:
            json.dump(doc, open(SNAPSHOT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        return 1
    doc = build_doc(html, previous)
    print('elgoal read %s: %d row(s) over %d date(s)'
          % (doc['read_at_utc'], len(doc['rows']), len(doc['covers_dates'])))
    if not doc['rows']:
        # a page that parsed to nothing is a page whose markup moved, not a week without football
        doc = fail(previous, ValueError('the page parsed to zero rows'))
        print('elgoal fetch FAILED: %s | the snapshot stands at %s'
              % (doc['fetch_failed']['error'], previous.get('read_at_utc') or 'never'))
        if write:
            json.dump(doc, open(SNAPSHOT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        return 1
    if write:
        json.dump(doc, open(SNAPSHOT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('written', SNAPSHOT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
